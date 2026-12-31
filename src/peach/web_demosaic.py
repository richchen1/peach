"""AI 视频去码的 Web API 处理器与单 GPU 顺序消费后台任务。"""
from __future__ import annotations

import logging
import time

from . import demosaic
from .smb_media import is_address as is_smb_address, resolve as resolve_smb
from .task_control import Cancelled, checkpoint
from .task_stages import stage as stage_fields, stage_label
from .user_messages import UserValueError

LOGGER = logging.getLogger(__name__)

MAX_RECENT = 20


def _settings_payload(contract, settings: dict[str, object]) -> dict[str, object]:
    return {
        "ok": True,
        "settings": settings,
        "status": demosaic.settings_status(settings, contract.follow_state_root),
    }


def _resource_monitor(contract):
    from .task_resources import Monitor
    if not hasattr(contract, "task_resource_monitor"):
        with contract.cache_lock:
            if not hasattr(contract, "task_resource_monitor"):
                contract.task_resource_monitor = Monitor(contract.task_runs)
    return contract.task_resource_monitor


def _job_resources(contract, state: dict | None) -> dict[str, object]:
    settings = demosaic.load_settings(contract.follow_state_root)
    active = state is not None and state.get("status") == "running"
    work_dir = state.get("work_dir") if active else None
    temp_disk = demosaic.temp_disk_usage(settings, contract.follow_state_root,
                                         active_work_dir=work_dir or None)
    empty = {
        "cpu": None,
        "gpu": None,
        "vram": None,
        "memory": None,
        "network": None,
        "temp_disk": temp_disk,
        "sampled_at": "",
    }
    if not active or state.get("run_id") is None:
        return empty
    run = contract.task_runs.get(int(state["run_id"]))
    if run is None:
        return empty
    sampled = _resource_monitor(contract).for_run(run)
    if sampled is None:
        return empty
    return {**sampled, "temp_disk": temp_disk}


def _job_snapshot(contract, state: dict | None) -> dict[str, object]:
    pending = demosaic.DemosaicQueue(contract.follow_state_root).list()
    resources = _job_resources(contract, state)
    if state is None:
        return {
            "ok": True,
            "status": "idle",
            "job_id": "",
            "run_id": None,
            "stage": "",
            "stage_code": "",
            "current": None,
            "queue": pending,
            "completed": 0,
            "failed": 0,
            "total": len(pending),
            "recent": [],
            "resources": resources,
        }
    status = str(state.get("status") or "idle")
    return {
        "ok": status != "failed",
        "status": status,
        "job_id": str(state.get("job_id") or ""),
        "run_id": state.get("run_id"),
        "stage": str(state.get("stage") or ""),
        "stage_code": str(state.get("stage_code") or ""),
        "current": state.get("current"),
        "queue": pending,
        "completed": int(state.get("completed", 0)),
        "failed": int(state.get("failed", 0)),
        "total": int(state.get("total", len(pending))),
        "recent": list(state.get("recent") or []),
        "resources": resources,
    }


def _update_task_progress(contract, job_id: str, *, current: int, total: int,
                          stage_id: str, throttle: float | None = None) -> None:
    snapshot = contract.demosaic_job.snapshot() or {}
    if snapshot.get("job_id") != job_id:
        return
    run_id = snapshot.get("run_id")
    if run_id is None:
        return
    extra = {} if throttle is None else {"throttle": throttle}
    contract.task_runs.progress(run_id, current=current, total=total,
                                **stage_label(stage_id), **extra)


