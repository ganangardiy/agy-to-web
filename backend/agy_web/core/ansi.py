from __future__ import annotations

import re

_OSC_RE = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
_CSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_ESC_OTHER_RE = re.compile(r"\x1b(?:[()][0-9A-Za-z]|[@-Z\\-_])")
_CTRL_RE = re.compile(r"[\x00-\x07\x0b\x0c\x0e-\x1f\x7f]")


def _apply_backspaces(text: str) -> str:
    if "\x08" not in text:
        return text
    out: list[str] = []
    for ch in text:
        if ch == "\x08":
            if out and out[-1] != "\n":
                out.pop()
        else:
            out.append(ch)
    return "".join(out)


def _collapse_carriage_returns(text: str) -> str:
    if "\r" not in text:
        return text
    lines = text.split("\n")
    cleaned: list[str] = []
    for line in lines:
        if "\r" in line:
            chosen = ""
            for part in line.split("\r"):
                if part:
                    chosen = part
            cleaned.append(chosen)
        else:
            cleaned.append(line)
    return "\n".join(cleaned)


def clean_terminal_output(raw: str) -> str:
    """Strip ANSI escape sequences and normalize terminal control characters."""
    text = raw.replace("\r\n", "\n")
    text = _OSC_RE.sub("", text)
    text = _CSI_RE.sub("", text)
    text = _ESC_OTHER_RE.sub("", text)
    text = _CTRL_RE.sub("", text)
    text = _apply_backspaces(text)
    text = _collapse_carriage_returns(text)
    return text
