"""AI 视频去码（Lada CLI）的配置、队列、进度解析与单视频执行流水线。"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import time
import uuid
from collections.abc import Callable
from pathlib import Path, PureWindowsPath

from filelock import FileLock

from . import media_io, media_probe, scan, settings_file, subtitles
from .catalog_rules import VIDEO_EXTENSIONS
from .catalog_vocabulary import DEMOSAIC_OUTPUT_SUFFIX
from .fsutil import atomic_write_text
from .platform import is_windows_path, resolve_root, translate_ledger_path
from .scan_timings import ScanTimings
from .smb_media import is_address as is_smb_address, resolve as resolve_smb
from .task_control import Cancelled, committing, run as run_task_process
from .task_resources import media_input
from .user_messages import UserValueError

LOGGER = logging.getLogger(__name__)

SETTINGS_FILE = "demosaic.json"
QUEUE_FILE = "demosaic-queue.json"

PRESET_CHOICES = ("standard", "fast")
ENCODER_CHOICES = ("amf", "auto", "nvenc", "qsv", "cpu")
DETECTION_MODELS: dict[str, str] = {
    "rfdetr-v6": "rfdetr-v6.pt",
    "rfdetr-vr-v1": "rfdetr-vr-v1.pt",
    "lada-yolo-v4": "lada_mosaic_detection_model_v4_fast.pt",
    "v4-accurate": "lada_mosaic_detection_model_v4_accurate.pt",
    "v4-fast": "lada_mosaic_detection_model_v4_fast.pt",
    "v3.1-accurate": "lada_mosaic_detection_model_v3.1_accurate.pt",
}
JASNA_DETECTION_MODEL_CHOICES = ("rfdetr-v6", "rfdetr-vr-v1", "lada-yolo-v4")
LADA_DETECTION_MODEL_CHOICES = ("v4-accurate", "v4-fast", "v3.1-accurate")
DETECTION_MODEL_CHOICES = (*JASNA_DETECTION_MODEL_CHOICES, *LADA_DETECTION_MODEL_CHOICES)
DEFAULT_DETECTION_MODEL = "v4-accurate"
DEFAULT_DETECTION_THRESHOLD = 0.35
DEFAULT_SUFFIX = DEMOSAIC_OUTPUT_SUFFIX

DEFAULT_SETTINGS: dict[str, object] = {
    "cli_path": "",
    "temp_dir": "",
    "output_dir": "",
    "preset": "standard",
    "encoder": "amf",
    "detection_model": DEFAULT_DETECTION_MODEL,
    "detection_threshold": DEFAULT_DETECTION_THRESHOLD,
    "output_suffix": DEFAULT_SUFFIX,
    "copy_subtitles": True,
}

ILLEGAL_SUFFIX_CHARS = frozenset('<>:"/\\|?*')

DETECTION_MODEL = DETECTION_MODELS["v4-fast"]
RESTORATION_MODEL = "lada_mosaic_restoration_model_generic_v1.2.pth"

PROGRESS_RE = re.compile(
    r"Processing video:\s*(\d+)%\|.*?Processed:\s*([\d:]+)\s*\((\d+)f\)"
    r"\s*\|\s*Remaining:\s*([^\s|]+)(?:\s*\((\d+)f\))?\s*\|\s*Speed:\s*([\d.?]+)"
)
AUDIO_MUX_MARKER = "Processing audio"

COPY_IDLE_SECONDS = 300.0
PROCESS_IDLE_SECONDS = 600.0
VERIFY_TIMEOUT_SECONDS = 60.0
STAGE_TIMEOUT_SECONDS = 300.0
SIDECAR_TIMEOUT_SECONDS = 60.0

MIN_DISK_BYTES = 6 << 30
DISK_OVERHEAD_BYTES = 2 << 30
DURATION_DRIFT_RATIO = 0.10
MIN_OUTPUT_DURATION = 1.0


def _settings_path(state_root: Path) -> Path:
    return Path(state_root) / SETTINGS_FILE


def _queue_path(state_root: Path) -> Path:
    return Path(state_root) / QUEUE_FILE


def engine_kind(cli_path: str) -> str:
    """根据可执行文件名识别引擎类型：`jasna` 或 `lada`。"""
    stem = Path(str(cli_path or "").strip()).stem.lower()
    return "jasna" if stem.startswith("jasna") else "lada"


def detect_cli_path() -> str:
    """探测同级 `jasna-poc/jasna.exe` 或 `lada-poc/.venv/Scripts/lada-cli.exe`。"""
    repo_parent = Path(__file__).resolve().parents[3]
    candidates = (
        repo_parent / "jasna-poc" / "jasna.exe",
        repo_parent / "jasna-poc" / "jasna",
        repo_parent / "lada-poc" / ".venv" / "Scripts" / "lada-cli.exe",
        repo_parent / "lada-poc" / ".venv" / "bin" / "lada-cli",
    )
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return ""


def derive_weights_dir(cli_path: str) -> str:
    """从 `cli_path` 向上查找 `model_weights` 目录，找不到时回落到 `LADA_MODEL_WEIGHTS_DIR`。"""
    raw = str(cli_path or "").strip()
    if raw:
        try:
            start = Path(raw).expanduser().resolve()
        except OSError:
            start = Path(raw).expanduser()
        for parent in (start.parent, *start.parents):
            candidate = parent / "model_weights"
            if candidate.is_dir():
                return str(candidate)
    env_dir = os.environ.get("LADA_MODEL_WEIGHTS_DIR", "").strip()
    return env_dir


def derive_repo_root(cli_path: str) -> Path:
    """从 `cli_path` 向上查找 Lada 仓库根目录（含 `model_weights` 或 `pyproject.toml`）。"""
    raw = str(cli_path or "").strip()
    start = Path(raw).expanduser()
    try:
        resolved = start.resolve()
    except OSError:
        resolved = start
    for parent in (resolved.parent, *resolved.parents):
        if (parent / "model_weights").is_dir() or (parent / "pyproject.toml").is_file():
            return parent
    return resolved.parent


def available_detection_models(weights_dir: str, *, kind: str = "") -> list[str]:
    """返回权重目录中已存在的检测模型名称。"""
    if not weights_dir:
        return []
    root = Path(weights_dir)
    if kind == "jasna":
        pool = JASNA_DETECTION_MODEL_CHOICES
    elif kind == "lada":
        pool = LADA_DETECTION_MODEL_CHOICES
    else:
        pool = DETECTION_MODEL_CHOICES
    return [name for name in pool if (root / DETECTION_MODELS[name]).is_file()]


def resolve_detection_model(weights_dir: str, preferred: str, *, kind: str = "") -> str:
    """优先使用已安装的指定检测模型，缺失时回退到其他已安装模型。"""
    available = available_detection_models(weights_dir, kind=kind)
    if preferred in available:
        return preferred
    if available:
        return available[0]
    if kind == "jasna":
        return "rfdetr-v6"
    return preferred if preferred in DETECTION_MODELS else DEFAULT_DETECTION_MODEL


def weights_ready(weights_dir: str) -> bool:
    """检查至少一个检测模型与修复模型权重文件是否已存在。"""
    if not weights_dir:
        return False
    root = Path(weights_dir)
    return bool(available_detection_models(weights_dir)) and (root / RESTORATION_MODEL).is_file()


def _validate_suffix(value: object) -> str:
    if not isinstance(value, str):
        raise UserValueError("errors.demosaic.invalidSuffix")
    text = value.strip()
    if not text or text in (".", ".."):
        raise UserValueError("errors.demosaic.invalidSuffix")
    if text.endswith((".", " ")):
        raise UserValueError("errors.demosaic.invalidSuffix")
    if any(char in ILLEGAL_SUFFIX_CHARS or ord(char) < 32 for char in text):
        raise UserValueError("errors.demosaic.invalidSuffix")
    return text


def validate_patch(patch: dict) -> dict:
    """校验并规范化设置补丁（支持部分或全部 6 个字段）。"""
    if not isinstance(patch, dict):
        raise UserValueError("errors.demosaic.invalidPath", {"field": "settings"})
    clean: dict[str, object] = {}
    if "cli_path" in patch:
        value = patch["cli_path"]
        if not isinstance(value, str):
            raise UserValueError("errors.demosaic.invalidPath", {"field": "cli_path"})
        clean["cli_path"] = value.strip()
    if "temp_dir" in patch:
        value = patch["temp_dir"]
        if not isinstance(value, str):
            raise UserValueError("errors.demosaic.invalidPath", {"field": "temp_dir"})
        clean["temp_dir"] = value.strip()
    if "output_dir" in patch:
        value = patch["output_dir"]
        if not isinstance(value, str):
            raise UserValueError("errors.demosaic.invalidPath", {"field": "output_dir"})
        clean["output_dir"] = value.strip()
    if "preset" in patch:
        value = patch["preset"]
        if value not in PRESET_CHOICES:
            raise UserValueError("errors.demosaic.invalidPreset",
                                 {"choices": "/".join(PRESET_CHOICES)})
        clean["preset"] = value
    if "encoder" in patch:
        value = patch["encoder"]
        if value not in ENCODER_CHOICES:
            raise UserValueError("errors.demosaic.invalidEncoder",
                                 {"choices": "/".join(ENCODER_CHOICES)})
        clean["encoder"] = value
    if "detection_model" in patch:
        value = patch["detection_model"]
        if value not in DETECTION_MODEL_CHOICES:
            raise UserValueError("errors.demosaic.invalidDetectionModel",
                                 {"choices": "/".join(DETECTION_MODEL_CHOICES)})
        clean["detection_model"] = value
    if "detection_threshold" in patch:
        value = patch["detection_threshold"]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise UserValueError("errors.demosaic.invalidDetectionThreshold")
        numeric = float(value)
        if not 0.1 <= numeric <= 0.9:
            raise UserValueError("errors.demosaic.invalidDetectionThreshold")
        clean["detection_threshold"] = round(numeric, 2)
    if "output_suffix" in patch:
        clean["output_suffix"] = _validate_suffix(patch["output_suffix"])
    if "copy_subtitles" in patch:
        value = patch["copy_subtitles"]
        if not isinstance(value, bool):
            raise UserValueError("errors.demosaic.invalidCopySubtitles")
        clean["copy_subtitles"] = value
    return clean


def _normalize_loaded(payload: object) -> dict[str, object]:
    merged = dict(DEFAULT_SETTINGS)
    if not isinstance(payload, dict):
        return merged
    for key in ("cli_path", "temp_dir", "output_dir"):
        if isinstance(payload.get(key), str):
            merged[key] = payload[key].strip()
    if payload.get("preset") in PRESET_CHOICES:
        merged["preset"] = payload["preset"]
    if payload.get("encoder") in ENCODER_CHOICES:
        merged["encoder"] = payload["encoder"]
    if payload.get("detection_model") in DETECTION_MODEL_CHOICES:
        merged["detection_model"] = payload["detection_model"]
    threshold = payload.get("detection_threshold")
    if not isinstance(threshold, bool) and isinstance(threshold, (int, float)):
        if 0.1 <= float(threshold) <= 0.9:
            merged["detection_threshold"] = round(float(threshold), 2)
    if isinstance(payload.get("output_suffix"), str):
        try:
            merged["output_suffix"] = _validate_suffix(payload["output_suffix"])
        except UserValueError:
            pass
    if isinstance(payload.get("copy_subtitles"), bool):
        merged["copy_subtitles"] = payload["copy_subtitles"]
    return merged


def load_settings(state_root: Path) -> dict[str, object]:
    """从 `state_root/demosaic.json` 读取去码设置，缺失或损坏时回退默认值。"""
    try:
        raw = json.loads(_settings_path(state_root).read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, ValueError):
        return dict(DEFAULT_SETTINGS)
    return _normalize_loaded(raw)


def save_settings(state_root: Path, patch: dict) -> dict[str, object]:
    """校验补丁并原子写回 `state_root/demosaic.json`，返回更新后的完整设置。"""
    clean = validate_patch(patch)
    path = _settings_path(state_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    with FileLock(str(path) + ".lock", timeout=5):
        current = load_settings(state_root)
        updated = {**current, **clean}
        atomic_write_text(path, json.dumps(updated, ensure_ascii=False, indent=2) + "\n")
    return updated


def resolve_temp_dir(settings: dict[str, object], state_root: Path) -> str:
    configured = str(settings.get("temp_dir") or "").strip()
    if configured:
        return configured
    return str(Path(state_root) / "demosaic-tmp")


def _disk_usage_for(path_text: str) -> tuple[int, int]:
    probe = Path(path_text).expanduser()
    try:
        for candidate in (probe, *probe.parents):
            if candidate.exists():
                usage = shutil.disk_usage(candidate)
                return int(usage.free), int(usage.total)
    except OSError:
        return 0, 0
    return 0, 0


def _free_bytes_for(path_text: str) -> int:
    return _disk_usage_for(path_text)[0]


def _dir_size_bytes(directory: Path) -> int:
    total = 0
    stack = [directory]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(Path(entry.path))
                        else:
                            total += int(entry.stat(follow_symlinks=False).st_size)
                    except OSError:
                        continue
        except OSError:
            continue
    return total


def temp_disk_usage(
    settings: dict[str, object], state_root: Path,
    active_work_dir: Path | str | None = None,
) -> dict[str, object]:
    """返回去码临时目录的使用量、可用空间与总容量。"""
    resolved = resolve_temp_dir(settings, state_root)
    free_bytes, total_bytes = _disk_usage_for(resolved)
    used_bytes = 0
    if active_work_dir:
        used_bytes = _dir_size_bytes(Path(active_work_dir))
    else:
        root = Path(resolved).expanduser()
        try:
            if root.is_dir():
                for child in root.iterdir():
                    if child.name.startswith("job-") and child.is_dir():
                        used_bytes += _dir_size_bytes(child)
        except OSError:
            pass
    return {
        "path": resolved,
        "used_bytes": used_bytes,
        "free_bytes": free_bytes,
        "total_bytes": total_bytes,
    }


def settings_status(settings: dict[str, object], state_root: Path) -> dict[str, object]:
    """计算引擎与临时目录的当前状态摘要。"""
    cli_path = str(settings.get("cli_path") or "").strip()
    kind = engine_kind(cli_path) if cli_path else ""
    cli_exists = bool(cli_path) and Path(cli_path).expanduser().is_file()
    weights_dir = derive_weights_dir(cli_path)
    ready = weights_ready(weights_dir)
    resolved_temp = resolve_temp_dir(settings, state_root)
    output_dir = str(settings.get("output_dir") or "").strip()
    return {
        "configured": cli_exists and ready,
        "engine_kind": kind,
        "cli_exists": cli_exists,
        "weights_dir": weights_dir,
        "weights_ready": ready,
        "available_detection_models": available_detection_models(weights_dir, kind=kind),
        "resolved_temp_dir": resolved_temp,
        "temp_free_bytes": _free_bytes_for(resolved_temp),
        "output_free_bytes": _free_bytes_for(output_dir) if output_dir else 0,
        "detected_cli_path": detect_cli_path(),
    }


def required_disk_bytes(source_size: int, *, min_bytes: int = MIN_DISK_BYTES,
                        overhead_bytes: int = DISK_OVERHEAD_BYTES) -> int:
    return max(2 * max(0, int(source_size)) + overhead_bytes, min_bytes)


def check_disk_space(work_root: Path, source_size: int, *,
                     min_bytes: int = MIN_DISK_BYTES,
                     overhead_bytes: int = DISK_OVERHEAD_BYTES) -> int:
    """确认工作目录可用空间充足；不足时抛出 `UserValueError`。"""
    required = required_disk_bytes(source_size, min_bytes=min_bytes, overhead_bytes=overhead_bytes)
    free = _free_bytes_for(str(work_root))
    if free < required:
        raise UserValueError(
            "errors.demosaic.lowDiskSpace",
            {
                "path": str(work_root),
                "free_gb": f"{free / (1 << 30):.1f}",
                "required_gb": f"{required / (1 << 30):.1f}",
            },
        )
    return free


def build_command(cli_path: str, input_path: Path | str, output_path: Path | str,
                  temp_dir: Path | str, *, preset: str = "standard",
                  encoder: str = "amf",
                  detection_model: str = DEFAULT_DETECTION_MODEL,
                  detection_threshold: float = DEFAULT_DETECTION_THRESHOLD) -> list[str]:
    """构建 Jasna 或 Lada CLI 命令参数。"""
    if preset not in PRESET_CHOICES:
        raise UserValueError("errors.demosaic.invalidPreset",
                             {"choices": "/".join(PRESET_CHOICES)})
    if encoder not in ENCODER_CHOICES:
        raise UserValueError("errors.demosaic.invalidEncoder",
                             {"choices": "/".join(ENCODER_CHOICES)})
    if detection_model not in DETECTION_MODEL_CHOICES:
        raise UserValueError("errors.demosaic.invalidDetectionModel",
                             {"choices": "/".join(DETECTION_MODEL_CHOICES)})
    if engine_kind(cli_path) == "jasna":
        model = detection_model if detection_model in JASNA_DETECTION_MODEL_CHOICES else "rfdetr-v6"
        return [
            str(cli_path),
            "--input", str(input_path),
            "--output", str(output_path),
            "--detection-model", model,
            "--detection-score-threshold", f"{detection_threshold:.2f}",
            "--restoration-model-name", "basicvsrpp",
            "--codec", "h264",
            "--video-encoder", "cpu" if encoder == "cpu" else "gpu",
            "--cq", "26" if preset == "fast" else "23",
            "--fp16",
        ]
    command = [
        str(cli_path),
        "--input", str(input_path),
        "--output", str(output_path),
        "--temporary-directory", str(temp_dir),
        "--mp4-fast-start",
        "--mosaic-detection-model", detection_model,
        "--mosaic-restoration-model", "basicvsrpp-v1.2",
    ]
    if preset == "fast":
        command.extend(["--max-clip-length", "90"])
    if encoder == "amf":
        options = ("-usage transcoding -rc qvbr -qvbr_quality_level 26 -quality speed"
                   if preset == "fast"
                   else "-usage transcoding -rc qvbr -qvbr_quality_level 23")
        command.extend(["--encoder", "h264_amf", "--encoder-options", options])
    elif encoder == "nvenc":
        options = ("-preset p2 -rc vbr -cq 26"
                   if preset == "fast"
                   else "-preset p4 -rc vbr -cq 23")
        command.extend(["--encoder", "h264_nvenc", "--encoder-options", options])
    elif encoder == "qsv":
        options = ("-preset veryfast -global_quality 26"
                   if preset == "fast"
                   else "-preset medium -global_quality 23")
        command.extend(["--encoder", "h264_qsv", "--encoder-options", options])
    elif encoder == "cpu":
        command.extend(["--encoding-preset", "h264-cpu-fast"])
    return command


def build_env(cli_path: str, temp_dir: Path | str) -> dict[str, str]:
    """构建 Lada 子进程环境变量，把缓存与临时目录隔离在 `temp_dir` 下。"""
    tmp_path = Path(temp_dir)
    yolo_dir = tmp_path / "yolo"
    tmp_path.mkdir(parents=True, exist_ok=True)
    yolo_dir.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    weights_dir = derive_weights_dir(cli_path)
    if weights_dir:
        env["LADA_MODEL_WEIGHTS_DIR"] = weights_dir
    env["YOLO_CONFIG_DIR"] = str(yolo_dir)
    env["TEMP"] = str(tmp_path)
    env["TMP"] = str(tmp_path)
    return env


def parse_progress_line(line: str) -> dict[str, object] | None:
    """解析单行 Lada tqdm stderr 进度输出；不匹配返回 None。"""
    match = PROGRESS_RE.search(line)
    if not match:
        return None
    percent = max(0, min(100, int(match.group(1))))
    processed_frames = int(match.group(3))
    remaining = match.group(4)
    speed_raw = match.group(6)
    try:
        speed_fps: float | None = float(speed_raw)
    except ValueError:
        speed_fps = None
    return {
        "percent": percent,
        "processed_frames": processed_frames,
        "remaining": remaining,
        "speed_fps": speed_fps,
    }


class ProgressParser:
    """增量解析 stderr（按 `\\r`/`\\n` 切分）与 stdout（识别 `Processing audio`）。"""

    def __init__(self) -> None:
        self._stderr_buf = ""
        self._stdout_buf = ""
        self.muxing_audio = False

    def feed_stderr(self, chunk: bytes) -> dict[str, object] | None:
        if not chunk:
            return None
        self._stderr_buf += chunk.decode("utf-8", errors="replace")
        parts = re.split(r"[\r\n]+", self._stderr_buf)
        # 若末尾没有分隔符，保留半截行等下次拼完；完整行逐个尝试解析。
        if self._stderr_buf.endswith(("\r", "\n")):
            self._stderr_buf = ""
        else:
            self._stderr_buf = parts.pop()
        latest: dict[str, object] | None = None
        for part in parts:
            parsed = parse_progress_line(part)
            if parsed is not None:
                latest = parsed
        # 若缓冲里已经是一整条 tqdm 行（不以换行结尾），也允许即时提取。
        if latest is None and self._stderr_buf:
            latest = parse_progress_line(self._stderr_buf)
        return latest

    def feed_stdout(self, chunk: bytes) -> bool:
        if not chunk:
            return False
        text = self._stdout_buf + chunk.decode("utf-8", errors="replace")
        found = AUDIO_MUX_MARKER in text
        if found:
            self.muxing_audio = True
        self._stdout_buf = text[-len(AUDIO_MUX_MARKER) * 2:]
        return found


def choose_output_path(source_path: Path, suffix: str, *,
                       exists: Callable[[Path], bool] | None = None) -> Path:
    """在源视频同目录选择不冲突的输出文件名，必要时追加 `-2`, `-3`, ...。"""
    check = exists or (lambda path: path.exists())
    stem = source_path.stem
    candidate = source_path.with_name(f"{stem}{suffix}.mp4")
    if not check(candidate):
        return candidate
    index = 2
    while True:
        candidate = source_path.with_name(f"{stem}{suffix}-{index}.mp4")
        if not check(candidate):
            return candidate
        index += 1


def find_subtitle_copies(worker: media_io.MountWorker, source_path: Path,
                         output_path: Path) -> list[tuple[Path, Path]]:
    """扫描源视频同目录并找出配对的可播放文本字幕，计算去码输出旁的对应路径。"""
    entries = worker.scan_directory(source_path.parent, file_identity=False, timings=ScanTimings())
    stats: dict[str, tuple[int, str]] = {}
    videos: list[str] = []
    for entry in entries:
        if entry.is_dir() or entry.error:
            continue
        name = entry.name
        try:
            info = entry.stat()
            size = int(getattr(info, "st_size", 0) or 0)
            mtime = str(getattr(info, "st_mtime", ""))
        except OSError:
            size, mtime = 0, ""
        stats[name] = (size, mtime)
        if Path(name).suffix.lower() in VIDEO_EXTENSIONS:
            videos.append(name)
    sidecars = subtitles.directory_sidecars(str(source_path.parent), stats, videos)
    orig_stem = source_path.stem
    pairs: list[tuple[Path, Path]] = []
    for sidecar in sidecars:
        if not subtitles.is_playable_format(sidecar.format):
            continue
        if not sidecar.video:
            continue
        if Path(sidecar.video).name.casefold() != source_path.name.casefold():
            continue
        sub_path = Path(sidecar.name)
        sub_stem = sub_path.stem
        sub_ext = sub_path.suffix
        if sub_stem.casefold().startswith(orig_stem.casefold()):
            lang_tail = sub_stem[len(orig_stem):]
        else:
            lang_tail = f".{sidecar.language}" if sidecar.language else ""
        dest_name = f"{output_path.stem}{lang_tail}{sub_ext}"
        if dest_name.casefold() == sidecar.name.casefold():
            continue
        pairs.append((source_path.parent / sidecar.name, output_path.parent / dest_name))
    return pairs


def verify_output(ffprobe: str | None, output_path: Path, source_duration: float | None) -> dict[str, object]:
    """用 `ffprobe` 校验输出 MP4 含视频流、时长大于 1 秒且与源片偏差不超过 10%。"""
    if not ffprobe:
        raise UserValueError("errors.demosaic.ffprobeMissing")
    result = run_task_process(
        [
            str(ffprobe), "-v", "error", "-select_streams", "v:0",
            "-show_entries", "format=duration:stream=codec_type,width,height",
            "-of", "json", str(output_path),
        ],
        capture_output=True,
        timeout=VERIFY_TIMEOUT_SECONDS,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    if result.returncode != 0:
        raise UserValueError("errors.demosaic.verifyFailed", {"reason": f"ffprobe exit {result.returncode}"})
    try:
        payload = json.loads((result.stdout or b"{}").decode("utf-8", errors="replace"))
    except ValueError as error:
        raise UserValueError("errors.demosaic.verifyFailed", {"reason": "invalid ffprobe json"}) from error
    streams = payload.get("streams") or []
    if not streams:
        raise UserValueError("errors.demosaic.verifyFailed", {"reason": "no video stream"})
    try:
        duration = float((payload.get("format") or {}).get("duration") or 0)
    except (TypeError, ValueError):
        duration = 0.0
    if duration <= MIN_OUTPUT_DURATION:
        raise UserValueError("errors.demosaic.verifyFailed", {"reason": f"duration {duration:.2f}s <= 1s"})
    if source_duration is not None and source_duration > 0:
        drift = abs(duration - source_duration) / source_duration
        if drift > DURATION_DRIFT_RATIO:
            raise UserValueError(
                "errors.demosaic.verifyFailed",
                {"reason": f"duration drift {drift * 100:.1f}% ({duration:.1f}s vs {source_duration:.1f}s)"},
            )
    stream = streams[0]
    return {
        "duration": duration,
        "width": int(stream.get("width") or 0),
        "height": int(stream.get("height") or 0),
    }


def _ledger_output_path(raw_path: str, output_name: str) -> str:
    if is_windows_path(raw_path):
        return str(PureWindowsPath(raw_path).with_name(output_name))
    return str(Path(raw_path).with_name(output_name))


def _resolve_ffprobe(contract) -> str | None:
    if getattr(contract, "header_repairs", None) is not None:
        choice = contract.header_repairs.resolver.ffprobe()
        if choice is not None:
            return str(choice.path)
    from .ffmpeg import FFmpegResolver
    choice = FFmpegResolver(contract.tools_root / "ffmpeg").ffprobe()
    return str(choice.path) if choice is not None else None


def _validate_runtime_and_load_asset(
    contract, item: dict[str, object], settings: dict[str, object],
) -> tuple[int, str, str, str, str, str, float | None, int, bool]:
    """校验引擎配置与源资产记录，返回执行所需的全部参数。"""
    asset_id = int(item["asset_id"])
    preset = str(item.get("preset") or settings.get("preset") or "standard")
    if preset not in PRESET_CHOICES:
        preset = "standard"
    encoder = str(settings.get("encoder") or "amf")
    suffix = str(settings.get("output_suffix") or DEFAULT_SUFFIX)
    cli_path = str(settings.get("cli_path") or "").strip()
    copy_subs = bool(settings.get("copy_subtitles", True))

    if not cli_path or not Path(cli_path).expanduser().is_file():
        raise UserValueError("errors.demosaic.notConfigured")
    weights_dir = derive_weights_dir(cli_path)
    if not weights_ready(weights_dir):
        raise UserValueError("errors.demosaic.notConfigured")
    kind = engine_kind(cli_path)
    preferred_model = str(settings.get("detection_model") or DEFAULT_DETECTION_MODEL)
    detection_model = resolve_detection_model(weights_dir, preferred_model, kind=kind)
    detection_threshold = float(settings.get("detection_threshold") or DEFAULT_DETECTION_THRESHOLD)

    with contract.read_connection() as connection:
        row = connection.execute(
            "SELECT id,location,path,name,duration,size FROM asset WHERE id=? AND disposal IS NULL",
            (asset_id,),
        ).fetchone()
    if row is None:
        raise UserValueError("errors.demosaic.assetMissing")
    raw_path = str(row["path"])
    if is_smb_address(raw_path) or resolve_smb(raw_path) is not None:
        raise UserValueError("errors.demosaic.smbUnsupported")
    source_duration = float(row["duration"]) if row["duration"] and row["duration"] > 0 else None
    return (asset_id, str(row["location"]), raw_path, preset, encoder, suffix,
            source_duration, int(row["size"] or 0), copy_subs, detection_model, detection_threshold)


def _run_lada_cli(
    cli_path: str, local_input: Path, local_output: Path, lada_tmp: Path, *,
    preset: str, encoder: str, detection_model: str = DEFAULT_DETECTION_MODEL,
    detection_threshold: float = DEFAULT_DETECTION_THRESHOLD,
    on_stage: Callable[[str], None],
    on_progress: Callable[[dict[str, object]], None] | None,
) -> None:
    """运行 Lada 或 Jasna CLI 子进程并转发 stdout/stderr 进度。"""
    cmd = build_command(cli_path, local_input, local_output, lada_tmp,
                        preset=preset, encoder=encoder, detection_model=detection_model,
                        detection_threshold=detection_threshold)
    env = build_env(cli_path, lada_tmp)
    cwd = derive_repo_root(cli_path)
    parser = ProgressParser()

    def handle_stdout(chunk: bytes) -> None:
        if parser.feed_stdout(chunk):
            on_stage("demosaic.muxAudio")

    def handle_stderr(chunk: bytes) -> None:
        parsed = parser.feed_stderr(chunk)
        if parsed is not None and on_progress is not None:
            on_progress(parsed)

    result = run_task_process(
        cmd,
        cwd=str(cwd),
        env=env,
        capture_output=True,
        on_stdout=handle_stdout,
        on_stderr=handle_stderr,
        idle_timeout=PROCESS_IDLE_SECONDS,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    if result.returncode != 0:
        raise UserValueError("errors.demosaic.cliFailed", {"code": str(result.returncode)})
    if not local_output.is_file():
        raise UserValueError("errors.demosaic.outputMissing")


def _safe_unstage(worker: media_io.MountWorker, target: Path) -> None:
    try:
        worker.call("demosaic_unstage", str(target))
    except OSError:
        pass


def _stage_and_copy_subtitles(
    worker: media_io.MountWorker, local_output: Path, source_path: Path,
    output_path: Path, copy_subs: bool,
) -> None:
    """在不可中断提交段内暂存并原子落盘输出视频，按需复制配对字幕。"""
    try:
        with committing():
            worker.call("demosaic_stage", str(local_output), str(output_path),
                        timeout=STAGE_TIMEOUT_SECONDS, interruptible=True)
    except FileExistsError as error:
        _safe_unstage(worker, output_path)
        raise UserValueError("errors.demosaic.outputExists", {"name": output_path.name}) from error
    except BaseException:
        _safe_unstage(worker, output_path)
        raise

    if not copy_subs:
        return
    try:
        for sub_src, sub_dst in find_subtitle_copies(worker, source_path, output_path):
            worker.call("demosaic_copy_file", str(sub_src), str(sub_dst),
                        timeout=SIDECAR_TIMEOUT_SECONDS)
    except Cancelled:
        raise
    except OSError:
        LOGGER.warning("Failed to copy subtitle sidecars for %s", output_path, exc_info=True)


def preserve_failed_output(local_output: Path, output_name: str, state_root: Path) -> Path:
    """回传失败时把已渲染完成的本机成品移动到 `state_root/demosaic-failed/` 避免白算。"""
    failed_dir = Path(state_root) / "demosaic-failed"
    failed_dir.mkdir(parents=True, exist_ok=True)
    base = Path(output_name)
    stem, ext = base.stem, base.suffix or ".mp4"
    target = failed_dir / f"{stem}{ext}"
    index = 2
    while target.exists():
        target = failed_dir / f"{stem}-{index}{ext}"
        index += 1
    shutil.move(str(local_output), str(target))
    return target


def _resolve_output_target(
    worker: media_io.MountWorker, source_path: Path, suffix: str, output_dir: str,
) -> tuple[Path, bool]:
    """决定输出文件目标路径及是否写入独立本机输出目录。"""
    def path_exists(candidate: Path) -> bool:
        result = worker.call("probe", [str(candidate)])
        return bool(result and result[0][0])

    if output_dir:
        custom_dir = Path(output_dir).expanduser()
        custom_dir.mkdir(parents=True, exist_ok=True)
        base = custom_dir / f"{source_path.stem}{suffix}.mp4"
        candidate = base
        index = 2
        while path_exists(candidate):
            candidate = custom_dir / f"{source_path.stem}{suffix}-{index}.mp4"
            index += 1
        return candidate, True
    return choose_output_path(source_path, suffix, exists=path_exists), False


def _ingest_output(
    contract, location: str, raw_path: str, output_path: Path, ffprobe: str | None,
    *, custom_output_dir: bool = False,
) -> int | None:
    """将去码输出按扫描同一口径入库，缺少时长时补测媒体属性并刷新缓存。"""
    cfg = settings_file.active()
    target_location = location
    if custom_output_dir:
        resolved_loc, _idx, _tail = resolve_root(str(output_path), cfg.locations)
        if resolved_loc is None:
            LOGGER.info("Demosaic output saved outside configured media roots: %s", output_path)
            return None
        target_location = resolved_loc
        output_ledger = str(output_path)
    else:
        output_ledger = _ledger_output_path(raw_path, output_path.name)
    ingested = scan.ingest_path(
        contract.db_path, target_location, output_ledger,
        declared_roots=cfg.locations, mounts=cfg.mounts,
    )
    if ingested.asset_id is not None and ffprobe:
        with contract.read_connection() as connection:
            existing = connection.execute(
                "SELECT duration FROM asset WHERE id=?", (ingested.asset_id,),
            ).fetchone()
        if existing is None or existing["duration"] is None:
            measured = media_probe.measure(ffprobe, ingested.asset_id, str(output_path))
            with contract.write_transaction() as connection:
                connection.execute(media_probe.UPDATE, measured)
    contract.cache_bust()
    return ingested.asset_id


def process_asset(
    contract,
    item: dict[str, object],
    settings: dict[str, object],
    *,
    ffprobe: str | None = None,
    on_stage: Callable[[str], None] | None = None,
    on_progress: Callable[[dict[str, object]], None] | None = None,
    on_work_dir: Callable[[str], None] | None = None,
    work_root: Path | None = None,
    min_disk_bytes: int = MIN_DISK_BYTES,
) -> dict[str, object]:
    """执行单个视频的完整去码流水线：拷贝 -> 推理 -> 校验 -> 暂存提交 -> 字幕 -> 入库。"""
    emit_stage = on_stage if on_stage is not None else (lambda _code: None)
    (asset_id, location, raw_path, preset, encoder, suffix,
     source_duration, fallback_size, copy_subs, detection_model, detection_threshold) = _validate_runtime_and_load_asset(contract, item, settings)
    cli_path = str(settings.get("cli_path") or "").strip()

    source_path = translate_ledger_path(raw_path)
    resolved_work_root = Path(work_root) if work_root is not None else Path(
        resolve_temp_dir(settings, contract.follow_state_root))
    work_dir = resolved_work_root / f"job-{asset_id}-{uuid.uuid4().hex[:8]}"
    resolved_ffprobe = ffprobe if ffprobe is not None else _resolve_ffprobe(contract)

    emit_stage("demosaic.prepare")
    staging_target: Path | None = None
    try:
        with media_io.MountWorker() as worker:
            info = worker.call("stat", str(source_path))
            source_size = int(getattr(info, "st_size", 0) or fallback_size)
            check_disk_space(resolved_work_root, source_size, min_bytes=min_disk_bytes)

            output_dir = str(settings.get("output_dir") or "").strip()
            output_path, custom_output_dir = _resolve_output_target(
                worker, source_path, suffix, output_dir)
            local_input = work_dir / f"input{source_path.suffix or '.mp4'}"
            local_output = work_dir / "output.mp4"
            lada_tmp = work_dir / "tmp"
            lada_tmp.mkdir(parents=True, exist_ok=True)
            if on_work_dir is not None:
                on_work_dir(str(work_dir))

            media_input(raw_path)
            emit_stage("demosaic.copyIn")
            worker.call("demosaic_copy", str(source_path), str(local_input),
                        timeout=COPY_IDLE_SECONDS, interruptible=True)

            emit_stage("demosaic.process")
            _run_lada_cli(cli_path, local_input, local_output, lada_tmp,
                          preset=preset, encoder=encoder, detection_model=detection_model,
                          detection_threshold=detection_threshold,
                          on_stage=emit_stage, on_progress=on_progress)

            emit_stage("demosaic.verify")
            verify_output(resolved_ffprobe, local_output, source_duration)

            emit_stage("demosaic.copyOut")
            staging_target = output_path
            try:
                _stage_and_copy_subtitles(worker, local_output, source_path, output_path, copy_subs)
            except Cancelled:
                raise
            except Exception as error:
                if local_output.is_file():
                    try:
                        saved = preserve_failed_output(
                            local_output, output_path.name, contract.follow_state_root)
                        raise UserValueError(
                            "errors.demosaic.copyOutFailedSaved",
                            {"path": str(saved), "error": str(error)},
                        ) from error
                    except UserValueError:
                        raise
                    except OSError:
                        LOGGER.warning("Failed to preserve rendered output %s", local_output, exc_info=True)
                raise
            staging_target = None

        emit_stage("demosaic.ingest")
        output_asset_id = _ingest_output(
            contract, location, raw_path, output_path, resolved_ffprobe,
            custom_output_dir=custom_output_dir,
        )
        return {
            "output_name": output_path.name,
            "output_path": str(output_path),
            "output_asset_id": output_asset_id,
        }
    finally:
        if staging_target is not None:
            try:
                media_io.demosaic_unstage(staging_target)
            except OSError:
                pass
        shutil.rmtree(work_dir, ignore_errors=True)
        if on_work_dir is not None:
            on_work_dir("")


class DemosaicQueue:
    """持久化于 `state_root/demosaic-queue.json` 的线程安全去码队列。"""

    def __init__(self, state_root: Path):
        self.path = _queue_path(state_root)
        self.lock_path = str(self.path) + ".lock"

    def _read_items(self) -> list[dict[str, object]]:
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, OSError, ValueError):
            return []
        items = payload.get("items") if isinstance(payload, dict) else None
        if not isinstance(items, list):
            return []
        return [item for item in items if isinstance(item, dict) and type(item.get("asset_id")) is int]

    def _write_items(self, items: list[dict[str, object]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(self.path, json.dumps({"items": items}, ensure_ascii=False, indent=2) + "\n")

    def list(self) -> list[dict[str, object]]:
        with FileLock(self.lock_path, timeout=5):
            return list(self._read_items())

    def enqueue(self, new_items: list[dict[str, object]], *,
                active_asset_id: int | None = None) -> tuple[int, int]:
        """追加队列项，对活跃项与队列中已有项去重，返回 `(added, already_queued)`。"""
        with FileLock(self.lock_path, timeout=5):
            items = self._read_items()
            seen = {int(item["asset_id"]) for item in items}
            if active_asset_id is not None:
                seen.add(int(active_asset_id))
            added = 0
            already_queued = 0
            now = int(time.time())
            for entry in new_items:
                asset_id = int(entry["asset_id"])
                if asset_id in seen:
                    already_queued += 1
                    continue
                seen.add(asset_id)
                items.append({
                    "asset_id": asset_id,
                    "name": str(entry.get("name") or ""),
                    "code": str(entry.get("code") or ""),
                    "preset": str(entry.get("preset") or "standard"),
                    "added_at": int(entry.get("added_at") or now),
                })
                added += 1
            if added:
                self._write_items(items)
            return added, already_queued

    def pop(self) -> dict[str, object] | None:
        with FileLock(self.lock_path, timeout=5):
            items = self._read_items()
            if not items:
                return None
            first = items.pop(0)
            self._write_items(items)
            return first

    def remove(self, asset_id: int) -> bool:
        target = int(asset_id)
        with FileLock(self.lock_path, timeout=5):
            items = self._read_items()
            remaining = [item for item in items if int(item["asset_id"]) != target]
            if len(remaining) == len(items):
                return False
            self._write_items(remaining)
            return True

    def clear(self) -> int:
        with FileLock(self.lock_path, timeout=5):
            items = self._read_items()
            if not items:
                return 0
            self._write_items([])
            return len(items)
