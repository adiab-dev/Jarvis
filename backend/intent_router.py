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


# Split only before a new command. Ordinary conjunctions remain in app names,
# app lists and Spotify queries such as "Love and Happiness".
_COMMAND_SEPARATOR = re.compile(
    r"(?:\s+(?:and(?:\s+then)?|then)\s+|\s*;\s*|,\s*(?:and\s+)?)"
    r"(?=(?:(?:please|can you|could you)\s+)?"
    r"(?:open|launch|start|play|put on|pause|resume|continue|skip|next|previous|"
    r"create|write|overwrite|append|delete)\b)",
    re.IGNORECASE,
)


def route_actions(prompt: str) -> list[Action] | None:
    """Resolve an entire command chain before executing any part of it."""
    text = prompt.strip()
    if not text:
        return None
    # Text after this marker belongs to a file, even if it contains commands.
    content_marker = re.search(r"\b(?:with content|content):", text, re.IGNORECASE)
    command_text = text[:content_marker.start()] if content_marker else text
    boundaries = list(_COMMAND_SEPARATOR.finditer(command_text))
    clauses = []
    start = 0
    for boundary in boundaries:
        clauses.append(text[start:boundary.start()].strip())
        start = boundary.end()
    clauses.append(text[start:].strip())
    actions = []
    for clause in clauses:
        action = route_action(clause)
        if action is None:
            return None
        actions.append(action)
    return actions
