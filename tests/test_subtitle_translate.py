"""第一阶段（L2）外语字幕直译测试：WebVTT 解析/拼装、三层提取、分块翻译与路由契约。"""
from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from peach import routes_subtitles, subtitle_translate as mod
from peach.ai_inference import InferenceError, InferenceResult


SAMPLE_VTT = """WEBVTT

00:00:01.000 --> 00:00:03.500
Hello world!

00:00:04.000 --> 00:00:06.200
Line one
Line two
"""


class _State:
    def __init__(self, database):
        self.database = database


class FakeDatabase:
    def __init__(self, path: Path):
        self.path = path
        conn = sqlite3.connect(self.path)
        try:
            conn.execute(
                "CREATE TABLE asset (id INTEGER PRIMARY KEY, name TEXT, path TEXT, code TEXT, "
                "series TEXT, catalog_title TEXT, original_title TEXT, medium TEXT, disposal TEXT)"
            )
            conn.execute(
                "CREATE TABLE asset_tag (asset_id INTEGER, tag TEXT, confidence REAL, source TEXT, "
                "PRIMARY KEY (asset_id, tag, source))"
            )
            conn.execute(
                "INSERT INTO asset VALUES (1, 'Shishunki no Obenkyou - 01.mkv', "
                "'X:\\\\Anime\\\\Shishunki no Obenkyou - 01.mkv', NULL, 'Shishunki no Obenkyou', NULL, '思春期のお勉強', 'video', NULL)"
            )
            conn.execute("INSERT INTO asset_tag VALUES (1, '无中字', 0.8, 'scan:subtitle')")
            conn.commit()
        finally:
            conn.close()

    def read_connection(self):
        return _ConnCtx(self.path)

    def write_transaction(self):
        return _ConnCtx(self.path, commit=True)


class _ConnCtx:
    def __init__(self, path: Path, *, commit: bool = False):
        self._path = path
        self._commit = commit
        self._conn = None

    def __enter__(self):
        self._conn = sqlite3.connect(self._path)
        self._conn.row_factory = sqlite3.Row
        return self._conn

    def __exit__(self, exc_type, _exc, _tb):
        if self._conn is not None:
            if self._commit and exc_type is None:
                self._conn.commit()
            self._conn.close()


class SubtitleTranslateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.db = FakeDatabase(self.root / "ledger.db")
        self.state = _State(self.db)

    def tearDown(self):
        self.tmp.cleanup()

    def test_parse_and_build_vtt_preserves_timing_and_fallback(self):
        cues = mod.parse_vtt_cues("WEBVTT\n\nNOTE ignore\n\n1\n00:00:01.000 --> 00:00:02.000\nHi\n\n00:00:03.000 --> 00:00:05.000\nBye\n")
        self.assertEqual(len(cues), 2)
        self.assertEqual(cues[0]["timing"], "00:00:01.000 --> 00:00:02.000")
        out = mod.build_vtt(cues, {0: "你好"})
        self.assertIn("00:00:01.000 --> 00:00:02.000\n你好", out)
        self.assertIn("00:00:03.000 --> 00:00:05.000\nBye", out)

    def test_select_embedded_stream_skips_chinese_and_images_prefers_ja(self):
        streams = [
            {"index": 2, "codec_name": "hdmv_pgs_subtitle", "tags": {"language": "jpn"}},
            {"index": 3, "codec_name": "subrip", "tags": {"language": "chi", "title": "简体中文"}},
            {"index": 4, "codec_name": "subrip", "tags": {"language": "eng"}},
            {"index": 5, "codec_name": "ass", "tags": {"language": "jpn"}},
        ]
        chosen = mod._select_embedded_stream(streams)
        self.assertIsNotNone(chosen)
        self.assertEqual(chosen["index"], 5)

    def test_extract_foreign_vtt_priority_sidecar_then_embedded_then_online(self):
        with mock.patch.object(mod, "_extract_sidecar", return_value=(SAMPLE_VTT, "sidecar", "ep01.en.srt")), \
             mock.patch.object(mod, "_extract_embedded") as embedded, \
             mock.patch.object(mod, "_extract_online_en") as online:
            res = mod.extract_foreign_vtt(self.state, 1)
            self.assertEqual(res[1], "sidecar")
            embedded.assert_not_called()
            online.assert_not_called()

        with mock.patch.object(mod, "_extract_sidecar", return_value=None), \
             mock.patch.object(mod, "_extract_embedded", return_value=(SAMPLE_VTT, "embedded", "eng")), \
             mock.patch.object(mod, "_extract_online_en") as online:
            res = mod.extract_foreign_vtt(self.state, 1)
            self.assertEqual(res[1], "embedded")
            online.assert_not_called()

        with mock.patch.object(mod, "_extract_sidecar", return_value=None), \
             mock.patch.object(mod, "_extract_embedded", return_value=None), \
             mock.patch.object(mod, "subtitle_search") as search_mock:
            search_mock.SubtitleSearchError = Exception
            search_mock.search.return_value = {
                "results": [
                    {"id": "id2", "title": "Shishunki no Obenkyou - 02"},
                    {"id": "id1", "title": "Shishunki no Obenkyou - 01"},
                ]
            }
            search_mock.files.return_value = {"files": [{"index": 0}]}
            search_mock.load.return_value = SAMPLE_VTT
            res = mod.extract_foreign_vtt(self.state, 1)
            self.assertEqual(res[1], "online_en")
            self.assertIn("01", res[2])

    def test_translate_batch_splits_on_refusal_and_falls_back(self):
        calls = []

        def fake_request(payload, _image, _schema, *, instructions):
            body = json.loads(payload)
            indices = [row["i"] for row in body["lines"]]
            calls.append(indices)
            if len(indices) > 5:
                raise InferenceError("refused")
            if 0 in indices:
                raise InferenceError("refused")
            return InferenceResult(
                model="test-model",
                data={"lines": [{"i": idx, "t": f"译文{idx}"} for idx in indices]},
            )

        batch = [(i, f"line {i}") for i in range(10)]
        mapped, fb = mod._translate_batch(fake_request, batch, [], "zh-Hans")
        self.assertGreater(len(calls), 1)
        self.assertEqual(fb, 5)
        self.assertEqual(mapped[0], "line 0")
        self.assertEqual(mapped[5], "译文5")

    def test_run_translation_writes_cache_and_updates_tag(self):
        def fake_request(payload, _image, _schema, *, instructions):
            body = json.loads(payload)
            return InferenceResult(
                model="local-qwen",
                data={"lines": [{"i": row["i"], "t": "你好世界"} for row in body["lines"]]},
            )

        fake_cache = self.root / "generated-subtitles" / "asset-1.zh-Hans.vtt"
        with mock.patch.object(mod, "cache_path", return_value=fake_cache), \
             mock.patch.object(mod.web_ai_library, "task_request", return_value=("custom-ollama", fake_request)), \
             mock.patch.object(mod, "extract_foreign_vtt", return_value=(SAMPLE_VTT, "online_en", "ep01.en.srt")):
            mod._run_translation(self.state, 1, target_language="zh-Hans", provider=None, query_hint="")
            # Cache hit returns immediately without starting a thread
            cached_status = mod.start_translation(self.state, 1, target_language="zh-Hans", force=False)

        status = mod.get_status(self.state, 1)
        self.assertEqual(status["status"], "complete")
        self.assertIn("你好世界", status["vtt"])
        self.assertTrue(fake_cache.is_file())
        conn = sqlite3.connect(self.db.path)
        try:
            tags = {r[0] for r in conn.execute("SELECT tag FROM asset_tag WHERE asset_id=1")}
        finally:
            conn.close()
        self.assertEqual(tags, {"中字"})
        self.assertEqual(cached_status["status"], "complete")
        self.assertTrue(cached_status["cached"])

    def test_clean_asr_vtt_filters_hallucinations_and_repeats(self):
        raw = """WEBVTT

00:00:01.000 --> 00:00:02.000
ご視聴ありがとうございました。

00:00:03.000 --> 00:00:04.000
ああ

00:00:04.000 --> 00:00:05.000
ああ

00:00:05.000 --> 00:00:06.000
ああ

00:00:07.000 --> 00:00:09.000
おはよう
"""
        cleaned = mod._clean_asr_vtt(raw)
        cues = mod.parse_vtt_cues(cleaned)
        self.assertEqual([c["text"] for c in cues], ["ああ", "ああ", "おはよう"])

    def test_extract_foreign_vtt_falls_back_to_local_asr(self):
        phases = []
        with mock.patch.object(mod, "_extract_sidecar", return_value=None), \
             mock.patch.object(mod, "_extract_embedded", return_value=None), \
             mock.patch.object(mod, "_extract_online_en", return_value=None), \
             mock.patch.object(mod, "_extract_local_asr", return_value=(SAMPLE_VTT, "local_asr", "ggml-kotoba-whisper-v2.0-q5_0.bin")):
            res = mod.extract_foreign_vtt(self.state, 1, on_phase=phases.append)
        self.assertEqual(res[1], "local_asr")
        self.assertEqual(res[2], "ggml-kotoba-whisper-v2.0-q5_0.bin")

    def test_translate_routes(self):
        app = FastAPI()
        app.state.database = self.db
        app.dependency_overrides[routes_subtitles.require_auth] = lambda: None
        app.include_router(routes_subtitles.router)
        client = TestClient(app)

        resp = client.get("/api/subtitles/translate?asset_id=1")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["status"], "idle")

        with mock.patch.object(mod, "start_translation", return_value={"asset_id": 1, "status": "running", "phase": "extracting"}):
            post = client.post("/api/subtitles/translate", json={"asset_id": 1})
        self.assertEqual(post.status_code, 200)
        self.assertEqual(post.json()["status"], "running")


if __name__ == "__main__":
    unittest.main()
