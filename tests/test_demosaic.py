"""AI 视频去码后端：配置、队列、进度解析、task_control stderr 续命、media_io 与假 CLI E2E。"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from peach import (
    catalog_versions,
    catalog_vocabulary,
    demosaic,
    media_io,
    settings_file,
    task_control,
    task_runs,
    task_stages,
    web_demosaic,
    web_router,
)
from peach.user_messages import UserValueError
from peach.web_state import WebContract
from support.ledger import fresh_ledger


def _make_fake_lada_env(root: Path) -> tuple[Path, Path]:
    """创建假的 Lada CLI（Python 脚本或 Windows 批处理包装）与两个占位权重文件。"""
    poc = root / "lada-poc"
    weights = poc / "model_weights"
    weights.mkdir(parents=True, exist_ok=True)
    (weights / demosaic.DETECTION_MODEL).write_bytes(b"det")
    (weights / demosaic.RESTORATION_MODEL).write_bytes(b"res")

    scripts = poc / ".venv" / "Scripts"
    scripts.mkdir(parents=True, exist_ok=True)
    py_script = poc / "fake_lada.py"
    py_script.write_text(
        "import os, sys, time\n"
        "from pathlib import Path\n"
        "args = sys.argv[1:]\n"
        "inp = args[args.index('--input') + 1]\n"
        "out = args[args.index('--output') + 1]\n"
        "sys.stderr.write('Processing video:  50%|#####     |Processed: 00:05 (10f) | Remaining: 00:05 (10f) | Speed: 2.5fps\\r')\n"
        "sys.stderr.flush()\n"
        "time.sleep(0.05)\n"
        "sys.stderr.write('Processing video: 100%|##########|Processed: 00:10 (20f) | Remaining: 00:00 (0f) | Speed: 4.0fps\\n')\n"
        "sys.stderr.flush()\n"
        "sys.stdout.write('Processing audio...\\n')\n"
        "sys.stdout.flush()\n"
        "Path(out).write_bytes(Path(inp).read_bytes() + b'-demosaiced')\n"
        "assert os.environ.get('LADA_MODEL_WEIGHTS_DIR')\n"
        "assert os.environ.get('YOLO_CONFIG_DIR')\n",
        encoding="utf-8",
    )
    if os.name == "nt":
        cli = scripts / "lada-cli.cmd"
        cli.write_text(f'@"{sys.executable}" "{py_script}" %*\r\n', encoding="utf-8")
    else:
        cli = scripts / "lada-cli"
        cli.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{py_script}" "$@"\n', encoding="utf-8")
        cli.chmod(0o755)
    return cli, weights


def _make_fake_ffprobe(root: Path, duration: float = 12.0) -> Path:
    script = root / "fake_ffprobe.py"
    payload = json.dumps({
        "format": {"duration": str(duration)},
        "streams": [{"codec_type": "video", "codec_name": "h264", "width": 1280, "height": 720,
                     "avg_frame_rate": "30/1"}],
    })
    script.write_text(
        f"import sys\nprint({payload!r})\n",
        encoding="utf-8",
    )
    if os.name == "nt":
        exe = root / "ffprobe.cmd"
        exe.write_text(f'@"{sys.executable}" "{script}" %*\r\n', encoding="utf-8")
    else:
        exe = root / "ffprobe"
        exe.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n', encoding="utf-8")
        exe.chmod(0o755)
    return exe


class DemosaicUnitTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.state_root = self.root / "state"
        self.state_root.mkdir()

    def tearDown(self):
        self._tmp.cleanup()

    def test_vocab_task_keys_and_stage_names_are_registered(self):
        self.assertIn("去码", catalog_vocabulary.PROCESSING_MARKERS)
        self.assertIn("video-demosaic", task_runs.TASK_KEYS)
        self.assertEqual(
            task_stages.STAGE_NAMES["demosaic"],
            ("prepare", "copyIn", "process", "muxAudio", "verify", "copyOut", "ingest", "done"),
        )
        self.assertIn("/api/demosaic/settings", web_router.READ_ONLY_POST_ROUTES)
        self.assertIn("/api/demosaic/settings", web_router.GET_HANDLERS)
        self.assertIn("/api/demosaic/jobs", web_router.GET_HANDLERS)
        self.assertIn("/api/demosaic/settings", web_router.POST_HANDLERS)
        self.assertIn("/api/demosaic/enqueue", web_router.POST_HANDLERS)
        self.assertIn("/api/demosaic/queue", web_router.POST_HANDLERS)

    def test_settings_persistence_and_validation(self):
        defaults = demosaic.load_settings(self.state_root)
        self.assertEqual(defaults["cli_path"], "")
        self.assertEqual(defaults["preset"], "standard")
        self.assertEqual(defaults["encoder"], "amf")
        self.assertEqual(defaults["output_suffix"], "-AI去码")
        self.assertTrue(defaults["copy_subtitles"])

        updated = demosaic.save_settings(self.state_root, {"preset": "fast", "encoder": "cpu"})
        self.assertEqual(updated["preset"], "fast")
        self.assertEqual(updated["encoder"], "cpu")
        self.assertEqual(updated["output_suffix"], "-AI去码")
        reloaded = demosaic.load_settings(self.state_root)
        self.assertEqual(reloaded, updated)

        for bad in (
            {"preset": "turbo"},
            {"encoder": "videotoolbox"},
            {"output_suffix": ""},
            {"output_suffix": "   "},
            {"output_suffix": "bad/name"},
            {"output_suffix": "bad\\name"},
            {"output_suffix": "bad:name"},
            {"output_suffix": "bad*name"},
            {"output_suffix": "bad?name"},
            {"output_suffix": "bad."},
            {"copy_subtitles": "yes"},
        ):
            with self.assertRaises(UserValueError, msg=str(bad)):
                demosaic.save_settings(self.state_root, bad)

    def test_weights_derivation_and_status(self):
        cli, weights = _make_fake_lada_env(self.root)
        self.assertEqual(Path(demosaic.derive_weights_dir(str(cli))), weights.resolve())
        self.assertTrue(demosaic.weights_ready(str(weights)))
        status = demosaic.settings_status(demosaic.save_settings(self.state_root, {"cli_path": str(cli)}),
                                          self.state_root)
        self.assertTrue(status["configured"])
        self.assertTrue(status["cli_exists"])
        self.assertTrue(status["weights_ready"])
        self.assertGreater(status["temp_free_bytes"], 0)

    def test_command_builder_presets_and_encoders(self):
        cmd_std = demosaic.build_command("lada-cli", "in.mp4", "out.mp4", "tmp",
                                         preset="standard", encoder="amf")
        self.assertIn("--mp4-fast-start", cmd_std)
        self.assertIn("v4-accurate", cmd_std)
        self.assertIn("basicvsrpp-v1.2", cmd_std)
        self.assertNotIn("--max-clip-length", cmd_std)
        self.assertIn("h264_amf", cmd_std)
        self.assertIn("-qvbr_quality_level 23", cmd_std[cmd_std.index("--encoder-options") + 1])

        cmd_fast = demosaic.build_command("lada-cli", "in.mp4", "out.mp4", "tmp",
                                          preset="fast", encoder="amf", detection_model="v4-fast")
        self.assertIn("v4-fast", cmd_fast)
        self.assertIn("--max-clip-length", cmd_fast)
        self.assertIn("90", cmd_fast)
        opts = cmd_fast[cmd_fast.index("--encoder-options") + 1]
        self.assertIn("-qvbr_quality_level 26", opts)
        self.assertIn("-quality speed", opts)

        cmd_cpu = demosaic.build_command("lada-cli", "in.mp4", "out.mp4", "tmp",
                                         preset="fast", encoder="cpu")
        self.assertIn("--encoding-preset", cmd_cpu)
        self.assertIn("h264-cpu-fast", cmd_cpu)

        cmd_auto = demosaic.build_command("lada-cli", "in.mp4", "out.mp4", "tmp",
                                          preset="standard", encoder="auto")
        self.assertNotIn("--encoder", cmd_auto)

    def test_progress_parser_stderr_and_stdout(self):
        parser = demosaic.ProgressParser()
        sample = (
            b"Processing video:  12%|#         |Processed: 00:02 (25f) | "
            b"Remaining: 00:14 (180f) | Speed: 12.5fps\r"
            b"Processing video:  48%|####      |Processed: 00:08 (100f) | "
            b"Remaining: 00:09 (105f) | Speed: 13.2fps\r"
        )
        parsed = parser.feed_stderr(sample)
        self.assertEqual(parsed, {
            "percent": 48,
            "processed_frames": 100,
            "remaining": "00:09",
            "speed_fps": 13.2,
        })
        unknown_speed = parser.feed_stderr(
            b"Processing video:   1%|          |Processed: 00:00 (1f) | "
            b"Remaining: ? | Speed: ?fps\n"
        )
        self.assertEqual(unknown_speed["percent"], 1)
        self.assertIsNone(unknown_speed["speed_fps"])
        self.assertFalse(parser.feed_stdout(b"Decoding frames...\n"))
        self.assertTrue(parser.feed_stdout(b"Processing audio stream\n"))
        self.assertTrue(parser.muxing_audio)

    def test_choose_output_path_avoids_collisions(self):
        src = self.root / "ABC-123.mp4"
        src.write_bytes(b"orig")
        first = demosaic.choose_output_path(src, "-AI去码")
        self.assertEqual(first.name, "ABC-123-AI去码.mp4")
        first.write_bytes(b"taken")
        second = demosaic.choose_output_path(src, "-AI去码")
        self.assertEqual(second.name, "ABC-123-AI去码-2.mp4")
        second.write_bytes(b"taken")
        third = demosaic.choose_output_path(src, "-AI去码")
        self.assertEqual(third.name, "ABC-123-AI去码-3.mp4")

    def test_disk_space_guard(self):
        fake_usage = shutil._ntuple_diskusage(100 << 30, 99 << 30, 1 << 30)
        with patch.object(demosaic.shutil, "disk_usage", return_value=fake_usage):
            with self.assertRaises(UserValueError) as caught:
                demosaic.check_disk_space(self.root, 100 << 20)
            self.assertEqual(caught.exception.code, "errors.demosaic.lowDiskSpace")
        fake_ok = shutil._ntuple_diskusage(100 << 30, 50 << 30, 50 << 30)
        with patch.object(demosaic.shutil, "disk_usage", return_value=fake_ok):
            self.assertEqual(demosaic.check_disk_space(self.root, 100 << 20), 50 << 30)

    def test_media_io_demosaic_helpers_never_overwrite(self):
        src = self.root / "src.mp4"
        dst = self.root / "dst.mp4"
        data = b"hello world" * 100
        src.write_bytes(data)

        reported = []
        copied = media_io.demosaic_copy(src, dst, progress=reported.append)
        self.assertEqual(copied, len(data))
        self.assertEqual(dst.read_bytes(), data)
        self.assertEqual(reported[-1], len(data))

        target = self.root / "out.mp4"
        staged = media_io.demosaic_stage(src, target, progress=reported.append)
        self.assertEqual(staged, str(target))
        self.assertEqual(target.read_bytes(), data)
        self.assertFalse(target.with_name(target.name + ".peach-demosaic.tmp").exists())

        with self.assertRaises(FileExistsError):
            media_io.demosaic_stage(src, target)
        self.assertEqual(target.read_bytes(), data)

        leftover = target.with_name(target.name + ".peach-demosaic.tmp")
        leftover.write_bytes(b"partial")
        media_io.demosaic_unstage(target)
        self.assertFalse(leftover.exists())

        sub_src = self.root / "a.chs.srt"
        sub_dst = self.root / "b.chs.srt"
        sub_src.write_text("1\n00:00:00,000 --> 00:00:01,000\nhi\n", encoding="utf-8")
        self.assertTrue(media_io.demosaic_copy_file(sub_src, sub_dst))
        self.assertFalse(media_io.demosaic_copy_file(sub_src, sub_dst))

    def test_queue_persistence_and_deduplication(self):
        queue = demosaic.DemosaicQueue(self.state_root)
        added, dup = queue.enqueue(
            [
                {"asset_id": 1, "name": "a.mp4", "code": "A-1", "preset": "standard"},
                {"asset_id": 2, "name": "b.mp4", "code": "B-1", "preset": "fast"},
                {"asset_id": 1, "name": "a.mp4", "code": "A-1", "preset": "standard"},
            ],
            active_asset_id=2,
        )
        self.assertEqual((added, dup), (1, 2))
        self.assertEqual([item["asset_id"] for item in queue.list()], [1])
        self.assertTrue(queue.remove(1))
        self.assertFalse(queue.remove(99))
        queue.enqueue([{"asset_id": 3, "name": "c.mp4"}, {"asset_id": 4, "name": "d.mp4"}])
        self.assertEqual(queue.pop()["asset_id"], 3)
        self.assertEqual(queue.clear(), 1)
        self.assertEqual(queue.list(), [])

    def test_temp_disk_usage_sums_active_work_dir_and_job_subdirs(self):
        temp_root = self.root / "demosaic-tmp"
        job1 = temp_root / "job-1-abc" / "tmp"
        job2 = temp_root / "job-2-def"
        other = temp_root / "unrelated"
        job1.mkdir(parents=True)
        job2.mkdir(parents=True)
        other.mkdir(parents=True)
        (job1 / "a.bin").write_bytes(b"x" * 100)
        (job2 / "b.bin").write_bytes(b"y" * 250)
        (other / "c.bin").write_bytes(b"z" * 999)
        settings = demosaic.save_settings(self.state_root, {"temp_dir": str(temp_root)})

        all_jobs = demosaic.temp_disk_usage(settings, self.state_root)
        self.assertEqual(all_jobs["path"], str(temp_root))
        self.assertEqual(all_jobs["used_bytes"], 350)
        self.assertGreater(all_jobs["free_bytes"], 0)
        self.assertGreater(all_jobs["total_bytes"], 0)

        only_job1 = demosaic.temp_disk_usage(settings, self.state_root, active_work_dir=temp_root / "job-1-abc")
        self.assertEqual(only_job1["used_bytes"], 100)

    def test_task_control_run_on_stderr_extends_idle_timeout(self):
        acks = self.root / "acks"
        acks.mkdir()
        command = [
            sys.executable, "-u", "-c",
            "import sys, time\nfrom pathlib import Path\n"
            "for i in range(6):\n"
            "    sys.stderr.write(f'{i}\\n')\n"
            "    sys.stderr.flush()\n"
            "    while not (Path(sys.argv[1]) / str(i)).exists(): time.sleep(.01)\n",
            str(acks),
        ]
        chunks = []

        def received(chunk):
            chunks.append(chunk)
            for line in b"".join(chunks).split():
                (acks / line.decode()).touch()

        clock = type(time)("time")
        clock.__dict__.update(time.__dict__)
        clock.monotonic = lambda: 0.5 * len(chunks)
        with patch.object(task_control, "time", clock):
            result = task_control.run(command, capture_output=True, idle_timeout=0.8, on_stderr=received)
        self.assertGreater(0.5 * len(chunks), 0.8)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(b"".join(chunks), result.stderr)
        self.assertEqual(len(result.stderr.splitlines()), 6)


class DemosaicApiAndE2ETests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.state_root = self.root / "state"
        self.state_root.mkdir()
        self.media_root = self.root / "media"
        self.media_root.mkdir()
        self.db_path = fresh_ledger(self.root)
        self.contract = WebContract(
            self.db_path,
            follow_state_root=self.state_root,
            tools_root=self.root / "tools",
        )
        self.cli, _weights = _make_fake_lada_env(self.root)
        self.ffprobe = _make_fake_ffprobe(self.root, duration=12.0)

        self.video = self.media_root / "ABC-123.mp4"
        self.video.write_bytes(b"original-video-bytes")
        self.sub = self.media_root / "ABC-123.chs.srt"
        self.sub.write_text("1\n00:00:00,000 --> 00:00:01,000\nhello\n", encoding="utf-8")

        with self.contract.write_transaction() as conn:
            conn.execute(
                "INSERT INTO asset(id,location,path,name,medium,code,duration,width,height,size,first_seen,last_seen) "
                "VALUES(1,'local',?,?,'video','ABC-123',12.0,1280,720,?,'2026-01-01','2026-01-01')",
                (str(self.video), self.video.name, self.video.stat().st_size),
            )
            conn.execute(
                "INSERT INTO asset(id,location,path,name,medium,duration,size,first_seen,last_seen) "
                "VALUES(2,'local','smb://nas/share/clip.mp4','clip.mp4','video',12.0,100,'2026-01-01','2026-01-01')"
            )
            conn.execute(
                "INSERT INTO asset(id,location,path,name,medium,duration,size,first_seen,last_seen) "
                "VALUES(3,'online','https://example.com/v.mp4','v.mp4','video',12.0,100,'2026-01-01','2026-01-01')"
            )
            conn.execute(
                "INSERT INTO asset(id,location,path,name,medium,duration,size,first_seen,last_seen) "
                "VALUES(4,'local',?,'disc.iso','video',12.0,100,'2026-01-01','2026-01-01')",
                (str(self.media_root / "disc.iso"),),
            )

        self._active_cfg = settings_file.PeachConfig(
            data_root=self.root,
            path=self.root / "config.toml",
            locations={"local": (str(self.media_root),)},
            mounts={},
        )

    def tearDown(self):
        self.contract.stop_background_jobs()
        self._tmp.cleanup()

    def _wait_idle_done(self, timeout: float = 15.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            snap = web_demosaic.q_demosaic_jobs(self.contract)
            if snap["status"] in ("complete", "failed", "cancelled"):
                thread = self.contract.demosaic_job.thread
                if thread is not None:
                    thread.join(timeout=5.0)
                return web_demosaic.q_demosaic_jobs(self.contract)
            time.sleep(0.05)
        self.fail("Demosaic job did not finish in time")

    def test_api_routes_and_fake_cli_end_to_end_with_version_folding(self):
        # 未配置时 enqueue 被拒
        with self.assertRaises(UserValueError) as caught:
            web_demosaic.w_demosaic_enqueue(self.contract, {"asset_ids": [1]})
        self.assertEqual(caught.exception.code, "errors.demosaic.notConfigured")

        # 保存设置
        saved = web_router.dispatch_api_post(
            self.contract, "/api/demosaic/settings",
            {"cli_path": str(self.cli), "temp_dir": str(self.root / "work"), "preset": "fast", "encoder": "cpu"},
        )
        self.assertTrue(saved["ok"])
        self.assertTrue(saved["status"]["configured"])
        got = web_router.dispatch_api_get(self.contract, "/api/demosaic/settings", {})
        self.assertEqual(got["settings"]["preset"], "fast")

        # 纯 SMB 选择被拒
        with self.assertRaises(UserValueError) as caught:
            web_router.dispatch_api_post(self.contract, "/api/demosaic/enqueue", {"asset_ids": [2]})
        self.assertEqual(caught.exception.code, "errors.demosaic.smbUnsupported")

        # 通过路由入队并等待假 CLI 完成完整流程
        with patch.object(settings_file, "active", return_value=self._active_cfg), \
             patch.object(demosaic, "_resolve_ffprobe", return_value=str(self.ffprobe)), \
             patch.object(demosaic, "MIN_DISK_BYTES", 0):
            enqueued = web_router.dispatch_api_post(
                self.contract, "/api/demosaic/enqueue",
                {"asset_ids": [1, 2, 3, 4], "preset": "standard"},
            )
            self.assertTrue(enqueued["ok"])
            self.assertEqual(enqueued["added"], 1)
            self.assertEqual(enqueued["skipped"], 3)
            self.assertEqual(enqueued["already_queued"], 0)

            done = self._wait_idle_done()
            self.assertEqual(done["status"], "complete", done)
            self.assertEqual(done["completed"], 1, done)
            self.assertEqual(done["failed"], 0, done)
            self.assertEqual(len(done["recent"]), 1)
            recent = done["recent"][0]
            self.assertEqual(recent["status"], "succeeded")
            self.assertEqual(recent["output_name"], "ABC-123-AI去码.mp4")
            self.assertIsNotNone(recent["output_asset_id"])

        # 原文件未动、输出与字幕副本已生成
        out_video = self.media_root / "ABC-123-AI去码.mp4"
        out_sub = self.media_root / "ABC-123-AI去码.chs.srt"
        self.assertEqual(self.video.read_bytes(), b"original-video-bytes")
        self.assertEqual(out_video.read_bytes(), b"original-video-bytes-demosaiced")
        self.assertTrue(out_sub.is_file())
        self.assertEqual(out_sub.read_text(encoding="utf-8"), self.sub.read_text(encoding="utf-8"))

        # 验证已入库并可与原片折叠为 2 个版本
        with self.contract.read_connection() as conn:
            new_row = dict(conn.execute(
                "SELECT id,name,duration,width,height,code FROM asset WHERE id=?",
                (recent["output_asset_id"],),
            ).fetchone())
            orig_row = dict(conn.execute(
                "SELECT id,name,duration,width,height,code FROM asset WHERE id=1",
            ).fetchone())
        self.assertEqual(new_row["duration"], 12.0)
        new_row["code"] = "ABC-123"
        versions = catalog_versions.partition_versions([orig_row, new_row])
        self.assertEqual(len(versions), 2)
        self.assertTrue(catalog_versions.foldable_versions(versions))
        markers = {version["signature"][2] for version in versions}
        self.assertEqual(markers, {"", "去码"})

        # 验证任务中心记录为 succeeded 且最终进度已刷新
        runs = self.contract.task_runs.query(task_key="video-demosaic")
        self.assertTrue(runs)
        self.assertEqual(runs[0].status, "succeeded")
        self.assertEqual(runs[0].progress_current, 1)
        self.assertEqual(runs[0].progress_code, "stage.demosaic.done")

        # 队列清理/停止接口
        cleared = web_router.dispatch_api_post(self.contract, "/api/demosaic/queue", {"action": "clear"})
        self.assertTrue(cleared["ok"])
        stopped = web_router.dispatch_api_post(self.contract, "/api/demosaic/queue", {"action": "stop"})
        self.assertIn(stopped["status"], ("idle", "complete", "cancelled"))
        jobs = web_router.dispatch_api_get(self.contract, "/api/demosaic/jobs", {})
        self.assertTrue(jobs["ok"])
        self.assertIn("resources", jobs)
        self.assertIsNone(jobs["resources"]["cpu"])
        self.assertIsNone(jobs["resources"]["vram"])
        self.assertIsNone(jobs["resources"]["memory"])
        self.assertEqual(jobs["resources"]["sampled_at"], "")
        self.assertIn("temp_disk", jobs["resources"])
        self.assertGreater(jobs["resources"]["temp_disk"]["free_bytes"], 0)

    def test_jobs_snapshot_includes_live_resources_when_running(self):
        started = threading.Event()
        release = threading.Event()
        work_dir = self.root / "work" / "job-1-live"
        work_dir.mkdir(parents=True, exist_ok=True)
        (work_dir / "chunk.tmp").write_bytes(b"a" * 512)

        def fake_process(contract, item, settings, *, on_work_dir=None, **kwargs):
            if on_work_dir is not None:
                on_work_dir(str(work_dir))
            started.set()
            release.wait(timeout=5)
            return {"output_name": "x.mp4", "output_asset_id": None}

        fake_sample = {
            "cpu": {"state": "ready", "percent": 12.5, "high": False},
            "gpu": {"state": "ready", "percent": 88.0, "high": True},
            "vram": {"state": "ready", "bytes": 4096, "high": False},
            "memory": {"state": "ready", "bytes": 8192, "high": False},
            "network": {"state": "ready", "bytes_per_second": 0, "high": False},
            "sampled_at": "2026-12-30T12:00:00+00:00",
        }
        fake_monitor = type("FakeMonitor", (), {"for_run": lambda self, run: fake_sample, "close": lambda self: None})()
        self.contract.task_resource_monitor = fake_monitor
        web_demosaic.w_demosaic_settings(self.contract, {"cli_path": str(self.cli), "temp_dir": str(self.root / "work")})
        try:
            with patch.object(demosaic, "process_asset", side_effect=fake_process):
                web_demosaic.w_demosaic_enqueue(self.contract, {"asset_ids": [1]})
                self.assertTrue(started.wait(timeout=5))
                snap = web_demosaic.q_demosaic_jobs(self.contract)
                self.assertEqual(snap["status"], "running")
                res = snap["resources"]
                self.assertEqual(res["cpu"]["percent"], 12.5)
                self.assertEqual(res["gpu"]["percent"], 88.0)
                self.assertEqual(res["vram"]["bytes"], 4096)
                self.assertEqual(res["memory"]["bytes"], 8192)
                self.assertEqual(res["sampled_at"], "2026-12-30T12:00:00+00:00")
                self.assertEqual(res["temp_disk"]["used_bytes"], 512)
                release.set()
                self._wait_idle_done()
        finally:
            release.set()

    def test_queue_drain_picks_up_newly_enqueued_items_sequentially(self):
        with self.contract.write_transaction() as conn:
            conn.execute(
                "INSERT INTO asset(id,location,path,name,medium,duration,size,first_seen,last_seen) "
                "VALUES(5,'local',?,'SECOND.mp4','video',12.0,100,'2026-01-01','2026-01-01')",
                (str(self.media_root / "SECOND.mp4"),),
            )
        order = []
        first_started = threading.Event()
        allow_first_finish = threading.Event()

        def fake_process(contract, item, settings, **kwargs):
            asset_id = int(item["asset_id"])
            order.append(asset_id)
            if asset_id == 1:
                first_started.set()
                allow_first_finish.wait(timeout=5)
            return {"output_name": f"{asset_id}.mp4", "output_asset_id": None}

        web_demosaic.w_demosaic_settings(self.contract, {"cli_path": str(self.cli)})
        with patch.object(demosaic, "process_asset", side_effect=fake_process):
            first = web_demosaic.w_demosaic_enqueue(self.contract, {"asset_ids": [1]})
            self.assertEqual(first["added"], 1)
            self.assertTrue(first_started.wait(timeout=5))
            # 活跃项重复入队应被去重
            dup = web_demosaic.w_demosaic_enqueue(self.contract, {"asset_ids": [1]})
            self.assertEqual(dup["added"], 0)
            self.assertEqual(dup["already_queued"], 1)
            # 运行中追加新项应在同一轮内顺序消化
            second = web_demosaic.w_demosaic_enqueue(self.contract, {"asset_ids": [5]})
            self.assertEqual(second["added"], 1)
            self.assertEqual(second["job_id"], first["job_id"])
            allow_first_finish.set()
            done = self._wait_idle_done()
        self.assertEqual(done["status"], "complete")
        self.assertEqual(done["completed"], 2)
        self.assertEqual(order, [1, 5])

    def test_queue_cancel_cleans_up_work_dir(self):
        started = threading.Event()
        release = threading.Event()

        def fake_process(contract, item, settings, **kwargs):
            work = self.root / "work" / f"job-{item['asset_id']}"
            work.mkdir(parents=True, exist_ok=True)
            started.set()
            try:
                while not release.is_set():
                    task_control.checkpoint()
                    time.sleep(0.05)
            finally:
                shutil.rmtree(work, ignore_errors=True)
            return {"output_name": "x.mp4", "output_asset_id": None}

        web_demosaic.w_demosaic_settings(self.contract, {"cli_path": str(self.cli)})
        with patch.object(demosaic, "process_asset", side_effect=fake_process):
            web_demosaic.w_demosaic_enqueue(self.contract, {"asset_ids": [1]})
            self.assertTrue(started.wait(timeout=5))
            snap = web_demosaic.w_demosaic_queue(self.contract, {"action": "stop"})
            release.set()
            self.assertIn(snap["status"], ("idle", "cancelled"))
        self.assertEqual(list((self.root / "work").glob("job-*")) if (self.root / "work").exists() else [], [])


if __name__ == "__main__":
    unittest.main()
