"""云下载落地后的幂等处理：认正片、写番号、隔离广告、采集资料并按模板整理。"""
from __future__ import annotations

import time
import json
from collections.abc import Sequence
from contextlib import closing
from pathlib import Path

from . import interface_text, junk, ledger_backups, media_libraries, organize, settings_file
from .anime_rules import (classify_anime_folder_videos, folder_series_name,
                          format_anime_episode_title, matches_anime_keywords,
                          parse_anime_filename)
from .anime_words import DEFAULT_HENTAI_KEYWORDS, TAG_ANIME, TAG_HENTAI
from .catalog_rules import same_release_code
from .coded_text import Said, from_error
from .downloads import (INGESTED, LOCAL_PROVIDER_LABELS, POSTPROCESS_COMPLETE,
                        POSTPROCESS_PENDING, POSTPROCESS_QUEUED, POSTPROCESS_RUNNING,
                        DownloadStore, iso)
from .entities import upsert_asset_entity
from .field_owners import SCAN_FILENAME, write_owned_fields
from .followups import Followup, FollowupType, register
from .ingest_notices import NOTICES
from .jobs import JobDeferred
from .library_processing import COLLECT_STAGE, _ffprobe_path, process_library
from .media_probe import probe_unmeasured
from .task_runs import declared_rows, item_progress, run_progress
from .task_control import operation
from .task_stages import stage_label, stage_progress
from .task_retry import RELAYED, RetryableTaskError
from .user_messages import UserRuntimeError, UserValueError

TASK_KEY = "download-postprocess"
TASK_LABEL = interface_text.text(f"server:task.{TASK_KEY}")


def followup_key(task_id: int) -> str:
    return f"{TASK_KEY}:{int(task_id)}"


def _task_id(key: str) -> int:
    prefix, separator, raw = str(key).partition(":")
    if prefix != TASK_KEY or not separator or not raw.isdigit():
        raise ValueError("invalid cloud download postprocess task key")
    return int(raw)


def enqueue(contract, task) -> int | None:
    """由下载对账线程声明一个父任务，再按 ADR-0040 派发持久后继。"""
    store = DownloadStore(contract.database)
    fresh = store.get(task.id)
    if fresh is None or fresh.state != INGESTED or fresh.postprocess_state != POSTPROCESS_PENDING:
        return None
    from .downloads import parse_iso
    if fresh.next_check_at and parse_iso(fresh.next_check_at) > contract.downloads.clock():
        return None
    parent = contract.task_runs.start(
        TASK_KEY, trigger="scheduled", mutex_key=f"download-ingest:{task.id}",
        conflict="skip", **run_progress("downloadLanded", name=str(task.code or task.display_name or task.id)))
    if parent is None:
        return None
    result = contract.task_runs.enqueue_followups(parent.id, [Followup.item(
        followup_key(task.id), TASK_KEY, str(task.code or task.display_name or task.id)).as_row()],
        on_queued=lambda connection, run_id: store.link_postprocess(connection, task.id, run_id))
    if result["queued"]:
        run_id = result["queued"][0]
    else:
        active = contract.task_runs.blocking(followup_key(task.id))
        run_id = active.id if active else None
        if active is not None:
            with contract.database.write_transaction(notify=False) as connection:
                store.link_postprocess(connection, task.id, active.id)
    contract.task_runs.finish(parent.id, "succeeded", summary={"followups": len(result["queued"])})
    if run_id is not None:
        contract.followups.wake()
    return run_id


