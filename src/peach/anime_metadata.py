"""动漫与里番的在线资料检索（Bangumi / AniList）、片名匹配、封面下载与字段落库。

纯领域模块，不依赖 `web_*`，供 `library_processing`、`web_anime`、`web_anime_classify`、
`web_anime_complete` 与 `web_playlists` 共用。
"""
from __future__ import annotations

import io
import json
import re
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from PIL import Image, UnidentifiedImageError

from . import cover_artwork, entities, field_owners, peach_proxy, western_artwork
from .anime_rules import matches_anime_keywords, parse_anime_filename
from .anime_words import (
    BANGUMI_HENTAI_TAG,
    DEFAULT_HENTAI_KEYWORDS,
    TAG_ANIME,
    TAG_HENTAI,
)
from .http import public_https_url

USER_AGENT = "peach-mitao/1.0 (https://github.com/peach-mitao)"
BGM_BASE = "https://api.bgm.tv"
ANILIST_URL = "https://graphql.anilist.co"

CALENDAR_TTL = 900.0
SEARCH_TTL = 300.0
REQUEST_TIMEOUT = 12.0
COVER_TIMEOUT = 15.0

MAX_COVER_BYTES = 16 * 1024 * 1024
MAX_COVER_PIXELS = 80_000_000
MIN_COVER_SIDE = 100

_CACHE_LOCK = threading.Lock()
_CACHE: dict[str, tuple[float, Any]] = {}

_NON_ALNUM_RE = re.compile(r"[\s\-—–_·.,:;!?/\\()（）\[\]【】'\"「」『』]+")
_JAV_CODE_RE = re.compile(r"^[A-Z]{2,6}-\d{2,5}$", re.I)
_AIR_DATE_RE = re.compile(r"^\d{4}(?:-\d{2}(?:-\d{2})?)?$")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_KANA_RE = re.compile(r"[\u3040-\u30ff]")
_RELEASE_NOISE_RE = re.compile(
    r"(?:^[\s]*[\[\【]|(?:\b(?:1080p|720p|2160p|4k|bdrip|web-?dl|webrip|dvdrip|tv\s+edition|bd\s+edition|complete\s+series|batch)\b))",
    re.I,
)
_EDITION_SUFFIX_RE = re.compile(
    r"\s*(?:\b(?:tv|bd|dvd|special|complete|uncensored)\s+edition\b|\bcomplete\s+series\b|\bbatch\b)\s*$",
    re.I,
)

