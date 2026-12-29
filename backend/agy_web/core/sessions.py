from __future__ import annotations

import asyncio
import os
import re
from dataclasses import asdict, dataclass

from ..config import detect_agy_bin

_ROW_RE = re.compile(
    r"^([0-9a-fA-F-]{36})\s+([\d.]+\s+\S+)\s+(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2})\s+(\S+)\s+(.*)$"
)


@dataclass
class ConversationInfo:
    id: str
    size: str
    modified: str
    status: str
    title: str

    def to_dict(self, is_running: bool = False) -> dict:
        data = asdict(self)
        data["is_running"] = is_running
        return data


def _build_env() -> dict[str, str]:
    env = os.environ.copy()
    extra_paths = [
        os.path.expanduser("~/.local/bin"),
        "/opt/homebrew/bin",
        "/usr/local/bin",
    ]
    current_path = env.get("PATH", "")
    env["PATH"] = ":".join(extra_paths + ([current_path] if current_path else []))
    return env


def parse_conversations_output(raw: str) -> list[ConversationInfo]:
    """Parse `agy conversations list` stdout and sort newest-first by modified timestamp."""
    items: list[ConversationInfo] = []
    for raw_line in raw.splitlines():
        match = _ROW_RE.match(raw_line.strip())
        if not match:
            continue
        conv_id, size, modified, status, title = match.groups()
        items.append(
            ConversationInfo(
                id=conv_id,
                size=size,
                modified=modified,
                status=status,
                title=title.strip() or "(untitled)",
            )
        )
    items.sort(key=lambda c: c.modified, reverse=True)
    return items


async def list_conversations(agy_bin: str = "") -> list[ConversationInfo]:
    """Run `agy conversations list --limit 0 --sort age` and return newest-first list."""
    binary = detect_agy_bin(agy_bin)
    proc = await asyncio.create_subprocess_exec(
        binary,
        "conversations",
        "list",
        "--limit",
        "0",
        "--sort",
        "age",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=_build_env(),
    )
    stdout, stderr = await proc.communicate()
    if proc.returncode != 0:
        err = stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"agy conversations list gagal (exit {proc.returncode}): {err}")

    return parse_conversations_output(stdout.decode("utf-8", errors="replace"))
