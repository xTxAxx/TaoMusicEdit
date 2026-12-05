# -*- coding: utf-8 -*-
"""FFmpeg 帧提取工具单元测试。"""
import json
import subprocess

import numpy as np
import pytest

from detector.utils.ffmpeg import (
    FFmpegExtractor,
    OpenCVExtractor,
    read_frame,
    read_frame_range,
    probe_video,
)
from detector.utils.color import color_confidence
from detector.tests.conftest import (
    REQUIRE_REAL,
    make_synthetic_video,
)

TARGET = (247, 241, 15)


@REQUIRE_REAL
class TestProbe:
    def test_probe_metadata(self, real_videos):
        info = probe_video(real_videos["input1"])
        assert info.has_video is True
        assert info.width == 1920
        assert info.height == 1080
        assert info.fps == pytest.approx(30.0, abs=0.5)
        assert info.duration > 200
        assert info.codec.lower() in ("h264", "hevc", "avc1")

    def test_probe_all_videos(self, real_videos):
        for name, path in real_videos.items():
            info = probe_video(path)
            assert info.width == 1920 and info.height == 1080, name


@REQUIRE_REAL
class TestReadFrame:
    def test_read_frame_shape(self, real_videos):
        info = probe_video(real_videos["input1"])
        frame = read_frame(info.path, 15.0, info.width, info.height)
        assert frame is not None
        assert frame.shape == (info.height, info.width, 3)
        assert frame.dtype == np.uint8

    def test_read_frame_in_region_is_target(self, real_videos):
        info = probe_video(real_videos["input1"])
        # 15s 处于目标颜色区域，四点应接近目标色
        frame = read_frame(info.path, 15.0, info.width, info.height)
        for (x, y) in [(20, 20), (1900, 20), (20, 1060), (1900, 1060)]:
            b, g, r = frame[y, x]
            assert color_confidence((r, g, b), TARGET, tolerance=10.0) >= 0.97

    def test_read_frame_out_of_range_returns_none(self, real_videos):
        info = probe_video(real_videos["input1"])
        assert read_frame(info.path, info.duration + 100, info.width, info.height) is None

    def test_read_frame_range(self, real_videos):
        info = probe_video(real_videos["input1"])
        frames = read_frame_range(info.path, 8.0, 9.0, info.width, info.height)
        # 1s 时长，30fps → 约 30 帧
        assert 20 <= len(frames) <= 31
        assert all(f.shape == (info.height, info.width, 3) for f in frames)


class TestSyntheticExtraction:
    def test_synthetic_read_frame_exact(self, tmp_path):
        path = make_synthetic_video(
            str(tmp_path / "s.mkv"), onset_sec=1.5, duration_sec=3.0
        )
        info = probe_video(path)
        assert info.width == 320 and info.height == 240
        assert info.fps == pytest.approx(30.0, abs=0.1)

        # 1.0s（onset 前）不匹配
        f0 = read_frame(path, 1.0, info.width, info.height)
        b, g, r = f0[5, 5]
        assert color_confidence((r, g, b), TARGET, tolerance=0.0) < 0.5

        # 2.0s（onset 后）精确命中
        f1 = read_frame(path, 2.0, info.width, info.height)
        b, g, r = f1[5, 5]
        assert (r, g, b) == TARGET

    def test_synthetic_read_frame_range_exact(self, tmp_path):
        path = make_synthetic_video(
            str(tmp_path / "s.mkv"), onset_sec=1.5, duration_sec=3.0, fps=30
        )
        info = probe_video(path)
        frames = read_frame_range(path, 1.4, 1.7, info.width, info.height)
        # 0.3s * 30fps ≈ 9 帧
        assert 5 <= len(frames) <= 11


@REQUIRE_REAL
class TestExtractors:
    def test_ffmpeg_extractor(self, real_videos):
        info = probe_video(real_videos["input1"])
        with FFmpegExtractor(info) as ex:
            frame = ex.read(10.0)
            assert frame is not None and frame.shape[0] == 1080
            frames = ex.read_range(8.0, 9.0)
            assert len(frames) > 0

    def test_opencv_extractor(self, real_videos):
        info = probe_video(real_videos["input1"])
        with OpenCVExtractor(info) as ex:
            frame = ex.read(10.0)
            assert frame is not None and frame.shape[0] == 1080
            frames = ex.read_range(8.0, 9.0)
            assert len(frames) > 0


