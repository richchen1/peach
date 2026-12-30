"""动漫与里番专属自动补全：在线匹配 Bangumi / AniList 并补齐资料与官方封面。"""
from __future__ import annotations

import threading
import weakref
from collections.abc import Callable
from typing import Any

from . import anime_metadata, media_libraries, settings_file
from .anime_words import TAG_HENTAI
from .web_catalog import VISIBLE_CATALOG_ASSET
from .western_artwork import artwork_key

_MAX_LOOKUPS = 30
_JOB_LOCK = threading.Lock()
_JOB_STATES: "weakref.WeakKeyDictionary[Any, dict[str, Any]]" = weakref.WeakKeyDictionary()


def _idle_state() -> dict[str, Any]:
    return {
        "status": "idle",
        "phase": "idle",
        "apply": False,
        "covers_only": False,
        "mode": "anime",
        "checked": 0,
        "total": 0,
        "matched": 0,
        "applied_covers": 0,
        "applied_metadata": 0,
        "current_name": "",
        "current_title": "",
        "items": [],
        "error": "",
    }


def _snapshot_state(contract) -> dict[str, Any]:
    with _JOB_LOCK:
        state = _JOB_STATES.get(contract)
        if state is None:
            return _idle_state()
        return {**state, "items": list(state.get("items") or ())}


def _update_state(contract, **patch: Any) -> dict[str, Any]:
    with _JOB_LOCK:
        state = _JOB_STATES.get(contract)
        if state is None:
            state = _idle_state()
            _JOB_STATES[contract] = state
        state.update(patch)
        return {**state, "items": list(state.get("items") or ())}


def _mode_clause(config, keywords, mode: str) -> tuple[str, list[Any]]:
    if mode == "hentai":
        return media_libraries.hentai_predicate()
    if mode == "anime":
        a_clause, a_params = media_libraries.anime_predicate(config, keywords=keywords)
        not_h_clause, not_h_params = media_libraries.hentai_predicate(negate=True)
        return f"({a_clause}) AND ({not_h_clause})", [*a_params, *not_h_params]
    return media_libraries.anime_predicate(config, keywords=keywords)


def _needs_completion(contract, row: dict[str, Any], *, covers_only: bool) -> bool:
    key = artwork_key(int(row["id"]), row.get("code"))
    if not contract.has_cover(key):
        return True
    if covers_only:
        return False
    return not all(str(row.get(col) or "").strip() for col in ("original_title", "release_date", "series"))


def _missing_field_names(row: dict[str, Any], match: anime_metadata.AnimeMatch) -> list[str]:
    fields: list[str] = []
    if match.title and not str(row.get("catalog_title") or "").strip():
        fields.append("catalog_title")
    if match.original_title and not str(row.get("original_title") or "").strip():
        fields.append("original_title")
    if match.air_date and not str(row.get("release_date") or "").strip():
        fields.append("release_date")
    if match.title and not str(row.get("series") or "").strip():
        fields.append("series")
    return fields


def _load_candidates(contract, *, mode: str, asset_ids: list[int] | None, limit: int):
    from .web_settings import anime_keywords
    config = settings_file.active()
    keywords = anime_keywords(contract)
    roots = tuple(root for paths in config.locations.values() for root in paths)
    with contract.read_connection() as conn:
        if asset_ids:
            marks = ",".join("?" for _ in asset_ids)
            assets = [
                dict(r) for r in conn.execute(
                    f"SELECT a.id, a.name, a.path, a.code, a.series, a.catalog_title, a.original_title, a.release_date "
                    f"FROM asset a WHERE a.id IN ({marks}) AND {VISIBLE_CATALOG_ASSET} ORDER BY a.id DESC",
                    asset_ids,
                ).fetchall()
            ]
        else:
            clause, params = _mode_clause(config, keywords, mode)
            assets = [
                dict(r) for r in conn.execute(
                    f"SELECT a.id, a.name, a.path, a.code, a.series, a.catalog_title, a.original_title, a.release_date "
                    f"FROM asset a WHERE {VISIBLE_CATALOG_ASSET} AND ({clause}) ORDER BY a.id DESC LIMIT ?",
                    [*params, max(1, min(200, int(limit)))],
                ).fetchall()
            ]
        origins: dict[int, str] = {}
        tags_map: dict[int, set[str]] = {}
        if assets:
            ids = [int(a["id"]) for a in assets]
            marks = ",".join("?" for _ in ids)
            origin_tasks = conn.execute(
                "SELECT asset_id, origin, ledger_path FROM download_task "
                "WHERE origin LIKE 'anime:%' OR origin LIKE 'hentai:%' ORDER BY id DESC"
            ).fetchall()
            for r in origin_tasks:
                if r[0] is not None:
                    origins.setdefault(int(r[0]), str(r[1]))
            # 同一落地文件夹内的多集视频共享同一条下载任务的 origin
            folder_origins = [
                (str(r[2] or "").strip().rstrip("\\/").casefold(), str(r[1]))
                for r in origin_tasks
                if str(r[2] or "").strip()
            ]
            for asset in assets:
                aid = int(asset["id"])
                if aid in origins:
                    continue
                apath = str(asset.get("path") or "").strip().casefold()
                if not apath:
                    continue
                for folder, origin in folder_origins:
                    if apath == folder or apath.startswith(folder + "\\") or apath.startswith(folder + "/"):
                        origins[aid] = origin
                        break
            for r in conn.execute(
                f"SELECT asset_id, tag FROM asset_tag WHERE asset_id IN ({marks})",
                ids,
            ).fetchall():
                tags_map.setdefault(int(r[0]), set()).add(str(r[1]))
    return assets, origins, tags_map, roots


