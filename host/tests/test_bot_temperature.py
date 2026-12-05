"""Chat / archive temperature: policy load, clamp, form round-trip, and LLM payload."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest

from bot.config import Settings
from bot.llm.archive import ArchiveLLM
from bot.llm.client import LLMClient
from bot.personas.catalog import PersonaCatalog
from bot.prompt_book import PromptBook
from bot.reply_policy import (
    ReplySettings,
    apply_policy_form,
    clamp_temperature,
    load_reply_settings,
    read_policy_form,
)


def _settings(tmp_path: Path, api_key: str = "test-key") -> Settings:
    """Build Settings pointing at temp data dirs with a dummy API key."""
    data = tmp_path / "data"
    data.mkdir()
    personas = data / "personas"
    personas.mkdir()
    return Settings(
        llm_base_url="https://example.invalid/v1",
        llm_api_key=api_key,
        llm_model="test-model",
        llm_timeout_seconds=5.0,
        llm_tools_enabled=False,
        web_search_enabled=False,
        web_search_max_results=5,
        llm_tool_max_rounds=2,
        archive_llm_base_url="https://example.invalid/v1",
        archive_llm_api_key=api_key,
        archive_llm_model="test-archive",
        memory_max_turns=8,
        data_dir=data,
        reply_policy_path=tmp_path / "reply_policy.toml",
        personas_dir=personas,
        personas_index_path=tmp_path / "personas.toml",
        stickers_dir=data / "stickers",
        stickers_index_path=tmp_path / "stickers.toml",
        allow_chats_path=data / "allow_chats.txt",
        observe_chats_path=data / "observe_chats.txt",
        bot_mode_path=data / "bot_mode.txt",
        wejam_target="127.0.0.1:7701",
        bot_name="bot",
        coalesce_burst_seconds=30.0,
        coalesce_debounce_seconds=3.0,
    )


def test_clamp_temperature_bounds() -> None:
    """Out-of-range and invalid values collapse into [0, 2]."""
    assert clamp_temperature(5.0) == 2.0
    assert clamp_temperature(-1) == 0.0
    assert clamp_temperature("0.55") == pytest.approx(0.55)
    assert clamp_temperature("nope") == 0.0
    assert clamp_temperature(None) == 0.0


def test_load_reply_settings_reads_temperatures(tmp_path: Path) -> None:
    """load_reply_settings keeps fractional chat / archive temperatures."""
    path = tmp_path / "reply_policy.toml"
    path.write_text(
        "chat_temperature = 0.55\narchive_temperature = 0.2\n",
        encoding="utf-8",
    )
    settings = load_reply_settings(path)
    assert settings.chat_temperature == pytest.approx(0.55)
    assert settings.archive_temperature == pytest.approx(0.2)


def test_load_reply_settings_clamps_out_of_range(tmp_path: Path) -> None:
    """Temperatures outside 0–2 are clamped when loading from disk."""
    path = tmp_path / "reply_policy.toml"
    path.write_text(
        "chat_temperature = 5.0\narchive_temperature = -1\n",
        encoding="utf-8",
    )
    settings = load_reply_settings(path)
    assert settings.chat_temperature == 2.0
    assert settings.archive_temperature == 0.0


def test_policy_form_round_trip_preserves_floats_and_comments() -> None:
    """read → apply keeps temperatures and leaves other keys / comments alone."""
    raw = (
        "# keep me\n"
        "enabled = true\n"
        "min_interval_seconds = 90\n"
        "chat_temperature = 0.55\n"
        "archive_temperature = 0.2\n"
        'bot_names = ["bot"]\n'
    )
    values = read_policy_form(raw)
    assert values["chat_temperature"] == pytest.approx(0.55)
    assert values["archive_temperature"] == pytest.approx(0.2)
    values["chat_temperature"] = 1.25
    values["archive_temperature"] = 0.1
    rewritten = apply_policy_form(raw, values)
    assert "# keep me" in rewritten
    assert "min_interval_seconds = 90" in rewritten
    assert 'bot_names = ["bot"]' in rewritten
    assert "chat_temperature = 1.25" in rewritten
    assert "archive_temperature = 0.1" in rewritten
    again = read_policy_form(rewritten)
    assert again["chat_temperature"] == pytest.approx(1.25)
    assert again["archive_temperature"] == pytest.approx(0.1)


def test_llm_client_payload_uses_policy_temperature(tmp_path: Path) -> None:
    """LLMClient puts chat_temperature from policy_provider into the API payload."""
    (tmp_path / "personas.toml").write_text('active = ""\n', encoding="utf-8")
    settings = _settings(tmp_path)
    catalog = PersonaCatalog(settings.personas_index_path, settings.personas_dir)
    captured: list[dict[str, Any]] = []

    async def fake_call(
        self: LLMClient,
        url: str,
        headers: dict[str, str],
        payload: dict[str, Any],
        *,
        label: str,
    ) -> dict[str, Any]:
        captured.append(payload)
        return {"choices": [{"message": {"content": "ok", "tool_calls": []}}]}

    client = LLMClient(
        settings,
        prompts=PromptBook(catalog),
        policy_provider=lambda: ReplySettings(chat_temperature=1.1),
    )
    client._call_api = fake_call.__get__(client, LLMClient)  # type: ignore[method-assign]
    reply = asyncio.run(client.complete([], "hi"))
    assert reply == "ok"
    assert captured
    assert captured[0]["temperature"] == pytest.approx(1.1)


def test_archive_llm_payload_uses_policy_temperature(tmp_path: Path) -> None:
    """ArchiveLLM puts archive_temperature from policy_provider into the API payload."""
    settings = _settings(tmp_path)
    captured: list[dict[str, Any]] = []

    async def fake_call(
        self: ArchiveLLM,
        url: str,
        headers: dict[str, str],
        payload: dict[str, Any],
        *,
        label: str,
    ) -> dict[str, Any]:
        captured.append(payload)
        return {"choices": [{"message": {"content": "digest"}}]}

    client = ArchiveLLM(
        settings,
        policy_provider=lambda: ReplySettings(archive_temperature=0.15),
    )
    client._call_api = fake_call.__get__(client, ArchiveLLM)  # type: ignore[method-assign]
    text = asyncio.run(client.complete_plain("sys", "user"))
    assert text == "digest"
    assert captured
    assert captured[0]["temperature"] == pytest.approx(0.15)
