# -*- coding: utf-8 -*-
"""
卡擦 (Kacha) - Apple 极简风格退出提醒卡片弹窗
"""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from ui_styles import APP_QSS, apply_card_shadow


class ExitPromptDialog(QDialog):
    RESULT_CANCEL = 0
    RESULT_ORGANIZE = 10
    RESULT_EXIT_NOW = 20

    def __init__(self, today_count: int, duplicate_count: int, parent=None):
        super().__init__(parent)
        self.choice = self.RESULT_CANCEL

        self.setWindowTitle("退出卡擦")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Dialog
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedWidth(408)
        self.setStyleSheet(APP_QSS)

        self._build_ui(today_count, duplicate_count)

    def _build_ui(self, today_count: int, duplicate_count: int) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 18, 18, 18)

        card = QFrame()
        card.setObjectName("CardContainer")
        apply_card_shadow(card, blur=36, y_offset=12)
        outer.addWidget(card)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(26, 26, 26, 22)
        layout.setSpacing(14)

        title = QLabel("整理并个性化命名今日截图？")
        title.setWordWrap(True)
        title.setStyleSheet("font-size: 17px; font-weight: 600; color: #1D1D1F;")
        layout.addWidget(title)

        if duplicate_count > 0:
            desc_text = (
                f"今天共保存了 {today_count} 张截图，其中检测到 {duplicate_count} 张重复项。"
                "进入整理视图可清理重复图片，并将选中缩略图的原图归类至对应文件夹。"
            )
        else:
            desc_text = (
                f"今天共保存了 {today_count} 张截图。"
                "进入整理视图可预览全部缩略图并按主题归类转移原图。"
            )

        desc = QLabel(desc_text)
        desc.setWordWrap(True)
        desc.setStyleSheet("font-size: 13px; color: #86868B; line-height: 1.5;")
        layout.addWidget(desc)

        layout.addSpacing(4)

        btn_organize = QPushButton("进入今日截图整理")
        btn_organize.setObjectName("PrimaryButton")
        btn_organize.setMinimumHeight(38)
        btn_organize.clicked.connect(self._on_organize)
        layout.addWidget(btn_organize)

        row_bottom = QHBoxLayout()
        btn_cancel = QPushButton("留在后台")
        btn_cancel.setObjectName("GhostButton")
        btn_cancel.clicked.connect(self._on_cancel)

        btn_exit = QPushButton("直接退出")
        btn_exit.clicked.connect(self._on_exit_now)

        row_bottom.addWidget(btn_cancel)
        row_bottom.addStretch()
        row_bottom.addWidget(btn_exit)
        layout.addLayout(row_bottom)

    def _on_organize(self) -> None:
        self.choice = self.RESULT_ORGANIZE
        self.accept()

    def _on_exit_now(self) -> None:
        self.choice = self.RESULT_EXIT_NOW
        self.accept()

    def _on_cancel(self) -> None:
        self.choice = self.RESULT_CANCEL
        self.reject()
