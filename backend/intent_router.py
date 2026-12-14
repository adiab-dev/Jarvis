"""JSON-configured deterministic router for unambiguous action-only requests."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path


ROUTES_FILE = Path(__file__).with_name("action_routes.json")


@dataclass(frozen=True)
class Action:
    tool: str
    arguments: dict[str, str]
    description: str


def _render(value, groups: dict[str, str]):
    if isinstance(value, str):
        return re.sub(r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}", lambda match: groups.get(match.group(1), match.group(0)), value)
    if isinstance(value, dict):
        return {key: _render(item, groups) for key, item in value.items()}
    if isinstance(value, list):
        return [_render(item, groups) for item in value]
    return value


def route_action(prompt: str) -> Action | None:
    """Return a configured action only when the whole prompt matches a route."""
    text = prompt.strip()
    if not text:
        return None
    try:
        routes = json.loads(ROUTES_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None

    for route in routes:
        match = re.fullmatch(route["pattern"], text, flags=re.IGNORECASE | re.DOTALL)
        if not match:
            continue
        groups = {key: (value or "").strip() for key, value in match.groupdict().items()}
        arguments = _render(route["arguments"], groups)
        for key, mapping in route.get("argument_maps", {}).items():
            if key in arguments:
                arguments[key] = mapping.get(str(arguments[key]).lower(), arguments[key])
        for key in route.get("strip_arguments", []):
            if isinstance(arguments.get(key), str):
                arguments[key] = arguments[key].strip().strip("\"'")
        result_template = route.get("result_map", {}).get(groups.get("verb"), route.get("result", ""))
        description = _render(result_template, groups)
        return Action(route["tool"], arguments, description)
    return None
