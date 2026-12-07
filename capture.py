# -*- coding: utf-8 -*-
"""
卡擦 (Kacha) - 极速全屏截图、智能吸附与右侧苹果风标注浮层 (v2.0)
特性：
- 严格 1:1 逻辑桌面显示，杜绝 DPI 缩放放大；输出支持 1.0x / 1.5x / 2.0x 无损高清渲染
- 悬停自动吸附窗口与习惯预测，单击选中、拖动边缘磁吸
- 右侧竖向苹果风标注工具栏：8种图形图标直达 + 8色调色盘 + 粗细切换 + 双滚轮无缝联动
- 支持「右下角悬浮标注模式」：框选完成后立即释放主屏幕，交由右下角小窗继续标注
"""

from __future__ import annotations

import sys
from typing import List, Optional, Tuple

from PIL import Image
from PyQt6.QtCore import QPoint, QRect, Qt, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QFont,
    QGuiApplication,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPen,
    QPixmap,
    QWheelEvent,
)
from PyQt6.QtWidgets import QInputDialog, QWidget

from annotation_tools import (
    PALETTE_HEX,
    TOOLS_ORDER,
    AnnotationStroke,
    RightAnnotationToolbar,
    render_stroke,
)
from config import AppConfig
from snap_engine import HabitStore, SmartSnapEngine, SnapRect, enumerate_windows_rects


def grab_virtual_screen() -> Tuple[Image.Image, Tuple[int, int]]:
    try:
        import mss
        with mss.mss() as sct:
            mon = sct.monitors[0]
            raw = sct.grab(mon)
            img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
            return img, (int(mon["left"]), int(mon["top"]))
    except Exception:
        from PIL import ImageGrab
        img = ImageGrab.grab(all_screens=True).convert("RGB")
        return img, (0, 0)


def get_logical_virtual_geometry() -> QRect:
    screens = QGuiApplication.screens()
    if not screens:
        return QRect(0, 0, 1920, 1080)
    rect = QRect()
    for s in screens:
        rect = rect.united(s.geometry())
    return rect


def pil_to_qpixmap(img: Image.Image) -> QPixmap:
    rgb = img.convert("RGB")
    qimg = QImage(rgb.tobytes("raw", "RGB"), rgb.width, rgb.height, rgb.width * 3, QImage.Format.Format_RGB888)
    return QPixmap.fromImage(qimg.copy())


def qimage_to_pil(qimg: QImage) -> Image.Image:
    converted = qimg.convertToFormat(QImage.Format.Format_RGBA8888)
    ptr = converted.bits()
    ptr.setsize(converted.sizeInBytes())
    return Image.frombytes("RGBA", (converted.width(), converted.height()), bytes(ptr)).convert("RGB")


def force_window_topmost(widget: QWidget) -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        user32.SetWindowPos.argtypes = [
            wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
            ctypes.c_int, ctypes.c_int, wintypes.UINT,
        ]
        user32.SetWindowPos.restype = wintypes.BOOL
        user32.SetForegroundWindow.argtypes = [wintypes.HWND]
        user32.SetForegroundWindow.restype = wintypes.BOOL
        hwnd = wintypes.HWND(int(widget.winId()))
        user32.SetWindowPos(hwnd, wintypes.HWND(-1), 0, 0, 0, 0, 0x0002 | 0x0001 | 0x0040)
        user32.SetForegroundWindow(hwnd)
    except Exception:
        pass


