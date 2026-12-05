"""Send model output as WeChat text / sticker bubbles through WeChatEyes."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from pathlib import Path

from bot.eyes import HandsRejected, HandsUnavailable, WeChatEyes
from bot.stickers.markers import (
    StickerSeg,
    TextSeg,
    memory_text_for_segments,
    parse_reply_segments,
)
from bot.stickers.wechat_gif import ensure_wechat_sticker_gif

_log = logging.getLogger(__name__)


class TextSender:
    """Split a reply into text/sticker segments and send each through WeChatEyes."""

    def __init__(
        self,
        hands: WeChatEyes,
        *,
        resolve_sticker: Callable[[str], Path | None] | None = None,
        known_sticker_ids: Callable[[], set[str]] | None = None,
    ) -> None:
        """Keep the eyes handle and optional sticker catalog hooks."""
        self._hands = hands
        self._resolve_sticker = resolve_sticker
        self._known_sticker_ids = known_sticker_ids

    def known_ids(self) -> set[str] | None:
        """Return the current allowlist of sticker ids, or None if unrestricted."""
        if self._known_sticker_ids is None:
            return None
        return set(self._known_sticker_ids())

    def send(self, chat: str, text: str) -> bool:
        """Send one text bubble. False when the eyes reject it."""
        try:
            self._hands.send_text(chat, text)
        except (HandsRejected, HandsUnavailable) as exc:
            _log.warning("send_text failed chat=%s detail=%s", chat, exc)
            return False
        return True

    def send_sticker(self, chat: str, path: Path) -> bool:
        """Paste-send one local image/GIF after WeChat GIF normalization."""
        try:
            raw = path.read_bytes()
        except OSError as exc:
            _log.warning("sticker read failed path=%s err=%s", path, exc)
            return False
        try:
            data, mime = ensure_wechat_sticker_gif(raw)
        except ValueError as exc:
            _log.warning("sticker normalize failed path=%s err=%s", path, exc)
            return False
        send_image = getattr(self._hands, "send_image", None)
        if not callable(send_image):
            _log.warning("send_image unsupported on this bridge")
            return False
        try:
            send_image(chat, data, mime)
        except (HandsRejected, HandsUnavailable) as exc:
            _log.warning("send_image failed chat=%s detail=%s", chat, exc)
            return False
        return True

    def send_bubbles(self, chat: str, reply: str) -> int:
        """Send text/sticker segments; return how many were delivered (0 = none)."""
        known = self.known_ids()
        segments = parse_reply_segments(reply, known_ids=known)
        if not segments:
            return 0
        sent = 0
        for seg in segments:
            if isinstance(seg, TextSeg):
                if not self.send(chat, seg.text):
                    _log.warning(
                        "send_bubbles partial chat=%s sent=%s text", chat, sent
                    )
                    return sent
                sent += 1
                continue
            if self._resolve_sticker is None:
                _log.warning("sticker id=%s dropped: no resolver", seg.sticker_id)
                continue
            path = self._resolve_sticker(seg.sticker_id)
            if path is None:
                _log.warning("sticker unresolved id=%s skipped", seg.sticker_id)
                continue
            if not self.send_sticker(chat, path):
                _log.warning(
                    "send_bubbles partial chat=%s sent=%s sticker=%s",
                    chat,
                    sent,
                    seg.sticker_id,
                )
                return sent
            sent += 1
        return sent


def strip_sticker_markers(text: str) -> str:
    """Drop sticker markers, keeping only text segments (legacy / display)."""
    segments = parse_reply_segments(text, known_ids=set())
    return memory_text_for_segments(
        [seg for seg in segments if isinstance(seg, TextSeg)]
    )


def split_bubbles(text: str) -> list[str]:
    """Split on --- then drop sticker markers from each chunk (legacy helper)."""
    raw = (text or "").strip()
    if not raw:
        return []
    chunks = re.split(r"\n\s*---\s*\n", raw)
    out: list[str] = []
    for chunk in chunks:
        cleaned = strip_sticker_markers(chunk).strip()
        if cleaned:
            out.append(cleaned)
    return out


def memory_reply_text(reply: str, *, known_ids: set[str] | None = None) -> str:
    """Serialize a model reply for short-term memory with canonical sticker markers."""
    return memory_text_for_segments(parse_reply_segments(reply, known_ids=known_ids))
