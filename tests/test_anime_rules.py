"""动漫通用目录、花絮识别、双语命名与目录视频分类规则测试。"""
from __future__ import annotations

import unittest

from peach.anime_rules import (
    classify_anime_folder_videos,
    folder_series_name,
    format_anime_episode_title,
    format_bilingual_title,
    is_anime_extra_filename,
    is_generic_anime_folder,
    parse_anime_filename,
)
from peach.anime_words import ANIME_EXTRA_VIDEO_PATTERN, ANIME_GENERIC_FOLDER_PATTERN


class AnimeGenericFolderTests(unittest.TestCase):
    def test_generic_folder_matches_years_categories_and_seasons(self):
        generic_names = [
            "2024",
            "2025年10月",
            "2025-04",
            "2025年10月新番",
            "动漫",
            "動漫",
            "动画",
            "動畫",
            "里番",
            "裏番",
            "里蕃",
            "裏蕃",
            "Anime",
            "hentai",
            "hanime",
            "Downloads",
            "下载",
            "下載",
            "合集",
            "全集",
            "新番",
            "连载",
            "連載",
            "完结",
            "完結",
            "OVA",
            "OAD",
            "SP",
            "Specials",
            "Extras",
            "Season 1",
            "S1",
            "第1季",
            "第二季",
            "[1080p] 动漫",
            "【里番】[HEVC]",
        ]
        for name in generic_names:
            with self.subTest(name=name):
                self.assertTrue(is_generic_anime_folder(name))

    def test_generic_folder_rejects_real_series_names(self):
        real_names = [
            "葬送的芙莉莲",
            "鬼灭之刃",
            "Frieren",
            "你的名字 (2016)",
            "赛博朋克 2077",
            "[ANi] 进击的巨人 [1080p]",
            "",
            None,
        ]
        for name in real_names:
            with self.subTest(name=name):
                self.assertFalse(is_generic_anime_folder(name))

    def test_exported_patterns_compile_and_match(self):
        self.assertIsNotNone(ANIME_GENERIC_FOLDER_PATTERN.search("2025年10月"))
        self.assertIsNotNone(ANIME_EXTRA_VIDEO_PATTERN.search("某作品 [NCOP]"))


class AnimeExtraFilenameTests(unittest.TestCase):
    def test_extra_filenames_match(self):
        extras = [
            "PV1.mp4",
            "某作品 - CM02 [1080p].mp4",
            "[Sub] 某作品 [NCOP].mkv",
            "某作品_NCED1.mkv",
            "某作品 - OP.mp4",
            "某作品 - ED01.mp4",
            "某作品_menu.mkv",
            "Preview.mp4",
            "Official Trailer.mp4",
            "Sample.mp4",
            "Promo.mp4",
            "Teaser.mp4",
            "Teasers.mp4",
            "Creditless OP.mkv",
            "某作品 预告.mp4",
            "某作品 預告片.mp4",
            "【宣传】某作品.mp4",
            "宣傳片.mp4",
            "无字幕 片头.mp4",
            "片頭.mp4",
            "片尾.mp4",
            "试看版.mp4",
            "試看.mp4",
            "菜单.mkv",
            "菜單.mkv",
            "广告.mp4",
            "廣告.mp4",
            "manko.fun.mp4",
            "uuc82.com_2.mp4",
        ]
        for name in extras:
            with self.subTest(name=name):
                self.assertTrue(is_anime_extra_filename(name))

    def test_normal_titles_do_not_false_positive(self):
        normals = [
            "One Piece - 01.mp4",
            "Open Sesame - 01.mp4",
            "Edens Zero - 01.mp4",
            "Redline (2009).mkv",
            "Top Gear - 01.mp4",
            "[ANi] 葬送的芙莉莲 - 01 [1080P].mp4",
            "",
            None,
        ]
        for name in normals:
            with self.subTest(name=name):
                self.assertFalse(is_anime_extra_filename(name))


class BilingualTitleTests(unittest.TestCase):
    def test_format_bilingual_title_cases(self):
        self.assertEqual(
            format_bilingual_title("葬送的芙莉莲", "葬送のフリーレン"),
            "葬送的芙莉莲 / 葬送のフリーレン",
        )
        self.assertEqual(format_bilingual_title("  鬼灭之刃  ", None), "鬼灭之刃")
        self.assertEqual(format_bilingual_title(None, "  鬼滅の刃  "), "鬼滅の刃")
        self.assertEqual(
            format_bilingual_title("Sousou no Frieren", "葬送のフリーレン"),
            "葬送のフリーレン",
        )
        self.assertEqual(format_bilingual_title("Re:CREATORS", None), "")
        self.assertEqual(format_bilingual_title("Re:CREATORS", "Re:CREATORS"), "Re:CREATORS")
        self.assertEqual(format_bilingual_title("進撃の巨人！", "進撃の巨人"), "進撃の巨人！")
        self.assertEqual(format_bilingual_title("  ", "  "), "")


class FolderSeriesNameTests(unittest.TestCase):
    def test_folder_series_name_filters_roots_and_generic_folders(self):
        roots = (r"D:\Anime", r"E:\Hentai")
        self.assertEqual(
            folder_series_name(r"D:\Anime\[ANi] 葬送的芙莉莲 [1080p]\01.mp4", roots),
            "葬送的芙莉莲",
        )
        self.assertEqual(folder_series_name(r"D:\Anime\01.mp4", roots), "")
        self.assertEqual(folder_series_name(r"D:\Anime\2025年10月\01.mp4", roots), "")
        self.assertEqual(folder_series_name(r"D:\Anime\Season 1\01.mp4", roots), "")
        self.assertEqual(folder_series_name(r"D:\Anime\合集\01.mp4", roots), "")
        self.assertEqual(folder_series_name(None, roots), "")


