"""Bangumi / AniList online anime lookup and bilingual title resolution (non-web layer)."""
from __future__ import annotations

import json
import re
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
from typing import Any

import httpx

from . import peach_proxy
from .anime_rules import format_bilingual_title
from .anime_words import BANGUMI_HENTAI_TAG

SOURCE_ORIGIN = "anime_auto_origin"
SOURCE_ONLINE = "anime_auto_online"

USER_AGENT = "peach-mitao/1.0 (https://github.com/peach-mitao)"
BGM_BASE = "https://api.bgm.tv"
ANILIST_URL = "https://graphql.anilist.co"
CACHE_LOCK = threading.Lock()
_CACHE: dict[str, tuple[float, Any]] = {}

SEARCH_TTL = 300.0
REQUEST_TIMEOUT = 12.0

_NON_ALNUM_TITLE_RE = re.compile(r"[\s\-—–_·.,:;!?/\\()（）\[\]【】'\"「」『』]+")
_HAS_JP_KANA_RE = re.compile(r"[\u3040-\u30ff]")
_HAS_CJK_HAN_RE = re.compile(r"[\u4e00-\u9fff]")


def _norm_title_key(text: str | None) -> str:
    if not text:
        return ""
    value = unicodedata.normalize("NFKC", str(text)).casefold().strip()
    return _NON_ALNUM_TITLE_RE.sub("", value)


def cache_get(key: str) -> Any | None:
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


def cache_set(key: str, payload: Any, ttl: float) -> None:
    with CACHE_LOCK:
        if len(_CACHE) > 64:
            oldest = min(_CACHE, key=lambda k: _CACHE[k][0])
            _CACHE.pop(oldest, None)
        _CACHE[key] = (time.monotonic() + ttl, payload)


def fetch_json(url: str, *, method: str = "GET", body: dict[str, Any] | None = None) -> Any:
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


def normalize_subject(raw: dict[str, Any]) -> dict[str, Any]:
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


def normalize_mode(raw: object) -> str:
    return "hentai" if str(raw or "").strip().lower() == "hentai" else "anime"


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


def normalize_anilist(raw: dict[str, Any]) -> dict[str, Any]:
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


def search_anilist_hentai_raw(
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
    cached = cache_get(cache_key)
    if cached is not None:
        return cached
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
        data = fetch_json(ANILIST_URL, method="POST", body={"query": query, "variables": variables})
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
        "items": [normalize_anilist(item) for item in raw_items if isinstance(item, dict)],
    }
    cache_set(cache_key, cached, SEARCH_TTL)
    return cached


def search_subjects_raw(
    keyword: str,
    *,
    sort: str,
    limit: int,
    offset: int,
    mode: str = "anime",
    extra_filter: dict[str, Any] | None = None,
) -> dict[str, Any]:
    resolved_mode = normalize_mode(mode)
    allowed_sorts = {"match", "heat", "rank", "score"}
    resolved_sort = sort if sort in allowed_sorts else ("match" if keyword else "heat")
    filter_body: dict[str, Any] = {"type": [2]}
    if resolved_mode == "hentai":
        filter_body["tag"] = [BANGUMI_HENTAI_TAG]
        filter_body["nsfw"] = True
    if extra_filter:
        filter_body.update(extra_filter)
    cache_key = f"search:{resolved_mode}:{keyword}:{resolved_sort}:{limit}:{offset}:{json.dumps(filter_body, sort_keys=True, ensure_ascii=False)}"
    cached = cache_get(cache_key)
    if cached is not None:
        return cached
    url = f"{BGM_BASE}/v0/search/subjects?limit={limit}&offset={offset}"
    body = {
        "keyword": keyword,
        "sort": resolved_sort,
        "filter": filter_body,
    }
    try:
        data = fetch_json(url, method="POST", body=body)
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
        "items": [normalize_subject(item) for item in raw_items if isinstance(item, dict)],
    }
    cache_set(cache_key, cached, SEARCH_TTL)
    return cached


def lookup_bangumi_cn_title(jp_title: str) -> str:
    """Look up Bangumi Chinese title for an exact Japanese title match; return '' on error."""
    query = str(jp_title or "").strip()
    norm_q = _norm_title_key(query)
    if not norm_q:
        return ""
    cache_key = f"bgm_cn_title:{norm_q}"
    cached = cache_get(cache_key)
    if cached is not None:
        return str(cached)
    try:
        result = search_subjects_raw(query, sort="match", limit=5, offset=0, mode="anime")
    except Exception:
        return ""
    if result.get("error"):
        return ""
    cn_title = ""
    for item in result.get("items") or []:
        orig = str(item.get("original_title") or "").strip()
        title = str(item.get("title") or "").strip()
        if orig and _norm_title_key(orig) == norm_q and title and _norm_title_key(title) != norm_q:
            cn_title = title
            break
    cache_set(cache_key, cn_title, SEARCH_TTL)
    return cn_title


def resolve_bilingual_anime_title(
    title: str | None,
    original_title: str | None = None,
    *,
    source: str = "",
) -> str:
    """Resolve canonical bilingual title ('ZH / JP'), looking up Bangumi CN title when missing."""
    raw_title = str(title or "").strip()
    raw_orig = str(original_title or "").strip()
    if not raw_title and not raw_orig:
        return ""

    if raw_title and " / " in raw_title and not raw_orig:
        left, _, right = raw_title.partition(" / ")
        raw_title = left.strip()
        raw_orig = right.strip()

    src = str(source or "").strip().lower()
    if src == "anilist":
        jp = raw_title or raw_orig
        zh = lookup_bangumi_cn_title(jp) if jp else ""
        return format_bilingual_title(zh, jp)

    if not raw_title and raw_orig:
        zh = lookup_bangumi_cn_title(raw_orig)
        return format_bilingual_title(zh, raw_orig)

    if raw_title and raw_orig:
        if _norm_title_key(raw_title) == _norm_title_key(raw_orig) or not _HAS_CJK_HAN_RE.search(raw_title):
            zh = lookup_bangumi_cn_title(raw_orig)
            return format_bilingual_title(zh, raw_orig)
        return format_bilingual_title(raw_title, raw_orig)

    if _HAS_JP_KANA_RE.search(raw_title):
        zh = lookup_bangumi_cn_title(raw_title)
        return format_bilingual_title(zh, raw_title)

    return format_bilingual_title(raw_title, "")


def exact_online_match(query: str) -> tuple[str, int, str, str] | None:
    """Return `(mode, subject_id, bilingual_title, source_name)` on exact normalized title match."""
    norm_q = _norm_title_key(query)
    if not norm_q or len(norm_q) < 2:
        return None

    al = search_anilist_hentai_raw(query, sort="match", limit=5, page=1)
    for item in al.get("items") or []:
        if _norm_title_key(item.get("title")) == norm_q or _norm_title_key(item.get("original_title")) == norm_q:
            bilingual = resolve_bilingual_anime_title(item.get("title"), source="anilist")
            return ("hentai", int(item["id"]), bilingual or str(item.get("title") or ""), "anilist")

    bgm = search_subjects_raw(query, sort="match", limit=5, offset=0, mode="anime")
    for item in bgm.get("items") or []:
        if _norm_title_key(item.get("title")) == norm_q or _norm_title_key(item.get("original_title")) == norm_q:
            bilingual = resolve_bilingual_anime_title(
                item.get("title"), item.get("original_title"), source="bangumi"
            )
            return ("anime", int(item["id"]), bilingual or str(item.get("title") or ""), "bangumi")
    return None
