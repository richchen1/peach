"""Profile 级持久播放列表的读写契约。"""
from __future__ import annotations

import re
import urllib.parse
from pathlib import Path
from typing import Protocol

from . import anime_metadata, settings_file
from .personal_records import VANISHED
from .web_activity import DEFAULT_PROFILE_ID
from .web_catalog import con_entities, entity_ref
from .western_artwork import artwork_key
from .media_sources import cost_for
from .user_messages import UserValueError


MAX_PLAYLIST_ITEMS = 200
#: 卡片上摆几张脸、封面翻几张。两个都是卡片的容量，不是数据上限。
PLAYLIST_FACES = 3
PLAYLIST_PREVIEWS = 5
#: 一张卡只按前这么多个视频统计署名。列表最多 200 个，全查一遍只为排三张头像。
PLAYLIST_FACE_SCAN = 40


class PlaylistContract(Protocol):
    cover_root: Path
    def cache_bust(self) -> None: ...
    def read_connection(self): ...
    def has_snapshot(self, value) -> bool: ...
    def has_cover(self, code: str | None) -> bool: ...
    def cover_version(self, code: str | None) -> str: ...
    def write_transaction(self): ...


def _name(value: object) -> str:
    if not isinstance(value, str):
        raise TypeError("name must be a string")
    name = value.strip()
    if not name:
        raise UserValueError("api.playlists.nameRequired")
    if len(name) > 80:
        raise UserValueError("api.playlists.nameTooLong")
    return name


def _ids(value: object, *, allow_empty: bool = True) -> list[int]:
    if not isinstance(value, list):
        raise TypeError("asset_ids must be a list")
    ids = list(dict.fromkeys(int(item) for item in value))
    if not allow_empty and not ids:
        raise UserValueError("api.playlists.itemsRequired")
    if len(ids) > MAX_PLAYLIST_ITEMS:
        raise UserValueError("api.playlists.tooManyItems", {"limit": MAX_PLAYLIST_ITEMS})
    return ids


def _playlist(connection, playlist_id: int):
    row = connection.execute(
        "SELECT id,profile_id,name,source_kind,source_seed_asset_id,current_asset_id,"
        "created_at,updated_at FROM playlist WHERE id=? AND profile_id=?",
        (playlist_id, DEFAULT_PROFILE_ID),
    ).fetchone()
    if row is None:
        raise KeyError("playlist not found")
    return row


def _existing_video_ids(connection, ids: list[int]) -> list[int]:
    if not ids:
        return []
    marks = ",".join("?" * len(ids))
    found = {
        int(row[0]) for row in connection.execute(
            f"SELECT id FROM asset WHERE id IN ({marks}) AND medium='video' "
            "AND disposal IS NULL",
            ids,
        )
    }
    missing = [asset_id for asset_id in ids if asset_id not in found]
    if missing:
        raise UserValueError("api.playlists.unavailableVideo", {"assetId": missing[0]})
    return ids


def _ordered_ids(connection, playlist_id: int) -> list[int]:
    return [int(row[0]) for row in connection.execute(
        "SELECT asset_id FROM playlist_item WHERE playlist_id=? ORDER BY position",
        (playlist_id,),
    )]


def _replace_order(connection, playlist_id: int, ids: list[int]) -> None:
    # UNIQUE(playlist_id,position) 使直接原位交换会短暂撞位；先整体移到临时高位区间，
    # 再按最终顺序写回，事务外永远看不到中间状态。
    connection.execute(
        "UPDATE playlist_item SET position=position+1000000 WHERE playlist_id=?",
        (playlist_id,),
    )
    connection.executemany(
        "UPDATE playlist_item SET position=? WHERE playlist_id=? AND asset_id=?",
        [(position, playlist_id, asset_id) for position, asset_id in enumerate(ids)],
    )


def _ordered_members(connection, playlist_ids: list[int]):
    """每个播放列表按位置排好的成员，带「封面在不在盘上」要用的路径与番号。"""
    if not playlist_ids:
        return {}
    marks = ",".join("?" * len(playlist_ids))
    members: dict[int, list[tuple[int, str | None, str | None]]] = {}
    for playlist_id, asset_id, snapshot, code in connection.execute(
        f"SELECT pi.playlist_id,pi.asset_id,a.snapshot_path,a.code FROM playlist_item pi "
        f"JOIN asset a ON a.id=pi.asset_id WHERE pi.playlist_id IN ({marks}) "
        "ORDER BY pi.playlist_id,pi.position", playlist_ids,
    ):
        members.setdefault(int(playlist_id), []).append((int(asset_id), snapshot, code))
    return members