_ANILIST_SEARCH_QUERY = """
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

_ANILIST_BY_ID_QUERY = """
query ($id: Int) {
  Media(id: $id, type: ANIME) {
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
"""


@dataclass(frozen=True)
class AnimeMatch:
    """一次命中的动漫或里番在线作品资料。"""

    mode: str
    provider: str
    subject_id: int
    title: str
    original_title: str
    air_date: str
    cover_url: str
    tags: tuple[str, ...]
    url: str
    tier: str
    confidence: float
    title_cn: str = ""


def normalize_title_token(text: str | None) -> str:
    """规范化标题用于精确/前缀比对：NFKC、小写、去除标点与空白。"""
    if not text:
        return ""
    value = unicodedata.normalize("NFKC", str(text)).casefold().strip()
    return _NON_ALNUM_RE.sub("", value)


def _cache_get(key: str) -> Any | None:
    now = time.monotonic()
    with _CACHE_LOCK:
        entry = _CACHE.get(key)
        if not entry:
            return None
        expires_at, payload = entry
        if expires_at <= now:
            _CACHE.pop(key, None)
            return None
        return payload


def _cache_set(key: str, payload: Any, ttl: float) -> None:
    with _CACHE_LOCK:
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


def _bangumi_image_url(images: dict[str, Any] | None) -> str:
    if not isinstance(images, dict):
        return ""
    for key in ("large", "common", "medium", "small", "grid"):
        value = images.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def normalize_bangumi_subject(raw: dict[str, Any]) -> dict[str, Any]:
    """将 Bangumi 条目规整为统一结构。"""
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
    alt_titles = [t for t in (name_cn, name) if t]
    return {
        "id": subject_id,
        "source": "bangumi",
        "title": name_cn or name,
        "title_cn": name_cn,
        "original_title": name,
        "alt_titles": alt_titles,
        "air_date": str(raw.get("date") or raw.get("air_date") or "").strip(),
        "score": rating.get("score"),
        "votes": rating.get("total"),
        "rank": rating.get("rank") or raw.get("rank"),
        "episodes": raw.get("eps") or raw.get("total_episodes"),
        "cover_url": _bangumi_image_url(raw.get("images") or raw.get("image")),
        "summary": str(raw.get("summary") or "").strip(),
        "tags": tags,
        "url": f"https://bgm.tv/subject/{subject_id}" if subject_id else "",
    }


def _format_anilist_date(start: Any) -> str:
    if not isinstance(start, dict):
        return ""
    year, month, day = start.get("year"), start.get("month"), start.get("day")
    if year and month and day:
        return f"{int(year):04d}-{int(month):02d}-{int(day):02d}"
    if year and month:
        return f"{int(year):04d}-{int(month):02d}"
    return f"{int(year):04d}" if year else ""


def _pick_anilist_titles(title_obj: Any) -> tuple[str, str, str, list[str]]:
    obj = title_obj if isinstance(title_obj, dict) else {}
    native = str(obj.get("native") or "").strip()
    romaji = str(obj.get("romaji") or "").strip()
    english = str(obj.get("english") or "").strip()
    display = native or english or romaji
    original = native or romaji or english
    secondary = romaji if romaji and romaji != display else original
    alts = [t for t in dict.fromkeys((native, romaji, english)) if t]
    return display, original, secondary, alts


def normalize_anilist_media(raw: dict[str, Any]) -> dict[str, Any]:
    """将 AniList 媒体条目规整为统一结构。"""
    media_id = int(raw.get("id") or 0)
    display_title, original_title, secondary_title, alts = _pick_anilist_titles(raw.get("title"))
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
        "alt_titles": alts,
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


def search_anilist_hentai(
    keyword: str,
    *,
    sort: str = "match",
    limit: int = 5,
    page: int = 1,
    release: str = "all",
) -> dict[str, Any]:
    """检索 AniList Hentai (OVA/ONA) 条目，带进程内短时 TTL 缓存。"""
    sort_map = {
        "heat": "POPULARITY_DESC",
        "score": "SCORE_DESC",
        "rank": "SCORE_DESC",
        "date": "START_DATE_DESC",
        "match": "SEARCH_MATCH" if keyword else "POPULARITY_DESC",
    }
    anilist_sort = sort_map.get(sort, "POPULARITY_DESC")
    status_filter = ["FINISHED", "RELEASING"] if release == "released" else (
        ["NOT_YET_RELEASED"] if release == "upcoming" else None
    )
    cache_key = f"anilist:hentai:{keyword}:{anilist_sort}:{limit}:{page}:{release}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached
    variables: dict[str, Any] = {"page": page, "perPage": limit, "sort": [anilist_sort]}
    if keyword:
        variables["search"] = keyword
    if status_filter:
        variables["statusIn"] = status_filter
    try:
        data = _fetch_json(ANILIST_URL, method="POST", body={"query": _ANILIST_SEARCH_QUERY, "variables": variables})
    except (httpx.HTTPError, urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
        return {"source": "anilist", "mode": "hentai", "sort": sort, "total": 0, "items": [], "error": str(exc)}
    page_obj = ((data or {}).get("data") or {}).get("Page") or {}
    raw_items = page_obj.get("media") or []
    total = int((page_obj.get("pageInfo") or {}).get("total") or len(raw_items))
    result = {
        "source": "anilist",
        "mode": "hentai",
        "sort": sort,
        "total": total,
        "items": [normalize_anilist_media(item) for item in raw_items if isinstance(item, dict)],
    }
    _cache_set(cache_key, result, SEARCH_TTL)
    return result


def search_bangumi_subjects(
    keyword: str,
    *,
    sort: str = "match",
    limit: int = 5,
    offset: int = 0,
    mode: str = "anime",
    extra_filter: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """检索 Bangumi 动画条目，带进程内短时 TTL 缓存。"""
    resolved_mode = "hentai" if str(mode or "").strip().lower() == "hentai" else "anime"
    allowed_sorts = {"match", "heat", "rank", "score"}
    resolved_sort = sort if sort in allowed_sorts else ("match" if keyword else "heat")
    filter_body: dict[str, Any] = {"type": [2]}
    if resolved_mode == "hentai":
        filter_body["tag"] = [BANGUMI_HENTAI_TAG]
        filter_body["nsfw"] = True
    if extra_filter:
        filter_body.update(extra_filter)
    cache_key = (
        f"search:{resolved_mode}:{keyword}:{resolved_sort}:{limit}:{offset}:"
        f"{json.dumps(filter_body, sort_keys=True, ensure_ascii=False)}"
    )
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached
    url = f"{BGM_BASE}/v0/search/subjects?limit={limit}&offset={offset}"
    body = {"keyword": keyword, "sort": resolved_sort, "filter": filter_body}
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
    result = {
        "source": "bangumi",
        "mode": resolved_mode,
        "sort": resolved_sort,
        "total": int(data.get("total") or 0) if isinstance(data, dict) else 0,
        "items": [normalize_bangumi_subject(item) for item in raw_items if isinstance(item, dict)],
    }
    _cache_set(cache_key, result, SEARCH_TTL)
    return result


def fetch_bangumi_calendar() -> dict[str, Any]:
    """读取 Bangumi 当季每日放送表。"""
    cached = _cache_get("calendar")
    if cached is not None:
        return cached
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
            items = [normalize_bangumi_subject(item) for item in (entry.get("items") or []) if isinstance(item, dict)]
            days.append({
                "id": int(weekday.get("id") or 0),
                "en": str(weekday.get("en") or ""),
                "cn": str(weekday.get("cn") or ""),
                "ja": str(weekday.get("ja") or ""),
                "items": items,
            })
    result = {"source": "bangumi", "mode": "anime", "days": days}
    _cache_set("calendar", result, CALENDAR_TTL)
    return result


def fetch_bangumi_subject(subject_id: int) -> dict[str, Any] | None:
    """按 Bangumi 条目 ID 读取详情。"""
    if subject_id <= 0:
        return None
    cache_key = f"bangumi:subject:{subject_id}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached
    try:
        raw = _fetch_json(f"{BGM_BASE}/v0/subjects/{int(subject_id)}")
    except (httpx.HTTPError, urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
        return None
    if not isinstance(raw, dict) or not raw.get("id"):
        return None
    item = normalize_bangumi_subject(raw)
    _cache_set(cache_key, item, SEARCH_TTL)
    return item


def fetch_anilist_media(media_id: int) -> dict[str, Any] | None:
    """按 AniList 媒体 ID 读取详情。"""
    if media_id <= 0:
        return None
    cache_key = f"anilist:media:{media_id}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached
    try:
        data = _fetch_json(ANILIST_URL, method="POST", body={"query": _ANILIST_BY_ID_QUERY, "variables": {"id": int(media_id)}})
    except (httpx.HTTPError, urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
        return None
    raw = ((data or {}).get("data") or {}).get("Media")
    if not isinstance(raw, dict) or not raw.get("id"):
        return None
    item = normalize_anilist_media(raw)
    _cache_set(cache_key, item, SEARCH_TTL)
    return item


def infer_anime_mode(
    row: Mapping[str, Any],
    *,
    mode_hint: str | None = None,
    tags: Sequence[str] | set[str] = (),
    origin_hint: str | None = None,
) -> str:
    """判断一条作品应按普通动漫 (`anime`) 还是里番 (`hentai`) 检索。"""
    if mode_hint in {"anime", "hentai"}:
        return mode_hint
    if str(origin_hint or "").strip().lower().startswith("hentai:"):
        return "hentai"
    if TAG_HENTAI in tags:
        return "hentai"
    if matches_anime_keywords(row.get("path"), row.get("name"), DEFAULT_HENTAI_KEYWORDS):
        return "hentai"
    return "anime"


def _parse_origin(origin_hint: str | None) -> tuple[str, int] | None:
    raw = str(origin_hint or "").strip()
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


def _match_from_item(item: dict[str, Any], *, mode: str, provider: str, tier: str, confidence: float) -> AnimeMatch:
    return AnimeMatch(
        mode=mode,
        provider=provider,
        subject_id=int(item.get("id") or 0),
        title=str(item.get("title") or "").strip(),
        original_title=str(item.get("original_title") or "").strip(),
        air_date=str(item.get("air_date") or "").strip(),
        cover_url=str(item.get("cover_url") or "").strip(),
        tags=tuple(str(t).strip() for t in (item.get("tags") or []) if str(t).strip()),
        url=str(item.get("url") or "").strip(),
        tier=tier,
        confidence=confidence,
        title_cn=str(item.get("title_cn") or "").strip(),
    )


def _candidate_titles(item: dict[str, Any]) -> list[str]:
    values = [item.get("title"), item.get("original_title"), *(item.get("alt_titles") or [])]
    return [str(v).strip() for v in values if isinstance(v, str) and v.strip()]


def _pick_best_subject(
    norm_q: str,
    items: list[dict[str, Any]],
    *,
    mode: str,
    provider: str,
) -> AnimeMatch | None:
    best_prefix: tuple[float, dict[str, Any]] | None = None
    for item in items:
        norms = [normalize_title_token(t) for t in _candidate_titles(item)]
        norms = [n for n in norms if n]
        if norm_q in norms:
            return _match_from_item(item, mode=mode, provider=provider, tier="exact", confidence=1.0)
        if len(norm_q) < 4:
            continue
        for cand in norms:
            if len(cand) < 4:
                continue
            if cand.startswith(norm_q) or norm_q.startswith(cand) or norm_q in cand or cand in norm_q:
                ratio = min(len(norm_q), len(cand)) / max(len(norm_q), len(cand))
                if ratio >= 0.75 and (best_prefix is None or ratio > best_prefix[0]):
                    best_prefix = (ratio, item)
    if best_prefix is not None:
        return _match_from_item(best_prefix[1], mode=mode, provider=provider, tier="prefix", confidence=0.88)
    return None


def _search_by_mode(query: str, *, mode: str, mode_hint: str | None) -> AnimeMatch | None:
    norm_q = normalize_title_token(query)
    if not norm_q or len(norm_q) < 2:
        return None
    if mode == "hentai":
        al = search_anilist_hentai(query, sort="match", limit=5, page=1)
        hit = _pick_best_subject(norm_q, al.get("items") or [], mode="hentai", provider="anilist")
        if hit is not None:
            return hit
        bgm = search_bangumi_subjects(query, sort="match", limit=5, offset=0, mode="hentai")
        return _pick_best_subject(norm_q, bgm.get("items") or [], mode="hentai", provider="bangumi")

    bgm = search_bangumi_subjects(query, sort="match", limit=5, offset=0, mode="anime")
    hit = _pick_best_subject(norm_q, bgm.get("items") or [], mode="anime", provider="bangumi")
    if hit is not None:
        return hit
    if mode_hint is None:
        al = search_anilist_hentai(query, sort="match", limit=5, page=1)
        return _pick_best_subject(norm_q, al.get("items") or [], mode="hentai", provider="anilist")
    return None


def _clean_fallback_query(fallback_query: str) -> list[str]:
    text = str(fallback_query or "").strip()
    if not text:
        return []
    parsed = parse_anime_filename(text)
    cleaned = parsed.series or parsed.title or text
    stripped = _EDITION_SUFFIX_RE.sub("", cleaned).strip(" -—–_")
    out = [text]
    if cleaned and cleaned != text:
        out.append(cleaned)
    if stripped and stripped not in out:
        out.append(stripped)
    return out


def _query_candidates(
    row: Mapping[str, Any],
    *,
    fallback_query: str,
    library_roots: Sequence[str],
) -> list[str]:
    info = parse_anime_filename(row.get("name"), path=row.get("path"), library_roots=tuple(library_roots))
    raw_list = [info.series or info.title, row.get("series"), row.get("catalog_title"), *_clean_fallback_query(fallback_query)]
    seen: set[str] = set()
    out: list[str] = []
    for raw in raw_list:
        text = str(raw or "").strip()
        norm = normalize_title_token(text)
        if not norm or len(norm) < 2 or norm in seen:
            continue
        if _JAV_CODE_RE.match(text):
            continue
        seen.add(norm)
        out.append(text)
    return out


def _resolve_origin_match(origin_hint: str | None, cache: dict[Any, AnimeMatch | None]) -> AnimeMatch | None:
    parsed = _parse_origin(origin_hint)
    if parsed is None:
        return None
    kind, ref_id = parsed
    ck = ("origin", kind, ref_id)
    if ck in cache:
        return cache[ck]
    if kind == "hentai":
        item = fetch_anilist_media(ref_id)
        match = _match_from_item(item, mode="hentai", provider="anilist", tier="origin", confidence=1.0) if item else None
    else:
        item = fetch_bangumi_subject(ref_id)
        match = _match_from_item(item, mode="anime", provider="bangumi", tier="origin", confidence=1.0) if item else None
    cache[ck] = match
    return match


def resolve_anime_match(
    row: Mapping[str, Any],
    *,
    mode_hint: str | None = None,
    origin_hint: str | None = None,
    fallback_query: str = "",
    library_roots: Sequence[str] = (),
    tags: Sequence[str] | set[str] = (),
    cache: dict[Any, AnimeMatch | None] | None = None,
) -> AnimeMatch | None:
    """按下载来源 (`origin`) 与片名/系列名依次尝试匹配 Bangumi / AniList 条目。"""
    shared_cache = cache if cache is not None else {}
    origin_match = _resolve_origin_match(origin_hint, shared_cache)
    if origin_match is not None:
        return origin_match

    mode = infer_anime_mode(row, mode_hint=mode_hint, tags=tags, origin_hint=origin_hint)
    for query in _query_candidates(row, fallback_query=fallback_query, library_roots=library_roots):
        ck = (mode, mode_hint, normalize_title_token(query))
        if ck not in shared_cache:
            shared_cache[ck] = _search_by_mode(query, mode=mode, mode_hint=mode_hint)
        if shared_cache[ck] is not None:
            return shared_cache[ck]
    return None


def fetch_cover_jpeg(
    url: str,
    *,
    image_cache: dict[str, tuple[bytes, tuple[int, int]] | None] | None = None,
) -> tuple[bytes, tuple[int, int]] | None:
    """下载并校验封面图，统一编码为 JPEG 字节与尺寸。"""
    if not url or not public_https_url(url):
        return None
    if image_cache is not None and url in image_cache:
        return image_cache[url]
    result: tuple[bytes, tuple[int, int]] | None = None
    try:
        with peach_proxy.http_client(timeout=COVER_TIMEOUT, follow_redirects=True) as client:
            resp = client.get(url, headers={"User-Agent": USER_AGENT})
            resp.raise_for_status()
            raw = resp.content
        if raw and len(raw) <= MAX_COVER_BYTES:
            with Image.open(io.BytesIO(raw)) as probe:
                width, height = probe.size
                if width * height <= MAX_COVER_PIXELS and min(width, height) >= MIN_COVER_SIDE:
                    rgb = probe.convert("RGB")
                    out = io.BytesIO()
                    rgb.save(out, "JPEG", quality=92, optimize=True)
                    result = (out.getvalue(), rgb.size)
    except (httpx.HTTPError, UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        result = None
    if image_cache is not None:
        image_cache[url] = result
    return result


def install_anime_cover(
    cover_root: Path | str,
    asset_id: int,
    code: str | None,
    match: AnimeMatch,
    *,
    overwrite: bool = False,
    image_cache: dict[str, tuple[bytes, tuple[int, int]] | None] | None = None,
    batch_id: str = "",
) -> bool:
    """为动漫/里番条目安装官方封面，保留用户手动封面不被覆盖。"""
    if not match.cover_url:
        return False
    key = western_artwork.artwork_key(int(asset_id), code)
    target = Path(cover_root) / f"{key}.jpg"
    if target.is_file() and (not overwrite or cover_artwork.is_user_cover(target)):
        return False
    encoded = fetch_cover_jpeg(match.cover_url, image_cache=image_cache)
    if encoded is None:
        return False
    jpeg_bytes, size = encoded
    evidence = {
        "provider": match.provider,
        "source": field_owners.auto_owner(match.provider),
        "subject_id": match.subject_id,
        "title": match.title,
        "source_url": match.url,
        "image_url": match.cover_url,
        "batch": batch_id or f"anime-{int(asset_id)}",
    }
    try:
        cover_artwork.install_cover(target, "", jpeg_bytes, size, evidence=evidence)
    except cover_artwork.UserCoverKept:
        return False
    return True


def apply_anime_metadata(
    connection,
    asset_id: int,
    row: Mapping[str, Any],
    match: AnimeMatch,
    *,
    library_roots: Sequence[str] = (),
) -> tuple[str, ...]:
    """按字段归属将匹配到的动漫/里番资料写入 `asset`、`entity` 与 `asset_tag`。"""
    owner = field_owners.auto_owner(match.provider)
    info = parse_anime_filename(row.get("name"), path=row.get("path"), library_roots=tuple(library_roots))
    fields: dict[str, str] = {}
    if match.title:
        fields["catalog_title"] = f"{match.title} - {info.episode}" if info.episode else match.title
    if match.original_title:
        fields["original_title"] = match.original_title
    if match.air_date and _AIR_DATE_RE.match(match.air_date):
        fields["release_date"] = match.air_date
    if match.title and (info.episode or str(row.get("series") or "").strip()):
        fields["series"] = match.title

    written: tuple[str, ...] = ()
    if fields:
        result = field_owners.write_owned_fields(connection, [int(asset_id)], fields, owner, require_empty=True)
        written = result.written

    series_name = match.title if ("series" in written or str(row.get("series") or "").strip() == match.title) else ""
    if series_name:
        entities.upsert_asset_entity(
            connection,
            kind="series",
            name=series_name,
            asset_id=int(asset_id),
            role="series",
            source=owner,
            external_provider=match.provider,
            external_id=str(match.subject_id) if match.subject_id else None,
        )

    mode_tag = TAG_HENTAI if match.mode == "hentai" else TAG_ANIME
    tag_list = [mode_tag, *[tag for tag in match.tags[:6] if tag and tag != mode_tag]]
    for tag in tag_list:
        connection.execute(
            "INSERT OR IGNORE INTO asset_tag (asset_id, tag, confidence, source) VALUES (?, ?, ?, ?)",
            (int(asset_id), tag, float(match.confidence), owner),
        )
    return written


def is_clean_chinese_title(text: str | None) -> bool:
    """判断标题是否已经是干净的中文名称（含汉字、不含假名与常见压制/版本后缀）。"""
    value = str(text or "").strip()
    if not value:
        return False
    return bool(_CJK_RE.search(value)) and not _KANA_RE.search(value) and not _RELEASE_NOISE_RE.search(value)


def needs_chinese_rename(current_name: str | None, chinese_title: str | None) -> bool:
    """当前合辑名非中文或带压制噪声、且已取得干净中文标题时返回 True。"""
    current = str(current_name or "").strip()
    target = str(chinese_title or "").strip()
    if not target or len(target) > 80 or target == current:
        return False
    if not (_CJK_RE.search(target) and not _KANA_RE.search(target)):
        return False
    return not is_clean_chinese_title(current)


def resolve_chinese_title(
    match: AnimeMatch,
    *,
    cache: dict[str, str] | None = None,
) -> str:
    """为已匹配的作品取得权威中文标题：优先 Bangumi `name_cn`，否则用原名向 Bangumi 补查。"""
    if match.title_cn and _CJK_RE.search(match.title_cn) and not _KANA_RE.search(match.title_cn):
        return match.title_cn
    if match.provider == "bangumi" and match.title and _CJK_RE.search(match.title) and not _KANA_RE.search(match.title):
        return match.title
    query = match.original_title or match.title
    norm_q = normalize_title_token(query)
    if not norm_q:
        return ""
    shared = cache if cache is not None else {}
    if norm_q in shared:
        return shared[norm_q]
    found = ""
    bgm = search_bangumi_subjects(query, sort="match", limit=5, offset=0, mode=match.mode)
    hit = _pick_best_subject(norm_q, bgm.get("items") or [], mode=match.mode, provider="bangumi")
    if hit is None and match.mode == "hentai":
        bgm_all = search_bangumi_subjects(query, sort="match", limit=5, offset=0, mode="anime")
        hit = _pick_best_subject(norm_q, bgm_all.get("items") or [], mode="anime", provider="bangumi")
    if hit is not None:
        candidate = hit.title_cn or hit.title
        if candidate and _CJK_RE.search(candidate) and not _KANA_RE.search(candidate):
            found = candidate
    shared[norm_q] = found
    return found
