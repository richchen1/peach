"""动漫内容类型分支：片名与剧集解析、媒体库策略、本地入库与目录非 JAV 展示。"""
from __future__ import annotations

import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from peach import media_configuration, media_identity, media_libraries, migrations, settings_file
from peach.anime_rules import anime_keyword_sql, anime_tag_sql, matches_anime_keywords, parse_anime_filename
from peach.field_owners import SCAN_FILENAME, owner_of


class AnimeRulesTests(unittest.TestCase):
    def test_fansub_and_dash_episodes_share_series(self):
        ep1 = parse_anime_filename("[ANi] 葬送的芙莉莲 - 01 [1080P][Baha][WEB-DL][AAC AVC][CHT].mp4")
        ep5 = parse_anime_filename("[ANi] 葬送的芙莉莲 - 05 [1080P][Baha][WEB-DL][AAC AVC][CHT].mp4")
        self.assertEqual(ep1.series, "葬送的芙莉莲")
        self.assertEqual(ep5.series, "葬送的芙莉莲")
        self.assertEqual(ep1.episode, "01")
        self.assertEqual(ep5.episode, "05")
        self.assertEqual(ep1.title, "葬送的芙莉莲 - 01")

    def test_cjk_and_prefixed_episodes(self):
        cjk = parse_anime_filename("【字幕组】进击的巨人 第1集 [HEVC 10bit].mkv")
        self.assertEqual((cjk.series, cjk.episode, cjk.title), ("进击的巨人", "第01集", "进击的巨人 第01集"))
        s_ep = parse_anime_filename("Frieren.Beyond.Journeys.End.S01E03.1080p.WEB-DL.x265.mkv")
        self.assertEqual(s_ep.series, "Frieren Beyond Journeys End")
        self.assertEqual(s_ep.episode, "S01E03")
        ova = parse_anime_filename("某作品 OVA 1 [无修].mp4")
        self.assertEqual((ova.series, ova.episode), ("某作品", "OVA 01"))
        bracket = parse_anime_filename("某作品 [02][1080p].mp4")
        self.assertEqual((bracket.series, bracket.episode), ("某作品", "02"))
        trailing = parse_anime_filename("鬼灭之刃 04.mp4")
        self.assertEqual((trailing.series, trailing.episode), ("鬼灭之刃", "04"))

    def test_episode_subtitle_keeps_shared_series(self):
        info = parse_anime_filename("某动漫 - 01 - 序幕 [1080p].mkv")
        self.assertEqual(info.series, "某动漫")
        self.assertEqual(info.episode, "01")
        self.assertEqual(info.title, "某动漫 - 01 - 序幕")

    def test_pure_episode_filename_uses_subfolder_but_not_library_root(self):
        nested = parse_anime_filename(
            "01.mp4",
            path=r"D:\Anime\鬼灭之刃\01.mp4",
            library_roots=(r"D:\Anime",),
        )
        self.assertEqual((nested.series, nested.episode, nested.title), ("鬼灭之刃", "01", "鬼灭之刃 - 01"))
        at_root = parse_anime_filename(
            "01.mp4",
            path=r"D:\Anime\01.mp4",
            library_roots=(r"D:\Anime",),
        )
        self.assertEqual((at_root.series, at_root.episode), ("", "01"))

    def test_standalone_movie_does_not_treat_year_as_episode(self):
        movie = parse_anime_filename("[SubGroup] 你的名字 (2016) [BDRip 1080p].mkv")
        self.assertEqual(movie.series, "")
        self.assertIsNone(movie.episode)
        self.assertEqual(movie.title, "你的名字 (2016)")

    def test_keyword_matching_and_sql_predicate(self):
        self.assertTrue(matches_anime_keywords(r"D:\Shared\Anime\ep01.mp4", "ep01.mp4"))
        self.assertTrue(matches_anime_keywords(r"D:\Shared\里番\test.mp4", "test.mp4"))
        self.assertTrue(matches_anime_keywords(r"D:\Shared\video.mp4", "[ANi] 葬送的芙莉莲 - 01.mp4"))
        self.assertFalse(matches_anime_keywords(r"D:\Shared\JAV\ABP-001.mp4", "ABP-001.mp4"))
        self.assertTrue(matches_anime_keywords(r"D:\Shared\custom\movie.mp4", "movie.mp4", ("custom",)))
        self.assertFalse(matches_anime_keywords(r"D:\Shared\Anime\ep01.mp4", "ep01.mp4", ()))
        clause, params = anime_keyword_sql(("里番", "OVA"))
        self.assertIn("LIKE ?", clause)
        self.assertEqual(params, ["%里番%", "%里番%", "%ova%", "%ova%"])
        self.assertEqual(anime_keyword_sql(()), ("0", []))
        self.assertEqual(anime_keyword_sql((), negate=True), ("1", []))

    def test_tag_sql_predicate_respects_hidden_tags(self):
        with closing(sqlite3.connect(":memory:")) as conn:
            conn.execute("CREATE TABLE asset (id INTEGER PRIMARY KEY, path TEXT, name TEXT)")
            conn.execute("CREATE TABLE asset_tag (asset_id INTEGER, tag TEXT)")
            conn.execute(
                "CREATE TABLE asset_tag_preference "
                "(profile_id TEXT, asset_id INTEGER, normalized_tag TEXT, hidden INTEGER)"
            )
            conn.executemany("INSERT INTO asset VALUES (?,?,?)", [
                (1, r"D:\Shared\v1.mp4", "v1.mp4"),
                (2, r"D:\Shared\v2.mp4", "v2.mp4"),
                (3, r"D:\Shared\v3.mp4", "v3.mp4"),
            ])
            conn.executemany("INSERT INTO asset_tag VALUES (?,?)", [
                (1, "动漫同人"),
                (2, "里番"),
                (3, "剧情"),
            ])
            conn.execute("INSERT INTO asset_tag_preference VALUES ('default', 2, '里番', 1)")
            clause, params = anime_tag_sql(("动漫", "里番"))
            matched = [row[0] for row in conn.execute(f"SELECT a.id FROM asset a WHERE {clause} ORDER BY a.id", params)]
            self.assertEqual(matched, [1])
            self.assertEqual(anime_tag_sql(()), ("0", []))
            self.assertEqual(anime_tag_sql((), negate=True), ("1", []))


class AnimeLibraryIntegrationTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.env = {"PEACH_DATA_ROOT": str(self.root)}
        self.anime_dir = self.root / "Anime"
        self.jav_dir = self.root / "JAV"
        self.anime_dir.mkdir()
        self.jav_dir.mkdir()
        base = settings_file.load_config(environ=self.env)
        prepared = media_identity.configure_sources(
            base,
            [
                {"location": "local", "path": str(self.anime_dir), "root": str(self.anime_dir),
                 "library": "动漫", "library_content_type": "anime", "cost": "free"},
                {"location": "local", "path": str(self.jav_dir), "root": str(self.jav_dir),
                 "library": "JAV", "library_content_type": "default", "cost": "free"},
            ],
            windows=True,
        )
        settings_file.write(prepared, force=True)
        self.config = settings_file.load_config(environ=self.env)

    def test_anime_library_persists_content_type_and_auto_stages(self):
        libs = {row["name"]: row for row in media_libraries.libraries(self.config)}
        self.assertEqual(libs["动漫"]["content_type"], "anime")
        self.assertEqual(libs["动漫"]["stages"], ["probe", "metadata", "cover", "preview"])
        self.assertEqual(libs["JAV"]["content_type"], "default")
        self.assertTrue(media_libraries.is_anime_path(self.config, str(self.anime_dir / "ep01.mp4")))
        self.assertFalse(media_libraries.is_anime_path(self.config, str(self.jav_dir / "ABP-001.mp4")))
        rows = media_configuration.rows(self.config, windows=True)
        by_name = {row["library"]: row for row in rows}
        self.assertEqual(by_name["动漫"]["library_content_type"], "anime")
        self.assertEqual(by_name["JAV"]["library_content_type"], "default")

        # 显式选择 local 策略时仍可保持仅本地整理
        local_cfg = media_identity.configure_sources(
            self.config,
            [{"location": "local", "path": str(self.anime_dir), "root": str(self.anime_dir),
              "library": "动漫", "library_content_type": "anime", "library_policy": "local", "cost": "free"}],
            windows=True,
        )
        local_libs = {row["name"]: row for row in media_libraries.libraries(local_cfg)}
        self.assertEqual(local_libs["动漫"]["stages"], ["probe", "preview"])

    def test_invalid_content_type_rejected(self):
        with self.assertRaises(ValueError):
            media_identity.configure_sources(
                self.config,
                [{"location": "local", "path": str(self.anime_dir), "root": str(self.anime_dir),
                  "library": "动漫", "library_content_type": "invalid", "cost": "free"}],
                windows=True,
            )

    def test_anime_local_metadata_skips_jav_code_and_links_shared_series(self):
        from peach import library_processing, web_catalog
        db_path = self.root / "database" / "ledger.db"
        db_path.parent.mkdir(parents=True, exist_ok=True)
        migrations.upgrade(db_path, Path(__file__).resolve().parents[1] / "migrations")
        ep1_path = self.anime_dir / "[Sub] 鬼灭之刃 - 01 [1080p].mp4"
        ep2_path = self.anime_dir / "[Sub] 鬼灭之刃 - 02 [1080p].mp4"
        eva_path = self.anime_dir / "EVA-01 剧场版.mp4"
        for file_path in (ep1_path, ep2_path, eva_path):
            file_path.write_bytes(b"video")

        with closing(sqlite3.connect(db_path)) as conn, conn:
            conn.executemany(
                "INSERT INTO asset(location,path,name,medium) VALUES('local',?,?,'video')",
                [(str(p), p.name) for p in (ep1_path, ep2_path, eva_path)],
            )
            conn.row_factory = sqlite3.Row
            rows = [dict(r) for r in conn.execute("SELECT * FROM asset ORDER BY id").fetchall()]

        listing = library_processing._DirectoryIndex()
        state = {"identified": 0, "covers": 0}
        cover_root = self.root / "covers"
        cover_root.mkdir()
        poster_jobs = []
        for row in rows:
            result = library_processing._read_local_metadata(
                self.config, db_path, row, cover_root, listing, state,
                lambda **_: None, lambda *_, **__: None, poster_jobs,
            )
            self.assertIsNotNone(result)
            code, _, _, _ = result
            self.assertIsNone(code)

        with closing(sqlite3.connect(db_path)) as conn:
            conn.row_factory = sqlite3.Row
            saved = [dict(r) for r in conn.execute("SELECT * FROM asset ORDER BY id").fetchall()]
            self.assertTrue(all(r["code"] is None for r in saved))
            self.assertEqual(saved[0]["catalog_title"], "鬼灭之刃 - 01")
            self.assertEqual(saved[0]["series"], "鬼灭之刃")
            self.assertEqual(saved[1]["catalog_title"], "鬼灭之刃 - 02")
            self.assertEqual(saved[1]["series"], "鬼灭之刃")
            self.assertEqual(owner_of(saved[0]["field_owners"], "series"), SCAN_FILENAME)
            # EVA-01 不得被误认成 JAV 番号，也不应把连字号拆成集数
            self.assertIsNone(saved[2]["code"])
            self.assertEqual(saved[2]["catalog_title"], "EVA-01 剧场版")
            self.assertIsNone(saved[2]["series"])
            entities = [tuple(r) for r in conn.execute(
                "SELECT e.canonical_name, COUNT(ae.asset_id) FROM entity e "
                "JOIN asset_entity ae ON ae.entity_id=e.id WHERE e.kind='series' GROUP BY e.id"
            ).fetchall()]
            self.assertEqual(entities, [("鬼灭之刃", 2)])

        with patch.object(settings_file, "active", return_value=self.config):
            row_dict = {"path": str(eva_path), "name": eva_path.name, "code": "EVA-01", "studio": "GAINAX"}
            web_catalog.attach_jav_display_fields(row_dict)
            self.assertFalse(row_dict["is_jav"])
            self.assertEqual(row_dict["content_type"], "anime")


