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

from .anime_rules import parse_anime_filename
from .anime_words import TAG_ANIME, TAG_HENTAI
from .web_anime import _search_anilist_hentai, _search_subjects
from .web_catalog import VISIBLE_CATALOG_ASSET

SOURCE_ORIGIN = "anime_auto_origin"
SOURCE_ONLINE = "anime_auto_online"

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
            return ("hentai", int(item["id"]), str(item.get("title") or ""), "anilist")

    bgm = _search_subjects(query, sort="match", limit=5, offset=0, mode="anime")
    for item in bgm.get("items") or []:
        if _norm(item.get("title")) == norm_q or _norm(item.get("original_title")) == norm_q:
            return ("anime", int(item["id"]), str(item.get("title") or ""), "bangumi")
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
        "tier": "origin",
        "mode": kind,
        "tag": target_tag,
        "source": SOURCE_ORIGIN,
        "confidence": 1.0,
        "ref_id": ref_id,
        "matched_title": str(task.get("title") or task.get("display_name") or ""),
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
        "tier": "online",
        "mode": kind,
        "tag": target_tag,
        "source": SOURCE_ONLINE,
        "confidence": 0.95,
        "ref_id": ref_id,
        "provider": provider,
        "matched_title": matched_title,
    }


def plan_auto_classify(contract, *, limit: int = 100) -> list[dict[str, Any]]:
    """扫描尚未被明确标为 `anime`/`hentai` 的可见视频，产出三层分类计划（纯只读）。"""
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
                SELECT a.id, a.name, a.path, a.code, a.series, a.catalog_title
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

    online_cache: dict[str, tuple[str, int, str, str] | None] = {}
    results: list[dict[str, Any]] = []

    for asset in assets:
        code = str(asset.get("code") or "").strip()
        if code and _JAV_CODE_RE.match(code):
            continue
        tags = existing_tags.get(int(asset["id"]), set())
        task = _match_task(asset, tasks)
        if task:
            handled, planned = _plan_origin_match(asset, task, tags, online_cache)
            if handled:
                if planned:
                    results.append(planned)
                continue
        planned = _plan_online_match(asset, tags, online_cache)
        if planned:
            results.append(planned)

    return results


def w_anime_auto_classify(contract, body):
    """预览或执行动漫/里番自动分类（默认仅预览 `apply=False`；`apply=True` 写入带 source 的可撤回标签）。"""
    payload = body or {}
    apply_changes = bool(payload.get("apply"))
    limit = int(payload.get("limit") or 100)
    items = plan_auto_classify(contract, limit=limit)
    applied = 0
    if apply_changes and items:
        with contract.write_transaction() as conn:
            for item in items:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO asset_tag (asset_id, tag, confidence, source)
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        int(item["asset_id"]),
                        str(item["tag"]),
                        float(item["confidence"]),
                        str(item["source"]),
                    ),
                )
                applied += 1
        contract.cache_bust()
    return {
        "ok": True,
        "apply": apply_changes,
        "count": len(items),
        "applied": applied if apply_changes else 0,
        "items": items,
    }
