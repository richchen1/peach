"""动漫与里番识别词表、技术标签正则与固定标签名。

纯内容数据文件，不含业务逻辑，供 `anime_rules`、`web_anime` 与 `web_anime_classify` 导入。
"""
from __future__ import annotations

TAG_ANIME = "动漫"
TAG_HENTAI = "里番"
BANGUMI_HENTAI_TAG = "里番"
ANIME_EPISODE_PREFIX = "第"

#: 共享媒体库下按路径或文件名自动识别为动漫的默认关键词（不区分大小写）。
DEFAULT_ANIME_KEYWORDS: tuple[str, ...] = (
    "anime", "hentai", "hanime", "动漫", "動漫", "动画", "動畫",
    "里番", "裏番", "3d动画", "3d動畫", "[ani]", "【ani】",
)

#: 区分「里番」与普通「动漫」馆藏的默认关键词（路径、文件名或标签命中任一项归入里番馆藏）。
DEFAULT_HENTAI_KEYWORDS: tuple[str, ...] = (
    "hentai", "hanime", "里番", "裏番", "里蕃", "裏蕃", "18禁动画", "成人动画",
)

#: 动漫文件名括号内的字幕与压制技术标记正则。
ANIME_TECH_TAG_PATTERN = (
    r"^(?:"
    r"\d{3,4}[pi]|4k|2k|uhd|fhd|hd|sd|"
    r"x264|x265|h\.?264|h\.?265|hevc|avc|av1|vp9|10bit|8bit|hi10p?|hdr\d*|dv|"
    r"aac|flac|ac3|eac3|dts|opus|mp3|alac|"
    r"bdrip|bd|blu-?ray|web-?dl|webrip|dvdrip|tvrip|remux|raws?|"
    r"chs|cht|gb|big5|jpn|jap|eng|sub|subs|raw|v\d+|"
    r"简[体中]?|繁[体中]?|双语|简日|繁日|简繁|中日|中字|内嵌|内封|外挂|特效|字幕|无修|无码|未删减|合集|全集|完结|"
    r"60fps|30fps|baha|bilibili|netflix|crunchyroll|amzn|"
    r"[0-9a-f]{8}"
    r")$"
)

ANIME_CJK_EPISODE_PATTERN = (
    r"(?:^|[\s._\-])第\s*(\d{1,3}(?:\.\d+)?)\s*([集话話回期卷部])(?=$|[\s._\-]|[^\d])"
)

ANIME_PURE_EPISODE_PATTERN = (
    r"^(?:第\s*)?(?:(OVA|OAD|SP|EP|E|Vol)\.?\s*)?(\d{1,3}(?:\.\d+)?)(?:v\d+)?\s*([集话話回])?$"
)

#: 资源标题中文字幕识别正则。
ANIME_CHINESE_SUB_PATTERN = (
    r"(?:简繁|繁简|双语|雙語|简日|繁日|中日|中字|中文|中文字幕|简体|簡體|繁体|繁體|"
    r"内嵌|內嵌|内封|內封|外挂|外掛|字幕|"
    r"(?<![a-z0-9])(?:chs|cht|gb|big5|sc|tc|zh-?cn|zh-?tw|zh-?hans|zh-?hant|chinese)(?![a-z0-9]))"
)

#: AniList 最新里番分组的固定多语标签（对齐 Bangumi 每日放送表数据结构）。
HENTAI_RECENT_DAY_LABELS = {
    "en": "Recent",
    "cn": "最新里番（AniList）",
    "ja": "新作",
}
