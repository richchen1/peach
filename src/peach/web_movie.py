"""电影专区的 TMDB 在线资料代理、规则配置与独立「想要」清单。

支持 TMDB v3 API Key（`?api_key=...`）与 v4 Read Access Token（Bearer）。
配置文件与「想要」清单保存在 `<data_root>/state/movie-config.json` 与
`<data_root>/state/movie-wants.json`，不触碰 `ledger.db`。
"""
from __future__ import annotations

import json
import os
import random
import threading
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from . import media_libraries, peach_proxy, settings_file
from .anime_rules import anime_keyword_sql, anime_tag_sql
from .western_artwork import artwork_key
from .user_messages import UserValueError

TMDB_API_BASE = "https://api.themoviedb.org/3"
TMDB_IMAGE_BASE = "https://image.tmdb.org/t/p/w500"
TMDB_CACHE_TTL = 300.0
TIMEOUT = httpx.Timeout(12.0, connect=6.0)

DEFAULT_MOVIE_KEYWORDS: tuple[str, ...] = (
    "movie", "movies", "film", "4k.remux", "bluray.remux",
    *(bytes.fromhex(h).decode("utf-8") for h in ("e794b5e5bdb1", "e99bbbe5bdb1")),
)

_STATE_LOCK = threading.RLock()
_CACHE_LOCK = threading.RLock()
_CACHE: dict[str, tuple[float, Any]] = {}


def _state_dir() -> Path:
    root = Path(settings_file.active().data_root)
    target = root / "state"
    target.mkdir(parents=True, exist_ok=True)
    return target


def _config_path() -> Path:
    return _state_dir() / "movie-config.json"


def _wants_path() -> Path:
    return _state_dir() / "movie-wants.json"


def _load_config() -> dict[str, Any]:
    path = _config_path()
    if not path.is_file():
        return {"tmdb_api_key": "", "keywords": list(DEFAULT_MOVIE_KEYWORDS)}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"tmdb_api_key": "", "keywords": list(DEFAULT_MOVIE_KEYWORDS)}
    if not isinstance(raw, dict):
        return {"tmdb_api_key": "", "keywords": list(DEFAULT_MOVIE_KEYWORDS)}
    keywords = raw.get("keywords")
    clean_kw = [str(k).strip() for k in keywords if str(k).strip()] if isinstance(keywords, list) else list(DEFAULT_MOVIE_KEYWORDS)
    key = str(raw.get("tmdb_api_key") or "").strip()
    return {"tmdb_api_key": key, "keywords": clean_kw}


def _save_config(data: dict[str, Any]) -> dict[str, Any]:
    path = _config_path()
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data


def active_tmdb_key() -> str:
    env_key = (os.environ.get("PEACH_TMDB_API_KEY") or os.environ.get("TMDB_API_KEY") or "").strip()
    if env_key:
        return env_key
    return _load_config().get("tmdb_api_key", "")


def movie_keywords() -> list[str]:
    return list(_load_config().get("keywords") or DEFAULT_MOVIE_KEYWORDS)


def movie_predicate(config, *, negate: bool = False, anime_keywords=None):
    """匹配电影媒体库根目录，或命中电影关键词/标签且不属于动漫/里番的资产。"""
    active_keywords = movie_keywords()
    roots = [
        (item["location"], item["root"])
        for row in media_libraries.libraries(config)
        if row.get("content_type") == "movie"
        for item in row["roots"]
    ]
    terms: list[str] = []
    params: list[str] = []
    if roots:
        root_clause, root_params = media_libraries._root_scope(roots)
        terms.append(root_clause)
        params.extend(root_params)
    match_terms: list[str] = []
    match_params: list[str] = []
    kw_clause, kw_params = anime_keyword_sql(active_keywords)
    if kw_clause != "0":
        match_terms.append(kw_clause)
        match_params.extend(kw_params)
    tag_clause, tag_params = anime_tag_sql(active_keywords)
    if tag_clause != "0":
        match_terms.append(tag_clause)
        match_params.extend(tag_params)
    if match_terms:
        non_anime_clause, non_anime_params = media_libraries.anime_predicate(
            config, negate=True, keywords=anime_keywords
        )
        non_hentai_clause, non_hentai_params = media_libraries.hentai_predicate(negate=True)
        matched = "(" + " OR ".join(match_terms) + ")"
        terms.append(f"({matched} AND {non_anime_clause} AND {non_hentai_clause})")
        params.extend(match_params)
        params.extend(non_anime_params)
        params.extend(non_hentai_params)
    if not terms:
        return ("1" if negate else "0"), []
    combined = "(" + " OR ".join(terms) + ")"
    return (f"NOT {combined}" if negate else combined), params


