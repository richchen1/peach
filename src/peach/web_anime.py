"""动漫专区的在线资料代理（Bangumi API）与独立「想要」清单。

所有在线查询都经由 Bangumi 公开 API（`api.bgm.tv`，无需 API Key），
带有进程内短时 TTL 缓存与礼貌的 User-Agent。
「想要」清单保存在 `<data_root>/state/anime-wants.json`，不触碰 `ledger.db`。
"""
from __future__ import annotations

import json
import re
import threading
import time
import urllib.error
import urllib.parse
import xml.etree.ElementTree as ET
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from . import peach_proxy, settings_file
from .anime_words import ANIME_CHINESE_SUB_PATTERN, BANGUMI_HENTAI_TAG, HENTAI_RECENT_DAY_LABELS
from .user_messages import UserValueError

USER_AGENT = "peach-mitao/1.0 (https://github.com/peach-mitao)"
BGM_BASE = "https://api.bgm.tv"
ANILIST_URL = "https://graphql.anilist.co"
CACHE_LOCK = threading.Lock()
_CACHE: dict[str, tuple[float, Any]] = {}
WANTS_LOCK = threading.Lock()

CALENDAR_TTL = 900.0
SEARCH_TTL = 300.0
REQUEST_TIMEOUT = 12.0


def _cache_get(key: str) -> Any | None:
    now = time.monotonic()
    with CACHE_LOCK:
        entry = _CACHE.get(key)
        if not entry:
            return None
        expires_at, payload = entry
        if expires_at <= now:
            _CACHE.pop(key, None)
            return None
        return payload


def _cache_set(key: str, payload: Any, ttl: float) -> None:
    with CACHE_LOCK:
        if len(_CACHE) > 64:
            oldest = min(_CACHE, key=lambda k: _CACHE[k][0])
            _CACHE.pop(oldest, None)
        _CACHE[key] = (time.monotonic() + ttl, payload)


def _fetch_json(url: str, *, method: str = "GET", body: dict[str, Any] | None = None) -> Any:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    }
    with peach_proxy.http_client(timeout=REQUEST_TIMEOUT, follow_redirects=True) as client:
        resp = client.request(method, url, json=body, headers=headers)
        resp.raise_for_status()
        return resp.json()


def _image_url(images: dict[str, Any] | None) -> str:
    if not isinstance(images, dict):
        return ""
    for key in ("large", "common", "medium", "small", "grid"):
        value = images.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _normalize_subject(raw: dict[str, Any]) -> dict[str, Any]:
    subject_id = int(raw.get("id") or 0)
    rating = raw.get("rating") if isinstance(raw.get("rating"), dict) else {}
    tags_raw = raw.get("tags") if isinstance(raw.get("tags"), list) else []
    tags: list[str] = []
    for item in tags_raw[:8]:
        if isinstance(item, dict) and item.get("name"):
            tags.append(str(item["name"]))
        elif isinstance(item, str) and item.strip():
            tags.append(item.strip())
    name_cn = str(raw.get("name_cn") or "").strip()
    name = str(raw.get("name") or "").strip()
    return {
        "id": subject_id,
        "source": "bangumi",
        "title": name_cn or name,
        "original_title": name,
        "air_date": str(raw.get("date") or raw.get("air_date") or "").strip(),
        "score": rating.get("score"),
        "votes": rating.get("total"),
        "rank": rating.get("rank") or raw.get("rank"),
        "episodes": raw.get("eps") or raw.get("total_episodes"),
        "cover_url": _image_url(raw.get("images") or raw.get("image")),
        "summary": str(raw.get("summary") or "").strip(),
        "tags": tags,
        "url": f"https://bgm.tv/subject/{subject_id}" if subject_id else "",
    }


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


def _want_ids(mode: str = "anime") -> set[int]:
    return {int(item.get("id") or 0) for item in _load_wants(mode) if item.get("id")}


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


def _format_anilist_date(start: Any) -> str:
    if not isinstance(start, dict):
        return ""
    year, month, day = start.get("year"), start.get("month"), start.get("day")
    if year and month and day:
        return f"{int(year):04d}-{int(month):02d}-{int(day):02d}"
    if year and month:
        return f"{int(year):04d}-{int(month):02d}"
    return f"{int(year):04d}" if year else ""


