from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, field
from typing import Any, Optional

_USER_REQUEST_RE = re.compile(
    r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>",
    flags=re.DOTALL,
)


@dataclass
class ToolCallSummary:
    name: str
    summary: str = ""
    step_index: int = 0


@dataclass
class ChatMessage:
    id: str
    role: str  # "user" or "assistant"
    text: str
    step_index: int
    created_at: str = ""
    model: str = ""
    thinking: list[str] = field(default_factory=list)
    tool_calls: list[ToolCallSummary] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "role": self.role,
            "text": self.text,
            "step_index": self.step_index,
            "created_at": self.created_at,
            "model": self.model,
            "thinking": self.thinking,
            "tool_calls": [asdict(tc) for tc in self.tool_calls],
        }


def extract_user_text(raw: str) -> str:
    match = _USER_REQUEST_RE.search(raw)
    if match:
        return match.group(1).strip()
    return raw.strip()


def summarize_tool_call(tc: Any, step_index: int = 0) -> Optional[ToolCallSummary]:
    if not isinstance(tc, dict):
        return None
    name = str(tc.get("name") or "").strip()
    if not name:
        return None
    args = tc.get("args")
    summary = ""
    if isinstance(args, dict):
        for key in ("Path", "path", "CommandLine", "toolSummary", "query", "Description", "Role", "action"):
            val = args.get(key)
            if isinstance(val, str) and val.strip():
                summary = val.strip()
                break
        if len(summary) > 120:
            summary = summary[:117] + "..."
    return ToolCallSummary(name=name, summary=summary, step_index=step_index)


def resolve_transcript_path(
    conversation_id: str,
    brain_dir: str = "~/.gemini/antigravity-cli/brain",
) -> Optional[str]:
    base = os.path.join(
        os.path.expanduser(brain_dir),
        conversation_id,
        ".system_generated",
        "logs",
    )
    for filename in ("transcript_full.jsonl", "transcript.jsonl"):
        candidate = os.path.join(base, filename)
        if os.path.isfile(candidate):
            return candidate
    return None


def first_user_message_preview(
    conversation_id: str,
    brain_dir: str = "~/.gemini/antigravity-cli/brain",
    max_len: int = 60,
) -> Optional[str]:
    """Return a short single-line preview of the first explicit user prompt, or None if none exists."""
    path = resolve_transcript_path(conversation_id, brain_dir)
    if not path:
        return None
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line or '"USER_INPUT"' not in line:
                    continue
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if entry.get("type") == "USER_INPUT" and entry.get("source") == "USER_EXPLICIT":
                    content = entry.get("content")
                    if isinstance(content, str):
                        text = extract_user_text(content)
                        first_line = " ".join(text.split())
                        if first_line:
                            if len(first_line) > max_len:
                                return first_line[: max_len - 1].rstrip() + "…"
                            return first_line
    except OSError:
        return None
    return None


def read_transcript_entries(path: Optional[str]) -> list[dict[str, Any]]:
    if not path or not os.path.isfile(path):
        return []
    entries: list[dict[str, Any]] = []
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return entries


def parse_chat_messages(entries: list[dict[str, Any]]) -> list[ChatMessage]:
    """
    Convert raw transcript entries into Claude-style grouped chat turns:
    - Each USER_EXPLICIT USER_INPUT becomes a user message.
    - Consecutive PLANNER_RESPONSE steps before the next user message are grouped
      into one assistant turn with combined thinking, tool calls, and text blocks.
    """
    messages: list[ChatMessage] = []
    current_assistant: Optional[ChatMessage] = None
    text_parts: list[str] = []

    def flush_assistant() -> None:
        nonlocal current_assistant, text_parts
        if current_assistant is not None:
            current_assistant.text = "\n\n".join(text_parts).strip()
            if current_assistant.text or current_assistant.tool_calls or current_assistant.thinking:
                messages.append(current_assistant)
        current_assistant = None
        text_parts = []

    for idx, entry in enumerate(entries):
        entry_type = entry.get("type")
        source = entry.get("source")
        step_index = entry.get("step_index")
        if not isinstance(step_index, int):
            step_index = idx
        created_at = str(entry.get("created_at") or "")

        if entry_type == "USER_INPUT" and source == "USER_EXPLICIT":
            content = entry.get("content")
            if isinstance(content, str):
                text = extract_user_text(content)
                if text:
                    flush_assistant()
                    messages.append(
                        ChatMessage(
                            id=f"step-{step_index}",
                            role="user",
                            text=text,
                            step_index=step_index,
                            created_at=created_at,
                        )
                    )
        elif entry_type == "PLANNER_RESPONSE" and source == "MODEL":
            if current_assistant is None:
                current_assistant = ChatMessage(
                    id=f"step-{step_index}",
                    role="assistant",
                    text="",
                    step_index=step_index,
                    created_at=created_at,
                    model=str(entry.get("model") or ""),
                )
            else:
                current_assistant.step_index = step_index
                if created_at:
                    current_assistant.created_at = created_at
                if entry.get("model"):
                    current_assistant.model = str(entry.get("model"))

            thinking = entry.get("thinking")
            if isinstance(thinking, str) and thinking.strip():
                current_assistant.thinking.append(thinking.strip())

            raw_tools = entry.get("tool_calls")
            if isinstance(raw_tools, list):
                for tc in raw_tools:
                    summary = summarize_tool_call(tc, step_index=step_index)
                    if summary:
                        current_assistant.tool_calls.append(summary)

            content = entry.get("content")
            if isinstance(content, str) and content.strip():
                text_parts.append(content.strip())

    flush_assistant()
    return messages


def load_conversation_messages(
    conversation_id: str,
    limit: int = 80,
    before_step: Optional[int] = None,
    brain_dir: str = "~/.gemini/antigravity-cli/brain",
) -> tuple[list[ChatMessage], bool]:
    """
    Load grouped chat messages with optional pagination.
    Returns `(messages, has_more)`.
    """
    path = resolve_transcript_path(conversation_id, brain_dir)
    if not path:
        return [], False

    all_messages = parse_chat_messages(read_transcript_entries(path))
    if before_step is not None:
        all_messages = [m for m in all_messages if m.step_index < before_step]

    if limit > 0 and len(all_messages) > limit:
        return all_messages[-limit:], True
    return all_messages, False