def _mask_key(key: str) -> str:
    if not key:
        return ""
    if len(key) <= 8:
        return "****"
    return f"{key[:4]}…{key[-4:]}"


def _load_wants() -> list[dict[str, Any]]:
    path = _wants_path()
    if not path.is_file():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    return [item for item in raw if isinstance(item, dict)] if isinstance(raw, list) else []


def _save_wants(items: list[dict[str, Any]]) -> None:
    path = _wants_path()
    path.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


def _want_ids() -> set[int]:
    with _STATE_LOCK:
        return {int(item.get("id") or 0) for item in _load_wants()}


def _first(args: dict[str, Any], key: str, default: str = "") -> str:
    raw = args.get(key)
    if isinstance(raw, list):
        raw = raw[0] if raw else ""
    text = str(raw or "").strip()
    return text or default


def _int_arg(args: dict[str, Any], key: str, default: int, *, low: int = 1, high: int = 500) -> int:
    raw = _first(args, key)
    if not raw:
        return default
    try:
        val = int(raw)
    except ValueError:
        return default
    return max(low, min(high, val))


def _is_bearer_token(key: str) -> bool:
    return key.startswith("eyJ") or len(key) > 48


def _tmdb_get(endpoint: str, params: dict[str, Any] | None = None) -> tuple[dict[str, Any] | None, str]:
    key = active_tmdb_key()
    if not key:
        return None, "missing_key"
    query = {"language": "zh-CN", **(params or {})}
    headers: dict[str, str] = {"Accept": "application/json"}
    if _is_bearer_token(key):
        headers["Authorization"] = f"Bearer {key}"
    else:
        query["api_key"] = key
    cache_key = f"{endpoint}?{urllib.parse.urlencode(sorted(query.items()))}"
    now = time.monotonic()
    with _CACHE_LOCK:
        hit = _CACHE.get(cache_key)
        if hit and now - hit[0] < TMDB_CACHE_TTL:
            return hit[1], ""
    url = f"{TMDB_API_BASE}{endpoint}"
    try:
        with peach_proxy.http_client(timeout=TIMEOUT, follow_redirects=True) as client:
            resp = client.get(url, params=query, headers=headers)
        if resp.status_code == 401:
            return None, "TMDB API key invalid or expired (HTTP 401)"
        resp.raise_for_status()
        data = resp.json()
    except httpx.HTTPError as exc:
        return None, str(exc)
    with _CACHE_LOCK:
        _CACHE[cache_key] = (now, data)
    return data, ""


def _map_movie(row: dict[str, Any], wanted: set[int]) -> dict[str, Any]:
    mid = int(row.get("id") or 0)
    poster = str(row.get("poster_path") or "").strip()
    title = str(row.get("title") or row.get("original_title") or "").strip()
    original_title = str(row.get("original_title") or "").strip()
    vote = row.get("vote_average")
    score = round(float(vote), 1) if isinstance(vote, (int, float)) and vote > 0 else None
    votes = int(row.get("vote_count") or 0) or None
    return {
        "id": mid,
        "source": "tmdb",
        "title": title,
        "original_title": original_title,
        "air_date": str(row.get("release_date") or "").strip(),
        "score": score,
        "votes": votes,
        "cover_url": f"{TMDB_IMAGE_BASE}{poster}" if poster else "",
        "summary": str(row.get("overview") or "").strip(),
        "url": f"https://www.themoviedb.org/movie/{mid}" if mid else "",
        "wanted": mid in wanted,
    }


