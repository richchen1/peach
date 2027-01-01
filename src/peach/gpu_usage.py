"""Windows GPU 引擎计数器；没有可读取计数器的平台不报告零占用。"""
from __future__ import annotations

import ctypes
import math
import os
import re
import sys
from ctypes import wintypes


def unavailable_reason(name, **params):
    """读不到 GPU 占用的原因（ADR-0159）：`labels.gpuUsage.<名字>`。"""
    return {'code': 'labels.gpuUsage.' + name, 'params': params}


class _CounterValue(ctypes.Union):
    _fields_ = [('number', ctypes.c_double), ('large', ctypes.c_longlong)]


class _FormattedCounter(ctypes.Structure):
    _fields_ = [('status', wintypes.DWORD), ('value', _CounterValue)]


class _CounterItem(ctypes.Structure):
    _fields_ = [('name', wintypes.LPWSTR), ('formatted', _FormattedCounter)]


class GpuCounters:
    def __init__(self):
        self.dll = None
        self.query = ctypes.c_void_p()
        self.counter = ctypes.c_void_p()
        self.vram_counter = ctypes.c_void_p()
        self.collected = False
        self.error = unavailable_reason('noCounters')
        self._last_vram = (None, 'unavailable', self.error)
        if sys.platform == 'darwin':
            self.error = unavailable_reason('macos')
            self._last_vram = (None, 'unavailable', self.error)
        if os.name != 'nt':
            return
        try:
            self.dll = ctypes.WinDLL('pdh')
        except OSError:
            self.error = unavailable_reason('windowsComponent')
            self._last_vram = (None, 'unavailable', self.error)
            return
        self.dll.PdhOpenQueryW.argtypes = (wintypes.LPCWSTR, ctypes.c_size_t, ctypes.POINTER(ctypes.c_void_p))
        self.dll.PdhAddEnglishCounterW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR, ctypes.c_size_t,
                                                  ctypes.POINTER(ctypes.c_void_p))
        self.dll.PdhCollectQueryData.argtypes = (ctypes.c_void_p,)
        self.dll.PdhGetFormattedCounterArrayW.argtypes = (
            ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
            ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p)
        self.dll.PdhCloseQuery.argtypes = (ctypes.c_void_p,)
        for name in ('PdhOpenQueryW', 'PdhAddEnglishCounterW', 'PdhCollectQueryData',
                     'PdhGetFormattedCounterArrayW', 'PdhCloseQuery'):
            getattr(self.dll, name).restype = wintypes.DWORD
        code = self.dll.PdhOpenQueryW(None, 0, ctypes.byref(self.query))
        if not code:
            code = self.dll.PdhAddEnglishCounterW(
                self.query, r'\GPU Engine(*)\Utilization Percentage', 0, ctypes.byref(self.counter))
        self.error = unavailable_reason('openFailed', code=f'0x{code:08x}') if code else ''
        if code:
            self._last_vram = (None, 'unavailable', self.error)
            self.close()
            return
        vram_code = self.dll.PdhAddEnglishCounterW(
            self.query, r'\GPU Process Memory(*)\Dedicated Usage', 0, ctypes.byref(self.vram_counter))
        if vram_code:
            self.vram_counter = ctypes.c_void_p()
            self._last_vram = (None, 'unavailable', unavailable_reason('noCounters'))
        else:
            self._last_vram = (None, 'sampling', unavailable_reason('waiting'))

    def _read_array(self, counter, fmt):
        size, count = wintypes.DWORD(), wintypes.DWORD()
        code = self.dll.PdhGetFormattedCounterArrayW(
            counter, fmt, ctypes.byref(size), ctypes.byref(count), None)
        if code != 0x800007D2:
            return None, 'unavailable', unavailable_reason('detailMissing', code=f'0x{code:08x}')
        buffer = ctypes.create_string_buffer(size.value)
        code = self.dll.PdhGetFormattedCounterArrayW(
            counter, fmt, ctypes.byref(size), ctypes.byref(count), buffer)
        if code:
            return None, 'unavailable', unavailable_reason('detailFailed', code=f'0x{code:08x}')
        return (ctypes.cast(buffer, ctypes.POINTER(_CounterItem)), count.value), 'ready', ''

    def _sample_vram_counter(self):
        vram_counter = getattr(self, 'vram_counter', None)
        if vram_counter is None or not vram_counter.value:
            return None, 'unavailable', unavailable_reason('noCounters')
        raw, state, error = self._read_array(vram_counter, 0x400)
        if raw is None:
            return None, state, error
        items, total = raw
        vram: dict[int, int] = {}
        for index in range(total):
            item = items[index]
            if item.formatted.status not in (0, 1):
                continue
            match = re.match(r'pid_(\d+)_', item.name or '')
            if match and item.formatted.value.large >= 0:
                pid = int(match[1])
                vram[pid] = vram.get(pid, 0) + int(item.formatted.value.large)
        return vram, 'ready', ''

    def sample(self):
        if self.error:
            self._last_vram = (None, 'unavailable', self.error)
            return None, 'unavailable', self.error
        code = self.dll.PdhCollectQueryData(self.query)
        if code:
            reason = unavailable_reason('collectFailed', code=f'0x{code:08x}')
            self._last_vram = (None, 'unavailable', reason)
            return None, 'unavailable', reason
        if not self.collected:
            self.collected = True
            vram_counter = getattr(self, 'vram_counter', None)
            if vram_counter is not None and vram_counter.value:
                self._last_vram = (None, 'sampling', unavailable_reason('waiting'))
            return None, 'sampling', unavailable_reason('waiting')
        raw, state, error = self._read_array(self.counter, 0x200)
        if raw is None:
            return None, state, error
        items, total = raw
        result = {}
        for index in range(total):
            item = items[index]
            if item.formatted.status not in (0, 1):
                continue
            match = re.match(r'pid_(\d+)_(.*)', item.name or '')
            if match and math.isfinite(item.formatted.value.number):
                result.setdefault(int(match[1]), {})[match[2]] = max(0.0, item.formatted.value.number)
        vram_counter = getattr(self, 'vram_counter', None)
        if vram_counter is not None and vram_counter.value:
            self._last_vram = self._sample_vram_counter()
        return result, 'ready', ''

    def sample_vram(self):
        if self.error:
            return None, 'unavailable', self.error
        return getattr(self, '_last_vram', (None, 'unavailable', unavailable_reason('noCounters')))

    def close(self):
        if self.dll is not None and self.query.value:
            self.dll.PdhCloseQuery(self.query)
            self.query = ctypes.c_void_p()
