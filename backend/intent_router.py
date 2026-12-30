"""JSON-configured deterministic router for unambiguous action-only requests."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path


ROUTES_FILE = Path(__file__).with_name("action_routes.json")
APP_INDEX = Path(__file__).resolve().parents[1] / "tools" / "app_index.json"
COMMAND_WORDS = ("open", "launch", "start", "play", "pause", "resume", "continue",
                 "skip", "next", "previous", "create", "write", "overwrite", "append",
                 "delete", "search", "put")


def _distance(a: str, b: str) -> int:
    """Edit distance including adjacent swapped letters."""
    rows = [list(range(len(b) + 1))]
    for i, left in enumerate(a, 1):
        row = [i]
        for j, right in enumerate(b, 1):
            cost = min(row[j - 1] + 1, rows[-1][j] + 1, rows[-1][j - 1] + (left != right))
            if i > 1 and j > 1 and left == b[j - 2] and a[i - 2] == right:
                cost = min(cost, rows[-2][j - 2] + 1)
            row.append(cost)
        rows.append(row)
    return rows[-1][-1]


def _correct_word(word: str, choices) -> str:
    lower = word.lower()
    if lower in choices:
        return word
    if len(lower) < 4:
        return word
    ranked = sorted((_distance(lower, choice), choice) for choice in choices)
    limit = 2 if len(lower) >= 8 else 1
    if ranked and ranked[0][0] <= limit and (len(ranked) == 1 or ranked[0][0] < ranked[1][0]):
        return ranked[0][1]
    return word


def _normalize_commands(text: str) -> str:
    # Only correct words in command positions. Preserve queries, paths and content.
    marker = re.search(r"\b(?:with content|content):", text, re.I)
    suffix = text[marker.start():] if marker else ""
    if marker:
        text = text[:marker.start()]
    prefix = r"(?:(?:please|can you|could you)\s+)*"
    def command(match):
        return match.group(1) + _correct_word(match.group(2), COMMAND_WORDS)
    text = re.sub(r"(^" + prefix + r")(\w+)", command, text, count=1, flags=re.I)
    text = re.sub(
        r"((?:\s+(?:and(?:\s+then)?|then)\s+|;\s*|,\s*(?:and\s+)?)" + prefix + r")(\w+)",
        command, text, flags=re.I,
    )
    text = re.sub(r"(\b(?:on|in)\s+)([a-z]+)(?=[.!?]*\s*(?:$|;|,|\band\b|\bthen\b))",
                  lambda m: m.group(1) + _correct_word(m.group(2), ("spotify",)), text, flags=re.I)
    text = re.sub(r"(^" + prefix + r")([a-z]+)(?=\s+(?:pause|resume|continue|next|previous|skip)\b)",
                  lambda m: m.group(1) + _correct_word(m.group(2), ("spotify",)), text, flags=re.I)
    text = re.sub(r"(\b(?:create|write|overwrite|append|delete)\s+(?:(?:a|the|to)\s+)*)(\w+)",
                  lambda m: m.group(1) + _correct_word(m.group(2), ("file", "folder", "directory")), text, flags=re.I)
    return text + suffix


def _correct_app_targets(target: str) -> str:
    try:
        index = json.loads(APP_INDEX.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return target
    aliases = {}
    for name, data in index.items():
        for alias in [name, *data.get("aliases", [])]:
            normalized = alias.lower().replace(" ", "")
            if len(normalized) >= 5:
                aliases.setdefault(normalized, set()).add(name)
    def correct(part):
        key = part.strip().lower().replace(" ", "")
        if not key.isalpha() or key in aliases:
            return part
        ranked = sorted((_distance(key, alias), alias) for alias in aliases)
        if not ranked or ranked[0][0] > (2 if len(key) >= 8 else 1):
            return part
        best = set().union(*(aliases[alias] for distance, alias in ranked if distance == ranked[0][0]))
        return next(iter(best)) if len(best) == 1 else part
    return "".join(correct(part) if i % 2 == 0 else part
                   for i, part in enumerate(re.split(r"(\s+and\s+|,)", target, flags=re.I)))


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
    text = _normalize_commands(prompt.strip())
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
        if route["tool"] == "launch_app" and "target" in arguments:
            arguments["target"] = _correct_app_targets(arguments["target"])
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
    text = _normalize_commands(prompt.strip())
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