def _bind_main(contract, task) -> tuple[int, str, list[int]]:
    if not task.ledger_path:
        raise UserValueError("errors.downloadPostprocess.noLandingPath")
    store = DownloadStore(contract.database)
    rows = store.assets_under(task.location, task.ledger_path)
    with contract.database.read_connection() as connection:
        bound = connection.execute(
            "SELECT id FROM asset WHERE id=? AND location=? AND medium='video' AND disposal IS NULL",
            (task.asset_id, task.location)).fetchone()
    main = int(bound['id']) if bound else store.asset_under(task.location, task.ledger_path, task.code)
    if main is None:
        raise UserValueError("errors.downloadPostprocess.noVideoInLanding")
    wrote_code = False
    with contract.database.write_transaction(notify=False) as connection:
        existing = connection.execute("SELECT code FROM asset WHERE id=?", (main,)).fetchone()[0]
        if task.code and existing and not same_release_code(task.code, existing):
            raise UserValueError("errors.downloadPostprocess.mainBoundToOtherCode", {"code": existing})
        if task.code and not existing:
            write_owned_fields(connection, [main], {"code": task.code},
                               SCAN_FILENAME, require_empty=True)
            wrote_code = True
        connection.execute("UPDATE download_task SET asset_id=? WHERE id=? AND asset_id IS NOT ?",
                           (main, task.id, main))
        path = connection.execute("SELECT path FROM asset WHERE id=?", (main,)).fetchone()[0]
    if wrote_code:
        contract.cache_bust()
    return main, str(path), list(dict.fromkeys([main, *(int(row['id']) for row in rows)]))


def _protected_list(protected: int | Sequence[int]) -> list[int]:
    if isinstance(protected, int):
        return [protected]
    return [int(item) for item in protected]


def is_anime_task(task, folder_rows: Sequence[dict] = ()) -> bool:
    """判断下载任务是否属于动漫/里番（来源标识或落地路径命中动漫媒体库/关键词）。"""
    origin = str(getattr(task, "origin", "") or "").strip().lower()
    if origin.startswith(("anime:", "hentai:")):
        return True
    config = settings_file.active()
    if media_libraries.is_anime_asset(config, getattr(task, "ledger_path", None), getattr(task, "display_name", None)):
        return True
    return any(
        media_libraries.is_anime_asset(config, row.get("path"), row.get("name"))
        for row in folder_rows
    )


def _isolate_ads(contract, main: int | Sequence[int], folder_ids: list[int]) -> int:
    """只自动隔离既有垃圾规则达到自动线的附属资产；文件数本身不作为证据。"""
    return junk.isolate(contract.database, asset_ids=folder_ids, protected_ids=_protected_list(main))['isolated']


def _probe_folder(contract, task, main: int | Sequence[int], folder_ids, *, on_junk=lambda result: None):
    """只为该下载范围补允许自动读取的媒体属性，正片身份在整个阶段都受保护。"""
    config = settings_file.active()
    if not config.configured or Path(contract.db_path).resolve() != (
            config.directory('database') / 'ledger.db').resolve():
        raise UserValueError('errors.downloadPostprocess.configMismatchProbe')
    return probe_unmeasured(contract.db_path, _ffprobe_path(config), task.location, task.ledger_path,
                            asset_ids=folder_ids, config=config, protected_ids=_protected_list(main), on_junk=on_junk)


def collect_state_file(config, main: int) -> Path:
    """一条下载后处理补资料的续跑状态：按正片编号一份，失败重试时接着跑。"""
    return config.directory('state') / 'download-processing' / f'{main}.json'


def _discard_collect_state(contract, main: int) -> None:
    """后处理完成，这部片的续跑状态、问题日志与逐项缓存用不上了；失败的留着给重试。

    与 `_collect` 同一判据认数据目录：生效配置的账本不是这一份时不碰。"""
    from .upgrade_repairs import discard_checkpoint
    config = settings_file.active()
    if config.configured and Path(contract.db_path).resolve() == (
            config.directory("database") / "ledger.db").resolve():
        discard_checkpoint(collect_state_file(config, main))


