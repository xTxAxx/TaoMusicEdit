# -*- coding: utf-8 -*-
"""Web UI 设置持久化。

将工作区、输出目录以及 detector / trimmer 的全部可调参数保存为本地
JSON 配置文件（``webui/settings.json``），使 Web UI 重启后自动恢复上次设置，
而不是每次启动都用默认值。

所有读写操作均加锁，避免后台任务线程与请求线程并发写坏文件。
"""
from __future__ import annotations

import json
import math
import os
import tempfile
import threading

_BASE = os.path.dirname(os.path.abspath(__file__))
SETTINGS_PATH = os.path.join(_BASE, "settings.json")
#: 读改写需在同一临界区内完成（可重入：update 内部会调用读取逻辑）
_LOCK = threading.RLock()

#: detector 参数默认值（与前端 static/js/params.js 的 default 保持一致）
DEFAULT_DETECTOR = {
    "target_color": "#F7F10F",
    "points": "20,20 1900,20 20,1060 1900,1060",
    "confidence_threshold": "0.97",
    "color_tolerance": "10.0",
    "scale_points": True,
    "search_window": "40",
    "initial_start": "35",
    "coarse_step": "5",
    "fine_step": "1",
    "extractor": "ffmpeg",
    "hwaccel": "auto",
}

#: trimmer 参数默认值（与前端 static/js/params.js 的 default 保持一致）。
#: 单个视频的起终点不参与持久化，起点偏移为全局设置。
DEFAULT_TRIMMER = {
    "start_offset": 0,
    "suffix": "_trim",
    "output_mode": "full",
    "force": False,
    "reencode": False,
    "hw_accel": "auto",
    "video_codec": "",
    "audio_codec": "",
}

#: 检测结果缓存配置默认值：enabled 关闭读写；limit 条目上限（0 = 不限）；
#: skip_cached 批量检测时跳过已有有效缓存的视频
DEFAULT_DETECT_CACHE = {
    "enabled": True,
    "limit": 0,
    "skip_cached": False,
}

#: 批处理设置默认值：workers 并发数（0 = 自动按 CPU 核数）
DEFAULT_BATCH = {
    "workers": 0,
}


def defaults() -> dict:
    """返回一份全新的默认设置。workspace/output_dir 为空表示使用项目根目录。"""
    return {
        "workspace": "",
        "output_dir": "",
        "detector": dict(DEFAULT_DETECTOR),
        "trimmer": dict(DEFAULT_TRIMMER),
        "detect_cache": dict(DEFAULT_DETECT_CACHE),
        "batch": dict(DEFAULT_BATCH),
        "timeline": {"auto_zoom": 0},
    }


def _merge(base: dict, data: dict) -> dict:
    """把 data 中合法的键合并到 base（缺失/类型非法的键回退默认值）。"""
    if not isinstance(data, dict):
        return base
    for key in ("workspace", "output_dir"):
        if isinstance(data.get(key), str):
            base[key] = data[key]
    for group in ("detector", "trimmer"):
        src = data.get(group)
        if isinstance(src, dict):
            for key in base[group]:
                if key not in src:
                    continue
                value = src[key]
                if group == "trimmer" and key == "start_offset":
                    try:
                        value = int(str(value))
                    except ValueError:
                        continue
                    if abs(value) > 2**53 - 1:
                        continue
                base[group][key] = value
    dc = data.get("detect_cache")
    if isinstance(dc, dict):
        if "enabled" in dc:
            base["detect_cache"]["enabled"] = bool(dc["enabled"])
        if "skip_cached" in dc:
            base["detect_cache"]["skip_cached"] = bool(dc["skip_cached"])
        if "limit" in dc:
            try:
                base["detect_cache"]["limit"] = max(0, int(dc["limit"]))
            except (TypeError, ValueError):
                pass
    batch = data.get("batch")
    if isinstance(batch, dict) and "workers" in batch:
        try:
            base["batch"]["workers"] = max(0, min(16, int(batch["workers"])))
        except (TypeError, ValueError):
            pass
    timeline = data.get("timeline")
    if isinstance(timeline, dict) and "auto_zoom" in timeline:
        try:
            factor = float(str(timeline["auto_zoom"]))
        except ValueError:
            pass
        else:
            if math.isfinite(factor) and factor >= 0:
                base["timeline"]["auto_zoom"] = factor
    return base


def _load_unlocked() -> dict:
    """在持锁状态下读取设置；文件缺失或损坏时返回默认值。"""
    try:
        with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return defaults()
    return _merge(defaults(), data)


def _write_unlocked(data: dict) -> None:
    """在持锁状态下原子写入设置文件（同目录临时文件 + replace）。"""
    directory = os.path.dirname(SETTINGS_PATH) or "."
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".settings_", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, SETTINGS_PATH)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def load() -> dict:
    """读取设置；配置文件不存在或损坏时返回默认值。"""
    with _LOCK:
        return _load_unlocked()


def update(patch: dict) -> dict:
    """加锁读取现有设置、应用局部更新并原子替换文件，返回更新后的完整设置。

    未提交的分组（如普通参数自动保存时未带的 detect_cache）保持原值，
    并发更新不同分组不会互相覆盖。
    """
    with _LOCK:
        merged = _merge(_load_unlocked(), patch)
        _write_unlocked(merged)
    return merged


def save(data: dict) -> dict:
    """保存设置（局部更新语义，未提供的分组保持已保存值）。"""
    return update(data)


def reset() -> dict:
    """恢复默认设置：删除配置文件并返回默认值。"""
    with _LOCK:
        try:
            os.remove(SETTINGS_PATH)
        except OSError:
            pass
    return defaults()