def _cover_url_for(contract: PlaylistContract, asset_id: int, code: str | None) -> str:
    has_cover = getattr(contract, "has_cover", None)
    if not callable(has_cover):
        return ""
    key = artwork_key(asset_id, code)
    if not has_cover(key):
        return ""
    url = f"/cover?code={urllib.parse.quote(key)}&thumb=2"
    cover_version = getattr(contract, "cover_version", None)
    version = cover_version(key) if callable(cover_version) else ""
    return f"{url}&v={urllib.parse.quote(version)}" if version else url


def _playlist_faces(contract: PlaylistContract, members):
    """列表里出镜最多的几位，卡片拿它当署名。

    首页 feed 的卡片署名的是这一个视频的人；一张播放列表卡署名的是整份列表，所以
    按出现次数排，同次数按先出现的排——同一份列表两次打开不该换一批脸。
    """
    scanned = {playlist_id: [asset_id for asset_id, *_ in items[:PLAYLIST_FACE_SCAN]]
               for playlist_id, items in members.items()}
    ids = sorted({asset_id for batch in scanned.values() for asset_id in batch})
    if not ids:
        return {playlist_id: [] for playlist_id in members}
    marks = ",".join("?" * len(ids))
    owners: dict[int, list[tuple[str, int, str]]] = {}
    for asset_id, entity_id, kind, name in con_entities(contract, ids, marks):
        if kind in ("performer", "creator"):
            owners.setdefault(int(asset_id), []).append((kind, int(entity_id), name))
    faces = {}
    for playlist_id, batch in scanned.items():
        seen: dict[int, dict] = {}
        for asset_id in batch:
            for kind, entity_id, name in owners.get(asset_id, ()):
                entry = seen.setdefault(entity_id, {"kind": kind, "id": entity_id,
                                                    "name": name, "n": 0})
                entry["n"] += 1
        ranked = sorted(seen.values(), key=lambda entry: -entry["n"])[:PLAYLIST_FACES]
        faces[playlist_id] = [
            dict(entity_ref(contract, entry["kind"], entry["id"], entry["name"]),
                 kind=entry["kind"]) for entry in ranked]
    return faces


def q_playlists(contract: PlaylistContract, _args=None):
    with contract.read_connection() as connection:
        rows = [dict(row) for row in connection.execute(
            "SELECT p.id,p.name,p.source_kind,p.source_seed_asset_id,p.current_asset_id,"
            "p.created_at,p.updated_at,count(pi.asset_id) item_count,"
            "COALESCE(p.current_asset_id,(SELECT first.asset_id FROM playlist_item first "
            "WHERE first.playlist_id=p.id ORDER BY first.position LIMIT 1)) preview_asset_id "
            "FROM playlist p LEFT JOIN playlist_item pi ON pi.playlist_id=p.id "
            "WHERE p.profile_id=? GROUP BY p.id ORDER BY p.updated_at DESC,p.id DESC",
            (DEFAULT_PROFILE_ID,),
        )]
        members = _ordered_members(connection, [int(row["id"]) for row in rows])
    faces = _playlist_faces(contract, members)
    for row in rows:
        items = members.get(int(row["id"]), [])
        # 轮播的第一张就是点「继续播放」会看到的那一个：翻起来不会先给一张别的。
        current = row["current_asset_id"]
        ordered = ([asset for asset in items if asset[0] == current]
                   + [asset for asset in items if asset[0] != current])
        row["member_ids"] = [asset_id for asset_id, _snapshot, _code in items]
        row["preview_ids"] = [asset_id for asset_id, snapshot, _code in ordered
                              if contract.has_snapshot(snapshot)][:PLAYLIST_PREVIEWS]
        cover_urls = [_cover_url_for(contract, asset_id, code) for asset_id, _snapshot, code in ordered]
        row["cover_url"] = next((url for url in cover_urls if url), "")
        row["has_cover"] = bool(row["cover_url"])
        preview_urls: list[str] = []
        seen_urls: set[str] = set()
        for (asset_id, snapshot, _code), cover_url in zip(ordered, cover_urls):
            candidate = cover_url or (f"/poster?id={asset_id}&c=4" if contract.has_snapshot(snapshot) else "")
            if candidate and candidate not in seen_urls:
                seen_urls.add(candidate)
                preview_urls.append(candidate)
                if len(preview_urls) >= PLAYLIST_PREVIEWS:
                    break
        row["preview_urls"] = preview_urls
        row["faces"] = faces.get(int(row["id"]), [])
    return {"items": rows}


