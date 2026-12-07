# -*- coding: utf-8 -*-
"""
卡擦 (Kacha) - 桌面右下角悬浮标注小窗 (v2.0)
开启「右下角悬浮标注」后，截完图立即释放主屏幕，图片自动缩小停靠在桌面右下角，
用户可以边继续浏览/办公边用右侧工具栏或双滚轮对图片做红笔/图形标注，
最终保存时按 100% 原始高分辨率无损合成，画质零损失！
"""

from __future__ import annotations

from typing import List, Optional, Tuple

from PIL import Image
from PyQt6.QtCore import QPoint, QRect, Qt, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QGuiApplication,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPixmap,
    QWheelEvent,
)
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from annotation_tools import (
    PALETTE_HEX,
    TOOLS_ORDER,
    AnnotationStroke,
    RightAnnotationToolbar,
    render_stroke,
)
from config import AppConfig
from ui_styles import apply_card_shadow


def _pil_to_qpixmap(img: Image.Image) -> QPixmap:
    rgb = img.convert("RGB")
    qimg = QImage(rgb.tobytes("raw", "RGB"), rgb.width, rgb.height, rgb.width * 3, QImage.Format.Format_RGB888)
    return QPixmap.fromImage(qimg.copy())


def _qimage_to_pil(qimg: QImage) -> Image.Image:
    converted = qimg.convertToFormat(QImage.Format.Format_RGBA8888)
    ptr = converted.bits()
    ptr.setsize(converted.sizeInBytes())
    return Image.frombytes("RGBA", (converted.width(), converted.height()), bytes(ptr)).convert("RGB")


