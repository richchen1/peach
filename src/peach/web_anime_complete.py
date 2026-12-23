"""动漫与里番专属自动补全：在线匹配 Bangumi / AniList 并补齐资料与官方封面。"""
from __future__ import annotations

from typing import Any

from . import anime_metadata, media_libraries, settings_file
from .anime_words import TAG_HENTAI
from .web_catalog import VISIBLE_CATALOG_ASSET
from .western_artwork import artwork_key

_MAX_LOOKUPS = 30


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
            for r in conn.execute(
                f"SELECT asset_id, origin FROM download_task WHERE asset_id IN ({marks}) "
                "AND (origin LIKE 'anime:%' OR origin LIKE 'hentai:%') ORDER BY id DESC",
                ids,
            ).fetchall():
                origins.setdefault(int(r[0]), str(r[1]))
            for r in conn.execute(
                f"SELECT asset_id, tag FROM asset_tag WHERE asset_id IN ({marks})",
                ids,
            ).fetchall():
                tags_map.setdefault(int(r[0]), set()).add(str(r[1]))
    return assets, origins, tags_map, roots


def plan_anime_completion(
    contract,
    *,
    mode: str = "all",
    asset_ids: list[int] | None = None,
    limit: int = 50,
    covers_only: bool = False,
) -> list[dict[str, Any]]:
    """扫描需要补全的动漫/里番条目并返回预览计划（纯只读）。"""
    resolved_mode = mode if mode in {"anime", "hentai"} else "all"
    assets, origins, tags_map, roots = _load_candidates(
        contract, mode=resolved_mode, asset_ids=asset_ids, limit=limit,
    )
    online_cache: dict[Any, anime_metadata.AnimeMatch | None] = {}
    items: list[dict[str, Any]] = []
    mode_hint = None if resolved_mode == "all" else resolved_mode
    for row in assets:
        if not _needs_completion(contract, row, covers_only=covers_only):
            continue
        if len(online_cache) >= _MAX_LOOKUPS:
            break
        aid = int(row["id"])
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
        if match is None:
            continue
        key = artwork_key(aid, row.get("code"))
        will_cover = bool(match.cover_url) and not contract.has_cover(key)
        will_fields = [] if covers_only else _missing_field_names(row, match)
        if not will_cover and not will_fields:
            continue
        items.append({
            "asset_id": aid,
            "name": str(row.get("name") or ""),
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
    return items


def w_anime_auto_complete(contract, body):
    """预览或执行动漫/里番自动补全（`apply=False` 只预览；`apply=True` 写资料并下载官方封面）。"""
    payload = body or {}
    apply_changes = bool(payload.get("apply"))
    mode = str(payload.get("mode") or "all").strip().lower()
    covers_only = bool(payload.get("covers_only"))
    limit = max(1, min(200, int(payload.get("limit") or 50)))
    raw_ids = payload.get("asset_ids")
    asset_ids = [int(x) for x in raw_ids] if isinstance(raw_ids, list) and raw_ids else None

    planned = plan_anime_completion(
        contract, mode=mode, asset_ids=asset_ids, limit=limit, covers_only=covers_only,
    )
    applied_covers = 0
    applied_metadata = 0
    if apply_changes and planned:
        image_cache: dict[str, tuple[bytes, tuple[int, int]] | None] = {}
        for item in planned:
            if item["will_fill_cover"] and anime_metadata.install_anime_cover(
                contract.cover_root,
                item["asset_id"],
                item["code"] or None,
                item["_match"],
                image_cache=image_cache,
            ):
                applied_covers += 1
        if not covers_only:
            roots = tuple(root for paths in settings_file.active().locations.values() for root in paths)
            with contract.write_transaction() as conn:
                for item in planned:
                    written = anime_metadata.apply_anime_metadata(
                        conn, item["asset_id"], item["_row"], item["_match"], library_roots=roots,
                    )
                    if written or item["will_fill_fields"]:
                        applied_metadata += 1
        if applied_covers or applied_metadata:
            contract.cache_bust()

    public_items = [{k: v for k, v in item.items() if not k.startswith("_")} for item in planned]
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
