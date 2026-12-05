"""Normalize images into WeChat-friendly sticker GIF bytes (manual library)."""

from __future__ import annotations

import io
import logging

from PIL import Image

from bot.stickers.format import KIND_GIF, detect_image_kind

_log = logging.getLogger(__name__)

# ChineseBQB-style chat sticker heuristics (not store submission rules).
_MAX_EDGE = 240
_MAX_BYTES = 500_000


def ensure_wechat_sticker_gif(data: bytes) -> tuple[bytes, str]:
    """Return (gif_bytes, image/gif) suitable for WeChat emotion-ish send.

    Multi-frame GIFs are kept when already GIF and under the size cap.
    Still images (including single-frame or PNG/JPEG/WebP) become a true
    single-frame GIF, longest edge <= 240, file < 500KB when possible.
    """
    raw = bytes(data or b"")
    if not raw:
        raise ValueError("empty image")
    kind = detect_image_kind(raw)
    if kind.container == KIND_GIF:
        if len(raw) > _MAX_BYTES:
            raise ValueError(f"gif too large ({len(raw)} > {_MAX_BYTES})")
        if kind.animated:
            return raw, "image/gif"
        # Single-frame GIF already in library: keep when under the edge cap.
        if _gif_within_edge(raw, _MAX_EDGE):
            return raw, "image/gif"
    return _encode_still_gif(raw), "image/gif"


def _gif_within_edge(data: bytes, max_edge: int) -> bool:
    """True when a GIF's longest edge is already within max_edge."""
    try:
        with Image.open(io.BytesIO(data)) as image:
            return max(image.size) <= max_edge
    except OSError:
        return False


def _encode_still_gif(data: bytes) -> bytes:
    """Encode one still frame as a real GIF89a under size/edge caps."""
    image = Image.open(io.BytesIO(data))
    image.seek(0)
    image = _still_mode(image)
    image = _fit_max_edge(image, _MAX_EDGE)
    buf = io.BytesIO()
    # Single frame; preserve transparency when RGBA.
    save_kw: dict = {"format": "GIF", "save_all": False, "optimize": True}
    if image.mode == "RGBA":
        # Pillow GIF needs palette; convert with alpha via quantized RGBA→P.
        alpha = image.split()[-1]
        image = image.convert("RGB").convert(
            "P", palette=Image.Palette.ADAPTIVE, colors=255
        )
        mask = Image.eval(alpha, lambda a: 255 if a <= 128 else 0)
        image.paste(255, mask=mask)
        save_kw["transparency"] = 255
    elif image.mode != "P":
        image = image.convert("P", palette=Image.Palette.ADAPTIVE, colors=256)
    image.save(buf, **save_kw)
    out = buf.getvalue()
    if len(out) > _MAX_BYTES:
        raise ValueError(f"encoded gif too large ({len(out)} > {_MAX_BYTES})")
    if not out.startswith((b"GIF87a", b"GIF89a")):
        raise ValueError("encode did not produce a GIF")
    return out


def _fit_max_edge(image: Image.Image, max_edge: int) -> Image.Image:
    """Shrink so the longest edge is at most max_edge; never upscale."""
    w, h = image.size
    longest = max(w, h)
    if longest <= max_edge or longest <= 0:
        return image
    scale = max_edge / float(longest)
    nw = max(1, int(round(w * scale)))
    nh = max(1, int(round(h * scale)))
    return image.resize((nw, nh), Image.Resampling.LANCZOS)


def _still_mode(image: Image.Image) -> Image.Image:
    """RGB or RGBA so encode keeps transparency when present."""
    if image.mode in {"RGB", "RGBA"}:
        return image
    if image.mode in {"P", "LA"} or "A" in image.mode:
        return image.convert("RGBA")
    return image.convert("RGB")
