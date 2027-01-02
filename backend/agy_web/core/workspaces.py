from __future__ import annotations

import json
import os
import secrets
import time
from pathlib import Path
from typing import Any, Optional


def default_workspaces_path() -> Path:
    configured = os.getenv("WORKSPACES_FILE", "").strip()
    if configured:
        return Path(os.path.expanduser(configured))
    return Path.home() / ".config" / "agy-to-web" / "workspaces.json"


class WorkspaceStore:
    """
    Lightweight JSON store for session workspaces (folders) and session->workspace assignments.
    Stored outside the git repo (~/.config/agy-to-web/workspaces.json) so auto-updates stay clean.
    """

    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = path or default_workspaces_path()

    def _load(self) -> dict[str, Any]:
        if not self.path.is_file():
            return {"workspaces": [], "assignments": {}}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                return {"workspaces": [], "assignments": {}}
            workspaces = data.get("workspaces")
            assignments = data.get("assignments")
            return {
                "workspaces": workspaces if isinstance(workspaces, list) else [],
                "assignments": assignments if isinstance(assignments, dict) else {},
            }
        except Exception:
            return {"workspaces": [], "assignments": {}}

    def _save(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)

    def get_all(self) -> dict[str, Any]:
        return self._load()

    def create(self, name: str, cwd: str = "") -> dict[str, Any]:
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("Workspace name cannot be empty.")
        data = self._load()
        ws = {
            "id": f"ws-{secrets.token_hex(4)}",
            "name": clean_name[:60],
            "cwd": cwd.strip(),
            "created_at": int(time.time()),
        }
        data["workspaces"].append(ws)
        self._save(data)
        return ws

    def update(
        self,
        ws_id: str,
        name: Optional[str] = None,
        cwd: Optional[str] = None,
    ) -> Optional[dict[str, Any]]:
        data = self._load()
        for ws in data["workspaces"]:
            if ws.get("id") == ws_id:
                if name is not None:
                    clean_name = name.strip()
                    if not clean_name:
                        raise ValueError("Workspace name cannot be empty.")
                    ws["name"] = clean_name[:60]
                if cwd is not None:
                    ws["cwd"] = cwd.strip()
                self._save(data)
                return ws
        return None

    def delete(self, ws_id: str) -> bool:
        data = self._load()
        before = len(data["workspaces"])
        data["workspaces"] = [w for w in data["workspaces"] if w.get("id") != ws_id]
        if len(data["workspaces"]) == before:
            return False
        data["assignments"] = {
            cid: wid for cid, wid in data["assignments"].items() if wid != ws_id
        }
        self._save(data)
        return True

    def assign(self, conversation_id: str, workspace_id: Optional[str]) -> dict[str, Any]:
        data = self._load()
        if not workspace_id:
            data["assignments"].pop(conversation_id, None)
            self._save(data)
            return {"conversation_id": conversation_id, "workspace_id": None}

        valid_ids = {w.get("id") for w in data["workspaces"]}
        if workspace_id not in valid_ids:
            raise KeyError("Workspace not found.")

        data["assignments"][conversation_id] = workspace_id
        self._save(data)
        return {"conversation_id": conversation_id, "workspace_id": workspace_id}

    def remove_session(self, conversation_id: str) -> None:
        data = self._load()
        if conversation_id in data["assignments"]:
            data["assignments"].pop(conversation_id, None)
            self._save(data)
