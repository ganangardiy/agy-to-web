from __future__ import annotations

import asyncio
import fcntl
import json
import logging
import os
import pty
import re
import shlex
import signal
import struct
import subprocess
import termios
from dataclasses import asdict
from typing import Any, Awaitable, Callable, Optional

from ..config import WebConfig, detect_agy_bin
from .ansi import clean_terminal_output
from .cli_exec import build_agy_env
from .history import (
    extract_questions_from_tool_call,
    extract_steps_from_tool_call,
    read_transcript_entries,
    resolve_transcript_path,
    summarize_tool_call,
)
from .sessions import invalidate_sessions_cache
from .status import ensure_agy_server_running

logger = logging.getLogger("agy-to-web")

_UUID_DIR_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)

EventCallback = Callable[[dict[str, Any]], Awaitable[None]]


def list_brain_conversation_ids(brain_dir: str) -> set[str]:
    root = os.path.expanduser(brain_dir)
    if not os.path.isdir(root):
        return set()
    return {name for name in os.listdir(root) if _UUID_DIR_RE.match(name)}


def _max_step_index(entries: list[dict[str, Any]]) -> int:
    max_idx = -1
    for entry in entries:
        idx = entry.get("step_index")
        if isinstance(idx, int) and idx > max_idx:
            max_idx = idx
    return max_idx


class _TranscriptTailer:
    """
    Incremental JSONL tailer: tracks byte offset so active streaming turns
    only parse newly appended lines instead of re-reading the entire transcript.
    """

    def __init__(self, path: Optional[str], start_at_eof: bool = False) -> None:
        self.path = path
        self.offset = 0
        self.entries: list[dict[str, Any]] = []
        if start_at_eof and path and os.path.isfile(path):
            try:
                self.offset = os.path.getsize(path)
            except OSError:
                self.offset = 0

    def attach(self, path: Optional[str]) -> None:
        if path and path != self.path:
            self.path = path
            self.offset = 0

    def poll(self) -> list[dict[str, Any]]:
        if not self.path:
            return self.entries
        try:
            st = os.stat(self.path)
        except OSError:
            return self.entries

        if st.st_size < self.offset:
            # File truncated/replaced; reset cleanly
            self.offset = 0
            self.entries = []

        if st.st_size == self.offset:
            return self.entries

        try:
            with open(self.path, "rb") as f:
                f.seek(self.offset)
                chunk = f.read()
        except OSError:
            return self.entries

        if not chunk:
            return self.entries

        last_nl = chunk.rfind(b"\n")
        if last_nl == -1:
            return self.entries

        complete = chunk[: last_nl + 1]
        self.offset += len(complete)
        for raw_line in complete.decode("utf-8", errors="replace").splitlines():
            raw_line = raw_line.strip()
            if not raw_line:
                continue
            try:
                self.entries.append(json.loads(raw_line))
            except json.JSONDecodeError:
                continue
        return self.entries


_CONFIRM_RE = re.compile(
    r"(\[y/n\]|\(y/n\)|allow once|allow always|deny|approve|permission|confirm.*enter|yes\s*/\s*no)",
    flags=re.IGNORECASE,
)


