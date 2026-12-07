# -*- coding: utf-8 -*-
"""
卡擦 (Kacha) - 桌面存储与高画质保存模块 (v2.0)
支持无损原画 PNG、高清 PNG、超清 JPG (98%, 4:4:4 无色度抽样) 三档画质设置。
"""

from __future__ import annotations

import datetime as dt
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

from PIL import Image


INVALID_FILENAME_CHARS = re.compile(r'[\\/:*?"<>|\r\n\t]+')
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".webp"}


def sanitize_name(name: str, fallback: str = "截图", max_len: int = 24) -> str:
    cleaned = INVALID_FILENAME_CHARS.sub("", (name or "").strip())
    cleaned = re.sub(r"\s+", "_", cleaned).strip("._ ")
    if not cleaned:
        return fallback
    return cleaned[:max_len].rstrip("._ ") or fallback


@dataclass
class ScreenshotRecord:
    index: int
    path: Path
    name: str
    created_time: str
    category: str


class StorageManager:
    def __init__(self, root_dir: Path):
        self.root_dir = Path(root_dir)
        self.root_dir.mkdir(parents=True, exist_ok=True)

    def _today_prefix(self, date_obj: Optional[dt.date] = None) -> str:
        d = date_obj or dt.date.today()
        return d.strftime("%Y-%m-%d")

    def find_today_folder(self, date_obj: Optional[dt.date] = None) -> Optional[Path]:
        prefix = self._today_prefix(date_obj)
        if not self.root_dir.exists():
            return None
        candidates = sorted(
            [
                p for p in self.root_dir.iterdir()
                if p.is_dir() and (p.name == prefix or p.name.startswith(prefix + "_"))
            ],
            key=lambda p: p.stat().st_mtime,
        )
        return candidates[0] if candidates else None

    def get_or_create_today_folder(
        self, first_label: Optional[str] = None, date_obj: Optional[dt.date] = None
    ) -> Path:
        prefix = self._today_prefix(date_obj)
        existing = self.find_today_folder(date_obj)
        if existing is not None:
            if existing.name == prefix and first_label:
                remark = sanitize_name(first_label, fallback="", max_len=16)
                if remark:
                    target = self.root_dir / f"{prefix}_{remark}"
                    if not target.exists():
                        try:
                            existing.rename(target)
                            return target
                        except OSError:
                            return existing
            return existing

        remark = sanitize_name(first_label or "", fallback="", max_len=16)
        folder_name = f"{prefix}_{remark}" if remark else prefix
        folder = self.root_dir / folder_name
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def save_screenshot(
        self,
        image: Image.Image,
        recognized_label: str,
        now: Optional[dt.datetime] = None,
        quality_mode: str = "lossless_png",
    ) -> Path:
        """按所选画质档位保存截图（默认无损原画 PNG）。"""
        ts = now or dt.datetime.now()
        clean_label = sanitize_name(recognized_label, fallback="截图", max_len=20)
        folder = self.get_or_create_today_folder(first_label=clean_label, date_obj=ts.date())

        existing_count = len(self.list_today_images(date_obj=ts.date()))
        seq = existing_count + 1
        time_str = ts.strftime("%H%M%S")
        base_name = f"{seq:03d}_{time_str}_{clean_label}"

        ext = ".jpg" if quality_mode == "ultra_jpg" else ".png"
        target = folder / f"{base_name}{ext}"

        suffix = 1
        while target.exists():
            target = folder / f"{base_name}_{suffix}{ext}"
            suffix += 1

        if quality_mode == "ultra_jpg":
            # subsampling=0 保持 4:4:4 全色度，文字与红笔边缘极其锐利
            image.convert("RGB").save(target, format="JPEG", quality=98, subsampling=0, optimize=True)
        elif quality_mode == "high_png":
            image.save(target, format="PNG", compress_level=6, optimize=True)
        else:
            # lossless_png: 100% 无损且写入速度极快
            image.save(target, format="PNG", compress_level=1)
        return target

    def list_today_images(self, date_obj: Optional[dt.date] = None) -> List[ScreenshotRecord]:
        folder = self.find_today_folder(date_obj)
        if folder is None or not folder.exists():
            return []

        files: List[Tuple[float, Path, str]] = []
        for p in folder.rglob("*"):
            if p.is_file() and p.suffix.lower() in IMAGE_EXTS:
                rel_parent = p.parent.relative_to(folder)
                cat = "" if str(rel_parent) == "." else str(rel_parent).replace("\\", "/")
                files.append((p.stat().st_mtime, p, cat))

        files.sort(key=lambda x: (x[0], x[1].name))
        records: List[ScreenshotRecord] = []
        for idx, (mtime, p, cat) in enumerate(files, start=1):
            t_str = dt.datetime.fromtimestamp(mtime).strftime("%H:%M:%S")
            records.append(
                ScreenshotRecord(
                    index=idx,
                    path=p,
                    name=p.stem,
                    created_time=t_str,
                    category=cat,
                )
            )
        return records

    def move_to_category(
        self,
        image_paths: Sequence[Path],
        category_name: str,
        custom_prefix: str = "",
        date_obj: Optional[dt.date] = None,
    ) -> List[Tuple[Path, Path]]:
        folder = self.get_or_create_today_folder(date_obj=date_obj)
        safe_cat = sanitize_name(category_name, fallback="未分类", max_len=24)
        dest_dir = folder / safe_cat
        dest_dir.mkdir(parents=True, exist_ok=True)

        safe_prefix = sanitize_name(custom_prefix, fallback="", max_len=20) if custom_prefix else ""
        moved: List[Tuple[Path, Path]] = []

        for idx, src in enumerate(image_paths, start=1):
            src = Path(src)
            if not src.exists():
                continue
            new_stem = f"{safe_prefix}_{idx:02d}" if safe_prefix else src.stem
            dst = dest_dir / f"{new_stem}{src.suffix}"
            counter = 1
            while dst.exists() and dst.resolve() != src.resolve():
                dst = dest_dir / f"{new_stem}_{counter}{src.suffix}"
                counter += 1
            if dst.resolve() != src.resolve():
                shutil.move(str(src), str(dst))
            moved.append((src, dst))

        return moved

    def delete_files(self, image_paths: Sequence[Path], use_recycle_bin: bool = True) -> int:
        deleted = 0
        send2trash_fn = None
        if use_recycle_bin:
            try:
                from send2trash import send2trash as _s2t
                send2trash_fn = _s2t
            except Exception:
                send2trash_fn = None

        for p in image_paths:
            p = Path(p)
            if not p.exists():
                continue
            try:
                if send2trash_fn is not None:
                    send2trash_fn(str(p))
                else:
                    p.unlink()
                deleted += 1
            except Exception:
                pass
        return deleted
