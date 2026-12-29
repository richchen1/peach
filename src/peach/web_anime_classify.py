"""动漫与里番三层自动分类器（不改表结构，全部写入带明确 source 的可撤回 `asset_tag`）。

层级：
1. `origin` 精确匹配：读取 `download_task` 中 `origin LIKE 'anime:%' OR origin LIKE 'hentai:%'` 的记录
   （`asset_id` / `ledger_path` / 标题匹配），source=`anime_auto_origin`。
2. 在线片名精确识别：对未命中 `origin` 且非 JAV 番号的文件，用 `parse_anime_filename` 提取干净片名，
   先查 AniList Hentai，再查 Bangumi 动画，仅在规范化标题精确匹配时产生结果，source=`anime_auto_online`。
3. 现有关键词/目录规则兜底（由 `anime_rules.py` 与 `media_libraries.py` 在查询时生效）。

应用分类时（`apply=True`），会一并为缺少本地封面的命中条目从 AniList/Bangumi 下载并原子安装封面到
`poster_root/<asset_id>_4.jpg`（复用 `cover_artwork.install_cover`，不覆盖用户手动更换的封面）。
"""
from __future__ import annotations

import io
import re
import unicodedata
from pathlib import Path
from typing import Any

from PIL import Image

from . import junk, media_libraries, peach_proxy, settings_file
from .anime_lookup import SOURCE_ONLINE, SOURCE_ORIGIN, resolve_bilingual_anime_title
from .anime_rules import (folder_series_name, format_anime_episode_title,
                          is_anime_extra_filename, parse_anime_filename)
from .anime_words import TAG_ANIME, TAG_HENTAI
from .cover_artwork import UserCoverKept, install_cover, is_user_cover
from .entities import upsert_asset_entity
from .field_owners import SCAN_FILENAME, is_protected, owner_of, write_owned_fields
from .web_anime import USER_AGENT, _search_anilist_hentai, _search_subjects, fetch_subject_cover_url
from .web_catalog import VISIBLE_CATALOG_ASSET

COVER_TIMEOUT = 12.0
COVER_MAX_BYTES = 16 * 1024 * 1024
_NON_ALNUM_RE = re.compile(r"[\s\-—–_·.,:;!?/\\()（）\[\]【】'\"「」『』]+")
_JAV_CODE_RE = re.compile(r"^[A-Z]{2,6}-\d{2,5}$", re.I)


def _norm(text: str | None) -> str:
    if not text:
        return ""
    value = unicodedata.normalize("NFKC", str(text)).casefold().strip()
    return _NON_ALNUM_RE.sub("", value)


def _poster_root(contract) -> Path:
    root = getattr(contract, "poster_root", None)
    if root is not None:
        return Path(root)
    from . import settings_file
    return settings_file.active().directory("generated") / "posters"


def _poster_path(contract, asset_id: int) -> Path:
    return _poster_root(contract) / f"{int(asset_id)}_4.jpg"


def _download_cover_jpeg(url: str) -> tuple[bytes, tuple[int, int]] | None:
    target = str(url or "").strip()
    if not target.startswith(("https://", "http://")):
        return None
    headers = {"User-Agent": USER_AGENT, "Accept": "image/*,*/*"}
    with peach_proxy.http_client(timeout=COVER_TIMEOUT, follow_redirects=True) as client:
        with client.stream("GET", target, headers=headers) as resp:
            resp.raise_for_status()
            chunks: list[bytes] = []
            total = 0
            for chunk in resp.iter_bytes():
                total += len(chunk)
                if total > COVER_MAX_BYTES:
                    raise ValueError("cover image exceeds size limit")
                chunks.append(chunk)
            raw = b"".join(chunks)
    with Image.open(io.BytesIO(raw)) as image:
        image.load()
        size = image.size
        out = io.BytesIO()
        image.convert("RGB").save(out, format="JPEG", quality=92)
        return out.getvalue(), size


