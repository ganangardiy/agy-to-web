from __future__ import annotations

import mimetypes
import os
from pathlib import Path
from typing import Any, Optional

_IGNORED_PREFIXES = (".system_generated", ".")
_TEXT_EXTENSIONS = {
    ".md", ".txt", ".json", ".yaml", ".yml", ".py", ".ts", ".tsx",
    ".js", ".jsx", ".css", ".html", ".sh", ".toml", ".ini", ".log",
}
_IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg"}


def _conv_brain_root(conversation_id: str, brain_dir: str) -> Optional[Path]:
    if not conversation_id or "/" in conversation_id or "\\" in conversation_id or ".." in conversation_id:
        return None
    root = Path(os.path.expanduser(brain_dir)).resolve()
    conv_path = (root / conversation_id).resolve()
    if conv_path.parent != root or not conv_path.is_dir():
        return None
    return conv_path


def list_artifacts(
    conversation_id: str,
    brain_dir: str = "~/.gemini/antigravity-cli/brain",
) -> list[dict[str, Any]]:
    conv_root = _conv_brain_root(conversation_id, brain_dir)
    if conv_root is None:
        return []

    items: list[dict[str, Any]] = []
    for dirpath, dirnames, filenames in os.walk(conv_root):
        dirnames[:] = [d for d in dirnames if not d.startswith(_IGNORED_PREFIXES)]
        for fname in filenames:
            if fname.startswith(".") or fname.endswith(".metadata.json"):
                continue
            full_path = Path(dirpath) / fname
            rel_path = full_path.relative_to(conv_root).as_posix()
            try:
                stat = full_path.stat()
            except OSError:
                continue
            ext = full_path.suffix.lower()
            kind = "image" if ext in _IMAGE_EXTENSIONS else ("text" if ext in _TEXT_EXTENSIONS else "binary")
            items.append(
                {
                    "path": rel_path,
                    "name": fname,
                    "size": stat.st_size,
                    "modified": int(stat.st_mtime),
                    "kind": kind,
                }
            )

    items.sort(key=lambda x: x["modified"], reverse=True)
    return items


def resolve_artifact_file(
    conversation_id: str,
    relative_path: str,
    brain_dir: str = "~/.gemini/antigravity-cli/brain",
) -> Optional[tuple[Path, str]]:
    conv_root = _conv_brain_root(conversation_id, brain_dir)
    if conv_root is None or not relative_path:
        return None
    target = (conv_root / relative_path).resolve()
    try:
        target.relative_to(conv_root)
    except ValueError:
        return None
    if not target.is_file():
        return None
    mime, _ = mimetypes.guess_type(str(target))
    return target, (mime or "application/octet-stream")
