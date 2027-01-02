from __future__ import annotations

import asyncio
import os
import secrets
import socket
from pathlib import Path
from typing import Any, Optional

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    Request,
    Response,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel, Field

from ..auth import (
    clear_session_cookie,
    hash_passcode,
    is_request_authenticated,
    is_websocket_authenticated,
    require_auth,
    set_session_cookie,
    verify_passcode,
)
from ..config import WebConfig, detect_agy_bin, project_root
from ..core.artifacts import list_artifacts, resolve_artifact_file
from ..core.cli_exec import run_agy_command
from ..core.history import load_conversation_messages
from ..core.runner import SessionRunnerManager
from ..core.sessions import delete_conversation, invalidate_sessions_cache, is_valid_conversation_id, list_conversations
from ..core.status import (
    fast_probe_agy_server,
    format_uptime,
    get_agy_server_status,
    get_agy_usage,
    list_agy_models,
    manage_agy_server,
)
from ..core.updater import get_update_status, perform_update
from ..core.workspaces import WorkspaceStore
from .ws import ConnectionManager

router = APIRouter()


class LoginRequest(BaseModel):
    passcode: str = Field(default="")


class SendMessageRequest(BaseModel):
    prompt: str = Field(min_length=1)
    cwd: Optional[str] = None
    model: Optional[str] = None


class CreateSessionRequest(BaseModel):
    prompt: str = Field(min_length=1)
    cwd: Optional[str] = None
    model: Optional[str] = None
    workspace_id: Optional[str] = None


class CreateWorkspaceRequest(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    cwd: str = Field(default="")


class UpdateWorkspaceRequest(BaseModel):
    name: Optional[str] = Field(default=None, max_length=60)
    cwd: Optional[str] = None


class AssignWorkspaceRequest(BaseModel):
    workspace_id: Optional[str] = None


class AnswerQuestionRequest(BaseModel):
    prompt: str = Field(min_length=1)
    option_indices: Optional[list[int]] = None


class PtyInputRequest(BaseModel):
    text: str = Field(min_length=1, max_length=256)


class SetupCompleteRequest(BaseModel):
    host: str = Field(default="127.0.0.1")
    port: int = Field(default=8797, ge=1, le=65535)
    passcode: str = Field(default="")
    cwd: str = Field(default="~")
    extra_args: str = Field(default="")


@router.get("/api/auth/me")
async def auth_me(request: Request) -> dict[str, Any]:
    config: WebConfig = request.app.state.config
    hostname = config.app_title or socket.gethostname() or "Agy to Web"
    return {
        "authenticated": is_request_authenticated(request, config),
        "auth_enabled": config.auth_enabled,
        "default_cwd": config.cwd,
        "setup_required": config.setup_required,
        "hostname": hostname,
    }


AGY_INSTALL_CMD = "curl -fsSL https://antigravity.google/cli/install.sh | bash"


@router.get("/api/setup/status")
async def setup_status(request: Request) -> dict[str, Any]:
    config: WebConfig = request.app.state.config
    if not config.setup_required:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Setup has already been completed.",
        )
    agy_bin = detect_agy_bin(config.agy_bin)
    agy_found = os.path.isfile(agy_bin) and os.access(agy_bin, os.X_OK)
    agy_logged_in = False
    if agy_found:
        rc_login, _, _ = await run_agy_command(agy_bin, ["login", "--status"], timeout=15.0)
        agy_logged_in = rc_login == 0
    agy_server = await get_agy_server_status(agy_bin, force_refresh=True) if agy_found else {
        "running": False,
        "exit_code": 127,
        "output": "agy binary not found",
    }
    return {
        "setup_required": True,
        "hostname": config.app_title or socket.gethostname() or "Agy to Web",
        "agy_bin": agy_bin,
        "agy_found": agy_found,
        "agy_logged_in": agy_logged_in,
        "install_command": AGY_INSTALL_CMD,
        "agy_server": agy_server,
        "default_host": config.host,
        "default_port": config.port,
        "default_cwd": config.cwd,
    }