def _collect(contract, main: int, handle) -> dict:
    config = settings_file.active()
    if not config.configured or Path(contract.db_path).resolve() != (
            config.directory("database") / "ledger.db").resolve():
        raise UserValueError("errors.downloadPostprocess.configMismatchCollect")
    state_file = collect_state_file(config, main)
    try:
        previous = json.loads(state_file.read_text(encoding='utf-8'))
    except FileNotFoundError:
        previous = None
    state = process_library(
        config, contract.db_path, contract.candidate_root, contract.cover_root,
        retry_ids=[main], stage=COLLECT_STAGE, database=contract.database,
        state_file=state_file, resume_state=previous, protected_ids=[main],
        report=lambda state: handle.progress(
            current=int(state.get("checked") or 0), total=int(state.get("total") or 0),
            **(stage_progress(state) if state.get("stage") else item_progress(TASK_KEY))))
    if state.get("status") == "failed":
        # 问题全是来源限流或拒绝访问时，其余资料已经落库，等的是那一站放开；文件照常整理，
        # 不为一项暂缺的资料把整条下载卡在云下载目录里。
        issues, paused = int(state.get("issue_count") or 0), int(state.get("paused_count") or 0)
        if not issues or paused < issues:
            message = str(state.get("error") or "")
            delay = _collection_retry_delay(state, main)
            if delay is not None:
                if message:
                    raise RetryableTaskError(RELAYED, {"message": message}, after=delay)
                raise RetryableTaskError("errors.downloadPostprocess.collectFailed", after=delay)
            if message:
                raise RuntimeError(message)
            raise UserRuntimeError("errors.downloadPostprocess.collectFailed")
        state = {**state, "paused_pending": [str(row.get("message") or "") for row in state.get("issue_preview") or ()]}
    return state


def _collection_retry_delay(state: dict, main: int) -> float | None:
    """只重试采集器明确记录的暂时故障；登录、解析和手动跳过不进入自动队列。"""
    path = state.get('issues_log')
    if not path or not state.get('issue_count'):
        return None
    delays = []
    with Path(path).open(encoding='utf-8') as stream:
        for line in stream:
            issue = json.loads(line)
            if issue.get('asset_id') != main or issue.get('severity') == 'info':
                continue
            if not issue.get('retryable') or issue.get('failed_action') == 'skipped':
                return None
            if issue.get('failed_action') == 'network_offline':
                delays.append(0.0)
                continue
            diagnostics = issue.get('diagnostics') or {}
            failures = diagnostics.get('failures') or [diagnostics]
            transient = [row['automatic_retry_delay'] for row in failures
                         if row.get('automatic_retry_delay') is not None]
            if not transient:
                return None
            delays.append(max(transient))
    return max(delays) if delays else None


_anime_cover_completer = None


def register_anime_cover_completer(completer) -> None:
    """由组合根注入动漫／里番封面补全实现，避免后处理层反向依赖 web 层。"""
    global _anime_cover_completer
    _anime_cover_completer = completer


def _complete_anime_cover(contract, task, main: int) -> bool:
    """动漫／里番下载落地后，按 `origin` 自动补全本地封面；失败不影响入库完成。"""
    origin = str(getattr(task, "origin", "") or "").strip()
    if not origin.lower().startswith(("anime:", "hentai:")) or _anime_cover_completer is None:
        return False
    return bool(_anime_cover_completer(
        contract, asset_id=main, origin=origin, title=getattr(task, "title", "") or "",
    ))


