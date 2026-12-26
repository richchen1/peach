"""动漫/里番自动入库、双语标题、多正片保护、花絮隔离与一键整理测试。"""
from __future__ import annotations

import sqlite3
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from peach import (
    anime_lookup,
    download_postprocess as post,
    junk,
    library_processing,
    media_identity,
    settings_file,
    web_anime,
    web_anime_classify,
)
from peach.downloads import DownloadStore, DownloadTask, INGESTED, POSTPROCESS_PENDING
from peach.field_owners import SCAN_FILENAME, USER_MANUAL, write_owned_fields
from peach.repository import LedgerDatabase
from support.ledger import fresh_ledger


class WebAnimeBilingualTests(unittest.TestCase):
    def setUp(self):
        with web_anime.CACHE_LOCK:
            web_anime._CACHE.clear()

    def test_lookup_bangumi_cn_title_exact_match_and_cache(self):
        payload = {
            "source": "bangumi",
            "mode": "anime",
            "sort": "match",
            "total": 2,
            "items": [
                {"id": 1, "title": "其他", "original_title": "別の作品"},
                {"id": 2, "title": "葬送的芙莉莲", "original_title": "葬送のフリーレン"},
            ],
        }
        with patch.object(anime_lookup, "search_subjects_raw", return_value=payload) as mocked:
            self.assertEqual(web_anime.lookup_bangumi_cn_title("葬送のフリーレン"), "葬送的芙莉莲")
            self.assertEqual(web_anime.lookup_bangumi_cn_title("葬送のフリーレン"), "葬送的芙莉莲")
            self.assertEqual(mocked.call_count, 1)

    def test_lookup_bangumi_cn_title_handles_network_error_and_missing_cn(self):
        with patch.object(anime_lookup, "search_subjects_raw", side_effect=RuntimeError("network down")):
            self.assertEqual(web_anime.lookup_bangumi_cn_title("葬送のフリーレン"), "")
        no_cn = {
            "source": "bangumi",
            "mode": "anime",
            "sort": "match",
            "total": 1,
            "items": [{"id": 3, "title": "オリジナル", "original_title": "オリジナル"}],
        }
        with patch.object(anime_lookup, "search_subjects_raw", return_value=no_cn):
            self.assertEqual(web_anime.lookup_bangumi_cn_title("オリジナル"), "")

    def test_resolve_bilingual_anime_title(self):
        with patch.object(anime_lookup, "lookup_bangumi_cn_title", return_value="乳首责") as mocked:
            res = web_anime.resolve_bilingual_anime_title("乳首責め", source="anilist")
            self.assertEqual(res, "乳首责 / 乳首責め")
            mocked.assert_called_once_with("乳首責め")

        self.assertEqual(
            web_anime.resolve_bilingual_anime_title("葬送的芙莉莲", "葬送のフリーレン", source="bangumi"),
            "葬送的芙莉莲 / 葬送のフリーレン",
        )
        self.assertEqual(
            web_anime.resolve_bilingual_anime_title("葬送的芙莉莲 / 葬送のフリーレン"),
            "葬送的芙莉莲 / 葬送のフリーレン",
        )


class AnimePostprocessAndJunkTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.env = {"PEACH_DATA_ROOT": str(self.root)}
        self.anime_dir = self.root / "Anime"
        self.anime_dir.mkdir()
        base = settings_file.load_config(environ=self.env)
        self.config = media_identity.configure_sources(
            base,
            [{
                "location": "local",
                "path": str(self.anime_dir),
                "root": str(self.anime_dir),
                "library": "动漫",
                "library_content_type": "anime",
                "cost": "free",
            }],
            windows=True,
        )
        self.database = LedgerDatabase(fresh_ledger(self.root))
        self.store = DownloadStore(self.database)
        self.contract = SimpleNamespace(
            database=self.database,
            db_path=self.database.db_path,
            read_connection=self.database.read_connection,
            write_transaction=self.database.write_transaction,
            downloads=SimpleNamespace(wake=Mock(), clock=time.time),
            candidate_root=self.root / "generated",
            download_organize_templates=lambda: {},
            cache_bust=lambda: None,
        )
        self.handle = SimpleNamespace(progress=lambda **_: None)

    def _insert_video(self, path: Path, *, size: int = 300 * 1024**2, duration: float = 1440.0, location: str = "local") -> int:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"video")
        with self.database.write_transaction() as conn:
            return int(conn.execute(
                "INSERT INTO asset(location,path,name,medium,size,duration) VALUES(?,?,?,?,?,?)",
                (location, str(path), path.name, "video", size, duration),
            ).lastrowid)

    def test_multi_episode_torrent_protects_all_mains_isolates_extra_and_respects_manual_edit(self):
        folder = self.anime_dir / "葬送的芙莉莲"
        ep1 = self._insert_video(folder / "[ANi] 葬送的芙莉莲 - 01 [1080P].mp4", duration=1440.0)
        ep2 = self._insert_video(folder / "[ANi] 葬送的芙莉莲 - 02 [1080P].mp4", duration=1440.0)
        ncop = self._insert_video(folder / "NCOP.mp4", size=20 * 1024**2, duration=90.0)
        ad = self._insert_video(folder / "ad_58m.com.mp4", size=10 * 1024**2, duration=45.0)

        # 用户手动编辑过 ep2 的 catalog_title，不得被覆盖
        with self.database.write_transaction() as conn:
            write_owned_fields(conn, [ep2], {"catalog_title": "用户自定义标题"}, USER_MANUAL)

        task = self.store.save(DownloadTask(
            id=0, info_hash="b" * 40, provider="qbittorrent", source_uri="",
            display_name="葬送的芙莉莲", target=str(folder), state=INGESTED,
            title="葬送的芙莉莲 / 葬送のフリーレン", origin="anime:400602",
            ledger_path=str(folder), asset_id=ep1, postprocess_state=POSTPROCESS_PENDING,
        ))

        with patch.object(settings_file, "active", return_value=self.config), \
             patch.object(post, "_probe_folder", return_value=0):
            res = post.run(self.contract, post.followup_key(task.id), self.handle)

        self.assertGreaterEqual(res["ads_isolated"], 2)
        with self.database.read_connection() as conn:
            rows = {
                int(r["id"]): dict(r)
                for r in conn.execute("SELECT id, disposal, series, catalog_title FROM asset").fetchall()
            }
            tags = {
                (int(r["asset_id"]), str(r["tag"]), str(r["source"]))
                for r in conn.execute("SELECT asset_id, tag, source FROM asset_tag").fetchall()
            }
            entities = [
                tuple(r) for r in conn.execute(
                    "SELECT e.canonical_name, ae.asset_id FROM entity e "
                    "JOIN asset_entity ae ON ae.entity_id=e.id WHERE e.kind='series' ORDER BY ae.asset_id"
                ).fetchall()
            ]
        self.assertIsNone(rows[ep1]["disposal"])
        self.assertIsNone(rows[ep2]["disposal"])
        self.assertEqual(rows[ncop]["disposal"], "trash")
        self.assertEqual(rows[ad]["disposal"], "trash")
        self.assertEqual(rows[ep1]["series"], "葬送的芙莉莲 / 葬送のフリーレン")
        self.assertEqual(rows[ep1]["catalog_title"], "葬送的芙莉莲 / 葬送のフリーレン - 01")
        self.assertEqual(rows[ep2]["series"], "葬送的芙莉莲 / 葬送のフリーレン")
        self.assertEqual(rows[ep2]["catalog_title"], "用户自定义标题")
        self.assertIn((ep1, "动漫", "anime_auto_origin"), tags)
        self.assertIn((ep2, "动漫", "anime_auto_origin"), tags)
        self.assertEqual(entities, [("葬送的芙莉莲 / 葬送のフリーレン", ep1), ("葬送的芙莉莲 / 葬送のフリーレン", ep2)])
        # 本地做种文件仍在原路径
        self.assertTrue((folder / "[ANi] 葬送的芙莉莲 - 01 [1080P].mp4").exists())

    def test_short_episode_anime_not_falsely_isolated(self):
        folder = self.anime_dir / "泡面番测试"
        e1 = self._insert_video(folder / "Ep01.mp4", size=20 * 1024**2, duration=120.0)
        e2 = self._insert_video(folder / "Ep02.mp4", size=22 * 1024**2, duration=125.0)
        e3 = self._insert_video(folder / "Ep03.mp4", size=19 * 1024**2, duration=118.0)

        res = junk.isolate(self.database, asset_ids=[e1, e2, e3])
        self.assertEqual(res["isolated"], 0)
        with self.database.read_connection() as conn:
            disposals = [r[0] for r in conn.execute("SELECT disposal FROM asset ORDER BY id").fetchall()]
        self.assertEqual(disposals, [None, None, None])

    def test_cloud_anime_organizes_all_main_ids(self):
        folder = self.root / "cloud" / "Frieren"
        ep1 = self._insert_video(folder / "01.mp4", duration=1440.0, location="115")
        ep2 = self._insert_video(folder / "02.mp4", duration=1440.0, location="115")
        self.contract.download_organize_templates = lambda: {"115": {"file": "{title}"}}
        task = self.store.save(DownloadTask(
            id=0, info_hash="c" * 40, provider="115", source_uri="",
            display_name="葬送的芙莉莲", target="/115/Frieren", state=INGESTED,
            title="葬送的芙莉莲 / 葬送のフリーレン", origin="anime:400602",
            ledger_path=str(folder), asset_id=ep1, postprocess_state=POSTPROCESS_PENDING,
        ))
        with patch.object(settings_file, "active", return_value=self.config), \
             patch.object(post, "_probe_folder", return_value=0), \
             patch.object(post.organize, "build_plan", return_value={"rows": [], "reasons": {}}) as build_plan:
            post.run(self.contract, post.followup_key(task.id), self.handle)
        self.assertEqual(build_plan.call_args.kwargs["asset_ids"], [ep1, ep2])

    def test_library_processing_record_anime_metadata_respects_manual_owner(self):
        folder = self.anime_dir / "进击的巨人"
        ep1 = self._insert_video(folder / "01.mp4", duration=1440.0)
        ep2 = self._insert_video(folder / "02.mp4", duration=1440.0)
        with self.database.write_transaction() as conn:
            write_owned_fields(conn, [ep1], {"series": "旧系列名"}, SCAN_FILENAME)
            write_owned_fields(conn, [ep2], {"catalog_title": "手动标题"}, USER_MANUAL)

        state = {"identified": 0}
        with closing(sqlite3.connect(self.database.db_path)) as conn:
            conn.row_factory = sqlite3.Row
            rows = [dict(r) for r in conn.execute("SELECT * FROM asset ORDER BY id").fetchall()]
        for row in rows:
            library_processing._record_anime_filename_metadata(self.config, self.database.db_path, row, state)

        with self.database.read_connection() as conn:
            r1 = dict(conn.execute("SELECT series, catalog_title FROM asset WHERE id=?", (ep1,)).fetchone())
            r2 = dict(conn.execute("SELECT series, catalog_title FROM asset WHERE id=?", (ep2,)).fetchone())
        self.assertEqual(r1["series"], "进击的巨人")
        self.assertEqual(r1["catalog_title"], "进击的巨人 - 01")
        self.assertEqual(r2["series"], "进击的巨人")
        self.assertEqual(r2["catalog_title"], "手动标题")

    def test_web_anime_classify_plans_and_applies_tag_retitle_and_junk(self):
        folder = self.anime_dir / "葬送的芙莉莲"
        ep1 = self._insert_video(folder / "[ANi] 葬送的芙莉莲 - 01 [1080P].mp4", duration=1440.0)
        ep2 = self._insert_video(folder / "[ANi] 葬送的芙莉莲 - 02 [1080P].mp4", duration=1440.0)
        ncop = self._insert_video(folder / "NCOP.mp4", size=15 * 1024**2, duration=90.0)
        with self.database.write_transaction() as conn:
            conn.execute("INSERT INTO asset_tag(asset_id, tag, confidence, source) VALUES(?, '动漫', 1.0, 'user')", (ep1,))
            conn.execute("INSERT INTO asset_tag(asset_id, tag, confidence, source) VALUES(?, '动漫', 1.0, 'user')", (ep2,))
            write_owned_fields(conn, [ep2], {"catalog_title": "手动锁定标题"}, USER_MANUAL)

        bgm_hit = {
            "source": "bangumi",
            "mode": "anime",
            "items": [{"id": 400602, "title": "葬送的芙莉莲", "original_title": "葬送のフリーレン"}],
        }
        al_empty = {"source": "anilist", "mode": "hentai", "items": []}
        with patch.object(settings_file, "active", return_value=self.config), \
             patch.object(web_anime_classify, "_search_anilist_hentai", return_value=al_empty), \
             patch.object(web_anime_classify, "_search_subjects", return_value=bgm_hit), \
             patch.object(anime_lookup, "search_subjects_raw", return_value=bgm_hit):
            preview = web_anime_classify.w_anime_auto_classify(self.contract, {"apply": False, "limit": 50})
            self.assertFalse(preview["apply"])
            self.assertGreaterEqual(preview["retitle_count"], 2)
            self.assertEqual(preview["junk_count"], 1)
            by_id = {item["asset_id"]: item for item in preview["items"]}
            self.assertEqual(by_id[ncop]["action"], "isolate_junk")
            self.assertEqual(by_id[ep1]["action"], "retitle")
            self.assertEqual(by_id[ep1]["proposed_series"], "葬送的芙莉莲 / 葬送のフリーレン")
            self.assertEqual(by_id[ep2]["action"], "retitle")
            self.assertFalse(by_id[ep2].get("proposed_title"))

            applied = web_anime_classify.w_anime_auto_classify(self.contract, {"apply": True, "limit": 50})
            self.assertTrue(applied["apply"])
            self.assertGreaterEqual(applied["applied"], 3)

        with self.database.read_connection() as conn:
            r1 = dict(conn.execute("SELECT series, catalog_title FROM asset WHERE id=?", (ep1,)).fetchone())
            r2 = dict(conn.execute("SELECT series, catalog_title FROM asset WHERE id=?", (ep2,)).fetchone())
            r3 = dict(conn.execute("SELECT disposal, disposal_reason FROM asset WHERE id=?", (ncop,)).fetchone())
        self.assertEqual(r1["series"], "葬送的芙莉莲 / 葬送のフリーレン")
        self.assertEqual(r1["catalog_title"], "葬送的芙莉莲 / 葬送のフリーレン - 01")
        self.assertEqual(r2["series"], "葬送的芙莉莲 / 葬送のフリーレン")
        self.assertEqual(r2["catalog_title"], "手动锁定标题")
        self.assertEqual((r3["disposal"], r3["disposal_reason"]), ("trash", "junk"))


if __name__ == "__main__":
    unittest.main()
