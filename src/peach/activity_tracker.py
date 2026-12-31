"""轻量级请求与后台活跃度跟踪器，供闲时任务按需唤醒和降频采样。"""
from __future__ import annotations

import asyncio
from collections.abc import Callable
from threading import Lock
import time


IGNORED_PATHS = frozenset({"/healthz", "/api/result-updates"})


class ActivityTracker:
    """线程安全的活跃度计数器：记录最近请求时刻、在途请求数与唤醒订阅。"""

    def __init__(self, *, has_active_tasks: Callable[[], bool] | None = None,
                 clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._has_active_tasks = has_active_tasks
        self._lock = Lock()
        self._last_active = clock()
        self._in_flight = 0
        self._listeners: list[Callable[[], None]] = []

    def set_task_probe(self, has_active_tasks: Callable[[], bool] | None) -> None:
        with self._lock:
            self._has_active_tasks = has_active_tasks

    def touch(self) -> None:
        with self._lock:
            self._last_active = self._clock()
            listeners = list(self._listeners)
        for listener in listeners:
            listener()

    def begin_request(self) -> None:
        with self._lock:
            self._in_flight += 1
            self._last_active = self._clock()
            listeners = list(self._listeners)
        for listener in listeners:
            listener()

    def end_request(self) -> None:
        with self._lock:
            if self._in_flight > 0:
                self._in_flight -= 1
            self._last_active = self._clock()

    @property
    def last_active(self) -> float:
        with self._lock:
            return self._last_active

    @property
    def in_flight(self) -> int:
        with self._lock:
            return self._in_flight

    def has_active_tasks(self) -> bool:
        with self._lock:
            probe = self._has_active_tasks
        if probe is None:
            return False
        try:
            return bool(probe())
        except Exception:
            return False

    def idle_seconds(self) -> float:
        with self._lock:
            if self._in_flight > 0:
                return 0.0
            last = self._last_active
        return max(0.0, self._clock() - last)

    def subscribe(self, listener: Callable[[], None]) -> Callable[[], None]:
        with self._lock:
            self._listeners.append(listener)

        def unsubscribe() -> None:
            with self._lock:
                try:
                    self._listeners.remove(listener)
                except ValueError:
                    pass

        return unsubscribe

    def bind_event(self, loop: asyncio.AbstractEventLoop, event: asyncio.Event) -> Callable[[], None]:
        """订阅活跃事件，线程安全地通过事件循环置位 `event`。"""
        def wake() -> None:
            if not loop.is_closed():
                try:
                    loop.call_soon_threadsafe(event.set)
                except RuntimeError:
                    pass

        return self.subscribe(wake)


class ActivityMiddleware:
    """ASGI 中间件：记录 HTTP 请求活跃度，忽略健康检查与结果版本心跳轮询。"""

    def __init__(self, app, *, tracker: ActivityTracker, ignored_paths=IGNORED_PATHS):
        self.app = app
        self.tracker = tracker
        self.ignored_paths = frozenset(ignored_paths)

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http" or scope.get("path") in self.ignored_paths:
            await self.app(scope, receive, send)
            return
        self.tracker.begin_request()
        try:
            await self.app(scope, receive, send)
        finally:
            self.tracker.end_request()