def _extract_turn_snapshot(after_user: list[dict[str, Any]]) -> dict[str, Any]:
    turn_texts: list[str] = []
    thinking: list[str] = []
    tool_calls: list[dict[str, Any]] = []
    steps: list[dict[str, Any]] = []
    question_block: Optional[dict[str, Any]] = None
    model = ""
    latest_step = -1

    for e in after_user:
        step_idx = e.get("step_index", -1)
        if isinstance(step_idx, int) and step_idx > latest_step:
            latest_step = step_idx

        if e.get("type") == "GENERIC" and question_block is not None:
            if isinstance(step_idx, int) and step_idx > question_block["step_index"]:
                question_block["answered"] = True
            continue

        if e.get("type") == "PLANNER_RESPONSE" and e.get("source") == "MODEL":
            if question_block is not None and isinstance(step_idx, int) and step_idx > question_block["step_index"]:
                question_block["answered"] = True
            if e.get("model"):
                model = str(e.get("model"))
            th = e.get("thinking")
            if isinstance(th, str) and th.strip():
                thinking.append(th.strip())
            raw_tools = e.get("tool_calls")
            if isinstance(raw_tools, list):
                for tc in raw_tools:
                    parsed_steps = extract_steps_from_tool_call(tc)
                    if parsed_steps is not None:
                        steps = [asdict(s) for s in parsed_steps]
                        continue
                    parsed_q = extract_questions_from_tool_call(
                        tc,
                        step_index=step_idx if isinstance(step_idx, int) else 0,
                    )
                    if parsed_q is not None:
                        question_block = asdict(parsed_q)
                        continue
                    s = summarize_tool_call(tc, step_index=step_idx if isinstance(step_idx, int) else 0)
                    if s:
                        tool_calls.append(asdict(s))
            content = e.get("content")
            if isinstance(content, str) and content.strip():
                turn_texts.append(content.strip())

    return {
        "text": "\n\n".join(turn_texts).strip(),
        "thinking": thinking,
        "tool_calls": tool_calls,
        "steps": steps,
        "question_block": question_block,
        "pending_confirmation": None,
        "model": model,
        "step_index": latest_step,
    }