def q_playlist(contract: PlaylistContract, args):
    playlist_id = int(args["id"])
    with contract.read_connection() as connection:
        playlist = dict(_playlist(connection, playlist_id))
        items = [dict(row) for row in connection.execute(
            "SELECT a.id,a.location,a.path,a.name,a.creator,a.studio,a.code,a.size,a.duration,"
            "a.width,a.height,a.ctx_orient,a.snapshot_path,a.play_count,a.leave_ratio,"
            "a.feedback,a.disposal,a.o_count,pi.position "
            "FROM playlist_item pi JOIN asset a ON a.id=pi.asset_id "
            "WHERE pi.playlist_id=? ORDER BY pi.position",
            (playlist_id,),
        )]
    for item in items:
        item["cost"] = cost_for(item['location'], item.pop('path', None))
        item["has_thumb"] = contract.has_snapshot(item.pop("snapshot_path", None))
    playlist["items"] = items
    playlist["item_count"] = len(items)
    # 已消失的条目照旧列出、页面上标出来，但不当续播位置：文件不在盘上，打开也播不了。
    gone = {item["id"] for item in items if item["disposal"] == VANISHED}
    if playlist["current_asset_id"] in gone:
        playable = [item["id"] for item in items if item["id"] not in gone]
        playlist["current_asset_id"] = playable[0] if playable else None
    return playlist


def _natural_key(value: str):
    return [int(part) if part.isdigit() else part.casefold() for part in re.split(r"(\d+)", value or "")]


def _sort_by_natural_name(connection, ids: list[int]) -> list[int]:
    if len(ids) <= 1:
        return ids
    names = {
        int(row[0]): str(row[1] or "")
        for row in connection.execute(
            f"SELECT id,name FROM asset WHERE id IN ({','.join('?' * len(ids))})",
            tuple(ids),
        )
    }
    return sorted(ids, key=lambda asset_id: (_natural_key(names.get(asset_id, "")), asset_id))


def _update_reordered_current(connection, playlist_id: int, current: list[int], ids: list[int],
                              row, now: str, reset_current: bool) -> None:
    if reset_current or row["current_asset_id"] == (current[0] if current else None):
        connection.execute(
            f"UPDATE playlist SET current_asset_id=?,updated_at={now} WHERE id=?",
            (ids[0] if ids else None, playlist_id),
        )
    else:
        connection.execute(f"UPDATE playlist SET updated_at={now} WHERE id=?", (playlist_id,))


