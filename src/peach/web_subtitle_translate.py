"""第一阶段（L2）外语字幕直译：从外挂、内封文本轨或在线英文字幕提取 WebVTT，分块调用 Peach 现有 AI 连接翻译为中文。"""
from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import threading
import weakref
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import settings_file, subtitle_search, subtitles, web_ai_library
from .ai_inference import InferenceError
from .anime_rules import parse_anime_filename
from .anime_words import SOURCE_SUBTITLE_DETECT, TAG_NO_ZH_SUB, TAG_ZH_SUB, ZH_SUBTITLE_STREAM_PATTERN
from .ffmpeg import FFmpegResolver
from .platform import translate_ledger_path
from .user_messages import UserValueError

CHUNK_SIZE = 30
CONTEXT_LINES = 2
SUPPORTED_TARGETS = {
    "zh-Hans": "Simplified Chinese",
    "zh-Hant": "Traditional Chinese",
}
_TEXT_SUBTITLE_CODECS = frozenset({"subrip", "ass", "ssa", "webvtt", "mov_text", "srt"})
_ZH_STREAM_RE = re.compile(ZH_SUBTITLE_STREAM_PATTERN, re.I)
_TIMING_RE = re.compile(r"^\d{1,2}:\d{2}(?::\d{2})?[.,]\d{3}\s*-->\s*\d{1,2}:\d{2}(?::\d{2})?[.,]\d{3}")
_EP_NUM_RE = re.compile(r"\d+")
_BRACKET_RE = re.compile(r"(\[[^\]]*\]|【[^】]*】)")
_PROBE_TIMEOUT = 20.0
_EXTRACT_TIMEOUT = 60.0
_ASR_TIMEOUT = 1800.0
_PREFERRED_ASR_MODELS = (
    "ggml-kotoba-whisper-v2.0-q5_0.bin",
    "ggml-large-v3-turbo-q5_0.bin",
)
_HALLUCINATION_RE = re.compile(
    r"^(?:" + "|".join([
        bytes.fromhex("e38194e8a696e881b4e38182e3828ae3818ce381a8e38186e38194e38196e38184e381bee38197e3819f").decode("utf-8"),
        r"thank(?:s| you) for watching.*",
        r"subtitles? by .*",
    ]) + r")[!?.。！？、\s]*$",
    re.I,
)

_CHUNK_SCHEMA = {
    "type": "object",
    "required": ["lines"],
    "additionalProperties": False,
    "properties": {
        "lines": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["i", "t"],
                "additionalProperties": False,
                "properties": {
                    "i": {"type": "integer"},
                    "t": {"type": "string"},
                },
            },
        }
    },
}

_JOBS_LOCK = threading.Lock()
_JOBS: "weakref.WeakKeyDictionary[Any, dict[int, dict[str, Any]]]" = weakref.WeakKeyDictionary()


class SubtitleTranslateError(ValueError):
    """外语字幕提取或 AI 翻译错误；带机器可读 `code`。"""

    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.code = code


def _idle_state(asset_id: int) -> dict[str, Any]:
    return {
        "asset_id": int(asset_id),
        "status": "idle",
        "phase": "idle",
        "target_language": "zh-Hans",
        "done_chunks": 0,
        "total_chunks": 0,
        "translated_cues": 0,
        "total_cues": 0,
        "fallback_cues": 0,
        "source_kind": "",
        "source_label": "",
        "provider": "",
        "model": "",
        "asr_available": _asr_available(),
        "cached": False,
        "vtt": "",
        "error": "",
        "error_code": "",
    }


def get_status(state, asset_id: int) -> dict[str, Any]:
    """读取指定资产当前的 AI 字幕翻译状态快照。"""
    with _JOBS_LOCK:
        bucket = _JOBS.get(state)
        row = bucket.get(int(asset_id)) if bucket else None
        return dict(row) if row is not None else _idle_state(asset_id)