def _organize(contract, task, main: int | Sequence[int]) -> dict:
    if task.provider in LOCAL_PROVIDER_LABELS:
        return {"moved": 0, "skipped": Said("labels.downloadPostprocess.keepTorrentFiles")}
    templates = contract.download_organize_templates().get(task.location, {})
    if not templates:
        return {"moved": 0, "skipped": Said("labels.downloadPostprocess.noTemplate")}
    if organize.unverified_location(task.location):
        return {"moved": 0, "skipped": Said("labels.downloadPostprocess.noVerifiedRename", location=task.location)}
    target_ids = _protected_list(main)
    with contract.database.read_connection() as connection:
        plan = organize.build_plan(
            connection, location=task.location, file_template=templates.get("file", ""),
            dir_template=templates.get("dir", ""), asset_ids=target_ids)
    movable = [row for row in plan["rows"] if row.get("action") in {"rename", "move"}]
    blocked = [row for row in plan['rows'] if row.get('reason') in {
        organize.SKIP_TARGET_EXISTS, organize.SKIP_OFFLINE, organize.SKIP_TOO_LONG}]
    if blocked:
        reasons = [{'code': organize.SKIP_REASON_CODES[reason]}
                   for reason in dict.fromkeys(str(row['reason']) for row in blocked)]
        if all(row['reason'] == organize.SKIP_OFFLINE for row in blocked):
            raise RetryableTaskError('errors.downloadPostprocess.organizeIncomplete', {'reasons': reasons})
        raise UserRuntimeError('errors.downloadPostprocess.organizeIncomplete', {'reasons': reasons})
    if not movable:
        first = next(iter(plan["reasons"]), "")
        return {"moved": 0, "skipped": Said(organize.SKIP_REASON_CODES[first]) if first in organize.SKIP_REASON_CODES
                else Said("labels.downloadPostprocess.nothingToOrganize")}
    name = f"ledger.pre-download-{task.id}-{time.strftime('%Y%m%d-%H%M%S')}.db"
    # 用自己的连接逐条提交，不进 `write_transaction`：改名要动网盘，网盘一卡，握着的进程写锁
    # 会让播放计数、评分、任务心跳等全部写入一起停住。`apply_plan` 每动完一个文件就提交一次，
    # 写锁只在那条 UPDATE 期间占用。
    with ledger_backups.organize_backup(Path(contract.db_path), contract.candidate_root,
                                        name) as backup, operation(), \
            closing(contract.database.connect(write=True)) as connection:
        integrity = connection.execute('PRAGMA integrity_check').fetchone()[0]
        if integrity != 'ok':
            raise UserRuntimeError('errors.downloadPostprocess.integrityBefore', {'integrity': integrity})
        baseline = {tuple(row) for row in connection.execute('PRAGMA foreign_key_check')}
        result = organize.apply_plan(connection, movable, generated_root=contract.candidate_root)
        connection.commit()
        integrity = connection.execute('PRAGMA integrity_check').fetchone()[0]
        introduced = {tuple(row) for row in connection.execute('PRAGMA foreign_key_check')} - baseline
    if result.get('moved'):
        contract.database.after_commit()
    if integrity != 'ok' or introduced:
        raise UserRuntimeError('errors.downloadPostprocess.integrityAfter',
                               {'integrity': integrity, 'count': len(introduced)})
    if result.get('failed'):
        reasons = '；'.join(str(row['reason']) for row in result.get('failures', ()))
        if all(row.get('retryable') for row in result.get('failures', ())):
            raise RetryableTaskError('errors.downloadPostprocess.organizeIncomplete', {'reasons': reasons},
                                     after=max(row.get('retry_after') or 0 for row in result['failures']))
        raise UserRuntimeError('errors.downloadPostprocess.organizeIncomplete', {'reasons': reasons})
    return {**result, 'backup': str(backup), 'existing_foreign_keys': len(baseline)}