class EpisodeTitleFormatTests(unittest.TestCase):
    def test_single_video_and_empty_filename(self):
        self.assertEqual(
            format_anime_episode_title("你的名字", "你的名字 (2016) [1080p].mkv", is_single_video=True),
            "你的名字",
        )
        self.assertEqual(format_anime_episode_title("某作品", None), "某作品")
        self.assertEqual(format_anime_episode_title("某作品", "  "), "某作品")

    def test_multi_episode_formats_preserve_episode_and_subtitle(self):
        cases = [
            ("进击的巨人", "第1集.mkv", "进击的巨人 - 第01集"),
            ("鬼灭之刃", "第02话 育手·鳞泷左近次.mp4", "鬼灭之刃 - 第02话 - 育手·鳞泷左近次"),
            ("某作品", "EP03.mp4", "某作品 - EP03"),
            ("某作品", "OVA 1.mp4", "某作品 - OVA 01"),
            ("某里番", "某里番 上卷 [无修].mp4", "某里番 - 上卷"),
            ("某里番", "某里番 下卷.mp4", "某里番 - 下卷"),
            ("某里番", "某里番 中卷.mp4", "某里番 - 中卷"),
            ("某作品", "某作品 前篇.mp4", "某作品 - 前篇"),
            ("某作品", "某作品 后篇.mp4", "某作品 - 后篇"),
            ("某作品", "某作品 [04][1080p].mp4", "某作品 - 04"),
            ("某动漫", "某动漫 - 01 - 序幕 [1080p].mkv", "某动漫 - 01 - 序幕"),
            ("鬼灭之刃", "鬼灭之刃 05.mp4", "鬼灭之刃 - 05"),
            ("某作品", "某作品 特别篇.mp4", "某作品 - 某作品 特别篇"),
            ("某作品", "某作品 [1080p].mp4", "某作品"),
        ]
        for series, filename, expected in cases:
            with self.subTest(series=series, filename=filename):
                self.assertEqual(format_anime_episode_title(series, filename), expected)


class ClassifyFolderVideosTests(unittest.TestCase):
    def test_regular_anime_separates_extras_and_short_promos(self):
        videos = [
            {"id": 1, "name": "ep01.mp4", "path": r"D:\A\ep01.mp4", "duration": 1440.0, "size": 500},
            {"id": 2, "name": "ep02.mp4", "path": r"D:\A\ep02.mp4", "duration": 1420.0, "size": 500},
            {"id": 3, "name": "ep03.mp4", "path": r"D:\A\ep03.mp4", "duration": 1430.0, "size": 500},
            {"id": 4, "name": "PV1.mp4", "path": r"D:\A\PV1.mp4", "duration": 90.0, "size": 30},
            {"id": 5, "name": "ad_clip.mp4", "path": r"D:\A\ad_clip.mp4", "duration": 120.0, "size": 20},
            {"id": 6, "name": "short_bonus.mp4", "path": r"D:\A\short_bonus.mp4", "duration": 210.0, "size": 40},
        ]
        main_ids, extra_ids = classify_anime_folder_videos(videos)
        self.assertEqual(main_ids, [1, 2, 3])
        self.assertEqual(extra_ids, [4, 5, 6])

    def test_short_episode_anime_not_classified_as_extra_by_duration(self):
        videos = [
            {"id": 1, "name": "01.mp4", "path": r"D:\Short\01.mp4", "duration": 180.0, "size": 100},
            {"id": 2, "name": "02.mp4", "path": r"D:\Short\02.mp4", "duration": 150.0, "size": 90},
            {"id": 3, "name": "PV.mp4", "path": r"D:\Short\PV.mp4", "duration": 30.0, "size": 15},
        ]
        main_ids, extra_ids = classify_anime_folder_videos(videos)
        self.assertEqual(main_ids, [1, 2])
        self.assertEqual(extra_ids, [3])

    def test_safety_fallback_keeps_longest_or_largest_video(self):
        videos = [
            {"id": 10, "name": "PV1.mp4", "path": r"D:\B\PV1.mp4", "duration": 60.0, "size": 50},
            {"id": 11, "name": "PV2.mp4", "path": r"D:\B\PV2.mp4", "duration": 120.0, "size": 40},
        ]
        main_ids, extra_ids = classify_anime_folder_videos(videos)
        self.assertEqual(main_ids, [11])
        self.assertEqual(extra_ids, [10])
        self.assertEqual(classify_anime_folder_videos([]), ([], []))


class ParseAnimeFilenameFallbackTests(unittest.TestCase):
    def test_falls_back_to_non_generic_folder_when_series_missing(self):
        info = parse_anime_filename(
            "剧场版 [1080p].mkv",
            path=r"D:\Anime\你的名字\剧场版 [1080p].mkv",
            library_roots=(r"D:\Anime",),
        )
        self.assertEqual(info.series, "你的名字")
        self.assertIsNone(info.episode)

        generic_info = parse_anime_filename(
            "剧场版 [1080p].mkv",
            path=r"D:\Anime\2025年10月\剧场版 [1080p].mkv",
            library_roots=(r"D:\Anime",),
        )
        self.assertEqual(generic_info.series, "")


if __name__ == "__main__":
    unittest.main()
