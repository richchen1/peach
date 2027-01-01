"""动漫专区的在线资料代理（Bangumi API）与独立「想要」清单。

所有在线查询都经由 Bangumi 公开 API（`api.bgm.tv`，无需 API Key），
带有进程内短时 TTL 缓存与礼貌的 User-Agent。
「想要」清单保存在 `<data_root>/state/anime-wants.json`，不触碰 `ledger.db`。
"""
from __future__ import annotations

import json
import random
import re
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import xml.etree.ElementTree as ET
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from . import anime_lookup, anime_metadata, peach_proxy, settings_file
from .anime_lookup import (
    lookup_bangumi_cn_title as lookup_bangumi_cn_title,
    resolve_bilingual_anime_title as resolve_bilingual_anime_title,
)
from .anime_words import ANIME_CHINESE_SUB_PATTERN, ANIME_COLLECTION_PATTERN, HENTAI_RECENT_DAY_LABELS
from .user_messages import UserValueError

USER_AGENT = anime_metadata.USER_AGENT
BGM_BASE = anime_metadata.BGM_BASE
ANILIST_URL = anime_metadata.ANILIST_URL
JIKAN_BASE = "https://api.jikan.moe/v4"
CACHE_LOCK = anime_lookup.CACHE_LOCK
_CACHE = anime_lookup._CACHE
WANTS_LOCK = threading.Lock()

SEARCH_TTL = anime_metadata.SEARCH_TTL
REQUEST_TIMEOUT = anime_metadata.REQUEST_TIMEOUT

_cache_get = anime_lookup.cache_get
_cache_set = anime_lookup.cache_set
_image_url = anime_lookup._image_url


def _fetch_json(
    url: str,
    *,
    method: str = "GET",
    body: dict[str, Any] | None = None,
    params: dict[str, Any] | None = None,
) -> Any:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    }
    with peach_proxy.http_client(timeout=REQUEST_TIMEOUT, follow_redirects=True) as client:
        resp = client.request(method, url, json=body, params=params, headers=headers)
        resp.raise_for_status()
        return resp.json()

def _normalize_mode(raw: object) -> str:
    return "hentai" if str(raw or "").strip().lower() == "hentai" else "anime"


def _wants_path(mode: str = "anime") -> Path:
    data_root = Path(settings_file.active().data_root)
    filename = "hentai-wants.json" if _normalize_mode(mode) == "hentai" else "anime-wants.json"
    return data_root / "state" / filename


def _load_wants(mode: str = "anime") -> list[dict[str, Any]]:
    path = _wants_path(mode)
    if not path.exists():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    items = payload.get("items") if isinstance(payload, dict) else payload
    return [item for item in items if isinstance(item, dict)] if isinstance(items, list) else []