def _update_status(state, asset_id: int, **patch: Any) -> dict[str, Any]:
    aid = int(asset_id)
    with _JOBS_LOCK:
        bucket = _JOBS.setdefault(state, {})
        row = bucket.get(aid)
        if row is None:
            row = _idle_state(aid)
            bucket[aid] = row
        row.update(patch)
        return dict(row)


def cache_path(asset_id: int, target_language: str = "zh-Hans") -> Path:
    """生成字幕的本机缓存路径（不改动原视频目录与做种文件）。"""
    lang = target_language if target_language in SUPPORTED_TARGETS else "zh-Hans"
    config = settings_file.active()
    return config.directory("state") / "generated-subtitles" / f"asset-{int(asset_id)}.{lang}.vtt"


def parse_vtt_cues(vtt_text: str) -> list[dict[str, str]]:
    """解析 WebVTT 为 cue 列表，完整保留每条 `timing` 行与文本内容。"""
    text = (vtt_text or "").replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff")
    blocks = re.split(r"\n{2,}", text.strip())
    cues: list[dict[str, str]] = []
    for block in blocks:
        lines = [line.rstrip() for line in block.split("\n")]
        if not lines:
            continue
        head = lines[0].strip()
        if head.startswith(("WEBVTT", "NOTE", "STYLE", "REGION")):
            continue
        timing_idx = -1
        for idx, line in enumerate(lines):
            if _TIMING_RE.match(line.strip()):
                timing_idx = idx
                break
        if timing_idx < 0:
            continue
        cue_id = "\n".join(lines[:timing_idx]).strip()
        timing = lines[timing_idx].strip()
        body = "\n".join(lines[timing_idx + 1:]).strip()
        if not body:
            continue
        cues.append({"id": cue_id, "timing": timing, "text": body})
    return cues


def build_vtt(cues: list[dict[str, str]], translations: dict[int, str]) -> str:
    """按原时间轴拼装 WebVTT；缺失索引时回退原文，绝不丢 cue 或错位。"""
    out = ["WEBVTT", ""]
    for idx, cue in enumerate(cues):
        if cue.get("id"):
            out.append(cue["id"])
        out.append(cue["timing"])
        text = str(translations.get(idx, "") or "").strip() or cue["text"]
        out.append(text)
        out.append("")
    return "\n".join(out)


def _is_chinese_lang(lang: str | None) -> bool:
    raw = str(lang or "").strip().casefold()
    return raw.startswith(("zh", "chi", "zho")) or raw in {"chs", "cht", "sc", "tc"}


def _lang_priority(lang: str | None) -> int:
    raw = str(lang or "").strip().casefold()
    if raw.startswith(("ja", "jpn")):
        return 0
    if raw.startswith(("en", "eng")):
        return 1
    return 2


def _extract_sidecar(state, asset_id: int) -> tuple[str, str, str] | None:
    from . import web_subtitle_tracks

    try:
        asset, rows = web_subtitle_tracks._subtitle_rows(state, asset_id)
    except Exception:
        return None
    candidates = [
        row for row in rows
        if subtitles.is_playable_format(str(row.get("format") or ""))
        and not _is_chinese_lang(row.get("language"))
    ]
    if not candidates:
        return None
    candidates.sort(key=lambda r: _lang_priority(r.get("language")))
    for row in candidates:
        data, _note = web_subtitle_tracks._subtitle_bytes(state, asset, row)
        if not data:
            continue
        try:
            vtt = subtitles.to_webvtt(data, str(row.get("format") or ""))
        except subtitles.SubtitleUndecodable:
            continue
        if parse_vtt_cues(vtt):
            label = str(row.get("name") or row.get("language") or "sidecar")
            return vtt, "sidecar", label
    return None


