# -*- coding: utf-8 -*-
"""
卡擦 (Kacha) - 智能吸附与用户习惯区域预测引擎（64位 Windows 安全加固版）
显式声明所有 Win32 ctypes argtypes/restype，彻底杜绝 64 位 HWND 截断导致的闪退。
"""

from __future__ import annotations

import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

from config import get_app_data_dir


@dataclass
class SnapRect:
    x: int
    y: int
    w: int
    h: int
    source: str     # "habit" | "window"
    label: str
    score: float = 1.0

    @property
    def area(self) -> int:
        return max(0, self.w) * max(0, self.h)

    def contains(self, px: int, py: int) -> bool:
        return self.x <= px <= self.x + self.w and self.y <= py <= self.y + self.h


class HabitStore:
    """持久化学习用户的截图位置与尺寸习惯。"""

    def __init__(self, path: Optional[Path] = None):
        self.path = path or (get_app_data_dir() / "habits.json")
        self.records: List[dict] = self._load()

    def _load(self) -> List[dict]:
        if self.path.exists():
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    return data[-120:]
            except Exception:
                pass
        return []

    def record_capture(
        self,
        x: int,
        y: int,
        w: int,
        h: int,
        screen_w: int,
        screen_h: int,
        window_title: str = "",
    ) -> None:
        if w < 24 or h < 24 or screen_w <= 0 or screen_h <= 0:
            return
        app_key = _extract_app_key(window_title)
        self.records.append({
            "nx": round(x / screen_w, 4),
            "ny": round(y / screen_h, 4),
            "nw": round(w / screen_w, 4),
            "nh": round(h / screen_h, 4),
            "app": app_key,
            "ts": int(time.time()),
        })
        self.records = self.records[-120:]
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.records, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass

    def predict_habit_rects(
        self, screen_w: int, screen_h: int, window_title: str = ""
    ) -> List[SnapRect]:
        if not self.records or screen_w <= 0 or screen_h <= 0:
            return []

        app_key = _extract_app_key(window_title)
        clusters: List[dict] = []

        for rec in self.records:
            rx = int(rec["nx"] * screen_w)
            ry = int(rec["ny"] * screen_h)
            rw = int(rec["nw"] * screen_w)
            rh = int(rec["nh"] * screen_h)
            if rw < 30 or rh < 30:
                continue

            weight = 2.2 if (app_key and rec.get("app") == app_key) else 1.0
            merged = False
            for c in clusters:
                if _rect_iou((rx, ry, rw, rh), (c["x"], c["y"], c["w"], c["h"])) >= 0.62:
                    total_w = c["weight"] + weight
                    c["x"] = int((c["x"] * c["weight"] + rx * weight) / total_w)
                    c["y"] = int((c["y"] * c["weight"] + ry * weight) / total_w)
                    c["w"] = int((c["w"] * c["weight"] + rw * weight) / total_w)
                    c["h"] = int((c["h"] * c["weight"] + rh * weight) / total_w)
                    c["weight"] = total_w
                    c["count"] += 1
                    merged = True
                    break
            if not merged:
                clusters.append({"x": rx, "y": ry, "w": rw, "h": rh, "weight": weight, "count": 1})

        results: List[SnapRect] = []
        clusters.sort(key=lambda c: c["weight"], reverse=True)
        for c in clusters[:8]:
            if c["count"] >= 2 or c["weight"] >= 2.0:
                results.append(
                    SnapRect(
                        x=c["x"],
                        y=c["y"],
                        w=c["w"],
                        h=c["h"],
                        source="habit",
                        label="习惯区域 · 单击直接选中",
                        score=c["weight"],
                    )
                )
        return results


def _extract_app_key(window_title: str) -> str:
    if not window_title:
        return ""
    parts = [p.strip() for p in window_title.split(" - ") if p.strip()]
    return parts[-1].lower()[:32] if parts else window_title.lower()[:32]


def _rect_iou(a: Tuple[int, int, int, int], b: Tuple[int, int, int, int]) -> float:
    ax1, ay1, aw, ah = a
    bx1, by1, bw, bh = b
    ax2, ay2 = ax1 + aw, ay1 + ah
    bx2, by2 = bx1 + bw, by1 + bh
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    inter = max(0, ix2 - ix1) * max(0, iy2 - iy1)
    if inter <= 0:
        return 0.0
    union = aw * ah + bw * bh - inter
    return inter / union if union > 0 else 0.0


