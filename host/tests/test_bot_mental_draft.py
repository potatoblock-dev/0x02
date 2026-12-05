"""Mental-draft 想/回 peel: log-only, never in outbound body."""

from __future__ import annotations

from bot.mental_draft import parse_mental_draft


def test_parse_draft_yes_with_separator() -> None:
    """想/回 then --- then body; body has no draft lines."""
    raw = "想：被点名了接半句\n回：是\n---\n行\n\n---\n咋了"
    draft = parse_mental_draft(raw)
    assert draft.had_draft is True
    assert draft.thought == "被点名了接半句"
    assert draft.should_reply is True
    assert draft.body == "行\n\n---\n咋了"
    assert "想：" not in draft.body
    assert "回：" not in draft.body


def test_parse_draft_no_skips_body() -> None:
    """回：否 keeps should_reply False even if model wrote body afterward."""
    raw = "想：别人在聊吃饭\n回：否\n---\n插一句多余"
    draft = parse_mental_draft(raw)
    assert draft.should_reply is False
    assert draft.thought == "别人在聊吃饭"


def test_parse_without_draft_keeps_full_body() -> None:
    """Legacy replies without 想/回 stay unchanged as body."""
    raw = "嗯 在的"
    draft = parse_mental_draft(raw)
    assert draft.had_draft is False
    assert draft.should_reply is None
    assert draft.body == "嗯 在的"


def test_strip_leaked_draft_lines_inside_body() -> None:
    """Any leftover 想：/回： lines are removed from outbound body."""
    raw = "想：试一下\n回：是\n---\n你好\n想：泄漏\n回：是\n后面"
    draft = parse_mental_draft(raw)
    assert draft.body == "你好\n后面"
    assert "想：" not in draft.body
    assert "回：" not in draft.body


def test_ascii_colon_variants() -> None:
    """ASCII colon forms are accepted."""
    draft = parse_mental_draft("想: half\n回: 是\n喵")
    assert draft.thought == "half"
    assert draft.should_reply is True
    assert draft.body == "喵"
