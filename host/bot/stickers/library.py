"""Persist manually added stickers to disk and upsert stickers.toml."""

from __future__ import annotations

import hashlib
import logging
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

from bot.stickers.format import (
    STICKER_DISK_SUFFIXES,
    STICKER_IMPORT_SUFFIXES,
    encode_for_library,
)
from bot.stickers.wechat_gif import ensure_wechat_sticker_gif

_log = logging.getLogger(__name__)

_ID_RE = re.compile(r"^[a-z0-9_]{2,32}$")
_DESC_MAX = 80


@dataclass(frozen=True)
class ManualSticker:
    """One sticker row written into the local library index."""

    id: str
    file: str
    tags: tuple[str, ...]
    md5: str
    description: str
    source: str = "manual"


def truncate_description(text: str, *, limit: int = _DESC_MAX) -> str:
    """Clamp a sticker description so prompt_block and toml stay compact."""
    body = " ".join((text or "").split())
    if len(body) <= limit:
        return body
    return body[: max(0, limit - 1)].rstrip() + "…"


def normalize_sticker_id(raw: str, content_md5: str) -> str:
    """Return a safe sticker id, or a md5-derived fallback when invalid."""
    candidate = (raw or "").strip().lower().replace("-", "_").replace(" ", "_")
    if _ID_RE.match(candidate):
        return candidate
    return f"s_{content_md5[:10]}"


def content_md5(data: bytes) -> str:
    """Hex MD5 of raw image bytes (before optional re-encode)."""
    return hashlib.md5(data).hexdigest()


