from __future__ import annotations

import os
import secrets
import shutil
import socket
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv


def detect_agy_bin(configured: str = "") -> str:
    """Resolve the `agy` binary path from config, PATH, or common install locations."""
    if configured.strip():
        return os.path.expanduser(configured.strip())

    found = shutil.which("agy")
    if found:
        return found

    candidates = [
        Path.home() / ".local" / "bin" / "agy",
        Path("/opt/homebrew/bin/agy"),
        Path("/usr/local/bin/agy"),
    ]
    for candidate in candidates:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return str(Path.home() / ".local" / "bin" / "agy")


def project_root() -> Path:
    """Return repository root directory."""
    return Path(__file__).resolve().parents[2]


@dataclass
class WebConfig:
    host: str = "0.0.0.0"
    port: int = 8797
    auth_passcode_hash: str = ""
    auth_passcode: str = ""
    auth_secret: str = ""
    auth_session_days: int = 30
    agy_bin: str = ""
    cwd: str = "~"
    extra_args: str = ""
    brain_dir: str = "~/.gemini/antigravity-cli/brain"
    history_limit: int = 80
    watchdog_interval: int = 30
    auto_update_interval: int = 0
    app_title: str = ""
    static_dir: str = ""
    env_file_path: str = ""
    setup_required: bool = False

    @property
    def is_localhost_only(self) -> bool:
        return self.host in ("127.0.0.1", "localhost", "::1")

    @property
    def auth_enabled(self) -> bool:
        return bool(self.auth_passcode_hash or self.auth_passcode)

    @classmethod
    def from_env(cls, env_file: Optional[str] = None) -> "WebConfig":
        target_env = Path(env_file) if env_file else (project_root() / ".env")
        env_exists = target_env.is_file()
        if env_exists:
            load_dotenv(dotenv_path=str(target_env), override=False)

        passcode_hash = os.getenv("AUTH_PASSCODE_HASH", "").strip()
        passcode = os.getenv("AUTH_PASSCODE", "").strip()
        setup_required = (not env_exists) and (not passcode_hash) and (not passcode)

        default_host = "0.0.0.0" if setup_required else "127.0.0.1"
        host = os.getenv("HOST", default_host).strip() or default_host
        port = int(os.getenv("PORT", "8797"))
        secret = os.getenv("AUTH_SECRET", "").strip() or secrets.token_hex(32)
        session_days = max(1, int(os.getenv("AUTH_SESSION_DAYS", "30")))

        static_dir = os.getenv("STATIC_DIR", "").strip()
        if not static_dir:
            candidate = project_root() / "frontend" / "dist"
            static_dir = str(candidate)

        cfg = cls(
            host=host,
            port=port,
            auth_passcode_hash=passcode_hash,
            auth_passcode=passcode,
            auth_secret=secret,
            auth_session_days=session_days,
            agy_bin=detect_agy_bin(os.getenv("AGY_BIN", "")),
            cwd=os.getenv("AGY_CWD", "~").strip() or "~",
            extra_args=os.getenv("AGY_EXTRA_ARGS", "").strip(),
            brain_dir=os.getenv("AGY_BRAIN_DIR", "~/.gemini/antigravity-cli/brain").strip(),
            history_limit=max(1, int(os.getenv("AGY_HISTORY_LIMIT", "80"))),
            watchdog_interval=max(0, int(os.getenv("AGY_WATCHDOG_INTERVAL", "30"))),
            auto_update_interval=max(0, int(os.getenv("AUTO_UPDATE_INTERVAL", "0"))),
            app_title=os.getenv("APP_TITLE", "").strip() or socket.gethostname() or "Agy to Web",
            static_dir=static_dir,
            env_file_path=str(target_env),
            setup_required=setup_required,
        )

        if not cfg.setup_required and not cfg.is_localhost_only and not cfg.auth_enabled:
            raise ValueError(
                f"HOST={cfg.host} is exposed to the network without authentication. "
                "Set AUTH_PASSCODE_HASH or AUTH_PASSCODE in .env."
            )

        return cfg
