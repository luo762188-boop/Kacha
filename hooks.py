# -*- coding: utf-8 -*-
"""
卡擦 (Kacha) - Windows 最高优先级全局鼠标与键盘钩子模块（64位安全加固版）
"""

from __future__ import annotations

import sys
import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional, Set


@dataclass
class ActivitySnapshot:
    mouse_clicks: int = 0
    key_presses: int = 0
    captures_triggered: int = 0
    last_active_ts: float = 0.0


VK_MAP = {
    "ctrl": {0x11, 0xA2, 0xA3},
    "shift": {0x10, 0xA0, 0xA1},
    "alt": {0x12, 0xA4, 0xA5},
    "win": {0x5B, 0x5C},
    "esc": {0x1B},
    "space": {0x20},
    "enter": {0x0D},
    "tab": {0x09},
    "printscreen": {0x2C},
    "prtsc": {0x2C},
    **{f"f{i}": {0x6F + i} for i in range(1, 13)},
    **{chr(c).lower(): {c} for c in range(ord("A"), ord("Z") + 1)},
    **{str(d): {0x30 + d} for d in range(10)},
}


def parse_hotkey_combo(combo: str) -> Set[int]:
    if not combo:
        return set()
    parts = [p.strip().lower() for p in combo.split("+") if p.strip()]
    vks: Set[int] = set()
    for p in parts:
        if p in VK_MAP:
            vks.add(min(VK_MAP[p]))
    return vks