class StickerLibrary:
    """Write manually imported stickers under stickers_dir and keep stickers.toml."""

    def __init__(self, stickers_dir: Path, index_path: Path) -> None:
        self._dir = stickers_dir
        self._index = index_path
        self._dir.mkdir(parents=True, exist_ok=True)
        self._md5_index: dict[str, str] | None = None

    def invalidate(self) -> None:
        """Drop the in-memory md5 map so the next lookup reloads from toml/files."""
        self._md5_index = None

    def has_md5(self, digest: str) -> bool:
        """True when this content hash is already registered or present on disk."""
        digest = (digest or "").strip().lower()
        if not digest:
            return False
        return digest in self._ensure_md5_index()

    def import_file(
        self,
        src: Path,
        *,
        sticker_id: str = "",
        description: str = "",
        tags: list[str] | tuple[str, ...] = (),
        convert_to_gif: bool = True,
    ) -> ManualSticker | None:
        """Copy one image into the library; convert stills to WeChat GIF when asked."""
        path = Path(src)
        if not path.is_file():
            _log.warning("sticker import missing file %s", path)
            return None
        if path.suffix.lower() not in STICKER_IMPORT_SUFFIXES:
            _log.warning("sticker import skip unsupported suffix %s", path)
            return None
        try:
            data = path.read_bytes()
        except OSError as exc:
            _log.warning("sticker import read failed path=%s err=%s", path, exc)
            return None
        if not data:
            return None
        digest = content_md5(data)
        if self.has_md5(digest):
            _log.info("sticker import skip duplicate md5=%s", digest[:10])
            return None
        mime = ""
        if convert_to_gif:
            try:
                data, mime = ensure_wechat_sticker_gif(data)
            except ValueError as exc:
                _log.warning("sticker gif normalize failed path=%s err=%s", path, exc)
                return None
            digest = content_md5(data)
            if self.has_md5(digest):
                _log.info("sticker import skip duplicate after gif md5=%s", digest[:10])
                return None
        encoded, suffix, _ = encode_for_library(data, mime)
        if suffix.lower() not in STICKER_DISK_SUFFIXES:
            _log.warning(
                "sticker import refused non-gif result path=%s suffix=%s",
                path,
                suffix,
            )
            return None
        safe_id = normalize_sticker_id(sticker_id or path.stem, digest)
        desc = truncate_description(
            description or path.stem.replace("_", " ").strip() or safe_id
        )
        filename = f"{safe_id}{suffix}"
        dest = self._dir / filename
        if dest.is_file() and content_md5(dest.read_bytes()) != digest:
            filename = f"{safe_id}_{digest[:10]}{suffix}"
            dest = self._dir / filename
            safe_id = normalize_sticker_id(f"{safe_id}_{digest[:10]}", digest)
        dest.write_bytes(encoded)
        clean_tags = tuple(str(tag).strip() for tag in tags if str(tag).strip())[:8]
        entry = ManualSticker(
            id=safe_id,
            file=filename,
            tags=clean_tags,
            md5=digest,
            description=desc,
            source="manual",
        )
        self.upsert_index(entry)
        self.invalidate()
        _log.info(
            "sticker imported id=%s file=%s md5=%s",
            entry.id,
            entry.file,
            digest[:10],
        )
        return entry

    def update_entry(
        self,
        sticker_id: str,
        *,
        new_id: str | None = None,
        description: str | None = None,
    ) -> ManualSticker:
        """Rename id and/or description; keeps the GIF file and toml in sync."""
        located = self._locate(sticker_id)
        if located is None:
            raise ValueError(f"找不到表情：{sticker_id}")
        old_id, path, tags, digest, desc, source = located
        target_id = old_id
        if new_id is not None:
            candidate = (
                (new_id or "").strip().lower().replace("-", "_").replace(" ", "_")
            )
            if not _ID_RE.match(candidate):
                raise ValueError("id 须为 2–32 位小写字母、数字或下划线")
            if candidate != old_id and self._id_taken(candidate):
                raise ValueError(f"id 已被占用：{candidate}")
            target_id = candidate
        if description is not None:
            desc = truncate_description(description)
        filename = path.name
        if target_id != old_id:
            suffix = path.suffix.lower() or ".gif"
            dest = self._dir / f"{target_id}{suffix}"
            if dest.exists() and dest.resolve() != path.resolve():
                dest = self._dir / f"{target_id}_{digest[:10]}{suffix}"
            path.rename(dest)
            path = dest
            filename = path.name
            self._remove_id(old_id)
        entry = ManualSticker(
            id=target_id,
            file=filename,
            tags=tags,
            md5=digest,
            description=desc,
            source=source or "manual",
        )
        self.upsert_index(entry)
        self.invalidate()
        _log.info(
            "sticker updated old_id=%s id=%s file=%s",
            old_id,
            entry.id,
            entry.file,
        )
        return entry

    def upsert_index(self, entry: ManualSticker) -> None:
        """Insert or replace a sticker row in stickers.toml by id."""
        rows = self._load_rows()
        replaced = False
        new_row = {
            "id": entry.id,
            "file": entry.file,
            "tags": list(entry.tags),
            "md5": entry.md5,
            "description": entry.description,
            "source": entry.source,
        }
        for index, row in enumerate(rows):
            if str(row.get("id") or "").strip().lower() == entry.id:
                rows[index] = new_row
                replaced = True
                break
        if not replaced:
            rows.append(new_row)
        self._write_rows(rows)
        self._index.touch()

    def _id_taken(self, sticker_id: str) -> bool:
        """True when toml or a same-stem gif already uses this id."""
        key = (sticker_id or "").strip().lower()
        if not key:
            return False
        for row in self._load_rows():
            if str(row.get("id") or "").strip().lower() == key:
                return True
        path = self._dir / f"{key}.gif"
        return path.is_file()

    def _remove_id(self, sticker_id: str) -> None:
        """Drop a toml row by id without touching the file."""
        key = (sticker_id or "").strip().lower()
        rows = [
            row
            for row in self._load_rows()
            if str(row.get("id") or "").strip().lower() != key
        ]
        self._write_rows(rows)
        self._index.touch()

    def _locate(
        self, sticker_id: str
    ) -> tuple[str, Path, tuple[str, ...], str, str, str] | None:
        """Resolve id → (id, path, tags, md5, description, source)."""
        key = (sticker_id or "").strip().lower()
        if not key:
            return None
        for row in self._load_rows():
            row_id = str(row.get("id") or "").strip().lower()
            if row_id != key:
                continue
            filename = str(row.get("file") or "").strip()
            path = self._dir / filename
            if not path.is_file():
                return None
            tags_raw = row.get("tags") or []
            tags = tuple(
                str(tag).strip()
                for tag in tags_raw
                if isinstance(tags_raw, list) and str(tag).strip()
            )
            digest = str(row.get("md5") or "").strip().lower()
            if not digest:
                digest = content_md5(path.read_bytes())
            desc = truncate_description(str(row.get("description") or ""))
            source = str(row.get("source") or "manual").strip() or "manual"
            return row_id, path, tags, digest, desc, source
        direct = self._dir / f"{key}.gif"
        if direct.is_file():
            digest = content_md5(direct.read_bytes())
            stem = direct.stem.replace("_", " ").strip() or key
            return key, direct, (), digest, stem, "folder"
        if not self._dir.is_dir():
            return None
        for path in sorted(self._dir.iterdir()):
            if not path.is_file() or path.suffix.lower() not in STICKER_DISK_SUFFIXES:
                continue
            digest = content_md5(path.read_bytes())
            sid = normalize_sticker_id(path.stem, digest)
            if sid != key and path.stem.lower() != key:
                continue
            stem = path.stem.replace("_", " ").strip() or sid
            return sid, path, (), digest, stem, "folder"
        return None

    def _ensure_md5_index(self) -> dict[str, str]:
        """Build md5 -> filename from toml rows and existing files."""
        if self._md5_index is not None:
            return self._md5_index
        mapping: dict[str, str] = {}
        for row in self._load_rows():
            digest = str(row.get("md5") or "").strip().lower()
            filename = str(row.get("file") or "").strip()
            if digest and filename:
                mapping[digest] = filename
        for path in self._dir.iterdir() if self._dir.is_dir() else []:
            if not path.is_file() or path.suffix.lower() not in STICKER_DISK_SUFFIXES:
                continue
            try:
                digest = content_md5(path.read_bytes())
            except OSError:
                continue
            mapping.setdefault(digest, path.name)
        self._md5_index = mapping
        return mapping

    def _load_rows(self) -> list[dict]:
        """Load [[sticker]] tables from the index file."""
        if not self._index.is_file():
            return []
        try:
            data = tomllib.loads(self._index.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError):
            _log.exception("failed to read stickers index %s", self._index)
            return []
        rows = data.get("sticker") if isinstance(data, dict) else None
        if not isinstance(rows, list):
            return []
        return [dict(row) for row in rows if isinstance(row, dict)]

    def _write_rows(self, rows: list[dict]) -> None:
        """Rewrite stickers.toml from row dicts."""
        lines = [
            "# Local outbound stickers under data/stickers/.",
            "# Model replies may embed [[sticker:id]] to send one.",
            "# Add files via the console (manual); no auto-learn from chat crops.",
            "",
        ]
        for row in rows:
            sticker_id = str(row.get("id") or "").strip()
            filename = str(row.get("file") or "").strip()
            if not sticker_id or not filename:
                continue
            lines.append("[[sticker]]")
            lines.append(f'id = "{_toml_escape(sticker_id)}"')
            lines.append(f'file = "{_toml_escape(filename)}"')
            tags = row.get("tags") or []
            if isinstance(tags, list) and tags:
                rendered = ", ".join(
                    f'"{_toml_escape(str(tag).strip())}"'
                    for tag in tags
                    if str(tag).strip()
                )
                lines.append(f"tags = [{rendered}]")
            digest = str(row.get("md5") or "").strip()
            if digest:
                lines.append(f'md5 = "{_toml_escape(digest)}"')
            description = truncate_description(str(row.get("description") or ""))
            if description:
                lines.append(f'description = "{_toml_escape(description)}"')
            source = str(row.get("source") or "").strip()
            if source:
                lines.append(f'source = "{_toml_escape(source)}"')
            lines.append("")
        self._index.parent.mkdir(parents=True, exist_ok=True)
        self._index.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def _toml_escape(value: str) -> str:
    """Escape a string for basic TOML double-quoted scalars."""
    return value.replace("\\", "\\\\").replace('"', '\\"')
