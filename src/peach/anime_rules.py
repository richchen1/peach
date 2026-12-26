"""动漫影片的文件名与剧集解析规则：按片名与集数归类，不走 JAV 番号识别。

纯规则层，不碰数据库与网络，与 `catalog_rules` 同级。
"""
from __future__ import annotations

import re
import statistics
import unicodedata
from dataclasses import dataclass
from pathlib import PureWindowsPath


from .anime_words import (
    ANIME_CJK_EPISODE_PATTERN,
    ANIME_EPISODE_PREFIX,
    ANIME_EXTRA_VIDEO_PATTERN,
    ANIME_GENERIC_FOLDER_PATTERN,
    ANIME_PART_EPISODE_PATTERN,
    ANIME_PROMO_DOMAIN_PATTERN,
    ANIME_PURE_EPISODE_PATTERN,
    ANIME_TECH_TAG_PATTERN,
    DEFAULT_ANIME_KEYWORDS,
    DEFAULT_HENTAI_KEYWORDS as DEFAULT_HENTAI_KEYWORDS,
)
_ASCII_TOKEN = re.compile(r"^[a-z0-9][a-z0-9_-]*$")


def normalize_anime_keywords(raw: object) -> tuple[str, ...]:
    """规整用户输入的动漫关键词列表：去空白、去空项、保序去重。"""
    if raw is None:
        return DEFAULT_ANIME_KEYWORDS
    items = raw if isinstance(raw, (list, tuple, set)) else str(raw).replace("，", ",").replace("\n", ",").split(",")
    seen: set[str] = set()
    out: list[str] = []
    for entry in items:
        text = unicodedata.normalize("NFKC", str(entry or "")).strip()
        if not text:
            continue
        key = text.casefold()
        if key in seen:
            continue
        seen.add(key)
        out.append(text)
    return tuple(out)


def matches_anime_keywords(
    path: str | None,
    name: str | None = None,
    keywords: tuple[str, ...] | list[str] = DEFAULT_ANIME_KEYWORDS,
) -> bool:
    """路径或文件名命中任一动漫关键词时返回 True。"""
    normalized = normalize_anime_keywords(keywords)
    if not normalized:
        return False
    haystack = unicodedata.normalize("NFKC", f"{path or ''}\n{name or ''}").casefold()
    for token in normalized:
        needle = token.casefold()
        if _ASCII_TOKEN.fullmatch(needle):
            if re.search(rf"(?<![a-z0-9]){re.escape(needle)}(?![a-z0-9])", haystack):
                return True
        elif needle in haystack:
            return True
    return False


def anime_keyword_sql(
    keywords: tuple[str, ...] | list[str] = DEFAULT_ANIME_KEYWORDS,
    *,
    negate: bool = False,
) -> tuple[str, list[str]]:
    """生成用于 SQL `WHERE` 的动漫关键词匹配条件（参数化 LIKE）。"""
    normalized = normalize_anime_keywords(keywords)
    if not normalized:
        return ("1" if negate else "0"), []
    terms: list[str] = []
    params: list[str] = []
    for token in normalized:
        pattern = f"%{token.casefold()}%"
        terms.append("(lower(COALESCE(a.path,'')) LIKE ? OR lower(COALESCE(a.name,'')) LIKE ?)")
        params.extend((pattern, pattern))
    clause = "(" + " OR ".join(terms) + ")"
    return (f"NOT {clause}" if negate else clause), params


def anime_tag_sql(
    keywords: tuple[str, ...] | list[str] = DEFAULT_ANIME_KEYWORDS,
    *,
    negate: bool = False,
) -> tuple[str, list[str]]:
    """生成用于 SQL `WHERE` 的动漫标签匹配条件（匹配 `asset_tag` 中未隐藏的标签）。"""
    normalized = normalize_anime_keywords(keywords)
    if not normalized:
        return ("1" if negate else "0"), []
    terms: list[str] = []
    params: list[str] = []
    for token in normalized:
        needle = token.casefold()
        terms.append("lower(trim(at.tag)) LIKE ?")
        params.append(f"%{needle}%")
    tag_match = " OR ".join(terms)
    clause = (
        "EXISTS(SELECT 1 FROM asset_tag at WHERE at.asset_id=a.id AND ("
        f"{tag_match}) AND NOT EXISTS("
        "SELECT 1 FROM asset_tag_preference p "
        "WHERE p.asset_id=a.id AND p.profile_id='default' "
        "AND p.hidden=1 AND p.normalized_tag=lower(trim(at.tag))))"
    )
    return (f"NOT {clause}" if negate else clause), params