def _media_tools() -> tuple[str | None, str | None]:
    config = settings_file.active()
    if not config.configured:
        return None, None
    resolver = FFmpegResolver(config.directory("tools") / "ffmpeg")
    probe = resolver.ffprobe()
    ffmpeg = resolver.ffmpeg()
    return (str(probe.path) if probe else None), (str(ffmpeg.path) if ffmpeg else None)


def _select_embedded_stream(streams: list[dict[str, Any]]) -> dict[str, Any] | None:
    eligible: list[tuple[int, dict[str, Any]]] = []
    for stream in streams:
        codec = str(stream.get("codec_name") or "").strip().lower()
        if codec not in _TEXT_SUBTITLE_CODECS:
            continue
        tags = stream.get("tags") or {}
        lang = str(tags.get("language") or "").strip()
        title = str(tags.get("title") or "").strip()
        if (lang and _ZH_STREAM_RE.search(lang)) or (title and _ZH_STREAM_RE.search(title)):
            continue
        eligible.append((_lang_priority(lang), stream))
    if not eligible:
        return None
    eligible.sort(key=lambda pair: pair[0])
    return eligible[0][1]


def _extract_embedded(state, asset_row: dict[str, Any]) -> tuple[str, str, str] | None:
    from .smb_media import input_url
    from .strm import skip_background_read
    from .task_control import run as run_task_process

    raw_path = str(asset_row.get("path") or "").strip()
    if not raw_path:
        return None
    ffprobe, ffmpeg = _media_tools()
    if not ffprobe or not ffmpeg:
        return None
    local_path = str(translate_ledger_path(raw_path))
    if skip_background_read(local_path):
        return None
    media_target = input_url(local_path)
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    try:
        probe_res = run_task_process(
            [
                ffprobe, "-v", "error", "-rw_timeout", "8000000",
                "-select_streams", "s",
                "-show_entries", "stream=index,codec_name:stream_tags=language,title",
                "-of", "json", media_target,
            ],
            capture_output=True,
            timeout=_PROBE_TIMEOUT,
            creationflags=flags,
        )
        if probe_res.returncode:
            return None
        payload = json.loads(probe_res.stdout or b"{}")
    except (OSError, subprocess.SubprocessError, ValueError):
        return None

    chosen = _select_embedded_stream(list(payload.get("streams") or ()))
    if chosen is None or chosen.get("index") is None:
        return None
    stream_idx = int(chosen["index"])
    try:
        ext_res = run_task_process(
            [
                ffmpeg, "-v", "error", "-rw_timeout", "8000000",
                "-i", media_target,
                "-map", f"0:{stream_idx}",
                "-f", "webvtt", "pipe:1",
            ],
            capture_output=True,
            timeout=_EXTRACT_TIMEOUT,
            creationflags=flags,
        )
        if ext_res.returncode:
            return None
        vtt = ext_res.stdout.decode("utf-8", errors="replace")
    except (OSError, subprocess.SubprocessError):
        return None
    if not parse_vtt_cues(vtt):
        return None
    tags = chosen.get("tags") or {}
    label_parts = [str(tags.get("language") or "").strip(), str(tags.get("title") or "").strip()]
    label = " · ".join(part for part in label_parts if part) or f"track #{stream_idx}"
    return vtt, "embedded", label


def _episode_number(text: str | None) -> str:
    if not text:
        return ""
    match = _EP_NUM_RE.search(str(text))
    return str(int(match.group(0))) if match else ""


def _pick_online_result(results: list[dict[str, Any]], episode_num: str) -> dict[str, Any] | None:
    if not results:
        return None
    if episode_num:
        ep_pat = re.compile(rf"(?<!\d)0*{re.escape(episode_num)}(?!\d)")
        for row in results:
            if ep_pat.search(str(row.get("title") or "")):
                return row
    return results[0]