def _resolve_anime_series_and_mode(task, main_rows: list[dict], roots: tuple[str, ...]) -> tuple[str, str, str]:
    """确定动漫任务的规范双语系列名、内容模式（anime/hentai）与标签来源。"""
    from .anime_lookup import SOURCE_ONLINE, SOURCE_ORIGIN, exact_online_match, resolve_bilingual_anime_title

    origin = str(getattr(task, "origin", "") or "").strip().lower()
    if origin.startswith(("anime:", "hentai:")):
        mode = "hentai" if origin.startswith("hentai:") else "anime"
        raw_title = str(getattr(task, "title", "") or getattr(task, "display_name", "") or "").strip()
        if mode == "anime" and matches_anime_keywords(getattr(task, "ledger_path", ""), raw_title, DEFAULT_HENTAI_KEYWORDS):
            mode = "hentai"
        series = resolve_bilingual_anime_title(raw_title)
        if not series and main_rows:
            sample = main_rows[0]
            series = folder_series_name(sample.get("path"), roots) or parse_anime_filename(
                sample.get("name"), path=sample.get("path"), library_roots=roots
            ).series
        return series, mode, SOURCE_ORIGIN

    sample = main_rows[0] if main_rows else {}
    sample_path = str(sample.get("path") or getattr(task, "ledger_path", "") or "")
    sample_name = str(sample.get("name") or getattr(task, "display_name", "") or "")
    candidate = folder_series_name(sample_path, roots)
    if not candidate:
        info = parse_anime_filename(sample_name, path=sample_path, library_roots=roots)
        candidate = info.series or info.title
    mode = "hentai" if matches_anime_keywords(sample_path, sample_name, DEFAULT_HENTAI_KEYWORDS) else "anime"
    series = candidate
    if candidate:
        matched = exact_online_match(candidate)
        if matched:
            matched_mode, _ref_id, matched_title, _provider = matched
            mode = matched_mode
            if matched_title:
                series = matched_title
    return series, mode, SOURCE_ONLINE


def _tag_chinese_subtitles(contract, main_ids: list[int], row_by_id: dict[int, dict]) -> None:
    """三层自动判定中文字幕（外挂字幕表 → 内封字幕轨 → 文件名关键词）并写可撤回标签。"""
    import re
    from .anime_words import ANIME_CHINESE_SUB_PATTERN, SOURCE_SUBTITLE_DETECT, TAG_NO_ZH_SUB, TAG_ZH_SUB
    from .media_probe import probe_has_chinese_subtitle
    from .platform import translate_ledger_path

    if not main_ids:
        return
    marks = ",".join("?" for _ in main_ids)
    with contract.database.read_connection() as conn:
        ext_zh = {
            int(r[0])
            for r in conn.execute(
                f"SELECT DISTINCT asset_id FROM asset_subtitle "
                f"WHERE asset_id IN ({marks}) AND lower(COALESCE(language,'')) IN ('zh','zh-hans','zh-hant','chi','zho')",
                main_ids,
            ).fetchall()
        }
    config = settings_file.active()
    ffprobe = _ffprobe_path(config) if config.configured else ""
    name_re = re.compile(ANIME_CHINESE_SUB_PATTERN, re.I)
    decisions: list[tuple[int, str, str, float]] = []
    for mid in main_ids:
        mrow = row_by_id.get(mid) or {}
        if mid in ext_zh:
            decisions.append((mid, TAG_ZH_SUB, TAG_NO_ZH_SUB, 1.0))
            continue
        embedded: bool | None = None
        if ffprobe and mrow.get("path"):
            try:
                embedded = probe_has_chinese_subtitle(ffprobe, str(translate_ledger_path(mrow["path"])))
            except Exception:
                embedded = None
        if embedded is True:
            decisions.append((mid, TAG_ZH_SUB, TAG_NO_ZH_SUB, 1.0))
        elif name_re.search(str(mrow.get("name") or "")):
            decisions.append((mid, TAG_ZH_SUB, TAG_NO_ZH_SUB, 0.85))
        elif embedded is False:
            decisions.append((mid, TAG_NO_ZH_SUB, TAG_ZH_SUB, 0.8))

    if not decisions:
        return
    with contract.database.write_transaction() as connection:
        for mid, keep_tag, drop_tag, conf in decisions:
            connection.execute(
                "DELETE FROM asset_tag WHERE asset_id=? AND tag=? AND source=?",
                (mid, drop_tag, SOURCE_SUBTITLE_DETECT),
            )
            connection.execute(
                "INSERT OR IGNORE INTO asset_tag (asset_id, tag, confidence, source) VALUES (?, ?, ?, ?)",
                (mid, keep_tag, conf, SOURCE_SUBTITLE_DETECT),
            )


