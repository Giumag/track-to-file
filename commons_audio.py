"""Bounded Commons CC0 MP3 discovery and acquisition; no guessed rights."""
import hashlib
import json
import re
import time
from urllib.parse import parse_qsl, quote, unquote, urlencode, urlsplit
from urllib.request import build_opener, Request, ProxyHandler

from musicbrainz_preview import MBID, NoRedirect

MAX_FILE = 50 * 1024 * 1024
MAX_TOTAL = 200 * 1024 * 1024
UA = "Track-to-File/0.1 (https://github.com/Giumag/track-to-file)"


def titles(urls):
    if not isinstance(urls, list) or not 1 <= len(urls) <= 20:
        raise ValueError("Select 1–20 Commons file pages.")
    result = []
    for url in urls:
        if not isinstance(url, str) or len(url) > 2048 or any(ord(c) < 33 for c in url):
            raise ValueError("Invalid Commons file page.")
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.netloc != "commons.wikimedia.org" or parts.query or parts.fragment or not parts.path.startswith("/wiki/File:"):
            raise ValueError("Use HTTPS Wikimedia Commons File: pages only.")
        title = unquote(parts.path[len("/wiki/"):], errors="strict").replace("_", " ")
        if not re.fullmatch(r"File:[^/\\|#?\x00-\x1f\x7f]+\.mp3", title, re.IGNORECASE):
            raise ValueError("Use original Commons MP3 file pages only.")
        result.append(title)
    if len(set(result)) != len(result):
        raise ValueError("Duplicate Commons file pages.")
    return result


def _open(url):
    # The caller constructs the API URL or verifies the exact media origin/path.
    return build_opener(ProxyHandler({}), NoRedirect()).open(Request(url, headers={"User-Agent": UA, "Accept-Encoding": "identity"}), timeout=15)


def _read(response, limit, canceled, consume):
    total = 0
    deadline = time.monotonic() + 120
    while True:
        if canceled():
            raise InterruptedError("Acquisition canceled.")
        if time.monotonic() > deadline:
            raise ValueError("Commons response timed out.")
        chunk = response.read1(min(65536, limit - total + 1))
        if not chunk:
            return total
        total += len(chunk)
        if total > limit:
            raise ValueError("Commons response exceeds size limit.")
        consume(chunk)


def _file_info(page, title, remaining=MAX_TOTAL):
    try:
        info, = page["imageinfo"]
        metadata = info["extmetadata"]
        license_url = metadata["LicenseUrl"]["value"]
        license_name = metadata["LicenseShortName"]["value"]
        size, checksum, media = info["size"], info["sha1"], info["url"]
        if page["ns"] != 6 or page["title"].replace("_", " ") != title:
            raise ValueError("Commons returned a different file page.")
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError("Incomplete Commons file evidence.") from exc
    if license_name not in {"CC0", "CC0 1.0"} or not re.fullmatch(r"https?://creativecommons\.org/publicdomain/zero/1\.0/(?:deed\.en)?", license_url) or metadata.get("Restrictions", {}).get("value"):
        raise ValueError("Only explicitly CC0 files without declared restrictions are accepted.")
    if not isinstance(media, str) or len(media) > 2048 or any(ord(c) < 33 for c in media):
        raise ValueError("Invalid Commons media URL.")
    parts = urlsplit(media)
    if parts.query and sorted(parse_qsl(parts.query, keep_blank_values=True, strict_parsing=True)) != [
        ("utm_campaign", "imageinfo"), ("utm_content", "original"), ("utm_source", "commons.wikimedia.org")]:
        raise ValueError("Unexpected Commons media query.")
    if parts.scheme != "https" or parts.netloc != "upload.wikimedia.org" or parts.fragment or not re.fullmatch(r"/wikipedia/commons/[0-9a-f]/[0-9a-f]{2}/[^/]+\.mp3", parts.path, re.IGNORECASE) or unquote(parts.path.rsplit("/", 1)[-1]).replace("_", " ") != title[5:]:
        raise ValueError("Unexpected Commons original media URL.")
    if info["mime"] != "audio/mpeg" or type(size) is not int or not 0 < size <= min(MAX_FILE, remaining) or not re.fullmatch(r"[0-9a-f]{40}", checksum):
        raise ValueError("Invalid Commons MP3 size, MIME or checksum.")
    return size, checksum, parts._replace(query="").geturl(), license_url