def _online_queries(asset_row: dict[str, Any], query_hint: str) -> tuple[list[str], str]:
    name = str(asset_row.get("name") or "")
    info = parse_anime_filename(name, path=asset_row.get("path"))
    ep_num = _episode_number(info.episode)
    raw_candidates = [
        query_hint.strip(),
        str(info.series or "").strip(),
        str(asset_row.get("original_title") or "").strip(),
        str(asset_row.get("series") or "").strip(),
        str(info.title or "").strip(),
        name.rsplit(".", 1)[0].strip(),
    ]
    seen: set[str] = set()
    queries: list[str] = []
    for raw in raw_candidates:
        if not raw:
            continue
        cleaned = _BRACKET_RE.sub(" ", raw)
        cleaned = re.sub(r"\s+", " ", cleaned).strip(" -_—–·.")
        if len(cleaned) < 3:
            continue
        key = cleaned.casefold()
        if key not in seen:
            seen.add(key)
            queries.append(cleaned)
    return queries, ep_num


def _extract_online_en(asset_row: dict[str, Any], query_hint: str) -> tuple[str, str, str] | None:
    queries, ep_num = _online_queries(asset_row, query_hint)
    for query in queries:
        try:
            payload = subtitle_search.search(query, offset=0, language="en")
        except subtitle_search.SubtitleSearchError:
            continue
        picked = _pick_online_result(list(payload.get("results") or ()), ep_num)
        if not picked:
            continue
        sub_id = str(picked.get("id") or "")
        try:
            file_rows = list(subtitle_search.files(sub_id, language="en").get("files") or ())
            if not file_rows:
                continue
            vtt = subtitle_search.load(sub_id, int(file_rows[0]["index"]), language="en")
        except (subtitle_search.SubtitleSearchError, subtitles.SubtitleUndecodable, KeyError, ValueError):
            continue
        if parse_vtt_cues(vtt):
            return vtt, "online_en", str(picked.get("title") or query)
    return None


def _whisper_tools() -> tuple[str | None, Path | None, Path | None]:
    """定位外置 `whisper-cli.exe`、语音模型与 Silero VAD 模型（位于 `<data_root>/tools/whisper/`）。"""
    config = settings_file.active()
    if not config.configured:
        return None, None, None
    root = config.directory("tools") / "whisper"
    cli_name = "whisper-cli.exe" if os.name == "nt" else "whisper-cli"
    cli_path = next(
        (cand for cand in (root / cli_name, root / "Release" / cli_name, root / "bin" / cli_name) if cand.is_file()),
        None,
    )
    models_dir = root / "models"
    model_path: Path | None = None
    vad_path: Path | None = None
    if models_dir.is_dir():
        for name in _PREFERRED_ASR_MODELS:
            cand = models_dir / name
            if cand.is_file():
                model_path = cand
                break
        if model_path is None:
            fallback_models = sorted(
                p for p in models_dir.glob("ggml-*.bin")
                if p.is_file() and "silero" not in p.name.casefold() and "vad" not in p.name.casefold()
            )
            model_path = fallback_models[0] if fallback_models else None
        vad_candidates = sorted(p for p in models_dir.glob("ggml-silero-*.bin") if p.is_file())
        vad_path = vad_candidates[0] if vad_candidates else None
    return (str(cli_path) if cli_path else None), model_path, vad_path


def _asr_available() -> bool:
    try:
        cli_path, model_path, _vad = _whisper_tools()
        return bool(cli_path and model_path)
    except Exception:
        return False


def _clean_asr_vtt(vtt_text: str) -> str:
    """剔除 Whisper 常见的片尾幻觉套话与连续重复 3 次以上的相同短句。"""
    cues = parse_vtt_cues(vtt_text)
    cleaned: list[dict[str, str]] = []
    last_norm = ""
    repeat_count = 0
    for cue in cues:
        text = cue["text"].strip()
        if not text or _HALLUCINATION_RE.match(text):
            continue
        norm = re.sub(r"[\s。、,.!?！？「」『』()（）\-—~〜]+", "", text).casefold()
        if not norm:
            continue
        if norm == last_norm:
            repeat_count += 1
            if repeat_count >= 3:
                continue
        else:
            last_norm = norm
            repeat_count = 1
        cleaned.append(cue)
    return build_vtt(cleaned, {}) if cleaned else ""


