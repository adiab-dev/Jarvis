"""Local Claude Code and Codex skill discovery and chat attachments."""
from __future__ import annotations

import base64
import binascii
import io
import json
import os
import re
import uuid
from pathlib import Path, PurePosixPath

import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "backend" / "data" / "jarvis"
MAX_FILE = 10 * 1024 * 1024


def read_skill_file(path: Path) -> tuple[dict, str]:
    text = path.read_text(encoding="utf-8-sig")
    match = re.match(r"\A---\s*\n(.*?)\n---\s*(?:\n|\Z)", text, re.S)
    if not match:
        raise ValueError("SKILL.md must start with YAML front matter.")
    metadata = yaml.safe_load(match.group(1))
    if not isinstance(metadata, dict) or not all(
        isinstance(metadata.get(k), str) and metadata[k].strip() for k in ("name", "description")
    ):
        raise ValueError("A skill needs a name and description.")
    return metadata, text


def skill_catalog() -> dict[str, dict]:
    home = Path.home()
    roots = [ROOT / ".claude/skills", ROOT / ".agents/skills", ROOT / ".codex/skills",
             home / ".claude/skills", home / ".agents/skills", home / ".codex/skills",
             DATA / "skills"]
    if os.environ.get("CODEX_HOME"):
        roots.append(Path(os.environ["CODEX_HOME"]) / "skills")
    found = {}
    for root in roots:
        if not root.is_dir():
            continue
        paths = set(root.glob("*/SKILL.md")) | set(root.glob(".system/*/SKILL.md"))
        for path in sorted(paths):
            try:
                metadata, _ = read_skill_file(path)
            except (OSError, UnicodeError, ValueError, yaml.YAMLError):
                continue
            key = uuid.uuid5(uuid.NAMESPACE_URL, str(path.resolve())).hex
            found[key] = {"id": key, "name": metadata["name"], "description": metadata["description"], "path": path}
    return found


def public_skills():
    return [{k: v for k, v in item.items() if k != "path"} for item in skill_catalog().values()]


def decode_file(encoded: str) -> bytes:
    if len(encoded) > (MAX_FILE + 2) // 3 * 4:
        raise ValueError("Files must be 10 MB or smaller.")
    try:
        data = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error) as error:
        raise ValueError("Invalid file data.") from error
    if len(data) > MAX_FILE:
        raise ValueError("Files must be 10 MB or smaller.")
    return data


def import_skill(files: list[dict]):
    if not files or len(files) > 200:
        raise ValueError("Choose a skill folder containing up to 200 files.")
    prepared = []
    for file in files:
        name = file["name"].replace("\\", "/")
        parts = PurePosixPath(name).parts
        if not parts or name.startswith("/") or any(p in ("..", ".") or ":" in p for p in parts):
            raise ValueError("Invalid skill file name.")
        prepared.append((parts, decode_file(file["data"])))
    roots = [parts for parts, _ in prepared if parts[-1] == "SKILL.md"]
    if not roots:
        raise ValueError("The selected files must contain SKILL.md.")
    main = min(roots, key=len)
    prefix = main[:-1]
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        for parts, data in prepared:
            if parts[:len(prefix)] != prefix or len(parts) <= len(prefix):
                raise ValueError("Select one skill folder at a time.")
            target = folder.joinpath(*parts[len(prefix):])
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        metadata, _ = read_skill_file(folder / "SKILL.md")
        import shutil
        destination = DATA / "skills" / (re.sub(r"[^a-zA-Z0-9_-]", "-", metadata["name"])[:64] + "-" + uuid.uuid4().hex[:8])
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(folder, destination)
    return public_skills()


def save_attachment(name: str, mime: str, encoded: str):
    data = decode_file(encoded)
    identifier = uuid.uuid4().hex
    folder = DATA / "attachments" / identifier
    folder.mkdir(parents=True)
    (folder / "data").write_bytes(data)
    (folder / "meta.json").write_text(json.dumps({"name": name, "mime": mime}), encoding="utf-8")
    return {"id": identifier, "name": name, "mime": mime}


def attachment_content(identifier: str):
    if not re.fullmatch(r"[0-9a-f]{32}", identifier):
        raise ValueError("Invalid attachment ID.")
    folder = DATA / "attachments" / identifier
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    data = (folder / "data").read_bytes()
    name = meta["name"]
    suffix = Path(name).suffix.lower()
    if meta["mime"].startswith("image/") and suffix in {".png", ".jpg", ".jpeg", ".webp"}:
        return f"Image attached: {name}", base64.b64encode(data).decode("ascii")
    if suffix == ".pdf":
        from pypdf import PdfReader
        content = "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(data)).pages)
    elif suffix == ".docx":
        import zipfile
        import xml.etree.ElementTree as ET
        with zipfile.ZipFile(io.BytesIO(data)) as doc:
            root = ET.fromstring(doc.read("word/document.xml"))
        content = " ".join(node.text or "" for node in root.iter() if node.tag.endswith("}t"))
    else:
        try:
            content = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            return f"Attached binary file: {name} (no text preview available)", None
    return f"Attached file {name}:\n{content[:60000]}", None


def read_skill_resource(skill_id: str, resource: str = "SKILL.md") -> str:
    """Read a skill's instructions or a text resource in its folder."""
    skill = skill_catalog().get(skill_id)
    if not skill:
        return "Skill not found."
    root = skill["path"].parent.resolve()
    target = (root / resource).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        return "Resource not found in this skill."
    try:
        return target.read_text(encoding="utf-8-sig")[:60000]
    except (OSError, UnicodeError):
        return "This resource is not readable as text."
