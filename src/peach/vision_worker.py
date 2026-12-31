"""Isolated subprocess worker for OpenCV/NumPy vision operations.

Running YuNet, SFace, PP-OCRv3/CRNN spine reading, NudeNet body-part detection,
ORB scene matching, and QR decoding in a short-lived idle-exiting subprocess
keeps OpenCV, NumPy, OpenBLAS thread pools, and ONNX model memory out of the
main Peach web server process when idle.

Protocol: line-delimited JSON-RPC over stdin/stdout (logs go strictly to stderr).
"""
from __future__ import annotations

import atexit
import base64
import json
import logging
import os
import queue
import subprocess
import sys
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from . import face_detect

LOGGER = logging.getLogger(__name__)

IDLE_TIMEOUT_SECONDS = 60.0
IDLE_ENV = "PEACH_VISION_IDLE_SECONDS"
IN_PROCESS_ENV = "PEACH_VISION_IN_PROCESS"
CALL_TIMEOUT_SECONDS = 120.0
_SPINE_CACHE_LIMIT = 4096

_IN_WORKER = False


class VisionWorkerError(RuntimeError):
    """Raised when the isolated vision worker cannot complete an RPC call."""


def isolated_enabled() -> bool:
    """Whether callers should delegate vision ops to the subprocess worker."""
    if _IN_WORKER or os.environ.get("_PEACH_VISION_WORKER") == "1":
        return False
    return os.environ.get(IN_PROCESS_ENV, "").strip() != "1"


def _idle_timeout_seconds() -> float:
    raw = os.environ.get(IDLE_ENV, "").strip()
    if not raw:
        return IDLE_TIMEOUT_SECONDS
    try:
        value = float(raw)
    except ValueError:
        return IDLE_TIMEOUT_SECONDS
    return value if value > 0 else IDLE_TIMEOUT_SECONDS


def _worker_command() -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, "vision-worker"]
    return [sys.executable, "-m", "peach.vision_worker"]


def _worker_env() -> dict[str, str]:
    env = os.environ.copy()
    env["OPENBLAS_NUM_THREADS"] = "2"
    env["OMP_NUM_THREADS"] = "2"
    env["MKL_NUM_THREADS"] = "2"
    env["OPENCV_NUM_THREADS"] = "2"
    env["PYTHONIOENCODING"] = "utf-8"
    env.pop(IN_PROCESS_ENV, None)
    return env


def _b64(data: bytes | None) -> str | None:
    if data is None:
        return None
    return base64.b64encode(data).decode("ascii")


def _encode_templates(templates) -> dict[str, list[list[Any]]] | None:
    if templates is None:
        return None
    return {
        "full": [[k[0], float(k[1]), float(v)] for k, v in templates.items()],
        "single": [[k[0], float(k[1]), float(v)] for k, v in getattr(templates, "single", {}).items()],
    }


def _decode_templates(data: dict[str, Any] | None):
    if data is None:
        return None
    from .jav_poster_crop import Templates

    return Templates(
        {(str(item[0]), float(item[1])): float(item[2]) for item in data.get("full") or ()},
        {(str(item[0]), float(item[1])): float(item[2]) for item in data.get("single") or ()},
    )


def _serialize_error(error: BaseException) -> dict[str, Any]:
    if isinstance(error, face_detect.FaceModelUnavailable):
        return {
            "kind": "FaceModelUnavailable",
            "code": error.code,
            "params": dict(error.params),
            "message": str(error),
        }
    if isinstance(error, ImportError):
        return {"kind": "ImportError", "message": str(error)}
    if isinstance(error, OSError):
        return {"kind": "OSError", "message": str(error)}
    return {"kind": type(error).__name__, "message": str(error)}