class GlobalInputHook:
    def __init__(
        self,
        on_trigger_capture: Callable[[], None],
        capture_trigger: str = "mouse_middle",
        alt_hotkey: str = "ctrl+alt+a",
        monitor_enabled: bool = True,
    ):
        self.on_trigger_capture = on_trigger_capture
        self.capture_trigger = capture_trigger.lower()
        self.alt_hotkey = alt_hotkey.lower()
        self.monitor_enabled = monitor_enabled

        self.paused = False
        self.overlay_active = False
        self.stats = ActivitySnapshot(last_active_ts=time.time())

        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._thread_id: Optional[int] = None
        self._pressed_vks: Set[int] = set()
        self._last_trigger_ts = 0.0

    def update_bindings(self, capture_trigger: str, alt_hotkey: str) -> None:
        self.capture_trigger = (capture_trigger or "mouse_middle").lower()
        self.alt_hotkey = (alt_hotkey or "").lower()

    def start(self) -> None:
        if sys.platform != "win32":
            return
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_win32_hook_loop, daemon=True, name="KachaGlobalHook")
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if sys.platform == "win32" and self._thread_id:
            try:
                import ctypes
                ctypes.windll.user32.PostThreadMessageW(self._thread_id, 0x0012, 0, 0)
            except Exception:
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)

    def _fire_capture(self) -> None:
        now = time.time()
        if now - self._last_trigger_ts < 0.35:
            return
        self._last_trigger_ts = now
        self.stats.captures_triggered += 1
        self.stats.last_active_ts = now
        try:
            self.on_trigger_capture()
        except Exception:
            pass

    def _normalize_vk(self, vk: int) -> int:
        if vk in (0xA2, 0xA3):
            return 0x11
        if vk in (0xA0, 0xA1):
            return 0x10
        if vk in (0xA4, 0xA5):
            return 0x12
        return vk

    def _run_win32_hook_loop(self) -> None:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32

        LRESULT = ctypes.c_ssize_t
        ULONG_PTR = ctypes.c_size_t
        HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)

        # 显式声明全部 64 位安全的 Win32 API 签名
        user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
        user32.SetWindowsHookExW.restype = wintypes.HHOOK
        user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
        user32.UnhookWindowsHookEx.restype = wintypes.BOOL
        user32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
        user32.CallNextHookEx.restype = LRESULT
        user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
        user32.GetMessageW.restype = wintypes.BOOL

        try:
            kernel32.SetThreadPriority(kernel32.GetCurrentThread(), 2)
        except Exception:
            pass
        self._thread_id = kernel32.GetCurrentThreadId()

        WH_KEYBOARD_LL = 13
        WH_MOUSE_LL = 14
        WM_KEYDOWN = 0x0100
        WM_SYSKEYDOWN = 0x0104
        WM_KEYUP = 0x0101
        WM_SYSKEYUP = 0x0105
        WM_LBUTTONDOWN = 0x0201
        WM_RBUTTONDOWN = 0x0204
        WM_MBUTTONDOWN = 0x0207
        WM_XBUTTONDOWN = 0x020B

        class KBDLLHOOKSTRUCT(ctypes.Structure):
            _fields_ = [
                ("vkCode", wintypes.DWORD),
                ("scanCode", wintypes.DWORD),
                ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD),
                ("dwExtraInfo", ULONG_PTR),
            ]

        class MSLLHOOKSTRUCT(ctypes.Structure):
            _fields_ = [
                ("pt", wintypes.POINT),
                ("mouseData", wintypes.DWORD),
                ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD),
                ("dwExtraInfo", ULONG_PTR),
            ]

        def mouse_proc(nCode, wParam, lParam):
            try:
                if nCode >= 0:
                    if self.monitor_enabled and wParam in (WM_LBUTTONDOWN, WM_RBUTTONDOWN, WM_MBUTTONDOWN, WM_XBUTTONDOWN):
                        self.stats.mouse_clicks += 1
                        self.stats.last_active_ts = time.time()

                    if not self.paused and not self.overlay_active:
                        if wParam == WM_MBUTTONDOWN and self.capture_trigger == "mouse_middle":
                            self._fire_capture()
                            return 1
                        if wParam == WM_XBUTTONDOWN:
                            info = ctypes.cast(lParam, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
                            xbutton = (info.mouseData >> 16) & 0xFFFF
                            if xbutton == 1 and self.capture_trigger == "mouse_x1":
                                self._fire_capture()
                                return 1
                            if xbutton == 2 and self.capture_trigger == "mouse_x2":
                                self._fire_capture()
                                return 1
            except Exception:
                pass
            return user32.CallNextHookEx(None, nCode, wParam, lParam)

        def keyboard_proc(nCode, wParam, lParam):
            try:
                if nCode >= 0:
                    info = ctypes.cast(lParam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                    vk = self._normalize_vk(info.vkCode)
                    if wParam in (WM_KEYDOWN, WM_SYSKEYDOWN):
                        self._pressed_vks.add(vk)
                        if self.monitor_enabled:
                            self.stats.key_presses += 1
                            self.stats.last_active_ts = time.time()

                        if not self.paused and not self.overlay_active:
                            for combo in (self.capture_trigger, self.alt_hotkey):
                                if combo and not combo.startswith("mouse_"):
                                    target_vks = parse_hotkey_combo(combo)
                                    if target_vks and target_vks.issubset(self._pressed_vks):
                                        self._fire_capture()
                                        return 1
                    elif wParam in (WM_KEYUP, WM_SYSKEYUP):
                        self._pressed_vks.discard(vk)
            except Exception:
                pass
            return user32.CallNextHookEx(None, nCode, wParam, lParam)

        c_mouse_proc = HOOKPROC(mouse_proc)
        c_kbd_proc = HOOKPROC(keyboard_proc)

        h_mouse = user32.SetWindowsHookExW(WH_MOUSE_LL, c_mouse_proc, None, 0)
        h_kbd = user32.SetWindowsHookExW(WH_KEYBOARD_LL, c_kbd_proc, None, 0)

        msg = wintypes.MSG()
        try:
            while not self._stop_event.is_set():
                ret = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if ret <= 0:
                    break
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        finally:
            if h_mouse:
                user32.UnhookWindowsHookEx(h_mouse)
            if h_kbd:
                user32.UnhookWindowsHookEx(h_kbd)
