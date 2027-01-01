"""SubtitleCat 字幕搜索与单文件读取：按界面语言找字幕，中文界面找简繁中文，英文界面找英文。"""
from __future__ import annotations

import base64
import binascii
import io
import re
import zipfile
from urllib.parse import unquote, urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup

from . import subtitles
from .catalog_rules import code_query_variants, release_code_from_text, same_release_code
from .feeds import scan_code
from .user_messages import UserFacingError
from .user_agent import USER_AGENT

MAX_BYTES = 4 * 1024 * 1024
SITE = "https://www.subtitlecat.com"
ASSRT_SITE = "https://assrt.net"
ASSRT_PREFIX = "assrt:"
ASSRT_SUFFIXES = (".srt", ".ass", ".ssa", ".vtt")
PAGE_SIZE = 6
#: 界面语言 → SubtitleCat 文件名末尾的语言后缀与回给前端的语言标签（BCP 47），语言名由前端按界面语言显示。
TARGETS = {"zh": (("zh-CN", "zh-Hans"), ("zh-TW", "zh-Hant")), "en": (("en", "en"),)}


class SubtitleSearchError(UserFacingError, ValueError):
    """字幕搜索、读取与转换的报错；带 code，界面按语言显示。"""


class SubtitleLanguageError(SubtitleSearchError):
    """请求的字幕语言不在支持范围内；带 code，界面按语言显示。"""


def _url(value: str, suffix: str) -> str:
    try:
        url = urlsplit(urljoin(SITE + "/", value))
        valid = url.port in (None, 443)
    except ValueError as error:
        raise SubtitleSearchError("errors.subtitleSearch.urlUnsupported") from error
    path = unquote(url.path)
    if not valid or url.scheme != "https" or url.hostname != "www.subtitlecat.com" or url.username or url.password \
            or url.query or url.fragment or not re.fullmatch(r"/subs/\d+/[^/\\\x00-\x1f]+" + re.escape(suffix), path):
        raise SubtitleSearchError("errors.subtitleSearch.urlUnsupported")
    return url.geturl()


def _get(client: httpx.Client, url: str, *, suffix: str = "", params: dict | None = None) -> bytes:
    try:
        for _ in range(4):
            with client.stream("GET", url, params=params) as response:
                if response.is_redirect:
                    url = _url(str(response.url.join(response.headers.get("location", ""))), suffix)
                    params = None
                    continue
                response.raise_for_status()
                data = bytearray()
                for chunk in response.iter_bytes():
                    data.extend(chunk)
                    if len(data) > MAX_BYTES:
                        raise SubtitleSearchError("errors.subtitleSearch.responseTooLarge")
                return bytes(data)
    except httpx.HTTPError as error:
        raise SubtitleSearchError("errors.subtitleSearch.unreachable") from error
    raise SubtitleSearchError("errors.subtitleSearch.tooManyRedirects")


def _client() -> httpx.Client:
    from .peach_proxy import http_client
    return http_client(timeout=8, headers={"User-Agent": USER_AGENT})


def _id(url: str) -> str:
    return base64.urlsafe_b64encode(urlsplit(url).path.encode()).decode().rstrip("=")


def _assrt_url(value: str) -> str:
    try:
        url = urlsplit(urljoin(ASSRT_SITE + "/", value))
        valid = url.port in (None, 443)
    except ValueError as error:
        raise SubtitleSearchError("errors.subtitleSearch.urlUnsupported") from error
    path = unquote(url.path)
    if (not valid or url.scheme != "https" or url.hostname != "assrt.net" or url.username or url.password
            or not (re.fullmatch(r"/xml/sub/\d+/\d+\.xml", path) or path.startswith("/download/"))):
        raise SubtitleSearchError("errors.subtitleSearch.urlUnsupported")
    return url.geturl()


def _assrt_get(client: httpx.Client, url: str, *, params: dict | None = None) -> bytes:
    try:
        for _ in range(4):
            with client.stream("GET", url, params=params) as response:
                if response.is_redirect:
                    url = _assrt_url(str(response.url.join(response.headers.get("location", ""))))
                    params = None
                    continue
                response.raise_for_status()
                data = bytearray()
                for chunk in response.iter_bytes():
                    data.extend(chunk)
                    if len(data) > MAX_BYTES * 2:
                        raise SubtitleSearchError("errors.subtitleSearch.responseTooLarge")
                return bytes(data)
    except httpx.HTTPError as error:
        raise SubtitleSearchError("errors.subtitleSearch.unreachable") from error
    raise SubtitleSearchError("errors.subtitleSearch.tooManyRedirects")


