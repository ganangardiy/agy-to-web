from __future__ import annotations

import asyncio
import time
from typing import Any

from .ansi import clean_terminal_output
from .cli_exec import run_agy_command

_STATUS_TTL = 10.0
_USAGE_TTL = 60.0
_MODELS_TTL = 600.0

_status_cache: tuple[float, dict[str, Any] | None] = (0.0, None)
_usage_cache: tuple[float, dict[str, Any] | None] = (0.0, None)
_models_cache: tuple[float, list[dict[str, str]]] = (0.0, [])

_locks: dict[tuple[int, str], asyncio.Lock] = {}


def _get_lock(name: str) -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    key = (id(loop), name)
    lock = _locks.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _locks[key] = lock
    return lock


async def get_agy_server_status(
    agy_bin: str = "",
    force_refresh: bool = False,
) -> dict[str, Any]:
    global _status_cache
    cached_at, cached_val = _status_cache
    if not force_refresh and cached_val is not None and (time.time() - cached_at) < _STATUS_TTL:
        return cached_val

    async with _get_lock("status"):
        cached_at, cached_val = _status_cache
        if not force_refresh and cached_val is not None and (time.time() - cached_at) < _STATUS_TTL:
            return cached_val

        rc, out, err = await run_agy_command(agy_bin, ["server", "status"], timeout=30.0)
        output = (out + "\n" + err).strip()
        if rc == 124 and cached_val is not None:
            return cached_val

        running = rc == 0 and "status: running" in output.lower()
        result = {
            "running": running,
            "exit_code": rc,
            "output": output,
        }
        _status_cache = (time.time(), result)
        return result


async def manage_agy_server(action: str, agy_bin: str = "") -> dict[str, Any]:
    """Run `agy server start`, `agy server restart`, or `agy server restart --force`."""
    global _status_cache
    cmd_map = {
        "start": ["server", "start"],
        "restart": ["server", "restart"],
        "force_restart": ["server", "restart", "--force"],
    }
    args = cmd_map.get(action)
    if args is None:
        raise ValueError(f"Unsupported server action: {action}")

    rc, out, err = await run_agy_command(agy_bin, args, timeout=60.0)
    output = (out + "\n" + err).strip()
    _status_cache = (0.0, None)
    new_status = await get_agy_server_status(agy_bin, force_refresh=True)
    return {
        "ok": rc == 0 and new_status["running"],
        "exit_code": rc,
        "action": action,
        "output": output,
        "agy_server": new_status,
    }


async def get_agy_usage(
    agy_bin: str = "",
    force_refresh: bool = False,
) -> dict[str, Any]:
    global _usage_cache
    cached_at, cached_val = _usage_cache
    if not force_refresh and cached_val is not None and (time.time() - cached_at) < _USAGE_TTL:
        return cached_val

    async with _get_lock("usage"):
        cached_at, cached_val = _usage_cache
        if not force_refresh and cached_val is not None and (time.time() - cached_at) < _USAGE_TTL:
            return cached_val

        rc, out, err = await run_agy_command(agy_bin, ["usage"], timeout=45.0)
        output = (out + "\n" + err).strip()
        if rc != 0 and cached_val is not None:
            return cached_val

        result = {
            "ok": rc == 0,
            "exit_code": rc,
            "output": output,
        }
        if rc == 0:
            _usage_cache = (time.time(), result)
        return result


def parse_models_output(raw: str) -> list[dict[str, str]]:
    """Parse `agy models` stdout into `[{"id": ..., "label": ...}]`."""
    cleaned = clean_terminal_output(raw)
    models: list[dict[str, str]] = []
    seen: set[str] = set()
    for raw_line in cleaned.splitlines():
        line = raw_line.strip()
        if not line or "fetching available models" in line.lower():
            continue
        parts = line.split(None, 1)
        if len(parts) < 2:
            continue
        model_id, label = parts[0].strip(), parts[1].strip()
        if not model_id or " " in model_id or model_id in seen:
            continue
        if not all(ch.isalnum() or ch in "-_." for ch in model_id):
            continue
        seen.add(model_id)
        models.append({"id": model_id, "label": label})
    return models


async def list_agy_models(
    agy_bin: str = "",
    force_refresh: bool = False,
) -> list[dict[str, str]]:
    global _models_cache
    cached_at, cached_items = _models_cache
    if not force_refresh and cached_items and (time.time() - cached_at) < _MODELS_TTL:
        return cached_items

    async with _get_lock("models"):
        cached_at, cached_items = _models_cache
        if not force_refresh and cached_items and (time.time() - cached_at) < _MODELS_TTL:
            return cached_items

        rc, out, err = await run_agy_command(agy_bin, ["models"], timeout=45.0)
        output = (out + "\n" + err).strip()
        if rc != 0:
            if cached_items:
                return cached_items
            raise RuntimeError(f"agy models failed (exit {rc}): {output}")

        parsed = parse_models_output(output)
        if parsed:
            _models_cache = (time.time(), parsed)
        return parsed


def format_uptime(started_at: float) -> str:
    elapsed = max(0, int(time.time() - started_at))
    days, rem = divmod(elapsed, 86400)
    hours, rem = divmod(rem, 3600)
    mins, secs = divmod(rem, 60)
    parts: list[str] = []
    if days:
        parts.append(f"{days}d")
    if hours:
        parts.append(f"{hours}h")
    if mins:
        parts.append(f"{mins}m")
    parts.append(f"{secs}s")
    return " ".join(parts)