def run_demosaic_queue(contract, job_id: str) -> None:
    """单 GPU 顺序消费循环：持续弹出新追加的队列项直到队列为空。"""
    job = contract.demosaic_job
    queue = demosaic.DemosaicQueue(contract.follow_state_root)
    completed = 0
    failed = 0
    recent: list[dict[str, object]] = []

    while True:
        checkpoint()
        item = queue.pop()
        if item is None:
            break
        remaining_items = queue.list()
        total = completed + failed + 1 + len(remaining_items)
        settings = demosaic.load_settings(contract.follow_state_root)
        preset = str(item.get("preset") or settings.get("preset") or "standard")
        current = {
            "asset_id": int(item["asset_id"]),
            "name": str(item.get("name") or ""),
            "code": str(item.get("code") or ""),
            "preset": preset,
            "percent": 0,
            "processed_frames": 0,
            "speed_fps": None,
            "remaining": "",
        }
        job.update(
            job_id,
            **stage_fields("demosaic.prepare"),
            current=current,
            queue=remaining_items,
            completed=completed,
            failed=failed,
            total=total,
            recent=list(recent),
        )
        done_before = completed + failed
        _update_task_progress(contract, job_id, current=done_before, total=total,
                              stage_id="demosaic.prepare")

        def on_stage(stage_id: str, _current: int = done_before, _total: int = total) -> None:
            job.update(job_id, **stage_fields(stage_id))
            _update_task_progress(contract, job_id, current=_current, total=_total,
                                  stage_id=stage_id)

        def on_progress(info: dict[str, object]) -> None:
            with job.editing(job_id) as state:
                if state is None or not isinstance(state.get("current"), dict):
                    return
                state["current"] = {
                    **state["current"],
                    "percent": int(info.get("percent", 0)),
                    "processed_frames": int(info.get("processed_frames", 0)),
                    "speed_fps": info.get("speed_fps"),
                    "remaining": str(info.get("remaining") or ""),
                }

        def on_work_dir(path: str) -> None:
            job.update(job_id, work_dir=path)

        try:
            outcome = demosaic.process_asset(
                contract, item, settings,
                on_stage=on_stage,
                on_progress=on_progress,
                on_work_dir=on_work_dir,
            )
            completed += 1
            recent.insert(0, {
                "asset_id": int(item["asset_id"]),
                "name": str(item.get("name") or ""),
                "status": "succeeded",
                "output_name": str(outcome.get("output_name") or ""),
                "output_asset_id": outcome.get("output_asset_id"),
                "error": "",
            })
        except Cancelled:
            job.update(
                job_id,
                current=None,
                work_dir="",
                queue=queue.list(),
                completed=completed,
                failed=failed,
                recent=list(recent[:MAX_RECENT]),
            )
            raise
        except Exception as error:  # noqa: BLE001 — 单项失败记录后继续消化后续队列
            LOGGER.warning("Demosaic failed for asset %s: %s", item.get("asset_id"), error)
            failed += 1
            recent.insert(0, {
                "asset_id": int(item["asset_id"]),
                "name": str(item.get("name") or ""),
                "status": "failed",
                "output_name": "",
                "output_asset_id": None,
                "error": str(error),
            })
        recent = recent[:MAX_RECENT]
        done_count = completed + failed
        pending_now = queue.list()
        job.update(
            job_id,
            current=None,
            work_dir="",
            queue=pending_now,
            completed=completed,
            failed=failed,
            total=done_count + len(pending_now),
            recent=list(recent),
        )
        _update_task_progress(contract, job_id, current=done_count,
                              total=done_count + len(pending_now),
                              stage_id="demosaic.done", throttle=0)

    total = completed + failed
    job.update(
        job_id,
        **stage_fields("demosaic.done"),
        status="complete",
        current=None,
        work_dir="",
        queue=[],
        completed=completed,
        failed=failed,
        total=total,
        recent=list(recent),
        completed_at=time.time(),
    )


def q_demosaic_settings(contract, args=None) -> dict[str, object]:
    settings = demosaic.load_settings(contract.follow_state_root)
    return _settings_payload(contract, settings)


def w_demosaic_settings(contract, body=None) -> dict[str, object]:
    if not isinstance(body, dict):
        raise UserValueError("errors.demosaic.invalidPath", {"field": "settings"})
    updated = demosaic.save_settings(contract.follow_state_root, body)
    return _settings_payload(contract, updated)


def q_demosaic_jobs(contract, args=None) -> dict[str, object]:
    return _job_snapshot(contract, contract.demosaic_job.snapshot())


def _parse_asset_ids(raw: object) -> list[int]:
    if not isinstance(raw, list) or not raw:
        raise UserValueError("errors.demosaic.invalidAssetIds")
    ids: list[int] = []
    seen: set[int] = set()
    for value in raw:
        if type(value) is not int or value <= 0:
            raise UserValueError("errors.demosaic.invalidAssetIds")
        if value not in seen:
            seen.add(value)
            ids.append(value)
    return ids