def _sample_jpeg_bytes(color: tuple[int, int, int] = (200, 120, 80)) -> bytes:
    from io import BytesIO
    from PIL import Image

    buf = BytesIO()
    Image.new("RGB", (320, 440), color).save(buf, "JPEG")
    return buf.getvalue()


class AnimeAutoCompleteAndPlaylistCoversTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.env = {"PEACH_DATA_ROOT": str(self.root)}
        self.anime_dir = self.root / "Anime"
        self.anime_dir.mkdir()
        base = settings_file.load_config(environ=self.env)
        prepared = media_identity.configure_sources(
            base,
            [{"location": "local", "path": str(self.anime_dir), "root": str(self.anime_dir),
              "library": "动漫", "library_content_type": "anime", "cost": "free"}],
            windows=True,
        )
        settings_file.write(prepared, force=True)
        self.config = settings_file.load_config(environ=self.env)
        self.db_path = self.root / "database" / "ledger.db"
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        migrations.upgrade(self.db_path, Path(__file__).resolve().parents[1] / "migrations")
        self.cover_root = self.root / "covers"
        self.cover_root.mkdir()
        from peach.web_state import WebContract

        self.contract = WebContract(self.db_path, cover_root=self.cover_root)

    def test_resolve_anime_match_and_apply_respects_user_manual(self):
        from peach import anime_metadata, cover_artwork
        from peach.field_owners import USER_MANUAL, auto_owner, write_owned_fields

        match = anime_metadata.AnimeMatch(
            mode="anime",
            provider="bangumi",
            subject_id=428735,
            title="葬送的芙莉莲",
            original_title="葬送のフリーレン",
            air_date="2023-09-29",
            cover_url="https://lain.bgm.tv/pic/cover/l/12/34/428735.jpg",
            tags=("奇幻", "冒险"),
            url="https://bgm.tv/subject/428735",
            tier="exact",
            confidence=1.0,
        )
        with patch.object(
            anime_metadata,
            "search_bangumi_subjects",
            return_value={
                "source": "bangumi",
                "mode": "anime",
                "items": [{
                    "id": 428735,
                    "title": "葬送的芙莉莲",
                    "original_title": "葬送のフリーレン",
                    "alt_titles": ["葬送的芙莉莲", "葬送のフリーレン"],
                    "air_date": "2023-09-29",
                    "cover_url": match.cover_url,
                    "tags": ["奇幻", "冒险"],
                    "url": match.url,
                }],
            },
        ):
            found = anime_metadata.resolve_anime_match(
                {"name": "[ANi] 葬送的芙莉莲 - 01 [1080P].mp4", "path": str(self.anime_dir / "[ANi] 葬送的芙莉莲 - 01 [1080P].mp4")},
            )
        self.assertIsNotNone(found)
        self.assertEqual(found.subject_id, 428735)
        self.assertEqual(found.tier, "exact")

        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            conn.execute(
                "INSERT INTO asset(location,path,name,medium) VALUES('local',?,?,'video')",
                (str(self.anime_dir / "[ANi] 葬送的芙莉莲 - 01 [1080P].mp4"), "[ANi] 葬送的芙莉莲 - 01 [1080P].mp4"),
            )
            aid = int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
            write_owned_fields(conn, [aid], {"catalog_title": "我的自定义标题"}, USER_MANUAL)
            conn.row_factory = sqlite3.Row
            row = dict(conn.execute("SELECT * FROM asset WHERE id=?", (aid,)).fetchone())
            written = anime_metadata.apply_anime_metadata(conn, aid, row, found)
            self.assertNotIn("catalog_title", written)
            self.assertIn("original_title", written)
            self.assertIn("release_date", written)
            self.assertIn("series", written)
            saved = dict(conn.execute("SELECT * FROM asset WHERE id=?", (aid,)).fetchone())
            self.assertEqual(saved["catalog_title"], "我的自定义标题")
            self.assertEqual(saved["original_title"], "葬送のフリーレン")
            self.assertEqual(saved["release_date"], "2023-09-29")
            self.assertEqual(owner_of(saved["field_owners"], "original_title"), auto_owner("bangumi"))

        jpeg = _sample_jpeg_bytes()
        with patch.object(anime_metadata, "fetch_cover_jpeg", return_value=(jpeg, (320, 440))):
            ok = anime_metadata.install_anime_cover(self.cover_root, aid, None, found)
        self.assertTrue(ok)
        target = self.cover_root / f"ASSET-ID-{aid}.jpg"
        self.assertTrue(target.is_file())
        # 用户手动封面不可被自动覆盖
        cover_artwork.install_cover(
            target, "", jpeg, (320, 440),
            evidence={"source": cover_artwork.USER_COVER_SOURCE},
        )
        with patch.object(anime_metadata, "fetch_cover_jpeg", return_value=(jpeg, (320, 440))):
            self.assertFalse(anime_metadata.install_anime_cover(self.cover_root, aid, None, found, overwrite=True))

    def test_remote_session_skips_anime_external_collection(self):
        from peach import library_processing
        from peach.repository import LedgerDatabase

        ep = self.anime_dir / "[Sub] 葬送的芙莉莲 - 01.mp4"
        ep.write_bytes(b"video")
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            conn.execute(
                "INSERT INTO asset(location,path,name,medium) VALUES('local',?,?,'video')",
                (str(ep), ep.name),
            )
            conn.row_factory = sqlite3.Row
            row = dict(conn.execute("SELECT * FROM asset").fetchone())

        db = LedgerDatabase(self.db_path)
        session = library_processing._RemoteSession(
            self.config, None, library_processing._MissCache(self.root / "misses.json"),
            retrying=False, database=db,
        )
        self.assertFalse(session.asks(row, None, ["title", "original_title"], self.cover_root, fetch_cover=True))
        entries, covers = session.collect(
            row, None, ["title", "original_title", "release_date", "series"],
            self.cover_root, update=lambda **_: None, issue=lambda *_, **__: None, fetch_cover=True,
        )
        self.assertEqual((entries, covers), ([], 0))

    def test_web_anime_auto_complete_and_playlist_fill_covers(self):
        from peach import anime_metadata, web_anime_complete, web_playlists

        ep1 = self.anime_dir / "[ANi] 某里番 - 01.mp4"
        ep2 = self.anime_dir / "[ANi] 某里番 - 02.mp4"
        ep1.write_bytes(b"v1")
        ep2.write_bytes(b"v2")
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            conn.executemany(
                "INSERT INTO asset(location,path,name,medium) VALUES('local',?,?,'video')",
                [(str(ep1), ep1.name), (str(ep2), ep2.name)],
            )
            ids = [int(r[0]) for r in conn.execute("SELECT id FROM asset ORDER BY id").fetchall()]
            conn.execute("INSERT INTO asset_tag(asset_id,tag,confidence,source) VALUES(?,'里番',1.0,'test')", (ids[0],))
            conn.execute(
                "INSERT INTO playlist(profile_id,name,source_kind,current_asset_id,created_at,updated_at) "
                "VALUES(?,'某里番合集','manual',?,'2026-12-20T00:00:00Z','2026-12-20T00:00:00Z')",
                (web_playlists.DEFAULT_PROFILE_ID, ids[0]),
            )
            pid = int(conn.execute("SELECT last_insert_rowid()").fetchone()[0])
            conn.executemany(
                "INSERT INTO playlist_item(playlist_id,asset_id,position,added_at) VALUES(?,?,?,'2026-12-20T00:00:00Z')",
                [(pid, ids[0], 0), (pid, ids[1], 1)],
            )

        match = anime_metadata.AnimeMatch(
            mode="hentai",
            provider="anilist",
            subject_id=99001,
            title="某里番",
            original_title="ある裏番",
            air_date="2024-05-01",
            cover_url="https://s4.anilist.co/file/anilistcdn/media/anime/cover/large/99001.jpg",
            tags=("OVA", "Hentai"),
            url="https://anilist.co/anime/99001",
            tier="exact",
            confidence=1.0,
        )
        with patch.object(settings_file, "active", return_value=self.config), \
             patch.object(anime_metadata, "resolve_anime_match", return_value=match), \
             patch.object(anime_metadata, "fetch_cover_jpeg", return_value=(_sample_jpeg_bytes(), (320, 440))):
            preview = web_anime_complete.w_anime_auto_complete(self.contract, {"apply": False, "mode": "hentai"})
            self.assertTrue(preview["ok"])
            self.assertFalse(preview["apply"])
            self.assertEqual(preview["count"], 2)
            self.assertEqual(preview["applied_covers"], 0)

            before_lists = web_playlists.q_playlists(self.contract)["items"]
            self.assertFalse(before_lists[0]["has_cover"])
            self.assertEqual(before_lists[0]["cover_url"], "")

            filled = web_playlists.w_playlist_fill_covers(self.contract, {"mode": "hentai"})
            self.assertTrue(filled["ok"])
            self.assertEqual(filled["filled"], 2)
            self.assertEqual(filled["playlists_updated"], [pid])

        after_lists = web_playlists.q_playlists(self.contract)["items"]
        self.assertTrue(after_lists[0]["has_cover"])
        self.assertIn(f"/cover?code=ASSET-ID-{ids[0]}&thumb=2", after_lists[0]["cover_url"])
        self.assertTrue(any(f"/cover?code=ASSET-ID-{ids[0]}&thumb=2" in u for u in after_lists[0]["preview_urls"]))

    def test_async_anime_auto_complete_reports_progress(self):
        import time
        from peach import anime_metadata, web_anime_complete

        ep = self.anime_dir / "[ANi] 葬送的芙莉莲 - 01.mp4"
        ep.write_bytes(b"v1")
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            conn.execute(
                "INSERT INTO asset(location,path,name,medium) VALUES('local',?,?,'video')",
                (str(ep), ep.name),
            )
        match = anime_metadata.AnimeMatch(
            mode="anime",
            provider="bangumi",
            subject_id=428735,
            title="葬送的芙莉莲",
            original_title="葬送のフリーレン",
            air_date="2023-09-29",
            cover_url="https://lain.bgm.tv/pic/cover/l/12/34/428735.jpg",
            tags=("奇幻",),
            url="https://bgm.tv/subject/428735",
            tier="exact",
            confidence=1.0,
        )
        with patch.object(settings_file, "active", return_value=self.config), \
             patch.object(anime_metadata, "resolve_anime_match", return_value=match):
            started = web_anime_complete.w_anime_auto_complete(
                self.contract, {"async": True, "apply": False, "mode": "anime"},
            )
            self.assertTrue(started["ok"])
            self.assertTrue(started["started"])
            deadline = time.monotonic() + 5.0
            snap = web_anime_complete.q_anime_auto_complete(self.contract)
            while snap["status"] == "running" and time.monotonic() < deadline:
                time.sleep(0.05)
                snap = web_anime_complete.q_anime_auto_complete(self.contract)
        self.assertEqual(snap["status"], "complete")
        self.assertEqual(snap["matched"], 1)
        self.assertEqual(snap["total"], 1)
        self.assertEqual(snap["checked"], 1)

    def test_playlist_fill_covers_renames_non_chinese_playlist_to_chinese(self):
        from peach import anime_metadata, web_playlists

        ep = self.anime_dir / "Puella Magi Madoka Magica - 01.mp4"
        ep.write_bytes(b"v1")
        with closing(sqlite3.connect(self.db_path)) as conn, conn:
            cur = conn.execute(
                "INSERT INTO asset(location,path,name,medium) VALUES('local',?,?,'video')",
                (str(ep), ep.name),
            )
            aid = int(cur.lastrowid)
            cur = conn.execute(
                "INSERT INTO playlist(profile_id,name,source_kind,current_asset_id,created_at,updated_at) "
                "VALUES(?,'Puella Magi Madoka Magica Beginnings & Eternal TV Edition','manual',?,'2026-12-20T00:00:00Z','2026-12-20T00:00:00Z')",
                (web_playlists.DEFAULT_PROFILE_ID, aid),
            )
            pid = int(cur.lastrowid)
            conn.execute(
                "INSERT INTO playlist_item(playlist_id,asset_id,position,added_at) VALUES(?,?,0,'2026-12-20T00:00:00Z')",
                (pid, aid),
            )

        match = anime_metadata.AnimeMatch(
            mode="anime",
            provider="bangumi",
            subject_id=9717,
            title="魔法少女小圆",
            title_cn="魔法少女小圆",
            original_title="魔法少女まどか☆マギカ",
            air_date="2011-01-06",
            cover_url="https://lain.bgm.tv/pic/cover/l/cb/57/9717_sAVag.jpg",
            tags=("奇幻",),
            url="https://bgm.tv/subject/9717",
            tier="exact",
            confidence=1.0,
        )
        with patch.object(settings_file, "active", return_value=self.config), \
             patch.object(anime_metadata, "resolve_anime_match", return_value=match), \
             patch.object(anime_metadata, "fetch_cover_jpeg", return_value=(_sample_jpeg_bytes(), (320, 440))):
            res = web_playlists.w_playlist_fill_covers(self.contract, {"id": pid, "mode": "anime"})
        self.assertTrue(res["ok"])
        self.assertEqual(res["filled"], 1)
        self.assertEqual(len(res["renamed"]), 1)
        self.assertEqual(res["renamed"][0]["new_name"], "魔法少女小圆")
        playlists = web_playlists.q_playlists(self.contract)["items"]
        self.assertEqual(playlists[0]["name"], "魔法少女小圆")


