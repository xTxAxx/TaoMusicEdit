# -*- coding: utf-8 -*-
"""FFmpeg 封装模块单元测试（不依赖真实 ffmpeg 命令）。"""

import sys
import threading
import time

import pytest

from trimmer.core.ffmpeg import FFmpegRunner, detect_gpu_encoder, detect_gpu_vendor

_AVAILABLE = {
    "libx264", "aac",
    "h264_nvenc", "hevc_nvenc",
    "h264_qsv", "hevc_qsv",
    "h264_amf", "hevc_amf",
}


class TestDetectGpuEncoder:
    def test_no_vendor_uses_priority(self):
        assert detect_gpu_encoder("h264", _AVAILABLE) == "h264_nvenc"

    def test_amd_prefers_amf(self):
        assert detect_gpu_encoder("h264", _AVAILABLE, vendor="amd") == "h264_amf"

    def test_amd_hevc_prefers_amf(self):
        assert detect_gpu_encoder("hevc", _AVAILABLE, vendor="amd") == "hevc_amf"

    def test_nvidia_prefers_nvenc(self):
        assert detect_gpu_encoder("h264", _AVAILABLE, vendor="nvidia") == "h264_nvenc"

    def test_intel_prefers_qsv(self):
        assert detect_gpu_encoder("h264", _AVAILABLE, vendor="intel") == "h264_qsv"

    def test_vendor_encoder_absent_falls_back(self):
        # AMD 的 amf 编码器不存在时，回退到通用优先级
        available = {n for n in _AVAILABLE if "amf" not in n}
        assert detect_gpu_encoder("h264", available, vendor="amd") == "h264_nvenc"

    def test_exclude_skips_failed(self):
        # AMD 用户首选 amf 失败被排除后，尝试 amf 优先序中的下一个候选 nvenc
        assert detect_gpu_encoder("h264", _AVAILABLE, vendor="amd",
                                  exclude={"h264_amf"}) == "h264_nvenc"
        # 排除全部硬件编码器后返回 None
        assert detect_gpu_encoder(
            "h264", _AVAILABLE,
            exclude={"h264_nvenc", "h264_qsv", "h264_amf", "h264_videotoolbox", "h264_mf"},
        ) is None

    def test_no_available_returns_none(self):
        assert detect_gpu_encoder("h264", set()) is None

    def test_unknown_family_returns_none(self):
        assert detect_gpu_encoder("av1", _AVAILABLE) is None


class TestDetectGpuVendor:
    def test_returns_valid_value(self):
        # 返回值必须是合法厂商或 None（未知），不应抛异常
        assert detect_gpu_vendor() in ("nvidia", "amd", "intel", None)


class TestRunnerCancellation:
    """取消 / 回调异常时仍须终止并回收子进程（TM-03）。"""

    def _runner(self):
        # 用当前 Python 解释器冒充 ffmpeg，运行一段「无输出」的子进程
        return FFmpegRunner(ffmpeg=sys.executable)

    def test_cancel_while_no_progress_output(self):
        cancel = threading.Event()
        threading.Timer(0.3, cancel.set).start()
        started = time.monotonic()
        with pytest.raises(KeyboardInterrupt):
            self._runner().run(
                ["-c", "import time; time.sleep(30)"],
                total_duration=10.0,
                cancel_event=cancel,
            )
        assert time.monotonic() - started < 5.0

    def test_progress_callback_exception_reaps_process(self):
        started = time.monotonic()

        def _boom(pct, sec):
            raise RuntimeError("回调异常")

        with pytest.raises(RuntimeError):
            self._runner().run(
                ["-c", "import time; print('out_time_us=1000000', flush=True); time.sleep(30)"],
                total_duration=10.0,
                progress_cb=_boom,
            )
        assert time.monotonic() - started < 5.0
