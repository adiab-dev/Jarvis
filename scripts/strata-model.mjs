import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";

export function readStrataProfile() {
  const path = process.env.STRATA_PROFILE_CONFIG ||
    "C:/Users/abdel/AppData/Local/Strata/install/strata-qwen4-35b-a3b-gsq-rco-iq3_xxs.json";
  const profile = JSON.parse(readFileSync(path, "utf8").replace(/^\uFEFF/, ""));
  if (!Array.isArray(profile.args) || !profile.args.includes("--native")) {
    throw new Error(`Invalid Strata model profile: ${path}`);
  }
  return profile;
}

export function strataModelCommand(projectRoot, port) {
  const home = process.env.STRATA_HOME || "C:/Users/abdel/AppData/Local/Programs/Strata";
  const engine = process.env.STRATA_ENGINE_PATH || "C:/Users/abdel/AppData/Local/Strata/components/shapes/q4_lite/engine/0.1.97-windows-x86_64-cuda-cuda13/strata.exe";
  const saved = readStrataProfile();
  const args = [...saved.args];
  const overrides = {
    "--native": process.env.STRATA_MODEL_PATH,
    "--native-dense-gguf": process.env.STRATA_MODEL_PATH,
    "--ple-gguf": process.env.STRATA_PLE_PATH,
    "--expert-profile": process.env.STRATA_PROFILE_PATH,
    "--pack": process.env.STRATA_PACK_PATH,
    "--max-context": process.env.STRATA_CONTEXT,
  };
  for (const [flag, value] of Object.entries(overrides)) {
    const index = args.indexOf(flag);
    if (value && index >= 0) args[index + 1] = value;
  }
  const valueOf = flag => args[args.indexOf(flag) + 1];
  const pack = valueOf("--pack");
  const tokenizer = process.env.STRATA_TOKENIZER_PATH || saved.tokenizer || join(pack, "tokenizer");
  const python = join(home, "control", "python", "python.exe");
  const required = ["--pack", "--native", "--native-dense-gguf", "--ple-gguf", "--expert-profile"]
    .filter(flag => args.includes(flag)).map(valueOf);
  for (const path of [engine, ...required, tokenizer, python]) {
    if (!existsSync(path)) throw new Error(`Strata component missing: ${path}`);
  }
  const local = join(projectRoot, ".local");
  mkdirSync(local, { recursive: true });
  const config = join(local, "strata-model.json");
  const vision = saved.vision && { ...saved.vision, exe: join(dirname(engine), "strata-vision.exe") };
  const { args_written, log, ...settings } = saved;
  writeFileSync(config, JSON.stringify({
    ...settings, exe: engine, cwd: join(home, "control"), tokenizer, vision, args,
    log: join(local, "strata-engine.log"), model_name: "qwen4-35b-a3b",
  }, null, 2));
  return { command: python, cwd: join(home, "control"),
    args: ["-m", "serve.server", "--engine", "strata", "--config", config,
      "--host", "127.0.0.1", "--port", String(port), "--no-api-key", "--lazy"] };
}
