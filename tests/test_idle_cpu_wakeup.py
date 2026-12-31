"""闲时 CPU 降频与事件唤醒：响度队列、诊断采样、活跃度中间件与懒创建 HLS 线程池。"""
from __future__ import annotations

import asyncio
from datetime import datetime
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

import httpx

from peach.activity_tracker import ActivityMiddleware, ActivityTracker
from peach.api import LazyExecutor, _idle_cache_evictor, create_app
from peach.config import PeachSettings
from peach.loudness_background import (
    CHECK_SECONDS,
    IDLE_FALLBACK_SECONDS,
    IdleLoudness,
    LoudnessQueue,
    _seconds_until_window_change,
)
from peach.runtime_diagnostics import (
    IDLE_LONG_SAMPLE_SECONDS,
    IDLE_LONG_SECONDS,
    IDLE_MEDIUM_SAMPLE_SECONDS,
    IDLE_MEDIUM_SECONDS,
    SAMPLE_SECONDS,
    RuntimeDiagnostics,
)


class _Clock:
    def __init__(self, start: float = 100.0):
        self.now = start

    def __call__(self) -> float:
        return self.now


class _FakeAnalyzer:
    def __init__(self, ready: bool = True):
        self.ready = ready
        self.interrupted = 0
        self.prepared: list[tuple[object, Path]] = []

    def background_ready(self) -> bool:
        return self.ready

    def interrupt_background(self) -> None:
        self.interrupted += 1

    def prepare_background(self, identity, path, stat):
        self.prepared.append((identity, path))
        return "ready", None


class ActivityTrackerTests(unittest.IsolatedAsyncioTestCase):
    async def test_middleware_tracks_requests_and_ignores_heartbeat_paths(self):
        clock = _Clock(10.0)
        tracker = ActivityTracker(clock=clock)
        seen = 0

        def on_active():
            nonlocal seen
            seen += 1

        tracker.subscribe(on_active)

        async def app(scope, receive, send):
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b"ok"})

        middleware = ActivityMiddleware(app, tracker=tracker)
        transport = httpx.ASGITransport(app=middleware)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            clock.now = 50.0
            await client.get("/healthz")
            await client.get("/api/result-updates")
            self.assertEqual(seen, 0)
            self.assertEqual(tracker.idle_seconds(), 40.0)

            clock.now = 60.0
            await client.get("/api/items")
            self.assertEqual(seen, 1)
            self.assertEqual(tracker.in_flight, 0)
            self.assertEqual(tracker.idle_seconds(), 0.0)

    def test_idle_seconds_is_zero_while_in_flight_or_active_tasks(self):
        clock = _Clock(1.0)
        tracker = ActivityTracker(clock=clock, has_active_tasks=lambda: False)
        clock.now = 25.0
        self.assertEqual(tracker.idle_seconds(), 24.0)
        tracker.begin_request()
        clock.now = 100.0
        self.assertEqual(tracker.idle_seconds(), 0.0)
        tracker.end_request()
        self.assertEqual(tracker.idle_seconds(), 0.0)
        clock.now = 105.0
        self.assertEqual(tracker.idle_seconds(), 5.0)


