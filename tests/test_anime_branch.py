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

    def test_remote_session_collects_anime_metadata_and_cover(self):
        from peach import anime_metadata, library_processing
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
        db = LedgerDatabase(self.db_path)
        session = library_processing._RemoteSession(
            self.config, None, library_processing._MissCache(self.root / "misses.json"),
            retrying=False, database=db,
        )
        self.assertTrue(session.asks(row, None, ["title", "original_title"], self.cover_root, fetch_cover=True))
        with patch.object(anime_metadata, "resolve_anime_match", return_value=match), \
             patch.object(anime_metadata, "fetch_cover_jpeg", return_value=(_sample_jpeg_bytes(), (320, 440))):
            entries, covers = session.collect(
                row, None, ["title", "original_title", "release_date", "series"],
                self.cover_root, update=lambda **_: None, issue=lambda *_, **__: None, fetch_cover=True,
            )
        self.assertEqual(entries, [])
        self.assertEqual(covers, 1)
        self.assertTrue((self.cover_root / f"ASSET-ID-{row['id']}.jpg").is_file())
        with closing(sqlite3.connect(self.db_path)) as conn:
            saved = conn.execute("SELECT catalog_title, original_title, series FROM asset WHERE id=?", (row["id"],)).fetchone()
            self.assertEqual(tuple(saved), ("葬送的芙莉莲 - 01", "葬送のフリーレン", "葬送的芙莉莲"))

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


if __name__ == "__main__":
    unittest.main()
