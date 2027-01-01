"""等待 Peach 空闲，再预先测量新入库和完整缓存的视频。"""
from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import datetime, timedelta
import json
import logging
from pathlib import Path
import sqlite3
from threading import Lock
from time import time_ns
from uuid import uuid4

from filelock import FileLock

from .fsutil import atomic_write_text
from .background_work import IDLE_FLAGS, window_open
from .media import MediaNotFound, MediaUnavailable
from .update_tasks import state_for


LOGGER = logging.getLogger(__name__)
CHECK_SECONDS = 5
IDLE_FALLBACK_SECONDS = 300.0
MEDIA_FLAGS = {"remux": "playback_cache_idle", "preview": "previews_idle", "timeline": "timeline_idle", "photo": "images_idle",
               "cover": "images_idle", "avatar": "images_idle"}
_EMPTY_STATE = {"enabled": False, "pending": {}}


def _seconds_until_window_change(window, *, now: datetime | None = None) -> float | None:
    if window is None:
        return None
    current = now or datetime.now()
    currently_open = window_open(window, now=current)
    boundary = window["end"] if currently_open else window["start"]
    hour, minute = (int(part) for part in boundary.split(":"))
    target = current.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= current:
        target += timedelta(days=1)
    return max(1.0, (target - current).total_seconds())


