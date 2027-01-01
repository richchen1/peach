"""稳定 JSON 契约的路由表：路径 → 处理器，以及只读端的放行清单。

前端只认这三张表。它们单独成一个模块，是为了让「加一个端点」变成一处改动：
处理器写在自己的域模块里，在这里登记一行。域模块通过 `_lazy` 在首次请求时按需
导入，启动期不再一次性把几十个域模块与它们的依赖拉进常驻内存。

`READ_ONLY_POST_ROUTES` 是这里最容易出事的一张表：写入端闸门管的是账本分叉，
而有些 POST 只是因为要带请求体才用 POST，根本不碰账本。漏登记的表现是用户在
只读端点某个按钮直接吃 409。
"""
from __future__ import annotations

import importlib
from contextlib import nullcontext
from typing import Any

from .web_state import WebContract, path_version, revision_snapshot

_LAZY_CACHE: dict[tuple[str, str], Any] = {}

#: 供外部兼容读取或 `unittest.mock.patch("peach.web_router.<name>")` 使用的按需导出表。
_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    "MAX_SUGGESTIONS": (".follow_discovery", "MAX_SUGGESTIONS"),
    "MAX_TERM_LENGTH": (".follow_discovery", "MAX_TERM_LENGTH"),
    "candidate_root_version": (".review_csv", "candidate_root_version"),
    "history_source_count": (".taste_history", "history_source_count"),
    "CATALOG_ANY_FIELDS": (".web_catalog", "CATALOG_ANY_FIELDS"),
    "FACETS_TABLES": (".web_catalog", "FACETS_TABLES"),
    "catalog_filter": (".web_catalog", "catalog_filter"),
    "catalog_root_predicate": (".web_catalog", "catalog_root_predicate"),
    "column_page": (".web_catalog", "column_page"),
    "q_item": (".web_catalog", "q_item"),
    "q_facets": (".web_catalog", "q_facets"),
    "q_related": (".web_catalog", "q_related"),
    "q_tops": (".web_catalog", "q_tops"),
    "q_ads": (".web_batch", "q_ads"),
    "w_empty_trash": (".web_batch", "w_empty_trash"),
    "FEED_SHAPE_TABLES": (".web_entity", "FEED_SHAPE_TABLES"),
    "SUGGEST_GROUP_LIMIT": (".web_entity", "SUGGEST_GROUP_LIMIT"),
    "SUGGEST_KIND_LIMIT": (".web_entity", "SUGGEST_KIND_LIMIT"),
    "entity_shape_feed": (".web_entity", "entity_shape_feed"),
    "entity_shape_rest": (".web_entity", "entity_shape_rest"),
    "entity_shapes": (".web_entity", "entity_shapes"),
    "q_index": (".web_entity", "q_index"),
    "q_suggest": (".web_entity", "q_suggest"),
    "suggest_kinds": (".web_entity", "suggest_kinds"),
    "q_follow_credentials": (".web_follow", "q_follow_credentials"),
    "q_follow_suggest": (".web_follow", "q_follow_suggest"),
    "REVIEW_TABLES": (".web_review", "REVIEW_TABLES"),
    "q_review": (".web_review", "q_review"),
    "q_review_counts": (".web_review", "q_review_counts"),
    "q_scraping": (".web_scraping", "q_scraping"),
    "q_search_history": (".web_stats", "q_search_history"),
    "q_stats": (".web_stats", "q_stats"),
    "taste_snapshot": (".web_stats", "taste_snapshot"),
}


def _resolve(module: str, attr: str, *, local_name: str | None = None) -> Any:
    """按需导入 `module.attr` 并缓存；若测试在模块上 patch 了同名符号则优先使用。"""
    if local_name is not None and local_name in globals():
        return globals()[local_name]
    key = (module, attr)
    cached = _LAZY_CACHE.get(key)
    if cached is not None:
        return cached
    target = getattr(importlib.import_module(module, __package__), attr)
    _LAZY_CACHE[key] = target
    return target


class _LazyRef:
    """路由表里的惰性处理器占位符，首次按路径取值时解析成真实函数对象。"""

    __slots__ = ("module", "attr")

    def __init__(self, module: str, attr: str):
        self.module = module
        self.attr = attr

    def resolve(self) -> Any:
        return _resolve(self.module, self.attr, local_name=self.attr)

    def __call__(self, contract, args):
        return self.resolve()(contract, args)


class _LazyHandlerDict(dict):
    """按需解析处理器函数的路由表。

    `in`、`keys()`、`len()`、`set()` 都不触发域模块导入；通过 `__getitem__` / `get()`
    取到某条路径时才解析出真正的函数对象，保留 `GET_HANDLERS[p] is mod.fn` 身份断言。
    """

    def __getitem__(self, key):
        value = super().__getitem__(key)
        if isinstance(value, _LazyRef):
            resolved = value.resolve()
            if value.attr not in globals():
                super().__setitem__(key, resolved)
            return resolved
        return value

    def get(self, key, default=None):
        if key not in self:
            return default
        return self[key]

    def items(self):
        return [(key, self[key]) for key in self.keys()]

    def values(self):
        return [self[key] for key in self.keys()]

    def copy(self):
        return _LazyHandlerDict(dict.items(self))


