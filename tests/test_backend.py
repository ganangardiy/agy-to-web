from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from agy_web.app import create_app
from agy_web.auth import (
    create_session_token,
    hash_passcode,
    verify_passcode,
    verify_passcode_hash,
    verify_session_token,
)
from agy_web.config import WebConfig
from agy_web.core.artifacts import list_artifacts, resolve_artifact_file
from agy_web.core.history import load_conversation_messages, parse_chat_messages
from agy_web.core.sessions import ConversationInfo, parse_conversations_output
from agy_web.core.status import parse_models_output


def test_passcode_hash_and_session_token():
    h = hash_passcode("super-secret-123")
    assert h.startswith("pbkdf2_sha256$")
    assert verify_passcode_hash("super-secret-123", h)
    assert not verify_passcode_hash("wrong", h)

    cfg = WebConfig(auth_passcode_hash=h, auth_secret="fixed-secret")
    assert verify_passcode("super-secret-123", cfg)
    assert not verify_passcode("wrong", cfg)

    token = create_session_token(cfg)
    assert verify_session_token(token, cfg)
    assert not verify_session_token(token + "tamper", cfg)


def test_config_rejects_non_localhost_without_auth(monkeypatch, tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("HOST=0.0.0.0\nPORT=8797\nAUTH_PASSCODE_HASH=\nAUTH_PASSCODE=\n")
    monkeypatch.delenv("AUTH_PASSCODE_HASH", raising=False)
    monkeypatch.delenv("AUTH_PASSCODE", raising=False)
    monkeypatch.setenv("HOST", "0.0.0.0")
    with pytest.raises(ValueError, match="without authentication"):
        WebConfig.from_env(str(env_file))


def test_config_allows_first_run_setup_on_network_without_env(monkeypatch, tmp_path):
    missing_env = tmp_path / ".env"
    monkeypatch.delenv("AUTH_PASSCODE_HASH", raising=False)
    monkeypatch.delenv("AUTH_PASSCODE", raising=False)
    monkeypatch.delenv("HOST", raising=False)
    cfg = WebConfig.from_env(str(missing_env))
    assert cfg.setup_required is True
    assert cfg.host == "0.0.0.0"


def test_parse_conversations_output():
    raw = (
        "ID                                    SIZE      MODIFIED          STATUS  TITLE\n"
        "11111111-1111-1111-1111-111111111111  12.4 KB   2026-12-28 08:00  idle    Old Session\n"
        "22222222-2222-2222-2222-222222222222  45.0 KB   2026-12-29 09:15  active  agy to web\n"
    )
    items = parse_conversations_output(raw)
    assert len(items) == 2
    assert items[0].id == "22222222-2222-2222-2222-222222222222"
    assert items[0].title == "agy to web"
    assert items[1].id == "11111111-1111-1111-1111-111111111111"


def test_parse_chat_messages_groups_thinking_tools_and_text():
    entries = [
        {
            "step_index": 0,
            "type": "USER_INPUT",
            "source": "USER_EXPLICIT",
            "content": "<USER_REQUEST>\nHalo agy\n</USER_REQUEST>",
            "created_at": "2026-12-29T02:00:00Z",
        },
        {
            "step_index": 1,
            "type": "PLANNER_RESPONSE",
            "source": "MODEL",
            "model": "gemini-4-neon-medium",
            "thinking": "Checking files first.",
            "tool_calls": [{"name": "read_file", "args": {"Path": "/tmp/a.py"}}],
            "created_at": "2026-12-29T02:00:01Z",
        },
        {
            "step_index": 2,
            "type": "GENERIC",
            "source": "MODEL",
            "content": "raw tool output",
        },
        {
            "step_index": 3,
            "type": "PLANNER_RESPONSE",
            "source": "MODEL",
            "model": "gemini-4-neon-medium",
            "content": "Selesai dicek!",
            "created_at": "2026-12-29T02:00:03Z",
        },
    ]
    msgs = parse_chat_messages(entries)
    assert len(msgs) == 2
    assert msgs[0].role == "user"
    assert msgs[0].text == "Halo agy"
    assert msgs[1].role == "assistant"
    assert msgs[1].text == "Selesai dicek!"
    assert msgs[1].thinking == ["Checking files first."]
    assert len(msgs[1].tool_calls) == 1
    assert msgs[1].tool_calls[0].name == "read_file"
    assert msgs[1].tool_calls[0].summary == "/tmp/a.py"


def test_parse_chat_messages_extracts_latest_steps():
    entries = [
        {
            "step_index": 0,
            "type": "USER_INPUT",
            "source": "USER_EXPLICIT",
            "content": "<USER_REQUEST>Build it</USER_REQUEST>",
        },
        {
            "step_index": 1,
            "type": "PLANNER_RESPONSE",
            "source": "MODEL",
            "tool_calls": [
                {
                    "name": "update_steps",
                    "args": {
                        "steps": [
                            {"title": "Step A", "status": "in_progress"},
                            {"title": "Step B", "status": "pending"},
                        ]
                    },
                }
            ],
        },
        {
            "step_index": 2,
            "type": "PLANNER_RESPONSE",
            "source": "MODEL",
            "tool_calls": [
                {
                    "name": "update_steps",
                    "args": {
                        "steps": [
                            {"title": "Step A", "status": "done"},
                            {"title": "Step B", "status": "done"},
                        ]
                    },
                }
            ],
            "content": "All done!",
        },
    ]
    msgs = parse_chat_messages(entries)
    assert len(msgs) == 2
    assert len(msgs[1].steps) == 2
    assert msgs[1].steps[0].status == "done"
    assert msgs[1].steps[1].title == "Step B"
    assert msgs[1].tool_calls == []


def test_parse_chat_messages_extracts_ask_question_state():
    entries = [
        {
            "step_index": 0,
            "type": "USER_INPUT",
            "source": "USER_EXPLICIT",
            "content": "<USER_REQUEST>Deploy app</USER_REQUEST>",
        },
        {
            "step_index": 1,
            "type": "PLANNER_RESPONSE",
            "source": "MODEL",
            "tool_calls": [
                {
                    "name": "ask_question",
                    "args": {
                        "questions": [
                            {
                                "question": "Which target?",
                                "options": ["(Recommended) Local", "Docker"],
                                "is_multi_select": False,
                            }
                        ]
                    },
                }
            ],
        },
    ]
    msgs = parse_chat_messages(entries)
    assert len(msgs) == 2
    qb = msgs[1].question_block
    assert qb is not None
    assert qb.answered is False
    assert qb.questions[0].question == "Which target?"
    assert len(qb.questions[0].options) == 2

    # Once a subsequent GENERIC answer step appears, answered becomes True
    entries.append({"step_index": 2, "type": "GENERIC", "source": "MODEL", "content": "A1: (Recommended) Local"})
    msgs2 = parse_chat_messages(entries)
    assert msgs2[1].question_block is not None
    assert msgs2[1].question_block.answered is True


def test_history_pagination_and_artifacts_safety(tmp_path: Path):
    conv_id = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
    logs_dir = tmp_path / conv_id / ".system_generated" / "logs"
    logs_dir.mkdir(parents=True)
    transcript = logs_dir / "transcript_full.jsonl"
    lines = []
    for i in range(6):
        lines.append(
            json.dumps(
                {
                    "step_index": i * 2,
                    "type": "USER_INPUT",
                    "source": "USER_EXPLICIT",
                    "content": f"<USER_REQUEST>msg {i}</USER_REQUEST>",
                }
            )
        )
        lines.append(
            json.dumps(
                {
                    "step_index": i * 2 + 1,
                    "type": "PLANNER_RESPONSE",
                    "source": "MODEL",
                    "content": f"reply {i}",
                }
            )
        )
    transcript.write_text("\n".join(lines), encoding="utf-8")

    recent, has_more = load_conversation_messages(conv_id, limit=4, brain_dir=str(tmp_path))
    assert len(recent) == 4
    assert has_more is True
    assert recent[0].text == "msg 4"

    older, has_more2 = load_conversation_messages(
        conv_id,
        limit=4,
        before_step=recent[0].step_index,
        brain_dir=str(tmp_path),
    )
    assert len(older) == 4
    assert has_more2 is True
    assert older[-1].text == "reply 3"

    # Artifacts listing and path traversal defense
    (tmp_path / conv_id / "plan.md").write_text("# Plan", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("outside", encoding="utf-8")

    artifacts = list_artifacts(conv_id, brain_dir=str(tmp_path))
    assert len(artifacts) == 1
    assert artifacts[0]["name"] == "plan.md"

    assert resolve_artifact_file(conv_id, "plan.md", brain_dir=str(tmp_path)) is not None
    assert resolve_artifact_file(conv_id, "../secret.txt", brain_dir=str(tmp_path)) is None


def test_api_auth_sessions_and_websocket(tmp_path: Path):
    cfg = WebConfig(
        host="127.0.0.1",
        port=8797,
        auth_passcode_hash=hash_passcode("pass123"),
        auth_secret="test-secret",
        brain_dir=str(tmp_path),
        static_dir=str(tmp_path / "no-static"),
    )
    app = create_app(cfg)
    client = TestClient(app)

    # Unauthenticated check
    r = client.get("/api/auth/me")
    assert r.status_code == 200
    assert r.json()["authenticated"] is False

    assert client.get("/api/sessions").status_code == 401

    # Wrong login
    assert client.post("/api/auth/login", json={"passcode": "bad"}).status_code == 401

    # Valid login sets cookie
    r = client.post("/api/auth/login", json={"passcode": "pass123"})
    assert r.status_code == 200
    assert client.get("/api/auth/me").json()["authenticated"] is True

    fake_sessions = [
        ConversationInfo(
            id="22222222-2222-2222-2222-222222222222",
            size="10 KB",
            modified="2026-12-29 09:00",
            status="active",
            title="Test Session",
        )
    ]
    with patch("agy_web.api.routes.list_conversations", new=AsyncMock(return_value=fake_sessions)):
        r = client.get("/api/sessions")
        assert r.status_code == 200
        body = r.json()
        assert len(body["sessions"]) == 1
        assert body["sessions"][0]["title"] == "Test Session"

    # WebSocket authenticated via cookie
    with client.websocket_connect("/ws") as ws:
        hello = ws.receive_json()
        assert hello["type"] == "connected"
        ws.send_text("ping")
        assert ws.receive_json() == {"type": "pong"}


def test_parse_models_output():
    raw = (
        "\r⠋ Fetching available models...\r"
        "gemini-4-neon-medium          Gemini Neon (Medium)\n"
        "claude-sonnet-5-5-high        Claude Sonnet 5.5 (High)\n"
    )
    models = parse_models_output(raw)
    assert len(models) == 2
    assert models[0] == {"id": "gemini-4-neon-medium", "label": "Gemini Neon (Medium)"}
    assert models[1] == {"id": "claude-sonnet-5-5-high", "label": "Claude Sonnet 5.5 (High)"}


def test_web_onboarding_wizard_flow_and_lock(tmp_path: Path):
    env_file = tmp_path / ".env"
    cfg = WebConfig(
        host="127.0.0.1",
        port=8797,
        brain_dir=str(tmp_path),
        static_dir=str(tmp_path / "no-static"),
        env_file_path=str(env_file),
        setup_required=True,
    )
    app = create_app(cfg)
    client = TestClient(app)

    assert client.get("/api/auth/me").json()["setup_required"] is True
    # Chat API is blocked until onboarding completes
    assert client.get("/api/sessions").status_code == 403

    # Rejects network bind without passcode
    bad = client.post(
        "/api/setup/complete",
        json={"host": "0.0.0.0", "port": 8797, "passcode": "", "cwd": "~"},
    )
    assert bad.status_code == 400

    # Succeeds with passcode, writes .env, signs in, and locks setup endpoint
    ok = client.post(
        "/api/setup/complete",
        json={"host": "127.0.0.1", "port": 8797, "passcode": "mysecret", "cwd": "~"},
    )
    assert ok.status_code == 200
    assert env_file.is_file()
    assert "AUTH_PASSCODE_HASH=pbkdf2_sha256$" in env_file.read_text(encoding="utf-8")

    me = client.get("/api/auth/me").json()
    assert me["setup_required"] is False
    assert me["authenticated"] is True

    # Setup endpoints are now permanently locked
    assert client.get("/api/setup/status").status_code == 403
    assert client.post("/api/setup/complete", json={"host": "127.0.0.1", "port": 8797, "passcode": "x", "cwd": "~"}).status_code == 403


def test_sessions_single_flight_and_cache(tmp_path: Path):
    import asyncio
    from agy_web.core import sessions as sess_mod

    sess_mod.invalidate_sessions_cache()
    sess_mod._sessions_cache = (0.0, [])
    call_count = 0

    async def fake_run(_bin, _args, **_kwargs):
        nonlocal call_count
        call_count += 1
        await asyncio.sleep(0.05)
        return (
            0,
            "22222222-2222-2222-2222-222222222222  45.0 KB   2026-12-29 09:15  active  Single Flight\n",
            "",
        )

    async def run_concurrent():
        with patch.object(sess_mod, "run_agy_command", side_effect=fake_run):
            results = await asyncio.gather(
                sess_mod.list_conversations(brain_dir=str(tmp_path)),
                sess_mod.list_conversations(brain_dir=str(tmp_path)),
                sess_mod.list_conversations(brain_dir=str(tmp_path)),
                sess_mod.list_conversations(brain_dir=str(tmp_path)),
                sess_mod.list_conversations(brain_dir=str(tmp_path)),
            )
            # Subsequent call within TTL should hit cache
            cached = await sess_mod.list_conversations(brain_dir=str(tmp_path))
            return results, cached

    results, cached = asyncio.run(run_concurrent())
    assert call_count == 1
    assert len(results) == 5
    assert all(r[0].title == "Single Flight" for r in results)
    assert cached[0].title == "Single Flight"


def test_delete_session_endpoint(tmp_path: Path):
    cfg = WebConfig(
        host="127.0.0.1",
        port=8797,
        brain_dir=str(tmp_path),
        static_dir=str(tmp_path / "no-static"),
        setup_required=False,
    )
    app = create_app(cfg)
    client = TestClient(app)

    # Rejects invalid UUID
    assert client.delete("/api/sessions/not-a-uuid").status_code == 400

    valid_id = "22222222-2222-2222-2222-222222222222"
    with patch("agy_web.api.routes.delete_conversation", new=AsyncMock(return_value="Deleted 1 conversation")) as mock_del:
        r = client.delete(f"/api/sessions/{valid_id}")
        assert r.status_code == 200
        assert r.json()["ok"] is True
        mock_del.assert_awaited_once()


def test_list_conversations_hides_empty_untitled_ghosts(tmp_path: Path):
    import asyncio
    from agy_web.core import sessions as sess_mod

    ghost_no_file = "11111111-1111-1111-1111-111111111111"
    ghost_empty_transcript = "44444444-4444-4444-4444-444444444444"
    real_untitled_id = "22222222-2222-2222-2222-222222222222"
    named_id = "33333333-3333-3333-3333-333333333333"

    # Ghost with transcript file but no USER_EXPLICIT message (e.g., subagent / empty)
    empty_logs = tmp_path / ghost_empty_transcript / ".system_generated" / "logs"
    empty_logs.mkdir(parents=True)
    (empty_logs / "transcript_full.jsonl").write_text(
        json.dumps({"type": "GENERIC", "source": "SYSTEM", "content": "init"}) + "\n",
        encoding="utf-8",
    )

    # Real untitled session with an explicit user message gets preview as title
    logs_dir = tmp_path / real_untitled_id / ".system_generated" / "logs"
    logs_dir.mkdir(parents=True)
    (logs_dir / "transcript_full.jsonl").write_text(
        json.dumps(
            {
                "type": "USER_INPUT",
                "source": "USER_EXPLICIT",
                "content": "<USER_REQUEST>Check docker compose logs</USER_REQUEST>",
            }
        )
        + "\n",
        encoding="utf-8",
    )

    raw = (
        f"{ghost_no_file}  416.0 KB  2026-12-29 16:05  active  (untitled)\n"
        f"{ghost_empty_transcript}  420.0 KB  2026-12-29 16:05  idle    (untitled)\n"
        f"{real_untitled_id}  1.2 MB  2026-12-29 16:04  idle    (untitled)\n"
        f"{named_id}  7.8 MB  2026-12-29 16:03  active  agy to web\n"
    )
    sess_mod._sessions_cache = (0.0, [])

    async def fake_run(_bin, _args, **_kwargs):
        return 0, raw, ""

    with patch.object(sess_mod, "run_agy_command", side_effect=fake_run):
        items = asyncio.run(sess_mod.list_conversations(brain_dir=str(tmp_path)))

    by_id = {c.id: c for c in items}
    assert ghost_no_file not in by_id
    assert ghost_empty_transcript not in by_id
    assert real_untitled_id in by_id
    assert by_id[real_untitled_id].title == "Check docker compose logs"
    assert named_id in by_id


def test_server_control_endpoint(tmp_path: Path):
    cfg = WebConfig(
        host="127.0.0.1",
        port=8797,
        brain_dir=str(tmp_path),
        static_dir=str(tmp_path / "no-static"),
        setup_required=False,
    )
    app = create_app(cfg)
    client = TestClient(app)

    assert client.post("/api/server/invalid_action").status_code == 400

    fake_res = {
        "ok": True,
        "exit_code": 0,
        "action": "force_restart",
        "output": "Shared server restarted.",
        "agy_server": {"running": True, "exit_code": 0, "output": "Status: running"},
    }
    with patch("agy_web.api.routes.manage_agy_server", new=AsyncMock(return_value=fake_res)) as mock_ctrl:
        r = client.post("/api/server/force_restart")
        assert r.status_code == 200
        assert r.json()["ok"] is True
        mock_ctrl.assert_awaited_once()


def test_incremental_transcript_tailer(tmp_path: Path):
    from agy_web.core.runner import _TranscriptTailer

    log_file = tmp_path / "transcript_full.jsonl"
    log_file.write_text(json.dumps({"step_index": 0, "type": "USER_INPUT"}) + "\n", encoding="utf-8")

    # Start at EOF -> skips historical entries
    tailer = _TranscriptTailer(str(log_file), start_at_eof=True)
    assert tailer.poll() == []

    # Append new line -> reads only the new entry
    with open(log_file, "a", encoding="utf-8") as f:
        f.write(json.dumps({"step_index": 1, "type": "PLANNER_RESPONSE", "content": "hi"}) + "\n")
    entries = tailer.poll()
    assert len(entries) == 1
    assert entries[0]["step_index"] == 1

    # Polling again with no changes returns same list without re-parsing
    assert len(tailer.poll()) == 1


def test_sqlite_fast_session_reader(tmp_path: Path):
    import sqlite3
    from agy_web.core.sessions import _list_conversations_from_sqlite

    brain_dir = tmp_path / "brain"
    conv_dir = tmp_path / "conversations"
    brain_dir.mkdir()
    conv_dir.mkdir()

    cid1 = "11111111-1111-1111-1111-111111111111"
    cid2 = "22222222-2222-2222-2222-222222222222"
    (conv_dir / f"{cid1}.db").write_bytes(b"x" * 2048)
    (conv_dir / f"{cid2}.db").write_bytes(b"y" * 4096)

    db_path = tmp_path / "conversation_summaries.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        """
        CREATE TABLE conversation_summaries (
            conversation_id TEXT PRIMARY KEY,
            title TEXT,
            status TEXT,
            non_top_level INTEGER,
            parent_conversation_id TEXT
        )
        """
    )
    conn.execute("INSERT INTO conversation_summaries VALUES (?, ?, ?, ?, ?)", (cid1, "Main Chat", "CASCADE_RUN_STATUS_IDLE", 0, ""))
    conn.execute("INSERT INTO conversation_summaries VALUES (?, ?, ?, ?, ?)", (cid2, "Child Subagent", "CASCADE_RUN_STATUS_IDLE", 1, cid1))
    conn.commit()
    conn.close()

    items = _list_conversations_from_sqlite(str(brain_dir))
    assert items is not None
    assert len(items) == 1
    assert items[0].id == cid1
    assert items[0].title == "Main Chat"
    assert items[0].size == "2.0 KB"


def test_fast_probe_and_hard_recovery_escalation(tmp_path: Path):
    import asyncio
    import os
    import socket
    from agy_web.core import status as st_mod

    brain_dir = tmp_path / "brain"
    daemon_dir = tmp_path / "daemon"
    brain_dir.mkdir()
    daemon_dir.mkdir()

    # Missing cli-server.json -> unhealthy
    ok, _ = st_mod.fast_probe_agy_server(str(brain_dir))
    assert ok is False

    # Bind an ephemeral local TCP port to simulate healthy agy server
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]
    try:
        (daemon_dir / "cli-server.json").write_text(
            json.dumps({"pid": os.getpid(), "port": port}),
            encoding="utf-8",
        )
        ok, _ = st_mod.fast_probe_agy_server(str(brain_dir))
        assert ok is True
    finally:
        srv.close()

    # After closing port -> alive PID but unreachable port
    ok, reason = st_mod.fast_probe_agy_server(str(brain_dir))
    assert ok is False
    assert "unreachable" in reason

    # Escalation test: force_restart fails first -> cleans stale files -> runs server start
    calls: list[list[str]] = []

    async def fake_daemon_cmd(_bin, args, **_kwargs):
        calls.append(args)
        if args == ["server", "restart", "--force"]:
            return 1, "shared server is unreachable"
        return 0, "Shared server started."

    async def fake_status(_bin, force_refresh=False):
        return {"running": True, "exit_code": 0, "output": "Status: running"}

    async def fake_wait(_brain_dir, timeout=10.0):
        return len(calls) >= 2

    with (
        patch.object(st_mod, "run_agy_daemon_command", side_effect=fake_daemon_cmd),
        patch.object(st_mod, "get_agy_server_status", side_effect=fake_status),
        patch.object(st_mod, "_wait_for_server_ready", side_effect=fake_wait),
        patch.object(st_mod, "_is_agy_process", return_value=False),  # never kill test runner PID
    ):
        res = asyncio.run(st_mod.manage_agy_server("force_restart", brain_dir=str(brain_dir)))

    assert res["ok"] is True
    assert calls == [["server", "restart", "--force"], ["server", "start"]]
    assert not (daemon_dir / "cli-server.json").exists()


def test_update_endpoints_and_dirty_guard(tmp_path: Path):
    cfg = WebConfig(
        host="127.0.0.1",
        port=8797,
        brain_dir=str(tmp_path),
        static_dir=str(tmp_path / "no-static"),
        setup_required=False,
    )
    app = create_app(cfg)
    client = TestClient(app)

    fake_status = {
        "is_git_repo": True,
        "branch": "main",
        "current_commit": "abc1234",
        "latest_commit": "def5678",
        "behind": 2,
        "update_available": True,
        "dirty": False,
        "commits": ["def5678 feat: auto update", "bcd2345 fix: watchdog"],
        "error": "",
    }
    with patch("agy_web.api.routes.get_update_status", new=AsyncMock(return_value=dict(fake_status))):
        r = client.get("/api/update?check=true")
        assert r.status_code == 200
        body = r.json()
        assert body["update_available"] is True
        assert body["behind"] == 2

    with patch(
        "agy_web.api.routes.perform_update",
        new=AsyncMock(return_value={"ok": True, "updated": True, "restarting": True, "message": "Updated"}),
    ) as mock_upd:
        r = client.post("/api/update")
        assert r.status_code == 200
        assert r.json()["updated"] is True
        mock_upd.assert_awaited_once()


def test_workspaces_crud_and_assignment(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("WORKSPACES_FILE", str(tmp_path / "workspaces.json"))
    cfg = WebConfig(
        host="127.0.0.1",
        port=8797,
        brain_dir=str(tmp_path),
        static_dir=str(tmp_path / "no-static"),
        setup_required=False,
    )
    app = create_app(cfg)
    client = TestClient(app)

    # Empty initially
    r = client.get("/api/workspaces")
    assert r.status_code == 200
    assert r.json() == {"workspaces": [], "assignments": {}}

    # Create workspace
    r = client.post("/api/workspaces", json={"name": "Homelab", "cwd": "~/homelab"})
    assert r.status_code == 200
    ws = r.json()["workspace"]
    ws_id = ws["id"]
    assert ws["name"] == "Homelab"
    assert ws["cwd"] == "~/homelab"

    # Rename workspace
    r = client.patch(f"/api/workspaces/{ws_id}", json={"name": "Servers"})
    assert r.status_code == 200
    assert r.json()["workspace"]["name"] == "Servers"

    # Assign session to workspace
    cid = "22222222-2222-2222-2222-222222222222"
    r = client.put(f"/api/sessions/{cid}/workspace", json={"workspace_id": ws_id})
    assert r.status_code == 200
    assert r.json()["workspace_id"] == ws_id

    data = client.get("/api/workspaces").json()
    assert data["assignments"][cid] == ws_id

    # Delete workspace clears assignment without error
    r = client.delete(f"/api/workspaces/{ws_id}")
    assert r.status_code == 200
    data2 = client.get("/api/workspaces").json()
    assert data2["workspaces"] == []
    assert cid not in data2["assignments"]