def w_playlist(contract: PlaylistContract, body):
    action = str(body.get("action") or "")
    contract.cache_bust()
    with contract.write_transaction() as connection:
        now = "strftime('%Y-%m-%dT%H:%M:%fZ','now')"
        if action == "create":
            name = _name(body.get("name"))
            ids = _existing_video_ids(connection, _ids(body.get("asset_ids", [])))
            source_kind = "mix" if body.get("source_kind") == "mix" else "manual"
            if source_kind != "mix":
                ids = _sort_by_natural_name(connection, ids)
            seed_id = int(body["source_seed_asset_id"]) if body.get("source_seed_asset_id") else None
            if seed_id is not None and seed_id not in ids:
                raise UserValueError("api.playlists.mixSeedMissing")
            cursor = connection.execute(
                f"INSERT INTO playlist(profile_id,name,source_kind,source_seed_asset_id,"
                f"current_asset_id,created_at,updated_at) VALUES(?,?,?,?,?,{now},{now})",
                (DEFAULT_PROFILE_ID, name, source_kind, seed_id, ids[0] if ids else None),
            )
            playlist_id = int(cursor.lastrowid)
            connection.executemany(
                f"INSERT INTO playlist_item(playlist_id,asset_id,position,added_at) "
                f"VALUES(?,?,?,{now})",
                [(playlist_id, asset_id, position) for position, asset_id in enumerate(ids)],
            )
        else:
            playlist_id = int(body["id"])
            row = _playlist(connection, playlist_id)
            if action == "rename":
                connection.execute(
                    f"UPDATE playlist SET name=?,updated_at={now} WHERE id=?",
                    (_name(body.get("name")), playlist_id),
                )
            elif action == "delete":
                # 运行时 sqlite 连接不依赖 PRAGMA foreign_keys；子表必须显式清理。
                connection.execute("DELETE FROM playlist_item WHERE playlist_id=?", (playlist_id,))
                connection.execute("DELETE FROM playlist WHERE id=?", (playlist_id,))
                return {"ok": True, "deleted": playlist_id}
            elif action == "add":
                additions = _existing_video_ids(
                    connection, _ids(body.get("asset_ids"), allow_empty=False),
                )
                current = _ordered_ids(connection, playlist_id)
                additions = [asset_id for asset_id in additions if asset_id not in current]
                connection.executemany(
                    f"INSERT INTO playlist_item(playlist_id,asset_id,position,added_at) "
                    f"VALUES(?,?,?,{now})",
                    [(playlist_id, asset_id, len(current) + offset)
                     for offset, asset_id in enumerate(additions)],
                )
                if row["current_asset_id"] is None and additions:
                    connection.execute(
                        "UPDATE playlist SET current_asset_id=? WHERE id=?",
                        (additions[0], playlist_id),
                    )
                connection.execute(f"UPDATE playlist SET updated_at={now} WHERE id=?", (playlist_id,))
            elif action == "remove":
                asset_id = int(body["asset_id"])
                connection.execute(
                    "DELETE FROM playlist_item WHERE playlist_id=? AND asset_id=?",
                    (playlist_id, asset_id),
                )
                remaining = _ordered_ids(connection, playlist_id)
                _replace_order(connection, playlist_id, remaining)
                current_id = row["current_asset_id"]
                if current_id == asset_id:
                    current_id = remaining[0] if remaining else None
                connection.execute(
                    f"UPDATE playlist SET current_asset_id=?,updated_at={now} WHERE id=?",
                    (current_id, playlist_id),
                )
            elif action == "reorder":
                ids = _ids(body.get("asset_ids"))
                current = _ordered_ids(connection, playlist_id)
                if len(ids) != len(current) or set(ids) != set(current):
                    raise UserValueError("api.playlists.reorderIncomplete")
                _replace_order(connection, playlist_id, ids)
                _update_reordered_current(
                    connection, playlist_id, current, ids, row, now, bool(body.get("reset_current"))
                )
            elif action == "progress":
                asset_id = int(body["asset_id"])
                if asset_id not in _ordered_ids(connection, playlist_id):
                    raise UserValueError("api.playlists.progressOutsidePlaylist")
                connection.execute(
                    f"UPDATE playlist SET current_asset_id=?,updated_at={now} WHERE id=?",
                    (asset_id, playlist_id),
                )
            else:
                raise ValueError("unknown playlist action")
    return {"ok": True, "playlist": q_playlist(contract, {"id": playlist_id})}


def _playlist_groups_for_fill(contract: PlaylistContract, payload: dict) -> list[tuple[int | None, str, list[int]]]:
    raw_ids = payload.get("asset_ids")
    if isinstance(raw_ids, list) and raw_ids:
        return [(None, str(payload.get("name") or "").strip(), _ids(raw_ids))]
    with contract.read_connection() as connection:
        if payload.get("id") is not None:
            row = _playlist(connection, int(payload["id"]))
            return [(int(row["id"]), str(row["name"] or ""), _ordered_ids(connection, int(row["id"])))]
        rows = [
            dict(r) for r in connection.execute(
                "SELECT id, name FROM playlist WHERE profile_id=? ORDER BY updated_at DESC, id DESC",
                (DEFAULT_PROFILE_ID,),
            ).fetchall()
        ]
        members = _ordered_members(connection, [int(r["id"]) for r in rows])
    groups: list[tuple[int | None, str, list[int]]] = []
    for row in rows:
        pid = int(row["id"])
        pname = str(row["name"] or "")
        items = members.get(pid, [])
        if not items:
            continue
        uncovered = not any(contract.has_cover(artwork_key(aid, code)) for aid, _snap, code in items)
        non_chinese = not anime_metadata.is_clean_chinese_title(pname)
        if uncovered or non_chinese:
            groups.append((pid, pname, [aid for aid, _snap, _code in items]))
    return groups


