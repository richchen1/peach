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

    def test_anime_library_persists_content_type_and_forces_local_stages(self):
        libs = {row["name"]: row for row in media_libraries.libraries(self.config)}
        self.assertEqual(libs["动漫"]["content_type"], "anime")
        self.assertEqual(libs["动漫"]["stages"], ["probe", "preview"])
        self.assertEqual(libs["JAV"]["content_type"], "default")
        self.assertTrue(media_libraries.is_anime_path(self.config, str(self.anime_dir / "ep01.mp4")))
        self.assertFalse(media_libraries.is_anime_path(self.config, str(self.jav_dir / "ABP-001.mp4")))
        rows = media_configuration.rows(self.config, windows=True)
        by_name = {row["library"]: row for row in rows}
        self.assertEqual(by_name["动漫"]["library_content_type"], "anime")
        self.assertEqual(by_name["JAV"]["library_content_type"], "default")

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


if __name__ == "__main__":
    unittest.main()
