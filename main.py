# -*- coding: utf-8 -*-
"""
卡擦 (Kacha) - 主程序入口 (v2.0)
- 启动前优先注册 Qt6 DLL 目录并挂载全局异常兜底
- 后台静默驻留托盘 + 后台预热轻量 OCR 模型
- 支持全屏原地标注 与 右下角悬浮小窗标注（不遮挡主页面操作）
- 内置 2 小时未使用自动提醒计时器，用户选择暂不使用时自动走退出整理流程
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Optional


def _prepare_qt_dll_paths() -> None:
    if sys.platform != "win32":
        return
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    for d in (base / "PyQt6" / "Qt6" / "bin", base):
        if d.exists():
            try:
                os.add_dll_directory(str(d))
            except Exception:
                pass
            os.environ["PATH"] = str(d) + os.pathsep + os.environ.get("PATH", "")


_prepare_qt_dll_paths()

from PIL import Image
from PyQt6.QtCore import QObject, QTimer, pyqtSignal
from PyQt6.QtGui import QAction, QImage
from PyQt6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from capture import CaptureOverlay
from config import ConfigManager, format_trigger_label
from corner_annotator import CornerAnnotatorWindow
from dedup import find_duplicates
from exit_dialog import ExitPromptDialog
from hooks import GlobalInputHook
from idle_dialog import IdleReminderDialog
from organizer_window import OrganizerWindow
from recognizer import FastImageRecognizer, get_active_window_title
from settings_dialog import SettingsDialog
from storage import StorageManager
from ui_styles import create_app_icon


def install_crash_handler() -> None:
    import traceback
    from config import get_app_data_dir

    def _handle(exc_type, exc_value, exc_tb):
        err_text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        log_file = get_app_data_dir() / "crash.log"
        try:
            log_file.write_text(err_text, encoding="utf-8")
        except Exception:
            pass
        if sys.platform == "win32":
            try:
                import ctypes
                ctypes.windll.user32.MessageBoxW(
                    None,
                    f"卡擦遇到异常，日志已保存至：\n{log_file}\n\n{exc_value}",
                    "卡擦运行提示",
                    0x10,
                )
            except Exception:
                pass

    sys.excepthook = _handle


def open_folder_in_explorer(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


class KachaController(QObject):
    trigger_capture_signal = pyqtSignal()
    recognition_done_signal = pyqtSignal(str, str, float)

    def __init__(self, app: QApplication):
        super().__init__()
        self.app = app
        self.config_mgr = ConfigManager()
        self.cfg = self.config_mgr.config
        self.storage = StorageManager(self.cfg.resolved_save_root())
        self.recognizer = FastImageRecognizer(preferred_engine=self.cfg.ocr_engine)

        self.active_overlay: Optional[CaptureOverlay] = None
        self.corner_windows: list[CornerAnnotatorWindow] = []
        self.last_capture_ts: float = time.time()
        self._idle_prompt_open: bool = False

        self.settings_dialog = SettingsDialog(self.config_mgr)
        self.settings_dialog.settings_saved.connect(self._on_settings_saved)
        self.settings_dialog.request_capture.connect(self.start_capture)
        self.settings_dialog.request_organize.connect(self.open_organizer)
        self.settings_dialog.request_open_folder.connect(self.open_save_folder)
        self.settings_dialog.request_exit.connect(self.request_exit)

        self.trigger_capture_signal.connect(self.start_capture)
        self.recognition_done_signal.connect(self._on_recognition_done)

        self.hook = GlobalInputHook(
            on_trigger_capture=self.trigger_capture_signal.emit,
            capture_trigger=self.cfg.bindings.capture_trigger,
            alt_hotkey=self.cfg.bindings.capture_hotkey_alt,
            monitor_enabled=self.cfg.monitor_activity,
        )

        self._setup_tray()

        # 2 小时未使用自动提醒检测计时器（每 60 秒检查一次，极低开销）
        self.idle_timer = QTimer(self)
        self.idle_timer.setInterval(60_000)
        self.idle_timer.timeout.connect(self._check_idle_timeout)
        self.idle_timer.start()

        threading.Thread(target=self.recognizer.warmup, daemon=True, name="KachaOCRWarmup").start()
        self.hook.start()

    def _setup_tray(self) -> None:
        self.tray = QSystemTrayIcon(create_app_icon(64), self.app)
        self.tray.setToolTip(
            f"卡擦 Kacha · 后台运行中\n截图触发：{format_trigger_label(self.cfg.bindings.capture_trigger)}"
        )

        menu = QMenu()
        act_capture = QAction("立即截图", menu)
        act_capture.triggered.connect(self.start_capture)
        menu.addAction(act_capture)

        act_org = QAction("整理今日截图与去重", menu)
        act_org.triggered.connect(lambda: self.open_organizer(exit_after=False))
        menu.addAction(act_org)

        act_dir = QAction("打开桌面「卡擦」目录", menu)
        act_dir.triggered.connect(self.open_save_folder)
        menu.addAction(act_dir)

        menu.addSeparator()

        act_settings = QAction("偏好设置与画质调节", menu)
        act_settings.triggered.connect(self.show_settings)
        menu.addAction(act_settings)

        act_exit = QAction("退出卡擦", menu)
        act_exit.triggered.connect(self.request_exit)
        menu.addAction(act_exit)

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

        self.tray.showMessage(
            "卡擦已在后台就绪",
            f"按下 {format_trigger_label(self.cfg.bindings.capture_trigger)} 随时截图，右侧工具栏与滚轮均可快速标注。",
            QSystemTrayIcon.MessageIcon.Information,
            2600,
        )

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.show_settings()

    def show_settings(self) -> None:
        self.settings_dialog.show()
        self.settings_dialog.raise_()
        self.settings_dialog.activateWindow()

    def _on_settings_saved(self) -> None:
        self.cfg = self.config_mgr.config
        self.storage = StorageManager(self.cfg.resolved_save_root())
        self.hook.update_bindings(
            self.cfg.bindings.capture_trigger,
            self.cfg.bindings.capture_hotkey_alt,
        )
        self.hook.monitor_enabled = self.cfg.monitor_activity
        self.tray.setToolTip(
            f"卡擦 Kacha · 后台运行中\n截图触发：{format_trigger_label(self.cfg.bindings.capture_trigger)}"
        )

    def _check_idle_timeout(self) -> None:
        """超过设定时间（默认 2 小时）未截图时弹窗询问，若暂不使用则进入退出流程。"""
        if not self.cfg.idle_reminder_enabled or self._idle_prompt_open:
            return
        if self.active_overlay is not None or len(self.corner_windows) > 0:
            return
        idle_sec = time.time() - self.last_capture_ts
        limit_sec = max(60, int(self.cfg.idle_reminder_minutes) * 60)
        if idle_sec < limit_sec:
            return

        self._idle_prompt_open = True
        try:
            dlg = IdleReminderDialog(idle_minutes=int(self.cfg.idle_reminder_minutes))
            dlg.exec()
            if dlg.choice == IdleReminderDialog.RESULT_EXIT_FLOW:
                self.request_exit()
            else:
                self.last_capture_ts = time.time()
        finally:
            self._idle_prompt_open = False

    def start_capture(self) -> None:
        if self.active_overlay is not None:
            return
        self.last_capture_ts = time.time()
        self.hook.overlay_active = True
        win_title = get_active_window_title()

        overlay = CaptureOverlay(self.cfg, source_window_title=win_title)
        overlay.captured.connect(self._on_image_captured)
        overlay.dock_requested.connect(self._open_corner_annotator)
        overlay.cancelled.connect(self._on_capture_closed)
        overlay.destroyed.connect(self._on_capture_closed)
        self.active_overlay = overlay
        overlay.show_topmost()

    def _on_capture_closed(self) -> None:
        self.active_overlay = None
        self.hook.overlay_active = False

    def _open_corner_annotator(self, img: Image.Image, window_title: str) -> None:
        """在桌面右下角弹出紧凑标注窗，主屏幕可立即恢复正常操作。"""
        self._on_capture_closed()
        win = CornerAnnotatorWindow(img, self.cfg, source_window_title=window_title)
        win.saved.connect(self._on_image_captured)
        win.destroyed.connect(lambda _obj=None, w=win: self._remove_corner_win(w))
        self.corner_windows.append(win)
        win.show()
        win.raise_()
        win.activateWindow()

    def _remove_corner_win(self, win: CornerAnnotatorWindow) -> None:
        if win in self.corner_windows:
            self.corner_windows.remove(win)

    def _on_image_captured(self, img: Image.Image, window_title: str) -> None:
        self.last_capture_ts = time.time()
        if self.cfg.auto_copy_clipboard:
            rgb = img.convert("RGB")
            qimg = QImage(
                rgb.tobytes("raw", "RGB"),
                rgb.width,
                rgb.height,
                rgb.width * 3,
                QImage.Format.Format_RGB888,
            )
            self.app.clipboard().setImage(qimg.copy())

        quality_mode = self.cfg.image_quality

        def worker():
            res = self.recognizer.recognize(img, window_title=window_title)
            saved_path = self.storage.save_screenshot(
                img, recognized_label=res.label, quality_mode=quality_mode
            )
            self.recognition_done_signal.emit(str(saved_path), res.label, res.elapsed_ms)

        threading.Thread(target=worker, daemon=True, name="KachaSaveWorker").start()

    def _on_recognition_done(self, saved_path: str, label: str, elapsed_ms: float) -> None:
        p = Path(saved_path)
        self.tray.showMessage(
            f"已保存：{label}",
            f"目录：{p.parent.name}  ({elapsed_ms:.0f}ms 识别完成)",
            QSystemTrayIcon.MessageIcon.NoIcon,
            1800,
        )

    def open_save_folder(self) -> None:
        today_folder = self.storage.find_today_folder() or self.storage.root_dir
        open_folder_in_explorer(today_folder)

    def open_organizer(self, exit_after: bool = False) -> None:
        win = OrganizerWindow(self.storage, self.cfg, exit_after_close=exit_after)
        win.exec()
        if exit_after:
            self._quit_immediately()

    def request_exit(self) -> None:
        self.settings_dialog.hide()
        today_records = self.storage.list_today_images()

        if self.cfg.ask_organize_on_exit and len(today_records) > 0:
            dups = find_duplicates(
                [r.path for r in today_records],
                threshold=float(self.cfg.duplicate_threshold),
            )
            dlg = ExitPromptDialog(today_count=len(today_records), duplicate_count=len(dups))
            dlg.exec()
            if dlg.choice == ExitPromptDialog.RESULT_ORGANIZE:
                self.open_organizer(exit_after=True)
                return
            if dlg.choice == ExitPromptDialog.RESULT_CANCEL:
                return

        self._quit_immediately()

    def _quit_immediately(self) -> None:
        self.idle_timer.stop()
        self.hook.stop()
        self.tray.hide()
        self.app.quit()


def main() -> int:
    install_crash_handler()
    app = QApplication(sys.argv)
    app.setApplicationName("卡擦")
    app.setQuitOnLastWindowClosed(False)

    controller = KachaController(app)
    app.setProperty("_kacha_controller", controller)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