def _parse_origin_detail(origin: str | None) -> tuple[str, int, str] | None:
    raw = str(origin or "").strip()
    parts = [part.strip() for part in raw.split(":")]
    if len(parts) == 2:
        kind, ident = parts[0].lower(), parts[1]
        source = "anilist" if kind == "hentai" else "bangumi"
    elif len(parts) == 3:
        kind, source, ident = parts[0].lower(), parts[1].lower(), parts[2]
        if source not in {"bangumi", "anilist", "jikan"}:
            return None
    else:
        return None
    if kind not in {"anime", "hentai"}:
        return None
    try:
        num = int(ident)
    except ValueError:
        return None
    return (kind, num, source) if num > 0 else None


def _parse_origin(origin: str | None) -> tuple[str, int] | None:
    detail = _parse_origin_detail(origin)
    return (detail[0], detail[1]) if detail else None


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


def _exact_online_match(query: str) -> tuple[str, int, str, str, str] | None:
    """返回 `(mode, subject_id, matched_title, source_name, cover_url)`，仅在规范化标题精确匹配时返回。"""
    norm_q = _norm(query)
    if not norm_q or len(norm_q) < 2:
        return None

    # 先查 AniList Hentai，避免成人动画被误归到普通动漫
    al = _search_anilist_hentai(query, sort="match", limit=5, page=1)
    for item in al.get("items") or []:
        if _norm(item.get("title")) == norm_q or _norm(item.get("original_title")) == norm_q:
            bilingual = resolve_bilingual_anime_title(item.get("title"), source="anilist")
            return (
                "hentai",
                int(item["id"]),
                bilingual or str(item.get("title") or ""),
                "anilist",
                str(item.get("cover_url") or "").strip(),
            )

    bgm = _search_subjects(query, sort="match", limit=5, offset=0, mode="anime")
    for item in bgm.get("items") or []:
        if _norm(item.get("title")) == norm_q or _norm(item.get("original_title")) == norm_q:
            bilingual = resolve_bilingual_anime_title(
                item.get("title"), item.get("original_title"), source="bangumi"
            )
            return (
                "anime",
                int(item["id"]),
                bilingual or str(item.get("title") or ""),
                "bangumi",
                str(item.get("cover_url") or "").strip(),
            )
    return None


def _check_origin_hentai(
    task_title: str,
    online_cache: dict[str, tuple[str, int, str, str, str] | None],
) -> tuple[str, int, str, str, str] | None:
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
        online_cache[ck] = (
            (
                "hentai",
                int(hit["id"]),
                str(hit.get("title") or ""),
                "anilist",
                str(hit.get("cover_url") or "").strip(),
            )
            if hit
            else None
        )
    return online_cache[ck]


def _resolve_cover_url(
    mode: str,
    ref_id: int,
    cover_url: str,
    cover_cache: dict[tuple[str, str, int], str],
    *,
    source: str | None = None,
) -> str:
    if cover_url:
        return cover_url
    src = str(source or ("anilist" if mode == "hentai" else "bangumi")).strip().lower()
    key = (mode, src, int(ref_id))
    if key not in cover_cache:
        cover_cache[key] = fetch_subject_cover_url(mode, int(ref_id), source=src)
    return cover_cache[key]