def discover(manifest):
    """Search only catalog identifiers; results are candidates, not recording matches."""
    rows = manifest["tracks"]
    if not rows or len(rows) > 500:
        raise ValueError("Invalid catalog track list.")
    ids, codes, tracks = set(), set(), set()
    spotify = manifest.get("source") == "spotdl"
    for row in rows:
        if spotify:
            track = row.get("url")
            if not isinstance(track, str) or not re.fullmatch(r"https://open\.spotify\.com/track/[A-Za-z0-9]+", track):
                raise ValueError("Invalid Spotify track identifier.")
            if not row.get("isrcs"):
                raise ValueError("Commons discovery requires an ISRC for each Spotify track.")
            tracks.add(track)
        else:
            mbid = row["recording_mbid"]
            if not isinstance(mbid, str) or not MBID.fullmatch(mbid):
                raise ValueError("Invalid recording identifier.")
            ids.add(mbid)
            tracks.add(mbid)
        for code in row["isrcs"]:
            if not isinstance(code, str) or not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{3}[0-9]{7}", code):
                raise ValueError("Invalid ISRC.")
            codes.add(code)
    if len(tracks) > 20 or len(codes) > 40:
        raise ValueError("Discovery supports up to 20 recordings and 40 ISRCs.")
    terms = " OR ".join(f'"{identifier}"' for identifier in sorted(ids | codes))
    query = urlencode(dict(action="query", format="json", formatversion=2, generator="search",
                           gsrnamespace=6, gsrlimit=20, gsrsearch=terms, prop="imageinfo",
                           iiprop="url|size|sha1|mime|extmetadata", iiextmetadatafilter="LicenseUrl|LicenseShortName|Restrictions"))
    raw = bytearray()
    with _open("https://commons.wikimedia.org/w/api.php?" + query) as response:
        _read(response, 1024 * 1024, lambda: False, raw.extend)
    data = json.loads(raw)
    if not isinstance(data, dict) or "error" in data:
        raise ValueError("Commons search unavailable.")
    pages = data.get("query", {}).get("pages", [])
    if not isinstance(pages, list) or len(pages) > 20:
        raise ValueError("Invalid Commons search response.")
    candidates = {}
    for page in pages:
        try:
            title = page["title"]
            url = "https://commons.wikimedia.org/wiki/" + quote(title.replace(" ", "_"), safe=":")
            canonical_title, = titles([url])
            size, _, _, license_url = _file_info(page, canonical_title)
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
        candidates[url] = dict(title=canonical_title[5:], page=url, bytes=size, license=license_url)
    return {"candidates": list(candidates.values()), "recordings": len(tracks), "limited": "continue" in data}


def acquire(urls, directory, canceled):
    """Fetch only exact original CC0 files; return paths and provenance, not identity claims."""
    sources, evidence, remaining = [], [], MAX_TOTAL
    for index, title in enumerate(titles(urls), 1):
        if canceled():
            raise InterruptedError("Acquisition canceled.")
        query = urlencode(dict(action="query", format="json", formatversion=2, prop="imageinfo", titles=title,
                               iiprop="url|size|sha1|mime|extmetadata", iiextmetadatafilter="LicenseUrl|LicenseShortName|Restrictions"))
        raw = bytearray()
        with _open("https://commons.wikimedia.org/w/api.php?" + query) as response:
            _read(response, 1024 * 1024, canceled, raw.extend)
        data = json.loads(raw)
        try:
            page, = data["query"]["pages"]
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("Incomplete Commons file evidence.") from exc
        size, checksum, media, license_url = _file_info(page, title, remaining)
        target = directory / f"{index:03d}.mp3"
        sha1, sha256 = hashlib.sha1(), hashlib.sha256()
        if canceled():
            raise InterruptedError("Acquisition canceled.")
        with _open(media) as response, target.open("xb") as output:
            def consume(chunk):
                sha1.update(chunk)
                sha256.update(chunk)
                output.write(chunk)
            received = _read(response, size, canceled, consume)
        if received != size or sha1.hexdigest() != checksum:
            raise ValueError("Commons media integrity check failed.")
        remaining -= size
        sources.append(target)
        evidence.append(dict(file=target.name, page=urls[index - 1], media=media, license=license_url, sha1=checksum, sha256=sha256.hexdigest(), bytes=size))
    return sources, evidence