def _unconfigured_payload(sort: str = "") -> dict[str, Any]:
    return {
        "source": "tmdb",
        "configured": False,
        "sort": sort,
        "total": 0,
        "page": 1,
        "limit": 20,
        "items": [],
        "error_code": "tmdb_key_missing",
        "error": "TMDB API key required",
    }


def q_movie_config(contract, args):
    cfg = _load_config()
    key = active_tmdb_key()
    return {
        "configured": bool(key),
        "key_hint": _mask_key(key),
        "keywords": cfg["keywords"],
    }


def w_movie_config(contract, body):
    payload = body or {}
    with _STATE_LOCK:
        cfg = _load_config()
        if "tmdbApiKey" in payload:
            cfg["tmdb_api_key"] = str(payload.get("tmdbApiKey") or "").strip()
        if "keywords" in payload and isinstance(payload.get("keywords"), list):
            cfg["keywords"] = [str(k).strip() for k in payload["keywords"] if str(k).strip()]
        _save_config(cfg)
    with _CACHE_LOCK:
        _CACHE.clear()
    key = active_tmdb_key()
    return {
        "ok": True,
        "configured": bool(key),
        "key_hint": _mask_key(key),
        "keywords": cfg["keywords"],
    }


def q_movie_series(contract, args):
    """电影专区的系列列表：聚合电影媒体库及命中电影关键词规则的可见视频。"""
    config = settings_file.active()
    keywords = movie_keywords()
    has_library = any(row.get("content_type") == "movie" for row in media_libraries.libraries(config))
    configured = has_library or bool(keywords)
    if not configured:
        return {"configured": False, "has_library": False, "keywords": keywords, "tmdb_configured": bool(active_tmdb_key()), "items": []}
    from .web_settings import anime_keywords
    clause, params = movie_predicate(config, anime_keywords=anime_keywords(contract))
    from .web_catalog import VISIBLE_CATALOG_ASSET
    with contract.read_connection() as c:
        rows = c.execute(
            f"""
            SELECT e.id, e.canonical_name AS name,
                   COUNT(DISTINCT a.id) AS count,
                   COALESCE(
                     MIN(CASE WHEN a.snapshot_path IS NOT NULL THEN a.id END),
                     MIN(a.id)
                   ) AS cover_asset_id,
                   MAX(CASE WHEN a.snapshot_path IS NOT NULL THEN 1 ELSE 0 END) AS has_thumb,
                   MAX(a.first_seen) AS latest_added_at
            FROM entity e
            JOIN asset_entity ae ON ae.entity_id = e.id
            JOIN asset a ON a.id = ae.asset_id
            WHERE e.kind = 'series' AND {VISIBLE_CATALOG_ASSET} AND ({clause})
            GROUP BY e.id, e.canonical_name
            ORDER BY latest_added_at DESC, e.canonical_name COLLATE NOCASE ASC
            """,
            params,
        ).fetchall()
        cover_rows = c.execute(
            f"""
            SELECT ae.entity_id, a.id, a.code
            FROM asset_entity ae
            JOIN entity e ON e.id = ae.entity_id
            JOIN asset a ON a.id = ae.asset_id
            WHERE e.kind = 'series' AND {VISIBLE_CATALOG_ASSET} AND ({clause})
            ORDER BY ae.entity_id, a.id
            """,
            params,
        ).fetchall()
    series_cover: dict[int, str] = {}
    for eid, aid, code in cover_rows:
        eid_int = int(eid)
        if eid_int in series_cover:
            continue
        key = artwork_key(int(aid), code)
        if contract.has_cover(key):
            ver = contract.cover_version(key)
            url = f"/cover?code={key}&thumb=2"
            series_cover[eid_int] = f"{url}&v={ver}" if ver else url
    items = []
    for row in rows:
        item = dict(row)
        item["has_thumb"] = bool(item["has_thumb"])
        cover_url = series_cover.get(int(item["id"]), "")
        item["cover_url"] = cover_url
        item["has_cover"] = bool(cover_url)
        items.append(item)
    return {
        "configured": True,
        "has_library": has_library,
        "keywords": keywords,
        "tmdb_configured": bool(active_tmdb_key()),
        "items": items,
    }