class AgyRunner:
    """
    Submits prompts to the live shared `agy server` via
    `agy --server --conversation=<id> --prompt-interactive=<prompt>` in a hidden PTY,
    and streams clean updates directly from the conversation transcript JSONL.
    """

    def __init__(
        self,
        agy_bin: str = "",
        cwd: str = "~",
        extra_args: str = "",
        brain_dir: str = "~/.gemini/antigravity-cli/brain",
    ) -> None:
        self.agy_bin = detect_agy_bin(agy_bin)
        self.cwd = os.path.expanduser(cwd or "~")
        self.extra_args = shlex.split(extra_args) if extra_args.strip() else []
        self.brain_dir = brain_dir

        self._proc: Optional[subprocess.Popen] = None
        self._master_fd: Optional[int] = None
        self._cancelled = False
        self._pty_chunks: list[bytes] = []

    @property
    def is_running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def send_input(self, text: str) -> bool:
        """Write raw keystrokes/input directly to the attached hidden PTY."""
        if not self.is_running or self._master_fd is None:
            return False
        try:
            os.write(self._master_fd, text.encode("utf-8"))
            self._pty_chunks = []
            return True
        except OSError:
            return False

    def detect_pty_confirmation(self) -> Optional[str]:
        if not self._pty_chunks:
            return None
        tail = clean_terminal_output(
            b"".join(self._pty_chunks[-6:]).decode("utf-8", errors="replace")
        ).strip()
        if not tail:
            return None
        snippet = tail[-320:].strip()
        if _CONFIRM_RE.search(snippet):
            return snippet
        return None

    async def stop(self) -> bool:
        """Interrupt the active turn on agy server and disconnect the hidden PTY client."""
        if not self.is_running or self._proc is None:
            return False
        self._cancelled = True
        if self._master_fd is not None:
            try:
                os.write(self._master_fd, b"\x1b\x03")
            except OSError:
                pass
        await asyncio.sleep(0.4)
        self._terminate_client()
        return True

    def _terminate_client(self) -> None:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None

        if self._master_fd is not None:
            if loop is not None:
                try:
                    loop.remove_reader(self._master_fd)
                except Exception:
                    pass
            try:
                os.close(self._master_fd)
            except OSError:
                pass
            self._master_fd = None

        if self._proc is not None and self._proc.poll() is None:
            try:
                os.killpg(os.getpgid(self._proc.pid), signal.SIGTERM)
            except OSError:
                self._proc.terminate()
            try:
                self._proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(os.getpgid(self._proc.pid), signal.SIGKILL)
                except OSError:
                    self._proc.kill()
                try:
                    self._proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    pass
        self._proc = None

    def _drain_pty(self) -> None:
        if self._master_fd is None:
            return
        try:
            while True:
                try:
                    data = os.read(self._master_fd, 4096)
                    if not data:
                        break
                    self._pty_chunks.append(data)
                    if len(self._pty_chunks) > 20:
                        self._pty_chunks = self._pty_chunks[-10:]
                except BlockingIOError:
                    break
        except OSError:
            pass

    def _spawn_pty(self, cmd: list[str], cwd_override: Optional[str] = None) -> int:
        env = build_agy_env()
        env["TERM"] = "xterm-256color"

        use_cwd = os.path.expanduser(cwd_override) if cwd_override else self.cwd
        if not os.path.isdir(use_cwd):
            use_cwd = os.path.expanduser("~")

        master_fd, slave_fd = pty.openpty()
        winsize = struct.pack("HHHH", 40, 120, 0, 0)
        fcntl.ioctl(master_fd, termios.TIOCSWINSZ, winsize)

        try:
            self._proc = subprocess.Popen(
                cmd,
                stdin=slave_fd,
                stdout=slave_fd,
                stderr=slave_fd,
                cwd=use_cwd,
                env=env,
                preexec_fn=os.setsid,
                close_fds=True,
            )
        except Exception:
            os.close(master_fd)
            os.close(slave_fd)
            raise
        finally:
            try:
                os.close(slave_fd)
            except OSError:
                pass

        flags = fcntl.fcntl(master_fd, fcntl.F_GETFL)
        fcntl.fcntl(master_fd, fcntl.F_SETFL, flags | os.O_NONBLOCK)
        self._master_fd = master_fd

        loop = asyncio.get_running_loop()
        loop.add_reader(master_fd, self._drain_pty)
        return master_fd

    async def ask(
        self,
        conversation_id: str,
        prompt: str,
        on_update: Optional[Callable[[dict[str, Any]], Awaitable[None]]] = None,
        cwd_override: Optional[str] = None,
        model: Optional[str] = None,
    ) -> tuple[dict[str, Any], int, bool]:
        """Submit `prompt` to `conversation_id` on the running shared `agy server`."""
        if self.is_running:
            raise RuntimeError("This session is still processing a previous message.")

        self._cancelled = False
        self._pty_chunks = []

        transcript_path = resolve_transcript_path(conversation_id, self.brain_dir)
        baseline_step = _max_step_index(read_transcript_entries(transcript_path))
        tailer = _TranscriptTailer(transcript_path, start_at_eof=True)

        cmd = [
            self.agy_bin,
            "--server",
            f"--conversation={conversation_id}",
            *self.extra_args,
        ]
        if model and model.strip():
            cmd.append(f"--model={model.strip()}")
        cmd.append(f"--prompt-interactive={prompt}")

        logger.info("Submitting prompt | conv=%s | baseline_step=%d", conversation_id, baseline_step)
        self._spawn_pty(cmd, cwd_override=cwd_override)

        loop = asyncio.get_running_loop()
        user_step_seen: Optional[int] = None
        last_signature = ""
        final_candidate_step: Optional[int] = None
        final_candidate_time: Optional[float] = None
        last_snapshot: dict[str, Any] = {
            "text": "",
            "thinking": [],
            "tool_calls": [],
            "model": "",
            "step_index": baseline_step,
        }

        try:
            while True:
                await asyncio.sleep(0.4)

                if self._cancelled:
                    return last_snapshot, 0, True

                if transcript_path is None:
                    transcript_path = resolve_transcript_path(conversation_id, self.brain_dir)
                    tailer.attach(transcript_path)

                entries = tailer.poll()
                new_entries = [
                    e
                    for e in entries
                    if isinstance(e.get("step_index"), int) and e["step_index"] > baseline_step
                ]

                if user_step_seen is None:
                    for e in new_entries:
                        if e.get("type") == "USER_INPUT" and e.get("source") == "USER_EXPLICIT":
                            user_step_seen = e["step_index"]
                            logger.info(
                                "Prompt accepted | conv=%s | user_step=%d",
                                conversation_id,
                                user_step_seen,
                            )
                            break

                if self._proc is not None and self._proc.poll() is not None and user_step_seen is None:
                    rc = self._proc.returncode
                    raw_err = clean_terminal_output(
                        b"".join(self._pty_chunks).decode("utf-8", errors="replace")
                    ).strip()
                    last_snapshot["error"] = (
                        f"Gagal terhubung ke `agy server` (exit {rc}). "
                        f"Pastikan `agy server start` sudah berjalan.\n{raw_err[-600:]}"
                    )
                    return last_snapshot, rc or 1, False

                if user_step_seen is None:
                    continue

                after_user = [e for e in new_entries if e["step_index"] > user_step_seen]
                if not after_user:
                    continue

                snapshot = _extract_turn_snapshot(after_user)
                if not snapshot.get("question_block") or snapshot["question_block"].get("answered"):
                    conf = self.detect_pty_confirmation()
                    if conf:
                        snapshot["pending_confirmation"] = conf
                last_snapshot = snapshot
                steps_sig = ",".join(s.get("status", "") for s in snapshot.get("steps", []))
                qb = snapshot.get("question_block")
                q_sig = f"{qb['step_index']}:{qb['answered']}" if qb else ""
                c_sig = "1" if snapshot.get("pending_confirmation") else "0"
                sig = f"{snapshot['step_index']}:{len(snapshot['text'])}:{len(snapshot['tool_calls'])}:{len(snapshot['thinking'])}:{steps_sig}:{q_sig}:{c_sig}"
                if sig != last_signature and on_update:
                    last_signature = sig
                    await on_update(snapshot)

                latest_entry = after_user[-1]
                is_final_planner = (
                    latest_entry.get("type") == "PLANNER_RESPONSE"
                    and latest_entry.get("source") == "MODEL"
                    and latest_entry.get("status") == "DONE"
                    and not latest_entry.get("tool_calls")
                )

                if is_final_planner:
                    step_num = latest_entry["step_index"]
                    now = loop.time()
                    if final_candidate_step != step_num:
                        final_candidate_step = step_num
                        final_candidate_time = now
                    elif final_candidate_time is not None and (now - final_candidate_time) >= 0.8:
                        logger.info("Turn completed | conv=%s | final_step=%d", conversation_id, step_num)
                        return last_snapshot, 0, False
                else:
                    final_candidate_step = None
                    final_candidate_time = None
        finally:
            self._terminate_client()

    async def create_and_ask(
        self,
        prompt: str,
        on_created: Optional[Callable[[str], Awaitable[None]]] = None,
        on_update: Optional[Callable[[str, dict[str, Any]], Awaitable[None]]] = None,
        cwd_override: Optional[str] = None,
        model: Optional[str] = None,
    ) -> tuple[Optional[str], dict[str, Any], int, bool]:
        """Create a new conversation on `agy server` and stream its first reply."""
        if self.is_running:
            raise RuntimeError("Runner is already creating a new session.")

        self._cancelled = False
        self._pty_chunks = []

        existing_ids = list_brain_conversation_ids(self.brain_dir)
        cmd = [
            self.agy_bin,
            "--server",
            *self.extra_args,
        ]
        if model and model.strip():
            cmd.append(f"--model={model.strip()}")
        cmd.append(f"--prompt-interactive={prompt}")

        logger.info("Creating new conversation on shared agy server")
        self._spawn_pty(cmd, cwd_override=cwd_override)

        loop = asyncio.get_running_loop()
        conversation_id: Optional[str] = None
        transcript_path: Optional[str] = None
        tailer = _TranscriptTailer(None, start_at_eof=False)
        user_step_seen: Optional[int] = None
        last_signature = ""
        final_candidate_step: Optional[int] = None
        final_candidate_time: Optional[float] = None
        last_snapshot: dict[str, Any] = {
            "text": "",
            "thinking": [],
            "tool_calls": [],
            "model": "",
            "step_index": -1,
        }
        started_at = loop.time()

        try:
            while True:
                await asyncio.sleep(0.4)

                if self._cancelled:
                    return conversation_id, last_snapshot, 0, True

                if conversation_id is None:
                    current_ids = list_brain_conversation_ids(self.brain_dir)
                    diff = current_ids - existing_ids
                    if diff:
                        root = os.path.expanduser(self.brain_dir)
                        conversation_id = max(
                            diff,
                            key=lambda cid: os.path.getmtime(os.path.join(root, cid)),
                        )
                        logger.info("Detected new conversation | conv=%s", conversation_id)
                        if on_created:
                            await on_created(conversation_id)
                    elif self._proc is not None and self._proc.poll() is not None:
                        rc = self._proc.returncode
                        raw_err = clean_terminal_output(
                            b"".join(self._pty_chunks).decode("utf-8", errors="replace")
                        ).strip()
                        last_snapshot["error"] = (
                            f"Gagal membuat sesi baru di `agy server` (exit {rc}).\n{raw_err[-600:]}"
                        )
                        return None, last_snapshot, rc or 1, False
                    elif (loop.time() - started_at) > 45.0:
                        last_snapshot["error"] = "Timed out waiting for new session on `agy server`."
                        return None, last_snapshot, 1, False
                    continue

                if transcript_path is None:
                    transcript_path = resolve_transcript_path(conversation_id, self.brain_dir)
                    tailer.attach(transcript_path)

                entries = tailer.poll()
                if user_step_seen is None:
                    for e in entries:
                        if e.get("type") == "USER_INPUT" and e.get("source") == "USER_EXPLICIT":
                            user_step_seen = e["step_index"]
                            break
                    continue

                after_user = [
                    e
                    for e in entries
                    if isinstance(e.get("step_index"), int) and e["step_index"] > user_step_seen
                ]
                if not after_user:
                    continue

                snapshot = _extract_turn_snapshot(after_user)
                if not snapshot.get("question_block") or snapshot["question_block"].get("answered"):
                    conf = self.detect_pty_confirmation()
                    if conf:
                        snapshot["pending_confirmation"] = conf
                last_snapshot = snapshot
                steps_sig = ",".join(s.get("status", "") for s in snapshot.get("steps", []))
                qb = snapshot.get("question_block")
                q_sig = f"{qb['step_index']}:{qb['answered']}" if qb else ""
                c_sig = "1" if snapshot.get("pending_confirmation") else "0"
                sig = f"{snapshot['step_index']}:{len(snapshot['text'])}:{len(snapshot['tool_calls'])}:{len(snapshot['thinking'])}:{steps_sig}:{q_sig}:{c_sig}"
                if sig != last_signature and on_update:
                    last_signature = sig
                    await on_update(conversation_id, snapshot)

                latest_entry = after_user[-1]
                is_final_planner = (
                    latest_entry.get("type") == "PLANNER_RESPONSE"
                    and latest_entry.get("source") == "MODEL"
                    and latest_entry.get("status") == "DONE"
                    and not latest_entry.get("tool_calls")
                )

                if is_final_planner:
                    step_num = latest_entry["step_index"]
                    now = loop.time()
                    if final_candidate_step != step_num:
                        final_candidate_step = step_num
                        final_candidate_time = now
                    elif final_candidate_time is not None and (now - final_candidate_time) >= 0.8:
                        logger.info(
                            "New session turn completed | conv=%s | final_step=%d",
                            conversation_id,
                            step_num,
                        )
                        return conversation_id, last_snapshot, 0, False
                else:
                    final_candidate_step = None
                    final_candidate_time = None
        finally:
            self._terminate_client()


