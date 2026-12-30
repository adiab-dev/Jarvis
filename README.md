# What is this project?
Jarvis is kind of a pet project of mine. Its aim is to make client side automation easier and complex tasks within a chat prompt. This current project is a revamp of a previous less polished less optimised version of Jarvis built on electron created by me. This project has been created with the help of all kinds of AI software (Codex, Opencode, deepseek) so I won't act like it was 100% coded by me. It is currently still in very early development, so don't expect the cleanest instructions or documentation yet

# Tauri + React + Typescript

## Chat attachments and skills

Open the expanded Jarvis window and switch to keyboard mode with Ctrl+K. The
**+** beside the message box opens the attachment and skill menu. Upload images
or files, import a `SKILL.md` file or an entire skill folder, or select an
installed skill for the next message. Imported skills and attachments are stored
locally under `backend/data/jarvis/`.

Jarvis discovers `*/SKILL.md` in the project's and user's `.claude/skills`,
`.agents/skills`, and `.codex/skills` directories, plus `$CODEX_HOME/skills` when
configured. Each skill needs YAML front matter with `name` and `description`.
Jarvis supplies descriptions to the model, which can read instructions and
referenced text files on demand. Selecting a skill explicitly loads its
instructions. Skill scripts are stored with imported folders but are not run
automatically. Existing Claude or Codex tool-specific features are not emulated.

Install the updated backend dependencies and restart Jarvis after updating.

```powershell
python -m pip install -r backend/requirements.txt
```

Image understanding requires a Strata server configured with a vision encoder. Text files, PDFs and
DOCX files are supplied as text, up to 60,000 characters per file. Other binary
formats have no text preview. Each uploaded file is limited to 10 MB.

This template should help get you started developing with Tauri, React and Typescript in Vite.

## Recommended IDE Setup

- [VS Code](https://code.visualstudio.com/) + [Tauri](https://marketplace.visualstudio.com/items?itemName=tauri-apps.tauri-vscode) + [rust-analyzer](https://marketplace.visualstudio.com/items?itemName=rust-lang.rust-analyzer)

## Strata model and web search

Run `jarvis.bat` to start Jarvis with the headless Strata API and search.
Strata starts with the model unloaded. Use the **Load** button above the chat
input to load Qwen4. Intent-router actions remain available before loading.
The launcher uses your installed Strata components and prepared Qwen4
GSQ-RCO-IQ3_XXS pack. It does not download another model or start the Strata
desktop interface. The API defaults to port 18008 and search to 8793.

The launcher reads the saved Qwen4 profile in Strata's local install directory
on every start. Context, GPU settings, drafting, vision and other model options
come from that profile. Jarvis uses its reasoning effort as the initial menu
selection unless you have saved a Jarvis selection.

The defaults in `scripts/strata-model.mjs` point to the installation on this
computer. Override `STRATA_HOME`, `STRATA_PROFILE_CONFIG`, `STRATA_ENGINE_PATH`,
`STRATA_MODEL_PATH`, `STRATA_PLE_PATH`, `STRATA_PROFILE_PATH`,
`STRATA_PACK_PATH`, or `STRATA_TOKENIZER_PATH` for another installation.
`STRATA_CONTEXT` controls the context length. Set `STRATA_PORT`,
`STRATA_API_URL`, `STRATA_SEARCH_PORT`, and `STRATA_SEARCH_URL` to use
different ports or an already running service. Jarvis reuses an existing API
at the configured address and stops processes it starts when the session ends.

Search uses the installed Strata DuckDuckGo provider, which can fall back to
Bing. Queries go to those providers and results contain titles, links and
snippets. Strata's provider handles caching, pacing and temporary refusals.
Vision follows the saved Strata profile.

Install backend dependencies with `python -m pip install -r backend/requirements.txt`.

## Fast action routes

Clear, action-only prompts can bypass the model using the regular-expression routes in `backend/action_routes.json`. Each route has a `pattern` with named capture groups, a `tool` name from `backend/tool_registry.py`, an `arguments` object, and a `result` template for Jarvis's spoken response. Use `{group_name}` to insert captured values. `strip_arguments` trims whitespace and surrounding quotes from selected tool arguments; `result_map` can choose a result template based on a captured `verb`. Routes must match the full prompt. Prompts that do not match keep using the normal model flow.

File and folder routes still go through the existing path checks and approval prompt. Add routes from the most specific pattern to the most general so broad patterns such as app launch do not catch more specific commands.
