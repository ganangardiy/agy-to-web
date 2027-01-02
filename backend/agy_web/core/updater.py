from __future__ import annotations

import asyncio
import logging
import os
import shutil
import signal
import sys
import time
from pathlib import Path
from typing import Any

from ..config import project_root

logger = logging.getLogger("agy-to-web")

_UPDATE_CHECK_TTL = 300.0
_update_cache: tuple[float, dict[str, Any] | None] = (0.0, None)
_locks: dict[tuple[int, str], asyncio.Lock] = {}


def _get_lock(name: str) -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    key = (id(loop), name)
    lock = _locks.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _locks[key] = lock
    return lock


async def _run_cmd(
    args: list[str],
    cwd: Path,
    timeout: float = 30.0,
) -> tuple[int, str]:
    proc = await asyncio.create_subprocess_exec(
        *args,
        cwd=str(cwd),
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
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
        return 124, f"Command timed out after {int(timeout)}s"

    out = (stdout_b or b"").decode("utf-8", errors="replace").strip()
    err = (stderr_b or b"").decode("utf-8", errors="replace").strip()
    combined = "\n".join(p for p in (out, err) if p).strip()
    return proc.returncode or 0, combined


async def get_update_status(
    repo_dir: Path | None = None,
    fetch_remote: bool = False,
) -> dict[str, Any]:
    """Inspect local git state and optionally fetch `origin` to check for available updates."""
    global _update_cache
    root = repo_dir or project_root()
    if not (root / ".git").exists():
        return {
            "is_git_repo": False,
            "current_commit": "",
            "latest_commit": "",
            "branch": "",
            "behind": 0,
            "update_available": False,
            "dirty": False,
            "commits": [],
            "error": "Not a git repository.",
        }

    cached_at, cached_val = _update_cache
    if (
        not fetch_remote
        and repo_dir is None
        and cached_val is not None
        and (time.time() - cached_at) < _UPDATE_CHECK_TTL
    ):
        return cached_val

    async with _get_lock("update_check"):
        cached_at, cached_val = _update_cache
        if (
            not fetch_remote
            and repo_dir is None
            and cached_val is not None
            and (time.time() - cached_at) < _UPDATE_CHECK_TTL
        ):
            return cached_val

        _, branch = await _run_cmd(["git", "rev-parse", "--abbrev-ref", "HEAD"], root)
        branch = branch.strip() or "main"
        _, current_commit = await _run_cmd(["git", "rev-parse", "--short", "HEAD"], root)
        _, porcelain = await _run_cmd(["git", "status", "--porcelain"], root)
        dirty = bool(porcelain.strip())

        fetch_error = ""
        if fetch_remote:
            rc_fetch, out_fetch = await _run_cmd(
                ["git", "fetch", "--quiet", "origin", branch],
                root,
                timeout=20.0,
            )
            if rc_fetch != 0:
                fetch_error = out_fetch or f"git fetch failed (exit {rc_fetch})"

        remote_ref = f"origin/{branch}"
        rc_rev, latest_commit = await _run_cmd(["git", "rev-parse", "--short", remote_ref], root)
        if rc_rev != 0:
            latest_commit = current_commit

        rc_cnt, behind_str = await _run_cmd(
            ["git", "rev-list", "--count", f"HEAD..{remote_ref}"],
            root,
        )
        behind = int(behind_str) if rc_cnt == 0 and behind_str.isdigit() else 0

        commits: list[str] = []
        if behind > 0:
            rc_log, log_out = await _run_cmd(
                ["git", "log", f"HEAD..{remote_ref}", "--oneline", "-n", "8"],
                root,
            )
            if rc_log == 0 and log_out:
                commits = [line.strip() for line in log_out.splitlines() if line.strip()]

        result = {
            "is_git_repo": True,
            "branch": branch,
            "current_commit": current_commit.strip(),
            "latest_commit": latest_commit.strip(),
            "behind": behind,
            "update_available": behind > 0,
            "dirty": dirty,
            "commits": commits,
            "error": fetch_error,
        }
        if repo_dir is None:
            _update_cache = (time.time(), result)
        return result


def _schedule_self_restart(delay_seconds: float = 1.2) -> None:
    """Trigger graceful shutdown via SIGTERM so systemd restarts the updated process."""
    loop = asyncio.get_running_loop()

    def _terminate() -> None:
        logger.info("Sending SIGTERM to self (pid=%d) for post-update restart...", os.getpid())
        os.kill(os.getpid(), signal.SIGTERM)

    loop.call_later(delay_seconds, _terminate)


async def perform_update(
    repo_dir: Path | None = None,
    restart_self: bool = True,
) -> dict[str, Any]:
    """
    Fast-forward pull from `origin/<branch>`, reinstall Python package if `pyproject.toml`
    changed, rebuild frontend if `frontend/` changed, and optionally trigger graceful self-restart.
    """
    global _update_cache
    root = repo_dir or project_root()

    async with _get_lock("update_apply"):
        status = await get_update_status(repo_dir=root, fetch_remote=True)
        if not status["is_git_repo"]:
            return {"ok": False, "updated": False, "message": "Not a git repository."}
        if status["error"]:
            return {"ok": False, "updated": False, "message": status["error"]}
        if status["dirty"]:
            return {
                "ok": False,
                "updated": False,
                "message": "Local uncommitted changes detected. Commit or stash them before updating.",
            }
        if not status["update_available"]:
            return {
                "ok": True,
                "updated": False,
                "restarting": False,
                "current_commit": status["current_commit"],
                "message": "Already up to date.",
            }

        branch = status["branch"]
        remote_ref = f"origin/{branch}"
        _, diff_out = await _run_cmd(["git", "diff", "--name-only", f"HEAD..{remote_ref}"], root)
        changed_files = [f.strip() for f in diff_out.splitlines() if f.strip()]

        steps: list[str] = []
        rc_pull, out_pull = await _run_cmd(
            ["git", "pull", "--ff-only", "origin", branch],
            root,
            timeout=30.0,
        )
        if rc_pull != 0:
            return {
                "ok": False,
                "updated": False,
                "message": f"git pull failed: {out_pull}",
            }
        steps.append(f"Pulled {status['behind']} commit(s) to {status['latest_commit']}.")

        if any(f == "pyproject.toml" for f in changed_files):
            pip_bin = root / ".venv" / "bin" / "pip"
            pip_cmd = [str(pip_bin)] if pip_bin.is_file() else [sys.executable, "-m", "pip"]
            rc_pip, out_pip = await _run_cmd([*pip_cmd, "install", "-e", ".", "-q"], root, timeout=180.0)
            if rc_pip != 0:
                return {"ok": False, "updated": True, "message": f"pip install failed: {out_pip}"}
            steps.append("Updated Python dependencies.")

        frontend_changed = any(f.startswith("frontend/") for f in changed_files)
        if frontend_changed:
            frontend_dir = root / "frontend"
            if frontend_dir.is_dir() and shutil.which("npm"):
                if any(f in ("frontend/package.json", "frontend/package-lock.json") for f in changed_files):
                    rc_ni, out_ni = await _run_cmd(
                        ["npm", "install", "--no-audit", "--no-fund"],
                        frontend_dir,
                        timeout=180.0,
                    )
                    if rc_ni != 0:
                        return {"ok": False, "updated": True, "message": f"npm install failed: {out_ni}"}
                rc_build, out_build = await _run_cmd(["npm", "run", "build"], frontend_dir, timeout=180.0)
                if rc_build != 0:
                    return {"ok": False, "updated": True, "message": f"Frontend build failed: {out_build}"}
                steps.append("Rebuilt frontend bundle.")

        _, new_commit = await _run_cmd(["git", "rev-parse", "--short", "HEAD"], root)
        _update_cache = (0.0, None)

        if restart_self:
            _schedule_self_restart(1.2)
            steps.append("Restarting service...")

        return {
            "ok": True,
            "updated": True,
            "restarting": restart_self,
            "current_commit": new_commit.strip(),
            "message": " ".join(steps),
        }