def _write_anime_main_metadata(
    contract,
    main_ids: list[int],
    row_by_id: dict[int, dict],
    series_name: str,
    mode: str,
    tag_source: str,
    roots: tuple[str, ...],
) -> None:
    target_tag = TAG_HENTAI if mode == "hentai" else TAG_ANIME
    confidence = 1.0 if tag_source.endswith("origin") else 0.95
    is_single = len(main_ids) == 1
    with contract.database.write_transaction() as connection:
        for mid in main_ids:
            connection.execute(
                "INSERT OR IGNORE INTO asset_tag (asset_id, tag, confidence, source) VALUES (?, ?, ?, ?)",
                (mid, target_tag, confidence, tag_source),
            )
            mrow = row_by_id.get(mid) or {}
            mname = str(mrow.get("name") or "")
            mpath = str(mrow.get("path") or "")
            ep_title = (
                format_anime_episode_title(series_name, mname or mpath, is_single_video=is_single)
                if series_name
                else parse_anime_filename(mname, path=mpath, library_roots=roots).title
            )
            fields: dict[str, object] = {}
            if series_name:
                fields["series"] = series_name
            if ep_title:
                fields["catalog_title"] = ep_title
            if fields:
                write_owned_fields(connection, [mid], fields, SCAN_FILENAME, require_empty=False)
                if series_name:
                    saved = connection.execute("SELECT series FROM asset WHERE id=?", (mid,)).fetchone()
                    if saved and saved[0] == series_name:
                        upsert_asset_entity(
                            connection, kind="series", name=series_name, asset_id=mid,
                            role="series", source=SCAN_FILENAME,
                        )


def _run_anime_postprocess(contract, store: DownloadStore, task, main: int, folder_ids: list[int], handle) -> tuple[int, int, int, dict, dict]:
    """动漫/里番下载后处理：全片探测、正片/花絮分类、保护全部正片、双语系列/标题与整理。"""
    initial_rows = store.assets_under(task.location, task.ledger_path)
    all_video_ids = [int(row["id"]) for row in initial_rows if row.get("medium") == "video"] or [main]

    handle.progress(**stage_label("download.probeMedia"), throttle=0)
    measured_junk = []
    probed = _probe_folder(contract, task, all_video_ids, folder_ids, on_junk=measured_junk.append)
    isolated = sum(result["isolated"] for result in measured_junk)

    fresh_rows = store.assets_under(task.location, task.ledger_path)
    video_rows = [row for row in fresh_rows if row.get("medium") == "video"]
    main_ids, extra_ids = classify_anime_folder_videos(video_rows)
    main_ids = main_ids or [main]
    if main not in main_ids:
        main = main_ids[0]
        with contract.database.write_transaction(notify=False) as connection:
            connection.execute("UPDATE download_task SET asset_id=? WHERE id=? AND asset_id IS NOT ?",
                               (main, task.id, main))

    handle.progress(**stage_label("download.isolateExtras"), throttle=0)
    if extra_ids:
        isolated += junk.isolate(
            contract.database, asset_ids=extra_ids, protected_ids=main_ids, anime_context=True
        )["isolated"]
    isolated += _isolate_ads(contract, main_ids, folder_ids)

    row_by_id = {int(row["id"]): row for row in fresh_rows}
    main_rows = [row_by_id[mid] for mid in main_ids if mid in row_by_id]
    config = settings_file.active()
    roots = tuple(root for paths in config.locations.values() for root in paths)
    series_name, mode, tag_source = _resolve_anime_series_and_mode(task, main_rows, roots)
    _write_anime_main_metadata(contract, main_ids, row_by_id, series_name, mode, tag_source, roots)
    _tag_chinese_subtitles(contract, main_ids, row_by_id)

    task = store.get(task.id)
    handle.progress(**stage_label("download.organizeFiles"), throttle=0)
    organized = _organize(contract, task, main_ids)
    return main, isolated, probed, {"candidates": 0}, organized