async def _wait_stop_or_wake(stop: asyncio.Event, wake: asyncio.Event, timeout: float) -> None:
    stop_task = asyncio.create_task(stop.wait())
    wake_task = asyncio.create_task(wake.wait())
    try:
        await asyncio.wait({stop_task, wake_task}, timeout=timeout, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in (stop_task, wake_task):
            if not task.done():
                task.cancel()
        await asyncio.gather(stop_task, wake_task, return_exceptions=True)


def _signal_event(loop: asyncio.AbstractEventLoop, event: asyncio.Event) -> None:
    if not loop.is_closed():
        try:
            loop.call_soon_threadsafe(event.set)
        except RuntimeError:
            pass


class LoudnessQueue:
    def __init__(self, db_path):
        self.path = state_for(Path(db_path)).parent / "loudness-background.json"
        self.lock = FileLock(str(self.path) + ".lock")
        self._listeners_lock = Lock()
        self._listeners: list[Callable[[], None]] = []
        self._cache_lock = Lock()
        self._cached_mtime_ns: int | None = None
        self._cached_size: int | None = None
        self._cached_state: dict | None = None
        self._dirty = False

    def on_change(self, listener: Callable[[], None]) -> Callable[[], None]:
        with self._listeners_lock:
            self._listeners.append(listener)

        def unsubscribe() -> None:
            with self._listeners_lock:
                try:
                    self._listeners.remove(listener)
                except ValueError:
                    pass

        return unsubscribe

    def _notify(self) -> None:
        with self._listeners_lock:
            listeners = list(self._listeners)
        for listener in listeners:
            try:
                listener()
            except Exception:
                LOGGER.debug("Loudness queue listener failed", exc_info=True)

    def _stat_signature(self) -> tuple[int, int] | None:
        try:
            stat = self.path.stat()
        except OSError:
            return None
        return stat.st_mtime_ns, stat.st_size

    def _update_cache(self, state: dict, sig: tuple[int, int] | None, *, dirty: bool = False) -> None:
        with self._cache_lock:
            self._cached_state = state
            self._cached_mtime_ns = sig[0] if sig is not None else None
            self._cached_size = sig[1] if sig is not None else None
            self._dirty = dirty

    def _read_cached(self) -> dict | None:
        sig = self._stat_signature()
        if sig is None:
            self._update_cache(_EMPTY_STATE, None, dirty=False)
            return _EMPTY_STATE
        with self._cache_lock:
            if (self._cached_state is not None
                    and not self._dirty
                    and self._cached_mtime_ns == sig[0]
                    and self._cached_size == sig[1]):
                return self._cached_state
        return None

    def _read(self) -> dict:
        try:
            state = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            self._update_cache(_EMPTY_STATE, None, dirty=False)
            return {"enabled": False, "pending": {}}
        self._update_cache(state, self._stat_signature(), dirty=False)
        return state

    def _write(self, state: dict) -> None:
        atomic_write_text(self.path, json.dumps(state))
        self._update_cache(state, self._stat_signature(), dirty=True)

    @staticmethod
    def _preferences_from(state: dict) -> dict:
        saved = state.get("preferences", {})
        return {**{key: saved.get(key, False) for key in IDLE_FLAGS},
                "loudness_idle": state.get("enabled", False), "window": saved.get("window")}

    def cached_preferences(self) -> dict:
        cached = self._read_cached()
        if cached is not None:
            return self._preferences_from(cached)
        with self._cache_lock:
            if self._cached_state is not None:
                return self._preferences_from(self._cached_state)
        return self._preferences_from(_EMPTY_STATE)

    def has_pending(self) -> bool:
        cached = self._read_cached()
        if cached is not None:
            return bool(cached.get("pending"))
        with self.lock:
            state = self._read()
            return bool(state.get("pending"))

    def enabled(self) -> bool:
        return self.preferences()["loudness_idle"]

    def preferences(self) -> dict:
        cached = self._read_cached()
        if cached is not None:
            return self._preferences_from(cached)
        state = {}
        if self.path.is_file():
            with self.lock:
                state = self._read()
        else:
            self._update_cache(_EMPTY_STATE, None, dirty=False)
        return self._preferences_from(state)

    def set_enabled(self, enabled: bool) -> None:
        self.configure({"loudness_idle": enabled})

    def configure(self, changes: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.lock:
            state = self._read()
            preferences = state.setdefault("preferences", {})
            if changes.get("images_idle") and not preferences.get("images_idle"):
                preferences["images_since"] = time_ns()
                state.pop("image_sources", None)
            state["enabled"] = changes.get("loudness_idle", state["enabled"])
            preferences.update({key: value for key, value in changes.items() if key != "loudness_idle"})
            self._write(state)
        self._notify()

    def image_sources(self, versions, collect) -> None:
        with self.lock:
            state = self._read()
            preferences = state.get("preferences", {})
            observed = state.get("image_sources", {})
            since = preferences.get("images_since")
            if not since or not preferences.get("images_idle") or versions == observed.get("versions"):
                return
        started = time_ns()
        # 枚举期间新落盘的文件，下一次从本轮开始的时间继续查。
        baseline = max(since, observed.get("started", since))
        entries = list(collect(baseline))
        with self.lock:
            state = self._read()
            preferences = state.get("preferences", {})
            if preferences.get("images_idle") and preferences.get("images_since") == since:
                state["pending"].update((key, uuid4().hex) for key in entries)
                state["image_sources"] = {"versions": versions, "started": started}
                self._write(state)

    def enqueue(self, identities) -> None:
        if not identities or not self.path.is_file():
            return
        changed = False
        try:
            with self.lock:
                state = self._read()
                if state["enabled"]:
                    state["pending"].update((str(identity), uuid4().hex) for identity in identities)
                    self._write(state)
                    changed = True
        except (OSError, ValueError, sqlite3.Error):
            LOGGER.exception("Could not queue background loudness analysis")
        if changed:
            self._notify()

    def enqueue_assets(self, connection, asset_ids) -> None:
        if not self.path.is_file():
            return
        changed = False
        try:
            with self.lock:
                state = self._read()
                preferences = state.get("preferences", {})
                video = [name for name in ("preview", "timeline", "remux") if preferences.get(MEDIA_FLAGS[name])]
                photos = preferences.get("images_idle")
                if not (video or photos or state["enabled"]):
                    return
                entries = []
                for start in range(0, len(asset_ids), 900):
                    ids = asset_ids[start:start + 900]
                    for identity, medium in connection.execute(
                        "SELECT id, medium FROM asset WHERE location='local' AND disposal IS NULL "
                        "AND medium IN ('video', 'image') AND id IN (" + ",".join("?" * len(ids)) + ")", ids,
                    ):
                        if medium == "video":
                            entries.extend(f"{kind}:{identity}" for kind in video)
                            if state["enabled"]:
                                entries.append(str(identity))
                        elif photos:
                            entries.append(f"photo:{identity}")
                if entries:
                    state["pending"].update((key, uuid4().hex) for key in entries)
                    self._write(state)
                    changed = True
        except (OSError, ValueError, sqlite3.Error):
            LOGGER.exception("Could not queue new assets for idle processing")
        if changed:
            self._notify()

    def first(self, *, kinds: set[str] | None = None) -> tuple[str, str] | None:
        cached = self._read_cached()
        if cached is not None:
            return next(((key, version) for key, version in cached["pending"].items()
                         if self._selected(key, cached, kinds)), None)
        with self.lock:
            state = self._read()
            return next(((key, version) for key, version in state["pending"].items()
                         if self._selected(key, state, kinds)), None)

    @staticmethod
    def _selected(key, state, kinds):
        kind = key.partition(":")[0]
        flag = MEDIA_FLAGS.get(kind)
        if kinds is None:
            return flag is None
        return kind in kinds and state.get("preferences", {}).get(flag)

    def complete(self, entry: tuple[str, str]) -> None:
        with self.lock:
            state = self._read()
            key, version = entry
            if state["pending"].get(key) == version:
                del state["pending"][key]
                self._write(state)


class IdleLoudness:
    def __init__(self, queue, analyzer, locate, available, *, other_work=None):
        self.queue = queue
        self.analyzer = analyzer
        self.locate = locate
        self.available = available
        self.other_work = other_work
        self.current = None

    def step(self) -> bool:
        preferences = self.queue.preferences()
        allowed = window_open(preferences["window"])
        enabled = allowed and preferences["loudness_idle"]
        if self.current is not None:
            entry, future = self.current
            if not future.done():
                if not enabled or not self.available():
                    self.analyzer.interrupt_background()
                return True
            if future.result():
                self.queue.complete(entry)
            self.current = None
            if allowed and self.other_work is not None:
                self.other_work.step(preferences)
                return True
        if not allowed:
            return False
        if not self.analyzer.background_ready():
            return self.queue.has_pending()
        entry = self.queue.first() if enabled else None
        if entry is None or not self.available():
            if self.other_work is not None and any(preferences[flag] for flag in IDLE_FLAGS):
                self.other_work.step(preferences)
            return entry is not None and self.queue.has_pending()
        key, _ = entry
        identity = int(key) if key.isdecimal() else key
        try:
            located = self.locate(identity)
        except (MediaNotFound, MediaUnavailable):
            located = None
        if located is None:
            self.queue.complete(entry)
            return self.queue.has_pending()
        path, stat = located
        with self.queue.lock:
            current = self.queue._preferences_from(self.queue._read())
            if not current["loudness_idle"] or not window_open(current["window"]):
                return False
            status, future = self.analyzer.prepare_background(identity, path, stat)
        if future is not None:
            self.current = entry, future
            return True
        elif status in {"ready", "unavailable"}:
            self.queue.complete(entry)
        return self.queue.has_pending()

    def _wait_timeout(self, busy: bool) -> float:
        if self.current is not None or busy:
            return CHECK_SECONDS
        preferences = self.queue.cached_preferences()
        any_enabled = preferences["loudness_idle"] or any(preferences[flag] for flag in IDLE_FLAGS)
        if not any_enabled:
            return IDLE_FALLBACK_SECONDS
        until = _seconds_until_window_change(preferences["window"])
        if not window_open(preferences["window"]):
            return min(until, IDLE_FALLBACK_SECONDS) if until is not None else IDLE_FALLBACK_SECONDS
        if until is not None:
            return min(until, IDLE_FALLBACK_SECONDS)
        return IDLE_FALLBACK_SECONDS

    async def run(self, stop: asyncio.Event) -> None:
        loop = asyncio.get_running_loop()
        wake = asyncio.Event()
        unsubscribe = (
            self.queue.on_change(lambda: _signal_event(loop, wake))
            if hasattr(self.queue, "on_change") else None
        )
        try:
            while not stop.is_set():
                wake.clear()
                busy = False
                try:
                    busy = bool(await asyncio.to_thread(self.step))
                except (OSError, ValueError, sqlite3.Error):
                    LOGGER.exception("Could not process the background loudness queue")
                if stop.is_set():
                    break
                timeout = self._wait_timeout(busy)
                await _wait_stop_or_wake(stop, wake, timeout)
        finally:
            if unsubscribe is not None:
                unsubscribe()
