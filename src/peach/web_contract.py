"""稳定 JSON 契约的兼容入口：只做按需再导出，不放实现。

实现已经按域拆开：状态在 `web_state`，浏览与详情在 `web_catalog`，实体资料页在
`web_entity`，数据面板在 `web_stats`，清理与批量在 `web_batch`，路由表在 `web_router`。
新代码请直接 import 那些模块。

这个文件留下来只有一个理由：`scripts/audit_related_ranker.py` 和
`scripts/detect_avatar_faces.py` 从这里取 `WebContract`／`q_related`／`face_focus`，
tests 里也有上千行按 `web_contract.X` 写的断言。改成 PEP 562 按需导出（`__getattr__`）
后，兼容路径不变，而 `import peach.web_contract` 不再急切加载全部域模块。

有一个名字**刻意没有**再导出：`platform.system_volume`。它是存储卷一节会 patch 的
对象，而拆分之后 patch 打在这个 shim 上不会有任何效果——`web_stats` 读的是它自己
模块里的名字。让 `patch.object(web_contract, "system_volume")` 当场抛 AttributeError，
比让它静默失效好。这条对所有「搬走之后要 patch 的内部名」都成立：需要 patch 就
import 真的那个模块。
"""
from __future__ import annotations

import importlib
from typing import Any

