# -*- coding: utf-8 -*-
"""
卡擦 (Kacha) - 高速重复/相似图片检测引擎
结合 dHash (差异哈希) + 亮度/色彩直方图相关性，在毫秒级识别完全重复或近似重复截图。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

import numpy as np
from PIL import Image


@dataclass
class DuplicateItem:
    """识别出的重复图片记录。"""
    index: int              # 在今日截图列表中的 1-based 编号
    path: Path              # 重复图片路径
    original_index: int     # 对应的主图 1-based 编号
    original_path: Path     # 对应的主图路径
    similarity: float       # 相似度百分比 (0.0 - 100.0)


def compute_dhash(image: Image.Image, hash_size: int = 8) -> int:
    """计算 64-bit 差异感知哈希 (dHash)，抗轻微缩放与压缩噪声。"""
    gray = image.convert("L").resize((hash_size + 1, hash_size), Image.Resampling.BILINEAR)
    arr = np.asarray(gray, dtype=np.int16)
    diff = arr[:, 1:] > arr[:, :-1]
    bits = diff.flatten()
    value = 0
    for b in bits:
        value = (value << 1) | int(b)
    return value


def compute_color_signature(image: Image.Image) -> np.ndarray:
    """计算轻量 RGB 归一化直方图，用于二次确认避免误判。"""
    small = image.convert("RGB").resize((64, 64), Image.Resampling.BILINEAR)
    arr = np.asarray(small)
    hist_parts = []
    for ch in range(3):
        h, _ = np.histogram(arr[:, :, ch], bins=16, range=(0, 256))
        hist_parts.append(h.astype(np.float32))
    vec = np.concatenate(hist_parts)
    norm = np.linalg.norm(vec)
    return vec / norm if norm > 0 else vec


def hamming_similarity(h1: int, h2: int, bit_len: int = 64) -> float:
    """将汉明距离转化为 0-100 相似度分数。"""
    dist = (h1 ^ h2).bit_count()
    return (1.0 - dist / bit_len) * 100.0


def combined_similarity(
    h1: int, sig1: np.ndarray, h2: int, sig2: np.ndarray
) -> float:
    """融合结构哈希 (70%) 与色彩直方图余弦相似度 (30%)。"""
    hash_sim = hamming_similarity(h1, h2)
    color_sim = float(np.clip(np.dot(sig1, sig2), 0.0, 1.0)) * 100.0
    return round(0.70 * hash_sim + 0.30 * color_sim, 1)


def find_duplicates(
    image_paths: Sequence[Path],
    threshold: float = 90.0,
) -> List[DuplicateItem]:
    """
    扫描给定顺序的图片列表，返回所有被判定为重复的图片及其对应的主图编号 (1-based)。
    较早拍摄的保留为主图，后续高度相似的标记为重复项供用户在右侧面板按编号勾选删除。
    """
    features: List[Tuple[int, Path, int, np.ndarray]] = []
    for idx, p in enumerate(image_paths, start=1):
        if not p.exists():
            continue
        try:
            with Image.open(p) as img:
                h = compute_dhash(img)
                sig = compute_color_signature(img)
            features.append((idx, p, h, sig))
        except Exception:
            continue

    representatives: List[Tuple[int, Path, int, np.ndarray]] = []
    duplicates: List[DuplicateItem] = []

    for idx, path, h, sig in features:
        matched = None
        best_sim = -1.0
        for rep_idx, rep_path, rep_h, rep_sig in representatives:
            sim = combined_similarity(h, sig, rep_h, rep_sig)
            if sim >= threshold and sim > best_sim:
                best_sim = sim
                matched = (rep_idx, rep_path)
        if matched is not None:
            duplicates.append(
                DuplicateItem(
                    index=idx,
                    path=path,
                    original_index=matched[0],
                    original_path=matched[1],
                    similarity=best_sim,
                )
            )
        else:
            representatives.append((idx, path, h, sig))

    return duplicates
