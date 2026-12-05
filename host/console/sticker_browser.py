"""Finder-like icon grid for the manual sticker library."""

from __future__ import annotations

import re
from pathlib import Path

from PyQt6.QtCore import QPoint, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QAction, QIcon, QPixmap
from PyQt6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QWidget,
)

_ICON_EDGE = 96
_ID_RE = re.compile(r"^[a-z0-9_]{2,32}$")


class StickerBrowser(QListWidget):
    """Icon-mode sticker grid with right-click rename / description edit."""

    edit_requested = pyqtSignal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        """Build an Adjust-mode icon list suitable for GIF thumbnails."""
        super().__init__(parent)
        self.setViewMode(QListWidget.ViewMode.IconMode)
        self.setIconSize(QSize(_ICON_EDGE, _ICON_EDGE))
        self.setGridSize(QSize(_ICON_EDGE + 36, _ICON_EDGE + 48))
        self.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.setMovement(QListWidget.Movement.Static)
        self.setWordWrap(True)
        self.setSpacing(10)
        self.setUniformItemSizes(True)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.setToolTip(
            "已入库表情；可拖入图片添加。"
            "右键可改 id / 描述。模型用 [[sticker:id]] 发送。"
        )
        self.customContextMenuRequested.connect(self._on_context_menu)

    def load_rows(self, rows: list[dict]) -> None:
        """Replace items from store.list_stickers()-shaped dicts."""
        self.clear()
        for row in rows:
            sticker_id = str(row.get("id") or "").strip()
            if not sticker_id:
                continue
            desc = str(row.get("description") or "").strip()
            path = Path(str(row.get("path") or ""))
            label = desc or sticker_id
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, sticker_id)
            item.setToolTip(
                f"id: {sticker_id}"
                + (f"\n描述: {desc}" if desc else "")
                + (f"\n文件: {path.name}" if path.name else "")
            )
            item.setIcon(_thumbnail_icon(path))
            item.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
            self.addItem(item)

    def _on_context_menu(self, pos: QPoint) -> None:
        """Show rename/description actions for the item under the cursor."""
        item = self.itemAt(pos)
        if item is None:
            return
        sticker_id = str(item.data(Qt.ItemDataRole.UserRole) or "")
        if not sticker_id:
            return
        menu = QMenu(self)
        edit_act = QAction("修改名字 / 描述…", self)
        edit_act.triggered.connect(lambda: self.edit_requested.emit(sticker_id))
        menu.addAction(edit_act)
        menu.exec(self.mapToGlobal(pos))


def suggest_sticker_id(path: Path) -> str:
    """Suggest a safe sticker id from a source filename stem."""
    stem = path.stem.strip().lower().replace("-", "_").replace(" ", "_")
    stem = re.sub(r"[^a-z0-9_]+", "_", stem).strip("_")
    if _ID_RE.match(stem):
        return stem
    if stem:
        clipped = re.sub(r"[^a-z0-9_]", "", stem)[:32]
        if _ID_RE.match(clipped):
            return clipped
    return "sticker"


def suggest_sticker_description(path: Path) -> str:
    """Suggest a short human description from the filename stem."""
    return path.stem.replace("_", " ").strip() or path.name


def ask_sticker_meta(
    parent: QWidget,
    *,
    sticker_id: str,
    description: str,
    title: str = "修改表情",
    preview_path: Path | None = None,
) -> tuple[str, str] | None:
    """Dialog for sticker id + description; None when cancelled."""
    dialog = QDialog(parent)
    dialog.setWindowTitle(title)
    form = QFormLayout(dialog)
    if preview_path is not None and preview_path.is_file():
        preview = QLabel()
        preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pix = QPixmap(str(preview_path))
        if not pix.isNull():
            preview.setPixmap(
                pix.scaled(
                    128,
                    128,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
        form.addRow(preview)
        form.addRow(QLabel(preview_path.name))
    id_edit = QLineEdit(sticker_id)
    desc_edit = QLineEdit(description)
    id_edit.setPlaceholderText("2–32 位小写字母数字下划线")
    desc_edit.setPlaceholderText("给人看的短描述（会进提示词）")
    form.addRow("名字 (id)", id_edit)
    form.addRow("描述", desc_edit)
    buttons = QDialogButtonBox(
        QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
    )
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    form.addRow(buttons)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    new_id = (
        id_edit.text().strip().lower().replace("-", "_").replace(" ", "_")
    )
    if not new_id:
        QMessageBox.warning(parent, title, "名字 (id) 不能为空。")
        return ask_sticker_meta(
            parent,
            sticker_id=sticker_id,
            description=desc_edit.text(),
            title=title,
            preview_path=preview_path,
        )
    if not _ID_RE.match(new_id):
        QMessageBox.warning(
            parent, title, "名字 (id) 须为 2–32 位小写字母、数字或下划线。"
        )
        return ask_sticker_meta(
            parent,
            sticker_id=new_id or sticker_id,
            description=desc_edit.text(),
            title=title,
            preview_path=preview_path,
        )
    return new_id, desc_edit.text().strip()


def _thumbnail_icon(path: Path) -> QIcon:
    """Build a square-ish icon from a local GIF/image path."""
    if not path.is_file():
        return QIcon()
    pix = QPixmap(str(path))
    if pix.isNull():
        return QIcon()
    scaled = pix.scaled(
        _ICON_EDGE,
        _ICON_EDGE,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
    return QIcon(scaled)
