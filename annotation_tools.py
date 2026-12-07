# -*- coding: utf-8 -*-
"""
卡擦 (Kacha) - 丝滑标注渲染引擎 & 右侧苹果风竖向工具栏 (v2.0.1)
修复 PyQt6 QPainter.drawLine 浮点坐标重载报错（全部统一使用 QLineF / QPointF）。
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import List, Tuple

from PIL import Image
from PyQt6.QtCore import QLineF, QPointF, QRect, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PyQt6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QPushButton,
    QVBoxLayout,
)

from config import TOOL_DISPLAY_NAMES


TOOLS_ORDER = ["pen", "highlighter", "rect", "ellipse", "line", "arrow", "mosaic", "text"]

PALETTE_COLORS = [
    ("#FF3B30", "苹果红"),
    ("#FF9500", "活力橙"),
    ("#FFCC00", "荧光黄"),
    ("#34C759", "翡翠绿"),
    ("#0071E3", "苹果蓝"),
    ("#AF52DE", "雅致紫"),
    ("#FFFFFF", "纯白"),
    ("#1D1D1F", "深墨黑"),
]

PALETTE_HEX = [c[0] for c in PALETTE_COLORS]


@dataclass
class AnnotationStroke:
    tool: str
    color: str
    width: int
    points: List[Tuple[float, float]] = field(default_factory=list)
    text: str = ""


def render_stroke(
    painter: QPainter,
    stroke: AnnotationStroke,
    source_pil: Image.Image,
    offset_x: float = 0.0,
    offset_y: float = 0.0,
    sx: float = 1.0,
    sy: float = 1.0,
    pil_scale_x: float = 1.0,
    pil_scale_y: float = 1.0,
) -> None:
    if not stroke.points:
        return

    color = QColor(stroke.color)
    w_scaled = max(1.2, stroke.width * ((sx + sy) / 2.0))

    def tx(pt: Tuple[float, float]) -> Tuple[float, float]:
        return (pt[0] - offset_x) * sx, (pt[1] - offset_y) * sy

    def build_smooth_path(pts: List[Tuple[float, float]]) -> QPainterPath:
        path = QPainterPath()
        x0, y0 = tx(pts[0])
        path.moveTo(x0, y0)
        if len(pts) == 1:
            path.lineTo(x0 + 0.1, y0 + 0.1)
            return path
        if len(pts) == 2:
            x1, y1 = tx(pts[1])
            path.lineTo(x1, y1)
            return path
        for i in range(1, len(pts) - 1):
            cx, cy = tx(pts[i])
            nx, ny = tx(pts[i + 1])
            mx, my = (cx + nx) / 2.0, (cy + ny) / 2.0
            path.quadTo(cx, cy, mx, my)
        lx, ly = tx(pts[-1])
        path.lineTo(lx, ly)
        return path

    if stroke.tool == "pen":
        pen = QPen(color, w_scaled, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(build_smooth_path(stroke.points))

    elif stroke.tool == "highlighter":
        hl = QColor(color)
        hl.setAlpha(92)
        pen = QPen(hl, w_scaled * 4.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(build_smooth_path(stroke.points))

    elif stroke.tool == "rect" and len(stroke.points) >= 2:
        painter.setPen(QPen(color, w_scaled, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        x1, y1 = tx(stroke.points[0])
        x2, y2 = tx(stroke.points[-1])
        r = QRectF(QPointF(x1, y1), QPointF(x2, y2)).normalized()
        painter.drawRoundedRect(r, 4.0, 4.0)

    elif stroke.tool == "ellipse" and len(stroke.points) >= 2:
        painter.setPen(QPen(color, w_scaled, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        x1, y1 = tx(stroke.points[0])
        x2, y2 = tx(stroke.points[-1])
        r = QRectF(QPointF(x1, y1), QPointF(x2, y2)).normalized()
        painter.drawEllipse(r)

    elif stroke.tool == "line" and len(stroke.points) >= 2:
        painter.setPen(QPen(color, w_scaled, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        x1, y1 = tx(stroke.points[0])
        x2, y2 = tx(stroke.points[-1])
        painter.drawLine(QLineF(x1, y1, x2, y2))

    elif stroke.tool == "arrow" and len(stroke.points) >= 2:
        painter.setPen(QPen(color, w_scaled, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        x1, y1 = tx(stroke.points[0])
        x2, y2 = tx(stroke.points[-1])
        painter.drawLine(QLineF(x1, y1, x2, y2))
        angle = math.atan2(y2 - y1, x2 - x1)
        head_len = max(12.0, w_scaled * 4.2)
        p_tip = QPointF(x2, y2)
        p_left = QPointF(x2 - head_len * math.cos(angle + math.pi / 6), y2 - head_len * math.sin(angle + math.pi / 6))
        p_right = QPointF(x2 - head_len * math.cos(angle - math.pi / 6), y2 - head_len * math.sin(angle - math.pi / 6))
        painter.drawLine(QLineF(p_tip, p_left))
        painter.drawLine(QLineF(p_tip, p_right))

    elif stroke.tool == "mosaic":
        block = max(10, int(w_scaled * 3.0))
        painter.setPen(Qt.PenStyle.NoPen)
        visited = set()
        for pt in stroke.points:
            px, py = tx(pt)
            bx = (int(px) // block) * block
            by = (int(py) // block) * block
            if (bx, by) in visited:
                continue
            visited.add((bx, by))
            sample_x = max(0, min(source_pil.width - 1, int(pt[0] * pil_scale_x)))
            sample_y = max(0, min(source_pil.height - 1, int(pt[1] * pil_scale_y)))
            r, g, b = source_pil.getpixel((sample_x, sample_y))[:3]
            painter.fillRect(bx, by, block, block, QColor(r, g, b))

    elif stroke.tool == "text" and stroke.text:
        painter.setPen(QPen(color))
        font = QFont("Microsoft YaHei UI", max(12, int(w_scaled * 4.2)), QFont.Weight.DemiBold)
        painter.setFont(font)
        x0, y0 = tx(stroke.points[0])
        painter.drawText(QPointF(x0, y0), stroke.text)


def make_tool_icon(tool: str, color_hex: str = "#F5F5F7", size: int = 20) -> QIcon:
    """使用 QPainter + QLineF 绘制极简精致的矢量工具图标（100% 兼容 PyQt6 类型签名）。"""
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(color_hex), 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)

    if tool == "pen":
        path = QPainterPath()
        path.moveTo(4.0, 16.0)
        path.lineTo(6.0, 11.5)
        path.lineTo(13.5, 4.0)
        path.lineTo(16.0, 6.5)
        path.lineTo(8.5, 14.0)
        path.closeSubpath()
        p.drawPath(path)
    elif tool == "highlighter":
        p.drawLine(QLineF(5.0, 14.0, 13.0, 6.0))
        p.setPen(QPen(QColor(color_hex), 3.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QLineF(4.0, 16.5, 15.0, 16.5))
    elif tool == "rect":
        p.drawRoundedRect(QRectF(3.5, 4.5, 13.0, 11.0), 2.2, 2.2)
    elif tool == "ellipse":
        p.drawEllipse(QRectF(3.5, 4.5, 13.0, 11.0))
    elif tool == "line":
        p.drawLine(QLineF(4.0, 15.5, 16.0, 4.5))
    elif tool == "arrow":
        p.drawLine(QLineF(4.0, 15.5, 15.5, 4.5))
        p.drawLine(QLineF(10.0, 4.5, 15.5, 4.5))
        p.drawLine(QLineF(15.5, 4.5, 15.5, 10.0))
    elif tool == "mosaic":
        p.setPen(Qt.PenStyle.NoPen)
        c1 = QColor(color_hex)
        c2 = QColor(color_hex)
        c2.setAlpha(110)
        for r in range(3):
            for c in range(3):
                p.fillRect(4 + c * 4, 4 + r * 4, 3, 3, c1 if (r + c) % 2 == 0 else c2)
    elif tool == "text":
        p.setFont(QFont("Segoe UI", 12, QFont.Weight.Bold))
        p.drawText(QRect(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, "T")
    elif tool == "undo":
        p.drawArc(QRect(5, 6, 10, 9), 0, 180 * 16)
        p.drawLine(QLineF(5.0, 10.0, 8.0, 7.0))
        p.drawLine(QLineF(5.0, 10.0, 8.5, 12.5))
    elif tool == "check":
        p.drawLine(QLineF(4.5, 10.5, 8.5, 14.5))
        p.drawLine(QLineF(8.5, 14.5, 15.5, 6.0))
    elif tool == "close":
        p.drawLine(QLineF(5.5, 5.5, 14.5, 14.5))
        p.drawLine(QLineF(14.5, 5.5, 5.5, 14.5))

    p.end()
    return QIcon(pix)


class RightAnnotationToolbar(QFrame):
    tool_selected = pyqtSignal(str)
    color_selected = pyqtSignal(str)
    width_selected = pyqtSignal(int)
    undo_clicked = pyqtSignal()
    confirm_clicked = pyqtSignal()
    cancel_clicked = pyqtSignal()

    def __init__(self, initial_tool: str = "pen", initial_color: str = "#FF3B30", initial_width: int = 3, parent=None):
        super().__init__(parent)
        self.current_tool = initial_tool
        self.current_color = initial_color
        self.current_width = initial_width
        self.tool_buttons: dict[str, QPushButton] = {}
        self.color_buttons: dict[str, QPushButton] = {}
        self.width_buttons: dict[int, QPushButton] = {}

        self.setObjectName("RightDock")
        self.setFixedWidth(56)
        self.setStyleSheet("""
            QFrame#RightDock {
                background-color: rgba(28, 28, 30, 236);
                border: 1px solid rgba(255, 255, 255, 36);
                border-radius: 16px;
            }
            QPushButton#ToolBtn {
                background: transparent;
                border: none;
                border-radius: 9px;
                padding: 0px;
            }
            QPushButton#ToolBtn:hover {
                background-color: rgba(255, 255, 255, 28);
            }
            QPushButton#ToolBtn[active="true"] {
                background-color: #0071E3;
            }
            QPushButton#ConfirmBtn {
                background-color: #0071E3;
                border: none;
                border-radius: 10px;
            }
            QPushButton#ConfirmBtn:hover {
                background-color: #0077ED;
            }
            QPushButton#WidthBtn {
                background: transparent;
                color: #D1D1D6;
                border: none;
                border-radius: 7px;
                font-size: 11px;
                font-weight: 600;
            }
            QPushButton#WidthBtn:hover {
                background-color: rgba(255, 255, 255, 22);
            }
            QPushButton#WidthBtn[active="true"] {
                background-color: rgba(255, 255, 255, 38);
                color: #FFFFFF;
            }
        """)

        self._build_ui()
        self.sync_state(initial_tool, initial_color, initial_width)

    def _divider(self) -> QFrame:
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet("background-color: rgba(255, 255, 255, 26);")
        return line

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(7, 10, 7, 10)
        layout.setSpacing(5)
        layout.setAlignment(Qt.AlignmentFlag.AlignHCenter)

        for tool in TOOLS_ORDER:
            btn = QPushButton()
            btn.setObjectName("ToolBtn")
            btn.setFixedSize(36, 32)
            btn.setIcon(make_tool_icon(tool, "#F5F5F7", 18))
            btn.setIconSize(QSize(18, 18))
            btn.setToolTip(f"{TOOL_DISPLAY_NAMES.get(tool, tool)}（支持滚轮快速切换）")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _c=False, t=tool: self.tool_selected.emit(t))
            layout.addWidget(btn, alignment=Qt.AlignmentFlag.AlignHCenter)
            self.tool_buttons[tool] = btn

        layout.addWidget(self._divider())

        color_grid = QGridLayout()
        color_grid.setSpacing(5)
        color_grid.setContentsMargins(2, 2, 2, 2)
        for idx, (hex_code, cname) in enumerate(PALETTE_COLORS):
            cb = QPushButton()
            cb.setFixedSize(16, 16)
            cb.setToolTip(f"{cname}（Ctrl+滚轮可切色）")
            cb.setCursor(Qt.CursorShape.PointingHandCursor)
            cb.clicked.connect(lambda _c=False, h=hex_code: self.color_selected.emit(h))
            color_grid.addWidget(cb, idx // 2, idx % 2)
            self.color_buttons[hex_code] = cb
        layout.addLayout(color_grid)

        layout.addWidget(self._divider())

        w_row = QHBoxLayout()
        w_row.setSpacing(2)
        for w_val, label in ((2, "细"), (4, "中"), (8, "粗")):
            wb = QPushButton(label)
            wb.setObjectName("WidthBtn")
            wb.setFixedSize(14, 22)
            wb.setToolTip(f"粗细 {w_val}px（Shift/横滚轮可细调）")
            wb.setCursor(Qt.CursorShape.PointingHandCursor)
            wb.clicked.connect(lambda _c=False, wv=w_val: self.width_selected.emit(wv))
            w_row.addWidget(wb)
            self.width_buttons[w_val] = wb
        layout.addLayout(w_row)

        layout.addWidget(self._divider())

        btn_undo = QPushButton()
        btn_undo.setObjectName("ToolBtn")
        btn_undo.setFixedSize(36, 30)
        btn_undo.setIcon(make_tool_icon("undo", "#F5F5F7", 17))
        btn_undo.setToolTip("撤销上一步 (Ctrl+Z / 右键)")
        btn_undo.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_undo.clicked.connect(self.undo_clicked.emit)
        layout.addWidget(btn_undo, alignment=Qt.AlignmentFlag.AlignHCenter)

        btn_cancel = QPushButton()
        btn_cancel.setObjectName("ToolBtn")
        btn_cancel.setFixedSize(36, 30)
        btn_cancel.setIcon(make_tool_icon("close", "#AEAEB2", 16))
        btn_cancel.setToolTip("取消 (Esc)")
        btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_cancel.clicked.connect(self.cancel_clicked.emit)
        layout.addWidget(btn_cancel, alignment=Qt.AlignmentFlag.AlignHCenter)

        btn_ok = QPushButton()
        btn_ok.setObjectName("ConfirmBtn")
        btn_ok.setFixedSize(38, 34)
        btn_ok.setIcon(make_tool_icon("check", "#FFFFFF", 18))
        btn_ok.setToolTip("完成并保存 (Enter / 双击 / 中键)")
        btn_ok.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_ok.clicked.connect(self.confirm_clicked.emit)
        layout.addWidget(btn_ok, alignment=Qt.AlignmentFlag.AlignHCenter)

    def sync_state(self, tool: str, color_hex: str, width: int) -> None:
        self.current_tool = tool
        self.current_color = color_hex
        self.current_width = width

        for t, btn in self.tool_buttons.items():
            btn.setProperty("active", "true" if t == tool else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

        for hex_code, cb in self.color_buttons.items():
            if hex_code.upper() == color_hex.upper():
                cb.setStyleSheet(
                    f"background-color: {hex_code}; border: 2px solid #FFFFFF; border-radius: 8px;"
                )
            else:
                border_c = "rgba(255,255,255,80)" if hex_code == "#1D1D1F" else "rgba(0,0,0,40)"
                cb.setStyleSheet(
                    f"background-color: {hex_code}; border: 1px solid {border_c}; border-radius: 8px;"
                )

        nearest = min(self.width_buttons.keys(), key=lambda k: abs(k - width))
        for w_val, wb in self.width_buttons.items():
            wb.setProperty("active", "true" if w_val == nearest else "false")
            wb.style().unpolish(wb)
            wb.style().polish(wb)
