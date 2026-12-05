"""Qt helpers: accept dragged files and notify the admin window."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QEvent, QObject, pyqtSignal
from PyQt6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent
from PyQt6.QtWidgets import QWidget

_TEXT_SUFFIXES = frozenset({".txt", ".md", ".text", ".json"})


class FileDropFilter(QObject):
    """Event filter that accepts local files with configured suffixes."""

    files_dropped = pyqtSignal(object)

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        suffixes: frozenset[str] | set[str] | None = None,
        allow_dirs: bool = True,
    ) -> None:
        """Attach to ``parent``; ``suffixes`` defaults to text/json imports."""
        super().__init__(parent)
        self._suffixes = frozenset(
            s.lower() for s in (suffixes if suffixes is not None else _TEXT_SUFFIXES)
        )
        self._allow_dirs = allow_dirs

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        """Handle drag-enter / drop for local importable files."""
        etype = event.type()
        if etype == QEvent.Type.DragEnter and isinstance(event, QDragEnterEvent):
            if self._urls_have_importable(event.mimeData().urls()):
                event.acceptProposedAction()
                return True
            return False
        if etype == QEvent.Type.DragMove and isinstance(event, QDragMoveEvent):
            if self._urls_have_importable(event.mimeData().urls()):
                event.acceptProposedAction()
                return True
            return False
        if etype == QEvent.Type.Drop and isinstance(event, QDropEvent):
            paths = self._paths_from_urls(event.mimeData().urls())
            if paths:
                event.acceptProposedAction()
                self.files_dropped.emit(paths)
                return True
            return False
        return super().eventFilter(watched, event)

    def _urls_have_importable(self, urls: list) -> bool:
        """True when at least one local URL looks importable."""
        return bool(self._paths_from_urls(urls))

    def _paths_from_urls(self, urls: list) -> list[Path]:
        """Convert QUrls to local Paths, filtering by suffix (or dirs)."""
        out: list[Path] = []
        for url in urls:
            if not url.isLocalFile():
                continue
            path = Path(url.toLocalFile())
            if path.is_dir():
                if self._allow_dirs:
                    out.append(path)
                continue
            if path.suffix.lower() in self._suffixes:
                out.append(path)
        return out


def enable_file_drop(
    widget: QWidget,
    on_paths,
    *,
    suffixes: frozenset[str] | set[str] | None = None,
    allow_dirs: bool = True,
    tip_extra: str = "",
) -> FileDropFilter:
    """Turn on drops for ``widget`` and call ``on_paths(list[Path])`` when files arrive."""
    widget.setAcceptDrops(True)
    filt = FileDropFilter(widget, suffixes=suffixes, allow_dirs=allow_dirs)
    filt.files_dropped.connect(on_paths)
    widget.installEventFilter(filt)
    tip = widget.toolTip() or ""
    extra = tip_extra or "可拖入 .txt / .md / .json 导入。"
    if extra not in tip:
        widget.setToolTip((tip + " " + extra).strip())
    # Keep a Python ref on the widget so the filter is not GC'd.
    setattr(widget, "_wejam_drop_filter", filt)
    return filt
