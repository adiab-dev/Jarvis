import { spawn, spawnSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { strataModelCommand } from "./strata-model.mjs";

const port = 18089;
try {
  await fetch(`http://127.0.0.1:${port}/v1/models`, { signal: AbortSignal.timeout(1000) });
  throw new Error(`Port ${port} is already in use`);
} catch (error) {
  if (error.message.includes("already in use")) throw error;
}
const model = strataModelCommand(process.cwd(), port);
const child = spawn(model.command, model.args, {
  cwd: model.cwd, env: { ...process.env, STRATA_KEEP_LEFTOVERS: "1" },
  stdio: "inherit", windowsHide: true,
});
let exited = false;
child.on("exit", () => { exited = true; });
try {
  for (let i = 0; i < 150 && !exited; i++) {
    await new Promise(resolve => setTimeout(resolve, 2000));
    let response;
    try { response = await fetch(`http://127.0.0.1:${port}/health`, { signal: AbortSignal.timeout(1000) }); }
    catch { continue; }
    if (!response.ok) continue;
    const health = await response.json();
    console.log("Initial health:", health);
    if (health.loaded !== false) throw new Error("Expected the model to start unloaded");
    const load = await fetch(`http://127.0.0.1:${port}/v1/load`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ model: "qwen4-35b-a3b" }),
    });
    console.log("Load:", load.status, await load.text());
    if (!load.ok) throw new Error("Model load failed");
    const completion = await fetch(`http://127.0.0.1:${port}/v1/chat/completions`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ model: "qwen4-35b-a3b", messages: [{ role: "user", content: "Reply with hello." }],
        max_tokens: 20, stream: false, reasoning_effort: "none" }),
    });
    console.log("Completion:", completion.status, await completion.text());
    if (!completion.ok) process.exitCode = 1;
    const tools = await fetch(`http://127.0.0.1:${port}/v1/chat/completions`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ model: "qwen4-35b-a3b",
        messages: [{ role: "user", content: "Use the web search tool to search for NASA Earth science." }],
        tools: [{ type: "function", function: { name: "strata_web_search", description: "Search the web.",
          parameters: { type: "object", properties: { query: { type: "string" } }, required: ["query"] } } }],
        stream: true, reasoning_effort: "none", max_tokens: 128 }),
    });
    const stream = await tools.text();
    const hasCall = stream.includes('"tool_calls"');
    console.log("Streaming tool call:", tools.status, hasCall ? "received" : stream.slice(0, 1000));
    if (!tools.ok || !hasCall) process.exitCode = 1;
    break;
  }
} finally {
  if (child.pid && !exited) spawnSync("taskkill", ["/pid", String(child.pid), "/t", "/f"], { stdio: "ignore", windowsHide: true });
  try { console.log(readFileSync(".local/strata-engine.log", "utf8").split("\n").slice(-12).join("\n")); } catch {}
}