def _save_wants(items: list[dict[str, Any]], mode: str = "anime") -> None:
    path = _wants_path(mode)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(
        json.dumps({"items": items}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    tmp.replace(path)


def _want_keys(mode: str = "anime") -> set[tuple[str, int]]:
    default_source = "anilist" if _normalize_mode(mode) == "hentai" else "bangumi"
    keys: set[tuple[str, int]] = set()
    for item in _load_wants(mode):
        item_id = int(item.get("id") or 0)
        if item_id <= 0:
            continue
        source = str(item.get("source") or default_source).strip().lower()
        keys.add((source, item_id))
    return keys


def _want_ids(mode: str = "anime") -> set[int]:
    return {item_id for _, item_id in _want_keys(mode)}


def _first(args: dict[str, Any], key: str, default: str = "") -> str:
    value = args.get(key)
    if isinstance(value, list):
        return str(value[0]).strip() if value else default
    if value is None:
        return default
    return str(value).strip()


def _int_arg(args: dict[str, Any], key: str, default: int, *, low: int = 1, high: int = 50) -> int:
    raw = _first(args, key)
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return max(low, min(high, value))


def _jikan_image_url(images: Any) -> str:
    if not isinstance(images, dict):
        return ""
    for fmt in ("jpg", "webp"):
        bucket = images.get(fmt)
        if not isinstance(bucket, dict):
            continue
        for key in ("large_image_url", "image_url", "small_image_url"):
            value = bucket.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return ""


def _jikan_secondary_title(display: str, romaji: str, english: str) -> str:
    if romaji and romaji != display:
        return romaji
    if english and english != display:
        return english
    return display


def _normalize_jikan(raw: dict[str, Any], *, mode: str = "anime") -> dict[str, Any]:
    mal_id = int(raw.get("mal_id") or 0)
    native = str(raw.get("title_japanese") or "").strip()
    romaji = str(raw.get("title") or "").strip()
    english = str(raw.get("title_english") or "").strip()
    display = native or romaji or english
    secondary = _jikan_secondary_title(display, romaji, english)
    aired = raw.get("aired") if isinstance(raw.get("aired"), dict) else {}
    air_date = str(aired.get("from") or "").strip()[:10]
    raw_score = raw.get("score")
    score = round(float(raw_score), 1) if isinstance(raw_score, (int, float)) and raw_score > 0 else None
    genres_raw = raw.get("genres") if isinstance(raw.get("genres"), list) else []
    genres = [str(g.get("name")).strip() for g in genres_raw if isinstance(g, dict) and g.get("name")]
    fmt = str(raw.get("type") or "").strip()
    tags = ([fmt] + genres) if fmt else genres
    item: dict[str, Any] = {
        "id": mal_id,
        "source": "jikan",
        "title": display,
        "original_title": secondary,
        "air_date": air_date,
        "score": score,
        "votes": raw.get("scored_by") or raw.get("members"),
        "rank": raw.get("rank"),
        "episodes": raw.get("episodes"),
        "cover_url": _jikan_image_url(raw.get("images")),
        "summary": str(raw.get("synopsis") or "").strip(),
        "tags": tags[:8],
        "url": str(raw.get("url") or "").strip() or (f"https://myanimelist.net/anime/{mal_id}" if mal_id else ""),
    }
    if mode == "hentai":
        hanime_query = urllib.parse.quote(native or romaji or display)
        item["hanime1_url"] = f"https://hanime1.me/search?query={hanime_query}" if hanime_query else ""
    return item


def _search_jikan(
    keyword: str,
    *,
    sort: str,
    limit: int,
    page: int = 1,
    mode: str = "anime",
    release: str = "all",
) -> dict[str, Any]:
    resolved_mode = _normalize_mode(mode)
    per_page = max(1, min(int(limit), 25))
    params: dict[str, Any] = {"page": max(1, int(page)), "limit": per_page}
    if keyword:
        params["q"] = keyword
    if resolved_mode == "hentai":
        params["genres"] = "12"
    else:
        params["sfw"] = "true"
    if sort == "heat":
        params["order_by"] = "members"
        params["sort"] = "desc"
    elif sort in {"score", "rank"}:
        params["order_by"] = "score"
        params["sort"] = "desc"
    elif sort == "date":
        params["order_by"] = "start_date"
        params["sort"] = "desc"
        if release == "upcoming":
            params["status"] = "upcoming"
    elif not keyword:
        params["order_by"] = "members"
        params["sort"] = "desc"

    cache_key = f"jikan:{resolved_mode}:{keyword}:{sort}:{per_page}:{params['page']}:{release}"
    cached = _cache_get(cache_key)
    if cached is None:
        try:
            data = _fetch_json(f"{JIKAN_BASE}/anime", params=params)
        except (httpx.HTTPError, urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
            return {
                "source": "jikan",
                "mode": resolved_mode,
                "sort": sort,
                "total": 0,
                "items": [],
                "error": str(exc),
            }
        raw_items = data.get("data") if isinstance(data, dict) else []
        pagination = data.get("pagination") if isinstance(data, dict) else {}
        items_info = pagination.get("items") if isinstance(pagination, dict) else {}
        total = int((items_info or {}).get("total") or len(raw_items or []))
        cached = {
            "source": "jikan",
            "mode": resolved_mode,
            "sort": sort,
            "total": total,
            "items": [
                _normalize_jikan(item, mode=resolved_mode)
                for item in (raw_items or [])
                if isinstance(item, dict)
            ],
        }
        _cache_set(cache_key, cached, SEARCH_TTL)

    wanted = _want_keys(resolved_mode)
    return {
        **cached,
        "items": [{**item, "wanted": ("jikan", item["id"]) in wanted} for item in cached["items"]],
    }
def _search_anilist_hentai(
    keyword: str,
    *,
    sort: str,
    limit: int,
    page: int = 1,
    release: str = "all",
) -> dict[str, Any]:
    cached = anime_metadata.search_anilist_hentai(
        keyword, sort=sort, limit=limit, page=page, release=release,
    )
    wanted = _want_keys("hentai")
    return {
        **cached,
        "items": [{**item, "wanted": ("anilist", item["id"]) in wanted} for item in cached["items"]],
    }


def _search_subjects(
    keyword: str,
    *,
    sort: str,
    limit: int,
    offset: int,
    mode: str = "anime",
    extra_filter: dict[str, Any] | None = None,
) -> dict[str, Any]:
    resolved_mode = _normalize_mode(mode)
    cached = anime_metadata.search_bangumi_subjects(
        keyword, sort=sort, limit=limit, offset=offset, mode=resolved_mode, extra_filter=extra_filter,
    )
    wanted = _want_keys(resolved_mode)
    return {
        **cached,
        "items": [{**item, "wanted": ("bangumi", item["id"]) in wanted} for item in cached["items"]],
    }


def fetch_subject_cover_url(mode: str, subject_id: int, source: str | None = None) -> str:
    """按条目 ID 查询 AniList（里番）、Bangumi（动漫）或 Jikan/MAL 的封面 URL，带进程内短时缓存。"""
    resolved_mode = _normalize_mode(mode)
    resolved_source = str(source or "").strip().lower()
    if not subject_id or subject_id <= 0:
        return ""
    cache_key = f"cover:{resolved_mode}:{resolved_source or 'default'}:{int(subject_id)}"
    cached = _cache_get(cache_key)
    if isinstance(cached, str):
        return cached
    cover_url = ""
    try:
        if resolved_source == "jikan":
            data = _fetch_json(f"{JIKAN_BASE}/anime/{int(subject_id)}")
            payload = data.get("data") if isinstance(data, dict) else {}
            if isinstance(payload, dict):
                cover_url = _jikan_image_url(payload.get("images"))
        elif resolved_mode == "hentai":
            query = """
            query ($id: Int) {
              Media(id: $id, type: ANIME) {
                id
                coverImage { extraLarge large medium }
              }
            }
            """
            data = _fetch_json(ANILIST_URL, method="POST", body={"query": query, "variables": {"id": int(subject_id)}})
            media = ((data or {}).get("data") or {}).get("Media") or {}
            cover_obj = media.get("coverImage") if isinstance(media.get("coverImage"), dict) else {}
            cover_url = str(cover_obj.get("extraLarge") or cover_obj.get("large") or cover_obj.get("medium") or "").strip()
        else:
            data = _fetch_json(f"{BGM_BASE}/v0/subjects/{int(subject_id)}")
            if isinstance(data, dict):
                cover_url = _image_url(data.get("images") or data.get("image"))
    except (httpx.HTTPError, urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
        return ""
    _cache_set(cache_key, cover_url, SEARCH_TTL)
    return cover_url


def q_anime_calendar(contract, args):
    """返回 Bangumi 当季新番每日放送表（`mode=hentai` 时从 AniList 返回最新里番 OVA/ONA），并标出哪些已在对应「想要」中。"""
    mode = _normalize_mode(_first(args, "mode", "anime"))
    if mode == "hentai":
        recent = _search_anilist_hentai("", sort="date", limit=30, page=1)
        if recent.get("error"):
            return {"source": "anilist", "mode": "hentai", "days": [], "error": recent["error"]}
        return {
            "source": "anilist",
            "mode": "hentai",
            "days": [
                {
                    "id": 1,
                    **HENTAI_RECENT_DAY_LABELS,
                    "items": recent["items"],
                }
            ] if recent["items"] else [],
        }

    cached = anime_metadata.fetch_bangumi_calendar()
    if cached.get("error"):
        return cached
    wanted = _want_keys("anime")
    return {
        **cached,
        "days": [
            {
                **day,
                "items": [{**item, "wanted": ("bangumi", item["id"]) in wanted} for item in day["items"]],
            }
            for day in cached["days"]
        ],
    }


def _filter_by_release(items: list[dict[str, Any]], release: str) -> list[dict[str, Any]]:
    if release not in {"released", "upcoming"}:
        return items
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    out: list[dict[str, Any]] = []
    for item in items:
        d = str(item.get("air_date") or "").strip()
        if release == "released":
            if d and d <= today:
                out.append(item)
        else:
            if not d or d > today:
                out.append(item)
    return out


_TITLE_PUNCT_RE = re.compile(r"[\s\-—–_·.,:;!?/\\()（）\[\]【】'\"「」『』]+")


def _normalize_catalog_source(raw: object, mode: str) -> str:
    value = str(raw or "").strip().lower()
    if _normalize_mode(mode) == "hentai":
        return value if value in {"anilist", "jikan", "all"} else "anilist"
    return value if value in {"bangumi", "jikan", "all"} else "bangumi"


def _norm_title_key(text: Any) -> str:
    raw = str(text or "").strip()
    if not raw:
        return ""
    return _TITLE_PUNCT_RE.sub("", unicodedata.normalize("NFKC", raw).casefold())


def _item_title_keys(item: dict[str, Any]) -> list[str]:
    keys: list[str] = []
    for field in ("title", "original_title"):
        key = _norm_title_key(item.get(field))
        if key:
            keys.append(key)
    return keys


def _merge_catalog_results(
    primary: dict[str, Any],
    secondary: dict[str, Any],
    *,
    sort: str,
    limit: int,
) -> dict[str, Any]:
    primary_source = str(primary.get("source") or "bangumi")
    secondary_source = str(secondary.get("source") or "jikan")
    warnings = [str(res["error"]) for res in (primary, secondary) if res.get("error")]

    primary_items = list(primary.get("items") or [])
    seen_titles: set[str] = set()
    for item in primary_items:
        seen_titles.update(_item_title_keys(item))

    unique_secondary: list[dict[str, Any]] = []
    for item in secondary.get("items") or []:
        keys = _item_title_keys(item)
        if any(k in seen_titles for k in keys):
            continue
        seen_titles.update(keys)
        unique_secondary.append(item)

    if sort == "date":
        merged = sorted(
            [*primary_items, *unique_secondary],
            key=lambda item: str(item.get("air_date") or ""),
            reverse=True,
        )
    elif sort in {"score", "rank"}:
        merged = sorted(
            [*primary_items, *unique_secondary],
            key=lambda item: (
                item.get("score") is not None,
                float(item.get("score") or 0.0),
            ),
            reverse=True,
        )
    else:
        merged = []
        max_len = max(len(primary_items), len(unique_secondary))
        for idx in range(max_len):
            if idx < len(primary_items):
                merged.append(primary_items[idx])
            if idx < len(unique_secondary):
                merged.append(unique_secondary[idx])

    if limit > 0:
        merged = merged[:limit]

    result: dict[str, Any] = {
        "source": "all",
        "sources": [primary_source, secondary_source],
        "mode": primary.get("mode") or secondary.get("mode") or "anime",
        "sort": sort,
        "total": int(primary.get("total") or 0) + int(secondary.get("total") or 0),
        "items": merged,
    }
    if warnings:
        result["warnings"] = warnings
    if warnings and not merged and len(warnings) >= 2:
        result["error"] = "; ".join(warnings)
    return result


def _discover_primary(
    mode: str,
    keyword: str,
    sort: str,
    limit: int,
    release: str,
    page: int = 1,
) -> dict[str, Any]:
    if mode == "hentai":
        result = _search_anilist_hentai(
            keyword,
            sort=sort,
            limit=limit,
            page=page,
            release=release if sort == "date" else "all",
        )
        if sort == "date" and release != "all":
            return {**result, "release": release, "page": page, "limit": limit, "items": _filter_by_release(result.get("items") or [], release)}
        return {**result, "page": page, "limit": limit}
    offset = (page - 1) * limit
    if sort == "date":
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        current_year = datetime.now(timezone.utc).year
        extra_filter = None
        if not keyword:
            if release == "upcoming":
                extra_filter = {"air_date": [f">{today}"]}
            elif release == "released":
                extra_filter = {"air_date": [f">={current_year - 1}-01-01", f"<={today}"]}
            else:
                extra_filter = {"air_date": [f">={current_year - 1}-01-01"]}
        result = _search_subjects(keyword, sort="heat", limit=limit, offset=offset, mode=mode, extra_filter=extra_filter)
        items = sorted(result.get("items") or [], key=lambda item: item.get("air_date") or "", reverse=True)
        if release != "all":
            items = _filter_by_release(items, release)
        return {**result, "sort": "date", "release": release, "page": page, "limit": limit, "items": items}
    result = _search_subjects(keyword, sort=sort, limit=limit, offset=offset, mode=mode)
    return {**result, "page": page, "limit": limit}


def _discover_jikan(
    mode: str,
    keyword: str,
    sort: str,
    limit: int,
    release: str,
    page: int = 1,
) -> dict[str, Any]:
    result = _search_jikan(
        keyword,
        sort=sort,
        limit=limit,
        page=page,
        mode=mode,
        release=release if sort == "date" else "all",
    )
    if sort == "date" and release != "all":
        return {**result, "release": release, "page": page, "limit": limit, "items": _filter_by_release(result.get("items") or [], release)}
    return {**result, "page": page, "limit": limit}


def _discover_by_source(
    source: str,
    mode: str,
    keyword: str,
    sort: str,
    limit: int,
    release: str,
    page: int,
) -> dict[str, Any]:
    if source == "jikan":
        return _discover_jikan(mode, keyword, sort, limit, release, page=page)
    if source == "all":
        with ThreadPoolExecutor(max_workers=2) as pool:
            primary_future = pool.submit(_discover_primary, mode, keyword, sort, limit, release, page)
            jikan_future = pool.submit(_discover_jikan, mode, keyword, sort, limit, release, page)
            primary = primary_future.result()
            secondary = jikan_future.result()
        merged = _merge_catalog_results(primary, secondary, sort=sort, limit=limit)
        if sort == "date":
            merged["release"] = release
        return {**merged, "page": page, "limit": limit}
    return _discover_primary(mode, keyword, sort, limit, release, page=page)


def q_anime_discover(contract, args):
    """按热度/评分/排名/最新/随机发现动漫或里番作品（支持 Bangumi / AniList / Jikan 及聚合模式）。"""
    mode = _normalize_mode(_first(args, "mode", "anime"))
    source = _normalize_catalog_source(_first(args, "source"), mode)
    keyword = _first(args, "q")
    sort = _first(args, "sort", "heat")
    release = _first(args, "release", "all").lower()
    if release not in {"all", "released", "upcoming"}:
        release = "all"
    limit = _int_arg(args, "limit", 24, low=1, high=50)
    page = _int_arg(args, "page", 1, low=1, high=100)
    seed_raw = _first(args, "seed")
    if sort == "random":
        active_seed = seed_raw or str(int(time.time() * 1000))
        rng = random.Random(f"{active_seed}:{mode}:{source}:{page}:{keyword}")
        pick_page = rng.randint(1, 20)
        result = _discover_by_source(source, mode, keyword, "heat", limit, "all", pick_page)
        items = list(result.get("items") or [])
        if not items and pick_page != 1:
            result = _discover_by_source(source, mode, keyword, "heat", limit, "all", 1)
            items = list(result.get("items") or [])
        rng.shuffle(items)
        return {**result, "sort": "random", "page": page, "limit": limit, "seed": active_seed, "items": items}
    return _discover_by_source(source, mode, keyword, sort, limit, release, page)


def _online_primary(mode: str, keyword: str, sort: str, limit: int, page: int) -> dict[str, Any]:
    if mode == "hentai":
        return _search_anilist_hentai(keyword, sort=sort, limit=limit, page=page)
    offset = (page - 1) * limit
    return _search_subjects(keyword, sort=sort, limit=limit, offset=offset, mode=mode)


def q_anime_online(contract, args):
    """在线动漫或里番目录分页检索（支持 Bangumi / AniList / Jikan 及聚合模式）。"""
    mode = _normalize_mode(_first(args, "mode", "anime"))
    source = _normalize_catalog_source(_first(args, "source"), mode)
    keyword = _first(args, "q")
    sort = _first(args, "sort", "match" if keyword else "rank")
    limit = _int_arg(args, "limit", 20, low=1, high=50)
    page = _int_arg(args, "page", 1, low=1, high=100)
    if source == "jikan":
        result = _search_jikan(keyword, sort=sort, limit=limit, page=page, mode=mode)
        return {**result, "page": page, "limit": limit}
    if source == "all":
        with ThreadPoolExecutor(max_workers=2) as pool:
            primary_future = pool.submit(_online_primary, mode, keyword, sort, limit, page)
            jikan_future = pool.submit(_search_jikan, keyword, sort=sort, limit=limit, page=page, mode=mode)
            primary = primary_future.result()
            secondary = jikan_future.result()
        merged = _merge_catalog_results(primary, secondary, sort=sort, limit=limit)
        return {**merged, "page": page, "limit": limit}
    result = _online_primary(mode, keyword, sort, limit, page)
    return {**result, "page": page, "limit": limit}


def q_anime_wants(contract, args):
    """读取动漫或里番「想要」清单。"""
    mode = _normalize_mode(_first(args, "mode", "anime"))
    with WANTS_LOCK:
        items = _load_wants(mode)
    return {"mode": mode, "items": items, "total": len(items)}


def _wants_fallback_url(source: str, subject_id: int) -> str:
    if source == "jikan":
        return f"https://myanimelist.net/anime/{subject_id}"
    if source == "anilist":
        return f"https://anilist.co/anime/{subject_id}"
    return f"https://bgm.tv/subject/{subject_id}"


def _wants_add(items: list[dict[str, Any]], payload: dict[str, Any], default_source: str, mode: str) -> dict[str, Any]:
    subject_id = int(payload.get("id") or 0)
    title = str(payload.get("title") or "").strip()
    if subject_id <= 0 or not title:
        raise UserValueError("api.playlists.nameRequired")
    source = str(payload.get("source") or default_source).strip().lower()
    existing = next(
        (
            item
            for item in items
            if int(item.get("id") or 0) == subject_id
            and str(item.get("source") or default_source).strip().lower() == source
        ),
        None,
    )
    if existing is None:
        entry = {
            "id": subject_id,
            "source": source,
            "title": title,
            "original_title": str(payload.get("original_title") or "").strip(),
            "air_date": str(payload.get("air_date") or "").strip(),
            "score": payload.get("score"),
            "episodes": payload.get("episodes"),
            "cover_url": str(payload.get("cover_url") or "").strip(),
            "url": str(payload.get("url") or _wants_fallback_url(source, subject_id)).strip(),
            "added_at": datetime.now(timezone.utc).isoformat(),
        }
        items.insert(0, entry)
        _save_wants(items, mode)
    return {"ok": True, "mode": mode, "items": items, "total": len(items)}


def _wants_remove(items: list[dict[str, Any]], payload: dict[str, Any], default_source: str, mode: str) -> dict[str, Any]:
    subject_id = int(payload.get("id") or 0)
    raw_source = payload.get("source")
    if raw_source is not None and str(raw_source).strip():
        source = str(raw_source).strip().lower()
        items = [
            item
            for item in items
            if not (
                int(item.get("id") or 0) == subject_id
                and str(item.get("source") or default_source).strip().lower() == source
            )
        ]
    else:
        items = [item for item in items if int(item.get("id") or 0) != subject_id]
    _save_wants(items, mode)
    return {"ok": True, "mode": mode, "items": items, "total": len(items)}


def w_anime_wants(contract, body):
    """增删动漫或里番「想要」清单（写入 `state/*-wants.json`，不碰 `ledger.db`）。"""
    payload = body or {}
    mode = _normalize_mode(payload.get("mode"))
    action = str(payload.get("action") or "add").strip().lower()
    default_source = "anilist" if mode == "hentai" else "bangumi"
    with WANTS_LOCK:
        items = _load_wants(mode)
        if action == "add":
            return _wants_add(items, payload, default_source, mode)
        if action == "remove":
            return _wants_remove(items, payload, default_source, mode)
        if action == "clear":
            _save_wants([], mode)
            return {"ok": True, "mode": mode, "items": [], "total": 0}
        raise ValueError(f"unsupported anime wants action: {action}")


_MAGNET_HASH_RE = re.compile(r"btih:([0-9a-fA-F]{32,40})")
_MIKAN_SIZE_RE = re.compile(r"(\d+(?:\.\d+)?\s*(?:TB|GB|MB|KB|GiB|MiB|KiB))", re.I)
_CHINESE_SUB_RE = re.compile(ANIME_CHINESE_SUB_PATTERN, re.I)
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_COLLECTION_RE = re.compile(ANIME_COLLECTION_PATTERN, re.I)


def _is_collection_title(title: str) -> bool:
    return bool(_COLLECTION_RE.search(title))


_ZH_SOURCES = frozenset({"mikan", "dmhy"})


def _chinese_priority(item: dict[str, Any]) -> tuple[int, int, int, int]:
    """动画资源排序键（越大越靠前）：(是否合集, 中文/字幕组权重, 是否来自中文源, 做种数)。"""
    title = str(item.get("title") or "")
    source = str(item.get("source") or "")
    is_collection = _is_collection_title(title)
    has_zh_tag = bool(_CHINESE_SUB_RE.search(title))
    from_zh_source = source in _ZH_SOURCES
    has_cjk = bool(_CJK_RE.search(title))
    if has_zh_tag:
        tier = 3
    elif from_zh_source:
        tier = 2
    elif has_cjk:
        tier = 1
    else:
        tier = 0
    seeders = item.get("seeders") if isinstance(item.get("seeders"), int) else -1
    return (1 if is_collection else 0, tier, 1 if from_zh_source else 0, seeders)


def _format_bytes(raw: str | int | None) -> str:
    try:
        value = int(raw or 0)
    except (TypeError, ValueError):
        return ""
    if value <= 1024:
        return ""
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{value} B"
        value /= 1024
    return ""


def _local_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _child_text(elem: ET.Element, name: str) -> str:
    for child in elem:
        if _local_tag(child.tag) == name and child.text:
            return child.text.strip()
    return ""


def _child_attr(elem: ET.Element, name: str, attr: str) -> str:
    for child in elem:
        if _local_tag(child.tag) == name:
            value = child.attrib.get(attr)
            if value:
                return value.strip()
    return ""


def _fetch_text(url: str, *, timeout: float = 10.0) -> str:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/rss+xml, application/xml, text/xml, */*",
    }
    with peach_proxy.http_client(timeout=timeout, follow_redirects=True) as client:
        resp = client.get(url, headers=headers)
        resp.raise_for_status()
        return resp.content.decode("utf-8", errors="replace")


def _rss_url(source: str, query: str) -> str:
    encoded = urllib.parse.quote(query)
    urls = {
        "mikan": f"https://mikanani.me/RSS/Search?searchstr={encoded}",
        "dmhy": f"https://share.dmhy.org/topics/rss/rss.xml?keyword={encoded}",
        "nyaa": f"https://nyaa.si/?page=rss&q={encoded}&c=1_0&f=0",
        "sukebei": f"https://sukebei.nyaa.si/?page=rss&q={encoded}&c=1_1&f=0",
    }
    return urls.get(source, "")


def _rss_item_from_node(source: str, node: ET.Element) -> dict[str, Any] | None:
    title = _child_text(node, "title")
    if not title:
        return None
    link = _child_text(node, "link")
    enclosure_url = _child_attr(node, "enclosure", "url")
    enclosure_len = _child_attr(node, "enclosure", "length")
    description = _child_text(node, "description")
    pub_date = _child_text(node, "pubDate")
    info_hash = _child_text(node, "infoHash")
    seeders_raw = _child_text(node, "seeders")
    try:
        seeders = int(seeders_raw) if seeders_raw else None
    except ValueError:
        seeders = None
    size_text = _child_text(node, "size") or _format_bytes(enclosure_len)
    if not size_text and description:
        m_size = _MIKAN_SIZE_RE.search(description)
        if m_size:
            size_text = m_size.group(1)
    magnet = _extract_rss_magnet(title, enclosure_url, link, info_hash, description)
    if not info_hash and magnet:
        m_hash = _MAGNET_HASH_RE.search(magnet)
        if m_hash:
            info_hash = m_hash.group(1).lower()
    torrent_url = enclosure_url if enclosure_url.startswith("http") else (
        link if link.endswith(".torrent") else ""
    )
    source_url = link if link.startswith("http") else _child_text(node, "guid")
    return {
        "id": f"{source}:{info_hash or source_url or title[:40]}",
        "title": title,
        "magnet": magnet,
        "torrent_url": torrent_url,
        "info_hash": info_hash,
        "size_text": size_text,
        "seeders": seeders,
        "published_at": pub_date,
        "source": source,
        "source_url": source_url if source_url.startswith("http") else "",
        "chinese": bool(_CHINESE_SUB_RE.search(title)) or source in _ZH_SOURCES,
    }


def _extract_rss_magnet(title: str, enclosure_url: str, link: str, info_hash: str, description: str) -> str:
    if enclosure_url.startswith("magnet:"):
        return enclosure_url
    if link.startswith("magnet:"):
        return link
    if info_hash:
        return f"magnet:?xt=urn:btih:{info_hash}&dn={urllib.parse.quote(title)}"
    if "magnet:?" in description:
        idx = description.find("magnet:?")
        return description[idx:].split('"', 1)[0].split("<", 1)[0].strip()
    return ""


def _parse_rss_source(source: str, query: str) -> tuple[list[dict[str, Any]], str]:
    url = _rss_url(source, query)
    if not url:
        return [], ""
    try:
        xml_text = _fetch_text(url, timeout=10.0)
        root = ET.fromstring(xml_text)
    except Exception as exc:
        return [], f"{source}: {exc}"

    items: list[dict[str, Any]] = []
    for node in root.iter():
        if _local_tag(node.tag) != "item":
            continue
        item = _rss_item_from_node(source, node)
        if item is not None:
            items.append(item)
            if len(items) >= 30:
                break
    return items, ""


_ALL_SOURCES = frozenset({"mikan", "dmhy", "nyaa", "sukebei", "indexer"})


_ADULT_INDEXER_TOKENS = (
    "e-hentai", "ehentai", "sukebei", "hentai",
    "0magnet", "u3c3", "onejav", "jav", "kamept", "nicept", "fappaizuri",
)
_SFW_ANIME_ONLY_TOKENS = ("anibt", "mikan", "acgrip", "acg.rip", "bangumi")


def _indexer_matches_mode(row: dict[str, Any], mode: str, has_cjk_or_kana: bool) -> bool:
    key = str(row.get("key") or "").lower()
    name_l = str(row.get("name") or "").lower()
    combined = f"{key} {name_l}"
    is_tpb = "pirate" in combined
    if is_tpb and has_cjk_or_kana:
        return False
    is_adult_idx = any(tok in combined for tok in _ADULT_INDEXER_TOKENS)
    is_sfw_anime_only = any(tok in combined for tok in _SFW_ANIME_ONLY_TOKENS) or (
        "nyaa" in combined and "sukebei" not in combined
    )
    if mode == "hentai":
        return not is_sfw_anime_only
    return not is_adult_idx


def _is_secret_or_proxy_url(url: str, api_url: str) -> bool:
    """避免把含 API key 的 Jackett/Prowlarr 下载代理链接暴露到前端条目。"""
    try:
        target = urllib.parse.urlsplit(url)
        api = urllib.parse.urlsplit(api_url)
    except ValueError:
        return True
    if (target.scheme, target.hostname, target.port) == (api.scheme, api.hostname, api.port):
        return True
    query_lower = target.query.lower()
    return any(tok in query_lower for tok in ("apikey=", "jackett_apikey=", "passkey="))


def _torznab_entry_to_item(
    row: dict[str, Any],
    name: str,
    entry: Any,
    resolve_hash: Callable[[str], str | None] | None = None,
) -> dict[str, Any] | None:
    title = str(getattr(entry, "title", "") or "").strip()
    if not title:
        return None
    magnet_url = str(getattr(entry, "magnet_url", "") or "").strip()
    link = str(getattr(entry, "link", "") or "").strip()
    info_hash = str(getattr(entry, "infohash", "") or "").strip().lower()
    if not magnet_url and not info_hash and link.startswith("http") and resolve_hash is not None:
        resolved = resolve_hash(link)
        if resolved:
            info_hash = resolved.strip().lower()
    if not magnet_url and info_hash:
        magnet_url = f"magnet:?xt=urn:btih:{info_hash}&dn={urllib.parse.quote(title)}"
    elif not magnet_url and link.startswith("magnet:"):
        magnet_url = link
    if not info_hash and magnet_url:
        m_hash = _MAGNET_HASH_RE.search(magnet_url)
        if m_hash:
            info_hash = m_hash.group(1).lower()
    safe_torrent_url = (
        ""
        if (not link.startswith("http") or _is_secret_or_proxy_url(link, str(row.get("url") or "")))
        else link
    )
    if not magnet_url and not safe_torrent_url:
        return None
    size_val = getattr(entry, "size", None)
    seeders_val = getattr(entry, "seeders", None)
    return {
        "id": f"indexer:{row.get('key')}:{info_hash or title[:40]}",
        "title": title,
        "magnet": magnet_url,
        "torrent_url": safe_torrent_url,
        "info_hash": info_hash,
        "size_text": _format_bytes(size_val),
        "seeders": int(seeders_val) if isinstance(seeders_val, (int, float)) else None,
        "published_at": str(getattr(entry, "pub_date", "") or ""),
        "source": "indexer",
        "source_label": name,
        "source_url": "",
        "chinese": bool(_CHINESE_SUB_RE.search(title)) or name.lower() == "dmhy",
    }


def _query_torznab_indexer(row: dict[str, Any], query: str, mode: str, parse_torznab) -> tuple[list[dict[str, Any]], str]:
    from .resource_search import MAX_TORRENTS, _torrent_hash

    name = str(row.get("name") or row.get("key") or "indexer")
    base_url = str(row.get("url") or "").rstrip("/")
    api_key = str(row.get("api_key") or "")
    params = {"t": "search", "q": query, "limit": "30"}
    if api_key:
        params["apikey"] = api_key
    if mode == "anime":
        params["cat"] = "5070"
    try:
        with peach_proxy.http_client(timeout=10.0, follow_redirects=True) as client:
            resp = client.get(base_url, params=params, headers={"User-Agent": USER_AGENT})
            resp.raise_for_status()
            parsed = parse_torznab(resp.content)
    except httpx.HTTPStatusError as exc:
        return [], f"indexer({name}): HTTP {exc.response.status_code}"
    except Exception as exc:
        # 严禁把可能含 apikey 的完整 URL 写进错误信息
        return [], f"indexer({name}): {type(exc).__name__}"
    entries = list(parsed or [])[:30]
    needs_proxy = any(
        not str(getattr(e, "magnet_url", "") or "").strip()
        and not str(getattr(e, "infohash", "") or "").strip()
        and str(getattr(e, "link", "") or "").strip().startswith("http")
        for e in entries
    )
    found: list[dict[str, Any]] = []
    if needs_proxy:
        deadline = time.monotonic() + 12.0
        resolved_count = 0
        with peach_proxy.http_client(timeout=10.0, follow_redirects=False) as proxy_client:
            def _resolve(link: str) -> str | None:
                nonlocal resolved_count
                if resolved_count >= MAX_TORRENTS:
                    return None
                resolved_count += 1
                return _torrent_hash(proxy_client, row, link, deadline)

            for entry in entries:
                if (item := _torznab_entry_to_item(row, name, entry, resolve_hash=_resolve)) is not None:
                    found.append(item)
    else:
        for entry in entries:
            if (item := _torznab_entry_to_item(row, name, entry)) is not None:
                found.append(item)
    return found, ""


_U3C3_BASE = "https://u3c3.com/"
_U3C3_TOKEN_TTL = 90.0
_U3C3_TOKEN_RE = re.compile(r'(?m)^\s*var\s+nmefafej\s*=\s*"([^"]+)"')
_U3C3_LOCK = threading.Lock()
_U3C3_TOKEN: tuple[float, str] = (0.0, "")


def _fetch_u3c3_token(client: httpx.Client, *, force_refresh: bool = False) -> str:
    global _U3C3_TOKEN
    now = time.monotonic()
    with _U3C3_LOCK:
        expires_at, cached = _U3C3_TOKEN
        if not force_refresh and cached and now < expires_at:
            return cached
    resp = client.get(_U3C3_BASE, headers={"User-Agent": USER_AGENT})
    resp.raise_for_status()
    m = _U3C3_TOKEN_RE.search(resp.text)
    if not m:
        raise ValueError("U3C3 search token missing")
    token = m.group(1).strip()
    with _U3C3_LOCK:
        _U3C3_TOKEN = (time.monotonic() + _U3C3_TOKEN_TTL, token)
    return token


def _parse_u3c3_rows(html_text: str) -> list[dict[str, Any]]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html_text, "html.parser")
    items: list[dict[str, Any]] = []
    for tr in soup.select("table.torrent-list tbody tr"):
        view_a = tr.select_one('a[href^="/view?id="]')
        if view_a is None:
            continue
        title = str(view_a.get("title") or view_a.get_text(" ", strip=True) or "").strip()
        magnet_a = tr.select_one('a[href^="magnet:?xt="]')
        magnet = str(magnet_a.get("href") or "").strip() if magnet_a is not None else ""
        if not title or not magnet:
            continue
        m_hash = _MAGNET_HASH_RE.search(magnet)
        info_hash = m_hash.group(1).lower() if m_hash else ""
        tds = tr.find_all("td")
        size_text = tds[3].get_text(strip=True) if len(tds) > 3 else ""
        published_at = tds[4].get_text(strip=True) if len(tds) > 4 else ""
        source_url = urllib.parse.urljoin(_U3C3_BASE, str(view_a.get("href") or ""))
        items.append({
            "id": f"indexer:u3c3:{info_hash or title[:40]}",
            "title": title,
            "magnet": magnet,
            "torrent_url": "",
            "info_hash": info_hash,
            "size_text": size_text,
            "seeders": None,
            "published_at": published_at,
            "source": "indexer",
            "source_label": "U3C3",
            "source_url": source_url,
            "chinese": bool(_CHINESE_SUB_RE.search(title)),
        })
    return items


def _search_u3c3(query: str) -> tuple[list[dict[str, Any]], str]:
    """U3C3 会定期轮换 search2 令牌，直接抓取最新令牌检索，绕过 Jackett 写死的旧令牌。"""
    global _U3C3_TOKEN
    try:
        with peach_proxy.http_client(timeout=10.0, follow_redirects=True) as client:
            token = _fetch_u3c3_token(client)
            resp = client.get(_U3C3_BASE, params={"search2": token, "search": query},
                              headers={"User-Agent": USER_AGENT})
            resp.raise_for_status()
            rows = _parse_u3c3_rows(resp.text)
            if len(rows) >= 45:
                m = _U3C3_TOKEN_RE.search(resp.text)
                if m and m.group(1).strip() != token:
                    token = m.group(1).strip()
                    with _U3C3_LOCK:
                        _U3C3_TOKEN = (time.monotonic() + _U3C3_TOKEN_TTL, token)
                else:
                    token = _fetch_u3c3_token(client, force_refresh=True)
                retry_resp = client.get(_U3C3_BASE, params={"search2": token, "search": query},
                                        headers={"User-Agent": USER_AGENT})
                retry_resp.raise_for_status()
                rows = _parse_u3c3_rows(retry_resp.text)
            return rows[:30], ""
    except Exception as exc:
        return [], f"indexer(U3C3): {type(exc).__name__}"


def _search_torznab_indexers(contract, query: str, mode: str) -> tuple[list[dict[str, Any]], list[str], int]:
    """复用 Peach 已配置的 Prowlarr / Jackett Torznab 索引器按标题搜索动漫或里番资源。"""
    service = getattr(contract, "downloads", None)
    if service is None:
        return [], [], 0
    try:
        from .resource_search import Indexers
        from torznab.parser import parse_torznab
        rows = [row for row in Indexers(service.credentials).load() if row.get("enabled")]
    except Exception:
        return [], [], 0
    if not rows:
        return [], [], 0

    has_cjk_or_kana = bool(re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", query))
    selected_rows = [row for row in rows if _indexer_matches_mode(row, mode, has_cjk_or_kana)]
    include_u3c3 = mode == "hentai" and any(
        any(tok in f"{row.get('key', '')} {row.get('name', '')} {row.get('url', '')}".lower()
            for tok in ("u3c3", "jackett"))
        for row in rows
    )
    items: list[dict[str, Any]] = []
    warnings: list[str] = []
    if not selected_rows and not include_u3c3:
        return items, warnings, len(rows)
    worker_count = max(1, len(selected_rows) + (1 if include_u3c3 else 0))
    with ThreadPoolExecutor(max_workers=worker_count) as pool:
        futures = [pool.submit(_query_torznab_indexer, row, query, mode, parse_torznab) for row in selected_rows]
        if include_u3c3:
            futures.append(pool.submit(_search_u3c3, query))
        for future in as_completed(futures):
            found, warn = future.result()
            items.extend(found)
            if warn:
                warnings.append(warn)
    return items, warnings, len(rows)


def q_anime_resources(contract, args):
    """从公开动漫 RSS 源及已配置的 Prowlarr/Jackett Torznab 索引器检索磁链与种子资源。"""
    query = _first(args, "q")
    if not query:
        return {"query": "", "items": [], "warnings": [], "sources": [], "indexers_configured": 0}
    mode = _normalize_mode(_first(args, "mode", "anime"))
    requested = _first(args, "source", "all").lower()
    include_indexers = requested in {"all", "indexer"}
    if requested == "indexer":
        sources: list[str] = []
    elif requested in _ALL_SOURCES:
        sources = [requested]
    elif mode == "hentai":
        sources = ["sukebei", "dmhy", "nyaa"]
    else:
        sources = ["mikan", "dmhy", "nyaa"]

    items: list[dict[str, Any]] = []
    warnings: list[str] = []
    if sources:
        with ThreadPoolExecutor(max_workers=len(sources)) as pool:
            futures = {pool.submit(_parse_rss_source, src, query): src for src in sources}
            for future in as_completed(futures):
                rows, err = future.result()
                items.extend(rows)
                if err:
                    warnings.append(err)

    indexers_configured = 0
    if include_indexers:
        idx_items, idx_warnings, indexers_configured = _search_torznab_indexers(contract, query, mode)
        items.extend(idx_items)
        warnings.extend(idx_warnings)

    items.sort(key=_chinese_priority, reverse=True)
    seen_hashes: set[str] = set()
    deduped: list[dict[str, Any]] = []
    for item in items:
        h = str(item.get("info_hash") or "").lower()
        if h:
            if h in seen_hashes:
                continue
            seen_hashes.add(h)
        item["collection"] = _is_collection_title(str(item.get("title") or ""))
        deduped.append(item)
    return {
        "query": query,
        "sources": [*sources, *(["indexer"] if indexers_configured else [])],
        "indexers_configured": indexers_configured,
        "items": deduped,
        "warnings": warnings,
    }