class MiniCanvasWidget(QWidget):
    """右下角小窗内的交互画布，坐标归一化映射至原图原生分辨率。"""

    state_changed = pyqtSignal()
    confirm_requested = pyqtSignal()

    def __init__(self, full_pil: Image.Image, full_pixmap: QPixmap, config: AppConfig, parent=None):
        super().__init__(parent)
        self.full_pil = full_pil
        self.full_pixmap = full_pixmap
        self.config = config

        self.tool_idx = 0
        self.color_idx = 0
        if config.default_pen_color in PALETTE_HEX:
            self.color_idx = PALETTE_HEX.index(config.default_pen_color)
        self.pen_width = max(2, min(18, config.default_pen_width))

        self.strokes: List[AnnotationStroke] = []
        self.active_stroke: Optional[AnnotationStroke] = None
        self.display_rect = QRect()

        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.CrossCursor)

    @property
    def current_tool(self) -> str:
        return TOOLS_ORDER[self.tool_idx]

    @property
    def current_color(self) -> str:
        return PALETTE_HEX[self.color_idx]

    def set_tool(self, tool: str) -> None:
        if tool in TOOLS_ORDER:
            self.tool_idx = TOOLS_ORDER.index(tool)
            self.state_changed.emit()

    def set_color(self, hex_color: str) -> None:
        if hex_color in PALETTE_HEX:
            self.color_idx = PALETTE_HEX.index(hex_color)
            self.state_changed.emit()

    def set_width(self, width: int) -> None:
        self.pen_width = max(2, min(20, width))
        self.state_changed.emit()

    def undo(self) -> None:
        if self.strokes:
            self.strokes.pop()
            self.update()

    def _compute_display_rect(self) -> QRect:
        iw, ih = max(1, self.full_pil.width), max(1, self.full_pil.height)
        cw, ch = max(1, self.width()), max(1, self.height())
        scale = min(cw / iw, ch / ih)
        dw, dh = int(iw * scale), int(ih * scale)
        return QRect((cw - dw) // 2, (ch - dh) // 2, dw, dh)

    def _widget_to_image_pt(self, pos: QPoint) -> Tuple[float, float]:
        r = self._compute_display_rect()
        if r.width() <= 0 or r.height() <= 0:
            return (0.0, 0.0)
        cx = max(r.left(), min(pos.x(), r.right()))
        cy = max(r.top(), min(pos.y(), r.bottom()))
        ix = (cx - r.left()) * (self.full_pil.width / r.width())
        iy = (cy - r.top()) * (self.full_pil.height / r.height())
        return (ix, iy)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            self.undo()
            return
        if event.button() == Qt.MouseButton.MiddleButton:
            self.confirm_requested.emit()
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return

        pt = self._widget_to_image_pt(event.position().toPoint())
        if self.current_tool == "text":
            text, ok = QInputDialog.getText(self, "添加文字批注", "输入内容：")
            if ok and text.strip():
                self.strokes.append(
                    AnnotationStroke(
                        tool="text",
                        color=self.current_color,
                        width=self.pen_width,
                        points=[pt],
                        text=text.strip(),
                    )
                )
                self.update()
            return

        self.active_stroke = AnnotationStroke(
            tool=self.current_tool,
            color=self.current_color,
            width=self.pen_width,
            points=[pt],
        )
        self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self.active_stroke is None:
            return
        pt = self._widget_to_image_pt(event.position().toPoint())
        if self.active_stroke.tool in ("rect", "ellipse", "line", "arrow"):
            if len(self.active_stroke.points) == 1:
                self.active_stroke.points.append(pt)
            else:
                self.active_stroke.points[-1] = pt
        else:
            self.active_stroke.points.append(pt)
        self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.active_stroke is not None:
            if len(self.active_stroke.points) >= 1:
                self.strokes.append(self.active_stroke)
            self.active_stroke = None
            self.update()

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta()
        is_h = abs(delta.x()) > abs(delta.y())
        shift = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        ctrl = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
        step = 1 if (delta.x() if is_h else delta.y()) > 0 else -1

        if ctrl:
            self.color_idx = (self.color_idx + step) % len(PALETTE_HEX)
        elif is_h or shift:
            act = self.config.bindings.wheel_secondary_action
            self._apply_wheel(act, step)
        else:
            act = self.config.bindings.wheel_primary_action
            self._apply_wheel(act, step)
        self.state_changed.emit()

    def _apply_wheel(self, action: str, step: int) -> None:
        if action == "switch_tool":
            self.tool_idx = (self.tool_idx + step) % len(TOOLS_ORDER)
        elif action == "brush_size":
            self.pen_width = max(2, min(20, self.pen_width + step))
        elif action == "switch_color":
            self.color_idx = (self.color_idx + step) % len(PALETTE_HEX)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        p.fillRect(self.rect(), QColor("#1C1C1E"))
        r = self._compute_display_rect()
        self.display_rect = r
        p.drawPixmap(r, self.full_pixmap)

        sx = r.width() / max(1, self.full_pil.width)
        sy = r.height() / max(1, self.full_pil.height)

        p.save()
        p.setClipRect(r)
        p.translate(r.left(), r.top())
        for s in self.strokes:
            render_stroke(p, s, self.full_pil, 0, 0, sx, sy, 1.0, 1.0)
        if self.active_stroke is not None:
            render_stroke(p, self.active_stroke, self.full_pil, 0, 0, sx, sy, 1.0, 1.0)
        p.restore()
        p.end()

    def render_final_image(self) -> Image.Image:
        """在原生高分辨率画布上按 100% 原始清晰度合成所有标注。"""
        scale = max(1.0, float(self.config.capture_scale))
        if scale > 1.01:
            target_w = int(round(self.full_pil.width * scale))
            target_h = int(round(self.full_pil.height * scale))
            base_pil = self.full_pil.resize((target_w, target_h), Image.Resampling.LANCZOS)
            out_pix = _pil_to_qpixmap(base_pil)
        else:
            out_pix = self.full_pixmap.copy()

        painter = QPainter(out_pix)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        for s in self.strokes:
            render_stroke(painter, s, self.full_pil, 0, 0, scale, scale, 1.0, 1.0)
        painter.end()
        return _qimage_to_pil(out_pix.toImage())


class CornerAnnotatorWindow(QWidget):
    """
    停靠在桌面右下角的苹果风格悬浮标注窗口：
    不抢占主屏幕，支持自由拖动、放大/还原切换，右侧自带完整图标+颜色工具栏。
    """

    saved = pyqtSignal(object, str)
    cancelled = pyqtSignal()

    def __init__(self, image: Image.Image, config: AppConfig, source_window_title: str = ""):
        super().__init__(None)
        self.config = config
        self.source_window_title = source_window_title
        self._drag_pos: Optional[QPoint] = None
        self._expanded = False

        self.full_pil = image.convert("RGB")
        self.full_pixmap = _pil_to_qpixmap(self.full_pil)

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)

        self._build_ui()
        self._dock_bottom_right()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 12)

        card = QFrame()
        card.setStyleSheet(
            "QFrame { background-color: #1C1C1E; border: 1px solid rgba(255,255,255,34); border-radius: 16px; }"
        )
        apply_card_shadow(card, blur=30, y_offset=8)
        outer.addWidget(card)

        root = QVBoxLayout(card)
        root.setContentsMargins(10, 8, 10, 10)
        root.setSpacing(8)

        # 顶栏（可拖动）
        top = QHBoxLayout()
        title = QLabel(f"右下角标注 · {self.full_pil.width}×{self.full_pil.height}")
        title.setStyleSheet("color: #E5E5EA; font-size: 11.5px; font-weight: 600; border: none;")
        top.addWidget(title)
        top.addStretch()

        self.btn_expand = QPushButton("放大")
        self.btn_expand.setStyleSheet(
            "QPushButton { background: rgba(255,255,255,18); color: #F5F5F7; border: none; "
            "border-radius: 6px; padding: 3px 9px; font-size: 11px; }"
            "QPushButton:hover { background: rgba(255,255,255,32); }"
        )
        self.btn_expand.clicked.connect(self._toggle_expand)
        top.addWidget(self.btn_expand)
        root.addLayout(top)

        # 主体：左侧画布 + 右侧竖向苹果工具栏
        body = QHBoxLayout()
        body.setSpacing(8)

        self.canvas = MiniCanvasWidget(self.full_pil, self.full_pixmap, self.config)
        self.canvas.state_changed.connect(self._sync_toolbar)
        self.canvas.confirm_requested.connect(self._finish)
        body.addWidget(self.canvas, 1)

        self.toolbar = RightAnnotationToolbar(
            initial_tool=self.canvas.current_tool,
            initial_color=self.canvas.current_color,
            initial_width=self.canvas.pen_width,
        )
        self.toolbar.tool_selected.connect(self.canvas.set_tool)
        self.toolbar.color_selected.connect(self.canvas.set_color)
        self.toolbar.width_selected.connect(self.canvas.set_width)
        self.toolbar.undo_clicked.connect(self.canvas.undo)
        self.toolbar.confirm_clicked.connect(self._finish)
        self.toolbar.cancel_clicked.connect(self._cancel)
        body.addWidget(self.toolbar)

        root.addLayout(body, 1)

    def _dock_bottom_right(self) -> None:
        screen = QGuiApplication.primaryScreen()
        avail = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1080)
        w = 480 if not self._expanded else min(900, avail.width() - 80)
        h = 460 if not self._expanded else min(680, avail.height() - 80)
        self.resize(w, h)
        self.move(avail.right() - w - 18, avail.bottom() - h - 18)

    def _toggle_expand(self) -> None:
        self._expanded = not self._expanded
        self.btn_expand.setText("缩小" if self._expanded else "放大")
        self._dock_bottom_right()

    def _sync_toolbar(self) -> None:
        self.toolbar.sync_state(self.canvas.current_tool, self.canvas.current_color, self.canvas.pen_width)

    def _finish(self) -> None:
        out = self.canvas.render_final_image()
        self.saved.emit(out, self.source_window_title)
        self.close()

    def _cancel(self) -> None:
        self.cancelled.emit()
        self.close()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self._cancel()
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._finish()
        elif event.key() == Qt.Key.Key_Z and (event.modifiers() & Qt.KeyboardModifier.ControlModifier):
            self.canvas.undo()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and event.position().y() <= 42:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_pos is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_pos)

    def mouseReleaseEvent(self, _event: QMouseEvent) -> None:
        self._drag_pos = None
