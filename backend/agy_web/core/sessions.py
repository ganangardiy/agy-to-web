from __future__ import annotations

import asyncio
import re
import time
from dataclasses import asdict, dataclass

from .cli_exec import run_agy_command
from .history import first_user_message_preview

_ROW_RE = re.compile(
    r"^([0-9a-fA-F-]{36})\s+([\d.]+\s+\S+)\s+(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2})\s+(\S+)\s+(.*)$"
)
_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)

_SESSIONS_TTL_SECONDS = 10.0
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
    Run `agy conversations list --limit 0 --sort age` with single-flight locking,
    short TTL caching, and stale-cache fallback on timeout/error.
    Empty ghost `(untitled)` sessions with no transcript are filtered out by default.
    """
    global _sessions_cache
    now = time.time()
    cached_at, cached_items = _sessions_cache
    if not force_refresh and cached_items and (now - cached_at) < _SESSIONS_TTL_SECONDS:
        items = cached_items
    else:
        async with _get_lock():
            # Double-check cache after acquiring single-flight lock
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

    # Optimistically drop deleted session from cache and force refresh on next read
    _, cached_items = _sessions_cache
    _sessions_cache = (0.0, [c for c in cached_items if c.id != conversation_id])
    return output