def _lazy(module: str, attr: str) -> _LazyRef:
    """返回首次访问或调用时才导入域模块的占位符。"""
    return _LazyRef(module, attr)


def __getattr__(name: str) -> Any:
    target = _LAZY_EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    return _resolve(target[0], target[1])


def __dir__() -> list[str]:
    return sorted({*globals(), *_LAZY_EXPORTS})


class ContractRouteNotFound(KeyError):
    """The stable JSON contract has no handler for this path."""


def _get_item(contract, args):
    return _resolve(".web_catalog", "q_item", local_name="q_item")(contract, int(args["id"]))


def _get_index(contract, args):
    return _resolve(".web_entity", "q_index", local_name="q_index")(
        contract,
        args.get("kind", "tags"),
        args.get("q", ""),
        min(max(int(args.get("limit", "180")), 1), 600),
        max(int(args.get("offset", "0")), 0),
        args.get("category", ""),
        args.get("sort", ""),
    )


def _get_stats(contract, _args):
    # 账本那一段在 `q_stats` 里按版本缓存，存储卷每次现量。
    return _resolve(".web_stats", "q_stats", local_name="q_stats")(contract)


def _get_tops(contract, args):
    n = min(int(args.get("n", "28")), 60)
    jav = args.get("jav") == "1"
    seed = str(args.get("seed", ""))[:32]
    state = str(args.get("state", ""))
    # 横滚续接一页一页地要，页号必须进缓存键：不进的话第二页拿回的是第一页的答案。
    page = max(int(args.get("page", "0")), 0)
    folders = {key: args[key] for key in ('folder', 'folder_recursive') if args.get(key)}
    q_tops = _resolve(".web_catalog", "q_tops", local_name="q_tops")
    return contract.cached(
        f"tops{n}p{page}{'-jav' if jav else ''}:{seed}:{state}:{sorted(folders.items())}",
        lambda: q_tops(contract, n, jav=jav, seed=seed, state=state, page=page, filters=folders),
    )


def _get_ads(contract, args):
    return _resolve(".web_batch", "q_ads", local_name="q_ads")(
        contract,
        min(int(args.get("limit", "60")), 200),
        max(int(args.get("offset", "0")), 0),
        args.get("kind", ""),
        args.get("status", "pending"),
        args.get("column_filters"),
    )


#: `/api/related` 确定不读的账本表：订阅新作、复核结论，以及在线播放心跳、播放记录与搜索历史
#: 这几张高频写的表。其余表一律算进版本：推荐卡要的出镜者、关注卡、下载来源散在好几处，
#: 漏一张，那张表变了之后就一直回旧结果。
RELATED_UNREAD_TABLES = ("feed_source", "feed_item", "feed_discovery", "feed_discovery_entity",
                         "review_decision", "review_decision_history", "genre_decision",
                         "follow_playback", "activity_event", "search_history")


def _get_related(contract, args):
    """相关推荐走 LRU 缓存：打分是纯 Python 对几千个候选做 MMR，一次几百毫秒。

    每打开一次资料页都现算太贵，而结果只读不写。键跟着浏览过的资产走、键空间不封闭，
    所以用 `cached_lru()`；按读到的账本表版本与图片目录版本核验，不随每次提交清空：
    后台任务每几秒提交一次时，按提交清空的缓存存不住，几百毫秒的打分也写不回去。
    键里带上 limit——同一个资产要不同条数就是不同结果。
    """
    asset_id = int(args["id"])
    limit = min(int(args.get("limit", "24")), 60)
    artwork = tuple(path_version(root) for root in (
        contract.cover_root, contract.avatar_root, contract.logo_root, contract.poster_root))
    q_related = _resolve(".web_catalog", "q_related", local_name="q_related")
    return contract.cached_lru(
        f"related:{asset_id}:{limit}", lambda: q_related(contract, asset_id, limit),
        tables=contract.ledger_tables_except(RELATED_UNREAD_TABLES), inputs=artwork)


#: 按账本版本缓存的筛选项口径：状态页与取值有限的几组筛选。
FACET_STATES = frozenset({"", "fresh", "played", "flagged", "later"})
FACET_ENUM_FILTERS = frozenset({"loc", "len", "orient", "region", "exclude_vertical", "thumb", "library"})


