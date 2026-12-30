"""电影馆藏筛选规则测试：关键词命中时排除动漫与里番资产。"""
from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from peach.web_movie import DEFAULT_MOVIE_KEYWORDS, movie_predicate


def _make_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE asset (
            id INTEGER PRIMARY KEY,
            location TEXT,
            path TEXT,
            name TEXT
        );
        CREATE TABLE asset_tag (
            asset_id INTEGER NOT NULL,
            tag TEXT NOT NULL
        );
        CREATE TABLE asset_tag_preference (
            asset_id INTEGER NOT NULL,
            profile_id TEXT NOT NULL,
            normalized_tag TEXT NOT NULL,
            hidden INTEGER NOT NULL
        );
        """
    )
    return conn


def _make_config(data_root: Path, locations: dict[str, tuple[str, ...]] | None = None,
                 libraries: list[dict] | None = None):
    cfg = SimpleNamespace(
        data_root=data_root,
        locations=locations or {},
        present=bool(locations),
    )
    return cfg, libraries or []


class MoviePredicateTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.data_root = Path(self._tmp.name)
        self.conn = _make_db()
        # 1. 普通电影（命中 movie 关键词）
        self.conn.execute(
            "INSERT INTO asset VALUES (1, 'pikpak', ?, ?)",
            (r"X:\Movies\Inception (2010)\Inception.2010.mkv", "Inception.2010.mkv"),
        )
        # 2. 动漫路径 + 动漫标签，但目录名含 Movie（如 Madoka Movie TV Edition）
        self.conn.execute(
            "INSERT INTO asset VALUES (2, 'pikpak', ?, ?)",
            (
                r"X:\PEACH\動漫\[LoliHouse] Madoka Movie TV Edition [01-11]\[LoliHouse] Puella Magi Madoka Magica - 01.mkv",
                "[LoliHouse] Puella Magi Madoka Magica - 01.mkv",
            ),
        )
        self.conn.execute("INSERT INTO asset_tag VALUES (2, '动漫')")
        # 3. 无动漫路径/标签，但命中里番关键词 + movie 关键词
        self.conn.execute(
            "INSERT INTO asset VALUES (3, 'pikpak', ?, ?)",
            (r"X:\Hentai\Some Movie.mp4", "Some Movie.mp4"),
        )
        self.conn.execute("INSERT INTO asset_tag VALUES (3, '里番')")
        # 4. 仅在普通目录中、文件名含 film，无动漫/里番标签
        self.conn.execute(
            "INSERT INTO asset VALUES (4, 'pikpak', ?, ?)",
            (r"X:\Videos\Short Film.mp4", "Short Film.mp4"),
        )
        # 5. 显式归属 movie 媒体库根路径的动画电影（用户明确放入电影库）
        self.conn.execute(
            "INSERT INTO asset VALUES (5, 'local', ?, ?)",
            (r"M:\MovieLib\Your Name.mkv", "Your Name.mkv"),
        )
        self.conn.execute("INSERT INTO asset_tag VALUES (5, '动漫')")

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def _query(self, cfg, libs, *, negate: bool = False, anime_keywords=None) -> list[int]:
        with (
            patch("peach.web_movie.movie_keywords", return_value=list(DEFAULT_MOVIE_KEYWORDS)),
            patch("peach.web_movie.media_libraries.libraries", return_value=libs),
            patch("peach.media_libraries.libraries", return_value=libs),
        ):
            clause, params = movie_predicate(cfg, negate=negate, anime_keywords=anime_keywords)
        rows = self.conn.execute(
            f"SELECT a.id FROM asset a WHERE {clause} ORDER BY a.id", params
        ).fetchall()
        return [int(r[0]) for r in rows]

    def test_keyword_match_excludes_anime_and_hentai_assets(self):
        cfg, libs = _make_config(self.data_root)
        self.assertEqual(self._query(cfg, libs), [1, 4])

    def test_explicit_movie_library_root_is_kept(self):
        cfg, libs = _make_config(
            self.data_root,
            locations={"local": (r"M:\MovieLib",)},
            libraries=[
                {
                    "id": "mov",
                    "name": "Movies",
                    "content_type": "movie",
                    "roots": [{"location": "local", "root": r"M:\MovieLib"}],
                }
            ],
        )
        self.assertEqual(self._query(cfg, libs), [1, 4, 5])

    def test_negate_is_exact_complement(self):
        cfg, libs = _make_config(self.data_root)
        self.assertEqual(self._query(cfg, libs, negate=True), [2, 3, 5])


if __name__ == "__main__":
    unittest.main()