@dataclass(frozen=True)
class AnimeTitleInfo:
    """从动漫文件名提取的片名、所属系列（作品名）与集数标记。"""

    title: str
    series: str = ""
    episode: str | None = None


_BRACKET_PAIR = re.compile(r"(\[[^\]]*\]|【[^】]*】|\([^)]*\)|（[^）]*）)")
_LEADING_GROUP = re.compile(r"^(?:\[[^\]]{1,40}\]|【[^】]{1,40}】)\s*")
_EPISODE_BRACKET = re.compile(
    r"^(?:\[|【|\(|（)\s*(?:(?:EP?|OVA|OAD|SP|VOL)\.?\s*)?(\d{1,3}(?:\.\d+)?)(?:v\d+)?\s*(?:\]|】|\)|）)$",
    re.I,
)
_TECH_TAG = re.compile(ANIME_TECH_TAG_PATTERN, re.I)
_INLINE_TECH = re.compile(
    r"(?:^|[\s._-])(?:"
    r"(?:2160|1080|720|540|480)[pi]|4k|2k|uhd|fhd|"
    r"x264|x265|h\.?264|h\.?265|hevc|avc|av1|10bit|8bit|"
    r"bdrip|blu-?ray|web-?dl|webrip|dvdrip|remux|"
    r"flac|aac|ac3|eac3|opus|60fps|"
    r"chs|cht|big5|uncensored"
    r")(?=$|[\s._-])",
    re.I,
)
_SEASON_EPISODE = re.compile(r"(?:^|[\s._\-])(S\d{1,2}E\d{1,3}(?:v\d+)?)(?=$|[\s._\-])", re.I)
_CJK_EPISODE = re.compile(ANIME_CJK_EPISODE_PATTERN)
_PREFIX_EPISODE = re.compile(
    r"(?:^|[\s._\-])(OVA|OAD|SP|EP|E|Vol)\.?\s*(\d{1,3}(?:\.\d+)?)(?:v\d+)?(?=$|[\s._\-])",
    re.I,
)
_HASH_EPISODE = re.compile(r"(?:^|[\s._\-])#\s*(\d{1,3}(?:\.\d+)?)(?:v\d+)?(?=$|[\s._\-])")
_PART_EPISODE = re.compile(ANIME_PART_EPISODE_PATTERN)
_DASH_EPISODE = re.compile(r"\s+[-—–]\s*(\d{1,3}(?:\.\d+)?)(?:v\d+)?(?=$|\s*[-—–]|\s)")
_LEADING_EPISODE = re.compile(r"^(\d{1,3}(?:\.\d+)?)(?:v\d+)?(?=$|[\s._\-—–])")
_TRAILING_EPISODE = re.compile(r"[\s_]+(\d{1,3}(?:\.\d+)?)(?:v\d+)?$")
_PURE_EPISODE = re.compile(ANIME_PURE_EPISODE_PATTERN, re.I)
_HAS_CJK_HAN = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf]")
_YEAR_OR_RES = frozenset({"720", "1080", "2160", "480", "540", "264", "265"})
_EDGE_SEP = re.compile(r"^[\s\-_—–·.|]+|[\s\-_—–·.|]+$")
_MULTI_SPACE = re.compile(r"\s+")
_DOT_WORDS = re.compile(r"(?<=[A-Za-z0-9])\.(?=[A-Za-z0-9])")