def _pick_anilist_titles(title_obj: Any) -> tuple[str, str, str]:
    obj = title_obj if isinstance(title_obj, dict) else {}
    native = str(obj.get("native") or "").strip()
    romaji = str(obj.get("romaji") or "").strip()
    english = str(obj.get("english") or "").strip()
    display = native or english or romaji
    original = native or romaji or english
    secondary = romaji if romaji and romaji != display else original
    return display, original, secondary


def _normalize_anilist(raw: dict[str, Any]) -> dict[str, Any]:
    media_id = int(raw.get("id") or 0)
    display_title, original_title, secondary_title = _pick_anilist_titles(raw.get("title"))
    air_date = _format_anilist_date(raw.get("startDate"))
    cover_obj = raw.get("coverImage") if isinstance(raw.get("coverImage"), dict) else {}
    cover_url = str(cover_obj.get("extraLarge") or cover_obj.get("large") or cover_obj.get("medium") or "").strip()
    avg_score = raw.get("averageScore")
    score = round(float(avg_score) / 10.0, 1) if isinstance(avg_score, (int, float)) and avg_score > 0 else None
    genres = [str(g) for g in (raw.get("genres") or []) if g][:6]
    fmt = str(raw.get("format") or "").strip()
    tags = [fmt, *genres] if fmt else genres
    hanime_query = urllib.parse.quote(original_title or display_title)
    return {
        "id": media_id,
        "source": "anilist",
        "title": display_title,
        "original_title": secondary_title,
        "air_date": air_date,
        "score": score,
        "votes": raw.get("popularity"),
        "rank": None,
        "episodes": raw.get("episodes"),
        "cover_url": cover_url,
        "summary": "",
        "tags": tags[:8],
        "url": f"https://anilist.co/anime/{media_id}" if media_id else "",
        "hanime1_url": f"https://hanime1.me/search?query={hanime_query}" if hanime_query else "",
    }


