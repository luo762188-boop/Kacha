# -*- coding: utf-8 -*-
"""
卡擦 (Kacha) - Apple macOS Photos 风格今日截图归类与重复清理工作台
设计理念：
- 零卡通表情，克制灰白层次 (#F5F5F7 画布 + #FFFFFF 卡片 + #FBFBFD 右侧检查器)
- 仿 macOS 照片应用的缩略图选择环 (#0071E3)、右上角圆形勾选徽章与双击 Quick Look 大图预览
- 悬浮式底部归类操作坞，输入文件夹名即可将所选缩略图的原图优雅转移
- 右侧独立“重复项目”检查器，按编号清晰对比并支持单删或一键清理至回收站
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Set

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from config import AppConfig
from dedup import DuplicateItem, find_duplicates
from storage import ScreenshotRecord, StorageManager
from ui_styles import APP_QSS, apply_card_shadow


class QuickLookDialog(QDialog):
    """仿 macOS 空格/双击快速预览大图弹窗。"""

    def __init__(self, record: ScreenshotRecord, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"#{record.index:02d} · {record.name}")
        self.resize(860, 600)
        self.setStyleSheet("QDialog { background-color: #1C1C1E; }")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(10)

        img_lbl = QLabel()
        img_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pix = QPixmap(str(record.path))
        if not pix.isNull():
            img_lbl.setPixmap(
                pix.scaled(820, 520, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            )
        layout.addWidget(img_lbl, 1)

        meta = QLabel(f"编号 #{record.index:02d}   ·   {record.name}   ·   {record.created_time}")
        meta.setAlignment(Qt.AlignmentFlag.AlignCenter)
        meta.setStyleSheet("color: #AEAEB2; font-size: 12.5px;")
        layout.addWidget(meta)


class PhotoTileCard(QFrame):
    """Apple Photos 风格缩略图卡片：极简留白、柔和圆角、选中蓝环与勾选徽章。"""

    toggled = pyqtSignal(int, bool)
    preview_requested = pyqtSignal(object)

    def __init__(self, record: ScreenshotRecord, is_duplicate: bool = False, parent=None):
        super().__init__(parent)
        self.record = record
        self.selected = False
        self.is_duplicate = is_duplicate

        self.setFixedSize(214, 186)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        # 图片预览容器
        img_frame = QFrame()
        img_frame.setFixedHeight(124)
        img_frame.setStyleSheet("background-color: #F2F2F7; border-radius: 9px;")
        img_box = QVBoxLayout(img_frame)
        img_box.setContentsMargins(4, 4, 4, 4)

        thumb = QLabel()
        thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pix = QPixmap(str(record.path))
        if not pix.isNull():
            thumb.setPixmap(
                pix.scaled(186, 114, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            )
        img_box.addWidget(thumb)
        layout.addWidget(img_frame)

        # 底部极简信息行：编号 + 名称 + 状态点
        meta_row = QHBoxLayout()
        meta_row.setSpacing(6)

        num_lbl = QLabel(f"#{record.index:02d}")
        num_lbl.setStyleSheet(
            "color: #86868B; font-size: 11px; font-weight: 600; background: #F2F2F7;"
            "padding: 1px 6px; border-radius: 5px;"
        )
        meta_row.addWidget(num_lbl)

        title_lbl = QLabel(record.name)
        title_lbl.setToolTip(f"{record.path}\n双击查看大图")
        title_lbl.setStyleSheet("color: #1D1D1F; font-size: 12px; font-weight: 500;")
        meta_row.addWidget(title_lbl, 1)

        if record.category:
            badge = QLabel(record.category[:6])
            badge.setStyleSheet(
                "color: #0071E3; background: rgba(0, 113, 227, 0.10); font-size: 10.5px;"
                "font-weight: 600; padding: 1px 6px; border-radius: 5px;"
            )
            meta_row.addWidget(badge)
        elif is_duplicate:
            badge = QLabel("重复")
            badge.setStyleSheet(
                "color: #FF3B30; background: rgba(255, 59, 48, 0.10); font-size: 10.5px;"
                "font-weight: 600; padding: 1px 6px; border-radius: 5px;"
            )
            meta_row.addWidget(badge)

        layout.addLayout(meta_row)

        # 右上角 Apple 风格圆形勾选徽章（绝对定位）
        self.check_dot = QLabel("✓", self)
        self.check_dot.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.check_dot.setFixedSize(22, 22)
        self.check_dot.move(180, 16)
        self.check_dot.setStyleSheet(
            "background-color: #0071E3; color: #FFFFFF; font-size: 12px; font-weight: 700;"
            "border-radius: 11px; border: 2px solid #FFFFFF;"
        )
        self.check_dot.hide()

        self._refresh_style()

    def set_selected(self, value: bool) -> None:
        self.selected = value
        self.check_dot.setVisible(value)
        self._refresh_style()

    def _refresh_style(self) -> None:
        if self.selected:
            self.setStyleSheet(
                "PhotoTileCard { background-color: #FFFFFF; border: 2px solid #0071E3; border-radius: 14px; }"
            )
        else:
            self.setStyleSheet(
                "PhotoTileCard { background-color: #FFFFFF; border: 1px solid rgba(0, 0, 0, 0.06); border-radius: 14px; }"
                "PhotoTileCard:hover { border: 1px solid rgba(0, 0, 0, 0.18); }"
            )

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.set_selected(not self.selected)
            self.toggled.emit(self.record.index, self.selected)

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.preview_requested.emit(self.record)


class OrganizerWindow(QDialog):
    """Apple macOS 风格今日截图整理与重复清理工作台。"""

    def __init__(
        self,
        storage: StorageManager,
        config: AppConfig,
        exit_after_close: bool = False,
        parent=None,
    ):
        super().__init__(parent)
        self.storage = storage
        self.config = config
        self.exit_after_close = exit_after_close

        self.records: List[ScreenshotRecord] = []
        self.duplicates: List[DuplicateItem] = []
        self.cards: Dict[int, PhotoTileCard] = {}
        self.selected_indices: Set[int] = set()

        self.setObjectName("AppleCanvas")
        self.setWindowTitle("卡擦 · 今日截图整理")
        self.resize(1160, 740)
        self.setStyleSheet(APP_QSS)

        self._build_ui()
        self.reload_data()

    def _build_ui(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ============== 左侧主画布（缩略图网格 + 悬浮归类坞） ============== #
        left_wrap = QWidget()
        left_layout = QVBoxLayout(left_wrap)
        left_layout.setContentsMargins(26, 22, 22, 22)
        left_layout.setSpacing(16)

        # 顶栏
        header = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(3)
        self.title_lbl = QLabel("今日截图")
        self.title_lbl.setObjectName("TitleLabel")
        self.summary_lbl = QLabel("")
        self.summary_lbl.setObjectName("SubtitleLabel")
        title_col.addWidget(self.title_lbl)
        title_col.addWidget(self.summary_lbl)
        header.addLayout(title_col)
        header.addStretch()

        self.btn_sel_all = QPushButton("全选")
        self.btn_sel_all.clicked.connect(self._toggle_select_all)
        header.addWidget(self.btn_sel_all)

        btn_done = QPushButton("完成并退出" if self.exit_after_close else "完成")
        btn_done.setObjectName("PrimaryButton")
        btn_done.clicked.connect(self.accept)
        header.addWidget(btn_done)
        left_layout.addLayout(header)

        # 缩略图滚动网格
        self.grid_scroll = QScrollArea()
        self.grid_scroll.setWidgetResizable(True)
        self.grid_container = QWidget()
        self.grid_container.setStyleSheet("background: transparent;")
        self.grid_layout = QGridLayout(self.grid_container)
        self.grid_layout.setContentsMargins(2, 4, 8, 12)
        self.grid_layout.setSpacing(14)
        self.grid_layout.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.grid_scroll.setWidget(self.grid_container)
        left_layout.addWidget(self.grid_scroll, 1)

        # 悬浮式底部归类操作坞
        dock = QFrame()
        dock.setObjectName("FloatingDock")
        apply_card_shadow(dock, blur=24, y_offset=6)
        dock_layout = QVBoxLayout(dock)
        dock_layout.setContentsMargins(16, 12, 16, 12)
        dock_layout.setSpacing(10)

        tag_row = QHBoxLayout()
        tag_row.setSpacing(6)
        lbl_tag = QLabel("常用分类")
        lbl_tag.setStyleSheet("color: #86868B; font-size: 12px; font-weight: 500;")
        tag_row.addWidget(lbl_tag)
        for tag in self.config.quick_categories:
            b = QPushButton(tag)
            b.setObjectName("TagPill")
            b.clicked.connect(lambda _c=False, t=tag: self.cat_input.setText(t))
            tag_row.addWidget(b)
        tag_row.addStretch()
        dock_layout.addLayout(tag_row)

        input_row = QHBoxLayout()
        input_row.setSpacing(10)
        self.cat_input = QLineEdit()
        self.cat_input.setPlaceholderText("输入归类文件夹名称，例如：设计参考、会议纪要")
        self.prefix_input = QLineEdit()
        self.prefix_input.setPlaceholderText("可选：统一文件名前缀")
        self.btn_move = QPushButton("归类移动原图")
        self.btn_move.setObjectName("PrimaryButton")
        self.btn_move.clicked.connect(self._move_selected)

        input_row.addWidget(self.cat_input, 3)
        input_row.addWidget(self.prefix_input, 2)
        input_row.addWidget(self.btn_move, 1)
        dock_layout.addLayout(input_row)

        left_layout.addWidget(dock)
        root.addWidget(left_wrap, 1)

        # ============== 右侧 Apple Inspector 检查器（重复项目） ============== #
        inspector = QFrame()
        inspector.setObjectName("InspectorPanel")
        inspector.setFixedWidth(340)
        ins_layout = QVBoxLayout(inspector)
        ins_layout.setContentsMargins(20, 22, 20, 20)
        ins_layout.setSpacing(14)

        ins_top = QHBoxLayout()
        self.dup_title = QLabel("重复项目")
        self.dup_title.setStyleSheet("font-size: 15px; font-weight: 600; color: #1D1D1F;")
        ins_top.addWidget(self.dup_title)
        ins_top.addStretch()

        self.btn_clean_all = QPushButton("全部清理")
        self.btn_clean_all.setObjectName("DangerGhost")
        self.btn_clean_all.clicked.connect(self._delete_all_duplicates)
        ins_top.addWidget(self.btn_clean_all)
        ins_layout.addLayout(ins_top)

        ins_sub = QLabel("自动比对今日截图相似度，按编号列出重复项，删除将移至回收站。")
        ins_sub.setWordWrap(True)
        ins_sub.setStyleSheet("font-size: 12px; color: #86868B; line-height: 1.4;")
        ins_layout.addWidget(ins_sub)

        self.dup_scroll = QScrollArea()
        self.dup_scroll.setWidgetResizable(True)
        self.dup_container = QWidget()
        self.dup_container.setStyleSheet("background: transparent;")
        self.dup_list_layout = QVBoxLayout(self.dup_container)
        self.dup_list_layout.setContentsMargins(0, 2, 4, 8)
        self.dup_list_layout.setSpacing(10)
        self.dup_list_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.dup_scroll.setWidget(self.dup_container)
        ins_layout.addWidget(self.dup_scroll, 1)

        root.addWidget(inspector)

    def reload_data(self) -> None:
        self.records = self.storage.list_today_images()
        self.duplicates = find_duplicates(
            [r.path for r in self.records],
            threshold=float(self.config.duplicate_threshold),
        )
        dup_indices = {d.index for d in self.duplicates}

        self.selected_indices.clear()
        self.cards.clear()

        while self.grid_layout.count():
            item = self.grid_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        cols = 3
        for pos, rec in enumerate(self.records):
            card = PhotoTileCard(rec, is_duplicate=(rec.index in dup_indices))
            card.toggled.connect(self._on_card_toggled)
            card.preview_requested.connect(self._open_preview)
            self.cards[rec.index] = card
            self.grid_layout.addWidget(card, pos // cols, pos % cols)

        while self.dup_list_layout.count():
            item = self.dup_list_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        if not self.duplicates:
            empty = QLabel("暂无重复截图")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setStyleSheet("color: #AEAEB2; font-size: 13px; padding: 48px 0;")
            self.dup_list_layout.addWidget(empty)
            self.btn_clean_all.setEnabled(False)
        else:
            self.btn_clean_all.setEnabled(True)
            for dup in self.duplicates:
                self.dup_list_layout.addWidget(self._build_duplicate_card(dup))

        folder = self.storage.find_today_folder()
        folder_name = folder.name if folder else "今日目录"
        self.summary_lbl.setText(
            f"{folder_name}  ·  {len(self.records)} 张截图  ·  双击卡片可查看大图"
        )
        self.dup_title.setText(f"重复项目 ({len(self.duplicates)})")
        self._update_move_button()

    def _build_duplicate_card(self, dup: DuplicateItem) -> QFrame:
        card = QFrame()
        card.setStyleSheet(
            "QFrame { background-color: #FFFFFF; border: 1px solid rgba(0, 0, 0, 0.06); border-radius: 12px; }"
        )
        h = QHBoxLayout(card)
        h.setContentsMargins(10, 10, 10, 10)
        h.setSpacing(10)

        thumb = QLabel()
        thumb.setFixedSize(62, 46)
        thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        thumb.setStyleSheet("background-color: #F2F2F7; border-radius: 7px; border: none;")
        pix = QPixmap(str(dup.path))
        if not pix.isNull():
            thumb.setPixmap(
                pix.scaled(62, 46, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            )
        h.addWidget(thumb)

        info = QVBoxLayout()
        info.setSpacing(3)
        lbl_num = QLabel(f"#{dup.index:02d}  与  #{dup.original_index:02d} 重复")
        lbl_num.setStyleSheet("font-size: 12.5px; font-weight: 600; color: #1D1D1F; border: none;")
        lbl_sim = QLabel(f"相似度 {dup.similarity:.0f}%")
        lbl_sim.setStyleSheet("font-size: 11.5px; color: #86868B; border: none;")
        info.addWidget(lbl_num)
        info.addWidget(lbl_sim)
        h.addLayout(info, 1)

        btn_del = QPushButton("删除")
        btn_del.setObjectName("DangerGhost")
        btn_del.setFixedWidth(54)
        btn_del.clicked.connect(lambda _c=False, p=dup.path: self._delete_single(p))
        h.addWidget(btn_del)
        return card

    def _open_preview(self, record: ScreenshotRecord) -> None:
        QuickLookDialog(record, self).exec()

    def _on_card_toggled(self, index: int, selected: bool) -> None:
        if selected:
            self.selected_indices.add(index)
        else:
            self.selected_indices.discard(index)
        self._update_move_button()

    def _toggle_select_all(self) -> None:
        all_selected = len(self.selected_indices) == len(self.records) and len(self.records) > 0
        self.selected_indices.clear()
        for idx, card in self.cards.items():
            card.set_selected(not all_selected)
            if not all_selected:
                self.selected_indices.add(idx)
        self.btn_sel_all.setText("取消全选" if not all_selected else "全选")
        self._update_move_button()

    def _update_move_button(self) -> None:
        cnt = len(self.selected_indices)
        self.btn_move.setText(f"归类移动 ({cnt})" if cnt > 0 else "归类移动")
        self.btn_move.setEnabled(cnt > 0)

    def _move_selected(self) -> None:
        cat = self.cat_input.text().strip()
        if not cat:
            QMessageBox.information(self, "提示", "请先输入或选择一个目标分类文件夹名称。")
            return
        prefix = self.prefix_input.text().strip()
        paths = [r.path for r in self.records if r.index in self.selected_indices]
        moved = self.storage.move_to_category(paths, category_name=cat, custom_prefix=prefix)
        QMessageBox.information(self, "归类完成", f"已将 {len(moved)} 张原图移至「{cat}」。")
        self.reload_data()

    def _delete_single(self, path: Path) -> None:
        self.storage.delete_files([path], use_recycle_bin=True)
        self.reload_data()

    def _delete_all_duplicates(self) -> None:
        if not self.duplicates:
            return
        reply = QMessageBox.question(
            self,
            "清理重复项目",
            f"将 {len(self.duplicates)} 张重复截图移至回收站？（每组最早的原图会完整保留）",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.storage.delete_files([d.path for d in self.duplicates], use_recycle_bin=True)
            self.reload_data()