def _clean_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "")
    text = _EDGE_SEP.sub("", text)
    return _MULTI_SPACE.sub(" ", text).strip()


def _is_tech_bracket(segment: str) -> bool:
    inner = segment[1:-1].strip()
    if not inner:
        return True
    if _TECH_TAG.fullmatch(inner):
        return True
    tokens = [token for token in re.split(r"[\s_/|+&,，、·\-]+", inner) if token]
    return bool(tokens) and all(_TECH_TAG.fullmatch(token) for token in tokens)


def _strip_noise_brackets(text: str) -> tuple[str, str | None]:
    """剥离片头字幕组与技术参数括号，同时捕获单独放在括号里的集数如 `[01]`。"""
    working = text.strip()
    # 剥离片头技术标签与最多一个非技术字幕组标记，避免把片名如 [Fate Zero][Remix][02] 误剥掉
    stripped_group = False
    while True:
        match = _LEADING_GROUP.match(working)
        if not match:
            break
        token = match.group(0).strip()
        if _EPISODE_BRACKET.fullmatch(token):
            break
        remainder = working[match.end():].strip()
        if not remainder:
            break
        if _is_tech_bracket(token):
            working = remainder
            continue
        if stripped_group:
            break
        # 若去掉当前括号后紧跟集数括号（如 [Title][01][1080p]），保留当前括号作为片名。
        next_match = _LEADING_GROUP.match(remainder)
        if next_match and _EPISODE_BRACKET.fullmatch(next_match.group(0).strip()):
            break
        working = remainder
        stripped_group = True

    bracket_ep: str | None = None

    def replace(match: re.Match[str]) -> str:
        nonlocal bracket_ep
        token = match.group(0)
        ep_match = _EPISODE_BRACKET.fullmatch(token)
        if ep_match and bracket_ep is None:
            num = ep_match.group(1)
            if not _is_unlikely_episode(num):
                bracket_ep = _format_episode_number(num)
                return " "
        if _is_tech_bracket(token):
            return " "
        return token

    cleaned = _BRACKET_PAIR.sub(replace, working)
    cleaned = _INLINE_TECH.sub(" ", cleaned)
    return _clean_text(cleaned), bracket_ep


def _is_unlikely_episode(raw: str) -> bool:
    head = raw.split(".", 1)[0].lstrip("0") or "0"
    if head in _YEAR_OR_RES:
        return True
    if len(head) == 4 and (head.startswith("19") or head.startswith("20")):
        return True
    return False


def _format_episode_number(raw: str) -> str:
    if "." in raw:
        whole, frac = raw.split(".", 1)
        return f"{int(whole):02d}.{frac}"
    return f"{int(raw):02d}"


def _clean_series_candidate(text: str) -> str:
    if " " not in text and text.count(".") >= 2:
        text = _DOT_WORDS.sub(" ", text)
    return _clean_text(text)


def _normalize_bilingual_key(text: str) -> str:
    norm = unicodedata.normalize("NFKC", text).casefold()
    return "".join(
        ch for ch in norm
        if not ch.isspace() and not unicodedata.category(ch).startswith("P")
    )


def format_bilingual_title(zh_title: str | None, jp_title: str | None) -> str:
    """格式化中/日双语作品名：纯 ASCII/罗马音不视为中文，仅当规范化后不同时拼接 `中文 / 日文`。"""
    zh = (zh_title or "").strip()
    jp = (jp_title or "").strip()
    if zh and not _HAS_CJK_HAN.search(zh):
        zh = ""
    if zh and jp:
        if _normalize_bilingual_key(zh) == _normalize_bilingual_key(jp):
            return zh
        return f"{zh} / {jp}"
    return zh or jp


def is_generic_anime_folder(name: str | None) -> bool:
    """剥离技术括号后判断是否属于通用分类/容器目录名（如年份、季别、动漫/里番/合集）。"""
    raw = (name or "").strip()
    if not raw:
        return False
    cleaned, _ = _strip_noise_brackets(raw)
    if not cleaned:
        return True
    return bool(ANIME_GENERIC_FOLDER_PATTERN.fullmatch(cleaned))