#: 导出名 → (相对模块路径, 目标属性名)。与 `__all__` 一一对应。
_EXPORTS: dict[str, tuple[str, str]] = {
    # 纯规则的再导出。新代码请直接从 catalog_rules／entities 取，这里只为既有断言留路。
    "LENGTH_TAGS": (".catalog_rules", "LENGTH_TAGS"),
    "face_focus": (".catalog_rules", "face_focus"),
    "is_jav_code": (".catalog_rules", "is_jav_code"),
    "jav_display_metadata": (".catalog_rules", "jav_display_metadata"),
    "normalise_code_key": (".catalog_rules", "normalise_code_key"),
    "ordered_multipart_items": (".catalog_rules", "ordered_multipart_items"),
    "part_marker": (".catalog_rules", "part_marker"),
    "normalize_entity_name": (".entities", "normalize_entity_name"),
    # 真相字段的字段级归属，以及写入端点的乐观并发约定。
    "EXPECTED_REVISION_FIELD": (".field_owners", "EXPECTED_REVISION_FIELD"),
    "OWNED_FIELDS": (".field_owners", "OWNED_FIELDS"),
    "RevisionConflict": (".field_owners", "RevisionConflict"),
    "parse_owners": (".field_owners", "parse_owners"),
    "write_owned_fields": (".field_owners", "write_owned_fields"),
    # 卡片上的 `poster_box` 字段。
    "PANEL_ASPECT": (".jav_poster_crop", "PANEL_ASPECT"),
    "front_panel_box": (".jav_poster_crop", "front_panel_box"),
    # 域处理器兼容再导出。
    "w_activity": (".web_activity", "w_activity"),
    "w_feedback": (".web_activity", "w_feedback"),
    "w_preference": (".web_activity", "w_preference"),
    "w_quality_goal": (".web_activity", "w_quality_goal"),
    "w_watch_later": (".web_activity", "w_watch_later"),
    "q_playlists": (".web_playlists", "q_playlists"),
    "w_playlist": (".web_playlists", "w_playlist"),
    "w_review_decision": (".web_review", "w_review_decision"),
    "w_review_genre": (".web_review", "w_review_genre"),
    "ASSET_REFERENCE_TABLES": (".personal_records", "ASSET_REFERENCE_TABLES"),
    "AD_DIRPACK": (".web_batch", "AD_DIRPACK"),
    "AD_DOMAIN": (".web_batch", "AD_DOMAIN"),
    "BUNDLE_DIR_ASSETS": (".web_batch", "BUNDLE_DIR_ASSETS"),
    "CONTENT_BYTES": (".web_batch", "CONTENT_BYTES"),
    "INTERNET_SHORTCUT_SUFFIXES": (".web_batch", "INTERNET_SHORTCUT_SUFFIXES"),
    "JUNK_KINDS": (".web_batch", "JUNK_KINDS"),
    "PART_MARK": (".web_batch", "PART_MARK"),
    "PROMO_CLUSTER_FILES": (".web_batch", "PROMO_CLUSTER_FILES"),
    "PROMO_DOMAIN": (".web_batch", "PROMO_DOMAIN"),
    "PROMO_FILLER": (".web_batch", "PROMO_FILLER"),
    "PROMO_PHRASE": (".web_batch", "PROMO_PHRASE"),
    "REAL_CODE": (".web_batch", "REAL_CODE"),
    "has_sibling_original": (".web_batch", "has_sibling_original"),
    "promo_residue": (".web_batch", "promo_residue"),
    "purge_assets": (".web_batch", "purge_assets"),
    "q_ads": (".web_batch", "q_ads"),
    "q_duplicates": (".web_batch", "q_duplicates"),
    "w_batch": (".web_batch", "w_batch"),
    "w_empty_trash": (".web_batch", "w_empty_trash"),
    "CARD_PERFORMERS": (".web_catalog", "CARD_PERFORMERS"),
    "EDITION_ORDER": (".web_catalog", "EDITION_ORDER"),
    "EFFECTIVE_REGION_SQL": (".web_catalog", "EFFECTIVE_REGION_SQL"),
    "JAV_ASSET_CLAUSE": (".web_catalog", "JAV_ASSET_CLAUSE"),
    "JAV_ASSET_PREDICATE": (".web_catalog", "JAV_ASSET_PREDICATE"),
    "_edition_groups": (".web_catalog", "_edition_groups"),
    "attach_card_performers": (".web_catalog", "attach_card_performers"),
    "attach_edition_groups": (".web_catalog", "attach_edition_groups"),
    "attach_jav_display_fields": (".web_catalog", "attach_jav_display_fields"),
    "attach_multipart_groups": (".web_catalog", "attach_multipart_groups"),
    "con_entities": (".web_catalog", "con_entities"),
    "con_tags": (".web_catalog", "con_tags"),
    "effective_region_sql": (".web_catalog", "effective_region_sql"),
    "q_editions": (".web_catalog", "q_editions"),
    "q_facets": (".web_catalog", "q_facets"),
    "q_item": (".web_catalog", "q_item"),
    "q_items": (".web_catalog", "q_items"),
    "q_parts": (".web_catalog", "q_parts"),
    "q_related": (".web_catalog", "q_related"),
    "q_tops": (".web_catalog", "q_tops"),
    "state_clause": (".web_catalog", "state_clause"),
    "state_predicate": (".web_catalog", "state_predicate"),
    "tag_is_not_a_performer_name": (".web_catalog", "tag_is_not_a_performer_name"),
    "tag_not_hidden": (".web_catalog", "tag_not_hidden"),
    "w_item_tag": (".web_catalog", "w_item_tag"),
    "q_entity": (".web_entity", "q_entity"),
    "q_entity_merge": (".web_entity", "q_entity_merge"),
    "q_entity_photos": (".web_entity", "q_entity_photos"),
    "q_index": (".web_entity", "q_index"),
    "q_photo_set": (".web_entity", "q_photo_set"),
    "q_suggest": (".web_entity", "q_suggest"),
    "w_entity_alias": (".web_entity", "w_entity_alias"),
    "w_entity_merge": (".web_entity", "w_entity_merge"),
    "w_entity_name": (".web_entity", "w_entity_name"),
    "GET_HANDLERS": (".web_router", "GET_HANDLERS"),
    "POST_HANDLERS": (".web_router", "POST_HANDLERS"),
    "READ_ONLY_POST_ROUTES": (".web_router", "READ_ONLY_POST_ROUTES"),
    "ContractRouteNotFound": (".web_router", "ContractRouteNotFound"),
    "dispatch_api_get": (".web_router", "dispatch_api_get"),
    "dispatch_api_post": (".web_router", "dispatch_api_post"),
    "CACHE_TTL": (".web_state", "CACHE_TTL"),
    "FAVICON": (".web_state", "FAVICON"),
    "WebContract": (".web_state", "WebContract"),
    "TASTE_WINDOWS": (".web_stats", "TASTE_WINDOWS"),
    "q_quality_goals": (".web_stats", "q_quality_goals"),
    "q_search_history": (".web_stats", "q_search_history"),
    "q_stats": (".web_stats", "q_stats"),
    "q_taste": (".web_stats", "q_taste"),
    "w_search_history": (".web_stats", "w_search_history"),
    "w_taste_refresh": (".web_stats", "w_taste_refresh"),
    "w_taste_source": (".web_stats", "w_taste_source"),
}

#: PEP 562 延迟再导出的公开符号清单，与 `_EXPORTS` 保持单一来源。
__all__ = sorted(_EXPORTS)  # noqa: PLE0605


def __getattr__(name: str) -> Any:
    target = _EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attr_name = target
    value = getattr(importlib.import_module(module_name, __package__), attr_name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted({*globals(), *__all__})