def _resolve_preset(body: dict, settings: dict[str, object]) -> str:
    preset_raw = body.get("preset")
    if preset_raw is None:
        return str(settings.get("preset") or "standard")
    if preset_raw in demosaic.PRESET_CHOICES:
        return str(preset_raw)
    raise UserValueError("errors.demosaic.invalidPreset",
                         {"choices": "/".join(demosaic.PRESET_CHOICES)})


def _filter_eligible_assets(contract, asset_ids: list[int], preset: str) -> tuple[list[dict[str, object]], int]:
    placeholders = ",".join("?" for _ in asset_ids)
    with contract.read_connection() as connection:
        rows = connection.execute(
            f"SELECT id,location,path,name,code,medium,disposal FROM asset WHERE id IN ({placeholders})",
            asset_ids,
        ).fetchall()
    by_id = {int(row["id"]): row for row in rows}
    eligible: list[dict[str, object]] = []
    skipped = 0
    smb_count = 0
    for asset_id in asset_ids:
        row = by_id.get(asset_id)
        if row is None or row["disposal"] is not None:
            skipped += 1
            continue
        location = str(row["location"] or "")
        medium = str(row["medium"] or "video")
        name = str(row["name"] or "")
        raw_path = str(row["path"] or "")
        if location == "online" or medium != "video" or name.lower().endswith(".iso"):
            skipped += 1
            continue
        if is_smb_address(raw_path) or resolve_smb(raw_path) is not None:
            smb_count += 1
            skipped += 1
            continue
        eligible.append({
            "asset_id": asset_id,
            "name": name,
            "code": str(row["code"] or ""),
            "preset": preset,
        })
    if not eligible and smb_count > 0:
        raise UserValueError("errors.demosaic.smbUnsupported")
    if not eligible:
        raise UserValueError("errors.demosaic.noValidAssets")
    return eligible, skipped


def _active_asset_id(state: dict | None) -> int | None:
    if not state or state.get("status") != "running":
        return None
    current = state.get("current")
    if isinstance(current, dict) and type(current.get("asset_id")) is int:
        return int(current["asset_id"])
    return None


def w_demosaic_enqueue(contract, body=None) -> dict[str, object]:
    body = body if isinstance(body, dict) else {}
    settings = demosaic.load_settings(contract.follow_state_root)
    if not demosaic.settings_status(settings, contract.follow_state_root)["configured"]:
        raise UserValueError("errors.demosaic.notConfigured")

    asset_ids = _parse_asset_ids(body.get("asset_ids"))
    preset = _resolve_preset(body, settings)
    eligible, skipped = _filter_eligible_assets(contract, asset_ids, preset)

    current_state = contract.demosaic_job.snapshot()
    queue = demosaic.DemosaicQueue(contract.follow_state_root)
    added, already_queued = queue.enqueue(eligible, active_asset_id=_active_asset_id(current_state))

    snapshot = current_state
    if added > 0 and (current_state is None or current_state.get("status") != "running"):
        pending_count = len(queue.list())
        snapshot = contract.demosaic_job.start(
            lambda job_id: run_demosaic_queue(contract, job_id),
            initial={
                **stage_fields("demosaic.prepare"),
                "current": None,
                "completed": 0,
                "failed": 0,
                "total": pending_count,
                "recent": [],
            },
            restart=True,
        )

    return {
        **_job_snapshot(contract, snapshot),
        "ok": True,
        "added": added,
        "skipped": skipped,
        "already_queued": already_queued,
    }


def w_demosaic_queue(contract, body=None) -> dict[str, object]:
    body = body if isinstance(body, dict) else {}
    action = body.get("action")
    queue = demosaic.DemosaicQueue(contract.follow_state_root)
    if action == "remove":
        asset_id = body.get("asset_id")
        if type(asset_id) is not int or asset_id <= 0:
            raise UserValueError("errors.demosaic.invalidAssetId")
        queue.remove(asset_id)
    elif action == "clear":
        queue.clear()
    elif action == "stop":
        contract.demosaic_job.stop(resume=False)
    else:
        raise UserValueError("errors.demosaic.invalidAction")
    return _job_snapshot(contract, contract.demosaic_job.snapshot())
