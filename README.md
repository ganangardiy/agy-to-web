# Agy to Web

A lightweight, **Claude-style self-hosted web app** for **Antigravity CLI (`agy`)**, inspired by [agy-to-telegram](https://github.com/ganangardiy/agy-to-telegram).

Chat with your local `agy` sessions from any desktop or mobile browser with **100% native CLI integration**, **live `agy server` / `agy agentview` synchronization**, real-time WebSocket streaming, model switching (`/model`), collapsible tool-call activity, artifacts viewer, and a built-in **Web Onboarding Wizard**.

---

## Features

- **Clean Claude-Style Layout** — Collapsible session sidebar on the left (grouped by date, instant search, live running indicators) and a spacious centered reading column on the right with Light (default) & Dark themes.
- **100% Native `agy` CLI Method** — No undocumented APIs; uses the same reliable CLI integration as `agy-to-telegram`:
  - `agy --server --conversation=<id> [--model=<id>] --prompt-interactive=<prompt>` via hidden PTY
  - `agy conversations list --limit 0 --sort age`
  - `agy models`, `agy server status`, and `agy usage`
  - Direct streaming & history from `~/.gemini/antigravity-cli/brain/<conv-id>/.system_generated/logs/transcript_full.jsonl`
- **Model Selector & `/model` Command** — Pick any model from `agy models` using the composer dropdown or type `/model` (or `/model sonnet`, `/model default`) directly in chat.
- **Real-Time Streaming & Parallel Sessions** — Switch between sessions freely while another session continues running in the background; interrupt any turn with the Stop button.
- **Rich Markdown & Collapsible Activity** — Full GFM Markdown, code blocks with one-click copy, and collapsible `Thought process · N tools` disclosures.
- **Artifacts Viewer & Status Drawer** — Preview `.md`, code, and image artifacts from each session, plus inspect `agy server` health and `agy usage` quota.
- **Web Onboarding Wizard** — First-time browser setup checks `agy` & `agy server`, lets you configure local or network/Tailscale access + passcode, writes `.env` (`chmod 600`), and locks itself automatically once complete.
- **Single-Process, Zero Docker** — FastAPI serves both the REST/WebSocket API and the pre-built React static bundle (~60 MB RAM).

---

## Architecture

```mermaid
flowchart LR
    WEB["Agy to Web UI / PWA\n(React + Vite + Tailwind)"] <-->|"REST + WebSocket"| API["FastAPI Backend\n(Python asyncio)"]
    API -->|"agy conversations list\nagy models / usage / status"| CLI["agy CLI"]
    API -->|"agy --server --conversation=ID\n--prompt-interactive=..."| SRV["Shared agy server\n(Live CLI / agentview)"]
    SRV -->|"writes live steps"| TR["transcript_full.jsonl"]
    TR -->|"live streaming & history"| API
```

---

## Prerequisites

1. **Python 3.10+** (`python3 --version`)
2. **Node.js 18+ & npm** (for building the frontend static bundle)
3. **Antigravity CLI (`agy`)** installed, authenticated, and shared server running:
   ```bash
   agy --version
   agy login
   agy server start
   ```

---

## Quick Start

```bash
git clone https://github.com/ganangardiy/agy-to-web.git
cd agy-to-web
./scripts/setup.sh
./scripts/run.sh
```

Then open **http://127.0.0.1:8797** (or **http://\<server-ip\>:8797** on a remote/LAN/Tailscale host) in your browser:
1. On first run (no `.env`), the server listens on `0.0.0.0:8797` in locked **Onboarding Mode** (all chat/session APIs stay blocked until setup completes).
2. The **Web Onboarding Wizard** checks `agy` CLI & `agy server` status.
3. Choose **Local Only** (`127.0.0.1`) or **LAN / Tailscale IP** (`0.0.0.0`), set your passcode, and click **Complete Setup**.

*(Prefer terminal setup? Run `./scripts/setup.sh --cli` instead.)*

---

## Remote Access with Tailscale

### Option 1: `tailscale serve` (Recommended — Automatic HTTPS + PWA)
Keep `HOST=127.0.0.1` and `PORT=8797` in `.env`, then expose it privately to your Tailnet:

```bash
tailscale serve --bg http://127.0.0.1:8797
```

### Option 2: Direct Tailscale IP
Set `HOST=0.0.0.0` (or your `100.x.y.z` Tailscale IP) and a passcode in `.env` (via the Web Onboarding Wizard or `.venv/bin/python -m agy_web setup`).
> **Security guardrail:** `agy-to-web` refuses to bind non-localhost addresses unless passcode authentication is enabled.

---

## Autostart (`systemd --user` on Linux)

Create `~/.config/systemd/user/agy-to-web.service`:

```ini
[Unit]
Description=Agy to Web Relay
After=network-online.target

[Service]
Type=simple
WorkingDirectory=%h/agy-to-web
ExecStart=%h/agy-to-web/.venv/bin/python -m agy_web run
Restart=always
RestartSec=5
KillMode=process

[Install]
WantedBy=default.target
```

Enable and start:

```bash
systemctl --user daemon-reload
systemctl --user enable --now agy-to-web.service
```

---

## Configuration Reference (`.env`)

| Variable | Default | Description |
| --- | --- | --- |
| `HOST` | `127.0.0.1` | Bind address (`127.0.0.1` for local / Tailscale Serve, `0.0.0.0` for LAN/Tailscale IP) |
| `PORT` | `8797` | HTTP/WebSocket port |
| `AUTH_PASSCODE_HASH` | *(empty)* | Salted `pbkdf2_sha256` passcode hash (generated by setup wizard) |
| `AUTH_SECRET` | *(auto)* | Secret key for signing `HttpOnly` session cookies |
| `AUTH_SESSION_DAYS` | `30` | Login cookie lifetime in days |
| `AGY_BIN` | Auto-detected | Path to `agy` binary |
| `AGY_CWD` | `~` | Default working directory for `agy` turns |
| `AGY_EXTRA_ARGS` | *(empty)* | Extra CLI flags passed to `agy` (e.g. `--mode=auto`) |
| `AGY_BRAIN_DIR` | `~/.gemini/antigravity-cli/brain` | Antigravity transcript & artifacts directory |
| `AGY_HISTORY_LIMIT` | `80` | Initial number of messages loaded per session |
| `AGY_WATCHDOG_INTERVAL` | `30` | Background `agy server` auto-recovery check interval in seconds (`0` disables) |
| `AUTO_UPDATE_INTERVAL` | `0` | Automatic background `git pull` + rebuild + restart interval in seconds when idle (`0` = manual 1-click in Status Drawer or `./scripts/update.sh`) |

---

## Security Notes

- **Never commit `.env`** — it is excluded by `.gitignore` and written with `chmod 600`.
- Passcodes are hashed with **PBKDF2-HMAC-SHA256** (200,000 iterations) and sessions use signed **`HttpOnly; SameSite=Lax`** cookies (with automatic `Secure` flag over HTTPS).
- The Web Onboarding Wizard (`/api/setup/*`) is **permanently disabled (`403 Forbidden`)** once `.env` is created.

---

## Development & Tests

```bash
# Run backend unit & API tests
.venv/bin/pytest -v

# Run frontend dev server (proxies /api and /ws to :8797)
cd frontend && npm run dev

# Build frontend static bundle
cd frontend && npm run build
```

## License

[MIT](LICENSE)