def _assrt_search(client: httpx.Client, query: str) -> list[dict]:
    try:
        raw = _assrt_get(client, ASSRT_SITE + "/sub/", params={"searchword": query})
    except SubtitleSearchError:
        return []
    page = BeautifulSoup(raw, "html.parser")
    results: list[dict] = []
    seen: set[str] = set()
    for link in page.select("a.introtitle[href]"):
        href = str(link.get("href") or "")
        if not re.fullmatch(r"/xml/sub/\d+/\d+\.xml", href):
            continue
        if href in seen:
            continue
        seen.add(href)
        title = str(link.get("title") or link.get_text(" ", strip=True) or "").strip()
        if not title:
            continue
        results.append({
            "id": base64.urlsafe_b64encode((ASSRT_PREFIX + href).encode()).decode().rstrip("="),
            "title": title,
            "languages": ["zh-Hans"],
            "format": "SRT/ASS",
        })
        if len(results) >= PAGE_SIZE:
            break
    return results


def _assrt_download_url(client: httpx.Client, detail_path: str) -> str:
    page = BeautifulSoup(_assrt_get(client, _assrt_url(detail_path)), "html.parser")
    for link in page.select('a[href*="/download/"]'):
        try:
            return _assrt_url(str(link["href"]))
        except SubtitleSearchError:
            continue
    raise SubtitleSearchError("errors.subtitleSearch.fileMissing")


def _assrt_extract_entries(data: bytes, download_url: str) -> list[tuple[str, str, bytes]]:
    if zipfile.is_zipfile(io.BytesIO(data)):
        entries: list[tuple[str, str, bytes]] = []
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for info in archive.infolist():
                if info.is_dir() or info.file_size <= 0 or info.file_size > MAX_BYTES:
                    continue
                name = info.filename.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
                lower = name.casefold()
                suffix = next((ext for ext in ASSRT_SUFFIXES if lower.endswith(ext)), "")
                if not suffix:
                    continue
                fmt = suffix.lstrip(".")
                if not subtitles.is_playable_format(fmt):
                    continue
                entries.append((name, fmt, archive.read(info)))
                if len(entries) >= 30:
                    break
        return entries
    filename = unquote(urlsplit(download_url).path.rsplit("/", 1)[-1])
    lower = filename.casefold()
    suffix = next((ext for ext in ASSRT_SUFFIXES if lower.endswith(ext)), "")
    if suffix and len(data) <= MAX_BYTES:
        return [(filename, suffix.lstrip("."), data)]
    return []


def _decode_provider(subtitle_id: str) -> tuple[str, str]:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,1600}", subtitle_id):
        raise SubtitleSearchError("errors.subtitleSearch.idInvalid")
    try:
        decoded = base64.b64decode(subtitle_id + "=" * (-len(subtitle_id) % 4), altchars=b"-_", validate=True).decode()
    except (ValueError, UnicodeError, binascii.Error) as error:
        raise SubtitleSearchError("errors.subtitleSearch.idInvalid") from error
    if decoded.startswith(ASSRT_PREFIX):
        path = decoded[len(ASSRT_PREFIX):]
        _assrt_url(path)
        return "assrt", path
    return "subtitlecat", _url(decoded, ".html")


def _detail(subtitle_id: str) -> str:
    provider, target = _decode_provider(subtitle_id)
    if provider != "subtitlecat":
        raise SubtitleSearchError("errors.subtitleSearch.idInvalid")
    return target


def _targets(language: str) -> tuple[tuple[str, str], ...]:
    if language not in TARGETS:
        raise SubtitleLanguageError("subtitles.unsupportedLanguage")
    return TARGETS[language]


def _files(client: httpx.Client, url: str, language: str) -> list[dict]:
    targets = _targets(language)
    page = BeautifulSoup(_get(client, url, suffix=".html"), "html.parser")
    rows = {}
    for link in page.select("a[href]"):
        href = str(link["href"])
        found = next(((suffix, tag) for suffix, tag in targets if href.endswith(f"-{suffix}.srt")), None)
        if found:
            try:
                download = _url(href, ".srt")
            except SubtitleSearchError:
                continue
            rows.setdefault(found[0], {"name": unquote(urlsplit(download).path.rsplit("/", 1)[-1]),
                                       "language": found[1], "url": download})
    return [dict(index=index, playable=True, **rows[suffix])
            for index, (suffix, _tag) in enumerate(targets) if suffix in rows]


def _matches(title: str, code: str) -> bool:
    if same_release_code(scan_code(title), code):
        return True
    for variant in code_query_variants(code):
        if not same_release_code(variant, code):
            continue
        pattern = r"(?<![A-Za-z0-9])" + re.escape(variant).replace(r"\-", r"[-_ ]?") + r"(?![A-Za-z0-9])"
        if any(same_release_code(match.group(), code) for match in re.finditer(pattern, title, re.I)):
            return True
    return False


def _clean_anime_query(query: str) -> str:
    """剥离字幕组、分辨率、编码等括号标签与集数，提取干净的片名用于字幕搜索。"""
    from .anime_rules import parse_anime_filename
    info = parse_anime_filename(query + ".mkv")
    candidate = (info.series or info.title or query).strip()
    candidate = re.sub(r"(\[[^\]]*\]|【[^】]*】)", " ", candidate)
    candidate = re.sub(r"^(?:OVA|OAD|SP|THE\s+ANIMATION)\b[\s:：\-_]*", "", candidate, flags=re.I)
    candidate = re.sub(r"\s+", " ", candidate).strip(" -_—–·.")
    return candidate


