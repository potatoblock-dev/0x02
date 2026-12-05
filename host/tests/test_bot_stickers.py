"""Sticker markers, WeChat GIF normalize, catalog, and TextSender segments."""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from bot.eyes import HandsRejected
from bot.prompt_book import PromptBook
from bot.reply import TextSender, memory_reply_text
from bot.stickers.catalog import StickerCatalog
from bot.stickers.library import StickerLibrary
from bot.stickers.markers import StickerSeg, TextSeg, parse_reply_segments
from bot.stickers.wechat_gif import ensure_wechat_sticker_gif


class _FakeHands:
    """Record send_text / send_image calls for TextSender tests."""

    def __init__(self) -> None:
        self.texts: list[tuple[str, str]] = []
        self.images: list[tuple[str, bytes, str]] = []
        self.reject_image = False

    def send_text(self, chat: str, text: str) -> None:
        """Append one outbound text bubble."""
        self.texts.append((chat, text))

    def send_image(self, chat: str, data: bytes, mime: str = "") -> None:
        """Append one outbound image bubble, or raise when reject_image is set."""
        if self.reject_image:
            raise HandsRejected("fake reject")
        self.images.append((chat, data, mime))


def _write_png(path: Path, *, size: tuple[int, int] = (80, 60)) -> None:
    """Write a tiny RGB PNG for import/normalize tests."""
    image = Image.new("RGB", size, color=(20, 140, 220))
    image.save(path, format="PNG")


def test_parse_reply_segments_known_and_unknown() -> None:
    """Known sticker markers become StickerSeg; unknown ids are dropped."""
    segs = parse_reply_segments(
        "先看看 [[sticker:ok]] 再试试 [[sticker:nope]]",
        known_ids={"ok"},
    )
    assert len(segs) == 3
    assert isinstance(segs[0], TextSeg) and segs[0].text == "先看看"
    assert isinstance(segs[1], StickerSeg) and segs[1].sticker_id == "ok"
    assert isinstance(segs[2], TextSeg) and "nope" not in segs[2].text
    assert "[[sticker" not in segs[2].text


def test_parse_reply_segments_without_allowlist_keeps_markers() -> None:
    """When known_ids is None, any well-formed sticker id is kept."""
    segs = parse_reply_segments("[[sticker:any_id]]")
    assert segs == [StickerSeg(sticker_id="any_id")]


def test_memory_reply_text_keeps_canonical_marker() -> None:
    """Memory serialization uses [[sticker:id]], not the legacy Chinese form."""
    body = memory_reply_text("哈哈 [[sticker:wave]]", known_ids={"wave"})
    assert body == "哈哈\n[[sticker:wave]]"


def test_dash_bubbles_stay_separate_segments() -> None:
    """--- must produce separate TextSegs so WeChat sends multiple bubbles."""
    segs = parse_reply_segments("第一句\n\n---\n\n第二句")
    assert segs == [TextSeg(text="第一句"), TextSeg(text="第二句")]
    body = memory_reply_text("第一句\n\n---\n\n第二句")
    assert body == "第一句\n---\n第二句"


def test_ensure_wechat_sticker_gif_converts_png(tmp_path: Path) -> None:
    """Still PNG becomes a true GIF under the edge/size caps."""
    src = tmp_path / "still.png"
    _write_png(src, size=(400, 300))
    data, mime = ensure_wechat_sticker_gif(src.read_bytes())
    assert mime == "image/gif"
    assert data.startswith((b"GIF87a", b"GIF89a"))
    assert len(data) < 500_000
    with Image.open(__import__("io").BytesIO(data)) as image:
        assert max(image.size) <= 240


def test_library_import_and_catalog_hot_reload(tmp_path: Path) -> None:
    """Manual import writes GIF + toml; catalog picks it up after invalidate."""
    stickers_dir = tmp_path / "stickers"
    index = tmp_path / "stickers.toml"
    stickers_dir.mkdir()
    src = tmp_path / "hi.png"
    _write_png(src)
    library = StickerLibrary(stickers_dir, index)
    entry = library.import_file(src, sticker_id="hi", description="打招呼")
    assert entry is not None
    assert entry.id == "hi"
    assert entry.file.endswith(".gif")
    assert (stickers_dir / entry.file).is_file()
    catalog = StickerCatalog(index, stickers_dir)
    assert catalog.path_for("hi") is not None
    assert "hi" in catalog.known_ids()
    block = catalog.prompt_block()
    assert "[[sticker:hi]]" in block
    assert "打招呼" in block


def test_catalog_folder_scan_without_toml_row(tmp_path: Path) -> None:
    """Loose files in data/stickers appear as folder-sourced stickers."""
    stickers_dir = tmp_path / "stickers"
    stickers_dir.mkdir()
    gif_path = stickers_dir / "loose.gif"
    Image.new("RGB", (40, 40), color=(1, 2, 3)).save(gif_path, format="GIF")
    catalog = StickerCatalog(tmp_path / "missing.toml", stickers_dir)
    assert catalog.path_for("loose") == gif_path.resolve()
    assert catalog.known_ids() == ["loose"]