class SessionRunnerManager:
    """Manages parallel non-blocking AgyRunner instances per conversation."""

    def __init__(self, config: WebConfig, emit: EventCallback) -> None:
        self.config = config
        self.emit = emit
        self._runners: dict[str, AgyRunner] = {}
        self._tasks: dict[str, asyncio.Task] = {}
        self._live_snapshots: dict[str, dict[str, Any]] = {}

    def _get_runner(self, conv_id: str) -> AgyRunner:
        runner = self._runners.get(conv_id)
        if runner is None:
            runner = AgyRunner(
                agy_bin=self.config.agy_bin,
                cwd=self.config.cwd,
                extra_args=self.config.extra_args,
                brain_dir=self.config.brain_dir,
            )
            self._runners[conv_id] = runner
        return runner

    def running_conversation_ids(self) -> list[str]:
        return [cid for cid, r in self._runners.items() if r.is_running]

    def is_running(self, conv_id: str) -> bool:
        runner = self._runners.get(conv_id)
        return runner is not None and runner.is_running

    def get_live_snapshot(self, conv_id: str) -> Optional[dict[str, Any]]:
        if not self.is_running(conv_id):
            return None
        return self._live_snapshots.get(conv_id)

    async def submit_message(
        self,
        conversation_id: str,
        prompt: str,
        cwd_override: Optional[str] = None,
        model: Optional[str] = None,
    ) -> None:
        if self.is_running(conversation_id):
            raise RuntimeError("This session is still processing a previous message.")

        runner = self._get_runner(conversation_id)
        self._live_snapshots[conversation_id] = {
            "text": "",
            "thinking": [],
            "tool_calls": [],
            "model": "",
            "step_index": -1,
        }

        async def _run() -> None:
            await self.emit(
                {
                    "type": "turn.started",
                    "conversation_id": conversation_id,
                    "prompt": prompt,
                }
            )
            await self.emit({"type": "session.list_updated"})

            ok_srv, srv_msg = await ensure_agy_server_running(self.config.agy_bin, self.config.brain_dir)
            if not ok_srv:
                await self.emit(
                    {
                        "type": "turn.error",
                        "conversation_id": conversation_id,
                        "message": f"agy server could not be started automatically.\n{srv_msg}",
                    }
                )
                self._live_snapshots.pop(conversation_id, None)
                self._tasks.pop(conversation_id, None)
                await self.emit({"type": "session.list_updated"})
                return

            async def _on_update(snapshot: dict[str, Any]) -> None:
                self._live_snapshots[conversation_id] = snapshot
                await self.emit(
                    {
                        "type": "turn.update",
                        "conversation_id": conversation_id,
                        "snapshot": snapshot,
                    }
                )

            try:
                snapshot, rc, cancelled = await runner.ask(
                    conversation_id=conversation_id,
                    prompt=prompt,
                    on_update=_on_update,
                    cwd_override=cwd_override,
                    model=model,
                )
                if rc != 0 and snapshot.get("error"):
                    await self.emit(
                        {
                            "type": "turn.error",
                            "conversation_id": conversation_id,
                            "message": snapshot["error"],
                        }
                    )
                else:
                    await self.emit(
                        {
                            "type": "turn.completed",
                            "conversation_id": conversation_id,
                            "snapshot": snapshot,
                            "cancelled": cancelled,
                        }
                    )
            except Exception as exc:
                logger.exception("Runner error on conv=%s", conversation_id)
                await self.emit(
                    {
                        "type": "turn.error",
                        "conversation_id": conversation_id,
                        "message": str(exc),
                    }
                )
            finally:
                self._live_snapshots.pop(conversation_id, None)
                self._tasks.pop(conversation_id, None)
                invalidate_sessions_cache()
                await self.emit({"type": "session.list_updated"})

        self._tasks[conversation_id] = asyncio.create_task(_run())

    async def create_session(
        self,
        prompt: str,
        cwd_override: Optional[str] = None,
        model: Optional[str] = None,
    ) -> str:
        """
        Launch a new session via `agy --server --prompt-interactive=<prompt>`,
        wait until its new conversation UUID is created, and continue streaming in background.
        """
        ok_srv, srv_msg = await ensure_agy_server_running(self.config.agy_bin, self.config.brain_dir)
        if not ok_srv:
            raise RuntimeError(f"agy server could not be started automatically.\n{srv_msg}")

        temp_runner = AgyRunner(
            agy_bin=self.config.agy_bin,
            cwd=self.config.cwd,
            extra_args=self.config.extra_args,
            brain_dir=self.config.brain_dir,
        )
        created_future: asyncio.Future[str] = asyncio.get_running_loop().create_future()

        async def _run_new() -> None:
            conv_id_holder: Optional[str] = None

            async def _on_created(new_id: str) -> None:
                nonlocal conv_id_holder
                conv_id_holder = new_id
                self._runners[new_id] = temp_runner
                self._live_snapshots[new_id] = {
                    "text": "",
                    "thinking": [],
                    "tool_calls": [],
                    "model": "",
                    "step_index": -1,
                }
                if not created_future.done():
                    created_future.set_result(new_id)
                invalidate_sessions_cache()
                await self.emit(
                    {
                        "type": "turn.started",
                        "conversation_id": new_id,
                        "prompt": prompt,
                    }
                )
                await self.emit({"type": "session.list_updated"})

            async def _on_update(cid: str, snapshot: dict[str, Any]) -> None:
                self._live_snapshots[cid] = snapshot
                await self.emit(
                    {
                        "type": "turn.update",
                        "conversation_id": cid,
                        "snapshot": snapshot,
                    }
                )

            try:
                cid, snapshot, rc, cancelled = await temp_runner.create_and_ask(
                    prompt=prompt,
                    on_created=_on_created,
                    on_update=_on_update,
                    cwd_override=cwd_override,
                    model=model,
                )
                if cid is None:
                    err = snapshot.get("error") or "Gagal membuat sesi baru."
                    if not created_future.done():
                        created_future.set_exception(RuntimeError(err))
                    return

                if rc != 0 and snapshot.get("error"):
                    await self.emit(
                        {
                            "type": "turn.error",
                            "conversation_id": cid,
                            "message": snapshot["error"],
                        }
                    )
                else:
                    await self.emit(
                        {
                            "type": "turn.completed",
                            "conversation_id": cid,
                            "snapshot": snapshot,
                            "cancelled": cancelled,
                        }
                    )
            except Exception as exc:
                if not created_future.done():
                    created_future.set_exception(exc)
                elif conv_id_holder:
                    await self.emit(
                        {
                            "type": "turn.error",
                            "conversation_id": conv_id_holder,
                            "message": str(exc),
                        }
                    )
            finally:
                if conv_id_holder:
                    self._live_snapshots.pop(conv_id_holder, None)
                    self._tasks.pop(conv_id_holder, None)
                invalidate_sessions_cache()
                await self.emit({"type": "session.list_updated"})

        task = asyncio.create_task(_run_new())
        new_conv_id = await created_future
        self._tasks[new_conv_id] = task
        return new_conv_id

    async def stop_session(self, conversation_id: str) -> bool:
        runner = self._runners.get(conversation_id)
        if runner is None or not runner.is_running:
            return False
        stopped = await runner.stop()
        await self.emit({"type": "session.list_updated"})
        return stopped

    def send_pty_input(self, conversation_id: str, text: str) -> bool:
        runner = self._runners.get(conversation_id)
        if runner is None or not runner.is_running:
            return False
        return runner.send_input(text)

    async def answer_question(
        self,
        conversation_id: str,
        prompt: str,
        option_indices: Optional[list[int]] = None,
    ) -> dict[str, Any]:
        """
        Answer a pending `ask_question` prompt.
        1. If the runner has a live PTY attached and we have single-select option indices,
           try answering directly in the TUI PTY and wait briefly to confirm it advanced.
        2. Otherwise (or if PTY didn't advance), cleanly stop any idle waiting client
           and submit the structured answer as a regular prompt on `agy server`.
        """
        runner = self._runners.get(conversation_id)
        snap = self._live_snapshots.get(conversation_id)
        qb = snap.get("question_block") if isinstance(snap, dict) else None

        if (
            runner is not None
            and runner.is_running
            and qb is not None
            and not qb.get("answered")
            and option_indices
            and len(option_indices) == len(qb.get("questions", []))
            and all(isinstance(i, int) and i >= 0 for i in option_indices)
            and not any(q.get("is_multi_select") for q in qb.get("questions", []))
        ):
            for idx in option_indices:
                seq = ("\x1b[B" * idx) + "\r"
                runner.send_input(seq)
                await asyncio.sleep(0.25)

            # Wait up to 2.5s to verify transcript advanced past ask_question
            for _ in range(10):
                await asyncio.sleep(0.25)
                cur = self._live_snapshots.get(conversation_id)
                cur_qb = cur.get("question_block") if isinstance(cur, dict) else None
                if cur is None or (cur_qb and cur_qb.get("answered")):
                    return {"ok": True, "mode": "pty"}

            # PTY keystrokes didn't advance -> stop waiting PTY and fall back to prompt submission
            await self.stop_session(conversation_id)
            await asyncio.sleep(0.3)

        elif runner is not None and runner.is_running:
            await self.stop_session(conversation_id)
            await asyncio.sleep(0.3)

        await self.submit_message(conversation_id=conversation_id, prompt=prompt)
        return {"ok": True, "mode": "prompt"}

    async def shutdown_all(self) -> None:
        for cid in list(self._runners.keys()):
            runner = self._runners[cid]
            if runner.is_running:
                await runner.stop()