def _search_subtitlecat(client: httpx.Client, query: str, code: str | None, offset: int, language: str) -> tuple[list[dict], bool]:
    page = BeautifulSoup(_get(client, SITE + "/index.php", params={"search": query}), "html.parser")
    table = page.select_one("table.sub-table")
    if table is None:
        raise SubtitleSearchError("errors.subtitleSearch.searchPageMissing")
    candidates = {}
    for link in table.select("a[href]"):
        title = link.get_text(" ", strip=True)
        if code and not _matches(title, code):
            continue
        try:
            url = _url(str(link["href"]), ".html")
        except SubtitleSearchError:
            continue
        candidates.setdefault(url, title)
    results = []
    for url, title in list(candidates.items())[offset:offset + PAGE_SIZE]:
        rows = _files(client, url, language)
        if rows:
            results.append({"id": _id(url), "title": title,
                            "languages": [row["language"] for row in rows], "format": "SRT"})
    return results, offset + PAGE_SIZE < min(len(candidates), 60)


def search(query: str, offset: int = 0, language: str = "zh") -> dict:
    _targets(language)
    query = query.strip()
    min_len = 2 if re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", query) else 3
    if not min_len <= len(query) <= 200 or not 0 <= offset < 60 or offset % PAGE_SIZE:
        raise SubtitleSearchError("errors.subtitleSearch.queryInvalid")
    code = release_code_from_text(query)
    if code:
        queries = [code]
    else:
        cleaned = _clean_anime_query(query)
        has_noise = len(re.findall(r"(\[[^\]]*\]|【[^】]*】)", query)) >= 2
        if cleaned and cleaned != query and len(cleaned) >= (2 if re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", cleaned) else 3):
            queries = [cleaned] if has_noise else [query, cleaned]
        else:
            queries = [query]
    results: list[dict] = []
    more = False
    primary_error: SubtitleSearchError | None = None
    has_subcat = False
    has_assrt = False
    with _client() as client:
        for candidate_q in queries:
            try:
                subcat_rows, more = _search_subtitlecat(client, candidate_q, code, offset, language)
                results = subcat_rows
                has_subcat = bool(results)
                primary_error = None
            except SubtitleSearchError as error:
                if primary_error is None:
                    primary_error = error
            if not code and language == "zh" and offset == 0:
                assrt_rows = _assrt_search(client, candidate_q)
                if assrt_rows:
                    existing_titles = {row["title"].casefold() for row in results}
                    for row in assrt_rows:
                        if row["title"].casefold() not in existing_titles:
                            results.append(row)
                            existing_titles.add(row["title"].casefold())
                    has_assrt = True
            if results:
                break
    if primary_error is not None and not has_assrt:
        raise primary_error
    source_name = (
        "SubtitleCat · assrt.net" if (has_subcat and has_assrt)
        else ("assrt.net" if has_assrt else "SubtitleCat")
    )
    return {"results": results, "more": more, "source": source_name}


def files(subtitle_id: str, language: str = "zh") -> dict:
    provider, target = _decode_provider(subtitle_id)
    with _client() as client:
        if provider == "assrt":
            dl_url = _assrt_download_url(client, target)
            entries = _assrt_extract_entries(_assrt_get(client, dl_url), dl_url)
            return {
                "files": [
                    {"index": idx, "playable": True, "name": name, "language": "zh-Hans"}
                    for idx, (name, _fmt, _data) in enumerate(entries)
                ]
            }
        rows = _files(client, target, language)
    return {"files": [{key: value for key, value in row.items() if key != "url"} for row in rows]}


def load(subtitle_id: str, index: int, language: str = "zh") -> str:
    provider, target = _decode_provider(subtitle_id)
    with _client() as client:
        if provider == "assrt":
            dl_url = _assrt_download_url(client, target)
            entries = _assrt_extract_entries(_assrt_get(client, dl_url), dl_url)
            if not 0 <= index < len(entries):
                raise SubtitleSearchError("errors.subtitleSearch.fileMissing")
            _name, fmt, data = entries[index]
            return convert(data, fmt)
        row = next((row for row in _files(client, target, language) if row["index"] == index), None)
        if row is None:
            raise SubtitleSearchError("errors.subtitleSearch.fileMissing")
        return convert(_get(client, row["url"], suffix=".srt"), "srt")


def convert(data: bytes, fmt: str) -> str:
    if len(data) > MAX_BYTES:
        raise SubtitleSearchError("errors.subtitleSearch.fileTooLarge")
    if not data or not subtitles.is_playable_format(fmt):
        raise SubtitleSearchError("errors.subtitleSearch.formatUnsupported")
    text = subtitles.to_webvtt(data, fmt)
    if "-->" not in text:
        raise SubtitleSearchError("errors.subtitleSearch.noTimeline")
    return text
