from __future__ import annotations

import asyncio
import os
import time
from typing import Any

from ..config import detect_agy_bin
from .ansi import clean_terminal_output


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


async def _run_agy_cmd(agy_bin: str, args: list[str], timeout: float = 15.0) -> tuple[int, str]:
    binary = detect_agy_bin(agy_bin)
    proc = await asyncio.create_subprocess_exec(
        binary,
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=_build_env(),
    )
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        proc.kill()
        return 124, "Command timed out"

    combined = (stdout or b"").decode("utf-8", errors="replace")
    err = (stderr or b"").decode("utf-8", errors="replace")
    text = clean_terminal_output((combined + "\n" + err).strip()).strip()
    return proc.returncode or 0, text


async def get_agy_server_status(agy_bin: str = "") -> dict[str, Any]:
    rc, output = await _run_agy_cmd(agy_bin, ["server", "status"])
    running = rc == 0 and "status: running" in output.lower()
    return {
        "running": running,
        "exit_code": rc,
        "output": output,
    }


async def get_agy_usage(agy_bin: str = "") -> dict[str, Any]:
    rc, output = await _run_agy_cmd(agy_bin, ["usage"])
    return {
        "ok": rc == 0,
        "exit_code": rc,
        "output": output,
    }


_models_cache: tuple[float, list[dict[str, str]]] = (0.0, [])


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


async def list_agy_models(agy_bin: str = "", force_refresh: bool = False) -> list[dict[str, str]]:
    global _models_cache
    cached_at, cached_items = _models_cache
    if not force_refresh and cached_items and (time.time() - cached_at) < 300:
        return cached_items
    rc, output = await _run_agy_cmd(agy_bin, ["models"], timeout=20.0)
    if rc != 0:
        if cached_items:
            return cached_items
        raise RuntimeError(f"agy models failed (exit {rc}): {output}")
    parsed = parse_models_output(output)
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
