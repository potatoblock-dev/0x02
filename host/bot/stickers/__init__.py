"""Local sticker catalog, manual library, and reply-marker parsing."""

from bot.stickers.catalog import StickerCatalog, StickerEntry
from bot.stickers.library import ManualSticker, StickerLibrary
from bot.stickers.markers import (
    ReplySegment,
    StickerSeg,
    TextSeg,
    drop_echoed_stickers,
    memory_text_for_segments,
    parse_reply_segments,
)

__all__ = [
    "StickerCatalog",
    "StickerEntry",
    "ManualSticker",
    "StickerLibrary",
    "ReplySegment",
    "StickerSeg",
    "TextSeg",
    "drop_echoed_stickers",
    "memory_text_for_segments",
    "parse_reply_segments",
]
