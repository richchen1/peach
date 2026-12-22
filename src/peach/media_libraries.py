"""媒体库按持久身份分组，来源与挂载归存储根目录。"""
from . import media_identity

LIBRARY_ICONS = frozenset({"hard-drive", "database", "heart", "star", "tags", "115", "pikpak",
                         "heart-hand", "flame", "cherry", "gem", "crown", "shirt", "footprints",
                         "flower", "venetian-mask", "hand", "bed-double", "moon", "sparkles", "camera", "video",
                         "lollipop", "candy", "banana", "droplets", "venus", "mars", "venus-and-mars",
                         "ribbon", "graduation-cap", "stethoscope", "glasses", "rabbit", "paw-print", "dumbbell",
                         "bath", "key-round", "wine", "cigarette", "film", "image", "gamepad-2"})


def libraries(config):
    catalog, stored = media_identity.catalog(config)
    groups = {}
    for root_id, root in stored.items():
        groups.setdefault(root["library_id"], []).append({**root, "root_id": root_id})
    return [{"id": key, "name": catalog[key]["name"], "roots": roots,
             "icon": catalog[key].get("icon") if catalog[key].get("icon") in LIBRARY_ICONS else (
                 roots[0]["location"] if len({item["location"] for item in roots}) == 1 else "database"),
             "color": catalog[key].get("color", ""),
             "content_type": media_identity.library_content_type(catalog[key]),
             "policy": catalog[key].get("policy", "") or "auto",
             "stages": sorted(media_identity.library_stages(catalog[key]), key=media_identity.STAGES.index)}
            for key, roots in groups.items()]


def content_type_for_path(config, path) -> str:
    """按作品账本路径查所属媒体库的内容类型；未命中已配置根目录时返回 `default`。"""
    if not path or config is None or not isinstance(getattr(config, "locations", None), dict):
        return "default"
    from .platform import resolve_root
    location, index, _tail = resolve_root(path, config.locations)
    if location is None:
        return "default"
    by_root = media_identity.content_types_by_root(config)
    return by_root.get(media_identity.path_key(config.locations[location][index]), "default")


def is_anime_path(config, path) -> bool:
    """该账本路径是否属于动漫媒体库。"""
    return content_type_for_path(config, path) == "anime"


def is_anime_asset(config, path, name="", *, keywords=None) -> bool:
    """该资产是否属于动漫：位于动漫媒体库，或路径／文件名命中动漫关键词规则。"""
    if is_anime_path(config, path):
        return True
    from .anime_rules import DEFAULT_ANIME_KEYWORDS, matches_anime_keywords
    return matches_anime_keywords(path, name, DEFAULT_ANIME_KEYWORDS if keywords is None else keywords)


def anime_predicate(config, *, negate: bool = False, keywords=None):
    """匹配动漫媒体库根目录、命中关键词规则或带有匹配标签的资产；反向时同时排除三者。"""
    from .anime_rules import DEFAULT_ANIME_KEYWORDS, anime_keyword_sql, anime_tag_sql
    active_keywords = DEFAULT_ANIME_KEYWORDS if keywords is None else keywords
    roots = [
        (item["location"], item["root"])
        for row in libraries(config)
        if row["content_type"] == "anime"
        for item in row["roots"]
    ]
    terms: list[str] = []
    params: list[str] = []
    if roots:
        root_clause, root_params = _root_scope(roots)
        terms.append(root_clause)
        params.extend(root_params)
    kw_clause, kw_params = anime_keyword_sql(active_keywords)
    if kw_clause != "0":
        terms.append(kw_clause)
        params.extend(kw_params)
    tag_clause, tag_params = anime_tag_sql(active_keywords)
    if tag_clause != "0":
        terms.append(tag_clause)
        params.extend(tag_params)
    if not terms:
        return ("1" if negate else "0"), []
    combined = "(" + " OR ".join(terms) + ")"
    return (f"NOT {combined}" if negate else combined), params


def hentai_predicate(*, negate: bool = False, keywords=None):
    """匹配路径、文件名或标签命中里番关键词的资产；反向时同时排除三者。"""
    from .anime_rules import DEFAULT_HENTAI_KEYWORDS, anime_keyword_sql, anime_tag_sql
    active_keywords = DEFAULT_HENTAI_KEYWORDS if keywords is None else keywords
    terms: list[str] = []
    params: list[str] = []
    kw_clause, kw_params = anime_keyword_sql(active_keywords)
    if kw_clause != "0":
        terms.append(kw_clause)
        params.extend(kw_params)
    tag_clause, tag_params = anime_tag_sql(active_keywords)
    if tag_clause != "0":
        terms.append(tag_clause)
        params.extend(tag_params)
    if not terms:
        return ("1" if negate else "0"), []
    combined = "(" + " OR ".join(terms) + ")"
    return (f"NOT {combined}" if negate else combined), params


def predicate(config, library):
    """路径边界精确匹配；未知库返回空集。"""
    roots = next((row["roots"] for row in libraries(config) if row["id"] == library), [])
    return _root_scope((item["location"], item["root"]) for item in roots)


def catalog_predicate(config):
    """已配置实例的全部媒体库只包含当前根目录和在线条目。"""
    if not config.present:
        return "1", []
    roots = ((location, root) for location, paths in config.locations.items() for root in paths)
    return _root_scope(roots, include_online=True)


def _root_scope(roots, *, include_online=False):
    from .media_folders import path_predicate

    terms, params = (["a.location='online'"] if include_online else []), []
    for location, root in roots:
        clause, values = path_predicate(location, root)
        terms.append(clause)
        params.extend(values)
    return "(" + " OR ".join(terms) + ")" if terms else "0", params
