"""Admin log HTML coloring for mental draft and tool-call lines."""

from __future__ import annotations

from console import log_view


def test_mental_line_uses_fluorescent_blue() -> None:
    """心理活动 lines render with fluorescent blue body text."""
    line = "2026-11-28 10:00:00,123 INFO 心理活动 session=x 回=是 想='接梗'"
    html = log_view.format_logs_html([line])
    assert log_view._COLOR_MENTAL in html
    assert "心理活动" in html


def test_tool_line_uses_yellow() -> None:
    """llm tool call lines render with yellow body text."""
    line = "2026-11-28 10:00:00,123 INFO llm tool call name=web_search"
    html = log_view.format_logs_html([line])
    assert log_view._COLOR_TOOL in html
    assert "llm tool call" in html


def test_error_outranks_mental_color() -> None:
    """ERROR keeps red even if the message mentions 心理活动."""
    line = "2026-11-28 10:00:00,123 ERROR 心理活动 boom"
    html = log_view.format_logs_html([line])
    assert log_view._COLOR_ERROR in html
    assert log_view._COLOR_MENTAL not in html