def enumerate_windows_rects(
    origin_x: int,
    origin_y: int,
    scale_x: float,
    scale_y: float,
    max_w: int,
    max_h: int,
) -> List[SnapRect]:
    """枚举当前屏幕可见窗口精确边界（显式声明 64 位 Win32 函数原型）。"""
    if sys.platform != "win32":
        return []
    rects: List[SnapRect] = []
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        dwmapi = ctypes.windll.dwmapi

        # 显式声明 64 位安全原型，避免 HWND 指针截断导致访问违例闪退
        user32.IsWindowVisible.argtypes = [wintypes.HWND]
        user32.IsWindowVisible.restype = wintypes.BOOL
        user32.IsIconic.argtypes = [wintypes.HWND]
        user32.IsIconic.restype = wintypes.BOOL
        user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        user32.GetWindowRect.restype = wintypes.BOOL
        user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        user32.GetWindowTextLengthW.restype = ctypes.c_int
        user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.GetWindowTextW.restype = ctypes.c_int
        dwmapi.DwmGetWindowAttribute.argtypes = [
            wintypes.HWND,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long

        DWMWA_EXTENDED_FRAME_BOUNDS = 9
        DWMWA_CLOAKED = 14
        WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        user32.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
        user32.EnumWindows.restype = wintypes.BOOL

        def get_exact_rect(hwnd) -> Optional[Tuple[int, int, int, int]]:
            r = wintypes.RECT()
            res = dwmapi.DwmGetWindowAttribute(
                hwnd, DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(r), ctypes.sizeof(r)
            )
            if res != 0:
                if not user32.GetWindowRect(hwnd, ctypes.byref(r)):
                    return None
            lx = int((r.left - origin_x) / scale_x)
            ly = int((r.top - origin_y) / scale_y)
            lw = int((r.right - r.left) / scale_x)
            lh = int((r.bottom - r.top) / scale_y)
            x1 = max(0, lx)
            y1 = max(0, ly)
            x2 = min(max_w, lx + lw)
            y2 = min(max_h, ly + lh)
            if x2 - x1 < 48 or y2 - y1 < 36:
                return None
            return (x1, y1, x2 - x1, y2 - y1)

        def enum_cb(hwnd, _lparam):
            try:
                if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
                    return True
                cloaked = ctypes.c_int(0)
                dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
                if cloaked.value != 0:
                    return True

                box = get_exact_rect(hwnd)
                if box is None:
                    return True
                x, y, w, h = box
                if w >= max_w - 4 and h >= max_h - 4:
                    return True

                length = user32.GetWindowTextLengthW(hwnd)
                title = ""
                if length > 0:
                    buf = ctypes.create_unicode_buffer(length + 1)
                    user32.GetWindowTextW(hwnd, buf, length + 1)
                    title = buf.value.strip()

                short_title = (title[:14] + "…") if len(title) > 14 else (title or "窗口区域")
                rects.append(SnapRect(x=x, y=y, w=w, h=h, source="window", label=f"吸附：{short_title}"))
            except Exception:
                pass
            return len(rects) < 28

        cb = WNDENUMPROC(enum_cb)
        user32.EnumWindows(cb, 0)
    except Exception:
        pass
    return rects


class SmartSnapEngine:
    """结合用户习惯预测 + 窗口智能吸附 + 拖动边缘磁吸的统一引擎。"""

    def __init__(
        self,
        habit_store: HabitStore,
        window_rects: List[SnapRect],
        habit_rects: List[SnapRect],
        magnet_px: int = 10,
    ):
        self.habit_store = habit_store
        self.window_rects = window_rects
        self.habit_rects = habit_rects
        self.magnet_px = magnet_px

    def guess_at(self, px: int, py: int) -> Optional[SnapRect]:
        habit_hits = [r for r in self.habit_rects if r.contains(px, py)]
        if habit_hits:
            habit_hits.sort(key=lambda r: (-r.score, r.area))
            return habit_hits[0]

        win_hits = [r for r in self.window_rects if r.contains(px, py)]
        if win_hits:
            return win_hits[0]
        return None

    def snap_point(self, px: int, py: int) -> Tuple[int, int]:
        best_x, best_y = px, py
        min_dx = self.magnet_px + 1
        min_dy = self.magnet_px + 1

        for r in self.window_rects[:12] + self.habit_rects[:4]:
            for ex in (r.x, r.x + r.w):
                dx = abs(px - ex)
                if dx < min_dx:
                    min_dx = dx
                    best_x = ex
            for ey in (r.y, r.y + r.h):
                dy = abs(py - ey)
                if dy < min_dy:
                    min_dy = dy
                    best_y = ey
        return best_x, best_y