def _public_item(item: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in item.items() if not k.startswith("_")}


def _ensure_series_playlists(
    conn,
    *,
    mode: str,
    keywords: tuple[str, ...] | list[str] | None = None,
    series_names: set[str] | None = None,
) -> int:
    """为至少 2 集且尚无播放列表的动漫/里番系列自动创建播放列表（按自然文件名排序）。"""
    from .web_playlists import DEFAULT_PROFILE_ID, _sort_by_natural_name

    config = settings_file.active()
    clause, params = _mode_clause(config, keywords, mode)
    rows = conn.execute(
        f"SELECT a.id, a.series FROM asset a "
        f"WHERE {VISIBLE_CATALOG_ASSET} AND ({clause}) "
        f"AND a.series IS NOT NULL AND trim(a.series) <> ''",
        params,
    ).fetchall()
    groups: dict[str, list[int]] = {}
    for aid, series in rows:
        sname = str(series or "").strip()
        if not sname:
            continue
        if series_names is not None and sname not in series_names:
            continue
        groups.setdefault(sname, []).append(int(aid))

    now = "strftime('%Y-%m-%dT%H:%M:%fZ','now')"
    created = 0
    for sname, raw_ids in groups.items():
        if len(raw_ids) < 2:
            continue
        marks = ",".join("?" for _ in raw_ids)
        existing = conn.execute(
            f"SELECT p.id FROM playlist p "
            f"LEFT JOIN playlist_item pi ON pi.playlist_id = p.id "
            f"WHERE p.profile_id=? AND (p.name=? OR pi.asset_id IN ({marks})) LIMIT 1",
            (DEFAULT_PROFILE_ID, sname, *raw_ids),
        ).fetchone()
        if existing is not None:
            continue
        ordered = _sort_by_natural_name(conn, raw_ids)
        if not ordered:
            continue
        cursor = conn.execute(
            f"INSERT INTO playlist(profile_id,name,source_kind,source_seed_asset_id,"
            f"current_asset_id,created_at,updated_at) VALUES(?,?, 'manual', NULL, ?, {now}, {now})",
            (DEFAULT_PROFILE_ID, sname, ordered[0]),
        )
        pid = int(cursor.lastrowid)
        conn.executemany(
            f"INSERT INTO playlist_item(playlist_id,asset_id,position,added_at) VALUES(?,?,?,{now})",
            [(pid, aid, pos) for pos, aid in enumerate(ordered)],
        )
        created += 1
    return created


def _rename_matched_playlists(conn, cn_by_asset: dict[int, str]) -> int:
    ids = [aid for aid, title in cn_by_asset.items() if title]
    if not ids:
        return 0
    marks = ",".join("?" for _ in ids)
    rows = conn.execute(
        f"SELECT DISTINCT p.id, p.name, pi.asset_id FROM playlist p "
        f"JOIN playlist_item pi ON pi.playlist_id = p.id WHERE pi.asset_id IN ({marks})",
        ids,
    ).fetchall()
    seen: set[int] = set()
    renamed = 0
    for pid, pname, aid in rows:
        pid_int = int(pid)
        if pid_int in seen:
            continue
        cn_title = cn_by_asset.get(int(aid), "")
        if anime_metadata.needs_chinese_rename(str(pname or ""), cn_title):
            conn.execute(
                "UPDATE playlist SET name=?, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id=?",
                (cn_title, pid_int),
            )
            seen.add(pid_int)
            renamed += 1
    return renamed