def _get_facets(contract, args):
    from . import media_libraries, settings_file

    catalog_any_fields = _resolve(".web_catalog", "CATALOG_ANY_FIELDS", local_name="CATALOG_ANY_FIELDS")
    facets_tables = _resolve(".web_catalog", "FACETS_TABLES", local_name="FACETS_TABLES")
    catalog_root_predicate = _resolve(
        ".web_catalog", "catalog_root_predicate", local_name="catalog_root_predicate")
    column_page = _resolve(".web_catalog", "column_page", local_name="column_page")
    q_facets = _resolve(".web_catalog", "q_facets", local_name="q_facets")

    jav = args.get("jav") == "1"
    column = str(args.get("column", ""))
    scope_kind = str(args.get("scope_kind", ""))
    scope_name = str(args.get("scope_name", ""))
    asset_id = int(args["id"]) if args.get("id") else None
    state = str(args.get("state", ""))
    scope_key = f"{scope_kind}:{scope_name}:{asset_id or ''}:{state}:{column}"
    filters = {key: args[key] for key in (
        'loc', 'creator', 'performer', 'studio', 'series', 'agency', 'tag', 'tag_match',
        'len', 'dur_min', 'dur_max', 'orient', 'region', 'exclude_vertical', 'q', 'thumb',
        'library', 'folder', 'folder_recursive', 'year', 'owner', 'column_filters', 'translation_missing',
        *(field + '_any' for field in catalog_any_fields),
    ) if args.get(key)}
    if not filters.get("tag"):
        filters.pop("tag_match", None)
    scope_key += repr(sorted(filters.items()))
    column_query, column_offset, column_limit = column_page(args) if column else ('', 0, 24)
    scope_key += repr((column_query, column_offset, column_limit)) if column else ''
    compute = lambda: q_facets(  # noqa: E731
        contract,
        jav=jav, scope_kind=scope_kind, scope_name=scope_name, asset_id=asset_id,
        state=state, filters=filters if column else filters or None, column=column, column_query=column_query,
        column_offset=column_offset, column_limit=column_limit,
    )
    # 首页与侧栏几组枚举筛选（来源、时长、画幅、产地、媒体库）的组合有限，按账本版本缓存；
    # 实体、详情、搜索词、标签与时长区间的键空间不封闭，照旧走 TTL 缓存。
    if 'library' in filters:
        library = repr(media_libraries.predicate(settings_file.active(), filters['library']))
    elif state != 'trash' and asset_id is None:
        library = repr(catalog_root_predicate(contract))
    else:
        library = ''
    if column:
        return contract.cached_lru(f"column-facets{'-jav' if jav else ''}:{scope_key}:{library}", compute)
    if (not (scope_kind or scope_name or asset_id is not None) and state in FACET_STATES
            and set(filters) <= FACET_ENUM_FILTERS):
        return contract.cached_until_changed(
            f"facets{'-jav' if jav else ''}:{scope_key}:{library}", compute, tables=facets_tables)
    return contract.cached(f"facets{'-jav' if jav else ''}:{scope_key}:{library}", compute)


def _get_suggest(contract, args):
    """搜索栏每敲一下就来一次，所以走 LRU：键是用户输入，键空间不封闭。

    键里带上 limit 与 kind——同一段输入要不同条数、不同种类就是不同结果。写路径调
    `cache_bust()` 时它跟着一起作废，补全不会在新片入库后还给出旧的一批。
    """
    suggest_group_limit = _resolve(".web_entity", "SUGGEST_GROUP_LIMIT", local_name="SUGGEST_GROUP_LIMIT")
    suggest_kind_limit = _resolve(".web_entity", "SUGGEST_KIND_LIMIT", local_name="SUGGEST_KIND_LIMIT")
    suggest_kinds = _resolve(".web_entity", "suggest_kinds", local_name="suggest_kinds")
    q_suggest = _resolve(".web_entity", "q_suggest", local_name="q_suggest")

    query = str(args.get("q") or "").strip()[:64]
    limit = min(max(int(args.get("limit", str(suggest_group_limit))), 1), suggest_kind_limit)
    kinds = suggest_kinds(args.get("kind", ""))
    if not query:
        return q_suggest(contract, "")
    return contract.cached_lru(
        f"suggest:{limit}:{','.join(kinds)}:{query}",
        lambda: q_suggest(contract, query, limit, kinds))


def _get_follow_suggest(contract, args):
    """关注添加框的建议，同样每敲一下来一次，同样走 LRU。

    这一路会打一次 rule34.xxx 的公开补全，缓存住的正是它：退格再敲回同一段前缀
    不该让站点多挨一枪。
    """
    max_suggestions = _resolve(".follow_discovery", "MAX_SUGGESTIONS", local_name="MAX_SUGGESTIONS")
    max_term_length = _resolve(".follow_discovery", "MAX_TERM_LENGTH", local_name="MAX_TERM_LENGTH")
    q_follow_suggest = _resolve(".web_follow", "q_follow_suggest", local_name="q_follow_suggest")

    query = str(args.get("q") or "").strip()[:max_term_length]
    try:
        limit = min(max(int(args.get("limit", str(max_suggestions))), 1),
                    max_suggestions * 2)
    except (TypeError, ValueError):
        limit = max_suggestions
    if not query:
        return {"q": "", "groups": []}
    return contract.cached_lru(
        f"follow-suggest:{limit}:{query}",
        lambda: q_follow_suggest(contract, query, limit))


