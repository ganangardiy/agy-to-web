from __future__ import annotations

import argparse
import asyncio
import getpass
import logging
import os
import secrets
import sys
from pathlib import Path

import uvicorn

from .auth import hash_passcode
from .config import WebConfig, detect_agy_bin, project_root
from .core.status import ensure_agy_server_running, get_agy_server_status
from .core.updater import perform_update


def _cmd_run(args: argparse.Namespace) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    cfg = WebConfig.from_env(args.env_file)
    if args.host:
        cfg.host = args.host
    if args.port:
        cfg.port = args.port

    from .app import create_app

    app = create_app(cfg)
    uvicorn.run(app, host=cfg.host, port=cfg.port, log_level="info")
    return 0


def _cmd_health(args: argparse.Namespace) -> int:
    cfg = WebConfig.from_env()
    if getattr(args, "recover", False):
        ok, msg = asyncio.run(ensure_agy_server_running(cfg.agy_bin, cfg.brain_dir))
        print(f"agy binary : {cfg.agy_bin}")
        print(f"agy server : {'RUNNING' if ok else 'STOPPED'}")
        if msg:
            print(msg)
        return 0 if ok else 1

    status = asyncio.run(get_agy_server_status(cfg.agy_bin))
    print(f"agy binary : {cfg.agy_bin}")
    print(f"agy server : {'RUNNING' if status['running'] else 'STOPPED'}")
    if status["output"]:
        print(status["output"])
    return 0 if status["running"] else 1


def _cmd_update(_args: argparse.Namespace) -> int:
    res = asyncio.run(perform_update(restart_self=False))
    print(res.get("message", ""))
    return 0 if res.get("ok") else 1


def _cmd_setup(_args: argparse.Namespace) -> int:
    print("=== agy-to-web Setup Wizard ===")
    agy_bin = detect_agy_bin()
    print(f"Detected agy binary: {agy_bin}")

    host = input("Bind host [127.0.0.1 untuk lokal/Tailscale Serve, atau 0.0.0.0 untuk akses Tailscale langsung] (127.0.0.1): ").strip() or "127.0.0.1"
    port = input("Port (8797): ").strip() or "8797"
    cwd = input("Default working directory (AGY_CWD) [~]: ").strip() or "~"

    passcode_hash = ""
    while True:
        pw = getpass.getpass("Set login passcode (kosongkan untuk tanpa login jika host=127.0.0.1): ").strip()
        if not pw:
            if host not in ("127.0.0.1", "localhost", "::1"):
                print("Passcode wajib diisi jika HOST bukan localhost!")
                continue
            break
        pw2 = getpass.getpass("Ulangi passcode: ").strip()
        if pw != pw2:
            print("Passcode tidak cocok, coba lagi.")
            continue
        passcode_hash = hash_passcode(pw)
        break

    secret = secrets.token_hex(32)
    env_path = project_root() / ".env"
    env_content = (
        f"HOST={host}\n"
        f"PORT={port}\n"
        f"AUTH_PASSCODE_HASH={passcode_hash}\n"
        f"AUTH_PASSCODE=\n"
        f"AUTH_SECRET={secret}\n"
        f"AUTH_SESSION_DAYS=30\n"
        f"AGY_BIN={agy_bin}\n"
        f"AGY_CWD={cwd}\n"
        f"AGY_EXTRA_ARGS=\n"
        f"AGY_BRAIN_DIR=~/.gemini/antigravity-cli/brain\n"
        f"AGY_HISTORY_LIMIT=80\n"
    )
    env_path.write_text(env_content, encoding="utf-8")
    os.chmod(env_path, 0o600)
    print(f"\nKonfigurasi tersimpan aman (chmod 600) di {env_path}")
    print("Jalankan server dengan: ./scripts/run.sh")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(prog="agy-to-web", description="Web app relay for Antigravity CLI (agy)")
    sub = parser.add_subparsers(dest="command")

    p_run = sub.add_parser("run", help="Run the web server")
    p_run.add_argument("--host", default="", help="Override bind host")
    p_run.add_argument("--port", type=int, default=0, help="Override bind port")
    p_run.add_argument("--env-file", default=None, help="Path to .env file")

    sub.add_parser("setup", help="Interactive onboarding wizard")
    sub.add_parser("update", help="Pull latest updates from GitHub and rebuild if needed")
    p_health = sub.add_parser("health", help="Check agy server health")
    p_health.add_argument("--recover", action="store_true", help="Automatically recover agy server if down")

    args = parser.parse_args()
    cmd = args.command or "run"
    if cmd == "run":
        if not hasattr(args, "host"):
            args.host = ""
            args.port = 0
            args.env_file = None
        sys.exit(_cmd_run(args))
    elif cmd == "setup":
        sys.exit(_cmd_setup(args))
    elif cmd == "health":
        sys.exit(_cmd_health(args))
    elif cmd == "update":
        sys.exit(_cmd_update(args))


if __name__ == "__main__":
    main()
