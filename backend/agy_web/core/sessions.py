from __future__ import annotations

import asyncio
import os
import re
import sqlite3
import time
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

from .cli_exec import run_agy_command
from .history import first_user_message_preview

_ROW_RE = re.compile(
    r"^([0-9a-fA-F-]{36})\s+([\d.]+\s+\S+)\s+(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2})\s+(\S+)\s+(.*)$"
)
_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)

_SESSIONS_TTL_SECONDS = 5.0
_sessions_cache: tuple[float, list["ConversationInfo"]] = (0.0, [])
_loop_locks: dict[int, asyncio.Lock] = {}


def _get_lock() -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    key = id(loop)
    lock = _loop_locks.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _loop_locks[key] = lock
    return lock


def invalidate_sessions_cache() -> None:
    global _sessions_cache
    _sessions_cache = (0.0, _sessions_cache[1])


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


def _format_size(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    if num_bytes < 1024 * 1024 * 1024:
        return f"{num_bytes / (1024 * 1024):.1f} MB"
    return f"{num_bytes / (1024 * 1024 * 1024):.1f} GB"


def _list_conversations_from_sqlite(brain_dir: str) -> Optional[list[ConversationInfo]]:
    """
    Ultra-fast (~2ms, zero subprocess, zero RAM spike) session reader using
    Antigravity CLI's read-only `conversation_summaries.db` + `conversations/*.db`.
    Returns None if the local store isn't present so callers fall back to the CLI.
    """
    root = Path(os.path.expanduser(brain_dir)).parent
    db_path = root / "conversation_summaries.db"
    conv_dir = root / "conversations"
    if not db_path.is_file() or not conv_dir.is_dir():
        return None

    try:
        conv_files: dict[str, tuple[int, float]] = {}
        with os.scandir(conv_dir) as entries:
            for entry in entries:
                name = entry.name
                if not name.endswith(".db"):
                    continue
                cid = name[:-3]
                if not _UUID_RE.match(cid):
                    continue
                try:
                    st = entry.stat()
                    conv_files[cid] = (st.st_size, st.st_mtime)
                except OSError:
                    continue

        if not conv_files:
            return []

        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=1.5)
        try:
            rows = conn.execute(
                """
                SELECT conversation_id, title, status, non_top_level, parent_conversation_id
                FROM conversation_summaries
                """
            ).fetchall()
        finally:
            conn.close()
    except Exception:
        return None

    meta_by_id: dict[str, tuple[str, str, int, str]] = {}
    for cid, title, status, non_top_level, parent_id in rows:
        meta_by_id[str(cid)] = (
            str(title or "").strip(),
            str(status or "").upper(),
            int(non_top_level or 0),
            str(parent_id or "").strip(),
        )

    items: list[tuple[float, ConversationInfo]] = []
    for cid, (size_bytes, mtime) in conv_files.items():
        meta = meta_by_id.get(cid)
        if meta is not None:
            title, raw_status, non_top_level, parent_id = meta
            if non_top_level != 0 or parent_id:
                continue
            status = "active" if "RUNNING" in raw_status else "idle"
        else:
            title = ""
            status = "idle"

        modified = datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M")
        items.append(
            (
                mtime,
                ConversationInfo(
                    id=cid,
                    size=_format_size(size_bytes),
                    modified=modified,
                    status=status,
                    title=title or "(untitled)",
                ),
            )
        )

    items.sort(key=lambda pair: pair[0], reverse=True)
    return [info for _, info in items]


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


async def list_conversations(
    agy_bin: str = "",
    force_refresh: bool = False,
    brain_dir: str = "~/.gemini/antigravity-cli/brain",
    include_empty_untitled: bool = False,
    running_ids: set[str] | None = None,
) -> list[ConversationInfo]:
    """
    List saved conversations newest-first.
    Uses the ultra-fast read-only SQLite summary store when available (~2ms, zero subprocess),
    falling back to `agy conversations list --limit 0 --sort age` with single-flight locking.
    Empty ghost `(untitled)` sessions with no explicit user messages are filtered out by default.
    """
    global _sessions_cache
    now = time.time()
    cached_at, cached_items = _sessions_cache
    if not force_refresh and cached_items and (now - cached_at) < _SESSIONS_TTL_SECONDS:
        items = cached_items
    else:
        fast_items = _list_conversations_from_sqlite(brain_dir)
        if fast_items is not None:
            items = fast_items
            _sessions_cache = (time.time(), items)
        else:
            async with _get_lock():
                now = time.time()
                cached_at, cached_items = _sessions_cache
                if not force_refresh and cached_items and (now - cached_at) < _SESSIONS_TTL_SECONDS:
                    items = cached_items
                else:
                    rc, stdout, stderr = await run_agy_command(
                        agy_bin,
                        ["conversations", "list", "--limit", "0", "--sort", "age"],
                        timeout=45.0,
                        clean_ansi=False,
                    )
                    if rc != 0:
                        if cached_items:
                            items = cached_items
                        else:
                            raise RuntimeError(f"agy conversations list failed (exit {rc}): {stderr.strip()}")
                    else:
                        items = parse_conversations_output(stdout)
                        _sessions_cache = (time.time(), items)

    if include_empty_untitled:
        return items

    active_runs = running_ids or set()
    cleaned: list[ConversationInfo] = []
    for c in items:
        is_untitled = c.title.strip().lower() in ("", "(untitled)", "untitled")
        if not is_untitled:
            cleaned.append(c)
            continue

        preview = first_user_message_preview(c.id, brain_dir)
        if preview:
            cleaned.append(
                ConversationInfo(
                    id=c.id,
                    size=c.size,
                    modified=c.modified,
                    status=c.status,
                    title=preview,
                )
            )
        elif c.id in active_runs:
            cleaned.append(
                ConversationInfo(
                    id=c.id,
                    size=c.size,
                    modified=c.modified,
                    status=c.status,
                    title="New chat",
                )
            )
    return cleaned


def is_valid_conversation_id(conversation_id: str) -> bool:
    return bool(_UUID_RE.match(conversation_id or ""))


async def delete_conversation(conversation_id: str, agy_bin: str = "") -> str:
    """Delete a saved conversation via `agy conversations clean --yes <id>`."""
    global _sessions_cache
    if not is_valid_conversation_id(conversation_id):
        raise ValueError("Invalid conversation ID.")

    rc, stdout, stderr = await run_agy_command(
        agy_bin,
        ["conversations", "clean", "--yes", conversation_id],
        timeout=45.0,
    )
    output = (stdout + "\n" + stderr).strip()
    if rc != 0:
        raise RuntimeError(f"Failed to delete conversation (exit {rc}): {output}")

    _, cached_items = _sessions_cache
    _sessions_cache = (0.0, [c for c in cached_items if c.id != conversation_id])
    return output
