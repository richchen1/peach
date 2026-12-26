"""动漫与里番三层自动分类器（不改表结构，全部写入带明确 source 的可撤回 `asset_tag`）。

层级：
1. `origin` 精确匹配：读取 `download_task` 中 `origin LIKE 'anime:%' OR origin LIKE 'hentai:%'` 的记录
   （`asset_id` / `ledger_path` / 标题匹配），source=`anime_auto_origin`。
2. 在线片名精确识别：对未命中 `origin` 且非 JAV 番号的文件，用 `parse_anime_filename` 提取干净片名，
   先查 AniList Hentai，再查 Bangumi 动画，仅在规范化标题精确匹配时产生结果，source=`anime_auto_online`。
3. 现有关键词/目录规则兜底（由 `anime_rules.py` 与 `media_libraries.py` 在查询时生效）。
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any

from . import junk, media_libraries, settings_file
from .anime_lookup import SOURCE_ONLINE, SOURCE_ORIGIN, resolve_bilingual_anime_title
from .anime_rules import (folder_series_name, format_anime_episode_title,
                          is_anime_extra_filename, parse_anime_filename)
from .anime_words import TAG_ANIME, TAG_HENTAI
from .entities import upsert_asset_entity
from .field_owners import SCAN_FILENAME, is_protected, owner_of, write_owned_fields
from .web_anime import _search_anilist_hentai, _search_subjects
from .web_catalog import VISIBLE_CATALOG_ASSET

_NON_ALNUM_RE = re.compile(r"[\s\-—–_·.,:;!?/\\()（）\[\]【】'\"「」『』]+")
_JAV_CODE_RE = re.compile(r"^[A-Z]{2,6}-\d{2,5}$", re.I)


def _norm(text: str | None) -> str:
    if not text:
        return ""
    value = unicodedata.normalize("NFKC", str(text)).casefold().strip()
    return _NON_ALNUM_RE.sub("", value)


def _parse_origin(origin: str | None) -> tuple[str, int] | None:
    raw = str(origin or "").strip()
    if ":" not in raw:
        return None
    kind, ident = raw.split(":", 1)
    kind = kind.strip().lower()
    if kind not in {"anime", "hentai"}:
        return None
    try:
        num = int(ident.strip())
    except ValueError:
        return None
    return (kind, num) if num > 0 else None


def _match_task(asset: dict[str, Any], tasks: list[dict[str, Any]]) -> dict[str, Any] | None:
    asset_id = asset["id"]
    path = str(asset.get("path") or "")
    name_norm = _norm(asset.get("name"))
    path_norm = _norm(path)
    for task in tasks:
        if task.get("asset_id") and int(task["asset_id"]) == int(asset_id):
            return task
        ledger_path = str(task.get("ledger_path") or "").strip()
        if ledger_path and path and ledger_path.casefold() == path.casefold():
            return task
    for task in tasks:
        for field in ("remote_name", "display_name", "title"):
            token = _norm(task.get(field))
            if token and len(token) >= 3 and (token in name_norm or token in path_norm):
                return task
    return None


def _exact_online_match(query: str) -> tuple[str, int, str, str] | None:
    """返回 `(mode, subject_id, matched_title, source_name)`，仅在规范化标题精确匹配时返回。"""
    norm_q = _norm(query)
    if not norm_q or len(norm_q) < 2:
        return None

    # 先查 AniList Hentai，避免成人动画被误归到普通动漫
    al = _search_anilist_hentai(query, sort="match", limit=5, page=1)
    for item in al.get("items") or []:
        if _norm(item.get("title")) == norm_q or _norm(item.get("original_title")) == norm_q:
            bilingual = resolve_bilingual_anime_title(item.get("title"), source="anilist")
            return ("hentai", int(item["id"]), bilingual or str(item.get("title") or ""), "anilist")

    bgm = _search_subjects(query, sort="match", limit=5, offset=0, mode="anime")
    for item in bgm.get("items") or []:
        if _norm(item.get("title")) == norm_q or _norm(item.get("original_title")) == norm_q:
            bilingual = resolve_bilingual_anime_title(
                item.get("title"), item.get("original_title"), source="bangumi"
            )
            return ("anime", int(item["id"]), bilingual or str(item.get("title") or ""), "bangumi")
    return None


def _check_origin_hentai(
    task_title: str,
    online_cache: dict[str, tuple[str, int, str, str] | None],
) -> tuple[str, int, str, str] | None:
    ck = f"origin_check:{_norm(task_title)}"
    if ck not in online_cache:
        al = _search_anilist_hentai(task_title, sort="match", limit=3, page=1)
        norm_t = _norm(task_title)
        hit = next(
            (
                it for it in (al.get("items") or [])
                if _norm(it.get("title")) == norm_t or _norm(it.get("original_title")) == norm_t
            ),
            None,
        )
        online_cache[ck] = ("hentai", int(hit["id"]), str(hit.get("title") or ""), "anilist") if hit else None
    return online_cache[ck]


def _plan_origin_match(
    asset: dict[str, Any],
    task: dict[str, Any],
    tags: set[str],
    online_cache: dict[str, tuple[str, int, str, str] | None],
) -> tuple[bool, dict[str, Any] | None]:
    parsed = _parse_origin(task.get("origin"))
    if not parsed:
        return False, None
    kind, ref_id = parsed
    if kind == "anime":
        task_title = str(task.get("title") or "").strip()
        if task_title:
            hentai_hit = _check_origin_hentai(task_title, online_cache)
            if hentai_hit:
                kind = "hentai"
                ref_id = hentai_hit[1]
    target_tag = TAG_HENTAI if kind == "hentai" else TAG_ANIME
    if target_tag in tags:
        return True, None
    return True, {
        "asset_id": int(asset["id"]),
        "name": str(asset.get("name") or ""),
        "action": "tag",
        "tier": "origin",
        "mode": kind,
        "tag": target_tag,
        "source": SOURCE_ORIGIN,
        "confidence": 1.0,
        "ref_id": ref_id,
        "matched_title": str(task.get("title") or task.get("display_name") or ""),
        "reason": f"origin:{ref_id}",
    }


def _plan_online_match(
    asset: dict[str, Any],
    tags: set[str],
    online_cache: dict[str, tuple[str, int, str, str] | None],
) -> dict[str, Any] | None:
    info = parse_anime_filename(asset.get("name"), path=asset.get("path"))
    lookup = info.series or info.title
    if not lookup:
        return None
    cache_key = _norm(lookup)
    if cache_key not in online_cache:
        if len(online_cache) >= 20:
            return None
        online_cache[cache_key] = _exact_online_match(lookup)
    matched = online_cache[cache_key]
    if not matched:
        return None
    kind, ref_id, matched_title, provider = matched
    target_tag = TAG_HENTAI if kind == "hentai" else TAG_ANIME
    if target_tag in tags:
        return None
    return {
        "asset_id": int(asset["id"]),
        "name": str(asset.get("name") or ""),
        "action": "tag",
        "tier": "online",
        "mode": kind,
        "tag": target_tag,
        "source": SOURCE_ONLINE,
        "confidence": 0.95,
        "ref_id": ref_id,
        "provider": provider,
        "matched_title": matched_title,
        "reason": f"{provider}:{ref_id}",
    }


def _retitle_proposal(
    asset: dict[str, Any],
    series_candidate: str,
    *,
    is_single: bool,
) -> tuple[str, str]:
    """根据规范系列名和字段归属生成非人工覆盖的 `(proposed_series, proposed_title)`。"""
    owners = asset.get("field_owners")
    name = str(asset.get("name") or "")
    path = str(asset.get("path") or "")
    proposed_series = ""
    proposed_title = ""
    if series_candidate:
        if not is_protected(owner_of(owners, "series")) and str(asset.get("series") or "").strip() != series_candidate:
            proposed_series = series_candidate
        ep_title = format_anime_episode_title(series_candidate, name or path, is_single_video=is_single)
        if ep_title and not is_protected(owner_of(owners, "catalog_title")) and str(asset.get("catalog_title") or "").strip() != ep_title:
            proposed_title = ep_title
    return proposed_series, proposed_title


def _load_auto_classify_inputs(
    contract,
    limit: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[int, set[str]], dict[str, int], dict[int, dict[str, Any]]]:
    with contract.read_connection() as conn:
        tasks = [
            dict(row)
            for row in conn.execute(
                """
                SELECT id, origin, title, display_name, remote_name, ledger_path, asset_id
                FROM download_task
                WHERE origin LIKE 'anime:%' OR origin LIKE 'hentai:%'
                ORDER BY id DESC
                """
            ).fetchall()
        ]
        assets = [
            dict(row)
            for row in conn.execute(
                f"""
                SELECT a.id, a.name, a.path, a.code, a.series, a.catalog_title, a.field_owners
                FROM asset a
                WHERE {VISIBLE_CATALOG_ASSET}
                  AND (a.code IS NULL OR trim(a.code) = '')
                ORDER BY a.id DESC
                LIMIT ?
                """,
                (max(1, min(300, int(limit))),),
            ).fetchall()
        ]
        existing_tags: dict[int, set[str]] = {}
        if assets:
            ids = [int(a["id"]) for a in assets]
            placeholders = ",".join("?" for _ in ids)
            for row in conn.execute(
                f"SELECT asset_id, tag FROM asset_tag WHERE asset_id IN ({placeholders})",
                ids,
            ).fetchall():
                existing_tags.setdefault(int(row[0]), set()).add(str(row[1]))

    folder_video_counts: dict[str, int] = {}
    for asset in assets:
        folder = str(asset.get("path") or "").rpartition("\\")[0].casefold()
        if folder and not is_anime_extra_filename(asset.get("name") or asset.get("path")):
            folder_video_counts[folder] = folder_video_counts.get(folder, 0) + 1

    asset_ids = [int(a["id"]) for a in assets]
    junk_by_id: dict[int, dict[str, Any]] = {}
    if asset_ids:
        scored, dismissed = junk.scored_candidates(contract.database, asset_ids=asset_ids)
        for cand in scored:
            cid = int(cand["id"])
            if cid not in dismissed and cand.get("feedback") != "like" and cand.get("score", 0) >= junk.AUTO_TRASH_SCORE:
                junk_by_id[cid] = cand
    return tasks, assets, existing_tags, folder_video_counts, junk_by_id


def _plan_folder_retitle(
    asset: dict[str, Any],
    tags: set[str],
    is_single: bool,
    online_cache: dict[str, tuple[str, int, str, str] | None],
    roots: tuple[str, ...],
) -> dict[str, Any] | None:
    info = parse_anime_filename(asset.get("name"), path=asset.get("path"), library_roots=roots)
    candidate = folder_series_name(asset.get("path"), roots) or info.series
    series_name = candidate
    if candidate:
        ck = _norm(candidate)
        if ck not in online_cache and len(online_cache) < 20:
            online_cache[ck] = _exact_online_match(candidate)
        matched = online_cache.get(ck)
        if matched and matched[2]:
            series_name = matched[2]
    prop_series, prop_title = _retitle_proposal(asset, series_name, is_single=is_single)
    if not prop_series and not prop_title:
        return None
    return {
        "asset_id": int(asset["id"]),
        "name": str(asset.get("name") or ""),
        "action": "retitle",
        "tier": "online" if series_name != candidate else "folder",
        "mode": "hentai" if TAG_HENTAI in tags else "anime",
        "tag": "",
        "source": SCAN_FILENAME,
        "confidence": 0.95 if series_name != candidate else 0.85,
        "proposed_series": prop_series,
        "proposed_title": prop_title,
        "reason": "bilingual_retitle",
    }


def _plan_asset_action(
    asset: dict[str, Any],
    tags: set[str],
    task: dict[str, Any] | None,
    is_single: bool,
    junk_cand: dict[str, Any] | None,
    is_anime_loc: bool,
    online_cache: dict[str, tuple[str, int, str, str] | None],
    roots: tuple[str, ...],
) -> dict[str, Any] | None:
    aid = int(asset["id"])
    is_anime_tagged = bool(tags & {TAG_ANIME, TAG_HENTAI})
    if junk_cand and (is_anime_tagged or is_anime_loc or task):
        return {
            "asset_id": aid,
            "name": str(asset.get("name") or ""),
            "action": "isolate_junk",
            "tier": "junk",
            "mode": "hentai" if TAG_HENTAI in tags else "anime",
            "tag": "",
            "source": "",
            "confidence": 1.0,
            "reason": str(junk_cand.get("why") or "anime_extra_junk"),
        }
    if task:
        handled, planned = _plan_origin_match(asset, task, tags, online_cache)
        if handled:
            bilingual = resolve_bilingual_anime_title(task.get("title") or task.get("display_name"))
            prop_series, prop_title = _retitle_proposal(asset, bilingual, is_single=is_single)
            if planned:
                if prop_series:
                    planned["proposed_series"] = prop_series
                if prop_title:
                    planned["proposed_title"] = prop_title
                return planned
            if prop_series or prop_title:
                return {
                    "asset_id": aid,
                    "name": str(asset.get("name") or ""),
                    "action": "retitle",
                    "tier": "origin",
                    "mode": "hentai" if TAG_HENTAI in tags else "anime",
                    "tag": "",
                    "source": SCAN_FILENAME,
                    "confidence": 1.0,
                    "proposed_series": prop_series,
                    "proposed_title": prop_title,
                    "reason": "bilingual_retitle",
                }
            return None

    planned = _plan_online_match(asset, tags, online_cache)
    if planned:
        prop_series, prop_title = _retitle_proposal(asset, str(planned.get("matched_title") or ""), is_single=is_single)
        if prop_series:
            planned["proposed_series"] = prop_series
        if prop_title:
            planned["proposed_title"] = prop_title
        return planned

    if is_anime_tagged or is_anime_loc:
        return _plan_folder_retitle(asset, tags, is_single, online_cache, roots)
    return None


def plan_auto_classify(contract, *, limit: int = 100) -> list[dict[str, Any]]:
    """扫描可见视频，产出标签补全、双语改名与历史垃圾短视频隔离计划（纯只读）。"""
    tasks, assets, existing_tags, folder_video_counts, junk_by_id = _load_auto_classify_inputs(contract, limit)
    config = settings_file.active()
    roots = tuple(root for paths in config.locations.values() for root in paths)
    online_cache: dict[str, tuple[str, int, str, str] | None] = {}
    results: list[dict[str, Any]] = []
    for asset in assets:
        code = str(asset.get("code") or "").strip()
        if code and _JAV_CODE_RE.match(code):
            continue
        aid = int(asset["id"])
        folder = str(asset.get("path") or "").rpartition("\\")[0].casefold()
        planned = _plan_asset_action(
            asset,
            existing_tags.get(aid, set()),
            _match_task(asset, tasks),
            folder_video_counts.get(folder, 1) <= 1,
            junk_by_id.get(aid),
            media_libraries.is_anime_asset(config, asset.get("path"), asset.get("name")),
            online_cache,
            roots,
        )
        if planned:
            results.append(planned)
    return results


def w_anime_auto_classify(contract, body):
    """预览或执行动漫/里番自动分类、双语改名与垃圾短视频隔离（默认仅预览 `apply=False`）。"""
    payload = body or {}
    apply_changes = bool(payload.get("apply"))
    limit = int(payload.get("limit") or 100)
    items = plan_auto_classify(contract, limit=limit)
    tag_count = sum(1 for item in items if item.get("action") == "tag")
    retitle_count = sum(1 for item in items if item.get("action") == "retitle")
    junk_count = sum(1 for item in items if item.get("action") == "isolate_junk")
    applied = 0
    if apply_changes and items:
        junk_ids: list[int] = []
        with contract.write_transaction() as conn:
            for item in items:
                aid = int(item["asset_id"])
                action = item.get("action") or "tag"
                if action == "isolate_junk":
                    junk_ids.append(aid)
                    continue
                if action == "tag" and item.get("tag"):
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO asset_tag (asset_id, tag, confidence, source)
                        VALUES (?, ?, ?, ?)
                        """,
                        (
                            aid,
                            str(item["tag"]),
                            float(item["confidence"]),
                            str(item["source"]),
                        ),
                    )
                    applied += 1
                fields: dict[str, object] = {}
                if item.get("proposed_series"):
                    fields["series"] = str(item["proposed_series"])
                if item.get("proposed_title"):
                    fields["catalog_title"] = str(item["proposed_title"])
                if fields:
                    res = write_owned_fields(conn, [aid], fields, SCAN_FILENAME, require_empty=False)
                    if "series" in fields:
                        saved = conn.execute("SELECT series FROM asset WHERE id=?", (aid,)).fetchone()
                        if saved and saved[0] == fields["series"]:
                            upsert_asset_entity(
                                conn, kind="series", name=str(fields["series"]), asset_id=aid,
                                role="series", source=SCAN_FILENAME,
                            )
                    if action == "retitle" and res.written:
                        applied += 1
        if junk_ids:
            isolated_res = junk.isolate(contract.database, asset_ids=junk_ids)
            applied += int(isolated_res.get("isolated") or 0)
        contract.cache_bust()
    return {
        "ok": True,
        "apply": apply_changes,
        "count": len(items),
        "applied": applied if apply_changes else 0,
        "tag_count": tag_count,
        "retitle_count": retitle_count,
        "junk_count": junk_count,
        "items": items,
    }
