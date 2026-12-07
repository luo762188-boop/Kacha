# -*- coding: utf-8 -*-
"""
卡擦 (Kacha) - 2 小时未使用自动闲置提醒弹窗 (v2.0)
若用户选择暂不使用，自动无缝衔接软件的退出个性化命名与整理流程。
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


class IdleReminderDialog(QDialog):
    """
    长时间未截图提醒卡片：
    - RESULT_KEEP_RUNNING (1): 继续使用，重置闲置计时器
    - RESULT_EXIT_FLOW (2): 暂不使用，进入退出软件的整理/关闭流程
    """

    RESULT_KEEP_RUNNING = 1
    RESULT_EXIT_FLOW = 2

    def __init__(self, idle_minutes: int = 120, parent=None):
        super().__init__(parent)
        self.choice = self.RESULT_KEEP_RUNNING

        self.setWindowTitle("卡擦 · 闲置提醒")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Dialog
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedWidth(400)
        self.setStyleSheet(APP_QSS)

        self._build_ui(idle_minutes)

    def _build_ui(self, idle_minutes: int) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 18, 18, 18)

        card = QFrame()
        card.setObjectName("CardContainer")
        apply_card_shadow(card, blur=36, y_offset=12)
        outer.addWidget(card)

        layout = QVBoxLayout(card)
        layout.setContentsMargins(26, 24, 26, 22)
        layout.setSpacing(12)

        hours = round(idle_minutes / 60.0, 1)
        time_desc = f"{int(hours)} 小时" if hours == int(hours) else f"{hours} 小时"

        title = QLabel(f"已连续 {time_desc} 未使用「卡擦」截图")
        title.setWordWrap(True)
        title.setStyleSheet("font-size: 16.5px; font-weight: 600; color: #1D1D1F;")
        layout.addWidget(title)

        desc = QLabel(
            "是否还需要继续在后台运行？选择「暂不使用」将自动进入退出前的今日截图个性化命名与归类流程。"
        )
        desc.setWordWrap(True)
        desc.setStyleSheet("font-size: 13px; color: #86868B; line-height: 1.5;")
        layout.addWidget(desc)

        layout.addSpacing(6)

        row = QHBoxLayout()
        row.setSpacing(10)

        btn_exit = QPushButton("暂不使用，准备退出")
        btn_exit.clicked.connect(self._on_exit_flow)

        btn_keep = QPushButton("继续后台运行")
        btn_keep.setObjectName("PrimaryButton")
        btn_keep.clicked.connect(self._on_keep)

        row.addWidget(btn_exit, 1)
        row.addWidget(btn_keep, 1)
        layout.addLayout(row)

    def _on_keep(self) -> None:
        self.choice = self.RESULT_KEEP_RUNNING
        self.accept()

    def _on_exit_flow(self) -> None:
        self.choice = self.RESULT_EXIT_FLOW
        self.accept()
