from __future__ import annotations

import asyncio
import json
import logging
import os
import signal
import socket
import time
from pathlib import Path
from typing import Any, Optional

from .ansi import clean_terminal_output
from .cli_exec import run_agy_command, run_agy_daemon_command

logger = logging.getLogger("agy-to-web")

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


def _daemon_dir(brain_dir: str = "~/.gemini/antigravity-cli/brain") -> Path:
    return Path(os.path.expanduser(brain_dir)).parent / "daemon"


def _read_daemon_info(brain_dir: str = "~/.gemini/antigravity-cli/brain") -> Optional[dict[str, Any]]:
    info_path = _daemon_dir(brain_dir) / "cli-server.json"
    if not info_path.is_file():
        return None
    try:
        return json.loads(info_path.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return None


def _is_pid_alive(pid: int) -> bool:
    if pid <= 1:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _is_agy_process(pid: int) -> bool:
    """Best-effort check that PID belongs to an `agy` binary before force-killing."""
    cmdline_path = Path(f"/proc/{pid}/cmdline")
    if not cmdline_path.is_file():
        return True  # Non-Linux fallback (macOS)
    try:
        raw = cmdline_path.read_bytes().decode("utf-8", errors="replace").lower()
        return "agy" in raw or "antigravity" in raw
    except OSError:
        return False


def _is_tcp_port_open(port: int, host: str = "127.0.0.1", timeout: float = 0.8) -> bool:
    if port <= 0:
        return False
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def fast_probe_agy_server(brain_dir: str = "~/.gemini/antigravity-cli/brain") -> tuple[bool, str]:
    """
    Zero-spawn (<2ms) health check for `agy server` using `daemon/cli-server.json`:
    verifies both that the recorded PID is alive AND that its local TCP port accepts connections.
    """
    info = _read_daemon_info(brain_dir)
    if not info:
        return False, "no daemon metadata (cli-server.json missing)"
    pid = int(info.get("pid") or 0)
    port = int(info.get("port") or 0)
    if not _is_pid_alive(pid):
        return False, f"stale daemon pid {pid} is not alive"
    if not _is_tcp_port_open(port):
        return False, f"daemon pid {pid} is alive but port {port} is unreachable"
    return True, f"running (pid={pid}, port={port})"


async def _cleanup_stuck_daemon(brain_dir: str = "~/.gemini/antigravity-cli/brain") -> str:
    """Terminate an unreachable/stuck `agy server` PID and remove stale daemon lock/json files."""
    daemon_dir = _daemon_dir(brain_dir)
    notes: list[str] = []
    pids_to_kill: set[int] = set()

    info = _read_daemon_info(brain_dir)
    if info and isinstance(info.get("pid"), int) and info["pid"] > 1:
        pids_to_kill.add(info["pid"])

    lock_path = daemon_dir / "cli-server.lock"
    if lock_path.is_file():
        try:
            lock_txt = lock_path.read_text(encoding="utf-8", errors="replace").strip()
            if lock_txt.isdigit():
                pids_to_kill.add(int(lock_txt))
        except OSError:
            pass

    for pid in pids_to_kill:
        if _is_pid_alive(pid) and _is_agy_process(pid):
            try:
                os.kill(pid, signal.SIGTERM)
                notes.append(f"SIGTERM sent to stuck agy server pid {pid}")
            except OSError:
                pass

    if pids_to_kill:
        await asyncio.sleep(1.5)
        for pid in pids_to_kill:
            if _is_pid_alive(pid) and _is_agy_process(pid):
                try:
                    os.kill(pid, signal.SIGKILL)
                    notes.append(f"SIGKILL sent to stuck agy server pid {pid}")
                except OSError:
                    pass
        await asyncio.sleep(0.5)

    for fname in ("cli-server.json", "cli-server.lock"):
        fpath = daemon_dir / fname
        if fpath.is_file():
            try:
                fpath.unlink()
                notes.append(f"removed stale {fname}")
            except OSError:
                pass

    return "; ".join(notes)


async def _wait_for_server_ready(
    brain_dir: str = "~/.gemini/antigravity-cli/brain",
    timeout: float = 10.0,
) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        ok, _ = fast_probe_agy_server(brain_dir)
        if ok:
            return True
        await asyncio.sleep(0.5)
    return False


async def manage_agy_server(
    action: str,
    agy_bin: str = "",
    brain_dir: str = "~/.gemini/antigravity-cli/brain",
) -> dict[str, Any]:
    """
    Reliably start, restart, or force-restart `agy server` without pipe-inheritance hangs.
    Automatically escalates (cleanup stale PID/lock + fresh `agy server start`) if the server
    is stuck or unreachable.
    """
    global _status_cache
    if action not in ("start", "restart", "force_restart"):
        raise ValueError(f"Unsupported server action: {action}")

    async with _get_lock("server_control"):
        logs: list[str] = []
        rc = 0

        if action == "start":
            rc, out = await run_agy_daemon_command(agy_bin, ["server", "start"], timeout=30.0)
            if out:
                logs.append(out)
            if not await _wait_for_server_ready(brain_dir, timeout=6.0):
                # Escalate: stuck PID/lock may be blocking start
                cleanup_note = await _cleanup_stuck_daemon(brain_dir)
                if cleanup_note:
                    logs.append(f"Recovery cleanup: {cleanup_note}")
                rc, out2 = await run_agy_daemon_command(agy_bin, ["server", "start"], timeout=30.0)
                if out2:
                    logs.append(out2)
                await _wait_for_server_ready(brain_dir, timeout=8.0)

        elif action == "restart":
            is_up, _ = fast_probe_agy_server(brain_dir)
            if not is_up:
                # Server is already down/unreachable -> clean stale lock and start fresh
                cleanup_note = await _cleanup_stuck_daemon(brain_dir)
                if cleanup_note:
                    logs.append(f"Recovery cleanup: {cleanup_note}")
                rc, out = await run_agy_daemon_command(agy_bin, ["server", "start"], timeout=30.0)
                if out:
                    logs.append(out)
                await _wait_for_server_ready(brain_dir, timeout=8.0)
            else:
                rc, out = await run_agy_daemon_command(agy_bin, ["server", "restart"], timeout=35.0)
                if out:
                    logs.append(out)
                await _wait_for_server_ready(brain_dir, timeout=8.0)

        elif action == "force_restart":
            rc, out = await run_agy_daemon_command(agy_bin, ["server", "restart", "--force"], timeout=35.0)
            if out:
                logs.append(out)
            if rc != 0 or not await _wait_for_server_ready(brain_dir, timeout=6.0):
                # Hard fallback: kill stuck agy server PID, clear stale lock/json, start fresh
                cleanup_note = await _cleanup_stuck_daemon(brain_dir)
                if cleanup_note:
                    logs.append(f"Hard recovery: {cleanup_note}")
                rc, out2 = await run_agy_daemon_command(agy_bin, ["server", "start"], timeout=30.0)
                if out2:
                    logs.append(out2)
                await _wait_for_server_ready(brain_dir, timeout=10.0)

        _status_cache = (0.0, None)
        new_status = await get_agy_server_status(agy_bin, force_refresh=True)
        ok = bool(new_status["running"])
        return {
            "ok": ok,
            "exit_code": 0 if ok else (rc or 1),
            "action": action,
            "output": "\n".join(logs).strip() or new_status.get("output", ""),
            "agy_server": new_status,
        }


async def ensure_agy_server_running(
    agy_bin: str = "",
    brain_dir: str = "~/.gemini/antigravity-cli/brain",
) -> tuple[bool, str]:
    """
    Fast check (~1ms) that `agy server` is alive and reachable; if not,
    automatically triggers recovery (`start` with stale-lock escalation).
    """
    ok, reason = fast_probe_agy_server(brain_dir)
    if ok:
        return True, reason

    logger.warning("agy server unhealthy (%s); attempting automatic recovery...", reason)
    res = await manage_agy_server("force_restart", agy_bin=agy_bin, brain_dir=brain_dir)
    if res["ok"]:
        logger.info("agy server recovered automatically.")
        return True, res.get("output", "recovered")
    logger.error("agy server auto-recovery failed: %s", res.get("output", ""))
    return False, res.get("output", "recovery failed")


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
