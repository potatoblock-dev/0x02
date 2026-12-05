"""Sole place that decides whether chat and archive LLMs are split or shared."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from bot.config import Settings
from bot.llm.archive import ArchiveLLM
from bot.llm.client import LLMClient
from bot.llm.types import ArchiveCompleter, ChatCompleter
from bot.prompt_book import PromptBook

if TYPE_CHECKING:
    from bot.reply_policy import ReplySettings


def build_chat_llm(
    settings: Settings,
    prompts: PromptBook | None = None,
    policy_provider: Callable[[], ReplySettings] | None = None,
) -> ChatCompleter:
    """Build the reply-path LLM (persona-aware)."""
    return LLMClient(settings, prompts=prompts, policy_provider=policy_provider)


def build_archive_llm(
    settings: Settings,
    policy_provider: Callable[[], ReplySettings] | None = None,
) -> ArchiveCompleter:
    """Build the archive-path LLM (no PromptBook).

    Merge later: return the same object as build_chat_llm when LLMClient
    satisfies ArchiveCompleter, or introduce ARCHIVE_LLM_MODE=shared here.
    """
    return ArchiveLLM(settings, policy_provider=policy_provider)