class AnimeTorznabIndexerTests(unittest.TestCase):
    def test_indexer_mode_matching(self):
        from peach import web_anime

        jackett_all = {"key": "jackett_all", "name": "Jackett (All)"}
        self.assertTrue(web_anime._indexer_matches_mode(jackett_all, "anime", True))
        self.assertTrue(web_anime._indexer_matches_mode(jackett_all, "hentai", True))

        for adult in (
            {"key": "0magnet", "name": "0Magnet"},
            {"key": "u3c3", "name": "U3C3"},
            {"key": "sukebei", "name": "sukebei.nyaa.si"},
        ):
            self.assertFalse(web_anime._indexer_matches_mode(adult, "anime", True))
            self.assertTrue(web_anime._indexer_matches_mode(adult, "hentai", True))

        for sfw in (
            {"key": "anibt", "name": "Anibt"},
            {"key": "mikan", "name": "Mikan"},
            {"key": "acgrip", "name": "ACG.RIP"},
            {"key": "nyaasi", "name": "Nyaa.si"},
        ):
            self.assertTrue(web_anime._indexer_matches_mode(sfw, "anime", True))
            self.assertFalse(web_anime._indexer_matches_mode(sfw, "hentai", True))

        dmhy = {"key": "dmhy", "name": "dmhy"}
        self.assertTrue(web_anime._indexer_matches_mode(dmhy, "anime", True))
        self.assertTrue(web_anime._indexer_matches_mode(dmhy, "hentai", True))

        tpb = {"key": "thepiratebay", "name": "The Pirate Bay"}
        self.assertFalse(web_anime._indexer_matches_mode(tpb, "anime", True))
        self.assertFalse(web_anime._indexer_matches_mode(tpb, "hentai", True))
        self.assertTrue(web_anime._indexer_matches_mode(tpb, "anime", False))
        self.assertTrue(web_anime._indexer_matches_mode(tpb, "hentai", False))

    def test_torznab_entry_strips_proxy_url_and_resolves_proxy_only_entries(self):
        from types import SimpleNamespace
        from peach import resource_search, web_anime

        row = {
            "key": "jackett_all",
            "name": "Jackett (All)",
            "url": "http://127.0.0.1:9117/api/v2.0/indexers/all/results/torznab/",
            "api_key": "secret-key",
        }
        u3c3_entry = SimpleNamespace(
            title="U3C3 Test",
            magnet_url="magnet:?xt=urn:btih:0123456789abcdef0123456789abcdef01234567",
            link="http://127.0.0.1:9117/dl/u3c3/?jackett_apikey=secret-key&path=abc",
            infohash="0123456789abcdef0123456789abcdef01234567",
            size=1024,
            seeders=2,
            pub_date="",
        )
        item = web_anime._torznab_entry_to_item(row, "Jackett (All)", u3c3_entry)
        self.assertIsNotNone(item)
        self.assertEqual(item["torrent_url"], "")
        self.assertTrue(item["magnet"].startswith("magnet:?xt=urn:btih:0123456789abcdef"))

        proxy_entries = [
            SimpleNamespace(
                title=f"0Magnet-{i}",
                magnet_url="",
                link=f"http://127.0.0.1:9117/dl/0magnet/?jackett_apikey=secret-key&path={i}",
                infohash="",
                size=2048,
                seeders=1,
                pub_date="",
            )
            for i in range(resource_search.MAX_TORRENTS + 2)
        ]
        # Fail resolution on index 1, succeed on others up to MAX_TORRENTS.
        hashes = iter([
            "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            None,
            "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
            "cccccccccccccccccccccccccccccccccccccccc",
            "dddddddddddddddddddddddddddddddddddddddd",
            "eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee",
        ])

        class _DummyClient:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def get(self, *_args, **_kwargs):
                return SimpleNamespace(content=b"<rss/>", raise_for_status=lambda: None)

        with patch.object(web_anime.peach_proxy, "http_client", return_value=_DummyClient()), \
             patch.object(resource_search, "_torrent_hash", side_effect=lambda *_args, **_kwargs: next(hashes)):
            items, warn = web_anime._query_torznab_indexer(
                row, "鬼父", "hentai", lambda _content: proxy_entries,
            )

        self.assertEqual(warn, "")
        self.assertEqual(len(items), resource_search.MAX_TORRENTS - 1)
        self.assertTrue(all(it["torrent_url"] == "" for it in items))
        self.assertTrue(all(it["magnet"].startswith("magnet:?xt=urn:btih:") for it in items))

        # When magnet_url/infohash already exist, _torrent_hash must not be called.
        with patch.object(web_anime.peach_proxy, "http_client", return_value=_DummyClient()), \
             patch.object(resource_search, "_torrent_hash", side_effect=AssertionError("should not fetch")):
            fast_items, fast_warn = web_anime._query_torznab_indexer(
                row, "鬼父", "hentai", lambda _content: [u3c3_entry],
            )
        self.assertEqual(fast_warn, "")
        self.assertEqual(len(fast_items), 1)
        self.assertEqual(fast_items[0]["torrent_url"], "")