class IdleLoudnessWakeupTests(unittest.IsolatedAsyncioTestCase):
    def test_seconds_until_window_change(self):
        window = {"start": "02:00", "end": "06:00"}
        self.assertEqual(
            _seconds_until_window_change(window, now=datetime(2026, 1, 1, 1, 30)),
            1800.0,
        )
        self.assertEqual(
            _seconds_until_window_change(window, now=datetime(2026, 1, 1, 3, 0)),
            10800.0,
        )
        self.assertEqual(
            _seconds_until_window_change(window, now=datetime(2026, 1, 1, 7, 0)),
            19 * 3600.0,
        )

    def test_empty_queue_skips_filelock_when_missing_or_mtime_unchanged(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            queue = LoudnessQueue(root / "ledger.db")
            analyzer = _FakeAnalyzer()
            idle = IdleLoudness(queue, analyzer, lambda _key: None, lambda: True)

            with patch.object(queue.lock, "acquire", wraps=queue.lock.acquire) as acquire:
                self.assertFalse(idle.step())
                self.assertFalse(idle.step())
                self.assertEqual(acquire.call_count, 0)
                self.assertEqual(idle._wait_timeout(False), IDLE_FALLBACK_SECONDS)

                queue.set_enabled(True)
                acquire.reset_mock()
                # 首次读取同步一次缓存，后续未变更的空队列不再拿 FileLock。
                self.assertFalse(idle.step())
                self.assertEqual(acquire.call_count, 1)
                self.assertFalse(idle.step())
                self.assertFalse(idle.step())
                self.assertEqual(acquire.call_count, 1)
                self.assertEqual(idle._wait_timeout(False), IDLE_FALLBACK_SECONDS)

    async def test_run_wakes_promptly_on_configure_and_enqueue(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            source = root / "clip.mp4"
            source.write_bytes(b"video")
            queue = LoudnessQueue(root / "ledger.db")
            analyzer = _FakeAnalyzer()
            loop = asyncio.get_running_loop()
            processed = asyncio.Event()
            original_prepare = analyzer.prepare_background

            def prepare(identity, path, stat):
                result = original_prepare(identity, path, stat)
                loop.call_soon_threadsafe(processed.set)
                return result

            analyzer.prepare_background = prepare
            idle = IdleLoudness(
                queue, analyzer,
                lambda _key: (source, source.stat()),
                lambda: True,
            )
            stop = asyncio.Event()
            started = loop.time()

            with patch("peach.loudness_background.IDLE_FALLBACK_SECONDS", 30.0):
                task = asyncio.create_task(idle.run(stop))
                await asyncio.sleep(0.05)
                self.assertEqual(analyzer.prepared, [])

                wake_start = loop.time()
                queue.set_enabled(True)
                queue.enqueue((42,))
                await asyncio.wait_for(processed.wait(), timeout=0.5)
                elapsed = loop.time() - wake_start
                stop.set()
                await asyncio.wait_for(task, timeout=1.0)

            self.assertLess(elapsed, 0.2)
            self.assertEqual(len(analyzer.prepared), 1)
            self.assertEqual(analyzer.prepared[0][0], 42)
            self.assertLess(loop.time() - started, 2.0)

    def test_wait_timeout_keeps_check_seconds_when_busy(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            queue = LoudnessQueue(root / "ledger.db")
            idle = IdleLoudness(queue, _FakeAnalyzer(), lambda _key: None, lambda: True)
            self.assertEqual(idle._wait_timeout(True), CHECK_SECONDS)
            idle.current = (("1", "v1"), Mock())
            self.assertEqual(idle._wait_timeout(False), CHECK_SECONDS)


class RuntimeDiagnosticsAdaptiveTests(unittest.IsolatedAsyncioTestCase):
    def test_sample_interval_adapts_to_idle_duration_and_tasks(self):
        clock = _Clock(0.0)
        active = False
        tracker = ActivityTracker(clock=clock, has_active_tasks=lambda: active)
        diagnostics = RuntimeDiagnostics(activity=tracker)

        self.assertEqual(diagnostics.sample_interval(), SAMPLE_SECONDS)
        clock.now = IDLE_MEDIUM_SECONDS
        self.assertEqual(diagnostics.sample_interval(), IDLE_MEDIUM_SAMPLE_SECONDS)
        clock.now = IDLE_LONG_SECONDS
        self.assertEqual(diagnostics.sample_interval(), IDLE_LONG_SAMPLE_SECONDS)
        active = True
        self.assertEqual(diagnostics.sample_interval(), SAMPLE_SECONDS)
        active = False
        tracker.touch()
        self.assertEqual(diagnostics.sample_interval(), SAMPLE_SECONDS)

    def test_snapshot_refreshes_when_requested_and_stale(self):
        diagnostics = RuntimeDiagnostics()
        self.assertEqual(diagnostics.snapshot()["status"], "unavailable")
        with patch.object(diagnostics, "collect", wraps=diagnostics.collect) as collect:
            fresh = diagnostics.snapshot(refresh_if_stale=True)
            self.assertEqual(fresh["status"], "available")
            self.assertEqual(collect.call_count, 1)
            diagnostics.snapshot(refresh_if_stale=True)
            self.assertEqual(collect.call_count, 1)
            diagnostics.snapshot()
            self.assertEqual(collect.call_count, 1)

    async def test_run_wakes_immediately_when_leaving_idle_backoff(self):
        clock = _Clock(0.0)
        tracker = ActivityTracker(clock=clock)
        clock.now = IDLE_LONG_SECONDS + 5.0
        diagnostics = RuntimeDiagnostics(activity=tracker)
        calls: list[float] = []
        second = asyncio.Event()
        loop = asyncio.get_running_loop()

        def fake_collect():
            calls.append(loop.time())
            with diagnostics._lock:
                diagnostics._sample_time = loop.time()
                diagnostics._resources.append({"at": "now", "processes": {}})
            if len(calls) >= 2:
                loop.call_soon_threadsafe(second.set)

        with patch.object(diagnostics, "collect", side_effect=fake_collect):
            task = asyncio.create_task(diagnostics.run())
            try:
                await asyncio.sleep(0.05)
                self.assertEqual(len(calls), 1)
                self.assertEqual(diagnostics.sample_interval(), IDLE_LONG_SAMPLE_SECONDS)
                triggered = loop.time()
                tracker.touch()
                await asyncio.wait_for(second.wait(), timeout=0.5)
                self.assertLess(loop.time() - triggered, 0.2)
            finally:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass


class IdleCacheEvictorTests(unittest.IsolatedAsyncioTestCase):
    async def test_evicts_once_per_idle_period_until_next_activity(self):
        clock = _Clock(0.0)
        tracker = ActivityTracker(clock=clock)
        evictions = 0
        loop = asyncio.get_running_loop()
        first_done = asyncio.Event()
        second_done = asyncio.Event()

        class FakeContract:
            def evict_idle_caches(self):
                nonlocal evictions
                evictions += 1
                if evictions == 1:
                    loop.call_soon_threadsafe(first_done.set)
                elif evictions == 2:
                    loop.call_soon_threadsafe(second_done.set)

        stop = asyncio.Event()
        with patch.dict("os.environ", {"PEACH_IDLE_CACHE_SECONDS": "0.05"}):
            task = asyncio.create_task(_idle_cache_evictor(tracker, FakeContract(), stop))
            try:
                clock.now = 1.0
                await asyncio.wait_for(first_done.wait(), timeout=0.5)
                await asyncio.sleep(0.1)
                self.assertEqual(evictions, 1)

                tracker.touch()
                clock.now = 2.0
                await asyncio.wait_for(second_done.wait(), timeout=0.5)
                self.assertEqual(evictions, 2)
            finally:
                stop.set()
                await asyncio.wait_for(task, timeout=1.0)


class LazyExecutorTests(unittest.TestCase):
    def test_lazy_executor_does_not_spawn_threads_until_submit(self):
        executor = LazyExecutor(max_workers=8, thread_name_prefix="PeachLazyTest")
        try:
            self.assertEqual(executor._max_workers, 8)
            self.assertIsNone(executor._executor)
            self.assertFalse(any(t.name.startswith("PeachLazyTest") for t in threading.enumerate()))
            future = executor.submit(lambda: 7)
            self.assertEqual(future.result(timeout=2), 7)
            self.assertIsNotNone(executor._executor)
        finally:
            executor.shutdown(wait=True, cancel_futures=True)

    def test_create_app_does_not_spawn_hls_plan_threads(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            settings = PeachSettings(
                db_path=root / "ledger.db",
                snapshot_root=root / "snapshots",
                candidate_root=root / "candidates",
                cover_root=root / "covers",
                avatar_root=root / "avatars",
                logo_root=root / "logos",
                poster_root=root / "posters",
                timeline_root=root / "timeline",
                photo_root=root / "photos",
                transcode_root=root / "transcodes",
                stream_root=root / "streams",
                follow_state_root=root / "state",
                secrets_root=root / "secrets",
                entry_links_root=root / "state",
                tunnel_state_root=root / "tunnel",
                tunnel_log_root=root / "logs",
            )
            app = create_app(settings)
            try:
                self.assertEqual(app.state.hls_plan_executor._max_workers, 8)
                self.assertIsNone(app.state.hls_plan_executor._executor)
                self.assertFalse(any(t.name.startswith("PeachHlsPlan") for t in threading.enumerate()))
            finally:
                app.state.hls_plan_executor.shutdown(wait=False, cancel_futures=True)
                app.state.http_transport.close()
                app.state.follow_media_resolver.close()


if __name__ == "__main__":
    unittest.main()