def test_catalog_ignores_non_gif_loose_files(tmp_path: Path) -> None:
    """PNG/JPG dropped in the folder are not treated as stickers."""
    stickers_dir = tmp_path / "stickers"
    stickers_dir.mkdir()
    png_path = stickers_dir / "still.png"
    _write_png(png_path)
    catalog = StickerCatalog(tmp_path / "missing.toml", stickers_dir)
    assert catalog.known_ids() == []
    assert catalog.path_for("still") is None


def test_suggest_sticker_id_from_filename() -> None:
    """Filename stems become safe sticker ids for the add dialog."""
    from console.sticker_browser import suggest_sticker_id

    assert suggest_sticker_id(Path("/tmp/Wave-Hand.png")) == "wave_hand"
    assert suggest_sticker_id(Path("/tmp/你好.gif")) == "sticker"


def test_library_import_respects_meta(tmp_path: Path) -> None:
    """Manual import uses caller-provided id and description."""
    stickers_dir = tmp_path / "stickers"
    index = tmp_path / "stickers.toml"
    stickers_dir.mkdir()
    src = tmp_path / "raw.png"
    _write_png(src)
    library = StickerLibrary(stickers_dir, index)
    entry = library.import_file(src, sticker_id="wave", description="挥手打招呼")
    assert entry is not None
    assert entry.id == "wave"
    assert entry.description == "挥手打招呼"


def test_library_update_id_and_description(tmp_path: Path) -> None:
    """update_entry renames the gif and rewrites description in toml."""
    stickers_dir = tmp_path / "stickers"
    index = tmp_path / "stickers.toml"
    stickers_dir.mkdir()
    src = tmp_path / "hi.png"
    _write_png(src)
    library = StickerLibrary(stickers_dir, index)
    entry = library.import_file(src, sticker_id="hi", description="打招呼")
    assert entry is not None
    updated = library.update_entry("hi", new_id="wave", description="挥手")
    assert updated.id == "wave"
    assert updated.description == "挥手"
    assert updated.file.startswith("wave")
    assert (stickers_dir / updated.file).is_file()
    assert not (stickers_dir / "hi.gif").exists()
    catalog = StickerCatalog(index, stickers_dir)
    assert catalog.path_for("wave") is not None
    assert catalog.path_for("hi") is None
    assert "挥手" in catalog.prompt_block()


def test_text_sender_segments_mock_hands(tmp_path: Path) -> None:
    """TextSender sends text then image segments through mock hands."""
    stickers_dir = tmp_path / "stickers"
    stickers_dir.mkdir()
    gif_path = stickers_dir / "wave.gif"
    Image.new("RGB", (32, 32), color=(9, 9, 9)).save(gif_path, format="GIF")
    index = tmp_path / "stickers.toml"
    index.write_text(
        '[[sticker]]\nid = "wave"\nfile = "wave.gif"\ndescription = "挥手"\n',
        encoding="utf-8",
    )
    catalog = StickerCatalog(index, stickers_dir)
    hands = _FakeHands()
    sender = TextSender(
        hands,  # type: ignore[arg-type]
        resolve_sticker=catalog.path_for,
        known_sticker_ids=lambda: set(catalog.known_ids()),
    )
    sent = sender.send_bubbles("文件传输助手", "嗨 [[sticker:wave]]")
    assert sent == 2
    assert hands.texts == [("文件传输助手", "嗨")]
    assert len(hands.images) == 1
    assert hands.images[0][0] == "文件传输助手"
    assert hands.images[0][2] == "image/gif"
    assert hands.images[0][1].startswith((b"GIF87a", b"GIF89a"))


def test_text_sender_sends_dash_as_two_bubbles() -> None:
    """--- in a reply becomes two send_text calls, not one joined bubble."""
    hands = _FakeHands()
    sender = TextSender(hands)  # type: ignore[arg-type]
    sent = sender.send_bubbles("文件传输助手", "第一句\n\n---\n\n第二句")
    assert sent == 2
    assert hands.texts == [
        ("文件传输助手", "第一句"),
        ("文件传输助手", "第二句"),
    ]


def test_prompt_book_injects_sticker_block(tmp_path: Path) -> None:
    """PromptBook appends catalog.prompt_block when stickers are wired."""
    personas = tmp_path / "personas" / "default"
    personas.mkdir(parents=True)
    (personas / "persona.txt").write_text("人设正文", encoding="utf-8")
    index_personas = tmp_path / "personas.toml"
    index_personas.write_text(
        'active = "default"\n\n[[persona]]\nid = "default"\n',
        encoding="utf-8",
    )
    stickers_dir = tmp_path / "stickers"
    stickers_dir.mkdir()
    Image.new("RGB", (24, 24), color=(0, 0, 0)).save(
        stickers_dir / "ok.gif", format="GIF"
    )
    stickers_index = tmp_path / "stickers.toml"
    stickers_index.write_text(
        '[[sticker]]\nid = "ok"\nfile = "ok.gif"\ndescription = "OK"\n',
        encoding="utf-8",
    )
    from bot.personas.catalog import PersonaCatalog

    catalog = PersonaCatalog(index_personas, tmp_path / "personas")
    stickers = StickerCatalog(stickers_index, stickers_dir)
    book = PromptBook(catalog, stickers=stickers)
    text = book.system_text()
    assert "【可用本地表情】" in text
    assert "[[sticker:ok]]" in text