class CaptureOverlay(QWidget):
    """1:1 全屏截图浮层（带智能吸附 + 右侧苹果风竖向标注栏 + 右下角小窗交接）。"""

    captured = pyqtSignal(object, str)        # (PIL.Image, window_title) 直接保存
    dock_requested = pyqtSignal(object, str)  # (PIL.Image, window_title) 移交右下角悬浮小窗标注
    cancelled = pyqtSignal()

    def __init__(self, config: AppConfig, source_window_title: str = ""):
        super().__init__(None)
        self.config = config
        self.source_window_title = source_window_title

        self.full_pil, self.phys_origin = grab_virtual_screen()
        self.logical_geo = get_logical_virtual_geometry()
        self.logical_w = max(1, self.logical_geo.width())
        self.logical_h = max(1, self.logical_geo.height())
        self.scale_x = self.full_pil.width / self.logical_w
        self.scale_y = self.full_pil.height / self.logical_h

        self.full_pixmap = pil_to_qpixmap(self.full_pil)

        self.habit_store = HabitStore()
        win_rects = enumerate_windows_rects(
            origin_x=self.phys_origin[0],
            origin_y=self.phys_origin[1],
            scale_x=self.scale_x,
            scale_y=self.scale_y,
            max_w=self.logical_w,
            max_h=self.logical_h,
        )
        habit_rects = self.habit_store.predict_habit_rects(
            self.logical_w, self.logical_h, window_title=source_window_title
        )
        self.snap_engine = SmartSnapEngine(self.habit_store, win_rects, habit_rects)
        self.hover_snap: Optional[SnapRect] = None

        self.mode = "selecting"
        self.is_dragging_sel = False
        self.sel_start: Optional[QPoint] = None
        self.sel_end: Optional[QPoint] = None
        self.selection_rect = QRect()

        self.tool_idx = 0
        self.color_idx = 0
        if config.default_pen_color in PALETTE_HEX:
            self.color_idx = PALETTE_HEX.index(config.default_pen_color)
        self.pen_width = max(2, min(18, config.default_pen_width))

        self.strokes: List[AnnotationStroke] = []
        self.active_stroke: Optional[AnnotationStroke] = None

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.BypassWindowManagerHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setGeometry(self.logical_geo)

        # 右侧竖向苹果风工具栏
        self.toolbar = RightAnnotationToolbar(
            initial_tool=self.current_tool,
            initial_color=self.current_color,
            initial_width=self.pen_width,
            parent=self,
        )
        self.toolbar.tool_selected.connect(self._on_tool_selected)
        self.toolbar.color_selected.connect(self._on_color_selected)
        self.toolbar.width_selected.connect(self._on_width_selected)
        self.toolbar.undo_clicked.connect(self.undo_stroke)
        self.toolbar.confirm_clicked.connect(self.finish_capture)
        self.toolbar.cancel_clicked.connect(self.cancel_capture)
        self.toolbar.hide()

    @property
    def current_tool(self) -> str:
        return TOOLS_ORDER[self.tool_idx]

    @property
    def current_color(self) -> str:
        return PALETTE_HEX[self.color_idx]

    def _on_tool_selected(self, tool: str) -> None:
        if tool in TOOLS_ORDER:
            self.tool_idx = TOOLS_ORDER.index(tool)
            self._sync_toolbar()

    def _on_color_selected(self, hex_code: str) -> None:
        if hex_code in PALETTE_HEX:
            self.color_idx = PALETTE_HEX.index(hex_code)
            self._sync_toolbar()

    def _on_width_selected(self, width: int) -> None:
        self.pen_width = max(2, min(20, width))
        self._sync_toolbar()

    def _sync_toolbar(self) -> None:
        self.toolbar.sync_state(self.current_tool, self.current_color, self.pen_width)

    def _position_right_toolbar(self) -> None:
        """将竖向工具栏优雅停靠在选区右侧（若右侧空间不足则自动贴靠选区左侧或内侧）。"""
        if self.selection_rect.isNull():
            self.toolbar.hide()
            return
        self.toolbar.adjustSize()
        tb_w, tb_h = self.toolbar.width(), self.toolbar.height()
        r = self.selection_rect

        # 优先放在选区右侧 12px 处
        x = r.right() + 12
        if x + tb_w > self.width() - 8:
            # 右侧放不下，尝试放左侧
            x = r.left() - tb_w - 12
            if x < 8:
                # 全屏选区时贴靠屏幕最右侧内部
                x = self.width() - tb_w - 14

        # 垂直与选区居中对齐，但不超出屏幕上下界
        y = r.top() + (r.height() - tb_h) // 2
        y = max(12, min(y, self.height() - tb_h - 12))

        self.toolbar.move(x, y)
        self.toolbar.show()
        self.toolbar.raise_()

    def show_topmost(self) -> None:
        self.show()
        self.raise_()
        self.activateWindow()
        force_window_topmost(self)

    def _enter_annotation_or_dock(self) -> None:
        """选区确定后：若开启「右下角悬浮标注」，立即释放全屏并交接至右下角小窗；否则原地弹出右侧工具栏。"""
        r = self.selection_rect
        self.habit_store.record_capture(
            x=r.left(),
            y=r.top(),
            w=r.width(),
            h=r.height(),
            screen_w=self.logical_w,
            screen_h=self.logical_h,
            window_title=self.source_window_title,
        )

        if self.config.dock_corner_annotator:
            phys_r = self._logical_to_physical_rect(r)
            cropped = self.full_pil.crop((phys_r.left(), phys_r.top(), phys_r.left() + phys_r.width(), phys_r.top() + phys_r.height()))
            self.dock_requested.emit(cropped, self.source_window_title)
            self.close()
            return

        self.mode = "annotating"
        self.setCursor(Qt.CursorShape.CrossCursor)
        self._position_right_toolbar()

    # ---------------- 鼠标与双滚轮交互 ---------------- #

    def mousePressEvent(self, event: QMouseEvent) -> None:
        pos = event.position().toPoint()
        if event.button() == Qt.MouseButton.RightButton:
            if self.mode == "annotating" and self.strokes:
                self.undo_stroke()
            else:
                self.cancel_capture()
            return

        if event.button() == Qt.MouseButton.MiddleButton:
            if self.mode == "annotating" and self.selection_rect.width() > 8:
                self.finish_capture()
            return

        if event.button() != Qt.MouseButton.LeftButton:
            return

        if self.mode == "selecting":
            self.is_dragging_sel = True
            sx, sy = self.snap_engine.snap_point(pos.x(), pos.y())
            self.sel_start = QPoint(sx, sy)
            self.sel_end = QPoint(sx, sy)
            self.selection_rect = QRect(self.sel_start, self.sel_end).normalized()
            self.update()
        elif self.mode == "annotating":
            if not self.selection_rect.contains(pos):
                return
            if self.current_tool == "text":
                text, ok = QInputDialog.getText(self, "添加批注", "输入文字内容：")
                if ok and text.strip():
                    self.strokes.append(
                        AnnotationStroke(
                            tool="text",
                            color=self.current_color,
                            width=self.pen_width,
                            points=[(float(pos.x()), float(pos.y()))],
                            text=text.strip(),
                        )
                    )
                    self.update()
                return

            self.active_stroke = AnnotationStroke(
                tool=self.current_tool,
                color=self.current_color,
                width=self.pen_width,
                points=[(float(pos.x()), float(pos.y()))],
            )
            self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = event.position().toPoint()
        if self.mode == "selecting":
            if self.is_dragging_sel and self.sel_start is not None:
                sx, sy = self.snap_engine.snap_point(pos.x(), pos.y())
                self.sel_end = QPoint(sx, sy)
                self.selection_rect = QRect(self.sel_start, self.sel_end).normalized()
                self.hover_snap = None
            else:
                self.hover_snap = self.snap_engine.guess_at(pos.x(), pos.y())
            self.update()
        elif self.mode == "annotating" and self.active_stroke is not None:
            cx = float(max(self.selection_rect.left(), min(pos.x(), self.selection_rect.right())))
            cy = float(max(self.selection_rect.top(), min(pos.y(), self.selection_rect.bottom())))
            if self.active_stroke.tool in ("rect", "ellipse", "line", "arrow"):
                if len(self.active_stroke.points) == 1:
                    self.active_stroke.points.append((cx, cy))
                else:
                    self.active_stroke.points[-1] = (cx, cy)
            else:
                # 距离过滤 1.5px 避免高频微小抖动，提升绘制丝滑度
                lx, ly = self.active_stroke.points[-1]
                if (cx - lx) ** 2 + (cy - ly) ** 2 >= 2.25:
                    self.active_stroke.points.append((cx, cy))
            self.update(self.selection_rect.adjusted(-20, -20, 20, 20))

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if self.mode == "selecting" and self.is_dragging_sel:
            self.is_dragging_sel = False
            if self.selection_rect.width() >= 12 and self.selection_rect.height() >= 12:
                self._enter_annotation_or_dock()
            else:
                pos = event.position().toPoint()
                guessed = self.snap_engine.guess_at(pos.x(), pos.y())
                if guessed is not None:
                    self.selection_rect = QRect(guessed.x, guessed.y, guessed.w, guessed.h)
                    self.hover_snap = None
                    self._enter_annotation_or_dock()
                else:
                    self.sel_start = None
                    self.selection_rect = QRect()
            self.update()
        elif self.mode == "annotating" and self.active_stroke is not None:
            if len(self.active_stroke.points) >= 1:
                self.strokes.append(self.active_stroke)
            self.active_stroke = None
            self.update(self.selection_rect.adjusted(-20, -20, 20, 20))

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if self.mode == "annotating" and self.selection_rect.contains(event.position().toPoint()):
            self.finish_capture()

    def wheelEvent(self, event: QWheelEvent) -> None:
        if self.mode != "annotating":
            return
        delta = event.angleDelta()
        is_horizontal = abs(delta.x()) > abs(delta.y())
        shift_held = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        ctrl_held = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
        step = 1 if (delta.x() if is_horizontal else delta.y()) > 0 else -1

        if ctrl_held:
            self.color_idx = (self.color_idx + step) % len(PALETTE_HEX)
        elif is_horizontal or shift_held:
            self._apply_wheel_action(self.config.bindings.wheel_secondary_action, step)
        else:
            self._apply_wheel_action(self.config.bindings.wheel_primary_action, step)

        self._sync_toolbar()

    def _apply_wheel_action(self, action: str, step: int) -> None:
        if action == "switch_tool":
            self.tool_idx = (self.tool_idx + step) % len(TOOLS_ORDER)
        elif action == "brush_size":
            self.pen_width = max(2, min(20, self.pen_width + step))
        elif action == "switch_color":
            self.color_idx = (self.color_idx + step) % len(PALETTE_HEX)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.cancel_capture()
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self.mode == "annotating":
                self.finish_capture()
        elif event.key() == Qt.Key.Key_Z and (event.modifiers() & Qt.KeyboardModifier.ControlModifier):
            self.undo_stroke()

    def undo_stroke(self) -> None:
        if self.strokes:
            self.strokes.pop()
            self.update(self.selection_rect.adjusted(-20, -20, 20, 20))

    def cancel_capture(self) -> None:
        self.cancelled.emit()
        self.close()

    # ---------------- 渲染与高画质合成 ---------------- #

    def _logical_to_physical_rect(self, r: QRect) -> QRect:
        px1 = max(0, min(self.full_pil.width - 1, int(round(r.left() * self.scale_x))))
        py1 = max(0, min(self.full_pil.height - 1, int(round(r.top() * self.scale_y))))
        px2 = max(px1 + 1, min(self.full_pil.width, int(round((r.left() + r.width()) * self.scale_x))))
        py2 = max(py1 + 1, min(self.full_pil.height, int(round((r.top() + r.height()) * self.scale_y))))
        return QRect(px1, py1, px2 - px1, py2 - py1)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        p.drawPixmap(self.rect(), self.full_pixmap)
        p.fillRect(self.rect(), QColor(12, 14, 18, 108))

        active_rect = QRect()
        is_preview_snap = False
        if not self.selection_rect.isNull() and self.selection_rect.width() > 2:
            active_rect = self.selection_rect
        elif self.mode == "selecting" and self.hover_snap is not None:
            active_rect = QRect(self.hover_snap.x, self.hover_snap.y, self.hover_snap.w, self.hover_snap.h)
            is_preview_snap = True

        if not active_rect.isNull() and active_rect.width() > 2:
            phys_src = self._logical_to_physical_rect(active_rect)
            p.drawPixmap(active_rect, self.full_pixmap, phys_src)

            if not is_preview_snap:
                p.save()
                p.setClipRect(active_rect)
                for s in self.strokes:
                    render_stroke(p, s, self.full_pil, 0, 0, 1.0, 1.0, self.scale_x, self.scale_y)
                if self.active_stroke is not None:
                    render_stroke(p, self.active_stroke, self.full_pil, 0, 0, 1.0, 1.0, self.scale_x, self.scale_y)
                p.restore()

                p.setPen(QPen(QColor("#0071E3"), 2))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRect(active_rect)

                dim_text = f"{phys_src.width()} × {phys_src.height()}"
                p.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
                tag = QRect(active_rect.left(), max(6, active_rect.top() - 26), 98, 22)
                p.setBrush(QColor(28, 28, 30, 220))
                p.setPen(Qt.PenStyle.NoPen)
                p.drawRoundedRect(tag, 6, 6)
                p.setPen(QColor("#F5F5F7"))
                p.drawText(tag, Qt.AlignmentFlag.AlignCenter, dim_text)
            else:
                is_habit = self.hover_snap is not None and self.hover_snap.source == "habit"
                border_color = QColor("#34C759") if is_habit else QColor("#0071E3")
                p.setPen(QPen(border_color, 2, Qt.PenStyle.DashLine if is_habit else Qt.PenStyle.SolidLine))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRect(active_rect)

                label = self.hover_snap.label if self.hover_snap else "单击选中"
                p.setFont(QFont("Microsoft YaHei UI", 9, QFont.Weight.DemiBold))
                tw = p.fontMetrics().horizontalAdvance(label) + 22
                tag = QRect(active_rect.left(), max(6, active_rect.top() - 28), tw, 24)
                p.setBrush(QColor(28, 28, 30, 225))
                p.setPen(Qt.PenStyle.NoPen)
                p.drawRoundedRect(tag, 7, 7)
                p.setPen(QColor("#FFFFFF"))
                p.drawText(tag, Qt.AlignmentFlag.AlignCenter, label)
        else:
            hint = "悬停自动吸附窗口  ·  单击采用预测区域  ·  拖动自由框选  ·  Esc 退出"
            p.setFont(QFont("Microsoft YaHei UI", 10, QFont.Weight.Medium))
            hw = p.fontMetrics().horizontalAdvance(hint) + 36
            box = QRect((self.width() - hw) // 2, 22, hw, 34)
            p.setBrush(QColor(28, 28, 30, 215))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(box, 17, 17)
            p.setPen(QColor("#F5F5F7"))
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, hint)

        p.end()

    def finish_capture(self) -> None:
        r = self.selection_rect
        if r.isNull() or r.width() < 4 or r.height() < 4:
            self.cancel_capture()
            return

        phys_r = self._logical_to_physical_rect(r)
        out_scale = max(1.0, float(self.config.capture_scale))
        if out_scale > 1.01:
            cropped = self.full_pil.crop(
                (phys_r.left(), phys_r.top(), phys_r.left() + phys_r.width(), phys_r.top() + phys_r.height())
            )
            hi_pil = cropped.resize(
                (int(round(cropped.width * out_scale)), int(round(cropped.height * out_scale))),
                Image.Resampling.LANCZOS,
            )
            out_pix = pil_to_qpixmap(hi_pil)
        else:
            out_pix = self.full_pixmap.copy(phys_r)

        painter = QPainter(out_pix)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        for s in self.strokes:
            render_stroke(
                painter,
                s,
                self.full_pil,
                r.left(),
                r.top(),
                self.scale_x * out_scale,
                self.scale_y * out_scale,
                self.scale_x,
                self.scale_y,
            )
        painter.end()

        result_img = qimage_to_pil(out_pix.toImage())
        self.captured.emit(result_img, self.source_window_title)
        self.close()
