# -*- coding: utf-8 -*-
"""
卡擦 (Kacha) - Apple macOS HIG 极简设计语言样式与资源加载
克制的色彩、清晰的层次、极细分割线、柔和圆角，零花哨装饰。
"""

from __future__ import annotations

import sys
from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import QGraphicsDropShadowEffect, QWidget


APP_QSS = """
QWidget {
    font-family: "SF Pro Display", "Segoe UI Variable", "Microsoft YaHei UI", sans-serif;
    color: #1D1D1F;
}

QDialog#AppleCanvas {
    background-color: #F5F5F7;
}

QFrame#CardContainer {
    background-color: #FFFFFF;
    border: 1px solid rgba(0, 0, 0, 0.08);
    border-radius: 18px;
}

QFrame#InspectorPanel {
    background-color: #FBFBFD;
    border-left: 1px solid rgba(0, 0, 0, 0.08);
}

QFrame#FloatingDock {
    background-color: rgba(255, 255, 255, 245);
    border: 1px solid rgba(0, 0, 0, 0.08);
    border-radius: 16px;
}

QFrame#SoftGroup {
    background-color: #F5F5F7;
    border: 1px solid rgba(0, 0, 0, 0.05);
    border-radius: 12px;
}

QLabel#TitleLabel {
    font-size: 19px;
    font-weight: 600;
    color: #1D1D1F;
}

QLabel#SubtitleLabel {
    font-size: 12.5px;
    color: #86868B;
}

QLabel#SectionLabel {
    font-size: 12.5px;
    font-weight: 600;
    color: #515154;
}

QPushButton {
    background-color: #FFFFFF;
    color: #1D1D1F;
    border: 1px solid rgba(0, 0, 0, 0.10);
    border-radius: 10px;
    padding: 7px 14px;
    font-size: 13px;
    font-weight: 500;
}

QPushButton:hover {
    background-color: #F2F2F7;
}

QPushButton:pressed {
    background-color: #E5E5EA;
}

QPushButton:disabled {
    color: #AEAEB2;
    background-color: #F5F5F7;
    border-color: rgba(0, 0, 0, 0.05);
}

QPushButton#PrimaryButton {
    background-color: #0071E3;
    color: #FFFFFF;
    border: none;
    border-radius: 10px;
    font-weight: 600;
    padding: 8px 18px;
}

QPushButton#PrimaryButton:hover {
    background-color: #0077ED;
}

QPushButton#PrimaryButton:pressed {
    background-color: #0062C4;
}

QPushButton#PrimaryButton:disabled {
    background-color: #B4D4F7;
    color: #FFFFFF;
}

QPushButton#DangerGhost {
    background-color: transparent;
    color: #FF3B30;
    border: 1px solid rgba(255, 59, 48, 0.25);
    border-radius: 9px;
    padding: 5px 12px;
    font-size: 12.5px;
    font-weight: 500;
}

QPushButton#DangerGhost:hover {
    background-color: rgba(255, 59, 48, 0.08);
}

QPushButton#GhostButton {
    background-color: transparent;
    color: #86868B;
    border: none;
    padding: 6px 10px;
}

QPushButton#GhostButton:hover {
    color: #1D1D1F;
    background-color: rgba(0, 0, 0, 0.04);
}

QPushButton#TagPill {
    background-color: #F2F2F7;
    color: #3A3A3C;
    border: none;
    border-radius: 13px;
    padding: 4px 12px;
    font-size: 12px;
    font-weight: 500;
}

QPushButton#TagPill:hover {
    background-color: #E5E5EA;
    color: #1D1D1F;
}

QLineEdit, QComboBox, QSpinBox {
    background-color: #F5F5F7;
    border: 1px solid rgba(0, 0, 0, 0.08);
    border-radius: 9px;
    padding: 7px 11px;
    font-size: 13px;
    color: #1D1D1F;
}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus {
    background-color: #FFFFFF;
    border: 1.5px solid #0071E3;
}

QCheckBox {
    spacing: 8px;
    font-size: 13px;
    color: #1D1D1F;
}

QScrollArea {
    border: none;
    background: transparent;
}

QScrollBar:vertical {
    width: 6px;
    background: transparent;
    margin: 4px 2px;
}

QScrollBar::handle:vertical {
    background: rgba(0, 0, 0, 0.18);
    border-radius: 3px;
    min-height: 32px;
}

QScrollBar::handle:vertical:hover {
    background: rgba(0, 0, 0, 0.32);
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
"""


def apply_card_shadow(widget: QWidget, blur: int = 34, y_offset: int = 10) -> None:
    shadow = QGraphicsDropShadowEffect(widget)
    shadow.setBlurRadius(blur)
    shadow.setOffset(0, y_offset)
    shadow.setColor(QColor(0, 0, 0, 32))
    widget.setGraphicsEffect(shadow)


def _resolve_resource_path(filename: str) -> str:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return str(base / filename)


def create_app_icon(size: int = 64) -> QIcon:
    for fname in ("kacha_icon.png", "kacha.ico"):
        fpath = Path(_resolve_resource_path(fname))
        if fpath.exists():
            return QIcon(str(fpath))

    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor("#0071E3"))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(2, 2, size - 4, size - 4, size * 0.24, size * 0.24)
    p.end()
    return QIcon(pix)
