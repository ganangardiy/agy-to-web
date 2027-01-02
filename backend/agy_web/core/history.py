from __future__ import annotations

import json
import os
import re
from collections import OrderedDict
from dataclasses import asdict, dataclass, field
from typing import Any, Optional

_USER_REQUEST_RE = re.compile(
    r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>",
    flags=re.DOTALL,
)

_HISTORY_CACHE_MAX = 16
_PREVIEW_CACHE_MAX = 128
_history_cache: "OrderedDict[tuple[str, int, int], list[ChatMessage]]" = OrderedDict()
_preview_cache: "OrderedDict[tuple[str, int, int], Optional[str]]" = OrderedDict()


@dataclass
class ToolCallSummary:
    name: str
    summary: str = ""
    step_index: int = 0


@dataclass
class StepItem:
    title: str
    status: str  # pending | in_progress | done | skipped | failed


@dataclass
class QuestionItem:
    question: str
    options: list[str] = field(default_factory=list)
    is_multi_select: bool = False


@dataclass
class QuestionBlock:
    step_index: int
    questions: list[QuestionItem] = field(default_factory=list)
    answered: bool = False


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
    steps: list[StepItem] = field(default_factory=list)
    question_block: Optional[QuestionBlock] = None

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
            "steps": [asdict(s) for s in self.steps],
            "question_block": asdict(self.question_block) if self.question_block else None,
        }


def extract_user_text(raw: str) -> str:
    match = _USER_REQUEST_RE.search(raw)
    if match:
        return match.group(1).strip()
    return raw.strip()


def extract_steps_from_tool_call(tc: Any) -> Optional[list[StepItem]]:
    if not isinstance(tc, dict) or tc.get("name") != "update_steps":
        return None
    args = tc.get("args")
    if not isinstance(args, dict):
        return None
    raw_steps = args.get("steps")
    if not isinstance(raw_steps, list):
        return None
    parsed: list[StepItem] = []
    for item in raw_steps:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        status = str(item.get("status") or "pending").strip()
        if title:
            parsed.append(StepItem(title=title, status=status))
    return parsed if parsed else None


def extract_questions_from_tool_call(tc: Any, step_index: int = 0) -> Optional[QuestionBlock]:
    if not isinstance(tc, dict) or tc.get("name") != "ask_question":
        return None
    args = tc.get("args")
    if not isinstance(args, dict):
        return None
    raw_qs = args.get("questions")
    if not isinstance(raw_qs, list):
        return None
    items: list[QuestionItem] = []
    for q in raw_qs:
        if not isinstance(q, dict):
            continue
        q_text = str(q.get("question") or "").strip()
        raw_opts = q.get("options")
        opts = [str(o).strip() for o in raw_opts if str(o).strip()] if isinstance(raw_opts, list) else []
        multi = bool(q.get("is_multi_select", False))
        if q_text:
            items.append(QuestionItem(question=q_text, options=opts, is_multi_select=multi))
    if not items:
        return None
    return QuestionBlock(step_index=step_index, questions=items, answered=False)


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
        st = os.stat(path)
    except OSError:
        return None

    cache_key = (path, st.st_mtime_ns, st.st_size)
    if cache_key in _preview_cache:
        _preview_cache.move_to_end(cache_key)
        return _preview_cache[cache_key]

    result: Optional[str] = None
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
                                result = first_line[: max_len - 1].rstrip() + "…"
                            else:
                                result = first_line
                            break
    except OSError:
        return None

    _preview_cache[cache_key] = result
    if len(_preview_cache) > _PREVIEW_CACHE_MAX:
        _preview_cache.popitem(last=False)
    return result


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
            if (
                current_assistant.text
                or current_assistant.tool_calls
                or current_assistant.thinking
                or current_assistant.steps
                or current_assistant.question_block is not None
            ):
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
                    if current_assistant is not None and current_assistant.question_block is not None:
                        current_assistant.question_block.answered = True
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
        elif entry_type == "GENERIC" and current_assistant is not None and current_assistant.question_block is not None:
            if step_index > current_assistant.question_block.step_index:
                current_assistant.question_block.answered = True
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
                if current_assistant.question_block is not None and step_index > current_assistant.question_block.step_index:
                    current_assistant.question_block.answered = True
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
                    parsed_steps = extract_steps_from_tool_call(tc)
                    if parsed_steps is not None:
                        current_assistant.steps = parsed_steps
                        continue
                    parsed_q = extract_questions_from_tool_call(tc, step_index=step_index)
                    if parsed_q is not None:
                        current_assistant.question_block = parsed_q
                        continue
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
    Load grouped chat messages with optional pagination and stat-keyed LRU caching.
    Returns `(messages, has_more)`.
    """
    path = resolve_transcript_path(conversation_id, brain_dir)
    if not path:
        return [], False

    try:
        st = os.stat(path)
        cache_key = (path, st.st_mtime_ns, st.st_size)
    except OSError:
        return [], False

    all_messages = _history_cache.get(cache_key)
    if all_messages is not None:
        _history_cache.move_to_end(cache_key)
    else:
        all_messages = parse_chat_messages(read_transcript_entries(path))
        _history_cache[cache_key] = all_messages
        if len(_history_cache) > _HISTORY_CACHE_MAX:
            _history_cache.popitem(last=False)

    if before_step is not None:
        filtered = [m for m in all_messages if m.step_index < before_step]
    else:
        filtered = all_messages

    if limit > 0 and len(filtered) > limit:
        return filtered[-limit:], True
    return filtered, False
