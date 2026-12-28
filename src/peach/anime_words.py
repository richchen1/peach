"""动漫与里番识别词表、技术标签正则与固定标签名。

纯内容数据文件，不含业务逻辑，供 `anime_rules`、`web_anime` 与 `web_anime_classify` 导入。
"""
from __future__ import annotations

import re

TAG_ANIME = "动漫"
TAG_HENTAI = "里番"
TAG_ZH_SUB = "中字"
TAG_NO_ZH_SUB = "无中字"
SOURCE_SUBTITLE_DETECT = "scan:subtitle"
BANGUMI_HENTAI_TAG = "里番"
ANIME_EPISODE_PREFIX = "第"

#: 内封字幕轨道 language / title 的中文识别正则。
ZH_SUBTITLE_STREAM_PATTERN = (
    r"(?:^(?:chi|zho|zh|chs|cht|sc|tc|cmn|yue)(?:[-_][a-z0-9]+)?$|"
    r"简[体中]?|繁[体中]?|中[文字]|双语|雙語|中日|简日|繁日|简繁|繁简|chinese|mandarin|cantonese)"
)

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
    r"chs|cht|sc|tc|jpsc|jptc|gb|big5|jpn|jap|eng|sub|subs|raw|v\d+|"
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

ANIME_PART_EPISODE_PATTERN = r"(?:^|[\s._\-])([上中下]卷|[前中后後上下]篇)(?=$|[\s._\-])"

#: 资源标题中文字幕识别正则。
ANIME_CHINESE_SUB_PATTERN = (
    r"(?:简繁|繁简|双语|雙語|简日|繁日|中日|中字|中文|中文字幕|简体|簡體|繁体|繁體|"
    r"内嵌|內嵌|内封|內封|外挂|外掛|字幕|"
    r"(?<![a-z0-9])(?:chs|cht|gb|big5|sc|tc|zh-?cn|zh-?tw|zh-?hans|zh-?hant|chinese)(?![a-z0-9]))"
)

#: 动画与里番资源标题合集/全集识别正则。
ANIME_COLLECTION_PATTERN = (
    r"(?:合集|全集|总集|総集|全\s*\d{1,3}\s*[话話集卷巻部]|全\s*[一二三四五六七八九十百]+\s*[话話集卷巻部]|"
    r"全季|完结|打包|套装|BD\s*-?\s*BOX|DVD\s*-?\s*BOX|"
    r"(?:^|[\[\s(\-_])0?1\s*[-~～]\s*(?:0?[2-9]|[1-9]\d{1,2})(?:$|[\]\s)\-_话話集卷巻eE])|"
    r"\b(?:vol\.?|ep\.?|ova)\s*0?1\s*[-~～]\s*(?:0?[2-9]|[1-9]\d{1,2})\b|"
    r"\b(?:batch|pack|complete(?:\s+series|\s+collection)?|collection|all\s+episodes)\b)"
)

#: AniList 最新里番分组的固定多语标签（对齐 Bangumi 每日放送表数据结构）。
HENTAI_RECENT_DAY_LABELS = {
    "en": "Recent",
    "cn": "最新里番（AniList）",
    "ja": "新作",
}

#: 剥离技术括号后仍属于通用分类/容器的目录名正则（不应作为作品系列名）。
ANIME_GENERIC_FOLDER_PATTERN = re.compile(
    r"^(?:"
    r"\d{4}(?:\s*年(?:\s*\d{1,2}\s*月)?)?(?:\s*(?:新番|动画|動畫|动漫|動漫|里番|裏番|合集|全集))?|"
    r"\d{4}[-_.]\d{1,2}(?:[-_.]\d{1,2})?(?:\s*(?:新番|动画|動畫|动漫|動漫|里番|裏番|合集|全集))?|"
    r"\d{1,2}\s*月(?:\s*新番)?|"
    r"(?:season|series)\s*\d{1,2}|s\d{1,2}|"
    r"第\s*(?:\d{1,2}|[一二三四五六七八九十]+)\s*[季期部]|"
    r"(?:动漫|動漫|动画|動畫|里番|裏番|里蕃|裏蕃|新番|动画片|動畫片)(?:\s*(?:合集|全集|连载|連載|完结|完結))?|"
    r"anime|hentai|hanime|downloads?|下载|下載|合集|全集|新番|连载|連載|完结|完結|"
    r"ova|oad|sp|specials?|extras?|bonuses?|bonus|ncop|nced|pv|cm|menu|"
    r"movies?|films?|剧场版|劇場版|tv|bd|bdrip|web|web-?dl|raws?|"
    r"视频|視頻|影片|正片|特典|花絮|预告|預告|other|misc|temp|tmp|new\s*folder|新建文件夹|新建資料夾"
    r")$",
    re.I,
)

#: 非正片花絮/预告/广告视频文件名正则（按词/分隔符/括号边界匹配，避免误伤正常片名）。
ANIME_EXTRA_VIDEO_PATTERN = re.compile(
    r"(?:"
    r"(?<![a-z0-9])(?:ncop|nced|op|ed|pv|cm|menu)\d*(?:v\d+)?(?![a-z0-9])|"
    r"(?<![a-z0-9])(?:preview|trailer|sample|promo|teasers?|creditless|opening|ending)(?![a-z0-9])|"
    r"(?:^|[\s._\-\[\]()【】（）])(?:预告片?|預告片?|宣传片?|宣傳片?|片头|片頭|片尾|试看版?|試看版?|菜单|菜單|广告|廣告|特报|特報|映像特典)(?=$|[\s._\-\[\]()【】（）])"
    r")",
    re.I,
)

#: 推广域名附件正则（与 `junk.PROMO_DOMAIN` 同源，避免循环导入）。
ANIME_PROMO_DOMAIN_PATTERN = re.compile(
    r"(?:https?://)?(?:www\.)?[\w-]{2,}\.(?:com|net|me|la|xyz|cc|tv|top|vip|club|"
    r"info|org|pw|cn|app|site|online|shop|fun|live|co)(?![a-z0-9])",
    re.I,
)