def q_movie_releases(contract, args):
    """TMDB 近期热映与即将上映电影。"""
    if not active_tmdb_key():
        return {"source": "tmdb", "configured": False, "groups": [], "error_code": "tmdb_key_missing", "error": "TMDB API key required"}
    wanted = _want_ids()
    now_data, err1 = _tmdb_get("/movie/now_playing", {"page": 1})
    up_data, err2 = _tmdb_get("/movie/upcoming", {"page": 1})
    if err1 == "missing_key" or err2 == "missing_key":
        return {"source": "tmdb", "configured": False, "groups": [], "error_code": "tmdb_key_missing", "error": "TMDB API key required"}
    if not now_data and not up_data:
        return {"source": "tmdb", "configured": True, "groups": [], "error": err1 or err2}
    groups = []
    if now_data and now_data.get("results"):
        groups.append({
            "id": "now_playing",
            "title": "Now Playing",
            "items": [_map_movie(r, wanted) for r in now_data["results"][:20]],
        })
    if up_data and up_data.get("results"):
        groups.append({
            "id": "upcoming",
            "title": "Upcoming",
            "items": [_map_movie(r, wanted) for r in up_data["results"][:20]],
        })
    return {"source": "tmdb", "configured": True, "groups": groups}


def _discover_search(keyword: str, *, sort: str, release: str, page: int, seed_raw: str, wanted: set[int]) -> dict[str, Any]:
    data, err = _tmdb_get("/search/movie", {"query": keyword, "page": page, "include_adult": "false"})
    if err:
        return {"source": "tmdb", "configured": True, "sort": sort, "total": 0, "page": page, "limit": 20, "items": [], "error": err}
    items = [_map_movie(r, wanted) for r in (data or {}).get("results") or []]
    if sort == "random":
        active_seed = seed_raw or str(int(time.time() * 1000))
        random.Random(f"{active_seed}:{page}:{keyword}").shuffle(items)
    return {
        "source": "tmdb",
        "configured": True,
        "sort": sort,
        "release": release,
        "total": int((data or {}).get("total_results") or len(items)),
        "page": page,
        "limit": 20,
        "items": items,
    }


def _discover_random(*, page: int, seed_raw: str, wanted: set[int]) -> dict[str, Any]:
    active_seed = seed_raw or str(int(time.time() * 1000))
    rng = random.Random(f"{active_seed}:{page}")
    pick_page = rng.randint(1, 30)
    data, err = _tmdb_get("/discover/movie", {"sort_by": "popularity.desc", "page": pick_page, "vote_count.gte": 30})
    if err:
        return {"source": "tmdb", "configured": True, "sort": "random", "total": 0, "page": page, "limit": 20, "items": [], "error": err}
    items = [_map_movie(r, wanted) for r in (data or {}).get("results") or []]
    rng.shuffle(items)
    return {
        "source": "tmdb",
        "configured": True,
        "sort": "random",
        "seed": active_seed,
        "total": int((data or {}).get("total_results") or len(items)),
        "page": page,
        "limit": 20,
        "items": items,
    }