def plan_anime_completion(
    contract,
    *,
    mode: str = "all",
    asset_ids: list[int] | None = None,
    limit: int = 50,
    covers_only: bool = False,
    on_progress: Callable[[dict[str, Any]], None] | None = None,
) -> list[dict[str, Any]]:
    """扫描需要补全的动漫/里番条目并返回预览计划（纯只读）。"""
    resolved_mode = mode if mode in {"anime", "hentai"} else "all"
    assets, origins, tags_map, roots = _load_candidates(
        contract, mode=resolved_mode, asset_ids=asset_ids, limit=limit,
    )
    pending = [row for row in assets if _needs_completion(contract, row, covers_only=covers_only)]
    total = len(pending)
    if on_progress is not None:
        on_progress({"phase": "matching", "checked": 0, "total": total, "matched": 0, "items": []})

    online_cache: dict[Any, anime_metadata.AnimeMatch | None] = {}
    items: list[dict[str, Any]] = []
    mode_hint = None if resolved_mode == "all" else resolved_mode
    for idx, row in enumerate(pending, start=1):
        if len(online_cache) >= _MAX_LOOKUPS:
            break
        aid = int(row["id"])
        name = str(row.get("name") or "")
        if on_progress is not None:
            on_progress({"phase": "matching", "checked": idx - 1, "total": total, "current_name": name})
        tags = tags_map.get(aid, set())
        hint = "hentai" if (mode_hint == "hentai" or TAG_HENTAI in tags) else mode_hint
        match = anime_metadata.resolve_anime_match(
            row,
            mode_hint=hint,
            origin_hint=origins.get(aid),
            library_roots=roots,
            tags=tags,
            cache=online_cache,
        )
        if match is not None:
            key = artwork_key(aid, row.get("code"))
            will_cover = bool(match.cover_url) and not contract.has_cover(key)
            will_fields = [] if covers_only else _missing_field_names(row, match)
            if will_cover or will_fields:
                items.append({
                    "asset_id": aid,
                    "name": name,
                    "code": str(row.get("code") or ""),
                    "mode": match.mode,
                    "provider": match.provider,
                    "subject_id": match.subject_id,
                    "matched_title": match.title,
                    "original_title": match.original_title,
                    "air_date": match.air_date,
                    "cover_url": match.cover_url,
                    "url": match.url,
                    "tier": match.tier,
                    "will_fill_cover": will_cover,
                    "will_fill_fields": will_fields,
                    "_match": match,
                    "_row": row,
                })
        if on_progress is not None:
            on_progress({
                "phase": "matching",
                "checked": idx,
                "total": total,
                "matched": len(items),
                "current_name": name,
                "current_title": items[-1]["matched_title"] if items else "",
                "items": [_public_item(it) for it in items[-30:]],
            })
    return items