def _get_search_history(contract, args):
    return _resolve(".web_stats", "q_search_history", local_name="q_search_history")(
        contract, int(args.get("limit", "10")))


def _get_taste(contract, args):
    return _resolve(".web_stats", "taste_snapshot", local_name="taste_snapshot")(
        contract, str(args.get("window") or "all"), retry=str(args.get("retry") or "") == "1")


def _get_review(contract, args):
    if str(args.get("counts") or "") in {"1", "true"}:
        return _resolve(".web_review", "q_review_counts", local_name="q_review_counts")(contract)
    # 账本之外，复核读三处磁盘：抓取脚本写的候选 CSV、卡片封面徽章用的封面目录、
    # 创作者头像与取景用的头像目录。
    candidate_root_version = _resolve(
        ".review_csv", "candidate_root_version", local_name="candidate_root_version")
    review_tables = _resolve(".web_review", "REVIEW_TABLES", local_name="REVIEW_TABLES")
    q_review = _resolve(".web_review", "q_review", local_name="q_review")
    payload = contract.cached_until_changed(
        "review", lambda: q_review(contract),
        candidate_root_version(contract.candidate_root),
        path_version(contract.cover_root), path_version(contract.avatar_root),
        tables=review_tables)
    return payload


def _get_entity_shapes(contract, _args):
    # 每一页开头都要这一份（骨架照它留位），全部来自账本，账本不变就一直用同一份。后台采集每几秒
    # 写一次订阅表，只让新作那一小份跟着重算；其余部分按订阅表以外的表失效。
    feed_shape_tables = _resolve(".web_entity", "FEED_SHAPE_TABLES", local_name="FEED_SHAPE_TABLES")
    entity_shape_rest = _resolve(".web_entity", "entity_shape_rest", local_name="entity_shape_rest")
    entity_shape_feed = _resolve(".web_entity", "entity_shape_feed", local_name="entity_shape_feed")
    entity_shapes = _resolve(".web_entity", "entity_shapes", local_name="entity_shapes")
    rest = contract.cached_until_changed(
        "entity-shapes", lambda: entity_shape_rest(contract),
        tables=contract.ledger_tables_except(feed_shape_tables))
    feed = contract.cached_until_changed("entity-shapes-feed", lambda: entity_shape_feed(contract))
    return entity_shapes(rest, feed)


#: 安装教程每一项只读这几个字段。载荷形状由 `test_post_setup_tutorial_only_carries_progress_counts`
#: 钉住：多带一个字段就是又把明细搬回来了。
POST_SETUP_SCRAPING_FIELDS = ("source", "accepts_cookie", "cookie_saved")
POST_SETUP_CREDENTIAL_FIELDS = ("provider", "requirement", "present", "missing")


def _post_setup_tutorial_progress(contract):
    """六项进度各自只算一个读数，不带明细。

    首页右下角那张卡要的是「导入了几项、哪几个来源存了凭证、有没有历史、关注开了几个、
    凭证齐不齐、还剩几条复核」。整份口味分析、完整关注列表和每条候选的全文都与它无关，
    实测那一套在真实馆藏上要二十多秒、三百多 KB，而这里几条 COUNT 与几列投影不到半秒。
    复核条数仍取自复核页的同一份缓存：那一栏的数字必须和 `/review` 页上的一致，口径只能有一份。
    """
    catalog_filter = _resolve(".web_catalog", "catalog_filter", local_name="catalog_filter")
    q_scraping = _resolve(".web_scraping", "q_scraping", local_name="q_scraping")
    history_source_count = _resolve(
        ".taste_history", "history_source_count", local_name="history_source_count")
    q_follow_credentials = _resolve(
        ".web_follow", "q_follow_credentials", local_name="q_follow_credentials")

    where, params = catalog_filter(contract, {})
    with contract.read_connection() as connection:
        total = connection.execute(
            "SELECT count(*) FROM asset a WHERE " + " AND ".join(where), params).fetchone()[0]
        follow_sources = [
            {"provider": row[0], "enabled": bool(row[1])}
            for row in connection.execute("SELECT provider,enabled FROM follow_source")]
    return {
        "library": {"total": int(total)},
        "scraping": {"sources": [{key: source[key] for key in POST_SETUP_SCRAPING_FIELDS}
                                 for source in q_scraping(contract, {})["sources"]]},
        "taste": {"history_sources": history_source_count(contract.taste_history_store)},
        "follow": {"sources": follow_sources},
        "credentials": {"providers": [{key: row[key] for key in POST_SETUP_CREDENTIAL_FIELDS}
                                      for row in q_follow_credentials(contract, {})["providers"]]},
        "review": {"counts": _get_review(contract, {"counts": "1"})["counts"]},
    }


