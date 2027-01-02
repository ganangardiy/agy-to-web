from __future__ import annotations

import asyncio
import os
import tempfile
from typing import Optional

from ..config import detect_agy_bin
from .ansi import clean_terminal_output

_SEMAPHORE_LIMIT = max(1, int(os.getenv("AGY_CLI_CONCURRENCY", "1")))
_loop_semaphores: dict[int, asyncio.Semaphore] = {}


def get_cli_semaphore() -> asyncio.Semaphore:
    """Return a per-event-loop semaphore to prevent concurrent `agy` binary stampedes."""
    loop = asyncio.get_running_loop()
    key = id(loop)
    sem = _loop_semaphores.get(key)
    if sem is None:
        sem = asyncio.Semaphore(_SEMAPHORE_LIMIT)
        _loop_semaphores[key] = sem
    return sem


def build_agy_env() -> dict[str, str]:
    env = os.environ.copy()
    extra_paths = [
        os.path.expanduser("~/.local/bin"),
        "/opt/homebrew/bin",
        "/usr/local/bin",
    ]
    current_path = env.get("PATH", "")
    env["PATH"] = ":".join(extra_paths + ([current_path] if current_path else []))

    # In headless/systemd environments on Linux (no DISPLAY/WAYLAND_DISPLAY), `agy`
    # may fail trying to access a desktop keyring unless SSH_CLIENT is set.
    if (
        not env.get("DISPLAY")
        and not env.get("WAYLAND_DISPLAY")
        and not env.get("SSH_CLIENT")
        and not env.get("SSH_TTY")
    ):
        env["SSH_CLIENT"] = "127.0.0.1 0 22"

    return env


async def run_agy_command(
    agy_bin: str,
    args: list[str],
    timeout: float = 45.0,
    clean_ansi: bool = True,
) -> tuple[int, str, str]:
    """
    Execute a short-lived `agy` metadata command serialized through the global CLI semaphore
    to avoid CPU / disk I/O stampedes on low-core machines.
    Returns `(exit_code, stdout_text, stderr_text)`.
    """
    binary = detect_agy_bin(agy_bin)
    sem = get_cli_semaphore()
    async with sem:
        proc = await asyncio.create_subprocess_exec(
            binary,
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=build_agy_env(),
        )
        try:
            stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except asyncio.TimeoutError:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            try:
                await proc.communicate()
            except Exception:
                pass
            return 124, "", f"Command timed out after {int(timeout)}s"

    out_text = (stdout_b or b"").decode("utf-8", errors="replace")
    err_text = (stderr_b or b"").decode("utf-8", errors="replace")
    if clean_ansi:
        out_text = clean_terminal_output(out_text)
        err_text = clean_terminal_output(err_text)
    return proc.returncode or 0, out_text, err_text


async def run_agy_daemon_command(
    agy_bin: str,
    args: list[str],
    timeout: float = 45.0,
) -> tuple[int, str]:
    """
    Execute daemon-spawning commands (`agy server start|restart|stop`) WITHOUT pipes.
    Writing output to a temp file and waiting on the process avoids the classic Unix
    pipe-inheritance hang where `communicate()` blocks forever because the spawned
    background `agy server` daemon keeps stdout/stderr pipe FDs open.
    """
    binary = detect_agy_bin(agy_bin)
    tmp_path = ""
    try:
        with tempfile.NamedTemporaryFile(prefix="agy-srv-", suffix=".log", delete=False) as tf:
            tmp_path = tf.name

        with open(tmp_path, "wb") as out_f:
            proc = await asyncio.create_subprocess_exec(
                binary,
                *args,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=out_f,
                stderr=out_f,
                env=build_agy_env(),
                start_new_session=True,
            )
            try:
                rc = await asyncio.wait_for(proc.wait(), timeout=timeout)
            except asyncio.TimeoutError:
                try:
                    proc.kill()
                except ProcessLookupError:
                    pass
                try:
                    await proc.wait()
                except Exception:
                    pass
                rc = 124

        try:
            with open(tmp_path, "r", encoding="utf-8", errors="replace") as rf:
                text = clean_terminal_output(rf.read()).strip()
        except OSError:
            text = ""
        if rc == 124 and not text:
            text = f"Command timed out after {int(timeout)}s"
        return rc, text
    finally:
        if tmp_path:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