def is_anime_extra_filename(name: str | None) -> bool:
    """判断文件名是否属于预告、PV、OP/ED、菜单、推广域名等非正片附件。"""
    raw = (name or "").strip()
    if not raw:
        return False
    filename = PureWindowsPath(raw).name
    stem = PureWindowsPath(filename).stem or filename
    return bool(ANIME_EXTRA_VIDEO_PATTERN.search(stem) or ANIME_PROMO_DOMAIN_PATTERN.search(stem))


def folder_series_name(path: str | None, library_roots: tuple[str, ...] = ()) -> str:
    """父目录既非媒体库根目录也非通用分类目录时，返回清理后的父目录名；否则返回空串。"""
    if not path:
        return ""
    parent = PureWindowsPath(path).parent
    if not parent.name or parent == parent.parent:
        return ""
    roots = {str(PureWindowsPath(root)).casefold() for root in library_roots if root}
    if str(parent).casefold() in roots:
        return ""
    if is_generic_anime_folder(parent.name):
        return ""
    cleaned, _ = _strip_noise_brackets(parent.name)
    return _clean_series_candidate(cleaned)


def _parent_series(path: str | None, library_roots: tuple[str, ...] = ()) -> str:
    return folder_series_name(path, library_roots)


def _parse_pure_episode(
    cleaned: str,
    path: str | None,
    library_roots: tuple[str, ...],
) -> AnimeTitleInfo | None:
    pure = _PURE_EPISODE.fullmatch(cleaned)
    if not pure or _is_unlikely_episode(pure.group(2)):
        return None
    prefix = (pure.group(1) or "").upper()
    ep_num = _format_episode_number(pure.group(2))
    suffix = pure.group(3) or ""
    ep_label = (
        (f"{prefix}{ep_num}" if prefix in {"EP", "E"} else f"{prefix} {ep_num}").strip()
        if prefix
        else (f"{ANIME_EPISODE_PREFIX}{ep_num}{suffix}" if suffix else ep_num)
    )
    parent = _parent_series(path, library_roots)
    if parent:
        title = f"{parent} {ep_label}" if (suffix or prefix) else f"{parent} - {ep_label}"
        return AnimeTitleInfo(title=title, series=parent, episode=ep_label)
    return AnimeTitleInfo(title=ep_label, series="", episode=ep_label)


def _format_series_episode(cleaned: str, start: int, end: int, episode: str, *, hyphen: bool = False) -> AnimeTitleInfo | None:
    series = _clean_series_candidate(cleaned[:start])
    if not series:
        return None
    tail = _clean_text(cleaned[end:])
    sep = " - " if hyphen else " "
    title = f"{series}{sep}{episode}" + (f" - {tail}" if tail else "")
    return AnimeTitleInfo(title=title, series=series, episode=episode)


def _parse_marked_episode(cleaned: str) -> AnimeTitleInfo | None:
    match = _SEASON_EPISODE.search(cleaned)
    if match:
        info = _format_series_episode(cleaned, match.start(), match.end(), match.group(1).upper())
        if info:
            return info

    match = _CJK_EPISODE.search(cleaned)
    if match and not _is_unlikely_episode(match.group(1)):
        episode = f"{ANIME_EPISODE_PREFIX}{_format_episode_number(match.group(1))}{match.group(2)}"
        info = _format_series_episode(cleaned, match.start(), match.end(), episode)
        if info:
            return info

    match = _PREFIX_EPISODE.search(cleaned)
    if match and not _is_unlikely_episode(match.group(2)):
        tag = match.group(1).upper()
        ep_num = _format_episode_number(match.group(2))
        episode = f"{tag}{ep_num}" if tag in {"EP", "E"} else f"{tag} {ep_num}"
        info = _format_series_episode(cleaned, match.start(), match.end(), episode)
        if info:
            return info

    match = _HASH_EPISODE.search(cleaned)
    if match and not _is_unlikely_episode(match.group(1)):
        return _format_series_episode(
            cleaned, match.start(), match.end(), _format_episode_number(match.group(1)), hyphen=True
        )
    return None