def _get_post_setup_tutorial(contract, _args):
    """一次给安装教程六项进度读数，避免遗留首页重新接管 React 口味页的契约。

    教程卡跟着每次路由切换重新取数；走聚合缓存之后，连着点几页只算一次，账本一提交
    就失效，所以读到的仍然是当下的进度。
    """
    return contract.cached("post-setup-tutorial", lambda: _post_setup_tutorial_progress(contract))


def _post_empty_trash(contract, _body):
    return _resolve(".web_batch", "w_empty_trash", local_name="w_empty_trash")(contract)


def _post_face_models(contract, _body):
    """活动中心「立即重试」：后台开一轮取人脸模型，进度与结果看 `/api/tasks`。"""
    from . import face_models
    return contract.face_models_job.start_result(face_models.download_all)


GET_HANDLERS = _LazyHandlerDict({
    "/api/tag-management": _lazy(".web_tags", "q_tag_management"),
    "/api/media-processing": _lazy(".web_timeline_thumbnails", "q_media_processing"),
    "/api/folders": _lazy(".web_folders", "q_folders"),
    "/api/media-directory": _lazy(".web_media_directory", "q_media_directory"),
    "/api/media-directory/trash": _lazy(".web_file_browser", "q_file_browser_trash"),
    "/api/tasks": _lazy(".web_tasks", "q_tasks"),
    "/api/result-updates": _lazy(".web_tasks", "q_result_updates"),
    "/api/downloads": _lazy(".web_downloads", "q_downloads"),
    "/api/resources/search": _lazy(".web_resource_search", "q_resource_search"),
    "/api/jav/detail": _lazy(".web_jav_detail", "q_jav_detail"),
    "/api/jav/reviews": _lazy(".web_jav_detail", "q_jav_reviews"),
    "/api/jav/resources": _lazy(".web_jav_detail", "q_jav_resources"),
    "/api/jav/discoveries": _lazy(".web_jav_discovery", "q_jav_discoveries"),
    "/api/jav/discoveries/metadata": _lazy(".web_jav_discovery", "q_jav_discovery_metadata"),
    "/api/jav/releases": _lazy(".web_jav_discovery", "q_jav_releases"),
    "/api/jav/catalog": _lazy(".web_jav_catalog", "q_jav_catalog"),
    "/api/taste/signals": _lazy(".taste_browsing", "q_taste_signals"),
    "/api/library-processing": _lazy(".web_library_processing", "q_library_processing"),
    "/api/library-processing/issues": _lazy(".web_library_processing", "q_library_processing_issues"),
    "/api/thumbnail-jobs": _lazy(".web_timeline_thumbnails", "q_thumbnail_jobs"),
    "/api/timeline": _lazy(".web_timeline_thumbnails", "q_timeline"),
    "/api/scraping": _lazy(".web_scraping", "q_scraping"),
    "/api/scraping/cover": lambda contract, args: contract.scraping_cover_job.snapshot() or {"status": "idle"},
    "/api/scraping/amane-bridge": _lazy(".web_scraping", "q_scraping_amane_bridge"),
    "/api/scraping/check-all": lambda contract, args: contract.source_check_job.snapshot() or {"status": "idle"},
    "/api/settings": _lazy(".web_settings", "q_settings"),
    "/api/library-shortcuts": _lazy(".web_library_shortcuts", "q_library_shortcuts"),
    "/api/library-shortcuts/queue": _lazy(".web_library_shortcuts", "q_filter_queue"),
    "/api/tutorial-progress": _lazy(".web_tutorial", "q_tutorial_progress"),
    "/api/feeds": _lazy(".web_feeds", "q_feeds"),
    "/api/feeds/check": _lazy(".web_feeds", "q_feed_check"),
    "/api/feeds/discoveries": _lazy(".web_feeds", "q_feed_discoveries"),
    "/api/feeds/lookup": _lazy(".web_feeds", "q_feed_lookup"),
    "/api/feeds/suggest": _lazy(".web_feeds", "q_feed_suggest"),
    "/api/feeds/schedule": _lazy(".web_feeds", "q_feed_schedule"),
    "/api/follow": _lazy(".web_follow", "q_follow"),
    "/api/follow/credentials": _lazy(".web_follow", "q_follow_credentials"),
    "/api/follow/tags": _lazy(".web_follow", "q_follow_tags"),
    "/api/follow/authors": _lazy(".web_follow", "q_follow_authors"),
    "/api/follow/schedule": _lazy(".web_follow", "q_follow_schedule"),
    "/api/follow/check": _lazy(".web_follow", "q_follow_check"),
    "/api/follow/suggest": _get_follow_suggest,
    "/api/follow/resolve": lambda contract, args: contract.follow_resolve_job.snapshot() or {"status": "idle"},
    "/api/taste/refresh": lambda contract, args: contract.taste_refresh_job.snapshot() or {"status": "idle"},
    "/api/links/prune": lambda contract, args: contract.link_prune_job.snapshot() or {"status": "idle"},
    "/api/resource-sync/apply": lambda contract, args: contract.resource_apply_job.snapshot() or {"status": "idle"},
    "/api/media-repair": _lazy(".web_media_repair", "q_media_repair"),
    "/api/demosaic/settings": _lazy(".web_demosaic", "q_demosaic_settings"),
    "/api/demosaic/jobs": _lazy(".web_demosaic", "q_demosaic_jobs"),
    "/api/orphan-records": _lazy(".web_orphan_records", "q_orphan_records"),
    "/api/organize": _lazy(".web_organize", "q_organize"),
    "/api/organize/example": _lazy(".web_organize", "q_organize_example"),
    "/api/items": _lazy(".web_catalog", "q_items"),
    "/api/catalog-membership/videos": _lazy(".web_catalog_membership", "q_catalog_assignment_videos"),
    "/api/item": _get_item,
    "/api/parts": _lazy(".web_catalog", "q_parts"),
    "/api/editions": _lazy(".web_catalog", "q_editions"),
    "/api/entity": _lazy(".web_entity", "q_entity"),
    "/api/entity-merge": _lazy(".web_entity", "q_entity_merge"),
    "/api/performer/delete-plan": _lazy(".web_performer_delete", "q_performer_delete_plan"),
    "/api/entity-batch/plan": _lazy(".web_entity_batch", "q_entity_batch_plan"),
    "/api/performer/delete-candidates": _lazy(".web_performer_delete", "q_performer_delete_candidates"),
    "/api/entity/shapes": _get_entity_shapes,
    "/api/entity/latest": _lazy(".web_entity", "q_entity_latest"),
    "/api/links": _lazy(".web_links", "w_links"),
    "/api/photos": _lazy(".web_entity", "q_entity_photos"),
    "/api/photo-set": _lazy(".web_entity", "q_photo_set"),
    "/api/index": _get_index,
    "/api/duplicates": _lazy(".web_batch", "q_duplicates"),
    "/api/quality-goals": _lazy(".web_stats", "q_quality_goals"),
    "/api/wants": _lazy(".web_wants", "q_wants"),
    "/api/wants/magnets": _lazy(".web_wants", "q_want_magnets"),
    "/api/stats": _get_stats,
    "/api/stats/items": _lazy(".web_stats", "q_stats_items"),
    "/api/anime/series": _lazy(".web_catalog", "q_anime_series"),
    "/api/anime/calendar": _lazy(".web_anime", "q_anime_calendar"),
    "/api/anime/discover": _lazy(".web_anime", "q_anime_discover"),
    "/api/anime/online": _lazy(".web_anime", "q_anime_online"),
    "/api/anime/resources": _lazy(".web_anime", "q_anime_resources"),
    "/api/anime/wants": _lazy(".web_anime", "q_anime_wants"),
    "/api/anime/auto-complete": _lazy(".web_anime_complete", "q_anime_auto_complete"),
    "/api/movie/series": _lazy(".web_movie", "q_movie_series"),
    "/api/movie/releases": _lazy(".web_movie", "q_movie_releases"),
    "/api/movie/discover": _lazy(".web_movie", "q_movie_discover"),
    "/api/movie/online": _lazy(".web_movie", "q_movie_online"),
    "/api/movie/wants": _lazy(".web_movie", "q_movie_wants"),
    "/api/movie/config": _lazy(".web_movie", "q_movie_config"),
    "/api/tops": _get_tops,
    "/api/ads": _get_ads,
    "/api/related": _get_related,
    "/api/custom-metadata": _lazy(".web_custom_metadata", "q_custom_metadata"),
    "/api/playlists": _lazy(".web_playlists", "q_playlists"),
    "/api/playlist": _lazy(".web_playlists", "q_playlist"),
    "/api/facets": _get_facets,
    "/api/suggest": _get_suggest,
    "/api/search-history": _get_search_history,
    "/api/search/recommendations": _lazy(".web_search", "q_search_recommendations"),
    "/api/taste": _get_taste,
    "/api/review": _get_review,
    "/api/review/auto-landings": _lazy(".web_auto_landings", "q_auto_landings"),
    "/api/post-setup-tutorial": _get_post_setup_tutorial,
})

