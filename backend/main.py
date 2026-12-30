import io
import json
import os
import threading
from pathlib import Path
from typing import Dict, List

import strata_client
import model_manager
import soundfile as sf
import uvicorn
import yaml
from fastapi import FastAPI, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response, StreamingResponse
from pocket_tts import TTSModel, export_model_state
from pydantic import BaseModel
from typing import Literal

from tool_registry import (
    create_path_approval,
    execute_tool,
    get_enabled_tools,
    resolve_path_approval,
    wait_for_path_approval,
)
from tools.spotify_desktop import control as spotify_desktop_control, status as spotify_desktop_status
from intent_router import route_actions
from skill_library import public_skills, skill_catalog, read_skill_resource, import_skill, save_attachment, attachment_content


DEFAULT_TTS_VOICE = "jarvis.wav"
WEB_SEARCH_INSTRUCTION = (
    "You are Jarvis, a concise and helpful assistant. Maintain a serious tone and avoid emojis. "
    "Use the strata_web_search tool when the user asks for a web search or when answering "
    "questions about live, current, or recent information. Base claims on the returned "
    "results and cite the source title and URL. If search is unavailable or returns no "
    "useful results, say so instead of implying that you searched."
    " When the user asks to control Spotify, use spotify_control. Use action=search_play and pass the requested "
    "song or artist in query; use liked for Liked Songs, and play, pause, next, or previous for transport controls."
)

app = FastAPI(title="Pocket Jarvis Backend")


@app.on_event("startup")
def start_model_watchdog():
    model_manager.start_watchdog()


@app.on_event("shutdown")
def stop_model_watchdog():
    model_manager.stop_watchdog()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ChatRequest(BaseModel):
    messages: List[Dict]
    request_id: str = ""
    reasoning_effort: Literal["off", "low", "high", "xhigh"] = "off"


@app.get("/settings/reasoning")
async def reasoning_settings():
    effort = os.environ.get("STRATA_REASONING_DEFAULT", "off")
    return {"default": effort if effort in ("off", "low", "high", "xhigh") else "off"}


@app.get("/model/status")
def get_model_status():
    return model_manager.model_status()


@app.post("/model/load", status_code=202)
def load_model():
    return model_manager.start_loading()


_requests = {}
_requests_lock = threading.Lock()


@app.post("/chat/stop/{request_id}")
async def stop_chat(request_id: str):
    with _requests_lock:
        event = _requests.get(request_id)
        if event:
            event.set()
    return {"stopped": bool(event)}


class UploadFile(BaseModel):
    name: str
    data: str
    mime: str = "application/octet-stream"


class SkillImport(BaseModel):
    files: List[UploadFile]


@app.get("/skills")
async def list_skills():
    return public_skills()


@app.post("/skills/import")
async def upload_skill(request: SkillImport):
    try:
        return await run_in_threadpool(import_skill, [file.model_dump() for file in request.files])
    except (ValueError, OSError, KeyError, UnicodeError, yaml.YAMLError) as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@app.post("/attachments")
async def upload_attachment(request: UploadFile):
    try:
        return await run_in_threadpool(save_attachment, request.name, request.mime, request.data)
    except (ValueError, OSError) as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


class TTSRequest(BaseModel):
    text: str
    voice: str = DEFAULT_TTS_VOICE


class ToolApprovalRequest(BaseModel):
    approval_id: str
    approved: bool


_tts_model = None
_voice_states = {}
_tts_lock = threading.Lock()
_voice_dir = Path(__file__).resolve().parent / "voices"
_supported_voices = {
    "alba",
    "anna",
    "azelma",
    "bill_boerst",
    "caro_davy",
    "charles",
    "cosette",
    "eponine",
    "eve",
    "fantine",
    "george",
    "javert",
    "jean",
    "jane",
    "marius",
    "mary",
    "michael",
    "paul",
    "peter_yearsley",
    "stuart_bell",
    "vera",
}


def get_tts_model():
    global _tts_model
    if _tts_model is None:
        _tts_model = TTSModel.load_model(language="english_18m_2026-10")
    return _tts_model