def _parse_fallback_episode(cleaned: str, bracket_ep: str | None) -> AnimeTitleInfo | None:
    if bracket_ep:
        series = _clean_series_candidate(cleaned)
        if series:
            return AnimeTitleInfo(title=f"{series} - {bracket_ep}", series=series, episode=bracket_ep)

    match = _DASH_EPISODE.search(cleaned)
    if match and not _is_unlikely_episode(match.group(1)):
        info = _format_series_episode(
            cleaned, match.start(), match.end(), _format_episode_number(match.group(1)), hyphen=True
        )
        if info:
            return info

    match = _TRAILING_EPISODE.search(cleaned)
    if match and not _is_unlikely_episode(match.group(1)):
        series = _clean_series_candidate(cleaned[:match.start()])
        episode = _format_episode_number(match.group(1))
        if series:
            return AnimeTitleInfo(title=f"{series} - {episode}", series=series, episode=episode)
    return None


def parse_anime_filename(
    name: str | None,
    *,
    path: str | None = None,
    library_roots: tuple[str, ...] = (),
) -> AnimeTitleInfo:
    """从动漫视频文件名提取展示标题、作品系列名与集数。

    - 有明确集数标记（`第01集`、`S01E02`、`EP01`、`OVA 1`、`- 01`、`[01]`、末尾 ` 01` 等）时，
      拆出共享的 `series`（作品名），方便多集自动归入同一系列。
    - 仅含集数的文件名（如 `01.mp4`、`第01话.mkv`）在非库根子目录中时，用上级目录名补齐作品名。
    - 无集数标记的剧场版或单集作品不强行建单集系列，保留干净的 `title`。
    """
    filename = PureWindowsPath(name or path or "").name
    stem = PureWindowsPath(filename).stem
    if not stem:
        return AnimeTitleInfo(title="")

    cleaned, bracket_ep = _strip_noise_brackets(stem)
    if not cleaned:
        cleaned = _clean_text(stem)

    for info in (
        _parse_pure_episode(cleaned, path, library_roots),
        _parse_marked_episode(cleaned),
        _parse_fallback_episode(cleaned, bracket_ep),
    ):
        if info is not None:
            return info
    series_candidate = _clean_series_candidate(cleaned)
    folder_series = folder_series_name(path, library_roots)
    if folder_series:
        return AnimeTitleInfo(title=series_candidate, series=folder_series, episode=None)
    return AnimeTitleInfo(title=series_candidate, series="", episode=None)


def _extract_episode_and_subtitle(cleaned: str, bracket_ep: str | None) -> tuple[str | None, str]:
    """从剥离噪声后的文件名中提取集数/卷篇标记与副标题尾巴。"""
    pure = _PURE_EPISODE.fullmatch(cleaned)
    if pure and not _is_unlikely_episode(pure.group(2)):
        prefix = (pure.group(1) or "").upper()
        ep_num = _format_episode_number(pure.group(2))
        suffix = pure.group(3) or ""
        ep_label = (
            (f"{prefix}{ep_num}" if prefix in {"EP", "E"} else f"{prefix} {ep_num}").strip()
            if prefix
            else (f"{ANIME_EPISODE_PREFIX}{ep_num}{suffix}" if suffix else ep_num)
        )
        return ep_label, ""

    part = _PART_EPISODE.search(cleaned)
    if part:
        return part.group(1), _clean_text(cleaned[part.end():])

    season = _SEASON_EPISODE.search(cleaned)
    if season:
        return season.group(1).upper(), _clean_text(cleaned[season.end():])

    cjk = _CJK_EPISODE.search(cleaned)
    if cjk and not _is_unlikely_episode(cjk.group(1)):
        ep_label = f"{ANIME_EPISODE_PREFIX}{_format_episode_number(cjk.group(1))}{cjk.group(2)}"
        return ep_label, _clean_text(cleaned[cjk.end():])

    pref = _PREFIX_EPISODE.search(cleaned)
    if pref and not _is_unlikely_episode(pref.group(2)):
        tag = pref.group(1).upper()
        ep_num = _format_episode_number(pref.group(2))
        ep_label = f"{tag}{ep_num}" if tag in {"EP", "E"} else f"{tag} {ep_num}"
        return ep_label, _clean_text(cleaned[pref.end():])

    hashed = _HASH_EPISODE.search(cleaned)
    if hashed and not _is_unlikely_episode(hashed.group(1)):
        return _format_episode_number(hashed.group(1)), _clean_text(cleaned[hashed.end():])

    if bracket_ep:
        return bracket_ep, ""

    dash = _DASH_EPISODE.search(cleaned)
    if dash and not _is_unlikely_episode(dash.group(1)):
        return _format_episode_number(dash.group(1)), _clean_text(cleaned[dash.end():])

    lead = _LEADING_EPISODE.match(cleaned)
    if lead and not _is_unlikely_episode(lead.group(1)):
        return _format_episode_number(lead.group(1)), _clean_text(cleaned[lead.end():])

    trail = _TRAILING_EPISODE.search(cleaned)
    if trail and not _is_unlikely_episode(trail.group(1)):
        return _format_episode_number(trail.group(1)), ""

    return None, ""