POST_HANDLERS = _LazyHandlerDict({
    "/api/tag-management": _lazy(".web_tags", "w_tag_management"),
    "/api/tag-management/preview": _lazy(".web_tags", "w_tag_preview"),
    "/api/media-processing": _lazy(".web_timeline_thumbnails", "w_media_processing"),
    "/api/folders/preview": _lazy(".web_folders", "w_folder_preview"),
    "/api/folders/rule": _lazy(".web_folders", "w_folder_rule"),
    "/api/downloads": _lazy(".web_downloads", "w_download_submit"),
    "/api/downloads/cancel": _lazy(".web_downloads", "w_download_cancel"),
    "/api/downloads/postprocess": _lazy(".web_downloads", "w_download_postprocess"),
    "/api/library-processing": _lazy(".web_library_processing", "w_library_processing"),
    "/api/thumbnail-jobs": _lazy(".web_timeline_thumbnails", "w_thumbnail_jobs"),
    "/api/scraping/settings": _lazy(".web_scraping", "w_scraping_settings"),
    "/api/scraping/cover": _lazy(".web_scraping", "w_scraping_cover"),
    "/api/jav/cover": _lazy(".web_jav_detail", "w_jav_cover"),
    "/api/jav/discoveries/metadata": _lazy(".web_jav_discovery", "w_jav_discovery_metadata"),
    "/api/jav/releases/metadata": _lazy(".web_jav_discovery", "w_jav_release_metadata"),
    "/api/scraping/check": _lazy(".web_scraping", "w_scraping_check"),
    "/api/scraping/check-all": _lazy(".web_scraping", "w_scraping_check_all"),
    "/api/scraping/amane-bridge/check": _lazy(".web_scraping", "w_scraping_amane_check"),
    "/api/scraping/amane-bridge/rebuild": _lazy(".web_scraping", "w_scraping_amane_rebuild"),
    "/api/feeds/check": _lazy(".web_feeds", "w_feed_check"),
    "/api/feeds/source": _lazy(".web_feeds", "w_feed_source"),
    "/api/feeds/discovery": _lazy(".web_feeds", "w_feed_discovery"),
    "/api/feeds/schedule": _lazy(".web_feeds", "w_feed_schedule"),
    "/api/feeds/schedule/run": _lazy(".web_feeds", "w_feed_schedule_run"),
    "/api/follow/check": _lazy(".web_follow", "w_follow_check"),
    "/api/follow/schedule": _lazy(".web_follow", "w_follow_schedule"),
    "/api/follow/schedule/run": _lazy(".web_follow", "w_follow_schedule_run"),
    "/api/follow/source": _lazy(".web_follow", "w_follow_source"),
    "/api/follow/author-alias": _lazy(".web_follow", "w_follow_author_alias"),
    "/api/follow/creator": _lazy(".web_follow", "w_follow_creator"),
    "/api/follow/resolve": _lazy(".web_follow", "w_follow_resolve"),
    "/api/follow/credential": _lazy(".web_follow", "w_follow_credential"),
    "/api/follow/status": _lazy(".web_follow", "w_follow_status"),
    "/api/follow/tag": _lazy(".web_follow", "w_follow_tag"),
    "/api/follow/media/hide": _lazy(".web_follow", "w_follow_media_hide"),
    "/api/follow/image-dims": _lazy(".web_follow", "w_follow_image_dims"),
    "/api/follow/save": _lazy(".web_follow", "w_follow_save"),
    "/api/follow/play": _lazy(".web_follow", "w_follow_play"),
    "/api/follow/activity": _lazy(".web_follow", "w_follow_activity"),
    "/api/activity": _lazy(".web_activity", "w_activity"),
    "/api/play": _lazy(".web_activity", "w_play"),
    "/api/feedback": _lazy(".web_activity", "w_feedback"),
    "/api/watch-later": _lazy(".web_activity", "w_watch_later"),
    "/api/custom-metadata": _lazy(".web_custom_metadata", "w_custom_metadata"),
    "/api/playlist": _lazy(".web_playlists", "w_playlist"),
    "/api/preference": _lazy(".web_activity", "w_preference"),
    "/api/quality-goal": _lazy(".web_activity", "w_quality_goal"),
    "/api/wants": _lazy(".web_wants", "w_wants"),
    "/api/anime/wants": _lazy(".web_anime", "w_anime_wants"),
    "/api/anime/auto-classify": _lazy(".web_anime_classify", "w_anime_auto_classify"),
    "/api/anime/auto-complete": _lazy(".web_anime_complete", "w_anime_auto_complete"),
    "/api/movie/wants": _lazy(".web_movie", "w_movie_wants"),
    "/api/movie/config": _lazy(".web_movie", "w_movie_config"),
    "/api/playlists/fill-covers": _lazy(".web_playlists", "w_playlist_fill_covers"),
    "/api/item-tag": _lazy(".web_catalog", "w_item_tag"),
    "/api/item-edit": _lazy(".web_item_edit", "w_item_edit"),
    "/api/catalog-membership": _lazy(".web_catalog_membership", "w_catalog_membership"),
    "/api/catalog-membership/preview": _lazy(".web_catalog_membership", "w_catalog_membership_preview"),
    "/api/batch": _lazy(".web_batch", "w_batch"),
    "/api/media-directory": _lazy(".web_file_browser", "w_file_browser"),
    "/api/ads/dispose-all": _lazy(".web_batch", "w_ads_dispose_all"),
    "/api/ads/restore-all": _lazy(".web_batch", "w_ads_restore_all"),
    "/api/search-history": _lazy(".web_stats", "w_search_history"),
    "/api/taste/refresh": _lazy(".web_stats", "w_taste_refresh"),
    "/api/taste/source": _lazy(".web_stats", "w_taste_source"),
    "/api/trash/empty": _post_empty_trash,
    "/api/organize/preview": _lazy(".web_organize", "w_organize_preview"),
    "/api/organize/apply": _lazy(".web_organize", "w_organize_apply"),
    "/api/organize/rollback": _lazy(".web_organize", "w_organize_rollback"),
    "/api/purge-missing": _lazy(".web_resource_sync", "w_purge_missing"),
    "/api/orphan-records/attach": _lazy(".web_orphan_records", "w_orphan_attach"),
    "/api/links/check": _lazy(".web_links", "w_links_check"),
    "/api/links/prune": _lazy(".web_links", "w_links_prune"),
    "/api/resource-sync/scan": _lazy(".web_resource_sync", "w_resource_sync_scan"),
    "/api/resource-sync/apply": _lazy(".web_resource_sync", "w_resource_sync_apply"),
    "/api/media-repair": _lazy(".web_media_repair", "w_media_repair"),
    "/api/demosaic/settings": _lazy(".web_demosaic", "w_demosaic_settings"),
    "/api/demosaic/enqueue": _lazy(".web_demosaic", "w_demosaic_enqueue"),
    "/api/demosaic/queue": _lazy(".web_demosaic", "w_demosaic_queue"),
    "/api/review/decision": _lazy(".web_review", "w_review_decision"),
    "/api/review/genre": _lazy(".web_review", "w_review_genre"),
    "/api/review/auto-landings/revert": _lazy(".web_auto_landings", "w_auto_landing_revert"),
    "/api/settings": _lazy(".web_settings", "w_settings"),
    "/api/library-shortcuts": _lazy(".web_library_shortcuts", "w_library_shortcuts"),
    "/api/tutorial-progress": _lazy(".web_tutorial", "w_tutorial_progress"),
    "/api/entity-name": _lazy(".web_entity", "w_entity_name"),
    "/api/performer/delete": _lazy(".web_performer_delete", "w_performer_delete"),
    "/api/entity-batch": _lazy(".web_entity_batch", "w_entity_batch"),
    "/api/entity-alias": _lazy(".web_entity", "w_entity_alias"),
    "/api/entity-merge": _lazy(".web_entity", "w_entity_merge"),
    "/api/face-models": _post_face_models,
})