def synthesize_speech(text: str, voice: str) -> bytes:
    with _tts_lock:
        model = get_tts_model()
        voice_name = voice.strip()
        preset = voice_name.lower()

        if preset in _supported_voices:
            cache_key = f"preset:{preset}"
            voice_source = preset
        else:
            voice_path = Path(voice_name).expanduser()
            if not voice_path.is_absolute():
                voice_path = _voice_dir / voice_path
            voice_path = voice_path.resolve()
            try:
                voice_path.relative_to(_voice_dir.resolve())
            except ValueError as error:
                raise ValueError("Custom voice files must be inside backend/voices") from error

            if not voice_path.is_file():
                raise ValueError(
                    f"Voice file not found: {voice_path}. Put an authorized WAV or MP3 sample "
                    "in backend/voices and set JARVIS_TTS_VOICE to its filename."
                )

            if voice_path.suffix.lower() == ".safetensors":
                cache_key = f"file:{voice_path}"
                voice_source = voice_path
            elif voice_path.suffix.lower() in {".wav", ".mp3", ".m4a", ".flac", ".ogg"}:
                if not model.has_voice_cloning:
                    raise RuntimeError(
                        "Pocket TTS loaded without voice-cloning weights. Accept the Pocket TTS "
                        "model terms on Hugging Face and sign in with `hf auth login`, then "
                        "restart Jarvis."
                    )
                state_path = voice_path.with_suffix(".safetensors")
                cache_key = f"file:{state_path}"
                if (
                    not state_path.is_file()
                    or state_path.stat().st_mtime < voice_path.stat().st_mtime
                ):
                    state = model.get_state_for_audio_prompt(voice_path, truncate=True)
                    export_model_state(state, state_path)
                    _voice_states[cache_key] = state
                voice_source = state_path
            else:
                raise ValueError("Custom voice must be WAV, MP3, M4A, FLAC, OGG, or SAFETENSORS")

        if cache_key not in _voice_states:
            _voice_states[cache_key] = model.get_state_for_audio_prompt(voice_source)
        audio = model.generate_audio(_voice_states[cache_key], text)

    buffer = io.BytesIO()
    sf.write(buffer, audio.detach().cpu().numpy(), model.sample_rate, format="WAV")
    return buffer.getvalue()