def _execute_completion(
    contract,
    *,
    apply_changes: bool,
    mode: str,
    covers_only: bool,
    limit: int,
    asset_ids: list[int] | None,
    on_progress: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    planned = plan_anime_completion(
        contract,
        mode=mode,
        asset_ids=asset_ids,
        limit=limit,
        covers_only=covers_only,
        on_progress=on_progress,
    )
    applied_covers = 0
    applied_metadata = 0
    if apply_changes and planned:
        image_cache: dict[str, tuple[bytes, tuple[int, int]] | None] = {}
        cover_targets = [it for it in planned if it["will_fill_cover"]]
        for idx, item in enumerate(cover_targets, start=1):
            if on_progress is not None:
                on_progress({
                    "phase": "downloading_covers",
                    "checked": idx - 1,
                    "total": len(cover_targets),
                    "current_name": item["name"],
                    "current_title": item["matched_title"],
                    "applied_covers": applied_covers,
                })
            if anime_metadata.install_anime_cover(
                contract.cover_root,
                item["asset_id"],
                item["code"] or None,
                item["_match"],
                image_cache=image_cache,
            ):
                applied_covers += 1
            if on_progress is not None:
                on_progress({
                    "phase": "downloading_covers",
                    "checked": idx,
                    "total": len(cover_targets),
                    "applied_covers": applied_covers,
                })
        if not covers_only:
            if on_progress is not None:
                on_progress({
                    "phase": "writing_metadata",
                    "checked": 0,
                    "total": len(planned),
                    "applied_metadata": 0,
                })
            roots = tuple(root for paths in settings_file.active().locations.values() for root in paths)
            cn_cache: dict[str, str] = {}
            cn_by_asset = {
                int(item["asset_id"]): anime_metadata.resolve_chinese_title(item["_match"], cache=cn_cache)
                for item in planned
            }
            with contract.write_transaction() as conn:
                for idx, item in enumerate(planned, start=1):
                    written = anime_metadata.apply_anime_metadata(
                        conn, item["asset_id"], item["_row"], item["_match"], library_roots=roots,
                    )
                    if written or item["will_fill_fields"]:
                        applied_metadata += 1
                    if on_progress is not None:
                        on_progress({
                            "phase": "writing_metadata",
                            "checked": idx,
                            "total": len(planned),
                            "applied_metadata": applied_metadata,
                        })
                _rename_matched_playlists(conn, cn_by_asset)
        if not covers_only:
            from .web_settings import anime_keywords
            keywords = anime_keywords(contract)
            with contract.write_transaction() as conn:
                applied_metadata += _ensure_series_playlists(conn, mode=mode, keywords=keywords)
        if applied_covers or applied_metadata:
            contract.cache_bust()

    public_items = [_public_item(item) for item in planned]
    return {
        "ok": True,
        "apply": apply_changes,
        "mode": mode,
        "covers_only": covers_only,
        "count": len(public_items),
        "applied_metadata": applied_metadata if apply_changes else 0,
        "applied_covers": applied_covers if apply_changes else 0,
        "items": public_items,
    }


def q_anime_auto_complete(contract, _args=None):
    """查询当前动漫/里番自动补全的实时进度快照。"""
    return _snapshot_state(contract)


def _start_async_completion(
    contract,
    *,
    apply_changes: bool,
    mode: str,
    covers_only: bool,
    limit: int,
    asset_ids: list[int] | None,
) -> dict[str, Any]:
    with _JOB_LOCK:
        current = _JOB_STATES.get(contract)
        if current is not None and current.get("status") == "running":
            return {"ok": True, "started": False, **current, "items": list(current.get("items") or ())}
        initial = {
            **_idle_state(),
            "status": "running",
            "phase": "matching",
            "apply": apply_changes,
            "covers_only": covers_only,
            "mode": mode,
        }
        _JOB_STATES[contract] = initial

    def worker() -> None:
        try:
            result = _execute_completion(
                contract,
                apply_changes=apply_changes,
                mode=mode,
                covers_only=covers_only,
                limit=limit,
                asset_ids=asset_ids,
                on_progress=lambda patch: _update_state(contract, **patch),
            )
            _update_state(
                contract,
                status="complete",
                phase="complete",
                matched=result["count"],
                applied_metadata=result["applied_metadata"],
                applied_covers=result["applied_covers"],
                items=result["items"],
                current_name="",
                error="",
            )
        except Exception as exc:  # noqa: BLE001 - 后台线程异常记入任务状态给前端展示
            _update_state(contract, status="failed", phase="failed", error=str(exc))

    threading.Thread(target=worker, daemon=True, name="peach-anime-complete").start()
    return {"ok": True, "started": True, **_snapshot_state(contract)}


def w_anime_auto_complete(contract, body):
    """预览或执行动漫/里番自动补全（`apply=False` 只预览；`apply=True` 写资料并下载官方封面；`async=True` 后台执行并返回实时进度）。"""
    payload = body or {}
    apply_changes = bool(payload.get("apply"))
    mode = str(payload.get("mode") or "all").strip().lower()
    covers_only = bool(payload.get("covers_only"))
    limit = max(1, min(200, int(payload.get("limit") or 50)))
    raw_ids = payload.get("asset_ids")
    asset_ids = [int(x) for x in raw_ids] if isinstance(raw_ids, list) and raw_ids else None
    if payload.get("async"):
        return _start_async_completion(
            contract,
            apply_changes=apply_changes,
            mode=mode,
            covers_only=covers_only,
            limit=limit,
            asset_ids=asset_ids,
        )
    return _execute_completion(
        contract,
        apply_changes=apply_changes,
        mode=mode,
        covers_only=covers_only,
        limit=limit,
        asset_ids=asset_ids,
    )
