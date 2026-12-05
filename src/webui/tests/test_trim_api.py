# -*- coding: utf-8 -*-
"""Web UI /api/trim 终点参数（区间裁剪）单元测试。

覆盖设计文档 §5.4 的 webui 测试项：
- /api/trim 终点参数校验（方式冲突 / end ≤ start / 超范围 → 400）
- 终点留空等价性（end 缺省 = 原有保留到片尾行为）
- 批量 Trim 不使用终点（显式忽略 end_* 参数）
"""

import os
import sys
from urllib.parse import quote

import pytest

_BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # src/webui
_SRC = os.path.dirname(_BASE)  # src
for _p in (_SRC, _BASE, os.path.join(_BASE, "_vendor")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from webui import app as webui_app  # noqa: E402
from trimmer.core.probe import AudioStream, MediaInfo, VideoStream  # noqa: E402


def _media(duration=100.0, fps=30.0, nb_frames=3000):
    video = VideoStream(codec="h264", fps=fps,
                        bit_rate=1000, pix_fmt="yuv420p")
    audio = AudioStream(codec="aac", sample_rate=48000, channels=2, bit_rate=128)
    return MediaInfo(path="x", duration=duration,
                     video=video, audio=audio, nb_frames=nb_frames)


@pytest.fixture()
def client(monkeypatch):
    # 阻止真实创建后台任务与真实媒体探测
    monkeypatch.setattr(webui_app.manager, "create", lambda *a, **k: "job-test")
    monkeypatch.setattr(webui_app, "trimmer_probe", lambda p: _media())
    webui_app.app.config["TESTING"] = True
    with webui_app.app.test_client() as c:
        yield c


def _video(tmp_path):
    video = tmp_path / "in.mp4"
    video.write_bytes(b"x")
    return str(video)


class TestParseEndPoint:
    """_parse_end_point 矩阵测试。"""

    def test_no_end_variants(self):
        # null / 缺省 / "none" + 空值 → 均为无终点
        assert webui_app._parse_end_point({}) == (None, None)
        assert webui_app._parse_end_point({"end_mode": None, "end_value": None}) == (None, None)
        assert webui_app._parse_end_point({"end_mode": "none", "end_value": ""}) == (None, None)

    def test_frame(self):
        assert webui_app._parse_end_point(
            {"end_mode": "frame", "end_value": "108000"}) == (108000, None)

    def test_timestamp(self):
        assert webui_app._parse_end_point(
            {"end_mode": "timestamp", "end_value": "3600.5"}) == (None, 3600.5)

    def test_mode_without_value(self):
        with pytest.raises(ValueError):
            webui_app._parse_end_point({"end_mode": "frame", "end_value": ""})

    def test_value_without_mode(self):
        with pytest.raises(ValueError):
            webui_app._parse_end_point({"end_mode": "none", "end_value": "100"})

    def test_bad_number(self):
        with pytest.raises(ValueError):
            webui_app._parse_end_point({"end_mode": "timestamp", "end_value": "abc"})

    def test_bad_mode(self):
        with pytest.raises(ValueError):
            webui_app._parse_end_point({"end_mode": "bogus", "end_value": "1"})


class TestBuildTrimmerConfig:
    """build_trimmer_config 终点参数传递。"""

    def _params(self, **kw):
        base = {"start_mode": "frame", "start_value": "735",
                "suffix": "_trim", "output_mode": "full"}
        base.update(kw)
        return base

    def test_no_end_equivalence(self):
        # 终点留空 = 现状行为：end 字段均为 None
        cfg = webui_app.build_trimmer_config("x.mp4", self._params(), "out")
        assert cfg.end_timestamp is None and cfg.end_frame is None
        assert cfg.frame == 735 and cfg.timestamp is None

    def test_end_timestamp(self):
        cfg = webui_app.build_trimmer_config(
            "x.mp4", self._params(end_mode="timestamp", end_value="3600"), "out")
        assert cfg.end_timestamp == 3600.0 and cfg.end_frame is None

    def test_end_frame(self):
        cfg = webui_app.build_trimmer_config(
            "x.mp4", self._params(end_mode="frame", end_value="108000"), "out")
        assert cfg.end_frame == 108000 and cfg.end_timestamp is None

    def test_end_independent_of_start_mode(self):
        # 起点=时间戳 × 终点=帧序号自由组合
        cfg = webui_app.build_trimmer_config(
            "x.mp4", self._params(start_mode="timestamp", start_value="24.9",
                                  end_mode="frame", end_value="108000"), "out")
        assert cfg.timestamp == 24.9 and cfg.frame is None
        assert cfg.end_frame == 108000 and cfg.end_timestamp is None


class TestApiTrimValidation:
    """/api/trim 终点参数同步校验（400 路径）。"""

    def _post(self, client, path, params):
        return client.post("/api/trim", json={
            "path": path, "output_dir": "out", "params": params})

    def test_end_before_start_400(self, client, tmp_path):
        r = self._post(client, _video(tmp_path), {
            "start_mode": "timestamp", "start_value": "50",
            "end_mode": "timestamp", "end_value": "50"})
        assert r.status_code == 400
        assert "终点" in r.get_json()["message"]
        # end < start 同样报错
        r = self._post(client, _video(tmp_path), {
            "start_mode": "timestamp", "start_value": "50",
            "end_mode": "timestamp", "end_value": "10"})
        assert r.status_code == 400

    def test_end_exceeds_range_400(self, client, tmp_path):
        r = self._post(client, _video(tmp_path), {
            "start_mode": "timestamp", "start_value": "10",
            "end_mode": "timestamp", "end_value": "999"})
        assert r.status_code == 400
        # 帧序号超范围
        r = self._post(client, _video(tmp_path), {
            "start_mode": "frame", "start_value": "30",
            "end_mode": "frame", "end_value": "100000"})
        assert r.status_code == 400

    def test_mode_value_mismatch_400(self, client, tmp_path):
        # 方式为「无」但填了终点值
        r = self._post(client, _video(tmp_path), {
            "start_mode": "timestamp", "start_value": "10",
            "end_mode": "none", "end_value": "88"})
        assert r.status_code == 400
        # 选了方式但未填值
        r = self._post(client, _video(tmp_path), {
            "start_mode": "timestamp", "start_value": "10",
            "end_mode": "frame", "end_value": ""})
        assert r.status_code == 400

    def test_valid_end_accepted_200(self, client, tmp_path):
        r = self._post(client, _video(tmp_path), {
            "start_mode": "timestamp", "start_value": "10",
            "end_mode": "timestamp", "end_value": "60"})
        assert r.status_code == 200
        assert r.get_json()["ok"] is True

    def test_no_end_equivalence_200(self, client, tmp_path):
        # 终点留空：请求行为与原有版本一致（不返回 400，正常创建任务）
        r = self._post(client, _video(tmp_path), {
            "start_mode": "frame", "start_value": "735"})
        assert r.status_code == 200
        assert r.get_json()["ok"] is True

    def test_mixed_modes_order_200(self, client, tmp_path):
        # 起点=帧序号（735 → 24.467s）、终点=时间戳 60s：换算后 end > start
        r = self._post(client, _video(tmp_path), {
            "start_mode": "frame", "start_value": "735",
            "end_mode": "timestamp", "end_value": "60"})
        assert r.status_code == 200

    def test_start_errors_deferred_to_job(self, client, tmp_path):
        # 起点参数错误不在此处拦截：维持现状交由后台任务通过 SSE 报错
        r = self._post(client, _video(tmp_path), {
            "start_mode": "frame", "start_value": "",
            "end_mode": "timestamp", "end_value": "60"})
        assert r.status_code == 200


class TestStartOffset:
    @pytest.mark.parametrize(("offset", "frame"), [("", 761), (0, 761), ("+10", 771), (-10, 751)])
    def test_frame_offset(self, offset, frame):
        config = webui_app.build_trimmer_config("x.mp4", {
            "start_mode": "frame", "start_value": 761, "start_offset": offset,
        }, "out")
        assert config.frame == frame and config.timestamp is None

    @pytest.mark.parametrize("offset", [-10, 10])
    def test_seconds_offset_uses_media_fps(self, monkeypatch, offset):
        fps = 30000 / 1001
        monkeypatch.setattr(webui_app, "trimmer_probe", lambda path: _media(fps=fps))
        config = webui_app.build_trimmer_config("x.mp4", {
            "start_mode": "timestamp", "start_value": 760 / fps, "start_offset": offset,
        }, "out")
        assert config.frame is None
        assert config.timestamp == pytest.approx((760 + offset) / fps)

    @pytest.mark.parametrize(("seconds", "offset"), [(0, 0), (10 / 30, -10)])
    def test_seconds_at_first_frame(self, client, tmp_path, seconds, offset):
        path = _video(tmp_path)
        params = {"start_mode": "timestamp", "start_value": seconds,
                  "start_offset": offset, "end_mode": "frame", "end_value": 2}
        config = webui_app.build_trimmer_config(path, params, "out")
        assert config.frame == 1 and config.timestamp is None
        assert client.post("/api/trim", json={"path": path, "params": params}).status_code == 200

    @pytest.mark.parametrize("offset", ["1.5", "NaN", -761, 2240])
    def test_invalid_offset_without_end(self, client, tmp_path, offset):
        response = client.post("/api/trim", json={"path": _video(tmp_path), "params": {
            "start_mode": "frame", "start_value": 761, "start_offset": offset,
        }})
        assert response.status_code == 400
        assert "起点偏移" in response.json["message"]

    def test_compares_end_to_offset_start_across_modes(self, client, tmp_path):
        response = client.post("/api/trim", json={"path": _video(tmp_path), "params": {
            "start_mode": "timestamp", "start_value": 760 / 30, "start_offset": 10,
            "end_mode": "frame", "end_value": 771,
        }})
        assert response.status_code == 400
        assert "终点必须大于起点" in response.json["message"]


class TestDeferredTrimValidation:
    def test_queued_trim_acknowledges_before_probing_media(self, client, monkeypatch, tmp_path):
        from webui.jobs import Job

        workers = []
        probed = []

        def register(kind, name, worker):
            workers.append(worker)
            return "trim-queued"

        def probe(path):
            probed.append(path)
            return _media()

        monkeypatch.setattr(webui_app.manager, "create", register)
        monkeypatch.setattr(webui_app, "trimmer_probe", probe)
        path = _video(tmp_path)
        response = client.post("/api/trim", json={
            "path": path, "defer_media_validation": True,
            "params": {"start_mode": "frame", "start_value": 761, "start_offset": 10,
                       "end_mode": "frame", "end_value": 770},
        })
        assert response.json == {"ok": True, "job_id": "trim-queued"}
        assert probed == []

        with pytest.raises(ValueError, match="终点必须大于起点"):
            workers[0](Job("trim-queued", "trim", "Queued trim"))
        assert probed == [path]

    def test_queued_trim_still_rejects_malformed_offset(self, client):
        response = client.post("/api/trim", json={
            "defer_media_validation": True, "params": {"start_offset": "invalid"},
        })
        assert response.status_code == 400
        assert "起点偏移" in response.json["message"]


class TestBatchTrimOffset:
    @pytest.mark.parametrize("offset", [0, 10, -10])
    def test_each_video_uses_own_detection_with_shared_offset(self, monkeypatch, tmp_path, offset):
        calls = {}

        class _Result:
            output_files = [str(tmp_path / "o.mp4")]
            message = "流复制（未重编码）"

        def fake_run(self, progress_cb=None, confirm_cb=None, cancel_event=None):
            config = self.config
            calls[config.input_path] = (config.frame, config.end_timestamp, config.end_frame)
            webui_app.validate_frame(config.frame, _media())
            return _Result()

        monkeypatch.setattr(webui_app.Trimmer, "run", fake_run)

        class _Event:
            @staticmethod
            def is_set():
                return False

        job = type("Job", (), {"publish": lambda self, *a, **k: None,
                               "cancel_event": _Event(),
                               "file_cancel": set()})()
        items = []
        for frame in (761, 901, 5):
            path = tmp_path / f"{frame}.mp4"
            path.write_bytes(b"x")
            items.append({"path": str(path), "frame": frame})
        result = webui_app.run_batch_trim(job, {
            "files": items,
            "params": {"start_mode": "frame", "start_value": "50", "start_offset": offset,
                       "end_mode": "timestamp", "end_value": "60",
                       "suffix": "_trim"},
            "output_dir": str(tmp_path),
        })
        assert calls == {item["path"]: (item["frame"] + offset, None, None) for item in items}
        assert [entry["ok"] for entry in result["results"]] == [True, True, 5 + offset >= 1]

    def test_batch_api_rejects_fractional_offset(self, client, tmp_path):
        response = client.post("/api/batch/trim", json={
            "files": [{"path": _video(tmp_path), "frame": 761}],
            "params": {"start_offset": "1.5"},
        })
        assert response.status_code == 400
        assert "起点偏移" in response.json["message"]


class TestDetectCacheParams:
    """检测缓存按参数 + 文件版本键控（TM-05）。"""

    @pytest.fixture()
    def cache_db(self, tmp_path, monkeypatch):
        from webui import settings as settings_mod

        monkeypatch.setattr(settings_mod, "SETTINGS_PATH", str(tmp_path / "settings.json"))
        monkeypatch.setattr(webui_app, "_DETECT_CACHE_DB", str(tmp_path / "cache.db"))
        monkeypatch.setattr(webui_app, "_detect_db", None)
        yield
        conn = webui_app._detect_db
        if conn is not None:
            conn.close()
        monkeypatch.setattr(webui_app, "_detect_db", None)

    def _video(self, tmp_path, name="v.mp4", data=b"abc"):
        p = tmp_path / name
        p.write_bytes(data)
        return str(p)

    def test_params_key_changes_with_detection_params(self):
        base = {"target_color": (247, 241, 15), "color_tolerance": 10.0}
        k1 = webui_app._detect_params_key(base)
        k2 = webui_app._detect_params_key({**base, "target_color": (1, 2, 3)})
        k3 = webui_app._detect_params_key({**base, "color_tolerance": 11.0})
        assert k1 != k2 and k1 != k3
        # 等价的 dict 顺序不影响指纹
        assert k1 == webui_app._detect_params_key(
            {"color_tolerance": 10.0, "target_color": (247, 241, 15)})

    def test_cache_hit_requires_same_params(self, tmp_path, cache_db):
        path = self._video(tmp_path)
        k1 = webui_app._detect_params_key({"target_color": (247, 241, 15)})
        k2 = webui_app._detect_params_key({"target_color": (1, 2, 3)})
        webui_app.store_detect_result({"detected": True, "frame": 42}, path, k1)
        hit = webui_app.get_cached_detect_result(path, k1)
        assert hit is not None and hit["frame"] == 42
        assert hit["file_mtime"] is not None and hit["file_size"] is not None
        assert webui_app.get_cached_detect_result(path, k2) is None

    def test_file_version_change_invalidates(self, tmp_path, cache_db):
        path = self._video(tmp_path, data=b"abc")
        key = webui_app._detect_params_key({})
        webui_app.store_detect_result({"detected": True, "frame": 1}, path, key)
        assert webui_app.get_cached_detect_result(path, key) is not None
        with open(path, "ab") as f:
            f.write(b"changed")
        assert webui_app.get_cached_detect_result(path, key) is None

    def test_store_skips_when_file_changed_during_detection(self, tmp_path, cache_db):
        path = self._video(tmp_path)
        import os
        st = os.stat(path)
        key = webui_app._detect_params_key({})
        # 检测期间文件已变化（expected 与实际不一致）：不写入
        webui_app.store_detect_result(
            {"detected": True, "frame": 1}, path, key,
            expected_stat=(st.st_mtime + 1.0, st.st_size),
        )
        assert webui_app.get_cached_detect_result(path, key) is None

    def test_list_filters_by_params(self, tmp_path, cache_db):
        p1 = self._video(tmp_path, "a.mp4")
        p2 = self._video(tmp_path, "b.mp4")
        k1 = webui_app._detect_params_key({"target_color": (247, 241, 15)})
        k2 = webui_app._detect_params_key({"target_color": (1, 2, 3)})
        webui_app.store_detect_result({"detected": True, "frame": 1}, p1, k1)
        webui_app.store_detect_result({"detected": True, "frame": 2}, p2, k2)
        entries = webui_app.list_valid_detect_cache(k1)
        assert p1 in entries and p2 not in entries

    def test_skip_cached_requires_same_params(self, tmp_path, cache_db, monkeypatch):
        # 更换目标色后勾选「跳过已缓存」必须重新检测
        import threading

        class _Job:
            cancel_event = threading.Event()
            file_cancel: set = set()

            def publish(self, *a, **k):
                pass

        calls = []

        def _fake_detect(path, overrides, progress_cb=None):
            calls.append(overrides)
            return {"detected": True, "frame": 1, "timestamp": 0.1,
                    "points": [], "path": path}

        monkeypatch.setattr(webui_app, "_detect_one", _fake_detect)
        path = self._video(tmp_path)
        params_a = {"target_color": "#F7F10F", "points": "20,20"}
        params_b = {"target_color": "#010203", "points": "20,20"}

        # 先以参数 A 建立缓存
        webui_app.run_batch_detect(_Job(), {"files": [path], "params": params_a,
                                            "skip_cached": False})
        assert len(calls) == 1
        # 参数 A：命中缓存，不重新检测
        webui_app.run_batch_detect(_Job(), {"files": [path], "params": params_a,
                                            "skip_cached": True})
        assert len(calls) == 1
        # 参数 B：缓存未命中，必须重新检测
        result = webui_app.run_batch_detect(_Job(), {"files": [path], "params": params_b,
                                                     "skip_cached": True})
        assert len(calls) == 2
        assert result["results"][0]["detected"] is True


class TestLoopbackOnly:
    """非回环监听被拒绝（TM-06）。"""

    def test_loopback_hosts(self):
        for h in ("127.0.0.1", "127.1.2.3", "::1", "localhost", "LOCALHOST"):
            assert webui_app._is_loopback_host(h) is True

    def test_non_loopback_hosts_rejected(self):
        for h in ("0.0.0.0", "192.168.1.10", "8.8.8.8", "example.com", ""):
            assert webui_app._is_loopback_host(h) is False

    def test_parse_args_rejects_non_loopback(self):
        with pytest.raises(SystemExit):
            webui_app._parse_args(["--host", "0.0.0.0"])
        args = webui_app._parse_args(["--host", "127.0.0.1", "--port", "29620"])
        assert args.port == 29620


class TestSettingsPersistence:
    """设置局部更新不覆盖其他分组（TM-07）。"""

    @pytest.fixture()
    def settings_path(self, tmp_path, monkeypatch):
        from webui import settings as settings_mod

        path = tmp_path / "settings.json"
        monkeypatch.setattr(settings_mod, "SETTINGS_PATH", str(path))
        return path

    def test_partial_save_preserves_other_groups(self, settings_path):
        from webui import settings as settings_mod

        settings_mod.update({"detect_cache": {"enabled": False, "limit": 5}})
        # 普通参数自动保存（不带 detect_cache）不应把缓存配置重置为默认
        settings_mod.save({"detector": {"target_color": "#112233"}, "batch": {"workers": 3}})
        saved = settings_mod.load()
        assert saved["detect_cache"]["enabled"] is False
        assert saved["detect_cache"]["limit"] == 5
        assert saved["detector"]["target_color"] == "#112233"
        assert saved["batch"]["workers"] == 3

    @pytest.mark.parametrize("offset", [10, -10])
    def test_prime_start_offset_is_saved_globally(self, client, settings_path, offset):
        from webui import settings as settings_mod

        assert client.get("/api/settings").json["settings"]["trimmer"]["start_offset"] == 0
        response = client.post("/api/settings", json={"trimmer": {
            "start_offset": offset, "start_mode": "frame", "start_value": 761,
        }})
        assert response.status_code == 200
        settings_mod.update({"trimmer": {"start_offset": "1.5", "suffix": "_out"}})

        saved = client.get("/api/settings").json["settings"]["trimmer"]
        assert saved["start_offset"] == offset
        assert saved["suffix"] == "_out"
        assert "start_mode" not in saved and "start_value" not in saved
        assert settings_mod.reset()["trimmer"]["start_offset"] == 0

    def test_concurrent_updates_do_not_lose_groups(self, settings_path):
        import threading
        from webui import settings as settings_mod

        def _cache():
            for _ in range(20):
                settings_mod.update({"detect_cache": {"enabled": False}})

        def _detector():
            for i in range(20):
                settings_mod.update({"detector": {"color_tolerance": str(i)}})

        threads = [threading.Thread(target=_cache), threading.Thread(target=_detector)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)
        saved = settings_mod.load()
        assert saved["detect_cache"]["enabled"] is False
        assert saved["detector"]["color_tolerance"] == "19"

    def test_timeline_auto_zoom_persists_and_rejects_invalid_values(self, client, settings_path):
        from webui import settings as settings_mod

        def factor():
            return client.get("/api/settings").json["settings"]["timeline"]["auto_zoom"]

        assert factor() == 0
        response = client.post("/api/settings", json={"timeline": {"auto_zoom": 12.5}})
        assert response.status_code == 200
        for invalid in (-1, "NaN", "Infinity", True):
            settings_mod.update({"timeline": {"auto_zoom": invalid}})
        assert factor() == 12.5

        settings_mod.update({"batch": {"workers": 3}})
        assert factor() == 12.5
        assert settings_mod.reset()["timeline"]["auto_zoom"] == 0

    def test_atomic_write_leaves_no_temp_files(self, settings_path):
        from webui import settings as settings_mod

        settings_mod.update({"batch": {"workers": 2}})
        leftovers = [p.name for p in settings_path.parent.glob(".settings_*.tmp")]
        assert leftovers == []


class TestWritableCheck:
    """目录可写性检查不得删除已有同名文件（TM-13）。"""

    def test_existing_probe_named_file_untouched(self, tmp_path):
        legacy = tmp_path / f".webui_write_test_{os.getpid()}"
        legacy.write_bytes(b"keep-me")
        ok, msg = webui_app._writable(str(tmp_path))
        assert ok is True, msg
        assert legacy.read_bytes() == b"keep-me"

    def test_concurrent_checks_leave_no_probe_files(self, tmp_path):
        import threading

        results = []
        threads = [
            threading.Thread(target=lambda: results.append(webui_app._writable(str(tmp_path))[0]))
            for _ in range(20)
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)
        assert all(results)
        leftovers = [p.name for p in tmp_path.iterdir() if p.name.startswith(".webui_write_test_")]
        assert leftovers == []

    def test_missing_dir(self, tmp_path):
        ok, msg = webui_app._writable(str(tmp_path / "nope"))
        assert ok is False and "不存在" in msg


class TestMediaRange:
    """/media 的 Range 语义（TM-12）。"""

    def _file(self, tmp_path, data=b"0123456789"):
        p = tmp_path / "m.mp4"
        p.write_bytes(data)
        return str(p)

    def _get(self, client, path, range_header=None, method="GET"):
        headers = {"Range": range_header} if range_header else {}
        return client.open("/media?path=" + quote(path), method=method, headers=headers)

    def test_full_content(self, client, tmp_path):
        r = self._get(client, self._file(tmp_path))
        assert r.status_code == 200
        assert r.data == b"0123456789"
        assert r.headers["Accept-Ranges"].lower() == "bytes"

    def test_closed_range(self, client, tmp_path):
        r = self._get(client, self._file(tmp_path), "bytes=0-3")
        assert r.status_code == 206
        assert r.data == b"0123"
        assert r.headers["Content-Range"] == "bytes 0-3/10"

    def test_open_ended_range(self, client, tmp_path):
        r = self._get(client, self._file(tmp_path), "bytes=7-")
        assert r.status_code == 206
        assert r.data == b"789"
        assert r.headers["Content-Range"] == "bytes 7-9/10"

    def test_suffix_range(self, client, tmp_path):
        # bytes=-3 表示最后 3 字节，而非前 4 字节
        r = self._get(client, self._file(tmp_path), "bytes=-3")
        assert r.status_code == 206
        assert r.data == b"789"
        assert r.headers["Content-Range"] == "bytes 7-9/10"

    def test_out_of_range(self, client, tmp_path):
        r = self._get(client, self._file(tmp_path), "bytes=100-")
        assert r.status_code == 416
        assert r.headers["Content-Range"] == "bytes */10"

    def test_head(self, client, tmp_path):
        r = self._get(client, self._file(tmp_path), method="HEAD")
        assert r.status_code == 200
        assert r.headers["Content-Length"] == "10"
        assert r.headers["Accept-Ranges"].lower() == "bytes"
        assert r.data == b""


class TestNumericParsing:
    """裁剪数值解析拒绝小数帧与 NaN/Infinity（TM-14）。"""

    def test_frame_must_be_integer(self):
        with pytest.raises(ValueError):
            webui_app._parse_start_value({"start_mode": "frame", "start_value": "1.9"})
        with pytest.raises(ValueError):
            webui_app._parse_end_point({"end_mode": "frame", "end_value": "1.9"})

    def test_non_finite_rejected(self):
        for bad in ("Infinity", "-Infinity", "NaN", "1e400"):
            with pytest.raises(ValueError):
                webui_app._parse_start_value({"start_mode": "timestamp", "start_value": bad})
            with pytest.raises(ValueError):
                webui_app._parse_end_point({"end_mode": "timestamp", "end_value": bad})
            with pytest.raises(ValueError):
                webui_app._parse_start_value({"start_mode": "frame", "start_value": bad})

    def test_valid_values(self):
        assert webui_app._parse_start_value(
            {"start_mode": "frame", "start_value": "735"}) == (735, None)
        assert webui_app._parse_start_value(
            {"start_mode": "timestamp", "start_value": "24.9"}) == (None, 24.9)
        assert webui_app._parse_end_point(
            {"end_mode": "frame", "end_value": "108000"}) == (108000, None)

    def test_build_config_override_rejects_fractional_frame(self):
        with pytest.raises(ValueError):
            webui_app.build_trimmer_config(
                "x.mp4", {"suffix": "_trim"}, "out", start_override={"frame": 1.9})
        with pytest.raises(ValueError):
            webui_app.build_trimmer_config(
                "x.mp4", {"suffix": "_trim"}, "out",
                start_override={"timestamp": float("nan")})

    def test_api_trim_returns_400_not_500_for_bad_end(self, client, tmp_path):
        for params in (
            {"start_mode": "timestamp", "start_value": "10",
             "end_mode": "timestamp", "end_value": "NaN"},
            {"start_mode": "timestamp", "start_value": "10",
             "end_mode": "frame", "end_value": "1.9"},
        ):
            r = client.post("/api/trim", json={
                "path": _video(tmp_path), "output_dir": "out", "params": params})
            assert r.status_code == 400


class TestBatchTrimCancel:
    """单文件取消不影响同批其他文件（TM-03）。"""

    def test_cancelled_file_does_not_stop_others(self, monkeypatch, tmp_path):
        import threading

        calls = []

        class _Result:
            output_files = [str(tmp_path / "o.mp4")]
            message = "流复制（未重编码）"

        def fake_build(path, params, output_dir, start_override=None):
            return object()

        def fake_run(self, progress_cb=None, confirm_cb=None, cancel_event=None):
            calls.append(1)
            return _Result()

        class _Job:
            def __init__(self):
                self.cancel_event = threading.Event()
                self.file_cancel = {1}

            def publish(self, *a, **k):
                pass

        monkeypatch.setattr(webui_app, "build_trimmer_config", fake_build)
        monkeypatch.setattr(webui_app.Trimmer, "run", fake_run)
        monkeypatch.setattr(webui_app, "_parallel_workers", lambda: 1)

        v1 = str(tmp_path / "a.mp4")
        v2 = str(tmp_path / "b.mp4")
        for p in (v1, v2):
            with open(p, "wb") as f:
                f.write(b"x")
        result = webui_app.run_batch_trim(_Job(), {
            "files": [{"path": v1, "frame": 10}, {"path": v2, "frame": 20}],
            "params": {"suffix": "_trim"},
            "output_dir": str(tmp_path),
        })
        assert result["results"][0]["cancelled"] is True
        assert result["results"][1]["ok"] is True
        assert len(calls) == 1  # 仅第二个文件真正执行了裁剪


class TestJobEventReplay:
    """任务事件回放缓冲：轮询端带游标增量拉取，与 SSE 同粒度。"""

    @staticmethod
    def _job():
        from webui.jobs import Job
        return Job("job-replay", "detect", "颜色检测")

    def test_publish_keeps_seq_and_latest_progress(self):
        job = self._job()
        job.publish("started", {})
        job.publish("progress", {"stage": "coarse", "progress": 0.1, "message": "a"})
        job.publish("progress", {"stage": "coarse", "progress": 0.2, "message": "b"})
        job.publish("progress", {"stage": "fine", "progress": 0.6, "message": "c"})
        assert [i["seq"] for i in job.recent] == [1, 2, 3, 4]
        assert job.last_progress == {"stage": "fine", "progress": 0.6, "message": "c"}

    def test_events_since_returns_delta(self):
        job = self._job()
        for i in range(5):
            job.publish("progress", {"progress": i / 10})
        assert [i["seq"] for i in job.events_since(0)] == [1, 2, 3, 4, 5]
        assert [i["seq"] for i in job.events_since(3)] == [4, 5]
        assert job.events_since(99) == []

    def test_recent_buffer_bounded(self):
        job = self._job()
        for i in range(2500):  # 超过 maxlen=2000：最早的被挤出
            job.publish("progress", {"progress": i / 2500})
        assert len(job.recent) == 2000
        assert job.recent[0]["seq"] == 501
        assert job._ev_seq == 2500
        # 游标早于被挤出的区间：只返回现存部分（前端按 seq 前进，不受影响）
        assert job.events_since(0)[0]["seq"] == 501

    def test_job_status_replay_api(self, client, monkeypatch):
        job = self._job()
        job.publish("progress", {"stage": "coarse", "progress": 0.1, "message": "a"})
        job.publish("progress", {"stage": "fine", "progress": 0.5, "message": "b"})
        monkeypatch.setitem(webui_app.manager._jobs, "job-replay", job)
        d = client.get("/api/jobs/job-replay?since=1").get_json()
        assert d["ok"] and d["status"] == "running"
        assert [e["seq"] for e in d["events"]] == [2]
        assert d["events"][0]["data"]["stage"] == "fine"
        # 不带 since 不附事件（SSE 断线兜底等旧调用方不受影响）
        assert "events" not in client.get("/api/jobs/job-replay").get_json()


class TestJobEventBuffer:
    """事件发布不阻塞、并发序号唯一（TM-11）。"""

    def test_publish_never_blocks_without_consumer(self):
        import time
        from webui.jobs import Job

        job = Job("j", "detect", "颜色检测")
        started = time.monotonic()
        for i in range(2500):
            job.publish("progress", {"progress": i / 2500})
        assert time.monotonic() - started < 5.0
        assert job.current_seq() == 2500
        assert len(job.recent) == 2000

    def test_concurrent_publish_unique_monotonic_seq(self):
        import threading
        from webui.jobs import Job

        job = Job("j", "batch_detect", "批量检测")
        n_threads, per_thread = 4, 200

        def _work():
            for i in range(per_thread):
                job.publish("progress", {"i": i})

        threads = [threading.Thread(target=_work) for _ in range(n_threads)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)
        seqs = [item["seq"] for item in job.recent]
        assert len(seqs) == n_threads * per_thread
        assert sorted(seqs) == list(range(1, n_threads * per_thread + 1))


class TestJobRetention:
    """终态任务按上限回收，运行中任务始终保留（TM-11）。"""

    def test_prune_keeps_running_jobs(self):
        from webui.jobs import Job, JobManager

        m = JobManager()
        running = Job("running", "detect", "运行中")
        m._jobs["running"] = running
        for i in range(m.MAX_FINISHED_JOBS + 20):
            j = Job(f"j{i}", "detect", "x")
            m._jobs[j.id] = j
            m._finished.append(j.id)
        m._prune_finished_locked()
        assert "running" in m._jobs
        assert len(m._jobs) == m.MAX_FINISHED_JOBS + 1

    def test_run_registers_finished_job(self):
        from webui.jobs import Job, JobManager

        m = JobManager()
        job = Job("j1", "detect", "x")
        m._jobs["j1"] = job
        m._run(job, lambda _job: {"ok": True})
        assert job.status == "done"
        assert list(m._finished) == ["j1"]