class _FakeContract:
    def __init__(self, db_path: Path, poster_root: Path):
        self.db_path = db_path
        self.poster_root = poster_root
        self.bust_count = 0

    def read_connection(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.create_function("peach_is_local_extra", 2, lambda name, path: 0, deterministic=True)
        return closing(conn)

    def write_transaction(self):
        class _Tx:
            def __init__(self, path):
                self._path = path
                self._conn = None

            def __enter__(self):
                self._conn = sqlite3.connect(self._path)
                self._conn.row_factory = sqlite3.Row
                return self._conn

            def __exit__(self, exc_type, exc, tb):
                try:
                    if exc_type is None:
                        self._conn.commit()
                    else:
                        self._conn.rollback()
                finally:
                    self._conn.close()

        return _Tx(self.db_path)

    def cache_bust(self):
        self.bust_count += 1


class AnimeAutoClassifyCoverTests(unittest.TestCase):
    def setUp(self):
        import io
        from PIL import Image

        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.db_path = self.root / "database" / "ledger.db"
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        migrations.upgrade(self.db_path, Path(__file__).resolve().parents[1] / "migrations")
        self.poster_root = self.root / "generated" / "posters"
        self.poster_root.mkdir(parents=True, exist_ok=True)
        self.contract = _FakeContract(self.db_path, self.poster_root)

        buf = io.BytesIO()
        Image.new("RGB", (60, 80), color=(200, 120, 90)).save(buf, format="JPEG")
        self.sample_jpeg = buf.getvalue()

    def _insert_asset(self, path: str, name: str) -> int:
        with self.contract.write_transaction() as conn:
            cur = conn.execute(
                "INSERT INTO asset(location,path,name,medium) VALUES('local',?,?,'video')",
                (path, name),
            )
            return int(cur.lastrowid)

    def test_preview_plans_covers_without_writing_and_apply_installs_them(self):
        from peach import web_anime_classify

        origin_id = self._insert_asset(r"D:\Anime\TestOrigin.mp4", "TestOrigin.mp4")
        online_id = self._insert_asset(r"D:\Anime\[ANi] 葬送的芙莉莲 - 01.mp4", "[ANi] 葬送的芙莉莲 - 01.mp4")
        with self.contract.write_transaction() as conn:
            conn.execute(
                "INSERT INTO download_task(provider,source_uri,info_hash,target,state,origin,title,asset_id,updated_at) "
                "VALUES('aria2','magnet:?xt=urn:btih:deadbeef01','deadbeef01','/dl','ingested','hentai:42','OriginHentai',?,'2026-01-01')",
                (origin_id,),
            )

        def fake_anilist(query, **kwargs):
            return {"items": []}

        def fake_bangumi(query, **kwargs):
            if "芙莉莲" in query:
                return {"items": [{"id": 400602, "title": "葬送的芙莉莲", "original_title": "葬送のフリーレン", "cover_url": "https://img.example/frieren.jpg"}]}
            return {"items": []}

        with (
            patch.object(web_anime_classify, "_search_anilist_hentai", side_effect=fake_anilist),
            patch.object(web_anime_classify, "_search_subjects", side_effect=fake_bangumi),
            patch.object(web_anime_classify, "fetch_subject_cover_url", return_value="https://img.example/origin.jpg"),
            patch.object(web_anime_classify, "_download_cover_jpeg", return_value=(self.sample_jpeg, (60, 80))) as dl,
        ):
            preview = web_anime_classify.w_anime_auto_classify(self.contract, {"apply": False, "limit": 50})
            self.assertEqual(preview["count"], 2)
            self.assertEqual(preview["applied"], 0)
            self.assertEqual(preview["covers_planned"], 2)
            self.assertEqual(preview["covers_applied"], 0)
            dl.assert_not_called()
            self.assertFalse((self.poster_root / f"{origin_id}_4.jpg").exists())
            self.assertFalse((self.poster_root / f"{online_id}_4.jpg").exists())

            applied = web_anime_classify.w_anime_auto_classify(self.contract, {"apply": True, "limit": 50})
            self.assertEqual(applied["applied"], 2)
            self.assertEqual(applied["covers_applied"], 2)
            self.assertEqual(applied["cover_errors"], 0)
            self.assertTrue((self.poster_root / f"{origin_id}_4.jpg").is_file())
            self.assertTrue((self.poster_root / f"{online_id}_4.jpg").is_file())
            self.assertTrue((self.poster_root / f"{origin_id}_4.scraping.json").is_file())
            self.assertEqual(dl.call_count, 2)

            # 再次运行时已有标签与封面，应全部跳过
            rerun = web_anime_classify.w_anime_auto_classify(self.contract, {"apply": True, "limit": 50})
            self.assertEqual(rerun["count"], 0)
            self.assertEqual(rerun["applied"], 0)
            self.assertEqual(rerun["covers_applied"], 0)
            self.assertEqual(dl.call_count, 2)

    def test_already_tagged_asset_missing_cover_gets_completed_and_failure_isolated(self):
        from peach import web_anime_classify
        from peach.anime_words import TAG_ANIME

        tagged_id = self._insert_asset(r"D:\Anime\[ANi] 葬送的芙莉莲 - 02.mp4", "[ANi] 葬送的芙莉莲 - 02.mp4")
        fail_id = self._insert_asset(r"D:\Anime\BadCover.mp4", "BadCover.mp4")
        with self.contract.write_transaction() as conn:
            conn.execute(
                "INSERT INTO asset_tag(asset_id,tag,confidence,source) VALUES(?, ?, 1.0, 'anime_auto_online')",
                (tagged_id, TAG_ANIME),
            )

        def fake_bangumi(query, **kwargs):
            if "芙莉莲" in query:
                return {"items": [{"id": 400602, "title": "葬送的芙莉莲", "cover_url": "https://img.example/frieren.jpg"}]}
            if "BadCover" in query:
                return {"items": [{"id": 999, "title": "BadCover", "cover_url": "https://img.example/bad.jpg"}]}
            return {"items": []}

        def fake_dl(url):
            if "bad.jpg" in url:
                raise RuntimeError("network error")
            return self.sample_jpeg, (60, 80)

        with (
            patch.object(web_anime_classify, "_search_anilist_hentai", return_value={"items": []}),
            patch.object(web_anime_classify, "_search_subjects", side_effect=fake_bangumi),
            patch.object(web_anime_classify, "_download_cover_jpeg", side_effect=fake_dl),
        ):
            res = web_anime_classify.w_anime_auto_classify(self.contract, {"apply": True, "limit": 50})
            self.assertEqual(res["count"], 2)
            self.assertEqual(res["applied"], 1)  # 仅 fail_id 新增标签，tagged_id 已有标签
            self.assertEqual(res["covers_applied"], 1)
            self.assertEqual(res["cover_errors"], 1)
            self.assertTrue((self.poster_root / f"{tagged_id}_4.jpg").is_file())
            self.assertFalse((self.poster_root / f"{fail_id}_4.jpg").exists())

    def test_download_postprocess_origin_cover_completion(self):
        from types import SimpleNamespace
        from peach import download_postprocess, web_anime_classify

        previous = download_postprocess._anime_cover_completer
        download_postprocess.register_anime_cover_completer(web_anime_classify.complete_cover_for_origin)
        self.addCleanup(download_postprocess.register_anime_cover_completer, previous)

        asset_id = self._insert_asset(r"D:\Anime\PostprocessHit.mp4", "PostprocessHit.mp4")
        non_anime_task = SimpleNamespace(origin="jav:ABP-001", title="ABP-001")
        hentai_task = SimpleNamespace(origin="hentai:77", title="OriginHentai")

        with (
            patch.object(web_anime_classify, "fetch_subject_cover_url", return_value="https://img.example/h77.jpg"),
            patch.object(web_anime_classify, "_download_cover_jpeg", return_value=(self.sample_jpeg, (60, 80))) as dl,
        ):
            self.assertFalse(download_postprocess._complete_anime_cover(self.contract, non_anime_task, asset_id))
            dl.assert_not_called()
            self.assertTrue(download_postprocess._complete_anime_cover(self.contract, hentai_task, asset_id))
            self.assertTrue((self.poster_root / f"{asset_id}_4.jpg").is_file())
            self.assertTrue((self.poster_root / f"{asset_id}_4.scraping.json").is_file())
            self.assertEqual(dl.call_count, 1)
            # 封面已存在时不重复下载
            self.assertFalse(download_postprocess._complete_anime_cover(self.contract, hentai_task, asset_id))
            self.assertEqual(dl.call_count, 1)


class AnimeCatalogDatabaseTests(unittest.TestCase):
    def setUp(self):
        from peach import web_anime

        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.config = settings_file.load_config(environ={"PEACH_DATA_ROOT": str(self.root)})
        web_anime._CACHE.clear()
        self.addCleanup(web_anime._CACHE.clear)

    def test_search_jikan_clamps_limit_and_normalizes_anime_and_hentai(self):
        from peach import web_anime

        sample_response = {
            "pagination": {"items": {"total": 42}},
            "data": [
                {
                    "mal_id": 52991,
                    "title": "Sousou no Frieren",
                    "title_japanese": "葬送のフリーレン",
                    "title_english": "Frieren: Beyond Journey's End",
                    "aired": {"from": "2023-09-29T00:00:00+00:00"},
                    "score": 9.31,
                    "scored_by": 500000,
                    "rank": 1,
                    "episodes": 28,
                    "type": "TV",
                    "genres": [{"name": "Adventure"}, {"name": "Drama"}],
                    "images": {"jpg": {"large_image_url": "https://cdn.example/frieren.jpg"}},
                    "synopsis": "Journey",
                    "url": "https://myanimelist.net/anime/52991",
                }
            ],
        }

        with (
            patch.object(settings_file, "active", return_value=self.config),
            patch.object(web_anime, "_fetch_json", return_value=sample_response) as fetch,
        ):
            anime_res = web_anime._search_jikan("Frieren", sort="heat", limit=50, page=1, mode="anime")
            self.assertEqual(anime_res["source"], "jikan")
            self.assertEqual(anime_res["total"], 42)
            self.assertEqual(anime_res["items"][0]["id"], 52991)
            self.assertEqual(anime_res["items"][0]["title"], "葬送のフリーレン")
            self.assertEqual(anime_res["items"][0]["score"], 9.3)
            self.assertNotIn("hanime1_url", anime_res["items"][0])
            _, anime_kwargs = fetch.call_args
            self.assertEqual(anime_kwargs["params"]["limit"], 25)
            self.assertEqual(anime_kwargs["params"]["sfw"], "true")

            hentai_res = web_anime._search_jikan("Test", sort="date", limit=10, page=1, mode="hentai", release="upcoming")
            self.assertEqual(hentai_res["items"][0]["hanime1_url"], "https://hanime1.me/search?query=%E8%91%AC%E9%80%81%E3%81%AE%E3%83%95%E3%83%AA%E3%83%BC%E3%83%AC%E3%83%B3")
            _, hentai_kwargs = fetch.call_args
            self.assertEqual(hentai_kwargs["params"]["genres"], "12")
            self.assertEqual(hentai_kwargs["params"]["status"], "upcoming")

    def test_discover_and_online_aggregation_dedups_and_isolates_partial_error(self):
        from peach import web_anime

        bgm_payload = {
            "source": "bangumi",
            "mode": "anime",
            "sort": "heat",
            "total": 100,
            "items": [
                {"id": 400602, "source": "bangumi", "title": "葬送的芙莉莲", "original_title": "葬送のフリーレン", "score": 8.8, "air_date": "2023-09-29"},
                {"id": 1001, "source": "bangumi", "title": "独有作品A", "original_title": "Unique A", "score": 7.5, "air_date": "2024-01-01"},
            ],
        }
        jikan_payload = {
            "source": "jikan",
            "mode": "anime",
            "sort": "heat",
            "total": 80,
            "items": [
                {"id": 52991, "source": "jikan", "title": "葬送のフリーレン", "original_title": "Sousou no Frieren", "score": 9.3, "air_date": "2023-09-29"},
                {"id": 52992, "source": "jikan", "title": "独有作品B", "original_title": "Unique B", "score": 8.2, "air_date": "2024-04-01"},
            ],
        }

        with (
            patch.object(web_anime, "_search_subjects", return_value=bgm_payload),
            patch.object(web_anime, "_search_jikan", return_value=jikan_payload),
        ):
            merged = web_anime.q_anime_discover(None, {"mode": "anime", "source": "all", "sort": "heat", "limit": "25"})
            self.assertEqual(merged["source"], "all")
            self.assertEqual(merged["sources"], ["bangumi", "jikan"])
            self.assertEqual(merged["total"], 180)
            titles = [item["title"] for item in merged["items"]]
            self.assertEqual(len(titles), 3)
            self.assertIn("葬送的芙莉莲", titles)
            self.assertIn("独有作品A", titles)
            self.assertIn("独有作品B", titles)

        # 单源失败时保留另一源结果并附带 warnings，不报错中断
        with (
            patch.object(web_anime, "_search_anilist_hentai", return_value={"source": "anilist", "mode": "hentai", "total": 0, "items": [], "error": "anilist down"}),
            patch.object(web_anime, "_search_jikan", return_value=jikan_payload),
        ):
            online = web_anime.q_anime_online(None, {"mode": "hentai", "source": "all", "page": "1", "limit": "20"})
            self.assertEqual(online["source"], "all")
            self.assertNotIn("error", online)
            self.assertEqual(online["warnings"], ["anilist down"])
            self.assertEqual(len(online["items"]), 2)

    def test_wants_cross_source_isolation_and_jikan_origin_cover(self):
        from peach import web_anime, web_anime_classify

        with patch.object(settings_file, "active", return_value=self.config):
            web_anime.w_anime_wants(None, {"mode": "anime", "action": "add", "id": 100, "source": "bangumi", "title": "BGM 100"})
            web_anime.w_anime_wants(None, {"mode": "anime", "action": "add", "id": 100, "source": "jikan", "title": "MAL 100"})
            wants = web_anime.q_anime_wants(None, {"mode": "anime"})
            self.assertEqual(wants["total"], 2)

            # 仅移除 jikan 的 id=100，不影响 bangumi 的 id=100
            web_anime.w_anime_wants(None, {"mode": "anime", "action": "remove", "id": 100, "source": "jikan"})
            wants_after = web_anime.q_anime_wants(None, {"mode": "anime"})
            self.assertEqual(wants_after["total"], 1)
            self.assertEqual(wants_after["items"][0]["source"], "bangumi")

        with patch.object(web_anime, "_fetch_json", return_value={"data": {"images": {"jpg": {"large_image_url": "https://cdn.example/mal.jpg"}}}}):
            url = web_anime.fetch_subject_cover_url("anime", 52991, source="jikan")
            self.assertEqual(url, "https://cdn.example/mal.jpg")

        self.assertEqual(web_anime_classify._parse_origin_detail("anime:jikan:52991"), ("anime", 52991, "jikan"))
        self.assertEqual(web_anime_classify._parse_origin_detail("hentai:jikan:1234"), ("hentai", 1234, "jikan"))
        self.assertEqual(web_anime_classify._parse_origin_detail("anime:400602"), ("anime", 400602, "bangumi"))
        self.assertEqual(web_anime_classify._parse_origin_detail("hentai:42"), ("hentai", 42, "anilist"))


if __name__ == "__main__":
    unittest.main()