def _plan_origin_match(
    asset: dict[str, Any],
    task: dict[str, Any],
    tags: set[str],
    has_cover: bool,
    online_cache: dict[str, tuple[str, int, str, str, str] | None],
    cover_cache: dict[tuple[str, str, int], str],
) -> tuple[bool, dict[str, Any] | None]:
    parsed = _parse_origin_detail(task.get("origin"))
    if not parsed:
        return False, None
    kind, ref_id, provider = parsed
    cover_url = ""
    if kind == "anime" and provider != "jikan":
        task_title = str(task.get("title") or "").strip()
        if task_title:
            hentai_hit = _check_origin_hentai(task_title, online_cache)
            if hentai_hit:
                kind = "hentai"
                ref_id = hentai_hit[1]
                provider = hentai_hit[3]
                cover_url = hentai_hit[4]
    target_tag = TAG_HENTAI if kind == "hentai" else TAG_ANIME
    tag_needed = target_tag not in tags
    if not tag_needed and has_cover:
        return True, None
    if not has_cover:
        cover_url = _resolve_cover_url(kind, ref_id, cover_url, cover_cache, source=provider)
    cover_needed = (not has_cover) and bool(cover_url)
    if not tag_needed and not cover_needed:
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
        "provider": provider,
        "matched_title": str(task.get("title") or task.get("display_name") or ""),
        "reason": f"origin:{ref_id}",
        "cover_url": cover_url,
        "has_cover": has_cover,
        "cover_needed": cover_needed,
        "tag_needed": tag_needed,
    }