def _search_anilist_hentai(
    keyword: str,
    *,
    sort: str,
    limit: int,
    page: int = 1,
    release: str = "all",
) -> dict[str, Any]:
    sort_map = {
        "heat": "POPULARITY_DESC",
        "score": "SCORE_DESC",
        "rank": "SCORE_DESC",
        "date": "START_DATE_DESC",
        "match": "SEARCH_MATCH" if keyword else "POPULARITY_DESC",
    }
    anilist_sort = sort_map.get(sort, "POPULARITY_DESC")
    status_filter = None
    if release == "released":
        status_filter = ["FINISHED", "RELEASING"]
    elif release == "upcoming":
        status_filter = ["NOT_YET_RELEASED"]
    cache_key = f"anilist:hentai:{keyword}:{anilist_sort}:{limit}:{page}:{release}"
    cached = _cache_get(cache_key)
    if cached is None:
        query = """
        query ($page: Int, $perPage: Int, $search: String, $sort: [MediaSort], $statusIn: [MediaStatus]) {
          Page(page: $page, perPage: $perPage) {
            pageInfo { total }
            media(type: ANIME, isAdult: true, genre_in: ["Hentai"], format_in: [OVA, ONA], search: $search, sort: $sort, status_in: $statusIn) {
              id
              title { native romaji english }
              startDate { year month day }
              episodes
              averageScore
              popularity
              format
              genres
              coverImage { large extraLarge medium }
            }
          }
        }
        """
        variables: dict[str, Any] = {
            "page": page,
            "perPage": limit,
            "sort": [anilist_sort],
        }
        if keyword:
            variables["search"] = keyword
        if status_filter:
            variables["statusIn"] = status_filter
        try:
            data = _fetch_json(ANILIST_URL, method="POST", body={"query": query, "variables": variables})
        except (httpx.HTTPError, urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
            return {
                "source": "anilist",
                "mode": "hentai",
                "sort": sort,
                "total": 0,
                "items": [],
                "error": str(exc),
            }
        page_obj = ((data or {}).get("data") or {}).get("Page") or {}
        raw_items = page_obj.get("media") or []
        total = int((page_obj.get("pageInfo") or {}).get("total") or len(raw_items))
        cached = {
            "source": "anilist",
            "mode": "hentai",
            "sort": sort,
            "total": total,
            "items": [_normalize_anilist(item) for item in raw_items if isinstance(item, dict)],
        }
        _cache_set(cache_key, cached, SEARCH_TTL)

    wanted = _want_ids("hentai")
    return {
        **cached,
        "items": [{**item, "wanted": item["id"] in wanted} for item in cached["items"]],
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
    allowed_sorts = {"match", "heat", "rank", "score"}
    resolved_sort = sort if sort in allowed_sorts else ("match" if keyword else "heat")
    filter_body: dict[str, Any] = {"type": [2]}
    if resolved_mode == "hentai":
        filter_body["tag"] = [BANGUMI_HENTAI_TAG]
        filter_body["nsfw"] = True
    if extra_filter:
        filter_body.update(extra_filter)
    cache_key = f"search:{resolved_mode}:{keyword}:{resolved_sort}:{limit}:{offset}:{json.dumps(filter_body, sort_keys=True, ensure_ascii=False)}"
    cached = _cache_get(cache_key)
    if cached is None:
        url = f"{BGM_BASE}/v0/search/subjects?limit={limit}&offset={offset}"
        body = {
            "keyword": keyword,
            "sort": resolved_sort,
            "filter": filter_body,
        }
        try:
            data = _fetch_json(url, method="POST", body=body)
        except (httpx.HTTPError, urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
            return {
                "source": "bangumi",
                "mode": resolved_mode,
                "sort": resolved_sort,
                "total": 0,
                "items": [],
                "error": str(exc),
            }
        raw_items = data.get("data") if isinstance(data, dict) else []
        cached = {
            "source": "bangumi",
            "mode": resolved_mode,
            "sort": resolved_sort,
            "total": int(data.get("total") or 0) if isinstance(data, dict) else 0,
            "items": [_normalize_subject(item) for item in raw_items if isinstance(item, dict)],
        }
        _cache_set(cache_key, cached, SEARCH_TTL)

    wanted = _want_ids(resolved_mode)
    return {
        **cached,
        "items": [{**item, "wanted": item["id"] in wanted} for item in cached["items"]],
    }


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

    cache_key = "calendar"
    cached = _cache_get(cache_key)
    if cached is None:
        try:
            raw_days = _fetch_json(f"{BGM_BASE}/calendar")
        except (httpx.HTTPError, urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
            return {"source": "bangumi", "mode": "anime", "days": [], "error": str(exc)}
        days: list[dict[str, Any]] = []
        if isinstance(raw_days, list):
            for entry in raw_days:
                if not isinstance(entry, dict):
                    continue
                weekday = entry.get("weekday") if isinstance(entry.get("weekday"), dict) else {}
                items = [
                    _normalize_subject(item)
                    for item in (entry.get("items") or [])
                    if isinstance(item, dict)
                ]
                days.append({
                    "id": int(weekday.get("id") or 0),
                    "en": str(weekday.get("en") or ""),
                    "cn": str(weekday.get("cn") or ""),
                    "ja": str(weekday.get("ja") or ""),
                    "items": items,
                })
        cached = {"source": "bangumi", "mode": "anime", "days": days}
        _cache_set(cache_key, cached, CALENDAR_TTL)

    wanted = _want_ids("anime")
    return {
        **cached,
        "days": [
            {
                **day,
                "items": [{**item, "wanted": item["id"] in wanted} for item in day["items"]],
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


def q_anime_discover(contract, args):
    """按热度/评分/排名/最新发现动漫或里番作品（动漫走 Bangumi，里番走 AniList Hentai OVA/ONA）。"""
    mode = _normalize_mode(_first(args, "mode", "anime"))
    keyword = _first(args, "q")
    sort = _first(args, "sort", "heat")
    release = _first(args, "release", "all").lower()
    if release not in {"all", "released", "upcoming"}:
        release = "all"
    limit = _int_arg(args, "limit", 24, low=1, high=50)
    if mode == "hentai":
        result = _search_anilist_hentai(keyword, sort=sort, limit=limit, page=1, release=release if sort == "date" else "all")
        if sort == "date" and release != "all":
            return {**result, "release": release, "items": _filter_by_release(result.get("items") or [], release)}
        return result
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
        result = _search_subjects(keyword, sort="heat", limit=limit, offset=0, mode=mode, extra_filter=extra_filter)
        items = sorted(result.get("items") or [], key=lambda item: item.get("air_date") or "", reverse=True)
        if release != "all":
            items = _filter_by_release(items, release)
        return {**result, "sort": "date", "release": release, "items": items}
    return _search_subjects(keyword, sort=sort, limit=limit, offset=0, mode=mode)


def q_anime_online(contract, args):
    """在线动漫或里番目录分页检索（动漫走 Bangumi，里番走 AniList Hentai OVA/ONA）。"""
    mode = _normalize_mode(_first(args, "mode", "anime"))
    keyword = _first(args, "q")
    sort = _first(args, "sort", "match" if keyword else "rank")
    limit = _int_arg(args, "limit", 20, low=1, high=50)
    page = _int_arg(args, "page", 1, low=1, high=100)
    if mode == "hentai":
        result = _search_anilist_hentai(keyword, sort=sort, limit=limit, page=page)
        return {**result, "page": page, "limit": limit}
    offset = (page - 1) * limit
    result = _search_subjects(keyword, sort=sort, limit=limit, offset=offset, mode=mode)
    return {**result, "page": page, "limit": limit}


def q_anime_wants(contract, args):
    """读取动漫或里番「想要」清单。"""
    mode = _normalize_mode(_first(args, "mode", "anime"))
    with WANTS_LOCK:
        items = _load_wants(mode)
    return {"mode": mode, "items": items, "total": len(items)}


def w_anime_wants(contract, body):
    """增删动漫或里番「想要」清单（写入 `state/*-wants.json`，不碰 `ledger.db`）。"""
    payload = body or {}
    mode = _normalize_mode(payload.get("mode"))
    action = str(payload.get("action") or "add").strip().lower()
    with WANTS_LOCK:
        items = _load_wants(mode)
        if action == "add":
            subject_id = int(payload.get("id") or 0)
            title = str(payload.get("title") or "").strip()
            if subject_id <= 0 or not title:
                raise UserValueError("api.playlists.nameRequired")
            existing = next((item for item in items if int(item.get("id") or 0) == subject_id), None)
            if existing is None:
                entry = {
                    "id": subject_id,
                    "source": str(payload.get("source") or "bangumi"),
                    "title": title,
                    "original_title": str(payload.get("original_title") or "").strip(),
                    "air_date": str(payload.get("air_date") or "").strip(),
                    "score": payload.get("score"),
                    "episodes": payload.get("episodes"),
                    "cover_url": str(payload.get("cover_url") or "").strip(),
                    "url": str(payload.get("url") or f"https://bgm.tv/subject/{subject_id}").strip(),
                    "added_at": datetime.now(timezone.utc).isoformat(),
                }
                items.insert(0, entry)
                _save_wants(items, mode)
            return {"ok": True, "mode": mode, "items": items, "total": len(items)}
        if action == "remove":
            subject_id = int(payload.get("id") or 0)
            items = [item for item in items if int(item.get("id") or 0) != subject_id]
            _save_wants(items, mode)
            return {"ok": True, "mode": mode, "items": items, "total": len(items)}
        if action == "clear":
            _save_wants([], mode)
            return {"ok": True, "mode": mode, "items": [], "total": 0}
        raise ValueError(f"unsupported anime wants action: {action}")


_MAGNET_HASH_RE = re.compile(r"btih:([0-9a-fA-F]{32,40})")
_MIKAN_SIZE_RE = re.compile(r"(\d+(?:\.\d+)?\s*(?:TB|GB|MB|KB|GiB|MiB|KiB))", re.I)
_CHINESE_SUB_RE = re.compile(ANIME_CHINESE_SUB_PATTERN, re.I)
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


_ZH_SOURCES = frozenset({"mikan", "dmhy"})


def _chinese_priority(item: dict[str, Any]) -> tuple[int, int, int]:
    """中文资源优先排序键（越大越靠前）：(中文/字幕组权重, 是否来自中文源, 做种数)。"""
    title = str(item.get("title") or "")
    source = str(item.get("source") or "")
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
    return (tier, 1 if from_zh_source else 0, seeders)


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
    items: list[dict[str, Any]] = []
    warnings: list[str] = []
    if not selected_rows:
        return items, warnings, len(rows)
    with ThreadPoolExecutor(max_workers=len(selected_rows)) as pool:
        futures = [pool.submit(_query_torznab_indexer, row, query, mode, parse_torznab) for row in selected_rows]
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
        deduped.append(item)
    return {
        "query": query,
        "sources": [*sources, *(["indexer"] if indexers_configured else [])],
        "indexers_configured": indexers_configured,
        "items": deduped,
        "warnings": warnings,
    }