def _extract_local_asr(
    asset_row: dict[str, Any],
    *,
    on_phase: Callable[[str], None] | None = None,
) -> tuple[str, str, str] | None:
    """用外置 `whisper-cli` + Silero VAD 在本地识别生肉日语语音并生成 WebVTT。"""
    from .smb_media import input_url
    from .strm import skip_background_read
    from .task_control import run as run_task_process

    raw_path = str(asset_row.get("path") or "").strip()
    if not raw_path:
        return None
    cli_path, model_path, vad_path = _whisper_tools()
    _ffprobe, ffmpeg = _media_tools()
    if not cli_path or not model_path or not ffmpeg:
        return None
    local_path = str(translate_ledger_path(raw_path))
    if skip_background_read(local_path):
        return None
    if on_phase is not None:
        on_phase("transcribing")

    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    threads = str(max(2, min(16, (os.cpu_count() or 4) // 2)))
    with tempfile.TemporaryDirectory(prefix="peach-asr-") as tmp_dir:
        tmp = Path(tmp_dir)
        wav_path = tmp / "audio.wav"
        out_prefix = tmp / "asr"
        try:
            ext = run_task_process(
                [
                    ffmpeg, "-v", "error", "-y", "-rw_timeout", "8000000",
                    "-i", input_url(local_path),
                    "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le",
                    str(wav_path),
                ],
                capture_output=True,
                timeout=_EXTRACT_TIMEOUT * 5,
                creationflags=flags,
            )
            if ext.returncode or not wav_path.is_file():
                return None
            cmd = [
                cli_path, "-m", str(model_path), "-f", str(wav_path),
                "-l", "ja", "-t", threads, "-nth", "0.6", "-mc", "0",
                "-ovtt", "-of", str(out_prefix),
            ]
            if vad_path is not None:
                cmd.extend(["--vad", "-vm", str(vad_path)])
            asr = run_task_process(
                cmd,
                capture_output=True,
                timeout=_ASR_TIMEOUT,
                creationflags=flags,
            )
            vtt_file = Path(f"{out_prefix}.vtt")
            if asr.returncode or not vtt_file.is_file():
                return None
            cleaned_vtt = _clean_asr_vtt(vtt_file.read_text(encoding="utf-8", errors="replace"))
        except (OSError, subprocess.SubprocessError):
            return None
    if not cleaned_vtt or not parse_vtt_cues(cleaned_vtt):
        return None
    return cleaned_vtt, "local_asr", model_path.name


def _load_asset_row(state, asset_id: int) -> dict[str, Any]:
    with state.database.read_connection() as conn:
        row = conn.execute(
            "SELECT id, name, path, code, series, catalog_title, original_title "
            "FROM asset WHERE id=? AND medium='video' AND disposal IS NULL",
            (int(asset_id),),
        ).fetchone()
    if row is None:
        raise SubtitleTranslateError("asset_not_found", "Asset not found")
    return dict(row)


def extract_foreign_vtt(
    state,
    asset_id: int,
    *,
    query_hint: str = "",
    on_phase: Callable[[str], None] | None = None,
) -> tuple[str, str, str]:
    """按四级优先级提取外语 WebVTT：同目录外挂 → 内封文本轨 → SubtitleCat 英文字幕 → 本地 Whisper ASR。"""
    asset_row = _load_asset_row(state, asset_id)
    for extractor in (
        lambda: _extract_sidecar(state, asset_id),
        lambda: _extract_embedded(state, asset_row),
        lambda: _extract_online_en(asset_row, query_hint),
        lambda: _extract_local_asr(asset_row, on_phase=on_phase),
    ):
        found = extractor()
        if found is not None:
            return found
    raise SubtitleTranslateError("no_foreign_subtitle", "No foreign subtitle track found")


def _parse_chunk_lines(data: dict[str, Any], valid_indices: set[int]) -> dict[int, str]:
    raw_lines = data.get("lines")
    if not isinstance(raw_lines, list):
        raise InferenceError("invalid_output")
    parsed: dict[int, str] = {}
    for row in raw_lines:
        if not isinstance(row, dict):
            continue
        idx = row.get("i")
        text = row.get("t")
        if isinstance(idx, int) and idx in valid_indices and isinstance(text, str) and text.strip():
            parsed[idx] = text.strip()
    if not parsed:
        raise InferenceError("invalid_output")
    return parsed


def _translate_batch(
    request,
    batch: list[tuple[int, str]],
    context: list[str],
    target_language: str,
) -> tuple[dict[int, str], int]:
    """翻译一批字幕 cue；遇拒答或格式异常且批大小 > 5 时自动折半重试一次，仍失败则回退原文。"""
    lang_label = SUPPORTED_TARGETS.get(target_language, SUPPORTED_TARGETS["zh-Hans"])
    instructions = (
        f"You are a professional subtitle translator. Translate each subtitle line into natural {lang_label}. "
        "Keep proper nouns consistent, preserve line breaks where appropriate, and keep each line concise. "
        'Return JSON {"lines":[{"i": <index>, "t": "<translated text>"}, ...]} covering every input index.'
    )
    payload = json.dumps(
        {
            "context": context[-CONTEXT_LINES:],
            "lines": [{"i": idx, "t": text} for idx, text in batch],
        },
        ensure_ascii=False,
    )
    valid_indices = {idx for idx, _text in batch}
    try:
        result = request(payload, None, _CHUNK_SCHEMA, instructions=instructions)
        return _parse_chunk_lines(result.data, valid_indices), 0
    except InferenceError as exc:
        if exc.code in {"auth", "quota", "rate_limit"}:
            raise
        if len(batch) > 5:
            mid = len(batch) // 2
            left_map, left_fb = _translate_batch(request, batch[:mid], context, target_language)
            left_ctx = [left_map.get(i, txt) for i, txt in batch[:mid]]
            right_map, right_fb = _translate_batch(request, batch[mid:], context + left_ctx, target_language)
            return {**left_map, **right_map}, left_fb + right_fb
        return {idx: text for idx, text in batch}, len(batch)


def _mark_asset_zh_subtitle(state, asset_id: int) -> None:
    with state.database.write_transaction() as conn:
        conn.execute(
            "DELETE FROM asset_tag WHERE asset_id=? AND tag=? AND source=?",
            (int(asset_id), TAG_NO_ZH_SUB, SOURCE_SUBTITLE_DETECT),
        )
        conn.execute(
            "INSERT OR IGNORE INTO asset_tag (asset_id, tag, confidence, source) VALUES (?, ?, ?, ?)",
            (int(asset_id), TAG_ZH_SUB, 0.9, SOURCE_SUBTITLE_DETECT),
        )


def _run_translation(
    state,
    asset_id: int,
    *,
    target_language: str,
    provider: str | None,
    query_hint: str,
) -> None:
    aid = int(asset_id)
    try:
        _update_status(state, aid, status="running", phase="extracting", error="", error_code="")
        try:
            chosen_provider, request = web_ai_library.task_request(
                state, "translate", provider, prompt_scope="translate",
            )
        except UserValueError as exc:
            raise SubtitleTranslateError("no_ai_configured", str(exc)) from exc

        source_vtt, source_kind, source_label = extract_foreign_vtt(
            state,
            aid,
            query_hint=query_hint,
            on_phase=lambda phase: _update_status(state, aid, phase=phase),
        )
        cues = parse_vtt_cues(source_vtt)
        if not cues:
            raise SubtitleTranslateError("no_foreign_subtitle", "Empty subtitle source")

        chunks = [
            [(idx, cues[idx]["text"]) for idx in range(start, min(start + CHUNK_SIZE, len(cues)))]
            for start in range(0, len(cues), CHUNK_SIZE)
        ]
        _update_status(
            state,
            aid,
            phase="translating",
            provider=chosen_provider,
            source_kind=source_kind,
            source_label=source_label,
            done_chunks=0,
            total_chunks=len(chunks),
            translated_cues=0,
            total_cues=len(cues),
            fallback_cues=0,
        )

        translations: dict[int, str] = {}
        context: list[str] = []
        fallback_total = 0
        for done, batch in enumerate(chunks, start=1):
            batch_map, fallback_count = _translate_batch(request, batch, context, target_language)
            translations.update(batch_map)
            fallback_total += fallback_count
            context = [batch_map.get(i, txt) for i, txt in batch[-CONTEXT_LINES:]]
            _update_status(
                state,
                aid,
                done_chunks=done,
                translated_cues=len(translations),
                fallback_cues=fallback_total,
            )

        out_vtt = build_vtt(cues, translations)
        target_file = cache_path(aid, target_language)
        target_file.parent.mkdir(parents=True, exist_ok=True)
        target_file.write_text(out_vtt, encoding="utf-8")
        _mark_asset_zh_subtitle(state, aid)
        _update_status(
            state,
            aid,
            status="complete",
            phase="complete",
            cached=False,
            vtt=out_vtt,
            done_chunks=len(chunks),
            translated_cues=len(translations),
            fallback_cues=fallback_total,
        )
    except SubtitleTranslateError as exc:
        _update_status(state, aid, status="failed", phase="failed", error=str(exc), error_code=exc.code)
    except InferenceError as exc:
        _update_status(state, aid, status="failed", phase="failed", error=f"ai:{exc.code}", error_code=f"ai_{exc.code}")
    except Exception as exc:  # noqa: BLE001 - 后台线程异常记入任务状态供前端展示
        _update_status(state, aid, status="failed", phase="failed", error=str(exc), error_code="failed")


def start_translation(
    state,
    asset_id: int,
    *,
    target_language: str = "zh-Hans",
    provider: str | None = None,
    force: bool = False,
    query_hint: str = "",
) -> dict[str, Any]:
    """启动异步外语字幕直译任务；命中缓存且未传 `force` 时直接返回完成结果。"""
    aid = int(asset_id)
    lang = target_language if target_language in SUPPORTED_TARGETS else "zh-Hans"
    if not force:
        cached_file = cache_path(aid, lang)
        if cached_file.is_file():
            try:
                vtt = cached_file.read_text(encoding="utf-8")
            except OSError:
                vtt = ""
            if vtt and parse_vtt_cues(vtt):
                cues_count = len(parse_vtt_cues(vtt))
                return _update_status(
                    state,
                    aid,
                    status="complete",
                    phase="complete",
                    target_language=lang,
                    cached=True,
                    source_kind="cache",
                    source_label=cached_file.name,
                    translated_cues=cues_count,
                    total_cues=cues_count,
                    vtt=vtt,
                    error="",
                    error_code="",
                )

    with _JOBS_LOCK:
        bucket = _JOBS.setdefault(state, {})
        current = bucket.get(aid)
        if current is not None and current.get("status") == "running":
            return dict(current)
        initial = {
            **_idle_state(aid),
            "status": "running",
            "phase": "extracting",
            "target_language": lang,
        }
        bucket[aid] = initial

    threading.Thread(
        target=_run_translation,
        kwargs={
            "state": state,
            "asset_id": aid,
            "target_language": lang,
            "provider": provider or None,
            "query_hint": query_hint,
        },
        daemon=True,
        name=f"peach-sub-translate-{aid}",
    ).start()
    return dict(initial)