def _plan_online_match(
    asset: dict[str, Any],
    tags: set[str],
    has_cover: bool,
    online_cache: dict[str, tuple[str, int, str, str, str] | None],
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
    kind, ref_id, matched_title, provider, cover_url = matched
    target_tag = TAG_HENTAI if kind == "hentai" else TAG_ANIME
    tag_needed = target_tag not in tags
    cover_needed = (not has_cover) and bool(cover_url)
    if not tag_needed and not cover_needed:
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
        "cover_url": cover_url,
        "has_cover": has_cover,
        "cover_needed": cover_needed,
        "tag_needed": tag_needed,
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
    if asset_ids and getattr(contract, "database", None) is not None:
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
    online_cache: dict[str, tuple[str, int, str, str, str] | None],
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
    has_cover: bool,
    is_single: bool,
    junk_cand: dict[str, Any] | None,
    is_anime_loc: bool,
    online_cache: dict[str, tuple[str, int, str, str, str] | None],
    cover_cache: dict[tuple[str, str, int], str],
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
        handled, planned = _plan_origin_match(asset, task, tags, has_cover, online_cache, cover_cache)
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

    planned = _plan_online_match(asset, tags, has_cover, online_cache)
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
    """扫描可见视频，产出标签补全、封面补全、双语改名与历史垃圾短视频隔离计划（纯只读）。"""
    tasks, assets, existing_tags, folder_video_counts, junk_by_id = _load_auto_classify_inputs(contract, limit)
    config = settings_file.active()
    roots = tuple(root for paths in config.locations.values() for root in paths)
    online_cache: dict[str, tuple[str, int, str, str, str] | None] = {}
    cover_cache: dict[tuple[str, str, int], str] = {}
    results: list[dict[str, Any]] = []
    for asset in assets:
        code = str(asset.get("code") or "").strip()
        if code and _JAV_CODE_RE.match(code):
            continue
        aid = int(asset["id"])
        folder = str(asset.get("path") or "").rpartition("\\")[0].casefold()
        has_cover = _poster_path(contract, aid).is_file()
        planned = _plan_asset_action(
            asset,
            existing_tags.get(aid, set()),
            _match_task(asset, tasks),
            has_cover,
            folder_video_counts.get(folder, 1) <= 1,
            junk_by_id.get(aid),
            media_libraries.is_anime_asset(config, asset.get("path"), asset.get("name")),
            online_cache,
            cover_cache,
            roots,
        )
        if planned:
            results.append(planned)
    return results


def _apply_covers(contract, items: list[dict[str, Any]]) -> tuple[int, int]:
    """为缺少本地封面的命中条目下载并原子安装封面，单条失败不影响整批。"""
    applied = 0
    errors = 0
    download_cache: dict[str, tuple[bytes, tuple[int, int]] | None] = {}
    for item in items:
        if not item.get("cover_needed"):
            continue
        url = str(item.get("cover_url") or "").strip()
        if not url:
            continue
        asset_id = int(item["asset_id"])
        target = _poster_path(contract, asset_id)
        if target.is_file() or is_user_cover(target):
            continue
        try:
            if url not in download_cache:
                download_cache[url] = _download_cover_jpeg(url)
            fetched = download_cache[url]
            if not fetched:
                continue
            payload, size = fetched
            evidence = {
                "source": str(item.get("provider") or item.get("source") or "anime_auto"),
                "source_url": url,
                "mode": str(item.get("mode") or "anime"),
                "ref_id": int(item.get("ref_id") or 0),
                "matched_title": str(item.get("matched_title") or ""),
            }
            install_cover(target, f"{asset_id}_4", payload, size, evidence=evidence)
            applied += 1
        except UserCoverKept:
            continue
        except Exception:
            errors += 1
    return applied, errors


def complete_cover_for_origin(contract, *, asset_id: int, origin: str | None, title: str | None = "") -> bool:
    """下载后处理用：按 `anime:<id>` / `hentai:<id>` / `anime:jikan:<id>` 为正片补全本地封面，已存在或失败时安全返回 False。"""
    parsed = _parse_origin_detail(origin)
    if not parsed:
        return False
    target = _poster_path(contract, int(asset_id))
    if target.is_file() or is_user_cover(target):
        return False
    kind, ref_id, provider = parsed
    cover_url = ""
    if kind == "anime" and provider != "jikan" and str(title or "").strip():
        hentai_hit = _check_origin_hentai(str(title).strip(), {})
        if hentai_hit:
            kind = "hentai"
            ref_id = hentai_hit[1]
            provider = hentai_hit[3]
            cover_url = hentai_hit[4]
    if not cover_url:
        cover_url = fetch_subject_cover_url(kind, ref_id, source=provider)
    if not cover_url:
        return False
    try:
        fetched = _download_cover_jpeg(cover_url)
        if not fetched:
            return False
        payload, size = fetched
        evidence = {
            "source": provider,
            "source_url": cover_url,
            "mode": kind,
            "ref_id": int(ref_id),
            "matched_title": str(title or ""),
        }
        install_cover(target, f"{int(asset_id)}_4", payload, size, evidence=evidence)
        return True
    except UserCoverKept:
        return False
    except Exception:
        return False


def w_anime_auto_classify(contract, body):
    """预览或执行动漫/里番自动分类、封面补全、双语改名与垃圾短视频隔离（默认仅预览 `apply=False`）。"""
    payload = body or {}
    apply_changes = bool(payload.get("apply"))
    limit = int(payload.get("limit") or 100)
    items = plan_auto_classify(contract, limit=limit)
    tag_count = sum(1 for item in items if item.get("action") == "tag")
    retitle_count = sum(1 for item in items if item.get("action") == "retitle")
    junk_count = sum(1 for item in items if item.get("action") == "isolate_junk")
    applied = 0
    covers_applied = 0
    cover_errors = 0
    if apply_changes and items:
        junk_ids: list[int] = []
        with contract.write_transaction() as conn:
            for item in items:
                aid = int(item["asset_id"])
                action = item.get("action") or "tag"
                if action == "isolate_junk":
                    junk_ids.append(aid)
                    continue
                if action == "tag" and item.get("tag") and item.get("tag_needed", True):
                    cursor = conn.execute(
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
                    if cursor.rowcount:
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
        covers_applied, cover_errors = _apply_covers(contract, items)
        if applied or covers_applied:
            contract.cache_bust()
    return {
        "ok": True,
        "apply": apply_changes,
        "count": len(items),
        "applied": applied if apply_changes else 0,
        "tag_count": tag_count,
        "retitle_count": retitle_count,
        "junk_count": junk_count,
        "covers_planned": sum(1 for item in items if item.get("cover_needed")),
        "covers_applied": covers_applied if apply_changes else 0,
        "cover_errors": cover_errors if apply_changes else 0,
        "items": items,
    }