def run(contract, key: str, handle) -> dict:
    task_id = _task_id(key)
    store = DownloadStore(contract.database)
    task = store.get(task_id)
    if task is None or task.state != INGESTED:
        raise UserValueError("errors.downloadPostprocess.notIngested")
    if task.postprocess_state == POSTPROCESS_COMPLETE:
        return {"task_id": task_id, "already_complete": True}
    store.postprocess(task_id, POSTPROCESS_RUNNING, detail=Said("labels.downloadPostprocess.recognizing"),
                      run_id=getattr(handle, "run_id", None))
    try:
        main, _path, folder_ids = _bind_main(contract, task)
        folder_rows = store.assets_under(task.location, task.ledger_path)
        if is_anime_task(task, folder_rows):
            main, isolated, probed, metadata, organized = _run_anime_postprocess(
                contract, store, task, main, folder_ids, handle
            )
            anime_cover_added = _complete_anime_cover(contract, task, main)
        else:
            handle.progress(**stage_label("download.isolateExtras"), throttle=0)
            isolated = _isolate_ads(contract, main, folder_ids)
            handle.progress(**stage_label("download.probeMedia"), throttle=0)
            measured_junk = []
            probed = _probe_folder(contract, task, main, folder_ids, on_junk=measured_junk.append)
            isolated += sum(result['isolated'] for result in measured_junk)
            isolated += _isolate_ads(contract, main, folder_ids)
            handle.progress(**stage_label("download.fetchMetadata"), throttle=0)
            metadata = _collect(contract, main, handle)
            isolated += int(metadata.get('junk_isolated') or 0)
            isolated += _isolate_ads(contract, main, folder_ids)
            anime_cover_added = _complete_anime_cover(contract, task, main)
            task = store.get(task_id)
            handle.progress(**stage_label("download.organizeFiles"), throttle=0)
            organized = _organize(contract, task, main)
            rows = declared_rows(metadata.get('followups'))
            if rows and getattr(handle, 'run_id', None) is not None:
                contract.task_runs.enqueue_followups(handle.run_id, rows)
    except JobDeferred as error:
        # 给扫描与采集让路：后继回到队列，路让回来后从头续跑，这次不算失败。
        store.postprocess(task_id, POSTPROCESS_QUEUED, detail=from_error(error))
        raise
    except Exception as error:
        store.fail_postprocess(task_id, error, now=contract.downloads.clock())
        contract.downloads.wake()
        raise
    detail = (Said("labels.downloadPostprocess.doneSkipped", reason=organized['skipped'])
              if organized.get('skipped') else Said("labels.downloadPostprocess.done"))
    pending = metadata.get('paused_pending')
    if pending:
        detail = Said("labels.downloadPostprocess.donePending", summary=detail,
                      pending="；".join(filter(None, pending))[:300])
    store.postprocess(task_id, POSTPROCESS_COMPLETE, detail=detail, finished=iso(time.time()))
    _discard_collect_state(contract, main)
    contract.cache_bust()
    NOTICES.add("download", int(main), task.code or task.display_name)
    return {"task_id": task_id, "asset_id": main, "ads_isolated": isolated, 'probed': probed,
            "metadata_candidates": int(metadata.get("candidates") or 0),
            "anime_cover_added": bool(anime_cover_added),
            "moved": int(organized.get("moved") or 0),
            'existing_foreign_keys': int(organized.get('existing_foreign_keys') or 0),
            "organize_skipped": str(organized.get("skipped") or "")}


TYPE = register(FollowupType(task_key=TASK_KEY, label=TASK_LABEL,
                             writes_ledger=True, run=run, jumps_queue=True))