#: 这些 POST 不写 ledger，只是因为要带请求体才用 POST。写入端闸门管的是账本分叉，
#: 不该拦它们——「查找」只联网、「存凭据」只写本机 secrets 文件，都不碰账本。
#: 追更的「查找」在只读端被拦成 409 是实测踩到的。
READ_ONLY_POST_ROUTES = frozenset({
    "/api/catalog-membership/preview",
    "/api/tag-management/preview",
    "/api/media-processing",
    "/api/folders/preview",
    "/api/custom-metadata",
    "/api/scraping/settings", "/api/scraping/check",
    "/api/follow/resolve", "/api/follow/credential",
    "/api/taste/refresh", "/api/taste/source", "/api/resource-sync/scan",
    "/api/links/check",
    # 修复只写 `transcode_root` 里的边车，那是本机缓存，不是账本。
    "/api/media-repair",
    # 去码设置存于 state/demosaic.json，不碰 ledger.db。
    "/api/demosaic/settings",
    # 整理的预览只出一份计划 CSV，不动文件也不改账本；执行与回滚不在这里。
    "/api/organize/preview",
    # 人脸模型存在本机 tools 目录，取一次不碰账本。
    "/api/face-models",
    # 动漫「想要」清单存于 state/anime-wants.json，不碰 ledger.db。
    "/api/anime/wants",
    # 电影「想要」清单与配置存于 state/movie-*.json，不碰 ledger.db。
    "/api/movie/wants",
    "/api/movie/config",
})
# `/api/resource-sync/apply` 不在上面：它永久删除文件已不在盘上的账本行，走的是
# `purge_assets`。检查那一步只读盘，候选留在进程内存里；它在任务中心的那一行
# 在只读端本来就不写。


#: 用户在页面上点开才发的读请求：库外详情、评论与磁链、查找资源弹层、按名字搜 JavDB 演员。
#: 用户主动打开的入口直接使用已保存会话。启用后备的后台来源先匿名取页。
ACCOUNT_ROUTES = frozenset({"/api/resources/search", "/api/jav/detail", "/api/jav/reviews", "/api/jav/resources", "/api/wants/magnets",
                            "/api/feeds/lookup", "/api/feeds/suggest", "/api/jav/catalog"})


def dispatch_api_get(contract: WebContract, path, args):
    """Dispatch the stable JSON read contract used by the current web client."""
    from .scraping_access import with_account
    try:
        handler = GET_HANDLERS[path]
    except KeyError as exc:
        raise ContractRouteNotFound(path) from exc
    with revision_snapshot(), (with_account() if path in ACCOUNT_ROUTES else nullcontext()):
        return handler(contract, args)


def dispatch_api_post(contract: WebContract, path, body):
    try:
        handler = POST_HANDLERS[path]
    except KeyError as exc:
        raise ContractRouteNotFound(path) from exc
    return handler(contract, body)
