"""OpenAI-compatible client for the local Strata gateway."""
import inspect
import json
import os
from typing import get_type_hints

import requests

BASE_URL = os.environ.get("STRATA_API_URL", "http://127.0.0.1:18008").rstrip("/")
MODEL = os.environ.get("STRATA_MODEL_ID", "qwen4-35b-a3b")


def tool_schema(function):
    properties, required = {}, []
    hints = get_type_hints(function)
    for name, parameter in inspect.signature(function).parameters.items():
        kind = {int: "integer", float: "number", bool: "boolean"}.get(hints.get(name), "string")
        properties[name] = {"type": kind}
        if parameter.default is inspect.Parameter.empty:
            required.append(name)
        else:
            properties[name]["default"] = parameter.default
    return {"type": "function", "function": {"name": function.__name__,
        "description": inspect.getdoc(function) or "", "parameters": {
            "type": "object", "properties": properties, "required": required}}}


def openai_message(message):
    result = dict(message)
    images = result.pop("images", [])
    if images:
        parts = [{"type": "text", "text": result.get("content", "")}]
        for image in images:
            mime = "image/jpeg" if image.startswith("/9j/") else "image/webp" if image.startswith("UklGR") else "image/png"
            parts.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{image}"}})
        result["content"] = parts
    return result


def chat(messages, tools, cancelled=None, reasoning_effort="off"):
    if reasoning_effort not in {"off", "low", "high", "xhigh"}:
        raise ValueError("Unsupported reasoning effort")
    payload = {"model": MODEL, "messages": [openai_message(m) for m in messages],
               "stream": True, "reasoning_effort": reasoning_effort}
    if tools:
        payload["tools"] = [tool_schema(tool) for tool in tools]
    headers = {"Authorization": "Bearer " + os.environ["STRATA_API_KEY"]} if os.environ.get("STRATA_API_KEY") else {}
    content, calls = [], {}
    with requests.post(BASE_URL + "/v1/chat/completions", json=payload, headers=headers,
                       stream=True, timeout=(15, 1800)) as response:
        response.raise_for_status()
        for line in response.iter_lines(chunk_size=1):
            if cancelled and cancelled.is_set():
                raise InterruptedError("Response stopped")
            if not line or not line.startswith(b"data:"):
                continue
            data = line[5:].strip()
            if data == b"[DONE]":
                break
            event = json.loads(data)
            if "error" in event:
                raise RuntimeError(str(event["error"]))
            for choice in event.get("choices", []):
                delta = choice.get("delta", {})
                if delta.get("content"):
                    content.append(delta["content"])
                for fragment in delta.get("tool_calls", []):
                    call = calls.setdefault(fragment.get("index", 0), {"id": "", "type": "function", "function": {"name": "", "arguments": ""}})
                    if fragment.get("id"):
                        call["id"] = fragment["id"]
                    fn = fragment.get("function") or {}
                    call["function"]["name"] += fn.get("name") or ""
                    call["function"]["arguments"] += fn.get("arguments") or ""
    ordered = [calls[key] for key in sorted(calls)]
    for index, call in enumerate(ordered):
        call["id"] = call["id"] or f"call_{index}"
    return content, ordered