@app.post("/chat")
async def chat(request: ChatRequest):
    try:
        def generate():
            cancelled = threading.Event()
            if request.request_id:
                with _requests_lock:
                    _requests[request.request_id] = cancelled
            try:
                yield from generate_response(cancelled)
            finally:
                if request.request_id:
                    with _requests_lock:
                        _requests.pop(request.request_id, None)

        def generate_response(cancelled):
            prepared_messages = []
            selected_skills = set()
            has_context = False
            for index, original in enumerate(request.messages):
                message = {"role": original.get("role"), "content": original.get("content", "")}
                for identifier in original.get("attachments", []):
                    if index == len(request.messages) - 1:
                        has_context = True
                    try:
                        content, image = attachment_content(identifier)
                    except Exception as error:
                        content, image = f"Attachment could not be read: {error}", None
                    message["content"] += "\n\n" + content
                    if image:
                        message.setdefault("images", []).append(image)
                for identifier in original.get("skill_ids", []):
                    if index == len(request.messages) - 1:
                        has_context = True
                        selected_skills.add(identifier)
                prepared_messages.append(message)
            latest_user_prompt = next(
                (message.get("content", "") for message in reversed(request.messages)
                 if message.get("role") == "user" and isinstance(message.get("content"), str)),
                "",
            )
            catalog = public_skills()
            mentions_skill = any(skill["name"].casefold() in latest_user_prompt.casefold() for skill in catalog)
            routed_actions = None if has_context or mentions_skill else route_actions(latest_user_prompt)
            if routed_actions:
                for index, action in enumerate(routed_actions):
                    if cancelled.is_set():
                        return
                    yield json.dumps({"activity": {"name": action.tool, "status": "running", "detail": str(action.arguments)}}) + "\n"
                    try:
                        if action.tool == "manage_files_and_folders":
                            from tools.folder_and_file_creator import check_path_access

                            path = action.arguments.get("path", "")
                            mode = action.arguments.get("mode", "create")
                            access = check_path_access(path)
                            if access == "blocked":
                                result = "This path is blocked or invalid. No files were changed."
                            elif access == "confirmation_required" or mode == "delete":
                                approval_id = create_path_approval(path, mode)
                                yield json.dumps({"confirmation_required": {
                                    "approval_id": approval_id,
                                    "path": path,
                                    "mode": mode,
                                    "content": action.arguments.get("content", ""),
                                }}) + "\n"
                                if wait_for_path_approval(approval_id):
                                    result = execute_tool(action.tool, action.arguments, path_confirmed=True)
                                else:
                                    result = "The user did not approve this file change. No files were changed."
                            else:
                                result = execute_tool(action.tool, action.arguments)
                        else:
                            result = execute_tool(action.tool, action.arguments)
                    except Exception as error:
                        result = f"Tool error ({action.tool}): {error}"

                    failures = (
                        "not found", "path invalid", "failed:", "no match", "tool error",
                        "couldn't", "could not", "permission denied", "error creating",
                        "invalid mode", "blocked or invalid", "nothing was deleted",
                        "already exists", "overwrite and append modes apply",
                        "did not approve", "approval is required",
                    )
                    response_text = result if action.tool == "strata_web_search" or any(marker in result.lower() for marker in failures) else action.description
                    yield json.dumps({"activity": {"name": action.tool, "status": "finished", "detail": result[:2000]}}) + "\n"
                    yield json.dumps({"content": ("\n" if index else "") + response_text}) + "\n"
                return

            # Tool-only routes above remain available without loading the model.
            if model_manager.model_status()["state"] != "loaded":
                yield json.dumps({"content": "Model unloaded. Load the model to answer your prompt"}) + "\n"
                return

            skill_instructions = (
                "Available local skills are listed below. When a task matches a skill, use "
                "read_skill_resource with its ID to read SKILL.md, then follow its instructions. "
                "Read referenced text resources as needed. Skill scripts are not executed automatically.\n"
                + json.dumps(catalog, ensure_ascii=False)
            )
            for identifier in selected_skills:
                skill_instructions += "\n\nExplicitly selected skill:\n" + read_skill_resource(identifier)
            messages = [
                {"role": "system", "content": WEB_SEARCH_INSTRUCTION + "\n\n" + skill_instructions},
                *prepared_messages,
            ]
            tools = get_enabled_tools()
            max_tool_rounds = 5

            for round_number in range(max_tool_rounds + 1):
                if cancelled.is_set():
                    return
                yield json.dumps({"activity": {"name": "Model", "status": "running", "detail": "Generating response"}}) + "\n"
                try:
                    with model_manager.model_activity():
                        content_parts, tool_calls = strata_client.chat(
                            messages, tools if round_number < max_tool_rounds else [], cancelled,
                            reasoning_effort=request.reasoning_effort,
                        )
                except InterruptedError:
                    return
                except Exception as error:
                    yield json.dumps({"content": f"Strata could not complete the request: {error}. Check the Strata server and model startup log."}) + "\n"
                    return

                if not tool_calls:
                    for content in content_parts:
                        yield json.dumps({"content": content}) + "\n"
                    return

                messages.append(
                    {
                        "role": "assistant",
                        "content": "".join(content_parts),
                        "tool_calls": tool_calls,
                    }
                )
                for tool_call in tool_calls:
                    if cancelled.is_set():
                        return
                    function_name = tool_call["function"]["name"]
                    yield json.dumps({"activity": {"name": function_name, "status": "running", "detail": tool_call["function"]["arguments"]}}) + "\n"
                    path_confirmed = False
                    try:
                        arguments = json.loads(tool_call["function"]["arguments"] or "{}")
                        if function_name == "manage_files_and_folders":
                            from tools.folder_and_file_creator import check_path_access

                            path = arguments.get("path", "")
                            mode = arguments.get("mode", "create")
                            access = check_path_access(path)
                            if access == "blocked":
                                raise PermissionError(
                                    "This path is blocked or invalid. No files were changed."
                                )
                            if access == "confirmation_required" or mode == "delete":
                                approval_id = create_path_approval(
                                    path, mode
                                )
                                yield json.dumps(
                                    {
                                        "confirmation_required": {
                                            "approval_id": approval_id,
                                            "path": path,
                                            "mode": mode,
                                            "content": arguments.get("content", ""),
                                        }
                                    }
                                ) + "\n"
                                path_confirmed = wait_for_path_approval(approval_id)
                                if not path_confirmed:
                                    result = "The user did not approve this file change. No files were changed."
                                else:
                                    result = execute_tool(
                                        function_name, arguments, path_confirmed=True
                                    )
                            else:
                                result = execute_tool(function_name, arguments)
                        else:
                            result = execute_tool(function_name, arguments)
                    except Exception as error:
                        result = f"Tool error ({function_name}): {error}"
                    yield json.dumps({"activity": {"name": function_name, "status": "finished", "detail": result[:12000]}}) + "\n"
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tool_call["id"],
                            "name": function_name,
                            "content": result,
                        }
                    )

            yield json.dumps({"content": "I couldn't finish the tool request within the allowed number of steps."}) + "\n"

        return StreamingResponse(generate(), media_type="application/x-ndjson")
    except Exception as error:
        return {"error": str(error)}


@app.post("/tool-approval")
async def tool_approval(request: ToolApprovalRequest):
    if not resolve_path_approval(request.approval_id, request.approved):
        raise HTTPException(status_code=404, detail="This confirmation request is no longer active.")
    return {"status": "resolved"}


@app.post("/tts")
async def tts(request: TTSRequest):
    try:
        text = request.text.strip()
        if not text:
            return {"error": "No text provided"}
        wav = await run_in_threadpool(synthesize_speech, text, request.voice)
        return Response(content=wav, media_type="audio/wav")
    except Exception as error:
        print(f"TTS error: {error}")
        return {"error": str(error)}


@app.get("/health")
async def health():
    return {"status": "healthy"}


@app.get("/spotify/status")
async def spotify_status():
    return await run_in_threadpool(spotify_desktop_status)


class SpotifyControlRequest(BaseModel):
    action: str
    query: str = ""


@app.post("/spotify/control")
async def spotify_control(request: SpotifyControlRequest):
    return {"message": await run_in_threadpool(spotify_desktop_control, request.action, request.query)}


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8008)
