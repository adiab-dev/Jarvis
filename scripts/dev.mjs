import { readStrataProfile, strataModelCommand } from "./strata-model.mjs";
import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import { dirname, resolve, join } from "node:path";
import { fileURLToPath } from "node:url";

const projectRoot = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const backendRoot = join(projectRoot, "backend");
const localPython = join(
  backendRoot,
  ".venv",
  process.platform === "win32" ? "Scripts" : "bin",
  process.platform === "win32" ? "python.exe" : "python",
);
const viteScript = join(projectRoot, "node_modules", "vite", "bin", "vite.js");

let backendProcess;
let viteProcess;
const strataProcesses = [];
let stopping = false;
let triedPythonFallback = false;

function spawnProcess(command, args, options = {}) {
  return spawn(command, args, {
    cwd: options.cwd ?? projectRoot,
    env: process.env,
    stdio: "inherit",
    windowsHide: true,
  });
}

function stopProcessTree(child) {
  if (!child?.pid) return;
  if (process.platform === "win32") {
    spawn("taskkill", ["/pid", String(child.pid), "/t", "/f"], {
      stdio: "ignore",
      windowsHide: true,
    });
  } else {
    child.kill("SIGTERM");
  }
}

function stopAll(exitCode = 0) {
  if (stopping) return;
  stopping = true;
  stopProcessTree(backendProcess);
  stopProcessTree(viteProcess);
  for (const child of strataProcesses) stopProcessTree(child);
  process.exitCode = exitCode;
  setTimeout(() => process.exit(exitCode), 300).unref();
}

const apiPort = process.env.STRATA_PORT || "18008";
const searchPort = process.env.STRATA_SEARCH_PORT || "8793";
process.env.STRATA_API_URL ||= `http://127.0.0.1:${apiPort}`;
process.env.STRATA_SEARCH_URL ||= `http://127.0.0.1:${searchPort}`;
process.env.STRATA_MODEL_ID ||= "qwen4-35b-a3b";
try {
  const effort = readStrataProfile().effort;
  process.env.STRATA_REASONING_DEFAULT = ["off", "low", "high", "xhigh"].includes(effort) ? effort : "off";
} catch (error) {
  console.error(`Could not read the Strata profile: ${error.message}`);
  process.env.STRATA_REASONING_DEFAULT ||= "off";
}

async function responds(url) {
  try {
    const response = await fetch(url, { signal: AbortSignal.timeout(2000) });
    return response.ok ? await response.json() : null;
  } catch { return null; }
}

function startStrataChild(label, command, args, cwd) {
  const child = spawn(command, args, {
    cwd: cwd ?? projectRoot, env: { ...process.env, STRATA_KEEP_LEFTOVERS: "1" },
    stdio: "inherit", windowsHide: true,
  });
  strataProcesses.push(child);
  child.on("error", error => {
    console.error(`${label} could not start: ${error.message}`);
    if (label === "Strata model server") stopAll(1);
  });
  child.on("exit", code => {
    if (!stopping && code !== 0) console.error(`${label} exited (${code}). Check the output above.`);
    if (!stopping && label === "Strata model server") stopAll(1);
  });
}

const existingModel = await responds(`${process.env.STRATA_API_URL}/health`);
if (!existingModel) {
  try {
    const model = strataModelCommand(projectRoot, apiPort);
    startStrataChild("Strata model server", model.command, model.args, model.cwd);
  } catch (error) {
    console.error(error.message);
    process.exit(1);
  }
} else if (existingModel.service !== "strata" || existingModel.model !== process.env.STRATA_MODEL_ID) {
  console.error(`A different model is already serving at ${process.env.STRATA_API_URL}.`);
  process.exit(1);
}
const existingSearch = await responds(`${process.env.STRATA_SEARCH_URL}/status`);
if (!existingSearch) {
  startStrataChild("Strata search server", process.execPath, [join(projectRoot, "scripts", "strata-search.mjs")]);
} else if (existingSearch.provider !== "strata") {
  console.error(`A different search service is already using ${process.env.STRATA_SEARCH_URL}.`);
}

function startBackend(command, args) {
  backendProcess = spawnProcess(command, args, { cwd: backendRoot });
  backendProcess.on("error", (error) => {
    if (command === "py" && !triedPythonFallback) {
      triedPythonFallback = true;
      console.warn("Python launcher 'py' was not found; trying 'python' instead.");
      startBackend("python", ["main.py"]);
      return;
    }
    console.error(`Could not start the Jarvis Python server: ${error.message}`);
  });
  backendProcess.on("exit", (code) => {
    if (stopping || code === 0) return;
    console.error(
      "The Jarvis Python server stopped. Install its packages in backend/.venv with: python -m pip install -r backend/requirements.txt",
    );
  });
}

if (existsSync(localPython)) {
  console.log("Starting the Jarvis Python server from backend/.venv...");
  startBackend(localPython, ["main.py"]);
} else if (process.platform === "win32") {
  console.log("Starting the Jarvis Python server with the Windows Python launcher...");
  startBackend("py", ["-3", "main.py"]);
} else {
  console.log("Starting the Jarvis Python server with python3...");
  startBackend("python3", ["main.py"]);
}

console.log("Starting the Vite frontend...");
viteProcess = spawnProcess(process.execPath, [viteScript]);
viteProcess.on("error", (error) => {
  console.error(`Could not start Vite: ${error.message}`);
  stopAll(1);
});
viteProcess.on("exit", (code) => stopAll(code ?? 0));

process.on("SIGINT", () => stopAll(0));
process.on("SIGTERM", () => stopAll(0));