class TestRotationMetadata:
    """旋转元数据：探测尺寸为显示方向，单帧 reshape 与之一致（TM-10）。"""

    @staticmethod
    def _fake_proc(payload, raw: bytes = b""):
        return subprocess.CompletedProcess(
            args=[], returncode=0, stdout=raw or json.dumps(payload).encode(), stderr=b"")

    def _probe(self, monkeypatch, stream_extra):
        stream = {
            "width": 64, "height": 32, "r_frame_rate": "30/1",
            "avg_frame_rate": "30/1", "duration": "3.0",
            "nb_frames": "90", "codec_name": "h264", "pix_fmt": "yuv420p",
        }
        stream.update(stream_extra)
        payload = {"streams": [stream], "format": {"duration": "3.0"}}
        monkeypatch.setattr("detector.utils.ffmpeg._run",
                            lambda cmd: self._fake_proc(payload))
        return probe_video("x.mp4")

    def test_rotation_90_swaps_display_size(self, monkeypatch):
        info = self._probe(monkeypatch, {
            "side_data_list": [{"side_data_type": "Display Matrix", "rotation": 90}]})
        assert info.rotation == 90
        assert (info.width, info.height) == (32, 64)

    def test_negative_rotation_normalized(self, monkeypatch):
        info = self._probe(monkeypatch, {
            "side_data_list": [{"side_data_type": "Display Matrix", "rotation": -90}]})
        assert info.rotation == 270
        assert (info.width, info.height) == (32, 64)

    def test_rotation_180_keeps_size(self, monkeypatch):
        info = self._probe(monkeypatch, {"side_data_list": [{"rotation": 180}]})
        assert info.rotation == 180
        assert (info.width, info.height) == (64, 32)

    def test_legacy_rotate_tag(self, monkeypatch):
        info = self._probe(monkeypatch, {"tags": {"rotate": "90"}})
        assert info.rotation == 90
        assert (info.width, info.height) == (32, 64)

    def test_read_frame_reshapes_to_display_size(self, monkeypatch):
        # 解码缓冲按显示方向 (32x64) 排列，reshape 不应报错且形状正确
        w, h = 32, 64
        raw = bytes(w * h * 3)
        monkeypatch.setattr("detector.utils.ffmpeg._run",
                            lambda cmd: self._fake_proc({}, raw=raw))
        frame = read_frame("x.mp4", 0.0, w, h)
        assert frame is not None
        assert frame.shape == (h, w, 3)

    def test_decode_and_probe_use_same_video_stream(self, monkeypatch):
        # 解码与探测均选择 v:0，避免多视频流文件方向 / 内容不一致
        seen = []
        raw = bytes(2 * 2 * 3)
        monkeypatch.setattr(
            "detector.utils.ffmpeg._run",
            lambda cmd: (seen.append(cmd), self._fake_proc({}, raw=raw))[1],
        )
        read_frame("x.mp4", 0.0, 2, 2)
        read_frame_range("x.mp4", 0.0, 0.1, 2, 2)
        for cmd in seen:
            assert "-map" in cmd
            assert cmd[cmd.index("-map") + 1] == "0:v:0"


class TestRotationIntegration:
    """真实旋转元数据视频：探测尺寸、解码帧方向一致（需要 FFmpeg）。"""

    @pytest.mark.skipif(__import__("shutil").which("ffmpeg") is None,
                        reason="需要 FFmpeg")
    def test_rotated_video_end_to_end(self, tmp_path):
        base = str(tmp_path / "base.mp4")
        rot = str(tmp_path / "rot90.mp4")
        subprocess.run([
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "testsrc2=size=64x32:rate=10:duration=1",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", base,
        ], check=True)
        # -display_rotation 为输入选项：读取时写入显示矩阵并流复制到输出
        subprocess.run([
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-display_rotation", "90", "-i", base, "-c", "copy", rot,
        ], check=True)

        info = probe_video(rot)
        assert info.has_video is True
        assert info.rotation == 90
        assert (info.width, info.height) == (32, 64)

        frame = read_frame(rot, 0.2, info.width, info.height)
        assert frame is not None and frame.shape == (64, 32, 3)

        base_info = probe_video(base)
        base_frame = read_frame(base, 0.2, base_info.width, base_info.height)
        # 显示方向应与原帧旋转 90° 后一致（不同 FFmpeg 版本旋转符号可能相反）
        assert (np.array_equal(np.rot90(base_frame, 1), frame)
                or np.array_equal(np.rot90(base_frame, 3), frame))