@router.post("/api/setup/install-agy")
async def setup_install_agy(request: Request) -> dict[str, Any]:
    config: WebConfig = request.app.state.config
    if not config.setup_required:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Setup has already been completed.",
        )
    proc = await asyncio.create_subprocess_exec(
        "bash",
        "-c",
        AGY_INSTALL_CMD,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=180.0)
    except asyncio.TimeoutError:
        proc.kill()
        raise HTTPException(status_code=504, detail="agy CLI installation timed out.")

    out = (stdout_b or b"").decode("utf-8", errors="replace").strip()
    err = (stderr_b or b"").decode("utf-8", errors="replace").strip()
    combined = "\n".join(p for p in (out, err) if p).strip()

    new_bin = detect_agy_bin("")
    found = os.path.isfile(new_bin) and os.access(new_bin, os.X_OK)
    if found:
        config.agy_bin = new_bin

    return {
        "ok": proc.returncode == 0 and found,
        "exit_code": proc.returncode or 0,
        "agy_bin": new_bin,
        "agy_found": found,
        "output": combined[-1200:],
    }


@router.post("/api/setup/start-server")
async def setup_start_server(request: Request) -> dict[str, Any]:
    config: WebConfig = request.app.state.config
    if not config.setup_required:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Setup has already been completed.",
        )
    return await manage_agy_server("start", agy_bin=config.agy_bin, brain_dir=config.brain_dir)


@router.post("/api/setup/complete")
async def setup_complete(
    body: SetupCompleteRequest,
    request: Request,
    response: Response,
) -> dict[str, Any]:
    config: WebConfig = request.app.state.config
    if not config.setup_required:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Setup has already been completed.",
        )

    host = body.host.strip() or "127.0.0.1"
    is_local = host in ("127.0.0.1", "localhost", "::1")
    passcode = body.passcode.strip()

    if not is_local and len(passcode) < 4:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A passcode of at least 4 characters is required when binding to a network address.",
        )

    passcode_hash = hash_passcode(passcode) if passcode else ""
    secret = secrets.token_hex(32)
    agy_bin = detect_agy_bin(config.agy_bin)
    cwd = body.cwd.strip() or "~"
    extra_args = body.extra_args.strip()

    env_path = Path(config.env_file_path) if config.env_file_path else (project_root() / ".env")
    env_content = (
        f"HOST={host}\n"
        f"PORT={body.port}\n"
        f"AUTH_PASSCODE_HASH={passcode_hash}\n"
        f"AUTH_PASSCODE=\n"
        f"AUTH_SECRET={secret}\n"
        f"AUTH_SESSION_DAYS={config.auth_session_days}\n"
        f"AGY_BIN={agy_bin}\n"
        f"AGY_CWD={cwd}\n"
        f"AGY_EXTRA_ARGS={extra_args}\n"
        f"AGY_BRAIN_DIR={config.brain_dir}\n"
        f"AGY_HISTORY_LIMIT={config.history_limit}\n"
    )
    env_path.write_text(env_content, encoding="utf-8")
    os.chmod(env_path, 0o600)

    restart_required = (host != config.host) or (body.port != config.port)

    config.auth_passcode_hash = passcode_hash
    config.auth_passcode = ""
    config.auth_secret = secret
    config.cwd = cwd
    config.extra_args = extra_args
    config.setup_required = False

    if config.auth_enabled:
        set_session_cookie(response, request, config)

    return {
        "ok": True,
        "restart_required": restart_required,
        "host": host,
        "port": body.port,
    }


@router.post("/api/auth/login")
async def auth_login(body: LoginRequest, request: Request, response: Response) -> dict[str, Any]:
    config: WebConfig = request.app.state.config
    if not verify_passcode(body.passcode, config):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Passcode salah.",
        )
    set_session_cookie(response, request, config)
    return {"ok": True, "authenticated": True}


@router.post("/api/auth/logout")
async def auth_logout(response: Response) -> dict[str, Any]:
    clear_session_cookie(response)
    return {"ok": True}