def _raise_remote_error(payload: dict[str, Any]) -> None:
    kind = str(payload.get("kind") or "Error")
    message = str(payload.get("message") or kind)
    if kind == "FaceModelUnavailable":
        code = payload.get("code")
        if isinstance(code, str) and code:
            raise face_detect.FaceModelUnavailable(code, payload.get("params") or {})
        raise face_detect.FaceModelUnavailable("errors.faceDetect.faceModelFetchFailed", {"error": message})
    if kind == "ImportError":
        raise ImportError(message)
    if kind == "OSError":
        raise OSError(message)
    raise VisionWorkerError(f"{kind}: {message}")


def _replay_face_events(events: Sequence[dict[str, Any]], downloaded: int) -> None:
    if downloaded > 0:
        face_detect.downloads += downloaded
    for event in events:
        if not isinstance(event, dict):
            continue
        label = str(event.get("label") or "")
        if event.get("code"):
            err = face_detect.FaceModelUnavailable(str(event["code"]), event.get("params") or {})
            face_detect._observe(label, err)
        elif event.get("error"):
            err = face_detect.FaceModelUnavailable(
                "errors.faceDetect.faceModelFetchFailed", {"error": str(event["error"])}
            )
            face_detect._observe(label, err)
        else:
            face_detect._observe(label, None)


# ------------------------------------------------------------------ client side