def format_anime_episode_title(
    series: str,
    filename: str | None,
    *,
    is_single_video: bool = False,
) -> str:
    """结合规范系列名与文件名生成展示标题；单正片直接返回系列名，多集保留集数与副标题。"""
    series_clean = _clean_text(series)
    if is_single_video or not filename or not str(filename).strip():
        return series_clean
    stem = PureWindowsPath(filename).stem or PureWindowsPath(filename).name
    if not stem:
        return series_clean
    cleaned, bracket_ep = _strip_noise_brackets(stem)
    if not cleaned:
        cleaned = _clean_text(stem)

    ep, sub = _extract_episode_and_subtitle(cleaned, bracket_ep)
    if ep:
        ep_and_sub = f"{ep} - {sub}" if sub else ep
        return f"{series_clean} - {ep_and_sub}" if series_clean else ep_and_sub

    cleaned_stem = _clean_series_candidate(cleaned)
    if not cleaned_stem:
        return series_clean
    if series_clean and _normalize_bilingual_key(cleaned_stem) == _normalize_bilingual_key(series_clean):
        return series_clean
    return f"{series_clean} - {cleaned_stem}" if series_clean else cleaned_stem


def classify_anime_folder_videos(videos: list[dict]) -> tuple[list[int], list[int]]:
    """区分动漫目录中的正片与花絮/推广短视频，并保护短集泡面番与至少一条主视频。"""
    if not videos:
        return [], []

    main_ids: list[int] = []
    extra_ids: list[int] = []
    remaining: list[dict] = []

    for item in videos:
        vid = int(item["id"])
        name = item.get("name") or PureWindowsPath(item.get("path") or "").name
        if is_anime_extra_filename(name):
            extra_ids.append(vid)
        else:
            remaining.append(item)

    long_durations = [
        float(item["duration"])
        for item in remaining
        if item.get("duration") is not None and float(item["duration"]) >= 600
    ]
    if long_durations:
        ref_dur = statistics.median(long_durations)
        for item in remaining:
            vid = int(item["id"])
            dur = item.get("duration")
            if dur is not None and 0 < float(dur) < 180:
                extra_ids.append(vid)
            elif dur is not None and 0 < float(dur) < 240 and float(dur) * 4 < ref_dur:
                extra_ids.append(vid)
            else:
                main_ids.append(vid)
    else:
        for item in remaining:
            main_ids.append(int(item["id"]))

    if not main_ids and videos:
        best = max(
            videos,
            key=lambda item: (float(item.get("duration") or 0), int(item.get("size") or 0)),
        )
        best_id = int(best["id"])
        main_ids = [best_id]
        extra_ids = [eid for eid in extra_ids if eid != best_id]

    return main_ids, extra_ids