@router.get("/api/sessions", dependencies=[Depends(require_auth)])
async def get_sessions(request: Request, refresh: bool = Query(default=False)) -> dict[str, Any]:
    config: WebConfig = request.app.state.config
    manager: SessionRunnerManager = request.app.state.runner_manager
    running_set = set(manager.running_conversation_ids())
    try:
        items = await list_conversations(
            config.agy_bin,
            force_refresh=refresh,
            brain_dir=config.brain_dir,
            running_ids=running_set,
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return {
        "sessions": [item.to_dict(is_running=(item.id in running_set)) for item in items],
        "running_ids": list(running_set),
    }


@router.post("/api/sessions", dependencies=[Depends(require_auth)])
async def create_session(body: CreateSessionRequest, request: Request) -> dict[str, Any]:
    manager: SessionRunnerManager = request.app.state.runner_manager
    store: WorkspaceStore = request.app.state.workspace_store
    ws_hub: ConnectionManager = request.app.state.ws_hub
    prompt = body.prompt.strip()
    if not prompt:
        raise HTTPException(status_code=400, detail="Prompt tidak boleh kosong.")
    try:
        conv_id = await manager.create_session(prompt=prompt, cwd_override=body.cwd, model=body.model)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    if body.workspace_id:
        try:
            store.assign(conv_id, body.workspace_id)
            await ws_hub.broadcast({"type": "workspaces.updated"})
        except KeyError:
            pass
    return {"conversation_id": conv_id, "status": "started"}


@router.get("/api/sessions/{conversation_id}/messages", dependencies=[Depends(require_auth)])
async def get_session_messages(
    conversation_id: str,
    request: Request,
    limit: Optional[int] = Query(default=None, ge=1, le=500),
    before_step: Optional[int] = Query(default=None),
) -> dict[str, Any]:
    config: WebConfig = request.app.state.config
    manager: SessionRunnerManager = request.app.state.runner_manager
    use_limit = limit if limit is not None else config.history_limit

    messages, has_more = load_conversation_messages(
        conversation_id=conversation_id,
        limit=use_limit,
        before_step=before_step,
        brain_dir=config.brain_dir,
    )
    return {
        "conversation_id": conversation_id,
        "messages": [m.to_dict() for m in messages],
        "has_more": has_more,
        "is_running": manager.is_running(conversation_id),
        "live_snapshot": manager.get_live_snapshot(conversation_id),
    }


@router.post("/api/sessions/{conversation_id}/messages", dependencies=[Depends(require_auth)])
async def send_session_message(
    conversation_id: str,
    body: SendMessageRequest,
    request: Request,
) -> dict[str, Any]:
    manager: SessionRunnerManager = request.app.state.runner_manager
    prompt = body.prompt.strip()
    if not prompt:
        raise HTTPException(status_code=400, detail="Prompt tidak boleh kosong.")
    try:
        await manager.submit_message(
            conversation_id=conversation_id,
            prompt=prompt,
            cwd_override=body.cwd,
            model=body.model,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"ok": True, "conversation_id": conversation_id}


@router.post("/api/sessions/{conversation_id}/stop", dependencies=[Depends(require_auth)])
async def stop_session_turn(conversation_id: str, request: Request) -> dict[str, Any]:
    manager: SessionRunnerManager = request.app.state.runner_manager
    stopped = await manager.stop_session(conversation_id)
    return {"ok": True, "stopped": stopped}


@router.post("/api/sessions/{conversation_id}/answer", dependencies=[Depends(require_auth)])
async def answer_session_question(
    conversation_id: str,
    body: AnswerQuestionRequest,
    request: Request,
) -> dict[str, Any]:
    manager: SessionRunnerManager = request.app.state.runner_manager
    try:
        return await manager.answer_question(
            conversation_id=conversation_id,
            prompt=body.prompt.strip(),
            option_indices=body.option_indices,
        )
    except Exception as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/api/sessions/{conversation_id}/input", dependencies=[Depends(require_auth)])
async def send_session_pty_input(
    conversation_id: str,
    body: PtyInputRequest,
    request: Request,
) -> dict[str, Any]:
    manager: SessionRunnerManager = request.app.state.runner_manager
    sent = manager.send_pty_input(conversation_id, body.text)
    if not sent:
        raise HTTPException(status_code=409, detail="No active terminal prompt for this session.")
    return {"ok": True}


@router.delete("/api/sessions/{conversation_id}", dependencies=[Depends(require_auth)])
async def delete_session_endpoint(conversation_id: str, request: Request) -> dict[str, Any]:
    if not is_valid_conversation_id(conversation_id):
        raise HTTPException(status_code=400, detail="Invalid conversation ID.")

    config: WebConfig = request.app.state.config
    manager: SessionRunnerManager = request.app.state.runner_manager
    ws_hub: ConnectionManager = request.app.state.ws_hub

    if manager.is_running(conversation_id):
        await manager.stop_session(conversation_id)

    try:
        output = await delete_conversation(conversation_id, config.agy_bin)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    store: WorkspaceStore = request.app.state.workspace_store
    store.remove_session(conversation_id)
    await ws_hub.broadcast({"type": "session.list_updated"})
    await ws_hub.broadcast({"type": "workspaces.updated"})
    return {"ok": True, "conversation_id": conversation_id, "output": output}


@router.get("/api/workspaces", dependencies=[Depends(require_auth)])
async def get_workspaces(request: Request) -> dict[str, Any]:
    store: WorkspaceStore = request.app.state.workspace_store
    return store.get_all()


@router.post("/api/workspaces", dependencies=[Depends(require_auth)])
async def create_workspace(body: CreateWorkspaceRequest, request: Request) -> dict[str, Any]:
    store: WorkspaceStore = request.app.state.workspace_store
    ws_hub: ConnectionManager = request.app.state.ws_hub
    try:
        ws = store.create(body.name, body.cwd)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await ws_hub.broadcast({"type": "workspaces.updated"})
    return {"workspace": ws}


@router.patch("/api/workspaces/{workspace_id}", dependencies=[Depends(require_auth)])
async def update_workspace(
    workspace_id: str,
    body: UpdateWorkspaceRequest,
    request: Request,
) -> dict[str, Any]:
    store: WorkspaceStore = request.app.state.workspace_store
    ws_hub: ConnectionManager = request.app.state.ws_hub
    try:
        ws = store.update(workspace_id, name=body.name, cwd=body.cwd)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if ws is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")
    await ws_hub.broadcast({"type": "workspaces.updated"})
    return {"workspace": ws}


@router.delete("/api/workspaces/{workspace_id}", dependencies=[Depends(require_auth)])
async def delete_workspace(workspace_id: str, request: Request) -> dict[str, Any]:
    store: WorkspaceStore = request.app.state.workspace_store
    ws_hub: ConnectionManager = request.app.state.ws_hub
    deleted = store.delete(workspace_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Workspace not found.")
    await ws_hub.broadcast({"type": "workspaces.updated"})
    return {"ok": True}


@router.put("/api/sessions/{conversation_id}/workspace", dependencies=[Depends(require_auth)])
async def assign_session_workspace(
    conversation_id: str,
    body: AssignWorkspaceRequest,
    request: Request,
) -> dict[str, Any]:
    if not is_valid_conversation_id(conversation_id):
        raise HTTPException(status_code=400, detail="Invalid conversation ID.")
    store: WorkspaceStore = request.app.state.workspace_store
    ws_hub: ConnectionManager = request.app.state.ws_hub
    try:
        res = store.assign(conversation_id, body.workspace_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    await ws_hub.broadcast({"type": "workspaces.updated"})
    return res


@router.get("/api/sessions/{conversation_id}/artifacts", dependencies=[Depends(require_auth)])
async def get_session_artifacts(conversation_id: str, request: Request) -> dict[str, Any]:
    config: WebConfig = request.app.state.config
    items = list_artifacts(conversation_id, brain_dir=config.brain_dir)
    return {"conversation_id": conversation_id, "artifacts": items}


@router.get("/api/sessions/{conversation_id}/artifacts/file", dependencies=[Depends(require_auth)])
async def get_session_artifact_file(
    conversation_id: str,
    request: Request,
    path: str = Query(..., min_length=1),
):
    config: WebConfig = request.app.state.config
    resolved = resolve_artifact_file(conversation_id, path, brain_dir=config.brain_dir)
    if resolved is None:
        raise HTTPException(status_code=404, detail="Artifact tidak ditemukan.")
    file_path, mime = resolved
    if mime.startswith("text/") or file_path.suffix.lower() in (".md", ".json", ".yaml", ".yml", ".py", ".ts", ".tsx", ".js", ".sh", ".toml"):
        content = file_path.read_text(encoding="utf-8", errors="replace")
        return PlainTextResponse(content, media_type="text/plain; charset=utf-8")
    return FileResponse(str(file_path), media_type=mime)


@router.get("/api/status", dependencies=[Depends(require_auth)])
async def get_status(request: Request, refresh: bool = Query(default=False)) -> dict[str, Any]:
    config: WebConfig = request.app.state.config
    manager: SessionRunnerManager = request.app.state.runner_manager
    ws_hub: ConnectionManager = request.app.state.ws_hub
    started_at: float = request.app.state.started_at

    agy_status = await get_agy_server_status(config.agy_bin, force_refresh=refresh)
    return {
        "pid": os.getpid(),
        "uptime": format_uptime(started_at),
        "host": config.host,
        "port": config.port,
        "agy_bin": config.agy_bin,
        "default_cwd": config.cwd,
        "running_sessions": manager.running_conversation_ids(),
        "ws_clients": ws_hub.client_count,
        "agy_server": agy_status,
    }


@router.get("/api/usage", dependencies=[Depends(require_auth)])
async def get_usage(request: Request, refresh: bool = Query(default=False)) -> dict[str, Any]:
    config: WebConfig = request.app.state.config
    return await get_agy_usage(config.agy_bin, force_refresh=refresh)


@router.get("/api/server/health", dependencies=[Depends(require_auth)])
async def server_fast_health(request: Request) -> dict[str, Any]:
    config: WebConfig = request.app.state.config
    ok, reason = fast_probe_agy_server(config.brain_dir)
    return {
        "running": ok,
        "recovering": bool(getattr(request.app.state, "server_recovering", False)),
        "reason": reason,
    }


@router.post("/api/server/{action}", dependencies=[Depends(require_auth)])
async def control_agy_server(action: str, request: Request) -> dict[str, Any]:
    if action not in ("start", "restart", "force_restart"):
        raise HTTPException(status_code=400, detail="Invalid server action.")
    config: WebConfig = request.app.state.config
    ws_hub: ConnectionManager = request.app.state.ws_hub
    request.app.state.server_recovering = True
    await ws_hub.broadcast(
        {
            "type": "server.status",
            "running": False,
            "recovering": True,
            "reason": f"Manual {action} requested...",
        }
    )
    try:
        result = await manage_agy_server(action, agy_bin=config.agy_bin, brain_dir=config.brain_dir)
    finally:
        request.app.state.server_recovering = False

    await ws_hub.broadcast(
        {
            "type": "server.status",
            "running": bool(result.get("ok")),
            "recovering": False,
            "reason": result.get("output", ""),
        }
    )
    invalidate_sessions_cache()
    await ws_hub.broadcast({"type": "session.list_updated"})
    return result


@router.get("/api/update", dependencies=[Depends(require_auth)])
async def check_update(request: Request, check: bool = Query(default=False)) -> dict[str, Any]:
    config: WebConfig = request.app.state.config
    status_info = await get_update_status(fetch_remote=check)
    status_info["auto_update_interval"] = config.auto_update_interval
    return status_info


@router.post("/api/update", dependencies=[Depends(require_auth)])
async def apply_update(request: Request) -> dict[str, Any]:
    manager: SessionRunnerManager = request.app.state.runner_manager
    if manager.running_conversation_ids():
        raise HTTPException(
            status_code=409,
            detail="Cannot update while a session turn is actively running. Wait or stop active turns first.",
        )
    return await perform_update(restart_self=True)


@router.get("/api/models", dependencies=[Depends(require_auth)])
async def get_models(request: Request, refresh: bool = Query(default=False)) -> dict[str, Any]:
    config: WebConfig = request.app.state.config
    try:
        models = await list_agy_models(config.agy_bin, force_refresh=refresh)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {"models": models}


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    config: WebConfig = websocket.app.state.config
    ws_hub: ConnectionManager = websocket.app.state.ws_hub
    manager: SessionRunnerManager = websocket.app.state.runner_manager

    if not is_websocket_authenticated(websocket, config):
        await websocket.close(code=4401)
        return

    await ws_hub.connect(websocket)
    try:
        srv_ok, srv_reason = fast_probe_agy_server(config.brain_dir)
        await websocket.send_json(
            {
                "type": "connected",
                "running_ids": manager.running_conversation_ids(),
                "agy_server_running": srv_ok,
                "agy_server_recovering": bool(getattr(websocket.app.state, "server_recovering", False)),
                "agy_server_reason": srv_reason,
            }
        )
        while True:
            msg = await websocket.receive_text()
            if msg == "ping":
                await websocket.send_json({"type": "pong"})
    except WebSocketDisconnect:
        pass
    finally:
        await ws_hub.disconnect(websocket)
