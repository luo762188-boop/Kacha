# -*- coding: utf-8 -*-
"""
卡擦 (Kacha) - 配置管理模块 (v2.0)
新增：画质档位与清晰度倍率、2小时闲置自动提醒、右下角悬浮标注模式配置。
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List


def get_desktop_path() -> Path:
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes

            buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
            res = ctypes.windll.shell32.SHGetFolderPathW(None, 0x0010, None, 0, buf)
            if res == 0 and buf.value:
                return Path(buf.value)
        except Exception:
            pass
    return Path.home() / "Desktop"


def get_app_data_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", str(Path.home())))
    else:
        base = Path.home() / ".config"
    app_dir = base / "Kacha"
    app_dir.mkdir(parents=True, exist_ok=True)
    return app_dir


@dataclass
class KeyBindings:
    capture_trigger: str = "mouse_middle"
    capture_hotkey_alt: str = "ctrl+alt+a"
    wheel_primary_action: str = "switch_tool"
    wheel_secondary_action: str = "brush_size"
    undo_hotkey: str = "ctrl+z"


@dataclass
class AppConfig:
    app_name: str = "卡擦"
    save_root: str = ""
    run_in_background: bool = True
    monitor_activity: bool = True
    ask_organize_on_exit: bool = True
    auto_copy_clipboard: bool = True
    ocr_engine: str = "auto"
    duplicate_threshold: int = 90
    default_pen_color: str = "#FF3B30"
    default_pen_width: int = 3
    # v2.0 画质设置：lossless_png (无损原画PNG) | high_png (高清PNG) | ultra_jpg (超清JPG 98%)
    image_quality: str = "lossless_png"
    # v2.0 输出清晰度倍率：1.0 (原生100%) | 1.5 (超清150%) | 2.0 (极清200%)
    capture_scale: float = 1.0
    # v2.0 闲置自动提醒（默认 120 分钟 = 2 小时）
    idle_reminder_enabled: bool = True
    idle_reminder_minutes: int = 120
    # v2.0 截完图自动缩小到桌面右下角继续标注，不遮挡主页面操作
    dock_corner_annotator: bool = False
    quick_categories: List[str] = field(
        default_factory=lambda: ["工作文档", "聊天记录", "参考素材", "代码报错", "重要待办"]
    )
    bindings: KeyBindings = field(default_factory=KeyBindings)

    def resolved_save_root(self) -> Path:
        if self.save_root:
            return Path(self.save_root)
        return get_desktop_path() / self.app_name


class ConfigManager:
    def __init__(self, config_path: Path | None = None):
        self.config_path = config_path or (get_app_data_dir() / "config.json")
        self.config = self.load()

    def load(self) -> AppConfig:
        if self.config_path.exists():
            try:
                raw = json.loads(self.config_path.read_text(encoding="utf-8"))
                bindings_raw = raw.pop("bindings", {})
                bindings = KeyBindings(**{
                    k: v for k, v in bindings_raw.items()
                    if k in KeyBindings.__dataclass_fields__
                })
                valid = {
                    k: v for k, v in raw.items()
                    if k in AppConfig.__dataclass_fields__
                }
                return AppConfig(**valid, bindings=bindings)
            except Exception:
                pass
        cfg = AppConfig()
        self.save(cfg)
        return cfg

    def save(self, cfg: AppConfig | None = None) -> None:
        if cfg is not None:
            self.config = cfg
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        self.config_path.write_text(
            json.dumps(asdict(self.config), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )


TOOL_DISPLAY_NAMES: Dict[str, str] = {
    "pen": "画笔",
    "highlighter": "荧光笔",
    "rect": "长方形",
    "ellipse": "椭圆",
    "line": "直线",
    "arrow": "箭头",
    "mosaic": "马赛克",
    "text": "文字",
}

QUALITY_OPTIONS = [
    ("lossless_png", "无损原画 PNG（最高画质，推荐）"),
    ("high_png", "高清 PNG（无损压缩，均衡体积）"),
    ("ultra_jpg", "超清 JPG（98% 品质，极速写入）"),
]

SCALE_OPTIONS = [
    (1.0, "1.0x 原生像素（推荐，与屏幕1:1一致）"),
    (1.5, "1.5x 超清锐化（放大高清晰度）"),
    (2.0, "2.0x 极清双倍（超精细标注文字）"),
]

TRIGGER_DISPLAY_NAMES: Dict[str, str] = {
    "mouse_middle": "鼠标滚轮中键",
    "mouse_x1": "鼠标侧键 1 (后退)",
    "mouse_x2": "鼠标侧键 2 (前进)",
}


def format_trigger_label(trigger: str) -> str:
    if not trigger:
        return "未设置"
    return TRIGGER_DISPLAY_NAMES.get(trigger.lower(), trigger.upper())