def _load_group_context(contract: PlaylistContract, asset_ids: list[int]):
    if not asset_ids:
        return [], {}, {}
    marks = ",".join("?" * len(asset_ids))
    with contract.read_connection() as connection:
        rows = [
            dict(r) for r in connection.execute(
                f"SELECT id, name, path, code, series, catalog_title FROM asset "
                f"WHERE id IN ({marks}) AND disposal IS NULL",
                asset_ids,
            ).fetchall()
        ]
        origins: dict[int, str] = {}
        origin_tasks = connection.execute(
            "SELECT asset_id, origin, ledger_path FROM download_task "
            "WHERE origin LIKE 'anime:%' OR origin LIKE 'hentai:%' ORDER BY id DESC"
        ).fetchall()
        for r in origin_tasks:
            if r[0] is not None:
                origins.setdefault(int(r[0]), str(r[1]))
        folder_origins = [
            (str(r[2] or "").strip().rstrip("\\/").casefold(), str(r[1]))
            for r in origin_tasks
            if str(r[2] or "").strip()
        ]
        for row in rows:
            aid = int(row["id"])
            if aid in origins:
                continue
            apath = str(row.get("path") or "").strip().casefold()
            if not apath:
                continue
            for folder, origin in folder_origins:
                if apath == folder or apath.startswith(folder + "\\") or apath.startswith(folder + "/"):
                    origins[aid] = origin
                    break
        tags_map: dict[int, set[str]] = {}
        for r in connection.execute(
            f"SELECT asset_id, tag FROM asset_tag WHERE asset_id IN ({marks})",
            asset_ids,
        ).fetchall():
            tags_map.setdefault(int(r[0]), set()).add(str(r[1]))
    return rows, origins, tags_map


def _fill_group_covers(
    contract: PlaylistContract,
    group_name: str,
    asset_ids: list[int],
    *,
    mode_hint: str | None,
    roots: tuple[str, ...],
    match_cache: dict,
    image_cache: dict,
) -> tuple[int, anime_metadata.AnimeMatch | None]:
    rows, origins, tags_map = _load_group_context(contract, asset_ids)
    filled = 0
    first_match: anime_metadata.AnimeMatch | None = None
    want_rename = not anime_metadata.is_clean_chinese_title(group_name)
    for row in rows:
        aid = int(row["id"])
        has_cov = contract.has_cover(artwork_key(aid, row.get("code")))
        if has_cov and (first_match is not None or not want_rename):
            continue
        match = anime_metadata.resolve_anime_match(
            row,
            mode_hint=mode_hint,
            origin_hint=origins.get(aid),
            fallback_query=group_name,
            library_roots=roots,
            tags=tags_map.get(aid, ()),
            cache=match_cache,
        )
        if match is not None and first_match is None:
            first_match = match
        if not has_cov and match and anime_metadata.install_anime_cover(
            contract.cover_root, aid, row.get("code"), match, image_cache=image_cache,
        ):
            filled += 1
    return filled, first_match


def w_playlist_fill_covers(contract: PlaylistContract, body):
    """为指定播放列表、全部缺封面列表或自动聚合动漫系列补齐官方封面，并将非中文合辑名更新为中文。"""
    payload = body or {}
    raw_mode = str(payload.get("mode") or "").strip().lower()
    mode_hint = raw_mode if raw_mode in {"anime", "hentai"} else None
    groups = _playlist_groups_for_fill(contract, payload)
    roots = tuple(root for paths in settings_file.active().locations.values() for root in paths)
    match_cache: dict = {}
    image_cache: dict = {}
    cn_cache: dict[str, str] = {}
    filled = 0
    updated_ids: list[int] = []
    renamed: list[dict[str, object]] = []
    missing: list[str] = []

    for pid, name, asset_ids in groups:
        count, match = _fill_group_covers(
            contract,
            name,
            asset_ids,
            mode_hint=mode_hint,
            roots=roots,
            match_cache=match_cache,
            image_cache=image_cache,
        )
        did_rename = False
        if pid is not None and match is not None:
            cn_title = anime_metadata.resolve_chinese_title(match, cache=cn_cache)
            if anime_metadata.needs_chinese_rename(name, cn_title):
                with contract.write_transaction() as connection:
                    connection.execute(
                        "UPDATE playlist SET name=?, updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id=?",
                        (cn_title, pid),
                    )
                renamed.append({"id": pid, "old_name": name, "new_name": cn_title})
                did_rename = True
        if count > 0 or did_rename:
            filled += count
            if pid is not None and pid not in updated_ids:
                updated_ids.append(pid)
        elif name:
            missing.append(name)

    if filled > 0 or renamed:
        contract.cache_bust()
    return {
        "ok": True,
        "filled": filled,
        "playlists_updated": updated_ids,
        "renamed": renamed,
        "missing": missing,
    }
