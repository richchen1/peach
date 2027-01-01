"""Tests for vision_worker subprocess isolation and pure-Pillow/math rewrites."""
from __future__ import annotations

import importlib.util
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw, ImageFilter

from peach import (
    cli,
    community_catalog,
    face_detect,
    face_match,
    follow_assets,
    jav_poster_crop,
    vision_worker,
)
from peach.face_detect import FaceModelUnavailable

ROOT = Path(__file__).resolve().parents[1]


def _png_bytes(size=(240, 180), color=(80, 100, 120), mode="RGB") -> bytes:
    buf = io.BytesIO()
    Image.new(mode, size, color).save(buf, format="PNG")
    return buf.getvalue()


def _jpeg_bytes(size=(400, 300), color=(90, 110, 130), mode="RGB") -> bytes:
    buf = io.BytesIO()
    Image.new(mode, size, color).save(buf, format="JPEG", quality=92)
    return buf.getvalue()


def _letterboxed_jpeg(size=(400, 300), bar=60) -> bytes:
    img = Image.new("RGB", size, (0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rectangle((0, bar, size[0], size[1] - bar), fill=(180, 120, 90))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=95)
    return buf.getvalue()


def _textured_image(size=(800, 600), seed=1) -> Image.Image:
    # Pure-stdlib deterministic pseudo-random textured image (no numpy import in parent!).
    import random

    rng = random.Random(seed)
    small_w, small_h = max(8, size[0] // 8), max(8, size[1] // 8)
    data = bytes(rng.randrange(256) for _ in range(small_w * small_h * 3))
    return Image.frombytes("RGB", (small_w, small_h), data).resize(size, Image.Resampling.BILINEAR).filter(
        ImageFilter.GaussianBlur(1)
    )


def _image_to_jpeg(img: Image.Image, quality=95) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality)
    return buf.getvalue()


def _load_build_app_entry():
    path = ROOT / "scripts" / "build_app_entry.py"
    spec = importlib.util.spec_from_file_location("build_app_entry_test", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class PurePillowFollowAssetsTests(unittest.TestCase):
    def test_trim_letterbox_removes_black_bars(self):
        payload = _letterboxed_jpeg((400, 300), bar=60)
        trimmed = follow_assets.trim_letterbox(payload)
        self.assertNotEqual(trimmed, payload)
        size = follow_assets.image_size(trimmed)
        self.assertIsNotNone(size)
        self.assertEqual(size[0], 400)
        self.assertLess(size[1], 220)
        self.assertGreater(size[1], 160)

    def test_trim_letterbox_leaves_full_content_and_too_small_crop(self):
        full = _jpeg_bytes((200, 150), (100, 120, 140))
        self.assertEqual(follow_assets.trim_letterbox(full), full)

        # Tiny bright strip (< 40% height) must not be cropped.
        img = Image.new("RGB", (200, 200), (0, 0, 0))
        ImageDraw.Draw(img).rectangle((0, 90, 200, 110), fill=(255, 255, 255))
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        tiny = buf.getvalue()
        self.assertEqual(follow_assets.trim_letterbox(tiny), tiny)

    def test_trim_letterbox_grayscale_and_invalid(self):
        img = Image.new("L", (200, 200), 0)
        ImageDraw.Draw(img).rectangle((0, 40, 199, 159), fill=200)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        trimmed = follow_assets.trim_letterbox(buf.getvalue())
        size = follow_assets.image_size(trimmed)
        self.assertEqual(size, (200, 120))
        self.assertEqual(follow_assets.trim_letterbox(b"not-an-image"), b"not-an-image")
        self.assertEqual(follow_assets.trim_letterbox(b""), b"")

    def test_image_size_and_shrink_image(self):
        small = _png_bytes((120, 80))
        self.assertEqual(follow_assets.image_size(small), (120, 80))
        self.assertIsNone(follow_assets.image_size(b"garbage"))
        self.assertEqual(follow_assets.shrink_image(small, side=256), small)

        large = _png_bytes((1000, 500), mode="RGBA", color=(40, 80, 120, 200))
        shrunk = follow_assets.shrink_image(large, side=256)
        self.assertNotEqual(shrunk, large)
        self.assertEqual(follow_assets.image_size(shrunk), (256, 128))
        with Image.open(io.BytesIO(shrunk)) as im:
            self.assertEqual(im.format, "JPEG")
        self.assertEqual(follow_assets.shrink_image(b"garbage", side=256), b"garbage")


class PurePythonCosineTests(unittest.TestCase):
    def test_cosine_values(self):
        self.assertAlmostEqual(face_match.cosine((1, 2, 3), (2, 4, 6)), 1.0)
        self.assertAlmostEqual(face_match.cosine((1, 0), (0, 1)), 0.0)
        self.assertAlmostEqual(face_match.cosine((1, 0), (-1, 0)), -1.0)
        self.assertEqual(face_match.cosine((0, 0), (1, 1)), 0.0)
        self.assertEqual(face_match.cosine((1, 2), (1, 2, 3)), 0.0)
        self.assertEqual(face_match.cosine((), ()), 0.0)


class RegistrationTests(unittest.TestCase):
    def test_cli_and_build_entry_register_vision_worker(self):
        self.assertIn("vision-worker", cli.subcommands())
        entry = _load_build_app_entry()
        self.assertIn("vision-worker", entry.READ_HELPERS)


class VisionWorkerLifecycleAndRpcTests(unittest.TestCase):
    def tearDown(self):
        vision_worker.shutdown()

    def test_idle_auto_exit_and_respawn(self):
        with patch.dict(os.environ, {vision_worker.IDLE_ENV: "0.5"}):
            vision_worker.shutdown()
            first = vision_worker.call("ping")
            self.assertTrue(first["ok"])
            first_pid = first["pid"]
            # Second call while alive reuses the same worker process.
            second = vision_worker.call("ping")
            self.assertEqual(second["pid"], first_pid)
            # Wait for idle timeout to exit the worker cleanly.
            proc = vision_worker._CLIENT._proc
            self.assertIsNotNone(proc)
            self.assertEqual(proc.wait(timeout=5.0), 0)
            # Next call transparently spawns a new worker.
            third = vision_worker.call("ping")
            self.assertTrue(third["ok"])
            self.assertNotEqual(third["pid"], first_pid)

    def test_crash_recovery_retries_once(self):
        first = vision_worker.call("ping")
        proc = vision_worker._CLIENT._proc
        self.assertIsNotNone(proc)
        # Kill the worker behind the client's back.
        proc.kill()
        proc.wait(timeout=5.0)
        recovered = vision_worker.call("ping")
        self.assertTrue(recovered["ok"])
        self.assertNotEqual(recovered["pid"], first["pid"])

    def test_cover_models_status_rpc(self):
        status = vision_worker.cover_models_status(allow_download=False)
        self.assertEqual(set(status.keys()), {"face", "spine", "parts"})
        for value in status.values():
            self.assertIsInstance(value, bool)

    def test_same_scene_rpc_parity(self):
        img = _textured_image((800, 600), seed=7)
        full = _image_to_jpeg(img)
        cropped = _image_to_jpeg(img.crop((100, 0, 700, 600)))
        other = _image_to_jpeg(_textured_image((800, 600), seed=99))

        self.assertTrue(vision_worker.same_scene(full, cropped))
        self.assertFalse(vision_worker.same_scene(full, other))

        with patch.dict(os.environ, {vision_worker.IN_PROCESS_ENV: "1"}):
            self.assertTrue(community_catalog.same_scene(full, cropped))
            self.assertFalse(community_catalog.same_scene(full, other))

        # Direct isolated call through community_catalog.same_scene.
        self.assertTrue(community_catalog.same_scene(full, cropped))
        self.assertFalse(community_catalog.same_scene(full, other))

    def test_detect_qr_tiles_rpc(self):
        with tempfile.TemporaryDirectory() as tmp:
            blank = Path(tmp) / "blank.png"
            blank.write_bytes(_png_bytes((128, 128), (240, 240, 240)))
            missing = Path(tmp) / "missing.png"
            results = vision_worker.detect_qr_tiles([blank, missing])
            self.assertEqual(len(results), 2)
            self.assertEqual(results[0], [0, []])
            self.assertIsNone(results[1])

    def test_cover_sidecars_and_recrop_and_face_ops(self):
        with tempfile.TemporaryDirectory() as tmp:
            cover_path = Path(tmp) / "ABW-232.jpg"
            payload = _jpeg_bytes((840, 560), (90, 90, 110))
            cover_path.write_bytes(payload)

            result = vision_worker.cover_sidecars(
                "ABW-232",
                payload,
                (840, 560),
                evidence={"title": "Sample"},
                portrait=None,
                templates=jav_poster_crop.Templates({("ABW", 1.5): 0.704}, {("XYZ", 1.5): 0.705}),
            )
            self.assertIn("records", result)
            self.assertIn(jav_poster_crop.SIDECAR_SUFFIX, result["records"])
            self.assertFalse(result["front_matched"])

            recrop_result = vision_worker.cover_recrop(
                cover_path,
                code="ABW-232",
                title="Sample",
                size=(840, 560),
                templates=jav_poster_crop.Templates({("ABW", 1.5): 0.704}),
                allow_download=False,
            )
            self.assertEqual(recrop_result["px"], [840, 560])
            self.assertIn("box", recrop_result)

            # Check avatar_face_record / shows_a_face / face_embedding / cover_face ops
            # succeed cleanly when models are present, or raise FaceModelUnavailable cleanly.
            status = vision_worker.cover_models_status(allow_download=False)
            if status["face"]:
                rec = vision_worker.avatar_face_record(data=payload, allow_download=False)
                self.assertEqual(rec["px"], [840, 560])
                rec_path = vision_worker.avatar_face_record(path=cover_path, allow_download=False)
                self.assertEqual(rec_path["px"], [840, 560])
                self.assertIsNone(vision_worker.shows_a_face(payload, allow_download=False))
                cface = vision_worker.cover_face(cover_path, "ABW-232", allow_download=False)
                self.assertEqual(cface["px"], [840, 560])
            else:
                with self.assertRaises(FaceModelUnavailable):
                    vision_worker.avatar_face_record(data=payload, allow_download=False)
                with self.assertRaises(FaceModelUnavailable):
                    vision_worker.shows_a_face(payload, allow_download=False)
                with self.assertRaises(FaceModelUnavailable):
                    vision_worker.cover_face(cover_path, "ABW-232", allow_download=False)

            try:
                emb = vision_worker.face_embedding(payload, allow_download=False)
                self.assertIsNone(emb)
            except FaceModelUnavailable:
                pass

    def test_face_model_unavailable_and_observer_propagation(self):
        # Point worker at a non-existent bundled dir and verify FaceModelUnavailable propagates cleanly.
        fake_response = {
            "id": 1,
            "error": {
                "kind": "FaceModelUnavailable",
                "code": "errors.faceDetect.faceModelMissing",
                "params": {"path": "yunet.onnx"},
                "message": "missing",
            },
            "events": [
                {
                    "label": face_detect.MODEL_LABEL,
                    "code": "errors.faceDetect.faceModelMissing",
                    "params": {"path": "yunet.onnx"},
                    "error": "missing",
                }
            ],
            "downloaded": 1,
        }
        observed = []
        before_downloads = face_detect.downloads
        old_observer = face_detect.observer
        try:
            face_detect.observer = lambda label, err: observed.append((label, err))
            vision_worker._replay_face_events(fake_response["events"], fake_response["downloaded"])
            self.assertEqual(face_detect.downloads, before_downloads + 1)
            self.assertEqual(len(observed), 1)
            self.assertEqual(observed[0][0], face_detect.MODEL_LABEL)
            self.assertIsInstance(observed[0][1], FaceModelUnavailable)
            with self.assertRaises(FaceModelUnavailable) as caught:
                vision_worker._raise_remote_error(fake_response["error"])
            self.assertEqual(caught.exception.code, "errors.faceDetect.faceModelMissing")
        finally:
            face_detect.observer = old_observer
            face_detect.downloads = before_downloads

    def test_parent_process_never_imports_numpy_or_cv2(self):
        script = r"""
import io, os, sys, tempfile
from pathlib import Path
from PIL import Image, ImageDraw

os.environ.pop("PEACH_VISION_IN_PROCESS", None)

import peach.api
from peach import avatar_face, community_catalog, face_match, follow_assets, studio_icons, vision_worker

# 1. Pure-Pillow follow_assets
img = Image.new("RGB", (400, 300), (0, 0, 0))
ImageDraw.Draw(img).rectangle((0, 50, 400, 250), fill=(120, 150, 180))
buf = io.BytesIO()
img.save(buf, format="JPEG", quality=92)
raw = buf.getvalue()
trimmed = follow_assets.trim_letterbox(raw)
assert follow_assets.image_size(trimmed) is not None
assert follow_assets.shrink_image(raw, side=200) != raw

# 2. Pure-Python face_match.cosine
assert abs(face_match.cosine((1, 2, 3), (2, 4, 6)) - 1.0) < 1e-9

# 3. Isolated vision ops via subprocess worker
with tempfile.TemporaryDirectory() as tmp:
    p = Path(tmp) / "sample.png"
    Image.new("RGB", (128, 128), (180, 180, 180)).save(p, format="PNG")
    data = p.read_bytes()

    probe = avatar_face.FaceProbe(allow_download=False)
    probe(p)
    probe.on_bytes(data)

    gate = studio_icons.FaceGate()
    gate.unavailable = ""
    vision_worker.cover_models_status(allow_download=False)
    community_catalog.same_scene(data, data)
    vision_worker.detect_qr_tiles([p])
    vision_worker.shutdown()

leaked = [name for name in ("numpy", "cv2") if name in sys.modules]
assert not leaked, f"Unexpected native imports in parent process: {leaked}"
print("CLEAN")
"""
        env = os.environ.copy()
        env["PYTHONPATH"] = str(ROOT / "src")
        env.pop("PEACH_VISION_IN_PROCESS", None)
        completed = subprocess.run(
            [sys.executable, "-c", script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=env,
            timeout=60,
        )
        self.assertEqual(
            completed.returncode,
            0,
            f"stdout:\n{completed.stdout}\nstderr:\n{completed.stderr}",
        )
        self.assertIn("CLEAN", completed.stdout)


if __name__ == "__main__":
    unittest.main()
