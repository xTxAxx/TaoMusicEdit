import io
from array import array
from types import SimpleNamespace

import pytest

from webui import app as webui_app


def test_waveform_preserves_quiet_peaks(monkeypatch):
    samples = array("f", [-1e-7, 2e-7] + [0.0] * 8)
    process = SimpleNamespace(stdout=io.BytesIO(samples.tobytes()), wait=lambda: 0)
    monkeypatch.setattr(webui_app, "find_ffmpeg", lambda: "ffmpeg")
    monkeypatch.setattr(webui_app.subprocess, "Popen", lambda *args, **kwargs: process)

    peaks = webui_app._waveform_peaks("quiet.mp4", 0, 0.015, 3)

    assert peaks[0] == pytest.approx([-1e-7, 2e-7])
    assert peaks[1:] == [[0.0, 0.0], [0.0, 0.0]]
