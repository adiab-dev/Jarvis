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

Use a vision-capable Ollama model for image understanding. Text files, PDFs and
DOCX files are supplied as text, up to 60,000 characters per file. Other binary
formats have no text preview. Each uploaded file is limited to 10 MB.

This template should help get you started developing with Tauri, React and Typescript in Vite.

## Recommended IDE Setup

- [VS Code](https://code.visualstudio.com/) + [Tauri](https://marketplace.visualstudio.com/items?itemName=tauri-apps.tauri-vscode) + [rust-analyzer](https://marketplace.visualstudio.com/items?itemName=rust-lang.rust-analyzer)

## Ollama chat model

The backend uses a custom Ollama model named `jarvis`. Its system prompt is defined in `backend/Modelfile`.

1. Install and start [Ollama](https://ollama.com/download).
2. In PowerShell, from the project folder, create the model:

   ```powershell
   .\backend\setup_model.ps1
   ```

   This creates `jarvis` from `qwen3.5:4b`; Ollama downloads the base model if needed.
3. Start the app/backend as usual. The `/chat` endpoint sends requests to the `jarvis` model.

After changing the prompt or base model in `backend/Modelfile`, rerun the setup command to rebuild `jarvis`.

## Live web search (Tavily)

The backend can search the web through Tavily. It uses Tavily's Basic search mode to spend one credit per search and returns source titles, URLs, and summaries to the local Ollama model. Tavily's free plan currently provides 1,000 credits per month without requiring payment details; searches stop when the monthly allowance is exhausted.

1. Create a free account at [Tavily](https://app.tavily.com/) and copy an API key from the dashboard's API Keys section.
2. In Windows, open **Edit environment variables for your account** from Start. Under **User variables**, choose **New** and set:
   - Variable name: `TAVILY_API_KEY`
   - Variable value: your Tavily API key
3. Save the change and fully restart Jarvis (including any open terminal or development server), so the backend receives the new variable.
4. Ask Jarvis to search for something current, such as “Search the web for today's … and cite your sources.”

Keep the key in the environment variable; do not put it in chat messages or source files. Search queries are sent to Tavily, while the model and the rest of the app remain local.


## Fast action routes

Clear, action-only prompts can bypass Ollama using the regular-expression routes in `backend/action_routes.json`. Each route has a `pattern` with named capture groups, a `tool` name from `backend/tool_registry.py`, an `arguments` object, and a `result` template for Jarvis's spoken response. Use `{group_name}` to insert captured values. `strip_arguments` trims whitespace and surrounding quotes from selected tool arguments; `result_map` can choose a result template based on a captured `verb`. Routes must match the full prompt. Prompts that do not match keep using the normal model flow.

File and folder routes still go through the existing path checks and approval prompt. Add routes from the most specific pattern to the most general so broad patterns such as app launch do not catch more specific commands.