def q_movie_discover(contract, args):
    """按热度/最新/评分/排名/随机发现电影（TMDB），支持分页。"""
    sort = _first(args, "sort", "heat")
    if not active_tmdb_key():
        return _unconfigured_payload(sort=sort)
    keyword = _first(args, "q")
    release = _first(args, "release", "all").lower()
    if release not in {"all", "released", "upcoming"}:
        release = "all"
    page = _int_arg(args, "page", 1, low=1, high=500)
    seed_raw = _first(args, "seed")
    wanted = _want_ids()
    if keyword:
        return _discover_search(keyword, sort=sort, release=release, page=page, seed_raw=seed_raw, wanted=wanted)
    if sort == "random":
        return _discover_random(page=page, seed_raw=seed_raw, wanted=wanted)
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    sort_map = {
        "heat": "popularity.desc",
        "date": "primary_release_date.desc",
        "score": "vote_average.desc",
        "rank": "vote_count.desc",
    }
    params: dict[str, Any] = {
        "sort_by": sort_map.get(sort, "popularity.desc"),
        "page": page,
    }
    if sort == "score":
        params["vote_count.gte"] = 300
    elif sort == "date":
        if release == "upcoming":
            params["primary_release_date.gte"] = today
            params["sort_by"] = "primary_release_date.asc"
        elif release == "released":
            params["primary_release_date.lte"] = today
    data, err = _tmdb_get("/discover/movie", params)
    if err:
        return {"source": "tmdb", "configured": True, "sort": sort, "total": 0, "page": page, "limit": 20, "items": [], "error": err}
    items = [_map_movie(r, wanted) for r in (data or {}).get("results") or []]
    return {
        "source": "tmdb",
        "configured": True,
        "sort": sort,
        "release": release,
        "total": int((data or {}).get("total_results") or len(items)),
        "page": page,
        "limit": 20,
        "items": items,
    }


def q_movie_online(contract, args):
    """TMDB 在线电影目录分页检索。"""
    if not active_tmdb_key():
        return _unconfigured_payload()
    keyword = _first(args, "q")
    page = _int_arg(args, "page", 1, low=1, high=500)
    wanted = _want_ids()
    if keyword:
        data, err = _tmdb_get("/search/movie", {"query": keyword, "page": page, "include_adult": "false"})
    else:
        data, err = _tmdb_get("/movie/popular", {"page": page})
    if err:
        return {"source": "tmdb", "configured": True, "total": 0, "page": page, "limit": 20, "items": [], "error": err}
    items = [_map_movie(r, wanted) for r in (data or {}).get("results") or []]
    return {
        "source": "tmdb",
        "configured": True,
        "total": int((data or {}).get("total_results") or len(items)),
        "page": page,
        "limit": 20,
        "items": items,
    }


def q_movie_wants(contract, args):
    with _STATE_LOCK:
        items = _load_wants()
    return {"items": items, "total": len(items)}


def w_movie_wants(contract, body):
    payload = body or {}
    action = str(payload.get("action") or "add").strip().lower()
    with _STATE_LOCK:
        items = _load_wants()
        if action == "add":
            mid = int(payload.get("id") or 0)
            title = str(payload.get("title") or "").strip()
            if mid <= 0 or not title:
                raise UserValueError("api.playlists.nameRequired")
            if not any(int(item.get("id") or 0) == mid for item in items):
                items.insert(0, {
                    "id": mid,
                    "source": "tmdb",
                    "title": title,
                    "original_title": str(payload.get("original_title") or "").strip(),
                    "air_date": str(payload.get("air_date") or "").strip(),
                    "score": payload.get("score"),
                    "votes": payload.get("votes"),
                    "cover_url": str(payload.get("cover_url") or "").strip(),
                    "summary": str(payload.get("summary") or "").strip(),
                    "url": str(payload.get("url") or f"https://www.themoviedb.org/movie/{mid}").strip(),
                    "added_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                })
                _save_wants(items)
        elif action == "remove":
            mid = int(payload.get("id") or 0)
            items = [item for item in items if int(item.get("id") or 0) != mid]
            _save_wants(items)
        elif action == "clear":
            items = []
            _save_wants(items)
    return {"items": items, "total": len(items)}
