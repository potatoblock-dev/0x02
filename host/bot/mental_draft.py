"""Parse leading 想/回 mental-draft lines out of model replies (log-only)."""

from __future__ import annotations

import re
from dataclasses import dataclass

_THOUGHT = re.compile(r"^想\s*[:：]\s*(.*)$")
_REPLY = re.compile(r"^回\s*[:：]\s*(.*)$")
_YES = frozenset({"是", "要", "回", "yes", "y", "true", "1", "ok"})
_NO = frozenset({"否", "不", "不回", "no", "n", "false", "0"})


@dataclass(frozen=True)
class MentalDraft:
    """Split result: private scratch (log) vs outbound body (WeChat)."""

    thought: str
    should_reply: bool | None
    body: str
    had_draft: bool


def parse_mental_draft(raw: str) -> MentalDraft:
    """Peel leading 想：/回： lines; never leave those prefixes in *body*.

    Format (optional):
        想：一句处境判断
        回：是|否
        ---
        要发出去的正文（可再含气泡分隔 ---）

    Missing draft → whole text is body. ``回：否`` → should_reply False.
    """
    text = (raw or "").replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        return MentalDraft(thought="", should_reply=None, body="", had_draft=False)

    lines = text.split("\n")
    i = 0
    while i < len(lines) and not lines[i].strip():
        i += 1

    thought = ""
    should_reply: bool | None = None
    had_draft = False
    # Only consume a short leading header block (thought / reply / blanks).
    while i < len(lines):
        stripped = lines[i].strip()
        if not stripped:
            i += 1
            continue
        thought_match = _THOUGHT.match(stripped)
        if thought_match:
            thought = (thought_match.group(1) or "").strip()
            had_draft = True
            i += 1
            continue
        reply_match = _REPLY.match(stripped)
        if reply_match:
            should_reply = _parse_should_reply(reply_match.group(1) or "")
            had_draft = True
            i += 1
            continue
        break

    if had_draft and i < len(lines) and lines[i].strip() == "---":
        i += 1
        while i < len(lines) and not lines[i].strip():
            i += 1

    body = "\n".join(lines[i:]).strip() if had_draft else text.strip()
    body = _strip_leaked_draft_lines(body)
    return MentalDraft(
        thought=thought,
        should_reply=should_reply,
        body=body,
        had_draft=had_draft,
    )


def _parse_should_reply(raw: str) -> bool:
    """Map 回：答案 to bool; ambiguous non-否 answers default to True."""
    ans = (raw or "").strip().lower()
    if not ans:
        return True
    head = ans.split()[0] if ans.split() else ans
    compact = head.replace("。", "").replace(".", "")
    if compact in _NO or ans.startswith("否") or ans.startswith("不"):
        return False
    if compact in _YES or ans.startswith("是") or ans.startswith("要"):
        return True
    if "否" in ans[:4] or ans.startswith("不回"):
        return False
    return True


def _strip_leaked_draft_lines(body: str) -> str:
    """Drop any line that is still a 想：/回： header so it cannot reach WeChat."""
    kept: list[str] = []
    for line in (body or "").split("\n"):
        stripped = line.strip()
        if _THOUGHT.match(stripped) or _REPLY.match(stripped):
            continue
        kept.append(line)
    return "\n".join(kept).strip()