class _VisionClient:
    """Thread-safe singleton JSON-RPC client managing the idle vision worker."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[bytes] | None = None
        self._responses: queue.Queue[bytes | None] | None = None
        self._next_id = 0

    def _start_locked(self) -> tuple[subprocess.Popen[bytes], queue.Queue[bytes | None]]:
        if self._proc is not None and self._proc.poll() is None and self._responses is not None:
            return self._proc, self._responses
        self._reset_locked()
        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        try:
            proc = subprocess.Popen(
                _worker_command(),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=_worker_env(),
                creationflags=creationflags,
            )
        except OSError as error:
            raise VisionWorkerError(f"Failed to start vision worker: {error}") from error
        responses: queue.Queue[bytes | None] = queue.Queue()

        def pump_stdout() -> None:
            stream = proc.stdout
            try:
                if stream is not None:
                    for raw_line in stream:
                        responses.put(raw_line)
            except (OSError, ValueError):
                pass
            finally:
                responses.put(None)

        def pump_stderr() -> None:
            stream = proc.stderr
            try:
                if stream is not None:
                    for raw_line in stream:
                        text = raw_line.decode("utf-8", "replace").rstrip()
                        if text:
                            LOGGER.debug("vision-worker: %s", text)
            except (OSError, ValueError):
                pass

        threading.Thread(target=pump_stdout, name="PeachVisionStdout", daemon=True).start()
        threading.Thread(target=pump_stderr, name="PeachVisionStderr", daemon=True).start()
        self._proc = proc
        self._responses = responses
        return proc, responses

    def _reset_locked(self) -> None:
        proc = self._proc
        self._proc = None
        self._responses = None
        if proc is None:
            return
        try:
            if proc.stdin is not None:
                proc.stdin.close()
        except OSError:
            pass
        if proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=1.5)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    proc.kill()
                    proc.wait(timeout=1.5)
                except (OSError, subprocess.TimeoutExpired):
                    pass
        for stream in (proc.stdout, proc.stderr):
            try:
                if stream is not None:
                    stream.close()
            except OSError:
                pass

    def call(self, op: str, params: dict[str, Any] | None = None, *, timeout: float = CALL_TIMEOUT_SECONDS) -> Any:
        payload_params = params or {}
        with self._lock:
            last_error: Exception | None = None
            for attempt in range(2):
                proc, responses = self._start_locked()
                self._next_id += 1
                req_id = self._next_id
                wire = (json.dumps({"id": req_id, "op": op, "params": payload_params}, ensure_ascii=True) + "\n").encode("utf-8")
                try:
                    if proc.stdin is None:
                        raise BrokenPipeError("vision worker stdin closed")
                    proc.stdin.write(wire)
                    proc.stdin.flush()
                except OSError as error:
                    last_error = error
                    self._reset_locked()
                    if attempt == 0:
                        continue
                    raise VisionWorkerError(f"Vision worker write failed for {op}: {error}") from error

                try:
                    raw_reply = responses.get(timeout=timeout)
                except queue.Empty as error:
                    last_error = error
                    self._reset_locked()
                    if attempt == 0:
                        continue
                    raise VisionWorkerError(f"Vision worker timed out on {op}") from error

                if raw_reply is None:
                    last_error = EOFError("vision worker exited")
                    self._reset_locked()
                    if attempt == 0:
                        continue
                    raise VisionWorkerError(f"Vision worker exited unexpectedly during {op}")

                try:
                    message = json.loads(raw_reply.decode("utf-8"))
                except (UnicodeDecodeError, ValueError) as error:
                    last_error = error
                    self._reset_locked()
                    if attempt == 0:
                        continue
                    raise VisionWorkerError(f"Vision worker returned invalid JSON for {op}: {error}") from error

                _replay_face_events(message.get("events") or (), int(message.get("downloaded") or 0))
                if "error" in message:
                    _raise_remote_error(message["error"])
                return message.get("result")
            raise VisionWorkerError(f"Vision worker failed for {op}: {last_error}")

    def shutdown(self) -> None:
        with self._lock:
            proc = self._proc
            if proc is None:
                return
            if proc.poll() is None and proc.stdin is not None:
                try:
                    wire = (json.dumps({"id": 0, "op": "shutdown", "params": {}}, ensure_ascii=True) + "\n").encode("utf-8")
                    proc.stdin.write(wire)
                    proc.stdin.flush()
                    proc.stdin.close()
                    proc.wait(timeout=2.0)
                except (OSError, subprocess.TimeoutExpired):
                    pass
            self._reset_locked()


_CLIENT = _VisionClient()
atexit.register(_CLIENT.shutdown)


def call(op: str, params: dict[str, Any] | None = None, *, timeout: float = CALL_TIMEOUT_SECONDS) -> Any:
    return _CLIENT.call(op, params, timeout=timeout)


def shutdown() -> None:
    """Gracefully stop the idle vision worker subprocess if running."""
    _CLIENT.shutdown()


# ---------------------------------------------------------- high-level RPC API

def avatar_face_record(
    *,
    path: str | Path | None = None,
    data: bytes | None = None,
    data_b64: str | None = None,
    allow_download: bool = True,
) -> dict[str, Any] | None:
    encoded = data_b64 if data_b64 is not None else _b64(data)
    return _CLIENT.call(
        "avatar_face_record",
        {
            "path": str(path) if path is not None else None,
            "data_b64": encoded,
            "allow_download": bool(allow_download),
        },
    )


def shows_a_face(
    data: bytes | None = None,
    *,
    data_b64: str | None = None,
    allow_download: bool = True,
) -> face_detect.Face | None:
    encoded = data_b64 if data_b64 is not None else _b64(data)
    if encoded is None:
        return None
    result = _CLIENT.call(
        "shows_a_face",
        {"data_b64": encoded, "allow_download": bool(allow_download)},
    )
    if not isinstance(result, dict):
        return None
    return face_detect.Face(
        cx=float(result["cx"]),
        cy=float(result["cy"]),
        width=float(result["width"]),
        height=float(result["height"]),
        score=float(result["score"]),
        landmarks=tuple(float(v) for v in (result.get("landmarks") or ())),
    )


def face_embedding(
    data: bytes | None = None,
    *,
    data_b64: str | None = None,
    allow_download: bool = True,
) -> list[float] | None:
    encoded = data_b64 if data_b64 is not None else _b64(data)
    if encoded is None:
        return None
    result = _CLIENT.call(
        "face_embedding",
        {"data_b64": encoded, "allow_download": bool(allow_download)},
    )
    if result is None:
        return None
    return [float(value) for value in result]


def cover_sidecars(
    code: str,
    payload: bytes | None = None,
    size: Sequence[int] = (0, 0),
    *,
    payload_b64: str | None = None,
    evidence: dict[str, Any] | None = None,
    portrait: bytes | None = None,
    portrait_b64: str | None = None,
    templates=None,
) -> dict[str, Any]:
    return _CLIENT.call(
        "cover_sidecars",
        {
            "code": code,
            "payload_b64": payload_b64 if payload_b64 is not None else _b64(payload),
            "size": [int(size[0]), int(size[1])],
            "evidence": evidence,
            "portrait_b64": portrait_b64 if portrait_b64 is not None else _b64(portrait),
            "templates": _encode_templates(templates),
        },
    )


def cover_face(
    path: str | Path,
    code: str,
    title: str = "",
    verdict: str = "",
    whole: bool = False,
    allow_download: bool = False,
    need_parts: bool = False,
) -> dict[str, Any] | None:
    return _CLIENT.call(
        "cover_face",
        {
            "path": str(path),
            "code": code,
            "title": title,
            "verdict": verdict,
            "whole": bool(whole),
            "allow_download": bool(allow_download),
            "need_parts": bool(need_parts),
        },
    )


def cover_recrop(
    path: str | Path,
    code: str,
    title: str = "",
    size: Sequence[int] = (0, 0),
    face: dict[str, Any] | None = None,
    layout: str = "",
    portrait_match: dict[str, Any] | None = None,
    front: Sequence[int] | None = None,
    templates=None,
    allow_download: bool = False,
) -> dict[str, Any]:
    return _CLIENT.call(
        "cover_recrop",
        {
            "path": str(path),
            "code": code,
            "title": title,
            "size": [int(size[0]), int(size[1])],
            "face": face,
            "layout": layout,
            "portrait_match": dict(portrait_match) if isinstance(portrait_match, dict) else None,
            "front": [int(front[0]), int(front[1])] if front else None,
            "templates": _encode_templates(templates),
            "allow_download": bool(allow_download),
        },
    )


def cover_models_status(allow_download: bool = False) -> dict[str, bool]:
    result = _CLIENT.call("cover_models_status", {"allow_download": bool(allow_download)})
    return {
        "face": bool((result or {}).get("face")),
        "spine": bool((result or {}).get("spine")),
        "parts": bool((result or {}).get("parts")),
    }


def same_scene(
    first: bytes | None = None,
    second: bytes | None = None,
    *,
    first_b64: str | None = None,
    second_b64: str | None = None,
) -> bool:
    enc_first = first_b64 if first_b64 is not None else _b64(first)
    enc_second = second_b64 if second_b64 is not None else _b64(second)
    if enc_first is None or enc_second is None:
        return False
    return bool(
        _CLIENT.call(
            "same_scene",
            {"first_b64": enc_first, "second_b64": enc_second},
        )
    )


def detect_qr_tiles(paths: Sequence[str | Path]) -> list[list[Any] | None]:
    result = _CLIENT.call("detect_qr_tiles", {"paths": [str(path) for path in paths]})
    return list(result or ())


# ------------------------------------------------------------------ worker side

class _ModelCache:
    """In-worker cache for heavy ONNX/OpenCV detectors across consecutive calls."""

    def __init__(self) -> None:
        self._detector = None
        self._embedder = None
        self._spine = None
        self._spine_checked_local = False
        self._parts = None
        self._parts_checked_local = False
        self._qr = None
        self._spine_boxes: dict[tuple[str, int, int, str, int], tuple[int, int] | None] = {}

    def detector(self, allow_download: bool = True):
        if self._detector is None:
            self._detector = face_detect.FaceDetector(allow_download=allow_download)
        return self._detector

    def embedder(self, allow_download: bool = True):
        if self._embedder is None:
            from .face_match import FaceEmbedder

            self._embedder = FaceEmbedder(
                detector=self.detector(allow_download=allow_download),
                allow_download=allow_download,
            )
        return self._embedder

    def spine(self, allow_download: bool = False):
        if self._spine is not None:
            return self._spine
        if not allow_download and self._spine_checked_local:
            return None
        from . import spine_label
        from .avatar_watermark import OnnxLoadError, WatermarkModelUnavailable

        try:
            self._spine = spine_label.SpineReader(allow_download=allow_download)
            return self._spine
        except (WatermarkModelUnavailable, OnnxLoadError, ImportError):
            if not allow_download:
                self._spine_checked_local = True
            return None

    def parts(self, allow_download: bool = False):
        if self._parts is not None:
            return self._parts
        if not allow_download and self._parts_checked_local:
            return None
        from . import body_parts
        from .avatar_watermark import OnnxLoadError, WatermarkModelUnavailable

        try:
            self._parts = body_parts.PartDetector(allow_download=allow_download)
            return self._parts
        except (WatermarkModelUnavailable, OnnxLoadError, ImportError):
            if not allow_download:
                self._parts_checked_local = True
            return None

    def qr(self):
        if self._qr is None:
            import cv2

            self._qr = cv2.QRCodeDetector()
        return self._qr

    def spine_box_cached(self, path: str, image, code: str, title: str, portrait, *, allow_download: bool):
        from . import cover_artwork, jav_poster_crop

        if image is None or not getattr(image, "size", 0) or not code:
            return None
        if portrait is not None and portrait.verdict != jav_poster_crop.SLEEVE:
            return None
        height, width = image.shape[:2]
        if not (jav_poster_crop.SLEEVE_RATIO_MIN <= width / height < jav_poster_crop.WIDE_SLEEVE_RATIO_MAX):
            return None
        if portrait is None and not jav_poster_crop.crops_to_portrait(code, title):
            return None
        reader = self.spine(allow_download=allow_download)
        if reader is None:
            return None
        anchor = portrait.x0 if portrait is not None else round(width - jav_poster_crop.PANEL_ASPECT * height)
        try:
            stat = Path(path).stat()
            cache_key = (path, stat.st_mtime_ns, stat.st_size, code, int(anchor))
        except OSError:
            cache_key = None
        if cache_key is not None and cache_key in self._spine_boxes:
            return self._spine_boxes[cache_key]
        result = cover_artwork.spine_box(image, code, title, portrait, reader=reader)
        if cache_key is not None:
            if len(self._spine_boxes) >= _SPINE_CACHE_LIMIT:
                self._spine_boxes.clear()
            self._spine_boxes[cache_key] = result
        return result


def _op_ping(_cache: _ModelCache, _params: dict[str, Any]) -> Any:
    return {"ok": True, "pid": os.getpid()}


def _op_avatar_face_record(cache: _ModelCache, params: dict[str, Any]) -> Any:
    from .avatar_face import face_record_of

    allow_download = bool(params.get("allow_download", True))
    detector = cache.detector(allow_download=allow_download)
    data_b64 = params.get("data_b64")
    path = params.get("path")
    if data_b64 is not None:
        image = face_detect.decode(base64.b64decode(data_b64))
    elif path is not None:
        image = face_detect.read_image(path)
    else:
        return None
    return None if image is None else face_record_of(image, detector)


def _op_shows_a_face(cache: _ModelCache, params: dict[str, Any]) -> Any:
    allow_download = bool(params.get("allow_download", True))
    detector = cache.detector(allow_download=allow_download)
    payload = base64.b64decode(params["data_b64"])
    found = face_detect.shows_a_face(payload, detector)
    if found is None:
        return None
    return {
        "cx": found.cx,
        "cy": found.cy,
        "width": found.width,
        "height": found.height,
        "score": found.score,
        "landmarks": list(found.landmarks),
    }


def _op_face_embedding(cache: _ModelCache, params: dict[str, Any]) -> Any:
    allow_download = bool(params.get("allow_download", True))
    embedder = cache.embedder(allow_download=allow_download)
    payload = base64.b64decode(params["data_b64"])
    image = face_detect.decode(payload)
    if image is None:
        return None
    vector = embedder.embed(image)
    return None if vector is None else [float(value) for value in vector]


def _op_cover_sidecars(cache: _ModelCache, params: dict[str, Any]) -> Any:
    from . import cover_artwork, jav_poster_crop

    code = str(params["code"])
    payload = base64.b64decode(params["payload_b64"])
    size = (int(params["size"][0]), int(params["size"][1]))
    evidence = params.get("evidence")
    portrait_b64 = params.get("portrait_b64")
    portrait = base64.b64decode(portrait_b64) if portrait_b64 else None
    templates = _decode_templates(params.get("templates"))

    title = str((evidence or {}).get("title") or "")
    try:
        image = face_detect.decode(payload)
    except ImportError:
        image = None
    match, front = cover_artwork._portrait_verdict(image, portrait)
    parts = cache.parts(allow_download=False)
    detector = None
    try:
        detector = cache.detector(allow_download=False)
        face = cover_artwork.face_record(
            image,
            detector,
            code=code,
            title=title,
            verdict=match.verdict if match else "",
            parts=parts,
        )
    except (face_detect.FaceModelUnavailable, ImportError):
        face = None

    reader = cache.spine(allow_download=False)
    has_image = image is not None and getattr(image, "size", 0)
    across = (lambda cut: reader.text_across(image, cut)) if (reader is not None and has_image) else None
    gradient = (lambda: jav_poster_crop.column_gradient(image)) if image is not None else None
    poster = jav_poster_crop.crop_record(
        code,
        size[0],
        size[1],
        gradient,
        title=title,
        face=(face or {}).get("face"),
        layout=(face or {}).get("layout", ""),
        portrait=match,
        front=front,
        spine=cover_artwork.spine_box(image, code, title, match, reader=reader),
        templates=templates,
        text_across=across,
    )
    if (
        match is None
        and face is None
        and min(abs(size[0] / size[1] - ratio) for ratio in cover_artwork.PROMOTIONAL_ASPECTS) < 0.015
        and poster["box"]["method"] in cover_artwork.NO_SPINE
    ):
        face = {"px": list(size), "layout": "still", "face": None}
        poster = jav_poster_crop.crop_record(code, *size, title=title, layout="still")
    elif face is not None and cover_artwork.needs_whole_face(code, title, poster, face):
        face = cover_artwork.face_record(
            image, detector, code=code, title=title, whole=True, parts=parts
        )
    records: dict[str, Any] = {jav_poster_crop.SIDECAR_SUFFIX: poster}
    if face is not None:
        records[".face.json"] = face
    return {"records": records, "front_matched": front is not None}


def _op_cover_face(cache: _ModelCache, params: dict[str, Any]) -> Any:
    from . import cover_artwork

    allow_download = bool(params.get("allow_download", False))
    detector = cache.detector(allow_download=allow_download)
    parts = cache.parts(allow_download=False) if params.get("need_parts") else None
    image = face_detect.read_image(params["path"])
    return cover_artwork.face_record(
        image,
        detector,
        code=str(params["code"]),
        title=str(params.get("title") or ""),
        verdict=str(params.get("verdict") or ""),
        whole=bool(params.get("whole")),
        parts=parts,
    )


def _decode_portrait_match(raw: Any):
    from . import jav_poster_crop

    if not isinstance(raw, dict):
        return None
    return jav_poster_crop.PortraitMatch(
        str(raw["verdict"]), float(raw["score"]), int(raw["x0"]), int(raw["x1"])
    )


def _op_cover_recrop(cache: _ModelCache, params: dict[str, Any]) -> Any:
    from . import jav_poster_crop

    path = str(params["path"])
    code = str(params["code"])
    title = str(params.get("title") or "")
    width, height = int(params["size"][0]), int(params["size"][1])
    portrait = _decode_portrait_match(params.get("portrait_match"))
    allow_download = bool(params.get("allow_download", False))

    loaded: dict[str, Any] = {"done": False, "image": None}
    profile_cache: dict[str, Any] = {"done": False, "value": None}

    def load_image():
        if not loaded["done"]:
            loaded["done"] = True
            loaded["image"] = face_detect.read_image(path)
        return loaded["image"]

    def gradient_source():
        if not profile_cache["done"]:
            profile_cache["done"] = True
            profile_cache["value"] = jav_poster_crop.column_gradient(load_image())
        return profile_cache["value"]

    spine = across = None
    if jav_poster_crop.crops_to_portrait(code, title) or portrait is not None:
        image = load_image()
        spine = cache.spine_box_cached(path, image, code, title, portrait, allow_download=allow_download)
        reader = cache.spine(allow_download=allow_download)
        if reader is not None and image is not None and getattr(image, "size", 0):
            seen: dict[int, int] = {}

            def across(cut: int) -> int:
                if cut not in seen:
                    seen[cut] = reader.text_across(image, cut)
                return seen[cut]

    return jav_poster_crop.crop_record(
        code,
        width,
        height,
        gradient_source,
        title=title,
        face=params.get("face"),
        layout=str(params.get("layout") or ""),
        portrait=portrait,
        front=params.get("front"),
        spine=spine,
        templates=_decode_templates(params.get("templates")),
        text_across=across,
    )


def _op_cover_models_status(cache: _ModelCache, params: dict[str, Any]) -> Any:
    allow_download = bool(params.get("allow_download", False))
    try:
        cache.detector(allow_download=allow_download)
        has_face = True
    except (face_detect.FaceModelUnavailable, ImportError):
        has_face = False
    has_spine = cache.spine(allow_download=allow_download) is not None
    has_parts = cache.parts(allow_download=allow_download) is not None
    return {"face": has_face, "spine": has_spine, "parts": has_parts}


def _op_same_scene(_cache: _ModelCache, params: dict[str, Any]) -> Any:
    from .community_catalog import same_scene as _same_scene

    first = base64.b64decode(params["first_b64"])
    second = base64.b64decode(params["second_b64"])
    return bool(_same_scene(first, second))


def _op_detect_qr_tiles(cache: _ModelCache, params: dict[str, Any]) -> Any:
    import cv2
    import numpy

    detector = cache.qr()
    results: list[list[Any] | None] = []
    for raw_path in params.get("paths") or ():
        try:
            raw_bytes = Path(raw_path).read_bytes()
            image = cv2.imdecode(numpy.frombuffer(raw_bytes, numpy.uint8), cv2.IMREAD_GRAYSCALE)
            if image is None or not image.size:
                results.append(None)
                continue
            value, points, _ = detector.detectAndDecode(image)
            results.append([int(points is not None), [value] if value else []])
        except (cv2.error, OSError):
            results.append(None)
    return results


_HANDLERS = {
    "ping": _op_ping,
    "avatar_face_record": _op_avatar_face_record,
    "shows_a_face": _op_shows_a_face,
    "face_embedding": _op_face_embedding,
    "cover_sidecars": _op_cover_sidecars,
    "cover_face": _op_cover_face,
    "cover_recrop": _op_cover_recrop,
    "cover_models_status": _op_cover_models_status,
    "same_scene": _op_same_scene,
    "detect_qr_tiles": _op_detect_qr_tiles,
}


def _dispatch(cache: _ModelCache, op: str, params: dict[str, Any]) -> Any:
    handler = _HANDLERS.get(op)
    if handler is None:
        raise VisionWorkerError(f"Unknown vision op: {op}")
    return handler(cache, params)


def _make_event_collector(events: list[dict[str, Any]]):
    def collect(label: str, error: Exception | None) -> None:
        if error is None:
            events.append({"label": label, "error": None})
        elif isinstance(error, face_detect.FaceModelUnavailable):
            events.append({
                "label": label,
                "code": error.code,
                "params": dict(error.params),
                "error": str(error),
            })
        else:
            events.append({"label": label, "error": str(error)})

    return collect


def _handle_request(cache: _ModelCache, request: dict[str, Any]) -> dict[str, Any]:
    req_id = request.get("id")
    op = str(request.get("op") or "")
    params = request.get("params") or {}
    events: list[dict[str, Any]] = []
    downloads_before = face_detect.downloads
    previous_observer = face_detect.observer
    face_detect.observer = _make_event_collector(events)
    try:
        result = _dispatch(cache, op, params)
        return {
            "id": req_id,
            "result": result,
            "events": events,
            "downloaded": max(0, face_detect.downloads - downloads_before),
        }
    except BaseException as error:  # noqa: BLE001 — return errors over RPC
        if isinstance(error, (KeyboardInterrupt, SystemExit)):
            raise
        return {
            "id": req_id,
            "error": _serialize_error(error),
            "events": events,
            "downloaded": max(0, face_detect.downloads - downloads_before),
        }
    finally:
        face_detect.observer = previous_observer


def _write_json(stream, payload: dict[str, Any]) -> None:
    line = json.dumps(payload, ensure_ascii=True) + "\n"
    if hasattr(stream, "buffer"):
        stream.buffer.write(line.encode("utf-8"))
        stream.buffer.flush()
    else:
        stream.write(line)
        stream.flush()


def main(argv: Sequence[str] | None = None) -> int:
    del argv
    global _IN_WORKER
    _IN_WORKER = True
    # Mark both module name and environment so running via `python -m peach.vision_worker`
    # (`__main__`) can never spawn a nested worker when importing `peach.vision_worker`.
    os.environ["_PEACH_VISION_WORKER"] = "1"
    loaded_mod = sys.modules.get("peach.vision_worker")
    if loaded_mod is not None:
        loaded_mod._IN_WORKER = True
    logging.basicConfig(stream=sys.stderr, level=logging.INFO)
    idle_timeout = _idle_timeout_seconds()
    rpc_out = sys.stdout
    real_stdout = sys.stdout
    # Any stray print() from libraries must go to stderr, never corrupting stdout JSON-RPC.
    sys.stdout = sys.stderr

    # Pre-import numpy and cv2 BEFORE starting the stdin reader thread: on Windows,
    # initializing numpy/OpenBLAS while another thread is blocked inside ReadFile on
    # an anonymous stdin pipe can deadlock the worker indefinitely.
    try:
        import numpy  # noqa: F401
        import cv2  # noqa: F401
    except ImportError:
        pass

    inbox: queue.Queue[bytes | None] = queue.Queue()
    stdin_buffer = sys.stdin.buffer

    def read_stdin() -> None:
        try:
            while True:
                raw_line = stdin_buffer.readline()
                if not raw_line:
                    break
                inbox.put(raw_line)
        except (OSError, ValueError):
            pass
        finally:
            inbox.put(None)

    threading.Thread(target=read_stdin, name="PeachVisionStdin", daemon=True).start()
    cache = _ModelCache()
    try:
        while True:
            try:
                raw_line = inbox.get(timeout=idle_timeout)
            except queue.Empty:
                # Exit immediately on idle timeout: on Windows, normal interpreter shutdown
                # can deadlock closing sys.stdin while the daemon reader thread is in ReadFile.
                try:
                    if hasattr(rpc_out, "buffer"):
                        rpc_out.buffer.flush()
                    else:
                        rpc_out.flush()
                    sys.stderr.flush()
                except OSError:
                    pass
                os._exit(0)
            if raw_line is None:
                return 0
            raw_line = raw_line.strip()
            if not raw_line:
                continue
            try:
                request = json.loads(raw_line.decode("utf-8"))
            except (UnicodeDecodeError, ValueError) as error:
                _write_json(
                    rpc_out,
                    {"id": None, "error": _serialize_error(error), "events": [], "downloaded": 0},
                )
                continue
            if str(request.get("op") or "") == "shutdown":
                _write_json(
                    rpc_out,
                    {"id": request.get("id"), "result": True, "events": [], "downloaded": 0},
                )
                return 0
            _write_json(rpc_out, _handle_request(cache, request))
    finally:
        sys.stdout = real_stdout


if __name__ == "__main__":
    raise SystemExit(main())
