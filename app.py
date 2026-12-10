from __future__ import annotations

import concurrent.futures
import hashlib
import hmac
import json
import math
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import webbrowser
import zipfile
from collections import deque, OrderedDict
from datetime import datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse, urlsplit
from urllib.request import Request

from flask import Flask, jsonify, render_template, request, send_file, send_from_directory
from waitress import serve

from track_matcher import score_candidate, normalize_text
from audio_export import AUDIO_FORMATS, find_ffmpeg, export_audio, refresh_mp3_tags, validate_export_bitrate
from user_state import desktop_data_root, import_legacy_index
from instance_lock import acquire_instance_lock
from provider_environment import prepare_provider_environment, expand_host_path, expand_host_user
from spotdl_catalog import SpotifyCatalogError
from spotify_links import (SpotifyLinkError, SHORT_HOST, is_music_url, normalize_spotify_http,
                           open_oembed as urlopen, resolve_short_link)

# Desktop mode is explicit; never put the capability in a URL or child environment.
SESSION_HEADER = "X-Track-To-File-Session"
SESSION_TOKEN = os.environ.pop("TTF_DESKTOP_SESSION_TOKEN", None)
if SESSION_TOKEN is not None and not re.fullmatch(r"[0-9a-f]{64}", SESSION_TOKEN):
    raise RuntimeError("Invalid desktop session configuration.")


def session_request_allowed(expected: str | None, supplied: str | None) -> bool:
    if expected is None:
        return True  # Legacy browser launcher only; not an authenticated boundary.
    return isinstance(supplied, str) and bool(re.fullmatch(r"[0-9a-f]{64}", supplied)) and hmac.compare_digest(expected, supplied)


# Desktop spike: only explicit export modes permit mutations.
DESKTOP_SPIKE = os.environ.pop("TTF_DESKTOP_SPIKE", None)
if DESKTOP_SPIKE is not None and (DESKTOP_SPIKE not in {"1", "export-test", "local-export", "preview-fixture", "preview-catalog"} or SESSION_TOKEN is None):
    raise RuntimeError("Invalid desktop spike configuration.")

DESKTOP_PREVIEW_FIXTURE = DESKTOP_SPIKE == "preview-fixture"
DESKTOP_PREVIEW_CATALOG = DESKTOP_SPIKE == "preview-catalog"
DESKTOP_DEVELOPER_SPOTIFY = os.environ.pop("TTF_DEVELOPER_SPOTIFY", "") == "1"
_spotdl_credentials = tuple(os.environ.pop(name, "") for name in (
    "TTF_SPOTIFY_CLIENT_ID", "TTF_SPOTIFY_CLIENT_SECRET", "TTF_SPOTIFY_ACCESS_TOKEN"))
SPOTDL_OFFICIAL = DESKTOP_PREVIEW_CATALOG and all(_spotdl_credentials[:2])
DESKTOP_EXPORT_TEST = DESKTOP_SPIKE == "export-test"
DESKTOP_FIXTURE_JOB = "deca0de00001"
DESKTOP_LOCAL_EXPORT = DESKTOP_SPIKE == "local-export"
LOCAL_EXPORT_TOKEN = os.environ.pop("TTF_LOCAL_EXPORT_TOKEN", None)
if (DESKTOP_LOCAL_EXPORT or DESKTOP_PREVIEW_CATALOG) and (not LOCAL_EXPORT_TOKEN or not re.fullmatch(r"[0-9a-f]{64}", LOCAL_EXPORT_TOKEN) or LOCAL_EXPORT_TOKEN == SESSION_TOKEN):
    raise RuntimeError("Invalid local export capability.")
LOCAL_EXPORT_JOB = "local-export"

BASE_DIR = Path(__file__).resolve().parent
DATA_ROOT = desktop_data_root(BASE_DIR, home=Path.home(), platform=sys.platform, environ=os.environ) if SESSION_TOKEN is not None else BASE_DIR
DOWNLOAD_ROOT = DATA_ROOT / "downloads"
RUNTIME_ROOT = DATA_ROOT / ".runtime"
ARCHIVE_ROOT = RUNTIME_ROOT / "archives"
JOBS_ROOT = RUNTIME_ROOT / "jobs"
INDEX_PATH = RUNTIME_ROOT / "download_index.json"
LAYOUT_MIGRATION_MARKER = RUNTIME_ROOT / "layout_v3_1.done"

# Hold the OS lock before migration or any application-state writes.
# The descriptor remains open for the entire worker lifetime.
DESKTOP_LOCK_FD = acquire_instance_lock(RUNTIME_ROOT) if SESSION_TOKEN is not None else None

# The desktop parent may explicitly request one import from a stopped legacy app.
LEGACY_ROOT = os.environ.pop("TTF_LEGACY_ROOT", None) if SESSION_TOKEN is not None else None
if LEGACY_ROOT is not None:
    import_legacy_index(Path(LEGACY_ROOT), INDEX_PATH, DOWNLOAD_ROOT)

# Provider modules derive paths during import. Isolate the dedicated desktop
# worker once, without changing the parent process or the legacy launcher.
HOST_HOME = Path.home()
HOST_ENV = dict(os.environ) if SESSION_TOKEN is not None else None
PROVIDER_WORK = None
if HOST_ENV is not None:
    PROVIDER_WORK, provider_env = prepare_provider_environment(RUNTIME_ROOT, HOST_ENV)
    for key in HOST_ENV.keys() - provider_env.keys():
        os.environ.pop(key, None)
    os.environ.update(provider_env)
    tempfile.tempdir = provider_env["TMPDIR"]

for directory in (DOWNLOAD_ROOT, ARCHIVE_ROOT, JOBS_ROOT):
    directory.mkdir(parents=True, exist_ok=True)

HOST = "127.0.0.1"
PORT = int(os.environ.get("SPOTDL_WEB_PORT", "5050"))

app = Flask(__name__)
app.config["JSON_SORT_KEYS"] = False


def local_request_allowed(host, origin=None, fetch_site=None, method="GET"):
    """Reject non-loopback authorities and browser cross-origin requests.

    This is defense in depth, not authentication of local processes.
    A separate per-session capability/private IPC is still required.
    """
    if not isinstance(host, str):
        return False
    allowed_hosts = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
    if PORT == 80:
        allowed_hosts.update({"127.0.0.1", "localhost"})
    if host.lower() not in allowed_hosts:
        return False
    if fetch_site is not None and fetch_site not in {"same-origin", "none"}:
        return False
    if origin is not None:
        if not isinstance(origin, str) or origin.lower() != ("http://" + host).lower():
            return False
    return True


@app.before_request
def reject_external_requests():
    if not local_request_allowed(request.host, request.headers.get("Origin"), request.headers.get("Sec-Fetch-Site"), request.method):
        return jsonify({"error": "Richiesta non consentita: l'app è solo locale."}), 403
    if not session_request_allowed(SESSION_TOKEN, request.headers.get(SESSION_HEADER)):
        return jsonify({"error": "Sessione non autorizzata."}), 403

    if request.path in {"/api/local-export", "/api/local-export/cancel", "/api/local-export/library", "/api/local-export/folder", "/api/local-export/spotify-config"}:
        if (DESKTOP_LOCAL_EXPORT or DESKTOP_PREVIEW_CATALOG) and LOCAL_EXPORT_TOKEN and session_request_allowed(LOCAL_EXPORT_TOKEN, request.headers.get("X-Track-To-File-Local-Export")):
            return None
        return jsonify({"error": "Local export is restricted to the desktop parent."}), 403
    if DESKTOP_PREVIEW_CATALOG and SPOTDL_OFFICIAL:
        # The renderer can poll its own job; mutations require the native parent.
        if request.method == "GET" and re.fullmatch(r"/api/status/[a-f0-9]{12}", request.path):
            return None
        if request.method == "POST" and (request.path == "/api/start" or re.fullmatch(r"/api/(cancel|open-folder)/[a-f0-9]{12}", request.path)):
            if session_request_allowed(LOCAL_EXPORT_TOKEN, request.headers.get("X-Track-To-File-Local-Export")) and LOCAL_EXPORT_TOKEN:
                return None
            return jsonify({"error": "Download requires the desktop parent."}), 403
    if DESKTOP_EXPORT_TEST and (
        (request.method == "GET" and request.path == f"/api/status/{DESKTOP_FIXTURE_JOB}")
        or (request.method in {"GET", "POST"} and request.path == f"/api/export/{DESKTOP_FIXTURE_JOB}")
    ):
        return None
    if (DESKTOP_PREVIEW_FIXTURE or DESKTOP_PREVIEW_CATALOG) and request.method == "POST" and request.path == "/api/preview":
        return None
    if DESKTOP_SPIKE and not (
        request.method in {"GET", "HEAD"}
        and (request.path in {"/", "/api/system", "/api/library"} or request.path.startswith("/static/"))
    ):
        return jsonify({"error": "Desktop prototype: read-only / prototipo in sola lettura."}), 403

jobs: dict[str, dict[str, Any]] = {}
jobs_lock = threading.Lock()
index_lock = threading.Lock()
processes: dict[str, subprocess.Popen[str]] = {}
processes_lock = threading.Lock()
metadata_cache: dict[str, tuple[int, int, dict[str, Any]]] = {}

SPOTIFY_URI_RE = re.compile(
    r"^spotify:(track|album|playlist|artist):[A-Za-z0-9]+$", re.IGNORECASE
)
SUPPORTED_MUSIC_TYPES = {"track", "album", "playlist", "artist"}
OUTPUT_LAYOUTS = {"content", "flat", "album", "artist", "artist_album", "content_artist_album"}
DEDICATED_LAYOUTS = {"content", "content_artist_album"}
RUNNING_STATUSES = {"queued", "resolving", "running", "canceling"}
APP_VERSION = "3.7"
PREVIEW_TTL = 60.0
STATUS_SCAN_INTERVAL = 3.0
preview_cache: OrderedDict[str, tuple[float, dict[str, str]]] = OrderedDict()
preview_cache_lock = threading.Lock()
MAX_VALIDATED_CANDIDATES = 5
PROVIDER_SEARCH_ATTEMPTS = 2
WINDOWS_RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def now_ts() -> float:
    return time.time()


def safe_job(job_id: str) -> dict[str, Any] | None:
    with jobs_lock:
        return jobs.get(job_id)


def add_log(job_id: str, line: str) -> None:
    if DESKTOP_PREVIEW_CATALOG:
        for value in _spotdl_credentials:
            if value:
                line = line.replace(value, "[redacted]")
    line = line.rstrip("\r\n")
    if not line:
        return
    with jobs_lock:
        job = jobs.get(job_id)
        if job:
            job["logs"].append(line)
            job["updated_at"] = now_ts()


def scan_mp3s(folder: Path | None) -> list[Path]:
    if folder is None or not folder.exists():
        return []
    return sorted(folder.rglob("*.mp3"), key=lambda path: path.as_posix().casefold())


def spotify_uri_to_url(value: str) -> str:
    match = SPOTIFY_URI_RE.fullmatch(value.strip())
    if not match:
        return value.strip()
    _, entity_type, entity_id = value.split(":", 2)
    return f"https://open.spotify.com/{entity_type.lower()}/{entity_id}"


def resolve_spotify_url(value: str) -> str:
    value = normalize_spotify_http(spotify_uri_to_url(value))
    if urlsplit(value).hostname == SHORT_HOST:
        value = resolve_short_link(value)
    if not is_music_url(value):
        raise SpotifyLinkError("Usa un link Spotify musicale completo.")
    return value


def canonical_spotify_key(value: str) -> str:
    # Index comparisons must not initiate network requests, including for
    # historical unresolved short links. New jobs always use resolved URLs.
    try:
        parsed = urlsplit(normalize_spotify_http(spotify_uri_to_url(value)))
    except SpotifyLinkError:
        return value.strip()
    return f"https://{parsed.netloc}{parsed.path.rstrip('/')}"


def detect_spotify_type(value: str) -> str | None:
    uri_match = SPOTIFY_URI_RE.fullmatch(value.strip())
    if uri_match:
        return uri_match.group(1).lower()

    parsed = urlparse(value.strip())
    parts = [part for part in parsed.path.split("/") if part]
    if parts and parts[0].startswith("intl-"):
        parts = parts[1:]
    if parts and parts[0] == "embed":
        parts = parts[1:]
    if parts and parts[0] in SUPPORTED_MUSIC_TYPES:
        return parts[0]
    return None


def validate_spotify_input(value: str) -> tuple[bool, str | None]:
    value = value.strip()
    if SPOTIFY_URI_RE.fullmatch(value):
        return True, None

    try:
        normalized = normalize_spotify_http(value)
    except SpotifyLinkError:
        return False, "Link Spotify non valido. Usa un indirizzo Spotify completo."
    if urlsplit(normalized).hostname != SHORT_HOST and not is_music_url(normalized):
        return False, "Usa un link Spotify musicale: brano, album/EP/compilation, playlist o artista."
    return True, None


def safe_folder_name(name: str) -> str:
    name = re.sub(r"[<>:\"/\\|?*\x00-\x1F]", "", name)
    name = re.sub(r"\s+", " ", name).strip(" .")
    if not name:
        name = "Spotify download"
    if name.split(".", 1)[0].upper() in WINDOWS_RESERVED_NAMES:
        name = f"_{name}"
    return name[:120].rstrip(" .") or "Spotify download"


def _read_index_unlocked() -> dict[str, dict[str, Any]]:
    """Only call while holding index_lock, or from load_index()."""
    try:
        raw = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (json.JSONDecodeError, OSError) as exc:
        raise RuntimeError(f"Indice dei download illeggibile; file preservato: {INDEX_PATH}") from exc
    if not isinstance(raw, dict):
        raise RuntimeError(f"Indice dei download non valido; file preservato: {INDEX_PATH}")
    normalized: dict[str, dict[str, Any]] = {}
    for key, value in raw.items():
        if isinstance(value, str):
            normalized[key] = {"folder": value}
        elif isinstance(value, dict) and (
            isinstance(value.get("folder"), str)
            or isinstance(value.get("destination_root"), str)
        ):
            normalized[key] = value
    return normalized


def _write_index_unlocked(data: dict[str, dict[str, Any]]) -> None:
    RUNTIME_ROOT.mkdir(parents=True, exist_ok=True)
    temp_path = INDEX_PATH.with_suffix(".tmp")
    temp_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temp_path.replace(INDEX_PATH)


def load_index() -> dict[str, dict[str, Any]]:
    with index_lock:
        return _read_index_unlocked()


def save_index(data: dict[str, dict[str, Any]]) -> None:
    with index_lock:
        _write_index_unlocked(data)


def path_is_within(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except (OSError, ValueError):
        return False


def normalize_destination_root(value: str | None, *, create: bool = False) -> Path:
    raw = str(value or "")
    if not DESKTOP_PREVIEW_CATALOG or not Path(raw).is_absolute():
        raw = raw.strip()
    if not raw:
        path = DOWNLOAD_ROOT
    else:
        # A native picker returns a literal absolute path, not shell syntax.
        expanded = raw if DESKTOP_PREVIEW_CATALOG and Path(raw).is_absolute() else (expand_host_path(raw, HOST_HOME, HOST_ENV) if HOST_ENV is not None else os.path.expandvars(os.path.expanduser(raw)))
        path = Path(expanded)
        if not path.is_absolute():
            raise ValueError("La cartella di destinazione deve essere un percorso assoluto.")

    path = path.resolve(strict=False)
    if path == BASE_DIR.resolve() or (SESSION_TOKEN is not None and path == DATA_ROOT.resolve()):
        raise ValueError("Non usare la cartella principale del programma come destinazione: scegli downloads o un'altra cartella.")
    protected = (
        RUNTIME_ROOT.resolve(),
        (BASE_DIR / ".runtime").resolve(),
        (BASE_DIR / ".venv").resolve(),
        (BASE_DIR / ".git").resolve(),
        (BASE_DIR / ".github").resolve(),
        (BASE_DIR / "templates").resolve(),
        (BASE_DIR / "static").resolve(),
    )
    if any(path == item or path_is_within(path, item) for item in protected):
        raise ValueError("Scegli una cartella diversa dalle cartelle interne del programma.")

    if path.exists() and not path.is_dir():
        raise ValueError("La destinazione indicata non è una cartella.")
    if create:
        path.mkdir(parents=True, exist_ok=True)
        if not os.access(path, os.W_OK):
            raise PermissionError(f"La cartella non è scrivibile: {path}")
    return path


def destination_profile_key(spotify_url: str, destination_root: Path, layout: str) -> str:
    canonical = canonical_spotify_key(spotify_url)
    if destination_root.resolve() == DOWNLOAD_ROOT.resolve() and layout == "content":
        # Mantiene esattamente la chiave usata fino alla v3.3.
        return canonical
    identity = f"{destination_root.resolve()}\0{layout}".encode("utf-8", errors="surrogatepass")
    digest = hashlib.sha256(identity).hexdigest()[:16]
    return f"{canonical}#dest={digest}"


def entry_destination_root(entry: dict[str, Any]) -> Path:
    raw = entry.get("destination_root")
    if isinstance(raw, str) and raw.strip():
        return (Path(expand_host_user(raw, HOST_HOME, HOST_ENV)) if HOST_ENV is not None else Path(raw).expanduser()).resolve(strict=False)
    return DOWNLOAD_ROOT.resolve()


def entry_content_folder(entry: dict[str, Any]) -> str:
    value = entry.get("content_folder")
    if not isinstance(value, str):
        # Compatibilità v3.3: folder era sempre una sottocartella di downloads.
        value = entry.get("folder") if isinstance(entry.get("folder"), str) else ""
    value = value.strip()
    if not value:
        return ""

    # L'indice è locale ma non deve mai poter trasformare una cancellazione di
    # una cartella dedicata in un percorso fuori dalla destinazione scelta.
    component = Path(value)
    if component.is_absolute() or len(component.parts) != 1 or value in {".", ".."}:
        return ""
    return value


def entry_open_folder(entry: dict[str, Any]) -> Path:
    root = entry_destination_root(entry)
    content_folder = entry_content_folder(entry)
    if content_folder:
        return root / content_folder
    return root


def indexed_entry_files(entry: dict[str, Any]) -> list[Path]:
    root = entry_destination_root(entry)
    raw_files = entry.get("files")
    files: list[Path] = []
    if isinstance(raw_files, list):
        for value in raw_files:
            if not isinstance(value, str) or not value.strip():
                continue
            candidate = (root / Path(value)).resolve(strict=False)
            if path_is_within(candidate, root) and candidate.is_file() and candidate.suffix.lower() == ".mp3":
                files.append(candidate)
        return sorted(set(files), key=lambda item: item.as_posix().casefold())

    folder = entry_open_folder(entry)
    if folder.exists():
        return scan_mp3s(folder)
    return []


def scan_layout_mp3s(root: Path, layout: str) -> list[Path]:
    if not root.exists():
        return []
    if layout == "flat":
        return sorted(
            (path for path in root.glob("*.mp3") if path.is_file()),
            key=lambda item: item.name.casefold(),
        )
    return scan_mp3s(root)


def file_signature(path: Path) -> tuple[int, int]:
    try:
        stat = path.stat()
    except OSError:
        return (0, 0)
    return (stat.st_mtime_ns, stat.st_size)


def choose_download_plan(
    spotify_url: str,
    title: str,
    entity_type: str,
    destination_root: Path,
    layout: str,
    *, export_format=None,
) -> dict[str, Any]:
    # Reserve the directory name and update the index atomically. Concurrent
    # album/playlist jobs cannot lose index entries or select the same folder.
    with index_lock:
        return _choose_download_plan_locked(spotify_url, title, entity_type, destination_root, layout, export_format=export_format)


def _choose_download_plan_locked(
    spotify_url: str,
    title: str,
    entity_type: str,
    destination_root: Path,
    layout: str,
    *, export_format=None,
) -> dict[str, Any]:
    key = destination_profile_key(spotify_url, destination_root, layout)
    if export_format is not None:
        key = f"desktop-export:{export_format}:{key}"
    index = _read_index_unlocked()
    mapped = dict(index.get(key) or {})
    dedicated = layout in DEDICATED_LAYOUTS

    content_folder = ""
    if dedicated:
        content_folder = entry_content_folder(mapped)
        if not content_folder:
            base_name = safe_folder_name(title)
            candidate_name = base_name
            suffix = 2
            occupied: set[str] = set()
            for item in index.values():
                try:
                    same_root = entry_destination_root(item) == destination_root.resolve()
                except OSError:
                    same_root = False
                item_folder = entry_content_folder(item)
                if same_root and item_folder:
                    occupied.add(item_folder.casefold())
            while candidate_name.casefold() in occupied or (destination_root / candidate_name).exists():
                candidate_name = f"{base_name} ({suffix})"
                suffix += 1
            content_folder = candidate_name

    scope_root = destination_root / content_folder if content_folder else destination_root
    if not path_is_within(scope_root, destination_root):
        raise ValueError("La sottocartella punta fuori dalla destinazione selezionata.")
    if export_format is not None and (scope_root.resolve() != scope_root or any(path_is_within(scope_root, p) for p in (BASE_DIR, DATA_ROOT))):
        raise ValueError("Output folder overlaps application data.")
    scope_root.mkdir(parents=True, exist_ok=True)

    mapped.update(
        {
            "folder": content_folder or destination_root.name,
            "destination_root": str(destination_root),
            "content_folder": content_folder,
            "layout": layout,
            "title": title,
            "type": entity_type,
            "url": canonical_spotify_key(spotify_url),
            "last_used": now_ts(),
        }
    )
    if export_format is not None:
        mapped.update(export_format=export_format)
        mapped.setdefault("files", [])
    mapped.setdefault("created_at", now_ts())
    if not dedicated and "files" not in mapped:
        # A shared destination must never fall back to scanning the whole music library.
        mapped["files"] = []
    index[key] = mapped
    _write_index_unlocked(index)

    existing_files = indexed_entry_files(mapped) if export_format is None else []
    scan_root = scope_root if dedicated else destination_root
    baseline = {
        str(path.resolve(strict=False)): file_signature(path)
        for path in scan_layout_mp3s(scan_root, layout)
    } if not dedicated and export_format is None else {}

    return {
        "index_key": key,
        "entry": mapped,
        "destination_root": destination_root,
        "content_folder": content_folder,
        "layout": layout,
        "dedicated": dedicated,
        "scan_root": scan_root,
        "archive_root": scope_root if dedicated else destination_root,
        "open_folder": scope_root if dedicated else destination_root,
        "existing_files": existing_files,
        "baseline": baseline,
    }


def collect_plan_files(plan: dict[str, Any]) -> list[Path]:
    files: set[Path] = {
        path.resolve(strict=False)
        for path in plan.get("existing_files", [])
        if isinstance(path, Path) and path.exists()
    }
    scan_root: Path = plan["scan_root"]
    layout = str(plan.get("layout") or "content")
    if plan.get("dedicated"):
        files.update(path.resolve(strict=False) for path in scan_layout_mp3s(scan_root, layout))
    else:
        baseline: dict[str, tuple[int, int]] = plan.get("baseline") or {}
        for path in scan_layout_mp3s(scan_root, layout):
            resolved = path.resolve(strict=False)
            if baseline.get(str(resolved)) != file_signature(resolved):
                files.add(resolved)
    return sorted((path for path in files if path_is_within(path, plan["archive_root"])), key=lambda item: item.as_posix().casefold())


def update_index_files(plan: dict[str, Any], files: list[Path]) -> None:
    with index_lock:
        _update_index_files_locked(plan, files)


def _update_index_files_locked(plan: dict[str, Any], files: list[Path], receipts=None) -> None:
    index = _read_index_unlocked()
    key = str(plan["index_key"])
    entry = dict(index.get(key) or plan.get("entry") or {})
    root: Path = plan["destination_root"]
    relative_files: list[str] = []
    for path in files:
        try:
            relative_files.append(path.resolve(strict=False).relative_to(root.resolve()).as_posix())
        except (OSError, ValueError):
            continue
    entry["files"] = sorted(set(relative_files), key=str.casefold)
    if receipts is not None:
        previous = entry.get("export_receipts", {})
        previous = previous if isinstance(previous, dict) else {}
        replaced = {value["path"] for value in receipts.values()}
        previous = {key: value for key, value in previous.items() if isinstance(value, dict) and value.get("path") not in replaced}
        entry["export_receipts"] = {key: value for key, value in {**previous, **receipts}.items()
                                    if isinstance(value, dict) and value.get("path") in entry["files"]}
    entry["last_used"] = now_ts()
    index[key] = entry
    _write_index_unlocked(index)


def fetch_spotify_preview(spotify_url: str, *, refresh: bool = False) -> dict[str, str]:
    if DESKTOP_PREVIEW_CATALOG and SPOTDL_OFFICIAL:
        manifest = direct_spotdl_manifest(spotify_url, refresh=refresh)
        return {key: manifest[key] for key in ("source", "title", "canonical_url", "catalog_url")} | {
            "type": manifest["entity_type"], "thumbnail": ""}
    key = spotify_uri_to_url(spotify_url).strip()
    if not refresh:
        with preview_cache_lock:
            cached = preview_cache.get(key)
            if cached and time.monotonic() - cached[0] < PREVIEW_TTL:
                preview_cache.move_to_end(key)
                return dict(cached[1])
    if DESKTOP_PREVIEW_FIXTURE or DESKTOP_PREVIEW_CATALOG:
        if DESKTOP_PREVIEW_CATALOG:
            from musicbrainz_preview import catalog_preview

            result = catalog_preview(key)
        else:
            from desktop.preview_fixture import fixture_preview

            result = fixture_preview(key)
        with preview_cache_lock:
            preview_cache[key] = (time.monotonic(), dict(result))
            preview_cache.move_to_end(key)
            while len(preview_cache) > 64:
                preview_cache.popitem(last=False)
        return result
    canonical_url = resolve_spotify_url(spotify_url)
    endpoint = f"https://open.spotify.com/oembed?url={quote(canonical_url, safe='')}"
    req = Request(endpoint, headers={"User-Agent": "Mozilla/5.0 SpotifyToMP3LocalApp/3.6.1"})
    with urlopen(req, timeout=20) as response:
        payload = json.load(response)

    title = str(payload.get("title", "")).strip()
    if not title:
        raise ValueError("Spotify non ha restituito il titolo del contenuto.")

    result = {
        "title": title,
        "thumbnail": str(payload.get("thumbnail_url", "")).strip(),
        "type": detect_spotify_type(canonical_url) or detect_spotify_type(spotify_url) or "music",
        "canonical_url": canonical_url,
    }
    with preview_cache_lock:
        for cache_key in {key, canonical_url}:
            preview_cache[cache_key] = (time.monotonic(), dict(result))
            preview_cache.move_to_end(cache_key)
        while len(preview_cache) > 64:
            preview_cache.popitem(last=False)
    return result


def apply_music_folder_template(folder: Path, entity_type: str, title: str) -> None:
    """Best effort metadata refresh for the native file manager."""
    if not folder.exists():
        return

    if sys.platform == "darwin":
        # Finder does not expose the same music columns as Windows Explorer,
        # but Spotlight/Quick Look can read the ID3 tags. Ask macOS to refresh
        # its metadata index after a completed download without blocking the UI.
        if not scan_mp3s(folder):
            return
        try:
            subprocess.Popen(
                ["mdimport", str(folder)],
                env=HOST_ENV,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError:
            pass
        return

    if os.name != "nt":
        return

    desktop_ini = folder / "desktop.ini"
    content = (
        "[ViewState]\r\n"
        "Mode=\r\n"
        "Vid=\r\n"
        "FolderType=Music\r\n\r\n"
        "[.ShellClassInfo]\r\n"
        "ConfirmFileOp=0\r\n"
        f"InfoTip={title} - file musicali MP3 con tag ID3\r\n"
    )
    try:
        # utf-16 writes the BOM expected by Explorer for Unicode desktop.ini files.
        desktop_ini.write_text(content, encoding="utf-16")
        no_window = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        subprocess.run(
            ["attrib", "+h", "+s", str(desktop_ini)],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=no_window,
        )
        # The read-only attribute tells Explorer to process desktop.ini for the folder.
        subprocess.run(
            ["attrib", "+r", str(folder)],
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=no_window,
        )

        # Ask Explorer to refresh the folder without restarting explorer.exe.
        try:
            import ctypes

            SHCNE_UPDATEDIR = 0x00001000
            SHCNF_PATHW = 0x0005
            ctypes.windll.shell32.SHChangeNotify(
                SHCNE_UPDATEDIR,
                SHCNF_PATHW,
                ctypes.c_wchar_p(str(folder)),
                None,
            )
        except Exception:
            pass
    except OSError:
        pass


def apply_music_templates_tree(folder: Path, entity_type: str, title: str) -> None:
    """Refresh music metadata for the native file manager."""
    if sys.platform == "darwin":
        # One recursive Spotlight import is enough for the complete tree.
        apply_music_folder_template(folder, entity_type, title)
        return

    directories = {folder}
    directories.update(path.parent for path in scan_mp3s(folder))
    for directory in sorted(directories, key=lambda item: len(item.parts)):
        apply_music_folder_template(directory, entity_type, title)


def apply_music_templates_files(files: list[Path], entity_type: str, title: str) -> None:
    """Refresh only directories that contain files belonging to the current download."""
    directories = {path.parent for path in files if path.exists()}
    for directory in sorted(directories, key=lambda item: len(item.parts)):
        apply_music_folder_template(directory, entity_type, title)


def layout_directory(root, layout, album, artist, album_artist):
    if layout == "album":
        return root / album
    if layout == "artist":
        return root / artist
    if layout in {"artist_album", "content_artist_album"}:
        return root / album_artist / album
    return root


def output_template_for(plan: dict[str, Any], entity_type: str, options: dict[str, Any]) -> str:
    layout = str(plan.get("layout") or "content")
    root: Path = plan["archive_root"] if layout in DEDICATED_LAYOUTS else plan["destination_root"]

    directory = layout_directory(root, layout, "{album}", "{artist}", "{album-artist}")

    if entity_type == "playlist" and options.get("playlist_numbering", False):
        filename = "{list-position} {title}.{output-ext}"
    else:
        # The final zero-padding and multi-disc rule is applied from the ID3 tags
        # after spotDL finishes. Keeping track/disc in the temporary name also
        # reduces collisions before normalization.
        filename = "{disc-number}-{track-number} {title}.{output-ext}"
    return str(directory / filename)


def safe_filename_component(value: str, fallback: str = "Traccia") -> str:
    value = re.sub(r'[<>:"/\\|?*\x00-\x1F]', "", value)
    value = re.sub(r"\s+", " ", value).strip(" .")
    return (value or fallback)[:150].rstrip(" .") or fallback


def parse_tag_number(value: Any) -> int | None:
    match = re.match(r"\s*(\d+)", str(value or ""))
    if not match:
        return None
    try:
        return int(match.group(1))
    except ValueError:
        return None


def parse_tag_total(value: Any) -> int | None:
    """Return the denominator from ID3 values such as ``1/2`` when present."""
    match = re.match(r"\s*\d+\s*/\s*(\d+)", str(value or ""))
    if not match:
        return None
    try:
        total = int(match.group(1))
    except ValueError:
        return None
    return total if total > 0 else None


def parse_spotdl_temp_stem(value: str) -> tuple[int | None, int | None, str]:
    """Read the temporary ``disc-track title`` shape used during downloads."""
    match = re.match(r"^\s*(\d+)\s*-\s*(\d+)\s+(.+?)\s*$", value)
    if not match:
        return None, None, ""
    try:
        disc = int(match.group(1))
        track = int(match.group(2))
    except ValueError:
        return None, None, ""
    return disc, track, match.group(3).strip()


def parse_leading_number(value: str) -> int | None:
    match = re.match(r"\s*0*(\d+)(?:\s|[-_.])", value)
    if not match:
        return None
    try:
        return int(match.group(1))
    except ValueError:
        return None


def normalize_downloaded_filenames(
    files: list[Path],
    root: Path,
    entity_type: str,
    *,
    playlist_numbering: bool = False,
) -> list[Path]:
    """Rename only this download's MP3s to ``NN Titolo.mp3`` using ID3 metadata."""
    files = [path for path in files if path.exists() and path.suffix.lower() == ".mp3"]
    if not files:
        return []

    rows = [(path, read_mp3_metadata(path, root)) for path in files]
    parsed_rows: list[tuple[Path, dict[str, Any], int, int | None, int | None, str]] = []
    discs: set[int] = set()
    declared_disc_totals: set[int] = set()

    for path, data in rows:
        temp_disc, temp_track, temp_title = parse_spotdl_temp_stem(path.stem)
        track = parse_tag_number(data.get("track")) or temp_track
        disc = parse_tag_number(data.get("disc")) or temp_disc or 1
        disc_total = parse_tag_total(data.get("disc"))
        if track is not None:
            discs.add(disc)
        if disc_total is not None:
            declared_disc_totals.add(disc_total)
        parsed_rows.append((path, data, disc, track, disc_total, temp_title))

    # ``1/1`` is a normal single-disc album. A denominator > 1 lets us preserve
    # multi-disc prefixes even when a partial download currently contains only disc 1.
    multi_disc = (
        len(discs) > 1
        or any(disc > 1 for disc in discs)
        or any(total > 1 for total in declared_disc_totals)
    )
    normalized: list[Path] = []

    for path, data, disc, track, _disc_total, temp_title in parsed_rows:
        title = str(data.get("title") or "").strip()
        playlist_position = parse_leading_number(path.stem) if playlist_numbering and entity_type == "playlist" else None

        # If metadata reading is unavailable for a specific file, recover the title
        # from spotDL's temporary name instead of leaving ``1-02`` on single-disc albums.
        if not title or title == path.stem:
            title = temp_title
        if not title:
            normalized.append(path)
            continue

        if playlist_position is not None:
            prefix = f"{playlist_position:02d} "
        elif track is not None:
            prefix = f"{disc}-{track:02d} " if multi_disc else f"{track:02d} "
        else:
            prefix = ""

        target = path.with_name(safe_filename_component(prefix + title) + path.suffix.lower())
        if target == path:
            normalized.append(path)
            continue

        if target.exists() and target.resolve() != path.resolve():
            base = target.stem
            counter = 2
            while target.exists():
                target = target.with_name(f"{base} ({counter}){path.suffix.lower()}")
                counter += 1

        try:
            old_key = str(path)
            path.rename(target)
            metadata_cache.pop(old_key, None)
            normalized.append(target)
        except OSError:
            normalized.append(path)

    return sorted(set(normalized), key=lambda item: item.as_posix().casefold())


def normalize_legacy_library_filenames(folder: Path, entity_type: str) -> None:
    """Preserve the original v3.1 migration naming for pre-existing libraries.

    v3.4 deliberately does not apply its new ``NN Titolo.mp3`` convention as a
    new startup-wide migration. This helper keeps the already-established v3.1
    migration behavior unchanged for installations that still need that old
    marker to run.
    """
    mp3s = scan_mp3s(folder)
    if not mp3s:
        return

    rows = [(path, read_mp3_metadata(path, folder)) for path in mp3s]
    discs = {
        parse_tag_number(data.get("disc")) or 1
        for _, data in rows
        if parse_tag_number(data.get("track")) is not None
    }
    multi_disc = len(discs) > 1 or any(disc > 1 for disc in discs)

    for path, data in rows:
        title = str(data.get("title") or "").strip()
        artist = str(data.get("artist") or "").strip()
        track = parse_tag_number(data.get("track"))
        disc = parse_tag_number(data.get("disc")) or 1

        if not title or title == path.stem:
            continue

        if entity_type == "playlist":
            prefix = f"{track:02d} - " if track is not None else ""
            descriptive = f"{artist} - {title}" if artist else title
            stem = prefix + descriptive
        elif entity_type in {"album", "artist"}:
            if track is not None:
                prefix = f"{disc}-{track:02d} - " if multi_disc else f"{track:02d} - "
            else:
                prefix = ""
            stem = prefix + title
        else:
            stem = f"{artist} - {title}" if artist else title

        target = path.with_name(safe_filename_component(stem) + path.suffix.lower())
        if target == path:
            continue

        if target.exists() and target.resolve() != path.resolve():
            base = target.stem
            counter = 2
            while target.exists():
                target = target.with_name(f"{base} ({counter}){path.suffix.lower()}")
                counter += 1

        try:
            path.rename(target)
            metadata_cache.pop(str(path), None)
        except OSError:
            continue


def infer_entity_type_from_files(folder: Path) -> str:
    rows = [read_mp3_metadata(path, folder) for path in scan_mp3s(folder)]
    if len(rows) == 1:
        return "track"
    albums = {str(row.get("album") or "").strip().casefold() for row in rows}
    albums.discard("")
    if len(albums) == 1 and safe_folder_name(next(iter(albums))).casefold() == safe_folder_name(folder.name).casefold():
        return "album"
    return "playlist"

def migrate_existing_library_once() -> None:
    """One-time v3.1 migration for old strict filenames and folder templates."""
    if LAYOUT_MIGRATION_MARKER.exists():
        return

    try:
        index = load_index()
        entries_by_folder = {
            entry.get("folder"): entry
            for entry in index.values()
            if isinstance(entry, dict) and entry.get("folder")
        }
        for folder in DOWNLOAD_ROOT.iterdir():
            if not folder.is_dir():
                continue
            entry = entries_by_folder.get(folder.name, {})
            entity_type = str(entry.get("type") or infer_entity_type_from_files(folder))
            title = str(entry.get("title") or folder.name)
            normalize_legacy_library_filenames(folder, entity_type)
            apply_music_templates_tree(folder, entity_type, title)
        LAYOUT_MIGRATION_MARKER.write_text(str(now_ts()), encoding="utf-8")
    except OSError:
        # A failed migration is harmless; it will be retried next start.
        return



# Keep the original CLI commands, but supply the official Spotify settings only
# inside the child. Credentials never become OS command-line arguments or files.
OFFICIAL_CLI_BOOTSTRAP = """import json, runpy, sys
client_id, client_secret, token = json.loads(sys.stdin.readline())
sys.stdin.close()
sys.argv = ['spotdl', *sys.argv[1:], '--use-official-api', '--no-cache', '--client-id', client_id, '--client-secret', client_secret]
if token:
    sys.argv.extend(['--auth-token', token])
runpy.run_module("spotdl", run_name="__main__")
"""


def run_process(job_id: str, cmd: list[str]) -> int:
    if (safe_job(job_id) or {}).get("cancel_requested"):
        return -1
    official = DESKTOP_PREVIEW_CATALOG
    if official:
        if not SPOTDL_OFFICIAL or not all(_spotdl_credentials[:2]) or cmd[:3] != [sys.executable, "-m", "spotdl"]:
            raise RuntimeError("Official spotDL configuration required.")
        cmd = [sys.executable, "-c", OFFICIAL_CLI_BOOTSTRAP, *cmd[3:]]
    process = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE if official else None,
        cwd=PROVIDER_WORK if PROVIDER_WORK is not None else BASE_DIR,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        start_new_session=os.name != "nt",
    )
    with processes_lock:
        processes[job_id] = process
    with jobs_lock:
        if job_id in jobs:
            jobs[job_id]["pid"] = process.pid

    if official:
        assert process.stdin is not None
        try:
            process.stdin.write(json.dumps(_spotdl_credentials) + "\n")
            process.stdin.close()
        except (BrokenPipeError, OSError):
            terminate_job_process(job_id)
    if (safe_job(job_id) or {}).get("cancel_requested"):
        terminate_job_process(job_id)
    assert process.stdout is not None
    for raw_line in iter(process.stdout.readline, ""):
        if raw_line:
            for part in raw_line.replace("\r", "\n").splitlines():
                add_log(job_id, part)

    return_code = process.wait()
    with processes_lock:
        processes.pop(job_id, None)
    return return_code


def terminate_job_process(job_id: str) -> bool:
    with processes_lock:
        process = processes.get(job_id)
    if process is None or process.poll() is not None:
        return False

    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        else:
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except (ProcessLookupError, PermissionError):
                process.terminate()
        return True
    except OSError:
        return False


def read_mp3_metadata(path: Path, root: Path) -> dict[str, Any]:
    stat = path.stat()
    cache_key = str(path)
    cached = metadata_cache.get(cache_key)
    if cached and cached[0] == stat.st_mtime_ns and cached[1] == stat.st_size:
        return {**cached[2], "path": path.relative_to(root).as_posix()}

    relative = path.relative_to(root).as_posix()
    data: dict[str, Any] = {
        "path": relative,
        "filename": path.name,
        "track": "",
        "disc": "",
        "title": path.stem,
        "artist": "",
        "album_artist": "",
        "album": "",
        "year": "",
        "genre": "",
        "duration": "",
        "isrc": "",
        "spotify_url": "",
        "source_url": "",
        "size": stat.st_size,
    }

    def first_tag(tags: Any, *names: str, default: str = "") -> str:
        for name in names:
            try:
                value = tags.get(name)
            except Exception:
                value = None
            if isinstance(value, (list, tuple)):
                value = value[0] if value else None
            if value is not None and str(value).strip():
                return str(value).strip()
        return default

    try:
        # mutagen.mp3.MP3(..., easy=True) is not a valid EasyID3 API and was the
        # reason the old web table silently showed dashes. Mutagen.File is.
        from mutagen import File as MutagenFile

        audio = MutagenFile(path, easy=True)
        if audio is None:
            raise ValueError("Formato MP3 non riconosciuto")
        tags = audio.tags or {}
        info = getattr(audio, "info", None)
        data.update(
            {
                "track": first_tag(tags, "tracknumber", "track"),
                "disc": first_tag(tags, "discnumber", "disc"),
                "title": first_tag(tags, "title", default=path.stem),
                "artist": first_tag(tags, "artist", "albumartist"),
                "album_artist": first_tag(tags, "albumartist", "artist"),
                "album": first_tag(tags, "album"),
                "year": first_tag(tags, "date", "year"),
                "genre": first_tag(tags, "genre"),
                "duration": format_duration(float(info.length)) if info and getattr(info, "length", None) else "",
            }
        )
    except Exception:
        # Fallback for unusual ID3 layouts.
        try:
            from mutagen.mp3 import MP3

            audio = MP3(path)
            tags = audio.tags or {}

            def frame(frame_id: str, default: str = "") -> str:
                value = tags.get(frame_id)
                text = getattr(value, "text", None)
                if isinstance(text, (list, tuple)) and text:
                    return str(text[0]).strip()
                return str(text or default).strip()

            data.update(
                {
                    "track": frame("TRCK"),
                    "disc": frame("TPOS"),
                    "title": frame("TIT2", path.stem),
                    "artist": frame("TPE1"),
                    "album_artist": frame("TPE2"),
                    "album": frame("TALB"),
                    "year": frame("TDRC") or frame("TYER"),
                    "genre": frame("TCON"),
                    "duration": format_duration(float(audio.info.length)),
                }
            )
        except Exception:
            pass

    # spotDL writes the original Spotify URL (WOAS), ISRC (TSRC) and the
    # selected audio source (COMM).  They let v3.5 verify playlist completeness
    # by Spotify identity instead of guessing from filenames.
    raw_read_ok = False
    try:
        from mutagen.mp3 import MP3

        raw_audio = MP3(path)
        raw_read_ok = True
        raw_tags = raw_audio.tags or {}
        woas = raw_tags.getall("WOAS") if hasattr(raw_tags, "getall") else []
        if woas:
            data["spotify_url"] = str(getattr(woas[0], "url", "") or "").strip()
        tsrc = raw_tags.get("TSRC")
        tsrc_text = getattr(tsrc, "text", None)
        if isinstance(tsrc_text, (list, tuple)) and tsrc_text:
            data["isrc"] = str(tsrc_text[0]).strip()
        comments = raw_tags.getall("COMM") if hasattr(raw_tags, "getall") else []
        for comment in comments:
            text = getattr(comment, "text", None)
            if isinstance(text, (list, tuple)) and text:
                candidate = str(text[0]).strip()
            else:
                candidate = str(text or "").strip()
            if candidate.startswith(("http://", "https://")):
                data["source_url"] = candidate
                break
    except Exception:
        pass

    # Do not keep a partially written or unreadable MP3 in the cache.
    if raw_read_ok and data["duration"] and file_signature(path) == (stat.st_mtime_ns, stat.st_size):
        metadata_cache[cache_key] = (stat.st_mtime_ns, stat.st_size, dict(data))
    return data


def format_duration(seconds: float) -> str:
    seconds_i = max(0, int(round(seconds)))
    minutes, seconds_i = divmod(seconds_i, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{seconds_i:02d}" if hours else f"{minutes}:{seconds_i:02d}"


def file_row_sort_key(row: dict[str, Any]) -> tuple[int, int, str]:
    disc = parse_tag_number(row.get("disc")) or 1
    track = parse_tag_number(row.get("track")) or 999999
    return disc, track, str(row.get("path") or "").casefold()


def build_file_rows(files: list[Path], root: Path | None) -> list[dict[str, Any]]:
    if root is None:
        return []
    rows: list[dict[str, Any]] = []
    for path in files:
        try:
            if path.is_file() and path.suffix.lower() == ".mp3":
                rows.append(read_mp3_metadata(path, root))
        except (FileNotFoundError, PermissionError, OSError, ValueError):
            # A subprocess may be finalizing/renaming this file concurrently.
            # The next status poll will pick it up again without a HTTP 500.
            continue
    return sorted(rows, key=file_row_sort_key)


def current_job_files(job: dict[str, Any]) -> list[Path]:
    plan = job.get("plan")
    if isinstance(plan, dict):
        completed = job.get("files")
        if job.get("status") not in RUNNING_STATUSES and isinstance(completed, list):
            return [path for path in completed if isinstance(path, Path) and path.exists()]
        return collect_plan_files(plan)

    folder = job.get("dir")
    return scan_mp3s(folder) if isinstance(folder, Path) else []


def canonical_track_url(value: Any) -> str:
    match = re.search(r"https?://open\.spotify\.com/track/([A-Za-z0-9]+)", str(value or ""))
    if match:
        return f"https://open.spotify.com/track/{match.group(1)}"
    return ""


def load_spotdl_manifest(path: Path, *, strict=False) -> list[dict[str, Any]]:
    try:
        if strict:
            with path.open("rb") as handle:
                raw = handle.read(5 * 1024 * 1024 + 1)
            if len(raw) > 5 * 1024 * 1024:
                raise ValueError("spotDL manifest is too large.")
            payload = json.loads(raw.decode("utf-8"))
        else:
            payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Manifest Spotify non leggibile: {exc}") from exc
    return validate_spotdl_rows(payload, strict=strict)


def validate_spotdl_rows(payload, *, strict=False):
    if not isinstance(payload, list):
        raise RuntimeError("Il manifest Spotify non contiene una lista di tracce.")
    if strict and not 1 <= len(payload) <= 500:
        raise ValueError("Invalid spotDL manifest size (1–500 tracks).")
    tracks: list[dict[str, Any]] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        url = canonical_track_url(item.get("url"))
        if strict and (not isinstance(item.get("url"), str) or
                       not re.fullmatch(r"https://open\.spotify\.com/track/[A-Za-z0-9]+", item["url"])):
            raise ValueError("Invalid Spotify track URL in spotDL manifest.")
        if not url:
            continue
        if strict and item.get("list_length") is not None and (type(item["list_length"]) is not int or item["list_length"] < 0):
            raise ValueError("Invalid spotDL manifest list length.")
        row = dict(item)
        row["url"] = url
        tracks.append(row)
    if strict and (len(tracks) != len(payload) or manifest_declared_count(tracks) != len(tracks)):
        raise ValueError("Incomplete or invalid spotDL manifest (1–500 tracks).")
    return tracks


def manifest_declared_count(manifest: list[dict[str, Any]]) -> int:
    declared = 0
    for song in manifest:
        try:
            declared = max(declared, int(song.get("list_length") or 0))
        except (TypeError, ValueError):
            pass
    return max(declared, len(manifest))


def manifest_merge_key(song: dict[str, Any]) -> str:
    """Keep repeated playlist entries distinct while merging metadata retries."""
    url = canonical_track_url(song.get("url"))
    if not url:
        return ""
    position = parse_tag_number(song.get("list_position"))
    return f"{url}#pos:{position}" if position else url


def merge_spotify_manifests(*manifests: list[dict[str, Any]]) -> list[dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for manifest in manifests:
        for song in manifest:
            key = manifest_merge_key(song)
            if not key:
                continue
            previous = merged.get(key)
            if previous is None:
                merged[key] = dict(song)
                continue
            # Retry responses can fill fields that were absent on the first pass.
            combined = dict(previous)
            for field, value in song.items():
                if value not in (None, "", [], {}) and combined.get(field) in (None, "", [], {}):
                    combined[field] = value
            merged[key] = combined

    def order_key(item: dict[str, Any]) -> tuple[int, int, int]:
        position = parse_tag_number(item.get("list_position"))
        disc = parse_tag_number(item.get("disc_number")) or 1
        track = parse_tag_number(item.get("track_number")) or 0
        return (position or 10**9, disc, track)

    return sorted(merged.values(), key=order_key)


def song_identity(song: dict[str, Any], playlist_numbering: bool) -> str:
    url = canonical_track_url(song.get("url"))
    if not url:
        return ""
    if playlist_numbering:
        position = parse_tag_number(song.get("list_position")) or parse_tag_number(song.get("track_number"))
        return f"{url}#pos:{position or 0}"
    return url


def make_manifest_track_rows(
    manifest: list[dict[str, Any]], declared_count: int, playlist_numbering: bool
) -> list[dict[str, Any]]:
    """Prepare the expected track list before the audio search begins.

    Every row is derived from Spotify metadata, including repeated occurrences
    of the same track. Missing manifest entries remain visible but anonymous.
    """
    result: list[dict[str, Any]] = []
    for index, song in enumerate(manifest):
        identity = song_identity(song, playlist_numbering)
        position = parse_tag_number(song.get("list_position"))
        track_number = parse_tag_number(song.get("track_number"))
        disc_number = parse_tag_number(song.get("disc_number"))
        artists = song.get("artists") or []
        if isinstance(artists, str):
            artists = [artists]
        artist = ", ".join(str(value) for value in artists if value) or str(song.get("artist") or "")
        duration = song.get("duration")
        try:
            formatted_duration = format_duration(float(duration)) if duration is not None else ""
        except (ValueError, TypeError, OverflowError):
            formatted_duration = ""
        if position is not None:
            display_number = str(position).zfill(2)
        elif track_number is not None:
            prefix = f"{disc_number}-" if disc_number and disc_number > 1 else ""
            display_number = f"{prefix}{str(track_number).zfill(2)}"
        else:
            display_number = str(index + 1).zfill(2)
        result.append({
            "key": f"{identity}@{index}",
            "identity": identity,
            "number": display_number,
            "title": str(song.get("name") or song.get("title") or "Titolo non disponibile"),
            "artist": artist,
            "album": str(song.get("album_name") or song.get("album") or ""),
            "duration": formatted_duration,
            "isrc": str(song.get("isrc") or "").strip().upper(),
            "unknown": False,
        })
    for gap in range(max(0, declared_count - len(manifest))):
        result.append({
            "key": f"missing-metadata-{gap}", "identity": "", "number": "—",
            "title": "Traccia non restituita da Spotify", "artist": "", "album": "",
            "duration": "", "isrc": "", "unknown": True,
        })
    return result


def build_track_status_rows(job: dict[str, Any], files: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Combine Spotify's expected rows with files actually seen during polling.

    This function does not guess based on filename or declare an MP3 ready before
    it has been found on disk. It works while a spotDL subprocess is still running.
    """
    playlist_numbering = bool((job.get("options") or {}).get("playlist_numbering")) and job.get("entity_type") == "playlist"
    file_by_identity: dict[str, list[dict[str, Any]]] = {}
    isrc_files: dict[str, list[dict[str, Any]]] = {}
    for file_row in files:
        url = canonical_track_url(file_row.get("spotify_url"))
        track = parse_tag_number(file_row.get("track")) or 0
        identity = f"{url}#pos:{track}" if playlist_numbering and url else url
        if identity:
            file_by_identity.setdefault(identity, []).append(file_row)
        if file_row.get("isrc") and not url:
            lookup = str(file_row["isrc"]).upper()
            if playlist_numbering:
                lookup += f"#{track}"
            isrc_files.setdefault(lookup, []).append(file_row)

    file_by_path = {row.get("path"): row for row in files}
    known_paths = dict(job.get("identity_files") or {})
    progress = dict(job.get("track_progress") or {})
    confirmed = set(job.get("present_identities") or set())
    terminal = job.get("status") not in RUNNING_STATUSES
    rows: list[dict[str, Any]] = []
    for row in job.get("manifest_tracks") or []:
        view = dict(row)
        identity = row.get("identity") or ""
        expected = _duration_text_to_seconds(row.get("duration"))
        def compatible(file):
            actual = _duration_text_to_seconds(file.get("duration"))
            return actual is not None and actual > 0 and (expected is None or expected <= 0 or abs(actual - expected) <= 8)
        match = next((file for file in file_by_identity.get(identity, []) if compatible(file)), None)
        if match is None and row.get("isrc"):
            isrc_key = row["isrc"]
            if playlist_numbering:
                isrc_key += f"#{parse_tag_number(row.get('number')) or 0}"
            possible = [file for file in isrc_files.get(isrc_key, []) if compatible(file)]
            if len(possible) == 1:
                match = possible[0]
        if match is None and identity in confirmed:
            known = file_by_path.get(known_paths.get(identity))
            if known and not known.get("spotify_url") and compatible(known):
                match = known
        if match is not None or (identity and identity in confirmed and not terminal):
            view["state"] = "ready"
        elif row.get("unknown"):
            view["state"] = "missing" if terminal else "unknown"
        elif terminal:
            view["state"] = "canceled" if job.get("status") == "canceled" else "missing"
        else:
            view["state"] = progress.get(identity, "waiting")
        view["file_path"] = match.get("path") if match else None
        rows.append(view)
    return rows


def _duration_text_to_seconds(value: Any) -> int | None:
    text = str(value or "").strip()
    if not text:
        return None
    parts = text.split(":")
    try:
        values = [int(part) for part in parts]
    except ValueError:
        return None
    if len(values) == 2:
        return values[0] * 60 + values[1]
    if len(values) == 3:
        return values[0] * 3600 + values[1] * 60 + values[2]
    return None


def manifest_presence(
    manifest: list[dict[str, Any]],
    files: list[Path],
    root: Path,
    playlist_numbering: bool,
) -> dict[str, Any]:
    """Associate MP3s to Spotify manifest entries without filename guessing first."""
    expected_by_identity = {
        song_identity(song, playlist_numbering): song
        for song in manifest
        if song_identity(song, playlist_numbering)
    }
    rows: list[tuple[Path, dict[str, Any]]] = []
    exact: set[str] = set()
    legacy: set[str] = set()
    associated: set[Path] = set()
    identity_files: dict[str, str] = {}

    for path in files:
        if not path.exists() or path.suffix.lower() != ".mp3":
            continue
        try:
            row = read_mp3_metadata(path, root)
        except (OSError, ValueError):
            continue
        rows.append((path, row))
        spotify_url = canonical_track_url(row.get("spotify_url"))
        if not spotify_url:
            continue
        if playlist_numbering:
            track = parse_tag_number(row.get("track")) or 0
            identity = f"{spotify_url}#pos:{track}"
        else:
            identity = spotify_url
        if identity in expected_by_identity:
            expected_duration = expected_by_identity[identity].get("duration")
            actual_duration = _duration_text_to_seconds(row.get("duration"))
            try:
                expected_seconds = float(expected_duration or 0)
            except (TypeError, ValueError):
                expected_seconds = 0
            if actual_duration is None or actual_duration <= 0 or (expected_seconds > 0 and abs(actual_duration - expected_seconds) > 8):
                continue
            exact.add(identity)
            associated.add(path)
            identity_files.setdefault(identity, path.relative_to(root).as_posix())

    # Older files may miss WOAS. ISRC is a strong fallback when it identifies a
    # single expected track (track number also disambiguates numbered playlists).
    isrc_map: dict[str, list[str]] = {}
    for identity, song in expected_by_identity.items():
        isrc = str(song.get("isrc") or "").strip().upper()
        if isrc:
            position = parse_tag_number(song.get("list_position")) or parse_tag_number(song.get("track_number")) or 0
            key = f"{isrc}#{position}" if playlist_numbering else isrc
            isrc_map.setdefault(key, []).append(identity)

    used_files: set[Path] = set()
    for path, row in rows:
        if canonical_track_url(row.get("spotify_url")):
            used_files.add(path)
            continue
        isrc = str(row.get("isrc") or "").strip().upper()
        if not isrc:
            continue
        key = f"{isrc}#{parse_tag_number(row.get('track')) or 0}" if playlist_numbering else isrc
        identities = isrc_map.get(key) or []
        if len(identities) == 1 and identities[0] not in exact:
            actual = _duration_text_to_seconds(row.get("duration"))
            try:
                expected = float(expected_by_identity[identities[0]].get("duration") or 0)
            except (TypeError, ValueError):
                expected = 0
            if actual is None or actual <= 0 or (expected > 0 and abs(actual - expected) > 8):
                continue
            legacy.add(identities[0])
            associated.add(path)
            identity_files.setdefault(identities[0], path.relative_to(root).as_posix())
            used_files.add(path)

    # Last compatibility fallback for pre-v3.5 files without identity frames.
    # It is intentionally strict and marked as legacy/non-audited in the status.
    remaining = [identity for identity in expected_by_identity if identity not in exact | legacy]
    for path, row in rows:
        if path in used_files or not remaining:
            continue
        candidate = {
            "name": row.get("title"),
            "artists": [row.get("artist")] if row.get("artist") else [],
            "author": row.get("artist"),
            "album": row.get("album"),
            "duration": _duration_text_to_seconds(row.get("duration")),
            "verified": True,
            "source": "local-legacy",
        }
        scored: list[tuple[float, str]] = []
        for identity in remaining:
            result = score_candidate(expected_by_identity[identity], candidate)
            if result["accepted"] and float(result["score"]) >= 96.0:
                scored.append((float(result["score"]), identity))
        if scored:
            scored.sort(reverse=True)
            identity = scored[0][1]
            legacy.add(identity)
            associated.add(path)
            identity_files.setdefault(identity, path.relative_to(root).as_posix())
            remaining.remove(identity)
            used_files.add(path)

    return {
        "present": exact | legacy,
        "exact": exact,
        "legacy": legacy,
        "rows": rows,
        "associated_files": sorted(associated),
        "identity_files": identity_files,
    }


def build_manifest_command(
    spotify_url: str,
    manifest_file: Path,
    *,
    entity_type: str,
    options: dict[str, Any],
) -> list[str]:
    cmd = [
        sys.executable,
        "-m",
        "spotdl",
        "save",
        spotify_url,
        "--save-file",
        str(manifest_file),
        "--audio",
        "youtube-music",
        "--lyrics",
        "--threads",
        "4",
        "--max-retries",
        "5",
        "--simple-tui",
        "--log-level",
        "INFO",
    ]
    # Important: do NOT apply playlist numbering while creating the source-of-
    # truth manifest. spotDL's playlist numbering options replace album metadata
    # with the playlist name, which would weaken exact source matching. Numbering
    # is applied only to the final download rows after candidate validation.
    return cmd


def build_resolved_download_command(
    manifest_file: Path,
    *,
    output_template: str,
    errors_file: Path,
    overwrite_mode: str,
    bitrate: str,
    entity_type: str,
    options: dict[str, Any],
) -> list[str]:
    cmd = [
        sys.executable,
        "-m",
        "spotdl",
        "download",
        str(manifest_file),
        "--format",
        "mp3",
        "--bitrate",
        bitrate,
        "--output",
        output_template,
        "--overwrite",
        overwrite_mode,
        "--restrict",
        "none",
        "--max-filename-length",
        "180",
        "--print-errors",
        "--save-errors",
        str(errors_file),
        "--simple-tui",
        "--log-level",
        "INFO",
        # Every manifest entry already contains a rigorously selected source URL.
        # A single generic yt-dlp provider is enough to fetch YouTube, SoundCloud
        # and Bandcamp URLs and avoids another search inside spotDL.
        "--audio",
        "youtube",
        # Lyrics are outside this app's requirements; disabling providers avoids
        # unrelated network calls becoming another failure point.
        "--lyrics",
    ]
    if not (entity_type == "playlist" and options.get("playlist_numbering", False)):
        cmd.append("--scan-for-songs")
    return cmd


resolver_local = threading.local()


def _resolver_provider(name: str) -> Any:
    providers = getattr(resolver_local, "providers", None)
    if providers is None:
        providers = {}
        resolver_local.providers = providers
    if name in providers:
        return providers[name]

    from spotdl.providers.audio import BandCamp, Piped, SoundCloud, YouTube, YouTubeMusic

    classes = {
        "youtube-music": YouTubeMusic,
        "youtube": YouTube,
        "piped": Piped,
        "soundcloud": SoundCloud,
        "bandcamp": BandCamp,
    }
    provider = classes[name](output_format="mp3", search_query=None, filter_results=True)
    providers[name] = provider
    return provider


def _source_url_key(value: str) -> str:
    parsed = urlparse(value)
    if parsed.netloc.lower() in {"youtube.com", "www.youtube.com", "music.youtube.com", "youtu.be"}:
        video_id = ""
        if parsed.netloc.lower() == "youtu.be":
            video_id = parsed.path.strip("/")
        else:
            from urllib.parse import parse_qs

            video_id = (parse_qs(parsed.query).get("v") or [""])[0]
        if video_id:
            return f"youtube:{video_id}"
    return value.strip().casefold()


def _result_candidate(result: Any, provider_name: str, strategy: str) -> dict[str, Any]:
    return {
        "source": provider_name,
        "strategy": strategy,
        "url": str(getattr(result, "url", "") or ""),
        "name": str(getattr(result, "name", "") or ""),
        "duration": getattr(result, "duration", None),
        "author": str(getattr(result, "author", "") or ""),
        "artists": list(getattr(result, "artists", None) or []),
        "verified": bool(getattr(result, "verified", False)),
        "isrc_search": bool(getattr(result, "isrc_search", False)),
        "album": getattr(result, "album", None),
        "explicit": getattr(result, "explicit", None),
        "views": getattr(result, "views", None),
    }


def _provider_results_once(provider_name: str, query: str, mode: str) -> list[Any]:
    provider = _resolver_provider(provider_name)
    if provider_name == "youtube-music":
        filter_name = "songs" if mode in {"songs", "isrc"} else "videos"
        return list(provider.get_results(query, filter=filter_name, ignore_spelling=True, limit=50))
    if provider_name == "piped":
        filter_name = "music_songs" if mode in {"songs", "isrc"} else "music_videos"
        return list(provider.get_results(query, filter=filter_name))
    return list(provider.get_results(query))


def _provider_results(provider_name: str, query: str, mode: str) -> list[Any]:
    """Retry a transient provider exception without relaxing matching rules."""
    last_error: Exception | None = None
    for attempt in range(PROVIDER_SEARCH_ATTEMPTS):
        try:
            return _provider_results_once(provider_name, query, mode)
        except Exception as exc:  # provider/network errors are handled per track
            last_error = exc
            if attempt + 1 < PROVIDER_SEARCH_ATTEMPTS:
                time.sleep(0.35 * (attempt + 1))
    assert last_error is not None
    raise last_error


def resolve_song_candidates(song: dict[str, Any], *, quick: bool = False, canceled=lambda: False, exclude_sources=frozenset()) -> dict[str, Any]:
    """Return multiple high-confidence, independently validated source URLs."""
    artists = [str(value) for value in (song.get("artists") or []) if value]
    if not artists and song.get("artist"):
        artists = [str(song["artist"])]
    title = str(song.get("name") or "").strip()
    album = str(song.get("album_name") or "").strip()
    all_artists = " ".join(artists).strip()
    primary_artist = artists[0] if artists else str(song.get("artist") or "").strip()

    # Discovery is deliberately broader than acceptance. Tracks with many
    # featured artists are often easier to find using only the primary artist,
    # while the strict matcher below still validates the returned candidate.
    query_variants: list[tuple[str, str]] = []
    for label, query in [
        ("all_artists", " ".join(part for part in [title, all_artists] if part).strip()),
        ("primary_artist", " ".join(part for part in [title, primary_artist] if part).strip()),
        ("primary_album", " ".join(part for part in [title, primary_artist, album] if part).strip()),
        ("title_only", title),
    ]:
        if query and query not in {value for _, value in query_variants}:
            query_variants.append((label, query))
    query_map = dict(query_variants)
    isrc = str(song.get("isrc") or "").strip()

    accepted: dict[str, dict[str, Any]] = {}
    rejected: list[dict[str, Any]] = []
    successful_queries: dict[tuple[str, str, str], list[Any]] = {}

    def search(provider_name: str, query: str, mode: str, strategy: str) -> None:
        if not query or canceled():
            return
        try:
            key_query = (provider_name, query, mode)
            results = successful_queries.get(key_query)
            if results is None:
                results = _provider_results(provider_name, query, mode)
                successful_queries[key_query] = results
        except Exception as exc:
            rejected.append({"source": provider_name, "strategy": strategy, "error": f"{type(exc).__name__}: {exc}"})
            return
        for result in results:
            candidate = _result_candidate(result, provider_name, strategy)
            url = candidate["url"]
            if not url:
                continue
            verdict = score_candidate(song, candidate)
            candidate["match"] = verdict
            key = _source_url_key(url)
            if key in exclude_sources:
                continue
            if verdict["accepted"]:
                previous = accepted.get(key)
                if previous is None or verdict["score"] > previous["match"]["score"]:
                    accepted[key] = candidate
            elif len(rejected) < 24:
                rejected.append(candidate)

    def ranked() -> list[dict[str, Any]]:
        return sorted(
            accepted.values(),
            key=lambda item: (
                float(item["match"]["score"]),
                bool(item.get("isrc_search")),
                bool(item.get("verified")),
                int(item.get("views") or 0),
            ),
            reverse=True,
        )

    def result(deferred: bool = False) -> dict[str, Any]:
        return {
            "song_url": canonical_track_url(song.get("url")), "name": title,
            "artist": primary_artist, "queries": dict(query_variants),
            "candidates": [c for c in ranked() if not deferred or is_fast_catalog_match(song, c)][:MAX_VALIDATED_CANDIDATES],
            "rejected": rejected[:16], "deferred": deferred,
        }

    def quick_result() -> dict[str, Any] | None:
        if not quick or canceled():
            return None
        current = ranked()
        if not current:
            return None
        best = current[0]
        if not is_fast_catalog_match(song, best):
            return None
        # Only the strongest exact catalog matches qualify. Never accept a
        # candidate the ordinary matcher rejected; defer alternatives until needed.
        return result(deferred=True)

    if isrc:
        search("youtube-music", isrc, "isrc", "isrc")
        fast = quick_result()
        if fast is not None:
            return fast

    full_query = query_map.get("all_artists", title)
    primary_query = query_map.get("primary_artist", full_query)
    search("youtube-music", full_query, "songs", "title_all_artists")
    if primary_query != full_query:
        search("youtube-music", primary_query, "songs", "title_primary_artist")
    fast = quick_result()
    if fast is not None:
        return fast
    if isrc:
        search("piped", isrc, "isrc", "isrc")
    search("youtube", primary_query, "videos", "title_primary_artist")

    current = ranked()
    if len(current) < 2 or (current and current[0]["match"]["score"] < 94):
        album_query = query_map.get("primary_album", primary_query)
        search("youtube-music", album_query, "songs", "title_primary_album")
        search("youtube-music", album_query, "videos", "title_primary_album")
        search("youtube", album_query, "videos", "title_primary_album")

    # 3) Broader discovery if the catalog wording did not find enough reliable
    # candidates. Acceptance thresholds are unchanged, so widening the query does
    # not mean accepting a merely similar song.
    current = ranked()
    if len(current) < 2:
        title_only = query_map.get("title_only", title)
        search("youtube-music", title_only, "songs", "title_only")
        search("youtube-music", title_only, "videos", "title_only")
        search("piped", primary_query, "songs", "title_primary_artist")
        search("piped", query_map.get("primary_album", primary_query), "videos", "title_primary_album")
        if isrc:
            search("youtube", isrc, "videos", "isrc_generic")

    # 4) Final provider fallbacks. They are intentionally held to the highest
    # matcher threshold and are never accepted only because the title is close.
    current = ranked()
    if len(current) < 2:
        search("bandcamp", query_map.get("primary_album", primary_query), "songs", "rescue")
        search("soundcloud", primary_query, "songs", "rescue")

    return result()


def is_fast_catalog_match(song: dict[str, Any], candidate: dict[str, Any]) -> bool:
    match = candidate.get("match") or {}
    if not (match.get("accepted") and match.get("score", 0) >= 99 and
            candidate.get("source") == "youtube-music" and candidate.get("verified")):
        return False
    # Raw metadata equality rather than fuzzy similarity: no extra words,
    # all credited artists present, known duration and matching album.
    def exact(a, b):
        return bool(normalize_text(a)) and normalize_text(a) == normalize_text(b)
    if not exact(song.get("name"), candidate.get("name")) or not exact(song.get("album_name"), candidate.get("album")):
        return False
    expected = song.get("artists") or [song.get("artist")]
    actual = candidate.get("artists") or [candidate.get("author")]
    expected_names = {normalize_text(v) for v in expected if v}
    actual_names = {normalize_text(v) for v in actual if v}
    if not expected_names or expected_names != actual_names:
        return False
    if match.get("duration_diff") is None or match["duration_diff"] > 2:
        return False
    if isinstance(song.get("explicit"), bool) and candidate.get("explicit") is not song["explicit"]:
        return False
    return True


def _recording_equivalence_key(song: dict[str, Any]) -> tuple[Any, ...]:
    isrc = str(song.get("isrc") or "").strip().upper()
    if isrc:
        return ("isrc", isrc)
    artists = tuple(str(value or "").strip().casefold() for value in (song.get("artists") or []) if value)
    if not artists and song.get("artist"):
        artists = (str(song.get("artist") or "").strip().casefold(),)
    try:
        duration = round(float(song.get("duration") or 0))
    except (TypeError, ValueError):
        duration = 0
    return (
        "meta",
        re.sub(r"\W+", " ", str(song.get("name") or "").casefold()).strip(),
        artists[:2],
        duration,
    )


def suppress_cross_track_candidate_collisions(
    results: dict[str, dict[str, Any]],
    songs_by_url: dict[str, dict[str, Any]],
) -> int:
    """Do not reuse one source URL for materially different Spotify recordings."""
    occurrences: dict[str, list[tuple[str, dict[str, Any]]]] = {}
    for spotify_url, result in results.items():
        for candidate in result.get("candidates") or []:
            source_key = _source_url_key(str(candidate.get("url") or ""))
            if source_key:
                occurrences.setdefault(source_key, []).append((spotify_url, candidate))

    removed = 0
    for entries in occurrences.values():
        if len(entries) < 2:
            continue
        groups: dict[tuple[Any, ...], list[tuple[str, dict[str, Any]]]] = {}
        for spotify_url, candidate in entries:
            groups.setdefault(_recording_equivalence_key(songs_by_url[spotify_url]), []).append((spotify_url, candidate))
        if len(groups) < 2:
            continue

        # The same external audio cannot represent two materially different
        # Spotify recordings. Keep it only for the strongest match and force the
        # other track(s) to use a different validated candidate.
        winner_url, winner_candidate = max(
            entries,
            key=lambda item: float((item[1].get("match") or {}).get("score") or 0),
        )
        winner_key = _recording_equivalence_key(songs_by_url[winner_url])
        for spotify_url, candidate in entries:
            if _recording_equivalence_key(songs_by_url[spotify_url]) == winner_key:
                continue
            candidates = results[spotify_url].get("candidates") or []
            if candidate in candidates:
                candidates.remove(candidate)
                removed += 1

    return removed


def resolve_candidate_map(job_id: str, manifest: list[dict[str, Any]], *, quick: bool = True, exclusions=None) -> dict[str, dict[str, Any]]:
    unique: dict[str, dict[str, Any]] = {}
    for song in manifest:
        url = canonical_track_url(song.get("url"))
        if url and url not in unique:
            unique[url] = song

    if not unique:
        return {}

    results: dict[str, dict[str, Any]] = {}
    track_ids_by_url: dict[str, list[str]] = {}
    with jobs_lock:
        for track in (jobs.get(job_id) or {}).get("manifest_tracks") or []:
            identity = str(track.get("identity") or "")
            if identity:
                track_ids_by_url.setdefault(identity.split("#pos:", 1)[0], []).append(identity)
    matched_count = 0
    max_workers = min(4, len(unique))
    def canceled():
        return bool((safe_job(job_id) or {}).get("cancel_requested"))
    add_log(job_id, f"Verifica rigorosa delle sorgenti audio: {len(unique)} tracce uniche…")
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {executor.submit(resolve_song_candidates, song, quick=quick, canceled=canceled, exclude_sources=(exclusions or {}).get(url, frozenset())): url for url, song in unique.items()}
        completed = 0
        for future in concurrent.futures.as_completed(futures):
            if canceled():
                for pending in futures:
                    pending.cancel()
                break
            url = futures[future]
            completed += 1
            try:
                result = future.result()
            except Exception as exc:
                result = {"song_url": url, "name": unique[url].get("name", ""), "artist": unique[url].get("artist", ""), "candidates": [], "rejected": [{"error": f"{type(exc).__name__}: {exc}"}]}
            results[url] = result
            candidates = result.get("candidates") or []
            matched_count += bool(candidates)
            with jobs_lock:
                job = jobs.get(job_id)
                if job:
                    if quick:
                        job["search_done_count"] = completed
                        job["matched_count"] = matched_count
                    for identity in track_ids_by_url.get(url, []):
                        job["track_progress"][identity] = "matched" if candidates else "unmatched"
            if candidates:
                best = candidates[0]
                add_log(
                    job_id,
                    f"[{completed}/{len(unique)}] ✓ {result.get('artist')} — {result.get('name')}: "
                    f"{best.get('source')} · confidenza {best['match']['score']:.0f}/100"
                    + (" · catalogo esatto" if result.get("deferred") else ""),
                )
            else:
                detail = ""
                rejected = result.get("rejected") or []
                scored_rejected = [
                    item for item in rejected
                    if isinstance(item, dict) and isinstance(item.get("match"), dict)
                ]
                if scored_rejected:
                    best_rejected = max(
                        scored_rejected,
                        key=lambda item: float((item.get("match") or {}).get("score") or 0),
                    )
                    reasons = (best_rejected.get("match") or {}).get("reasons") or []
                    if reasons:
                        detail = " Motivo migliore scartato: " + "; ".join(str(reason) for reason in reasons[:2]) + "."
                else:
                    provider_errors = [
                        str(item.get("error")) for item in rejected
                        if isinstance(item, dict) and item.get("error")
                    ]
                    if provider_errors:
                        detail = " Provider non disponibile: " + provider_errors[0] + "."
                add_log(
                    job_id,
                    f"[{completed}/{len(unique)}] ✗ {result.get('artist')} — {result.get('name')}: "
                    "nessuna sorgente abbastanza affidabile." + detail,
                )

    removed = suppress_cross_track_candidate_collisions(results, unique)
    if removed:
        add_log(
            job_id,
            f"Controllo anti-collisione: scartate {removed} associazioni che riutilizzavano la stessa sorgente per registrazioni Spotify diverse.",
        )
        with jobs_lock:
            job = jobs.get(job_id)
            if job:
                if quick:
                    job["matched_count"] = sum(1 for item in results.values() if item.get("candidates"))
                for track in job.get("manifest_tracks") or []:
                    url = str(track.get("identity") or "").split("#pos:", 1)[0]
                    if url in results:
                        job["track_progress"][track["identity"]] = "matched" if results[url].get("candidates") else "unmatched"
    return results


def recovery_exclusions(old_map, manifest, deferred):
    """Never retry a failed URL or reuse it for a different recording."""
    songs = {canonical_track_url(song.get("url")): song for song in manifest}
    reserved = {}
    for url, result in old_map.items():
        if url not in songs:
            continue
        for candidate in result.get("candidates") or []:
            key = _source_url_key(candidate["url"])
            reserved.setdefault(key, set()).add(_recording_equivalence_key(songs[url]))
    exclusions = {}
    for song in deferred:
        url = canonical_track_url(song.get("url"))
        tried = {_source_url_key(c["url"]) for c in old_map.get(url, {}).get("candidates", [])}
        own = _recording_equivalence_key(song)
        exclusions[url] = tried | {key for key, owners in reserved.items() if owners - {own}}
    return exclusions


def apply_playlist_numbering_metadata(song: dict[str, Any]) -> dict[str, Any]:
    """Apply playlist-order tags only after source matching is complete."""
    row = dict(song)
    position = parse_tag_number(row.get("list_position"))
    if position is None:
        return row
    list_length = parse_tag_number(row.get("list_length"))
    row["track_number"] = position
    if list_length is not None:
        row["tracks_count"] = list_length
    if row.get("list_name"):
        row["album_name"] = row["list_name"]
    row["disc_number"] = 1
    row["disc_count"] = 1
    # Deliberately keep the original album_artist and cover_url. This preserves
    # the track's Spotify identity/artwork while only changing the playlist tags
    # explicitly promised by the UI (track number and album name).
    return row


def resolved_manifest_rows(
    songs: list[dict[str, Any]],
    candidate_map: dict[str, dict[str, Any]],
    candidate_index: int,
    *,
    playlist_numbering: bool = False,
) -> list[dict[str, Any]]:
    payload: list[dict[str, Any]] = []
    for song in songs:
        url = canonical_track_url(song.get("url"))
        candidates = (candidate_map.get(url) or {}).get("candidates") or []
        if candidate_index >= len(candidates):
            continue
        row = apply_playlist_numbering_metadata(song) if playlist_numbering else dict(song)
        row["download_url"] = candidates[candidate_index]["url"]
        payload.append(row)
    return payload


def split_duplicate_spotify_url_batches(songs: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Split repeated Spotify URLs across spotDL processes.

    spotDL keeps an in-process ``known_songs`` map keyed by Spotify URL. For a
    playlist that intentionally contains the same track twice, a later occurrence
    can otherwise be treated as a duplicate even with disk scanning disabled.
    Each returned batch contains a Spotify URL at most once.
    """
    batches: list[list[dict[str, Any]]] = []
    seen_per_batch: list[set[str]] = []
    for song in songs:
        url = canonical_track_url(song.get("url")) or str(song.get("url") or "")
        placed = False
        for index, seen in enumerate(seen_per_batch):
            if url not in seen:
                batches[index].append(song)
                seen.add(url)
                placed = True
                break
        if not placed:
            batches.append([song])
            seen_per_batch.append({url})
    return batches


def write_resolved_manifest(
    path: Path,
    songs: list[dict[str, Any]],
    candidate_map: dict[str, dict[str, Any]],
    candidate_index: int,
    *,
    playlist_numbering: bool = False,
) -> list[dict[str, Any]]:
    payload = resolved_manifest_rows(
        songs, candidate_map, candidate_index, playlist_numbering=playlist_numbering
    )
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def write_plain_manifest(path: Path, songs: list[dict[str, Any]]) -> None:
    path.write_text(json.dumps(songs, ensure_ascii=False, indent=2), encoding="utf-8")

def run_spotdl(job_id: str, spotify_url: str, options: dict[str, Any]) -> None:
    try:
        with jobs_lock:
            if jobs[job_id].get("cancel_requested"):
                jobs[job_id]["status"] = "canceled"
                jobs[job_id]["finished_at"] = now_ts()
                return
            jobs[job_id]["status"] = "resolving"
            jobs[job_id]["started_at"] = now_ts()

        add_log(job_id, "Identifico con precisione il contenuto Spotify…")
        spotify_url = resolve_spotify_url(spotify_url)
        try:
            preview = (fetch_spotify_preview(spotify_url, refresh=True) if options.get("refresh_metadata") else fetch_spotify_preview(spotify_url))
            title = preview["title"]
            entity_type = preview["type"]
            spotify_url = preview["canonical_url"]
        except Exception as exc:
            if DESKTOP_PREVIEW_CATALOG:
                # Never turn an unconfirmed official catalog into a CLI retry
                # or an audio-provider search. Keep the legacy fallback below.
                if isinstance(exc, SpotifyCatalogError):
                    raise
                raise SpotifyCatalogError() from None
            entity_type = detect_spotify_type(spotify_url) or "music"
            fallback_id = canonical_spotify_key(spotify_url).rsplit("/", 1)[-1][:10]
            title = f"Spotify {entity_type} {fallback_id}"
            add_log(job_id, f"Anteprima non disponibile ({exc}). Uso: {title}")

        destination_root = normalize_destination_root(str(options.get("destination_root") or ""), create=True)
        layout = str(options.get("layout") or "content")
        if layout not in OUTPUT_LAYOUTS:
            layout = "content"

        plan = choose_download_plan(spotify_url, title, entity_type, destination_root, layout)
        open_target: Path = plan["open_folder"]
        archive_root: Path = plan["archive_root"]
        content_folder = str(plan.get("content_folder") or "")
        display_name = content_folder or destination_root.name or str(destination_root)
        playlist_numbering = entity_type == "playlist" and bool(options.get("playlist_numbering", False))

        with jobs_lock:
            job = jobs[job_id]
            job.update(
                {
                    "title": title,
                    "entity_type": entity_type,
                    "folder_name": display_name,
                    "destination_path": str(open_target),
                    "dir": open_target,
                    "archive_root": archive_root,
                    "plan": plan,
                    "index_key": plan["index_key"],
                    "status": "resolving",
                    "url": spotify_url,
                }
            )

        add_log(job_id, f"Destinazione: {open_target}")
        add_log(job_id, f"Struttura: {layout}")

        # Phase 1: exact Spotify manifest. This is the source of truth for
        # completeness; the spotDL errors file is only diagnostic from v3.5 on.
        manifest_file = JOBS_ROOT / f"{job_id}-spotify.spotdl"
        match_report_file = JOBS_ROOT / f"{job_id}-match-report.json"
        manifest_file.unlink(missing_ok=True)
        match_report_file.unlink(missing_ok=True)
        manifest_cmd = build_manifest_command(
            spotify_url,
            manifest_file,
            entity_type=entity_type,
            options=options,
        )
        add_log(job_id, "Creo il manifest delle tracce attese direttamente dai metadata Spotify…")
        manifest_return_code = run_process(job_id, manifest_cmd)

        if safe_job(job_id) and safe_job(job_id).get("cancel_requested"):
            with jobs_lock:
                jobs[job_id]["status"] = "canceled"
                jobs[job_id]["finished_at"] = now_ts()
            add_log(job_id, "Operazione annullata durante la lettura del contenuto Spotify.")
            return

        if manifest_return_code != 0 and not manifest_file.exists():
            raise RuntimeError(f"spotDL non ha potuto creare il manifest Spotify (codice {manifest_return_code}).")

        manifest = load_spotdl_manifest(manifest_file, strict=True) if DESKTOP_PREVIEW_CATALOG else load_spotdl_manifest(manifest_file)
        if DESKTOP_PREVIEW_CATALOG and (manifest_return_code != 0 or len(manifest) != 1 or manifest[0]["url"] != canonical_track_url(spotify_url)):
            raise RuntimeError("Official Spotify metadata did not confirm the requested track.")
        if not manifest:
            raise RuntimeError("Spotify non ha restituito tracce utilizzabili per questo link.")

        declared_count = manifest_declared_count(manifest)
        if entity_type == "track":
            declared_count = max(1, declared_count)
        manifest_gap_count = max(0, declared_count - len(manifest))

        # Playlist/album metadata can occasionally be incomplete because of a
        # transient Spotify/SpotipyFree response. Retry the metadata phase once
        # and merge by Spotify URL + list position rather than silently accepting
        # an incomplete list. No audio is downloaded in this step.
        if entity_type in {"playlist", "album", "artist"} and (manifest_return_code != 0 or manifest_gap_count > 0):
            retry_manifest_file = JOBS_ROOT / f"{job_id}-spotify-retry.spotdl"
            retry_manifest_file.unlink(missing_ok=True)
            add_log(
                job_id,
                "Il primo manifest non è completo: ritento una volta i metadata Spotify e unisco i risultati…",
            )
            retry_cmd = build_manifest_command(
                spotify_url,
                retry_manifest_file,
                entity_type=entity_type,
                options=options,
            )
            retry_code = run_process(job_id, retry_cmd)
            if (safe_job(job_id) or {}).get("cancel_requested"):
                with jobs_lock:
                    jobs[job_id]["status"] = "canceled"
                    jobs[job_id]["finished_at"] = now_ts()
                return
            if retry_manifest_file.exists():
                try:
                    retry_manifest = load_spotdl_manifest(retry_manifest_file)
                except RuntimeError as exc:
                    add_log(job_id, f"Secondo manifest non leggibile: {exc}")
                else:
                    merged_manifest = merge_spotify_manifests(manifest, retry_manifest)
                    if len(merged_manifest) >= len(manifest):
                        manifest = merged_manifest
                        write_plain_manifest(manifest_file, manifest)
                        declared_count = max(declared_count, manifest_declared_count(retry_manifest), len(manifest))
                        manifest_gap_count = max(0, declared_count - len(manifest))
                        add_log(
                            job_id,
                            f"Secondo passaggio metadata: manifest consolidato a {len(manifest)}/{declared_count} voci.",
                        )
            elif retry_code != 0:
                add_log(job_id, f"Il retry dei metadata Spotify non ha prodotto un manifest (codice {retry_code}).")

        with jobs_lock:
            job = jobs[job_id]
            job["expected_count"] = declared_count
            job["manifest_count"] = len(manifest)
            job["manifest_gap_count"] = manifest_gap_count
            job["manifest_tracks"] = make_manifest_track_rows(manifest, declared_count, playlist_numbering and entity_type == "playlist")
            job["track_progress"] = {
                song_identity(song, playlist_numbering and entity_type == "playlist"): "waiting"
                for song in manifest
            }
            job["status"] = "resolving"

        add_log(job_id, f"Spotify: {len(manifest)} tracce identificate" + (f" su {declared_count} attese." if declared_count != len(manifest) else "."))
        if manifest_gap_count:
            add_log(
                job_id,
                f"Attenzione: {manifest_gap_count} voci risultano nella lunghezza Spotify ma non hanno metadata risolvibili; resteranno esplicitamente conteggiate come mancanti.",
            )

        # Normalize only files already associated with this plan; no broad
        # migration is performed and shared user folders remain untouched.
        def associated_files(files):
            return manifest_presence(manifest, files, archive_root, playlist_numbering)["associated_files"]

        mp3s = associated_files(collect_plan_files(plan))
        mp3s = normalize_downloaded_filenames(
            mp3s,
            archive_root,
            entity_type,
            playlist_numbering=playlist_numbering,
        )
        plan["existing_files"] = mp3s
        initial_presence = manifest_presence(manifest, mp3s, archive_root, playlist_numbering)
        initial_present = set(initial_presence["present"])

        def logical_present_count(present: set[str]) -> int:
            return sum(1 for song in manifest if song_identity(song, playlist_numbering) in present)

        def unique_missing_entries(present: set[str]) -> list[dict[str, Any]]:
            entries: dict[str, dict[str, Any]] = {}
            for song in manifest:
                identity = song_identity(song, playlist_numbering)
                if not identity or identity in present:
                    continue
                entries.setdefault(identity, song)
            return list(entries.values())

        current_present = set(initial_present)
        with jobs_lock:
            job = jobs[job_id]
            job["present_count"] = logical_present_count(current_present)
            job["present_identities"] = set(current_present)
            job["identity_files"] = initial_presence["identity_files"]
            job["legacy_count"] = len(initial_presence["legacy"])

        if initial_present:
            add_log(
                job_id,
                f"Già presenti e associabili: {logical_present_count(initial_present)}/{len(manifest)} voci del manifest. Scarico solo ciò che manca.",
            )
        if initial_presence["legacy"]:
            add_log(
                job_id,
                f"{len(initial_presence['legacy'])} file pre-v3.5 sono riconosciuti per ISRC/metadata ma non hanno identità Spotify completa: li preservo senza riscriverli.",
            )

        missing_entries = unique_missing_entries(current_present)
        candidate_map: dict[str, dict[str, Any]] = {}
        if missing_entries:
            with jobs_lock:
                jobs[job_id]["track_progress"].update({
                    song_identity(song, playlist_numbering): "searching" for song in missing_entries
                })
            candidate_map = resolve_candidate_map(job_id, missing_entries)
            report_payload = {
                "version": APP_VERSION,
                "spotify_url": spotify_url,
                "generated_at": datetime.now().isoformat(timespec="seconds"),
                "expected_count": declared_count,
                "manifest_count": len(manifest),
                "tracks": candidate_map,
            }
            match_report_file.write_text(json.dumps(report_payload, ensure_ascii=False, indent=2), encoding="utf-8")

        output_template = output_template_for(plan, entity_type, options)
        bitrate = str(options.get("bitrate") or "auto")
        retry_attempted = False
        download_return_code = 0
        audited_identities: set[str] = set()

        # Phase 2: download only pre-approved candidates. Multiple distinct
        # validated sources are tried; a failed URL never forces a looser match.
        active_candidate_map = candidate_map
        for pass_index in range(2 * MAX_VALIDATED_CANDIDATES):
            candidate_index = pass_index % MAX_VALIDATED_CANDIDATES
            if safe_job(job_id) and safe_job(job_id).get("cancel_requested"):
                break

            missing_entries = unique_missing_entries(current_present)
            if not missing_entries:
                break

            if pass_index == MAX_VALIDATED_CANDIDATES:
                deferred = [song for song in missing_entries if candidate_map.get(canonical_track_url(song.get("url")), {}).get("deferred")]
                if not deferred:
                    break
                retry_attempted = True
                add_log(job_id, f"Ricerca approfondita per {len(deferred)} tracce rimaste: alternative non ancora provate…")
                with jobs_lock:
                    jobs[job_id]["status"] = "resolving"
                exclusions = recovery_exclusions(candidate_map, manifest, deferred)
                active_candidate_map = resolve_candidate_map(job_id, deferred, quick=False, exclusions=exclusions)
                report_payload["recovery"] = active_candidate_map
                match_report_file.write_text(json.dumps(report_payload, ensure_ascii=False, indent=2), encoding="utf-8")
                if (safe_job(job_id) or {}).get("cancel_requested"):
                    break

            payload = resolved_manifest_rows(
                missing_entries,
                active_candidate_map,
                candidate_index,
                playlist_numbering=(entity_type == "playlist" and playlist_numbering),
            )
            if not payload:
                continue

            if pass_index > 0:
                retry_attempted = True
            add_log(
                job_id,
                ("Download delle sorgenti verificate" if pass_index == 0 else f"Fallback verificato #{pass_index + 1}")
                + f": {len(payload)} tracce…",
            )
            with jobs_lock:
                jobs[job_id]["status"] = "running"

            # In numbered playlists, repeated occurrences of the same Spotify
            # track must become separate files. spotDL keeps an in-process map by
            # Spotify URL, so duplicate URLs are split across independent runs.
            batches = (
                split_duplicate_spotify_url_batches(payload)
                if entity_type == "playlist" and playlist_numbering
                else [payload]
            )
            if len(batches) > 1:
                add_log(
                    job_id,
                    f"Playlist con tracce ripetute: uso {len(batches)} passaggi isolati per non perdere occorrenze duplicate.",
                )

            live_mp3s = collect_plan_files(plan) if (safe_job(job_id) or {}).get("cancel_requested") else mp3s
            for batch_index, batch in enumerate(batches, start=1):
                if safe_job(job_id) and safe_job(job_id).get("cancel_requested"):
                    break
                suffix = f"-{batch_index}" if len(batches) > 1 else ""
                pass_manifest = JOBS_ROOT / f"{job_id}-resolved-{pass_index + 1}{suffix}.spotdl"
                errors_file = JOBS_ROOT / f"{job_id}-download-{pass_index + 1}{suffix}-errors.txt"
                pass_manifest.unlink(missing_ok=True)
                errors_file.unlink(missing_ok=True)
                write_plain_manifest(pass_manifest, batch)
                with jobs_lock:
                    for song in batch:
                        identity = song_identity(song, playlist_numbering)
                        if identity:
                            jobs[job_id]["track_progress"][identity] = "downloading"
                cmd = build_resolved_download_command(
                    pass_manifest,
                    output_template=output_template,
                    errors_file=errors_file,
                    overwrite_mode="skip",
                    bitrate=bitrate,
                    entity_type=entity_type,
                    options=options,
                )
                batch_return_code = run_process(job_id, cmd)
                if batch_return_code != 0:
                    download_return_code = batch_return_code
                # Update the visible table after each isolated batch, not only
                # after all candidates have been tried.
                live_mp3s = collect_plan_files(plan)
                live_presence = manifest_presence(manifest, live_mp3s, archive_root, playlist_numbering)
                with jobs_lock:
                    jobs[job_id]["present_identities"] = set(live_presence["present"])
                    jobs[job_id]["identity_files"] = live_presence["identity_files"]
                    jobs[job_id]["present_count"] = logical_present_count(set(live_presence["present"]))
                    for song in batch:
                        identity = song_identity(song, playlist_numbering)
                        jobs[job_id]["track_progress"][identity] = (
                            "ready" if identity in live_presence["present"] else "matched"
                        )

            mp3s = associated_files(live_mp3s)
            mp3s = normalize_downloaded_filenames(
                mp3s,
                archive_root,
                entity_type,
                playlist_numbering=playlist_numbering,
            )
            plan["existing_files"] = mp3s
            presence = manifest_presence(manifest, mp3s, archive_root, playlist_numbering)
            current_present = set(presence["present"])
            for row in payload:
                identity = song_identity(row, playlist_numbering)
                if identity in current_present and identity not in initial_present:
                    audited_identities.add(identity)

            with jobs_lock:
                job = jobs[job_id]
                job["present_count"] = logical_present_count(current_present)
                job["present_identities"] = set(current_present)
                job["identity_files"] = presence["identity_files"]
                job["audited_count"] = len(audited_identities)
                job["legacy_count"] = len(presence["legacy"])

            remaining = unique_missing_entries(current_present)
            if remaining:
                add_log(job_id, f"Verifica dopo il passaggio: restano {len(remaining)} tracce uniche da recuperare.")
            else:
                add_log(job_id, "Verifica manifest: tutte le tracce risolvibili risultano presenti.")

        canceled = bool(safe_job(job_id) and safe_job(job_id).get("cancel_requested"))

        # Refresh explicitly identified MP3s in place, never use spotDL's
        # overwrite=metadata mode (it can move/delete duplicate files).
        if options.get("refresh_metadata") and not canceled:
            presence = manifest_presence(manifest, collect_plan_files(plan), archive_root, playlist_numbering)
            refresh_entries = {song_identity(song, playlist_numbering): song for song in manifest}
            add_log(job_id, "Aggiorno i tag dei file con identità Spotify esatta; nessun nuovo download audio…")
            for path, row in presence["rows"]:
                if (safe_job(job_id) or {}).get("cancel_requested"):
                    break
                url = canonical_track_url(row.get("spotify_url"))
                identity = f"{url}#pos:{parse_tag_number(row.get('track')) or 0}" if playlist_numbering else url
                if identity not in presence["exact"] or path not in presence["associated_files"]:
                    continue
                song = refresh_entries[identity]
                if playlist_numbering:
                    song = apply_playlist_numbering_metadata(song)
                try:
                    refresh_mp3_tags(path, song)
                    metadata_cache.pop(str(path), None)
                except Exception as exc:
                    add_log(job_id, f"Tag non aggiornati per {path.name}: {exc}")

        mp3s = associated_files(collect_plan_files(plan))
        mp3s = normalize_downloaded_filenames(
            mp3s,
            archive_root,
            entity_type,
            playlist_numbering=playlist_numbering,
        )
        plan["existing_files"] = mp3s
        update_index_files(plan, mp3s)

        final_presence = manifest_presence(manifest, mp3s, archive_root, playlist_numbering)
        final_present = set(final_presence["present"])
        present_count = logical_present_count(final_present)
        missing_known = [
            song for song in manifest
            if song_identity(song, playlist_numbering) not in final_present
        ]
        missing_urls: list[str] = []
        seen_missing: set[str] = set()
        for song in missing_known:
            url = canonical_track_url(song.get("url"))
            if url and url not in seen_missing:
                seen_missing.add(url)
                missing_urls.append(url)

        failed_count = max(0, len(manifest) - present_count) + manifest_gap_count
        if plan.get("dedicated") or destination_root.resolve() == DOWNLOAD_ROOT.resolve():
            apply_music_templates_files(mp3s, entity_type, title)

        with jobs_lock:
            job = jobs[job_id]
            job["files"] = mp3s
            if job.get("cancel_requested"):
                final_status = "canceled"
            elif failed_count == 0:
                final_status = "done"
            elif present_count > 0:
                final_status = "partial"
            else:
                final_status = "error"
            job["status"] = final_status
            job["finished_at"] = now_ts()
            job["expected_count"] = declared_count
            job["present_count"] = present_count
            job["present_identities"] = set(final_present)
            job["identity_files"] = final_presence["identity_files"]
            job["audited_count"] = len(audited_identities & final_present)
            job["legacy_count"] = len(final_presence["legacy"])
            job["failed_count"] = failed_count
            job["failed_urls"] = missing_urls
            job["retry_attempted"] = retry_attempted
            job["match_report"] = str(match_report_file) if match_report_file.exists() else None

        if final_status == "canceled":
            add_log(job_id, f"Download annullato. Voci già presenti: {present_count}/{declared_count}.")
        elif final_status == "done":
            add_log(job_id, f"Completato e verificato contro il manifest Spotify: {present_count}/{declared_count} tracce presenti.")
        elif present_count:
            add_log(job_id, f"Completato parzialmente: {present_count}/{declared_count} voci presenti; {failed_count} mancanti.")
            for failed_url in missing_urls:
                add_log(job_id, f"Mancante: {failed_url}")
            if manifest_gap_count:
                add_log(job_id, f"Inoltre {manifest_gap_count} voci Spotify non hanno fornito metadata di traccia risolvibili.")
        else:
            add_log(job_id, f"Nessuna traccia del manifest è stata completata (ultimo codice download: {download_return_code}).")

    except Exception as exc:  # pragma: no cover
        with jobs_lock:
            if job_id in jobs:
                jobs[job_id]["status"] = "canceled" if jobs[job_id].get("cancel_requested") else "error"
                jobs[job_id]["finished_at"] = now_ts()
        add_log(job_id, f"Errore interno: {type(exc).__name__}: {exc}")

def _run_windows_picker_script(script: str, initial: Path) -> tuple[str, Path | None, str]:
    '''Run a PowerShell picker and return (state, path, diagnostic).'''
    env = dict(HOST_ENV) if HOST_ENV is not None else os.environ.copy()
    env["SPOTDL_PICKER_DEFAULT"] = str(initial)
    result = subprocess.run(
        [
            "powershell.exe",
            "-NoLogo",
            "-NoProfile",
            "-STA",
            "-WindowStyle",
            "Hidden",
            "-Command",
            script,
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=300,
        check=False,
    )
    output = result.stdout.strip()
    if output.startswith("OK|"):
        selected = output[3:].strip()
        return "ok", Path(selected) if selected else None, ""
    if output.startswith("CANCEL|"):
        return "cancel", None, ""
    diagnostic = output[6:].strip() if output.startswith("ERROR|") else ""
    if not diagnostic:
        diagnostic = result.stderr.strip() or f"PowerShell ha restituito il codice {result.returncode}."
    return "error", None, diagnostic


def _pick_windows_folder_winforms(initial: Path) -> tuple[str, Path | None, str]:
    # The tiny top-most owner keeps the dialog in front of the browser/console.
    # This is especially important on some Windows 10 desktop configurations.
    script = r'''
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = 'Stop'
$owner = $null
$dialog = $null
try {
    Add-Type -AssemblyName System.Windows.Forms
    Add-Type -AssemblyName System.Drawing
    [System.Windows.Forms.Application]::EnableVisualStyles()

    $owner = New-Object System.Windows.Forms.Form
    $owner.StartPosition = [System.Windows.Forms.FormStartPosition]::CenterScreen
    $owner.Size = New-Object System.Drawing.Size(1, 1)
    $owner.ShowInTaskbar = $false
    $owner.FormBorderStyle = [System.Windows.Forms.FormBorderStyle]::FixedToolWindow
    $owner.Opacity = 0.01
    $owner.TopMost = $true
    $owner.Show()
    $owner.Activate()

    $dialog = New-Object System.Windows.Forms.FolderBrowserDialog
    $dialog.Description = 'Scegli dove salvare gli MP3'
    $dialog.ShowNewFolderButton = $true
    if ($dialog.PSObject.Properties.Name -contains 'AutoUpgradeEnabled') {
        $dialog.AutoUpgradeEnabled = $true
    }
    if ($env:SPOTDL_PICKER_DEFAULT -and (Test-Path -LiteralPath $env:SPOTDL_PICKER_DEFAULT)) {
        $dialog.SelectedPath = $env:SPOTDL_PICKER_DEFAULT
    }

    $result = $dialog.ShowDialog($owner)
    if ($result -eq [System.Windows.Forms.DialogResult]::OK -and $dialog.SelectedPath) {
        [Console]::Write('OK|' + $dialog.SelectedPath)
    } else {
        [Console]::Write('CANCEL|')
    }
} catch {
    [Console]::Write('ERROR|' + $_.Exception.Message)
} finally {
    if ($dialog -ne $null) { $dialog.Dispose() }
    if ($owner -ne $null) { $owner.Close(); $owner.Dispose() }
}
'''
    return _run_windows_picker_script(script, initial)


def _pick_windows_folder_shell(initial: Path) -> tuple[str, Path | None, str]:
    # Very old and widely supported Shell API. Used first on Windows 10 and as
    # a fallback elsewhere when WinForms cannot create its upgraded dialog.
    script = r'''
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = 'Stop'
try {
    $shell = New-Object -ComObject Shell.Application
    # 0x01 = filesystem folders only, 0x40 = resizable/new dialog style.
    $folder = $shell.BrowseForFolder(0, 'Scegli dove salvare gli MP3', 0x41)
    if ($null -eq $folder) {
        [Console]::Write('CANCEL|')
    } else {
        $path = $folder.Self.Path
        if ($path) {
            [Console]::Write('OK|' + $path)
        } else {
            [Console]::Write('ERROR|La cartella scelta non ha un percorso locale utilizzabile.')
        }
    }
} catch {
    [Console]::Write('ERROR|' + $_.Exception.Message)
}
'''
    return _run_windows_picker_script(script, initial)


def _pick_folder_tkinter(initial: Path) -> Path | None:
    import tkinter as tk
    from tkinter import filedialog

    root = tk.Tk()
    root.withdraw()
    try:
        root.attributes("-topmost", True)
        root.update_idletasks()
        selected = filedialog.askdirectory(
            initialdir=str(initial),
            title="Scegli dove salvare gli MP3",
            mustexist=True,
        )
        return Path(selected) if selected else None
    finally:
        root.destroy()


def pick_destination_folder(initial: Path) -> Path | None:
    '''Open a native/local folder chooser with compatibility fallbacks.'''
    if os.name == "nt":
        try:
            build = int(sys.getwindowsversion().build)  # type: ignore[attr-defined]
        except Exception:
            build = 0

        # Windows 10 uses the long-standing Shell picker first because some
        # machines do not surface the upgraded WinForms dialog reliably.
        methods = (
            (_pick_windows_folder_shell, _pick_windows_folder_winforms)
            if build and build < 22000
            else (_pick_windows_folder_winforms, _pick_windows_folder_shell)
        )
        diagnostics: list[str] = []
        for method in methods:
            try:
                state, selected, diagnostic = method(initial)
            except (OSError, subprocess.SubprocessError) as exc:
                diagnostics.append(f"{method.__name__}: {exc}")
                continue
            if state == "ok":
                return selected
            if state == "cancel":
                return None
            diagnostics.append(f"{method.__name__}: {diagnostic}")

        # Last-resort local fallback for Python distributions that include Tk.
        try:
            return _pick_folder_tkinter(initial)
        except Exception as exc:
            diagnostics.append(f"tkinter: {exc}")
        detail = " | ".join(item for item in diagnostics if item)
        raise RuntimeError(
            "Il selettore grafico di Windows non è disponibile. "
            "Puoi incollare il percorso manualmente nella finestra di download."
            + (f" Dettaglio: {detail}" if detail else "")
        )

    if sys.platform == "darwin":
        script = '''
on run argv
    set startFolder to POSIX file (item 1 of argv)
    try
        set chosenFolder to choose folder with prompt "Scegli dove salvare gli MP3" default location startFolder
        return POSIX path of chosenFolder
    on error number -128
        return ""
    end try
end run
'''
        result = subprocess.run(
            ["osascript", "-e", script, str(initial)],
            env=HOST_ENV,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
            check=False,
        )
        selected = result.stdout.strip()
        if result.returncode != 0 and not selected:
            raise RuntimeError(result.stderr.strip() or "Selettore cartella macOS non disponibile.")
        return Path(selected) if selected else None

    try:
        return _pick_folder_tkinter(initial)
    except Exception as exc:
        raise RuntimeError("Selettore grafico non disponibile: inserisci il percorso manualmente.") from exc


def spotdl_configuration_available():
    if not DESKTOP_PREVIEW_CATALOG or not DESKTOP_DEVELOPER_SPOTIFY or SPOTDL_OFFICIAL:
        return False
    try:
        return version("spotdl") == "4.6.0"
    except PackageNotFoundError:
        return False


@app.get("/")
def index():
    return render_template("index.html", preview_fixture=DESKTOP_PREVIEW_FIXTURE, preview_catalog=DESKTOP_PREVIEW_CATALOG, spotdl_official=SPOTDL_OFFICIAL, spotdl_configuration_available=spotdl_configuration_available(), ui_language="en" if (DESKTOP_PREVIEW_CATALOG or DESKTOP_PREVIEW_FIXTURE) and os.environ.get("TTF_UI_LANGUAGE") == "en" else "it")


@app.post("/api/local-export/spotify-config")
def api_spotify_config():
    """Parent-only, one-time, in-memory setup. Never echo or persist credentials."""
    global _spotdl_credentials, SPOTDL_OFFICIAL
    if not DESKTOP_PREVIEW_CATALOG or not DESKTOP_DEVELOPER_SPOTIFY:
        return jsonify({"error": "Spotify configuration unavailable."}), 403
    if request.content_length is None or request.content_length > 8192:
        return jsonify({"error": "Invalid Spotify configuration."}), 400
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or set(payload) != {"client_id", "client_secret", "access_token"}:
        return jsonify({"error": "Invalid Spotify configuration."}), 400
    client_id, secret, token = (payload[key] for key in ("client_id", "client_secret", "access_token"))
    if not all(isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value) for value in (client_id, secret)) or not isinstance(token, str) or not re.fullmatch(r"[!-~]{0,4096}", token):
        return jsonify({"error": "Invalid Spotify credentials."}), 400
    with _direct_catalog_lock, exports_lock:
        if desktop_export_closing or exports.get(LOCAL_EXPORT_JOB, {}).get("status") == "running":
            return jsonify({"error": "Finish the current export first."}), 409
        if SPOTDL_OFFICIAL:
            return jsonify({"error": "Restart Track to File to change Spotify credentials."}), 409
        if not spotdl_configuration_available():
            return jsonify({"error": "Compatible spotDL runtime unavailable."}), 503
        _spotdl_credentials = (client_id, secret, token)
        SPOTDL_OFFICIAL = True
        _direct_catalog_cache.clear()
    return jsonify({"ok": True})


@app.get("/api/system")
def api_system():
    try:
        spotdl_version = version("spotdl")
    except PackageNotFoundError:
        spotdl_version = "non disponibile"

    if sys.platform == "darwin":
        platform_name = "macOS"
        file_manager = "Finder"
    elif os.name == "nt":
        platform_name = "Windows"
        file_manager = "Esplora file"
    else:
        platform_name = "Linux"
        file_manager = "File manager"

    try:
        app_version = (BASE_DIR / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        app_version = APP_VERSION

    try:
        if DESKTOP_SPIKE:
            raise ImportError("Provider runtime disabled in desktop spike")
        from spotdl.utils.deno import get_deno_path, is_deno_installed

        deno_path = get_deno_path()
        deno_available = bool(is_deno_installed())
        deno_label = str(deno_path) if deno_available and deno_path else "non disponibile"
    except Exception:
        deno_available = False
        deno_label = "non disponibile"

    return jsonify(
        {
            "ok": True,
            "version": app_version,
            "spotdl": spotdl_version,
            "python": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
            "downloads": str(DOWNLOAD_ROOT.resolve()),
            "platform": platform_name,
            "file_manager": file_manager,
            "deno_available": deno_available,
            "deno": deno_label,
        }
    )


@app.post("/api/pick-folder")
def api_pick_folder():
    payload = request.get_json(silent=True)
    if payload is None:
        payload = {}
    if not isinstance(payload, dict):
        return jsonify({"error": "Richiesta non valida."}), 400
    try:
        initial = normalize_destination_root(str(payload.get("initial") or ""), create=False)
    except (ValueError, OSError):
        initial = DOWNLOAD_ROOT.resolve()
    if not initial.exists():
        initial = initial.parent if initial.parent.exists() else DOWNLOAD_ROOT.resolve()

    try:
        selected = pick_destination_folder(initial)
        if selected is None:
            return jsonify({"ok": True, "canceled": True})
        selected = normalize_destination_root(str(selected), create=False)
        return jsonify({"ok": True, "canceled": False, "path": str(selected)})
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.post("/api/preview")
def api_preview():
    payload = request.get_json(silent=True)
    if payload is None:
        payload = {}
    if not isinstance(payload, dict):
        return jsonify({"error": "Richiesta non valida."}), 400
    spotify_url = str(payload.get("url", "")).strip()
    valid, validation_error = validate_spotify_input(spotify_url)
    if not valid:
        return jsonify({"error": validation_error}), 400
    try:
        if DESKTOP_PREVIEW_CATALOG and SPOTDL_OFFICIAL:
            if payload.get("manifest") is True:
                return jsonify(direct_spotdl_manifest(spotify_url, refresh=payload.get("refresh") is True))
        if DESKTOP_PREVIEW_CATALOG and payload.get("discover") is True:
            from commons_audio import discover
            from musicbrainz_preview import CatalogError

            try:
                manifest = catalog_manifest_for_selection(payload)
                result = discover(manifest)
            except ValueError as exc:
                raise CatalogError(str(exc)) from exc
            return jsonify({**result, "catalog_url": manifest["catalog_url"]})
        if DESKTOP_PREVIEW_CATALOG and payload.get("manifest") is True:
            from musicbrainz_preview import CatalogError, artist_releases, catalog_manifest

            preview = fetch_spotify_preview(spotify_url)
            if preview.get("type") == "artist":
                selected = payload.get("catalog_url")
                if selected is None:
                    return jsonify(artist_releases(preview, payload.get("offset", 0)))
                if not isinstance(selected, str):
                    raise CatalogError("Invalid release selection.")
                return jsonify(catalog_manifest(preview, selected))
            return jsonify(catalog_manifest(preview))
        if DESKTOP_PREVIEW_FIXTURE or DESKTOP_PREVIEW_CATALOG:
            return jsonify(fetch_spotify_preview(spotify_url, refresh=payload.get("refresh") is True))
        return jsonify(fetch_spotify_preview(spotify_url))
    except SpotifyLinkError as exc:
        if DESKTOP_PREVIEW_CATALOG:
            return jsonify({"error": str(exc)}), 400
        if DESKTOP_PREVIEW_FIXTURE:
            return jsonify({"error": str(exc)}), 404
        return jsonify({"error": f"Anteprima Spotify non disponibile: {exc}"}), 502
    except Exception as exc:
        if DESKTOP_PREVIEW_CATALOG:
            from musicbrainz_preview import CatalogError

            if isinstance(exc, CatalogError):
                return jsonify({"error": str(exc)}), 422
            if isinstance(exc, SpotifyCatalogError):
                return jsonify({"error": str(exc), "upstream_status": exc.upstream_status}), 502
            return jsonify({"error": "Catalog unavailable."}), 502
        return jsonify({"error": f"Anteprima Spotify non disponibile: {exc}"}), 502


@app.post("/api/start")
def api_start():
    if DESKTOP_PREVIEW_CATALOG:
        # Serialize download admission with local exports and parent shutdown.
        with exports_lock:
            if desktop_export_closing or any(state["status"] == "running" for state in exports.values()):
                return jsonify({"error": "Finish the current export first."}), 409
            if not SPOTDL_OFFICIAL:
                return jsonify({"error": "Official spotDL configuration required."}), 403
            with jobs_lock:
                if any(job["status"] in RUNNING_STATUSES for job in jobs.values()):
                    return jsonify({"error": "A download is already running."}), 409
            return start_download()
    return start_download()


def start_download():
    payload = request.get_json(silent=True)
    if payload is None:
        payload = {}
    if not isinstance(payload, dict):
        return jsonify({"error": "Richiesta non valida."}), 400
    spotify_url = str(payload.get("url", "")).strip()
    valid, validation_error = validate_spotify_input(spotify_url)
    if not valid:
        return jsonify({"error": validation_error}), 400

    layout = str(payload.get("layout") or "content")
    if layout not in OUTPUT_LAYOUTS:
        return jsonify({"error": "Struttura cartelle non riconosciuta."}), 400
    try:
        if DESKTOP_PREVIEW_CATALOG:
            raw = payload.get("destination_root")
            if not isinstance(raw, str) or not Path(raw).is_absolute():
                raise ValueError("Select a destination with the native folder picker.")
            destination_root = normalize_destination_root(raw, create=False)
            if not destination_root.is_dir() or any(path_is_within(destination_root, root) for root in (BASE_DIR, DATA_ROOT)):
                raise ValueError("Select an existing folder outside application data.")
        else:
            destination_root = normalize_destination_root(str(payload.get("destination_root") or ""), create=False)
    except (ValueError, OSError) as exc:
        return jsonify({"error": str(exc)}), 400

    try:
        cached_url = None
        if not payload.get("refresh_metadata"):
            with preview_cache_lock:
                cached = preview_cache.get(spotify_uri_to_url(spotify_url))
                if cached and time.monotonic() - cached[0] < PREVIEW_TTL:
                    cached_url = cached[1].get("canonical_url")
        spotify_url = resolve_spotify_url(cached_url or spotify_url)
    except (ValueError, OSError) as exc:
        return jsonify({"error": f"Link Spotify non risolto: {exc}"}), 400
    if DESKTOP_PREVIEW_CATALOG and detect_spotify_type(spotify_url) != "track":
        return jsonify({"error": "The first desktop download preview supports single Spotify tracks only."}), 400
    canonical = canonical_spotify_key(spotify_url)
    options = {
        "bitrate": payload.get("bitrate") if payload.get("bitrate") in {"auto", "128k", "192k", "256k", "320k"} else "auto",
        "playlist_numbering": bool(payload.get("playlist_numbering", False)),
        "refresh_metadata": bool(payload.get("refresh_metadata", False)),
        "destination_root": str(destination_root),
        "layout": layout,
    }

    # Reuse only an identical in-flight request. The same Spotify link is
    # intentionally allowed in a different destination/layout/profile.
    with jobs_lock:
        for existing_id, existing in jobs.items():
            existing_options = existing.get("options") or {}
            same_profile = all(
                existing_options.get(key) == options.get(key)
                for key in ("bitrate", "playlist_numbering", "refresh_metadata", "destination_root", "layout")
            )
            if (
                canonical_spotify_key(str(existing.get("url", ""))) == canonical
                and existing["status"] in RUNNING_STATUSES
                and same_profile
            ):
                return jsonify({"job_id": existing_id, "reused": True})
            if (
                canonical_spotify_key(str(existing.get("url", ""))) == canonical
                and existing["status"] in RUNNING_STATUSES
                and existing_options.get("destination_root") == options["destination_root"]
                and existing_options.get("layout") == options["layout"]
            ):
                return jsonify({"error": "Questo link è già in lavorazione nella stessa destinazione. Attendi il completamento oppure scegli un'altra cartella."}), 409
            if existing["status"] in RUNNING_STATUSES and existing_options.get("destination_root"):
                other_root = Path(existing_options["destination_root"])
                same_root = other_root == destination_root
                overlapping = same_root or path_is_within(other_root, destination_root) or path_is_within(destination_root, other_root)
                if overlapping and (layout not in DEDICATED_LAYOUTS or existing_options.get("layout") not in DEDICATED_LAYOUTS or not same_root):
                    return jsonify({"error": "Un altro download usa una destinazione sovrapposta. Attendi che finisca per evitare conflitti tra i file."}), 409

        job_id = uuid.uuid4().hex[:12]
        jobs[job_id] = {
            "id": job_id,
            "url": spotify_url,
            "title": None,
            "entity_type": detect_spotify_type(spotify_url),
            "folder_name": None,
            "destination_path": str(destination_root),
            "status": "queued",
            "dir": None,
            "archive_root": None,
            "plan": None,
            "files": [],
            "index_key": None,
            "logs": deque(maxlen=900),
            "created_at": now_ts(),
            "updated_at": now_ts(),
            "started_at": None,
            "finished_at": None,
            "pid": None,
            "cancel_requested": False,
            "failed_count": 0,
            "failed_urls": [],
            "retry_attempted": False,
            "expected_count": 0,
            "manifest_count": 0,
            "manifest_gap_count": 0,
            "present_count": 0,
            "audited_count": 0,
            "legacy_count": 0,
            "search_done_count": 0,
            "matched_count": 0,
            "match_report": None,
            "manifest_tracks": [],
            "track_progress": {},
            "present_identities": set(),
            "options": options,
        }

    threading.Thread(target=run_spotdl, args=(job_id, spotify_url, options), daemon=True).start()
    return jsonify({"job_id": job_id})


def status_file_rows(job: dict[str, Any]) -> list[dict[str, Any]]:
    """Throttle filesystem work for polling only; terminal state always scans fresh."""
    root = job.get("archive_root")
    if root is None:
        return []
    running = job.get("status") in RUNNING_STATUSES
    scope = (id(job.get("plan")), root, job.get("status"))
    cached = job.get("_status_file_cache")
    if running and cached and cached[0] == scope and time.monotonic() - cached[1] < STATUS_SCAN_INTERVAL:
        return cached[2]
    rows = build_file_rows(current_job_files(job), root)
    if running:
        job["_status_file_cache"] = (scope, time.monotonic(), rows)
    else:
        job.pop("_status_file_cache", None)
    return rows


@app.get("/api/status/<job_id>")
def api_status(job_id: str):
    job = safe_job(job_id)
    if not job:
        return jsonify({"error": "Download non trovato."}), 404

    initial_status = job.get("status")
    files = status_file_rows(job)
    # Snapshot mutable fields together: a resolver can append logs and update
    # counters while a request is serializing the response.
    with jobs_lock:
        snapshot = dict(job)
        snapshot["logs"] = list(job["logs"])
        snapshot["track_progress"] = dict(job.get("track_progress") or {})
        snapshot["present_identities"] = set(job.get("present_identities") or ())
        snapshot["failed_urls"] = list(job.get("failed_urls") or [])
    if initial_status in RUNNING_STATUSES and snapshot.get("status") not in RUNNING_STATUSES:
        # Never publish a cached running snapshot as a terminal result: the
        # browser stops polling as soon as it sees a terminal status.
        files = build_file_rows(current_job_files(snapshot), snapshot.get("archive_root"))
    job = snapshot
    started_at = job.get("started_at") or job["created_at"]
    finished_at = job.get("finished_at") or now_ts()
    return jsonify(
        {
            "id": job_id,
            "status": job["status"],
            "title": job.get("title"),
            "entity_type": job.get("entity_type"),
            "folder_name": job.get("folder_name"),
            "destination_path": job.get("destination_path"),
            "layout": (job.get("options") or {}).get("layout", "content"),
            "mp3_count": len(files),
            "files": files,
            "tracks": build_track_status_rows(job, files),
            "logs": list(job["logs"]),
            "elapsed": max(0, int(finished_at - started_at)),
            "failed_count": int(job.get("failed_count") or 0),
            "failed_urls": list(job.get("failed_urls") or []),
            "retry_attempted": bool(job.get("retry_attempted")),
            "expected_count": int(job.get("expected_count") or 0),
            "present_count": int(job.get("present_count") or 0),
            "audited_count": int(job.get("audited_count") or 0),
            "legacy_count": int(job.get("legacy_count") or 0),
            "search_done_count": int(job.get("search_done_count") or 0),
            "matched_count": int(job.get("matched_count") or 0),
            "zip_available": not DESKTOP_PREVIEW_CATALOG and bool(files) and job["status"] not in RUNNING_STATUSES,
        }
    )


@app.post("/api/cancel/<job_id>")
def api_cancel(job_id: str):
    job = safe_job(job_id)
    if not job:
        return jsonify({"error": "Download non trovato."}), 404
    if job["status"] not in RUNNING_STATUSES:
        return jsonify({"error": "Il download non è in corso."}), 409

    with jobs_lock:
        jobs[job_id]["cancel_requested"] = True
        jobs[job_id]["status"] = "canceling"
    stopped = terminate_job_process(job_id)
    add_log(job_id, "Annullamento richiesto…")
    return jsonify({"ok": True, "process_stopped": stopped})


# Desktop export shares one job slot; catalog profiles use explicit output membership.
exports: dict[str, dict[str, Any]] = {}
exports_lock = threading.Lock()
desktop_export_closing = False


def exportable_files(job: dict[str, Any]) -> dict[str, Path]:
    root = job.get("archive_root")
    if not isinstance(root, Path) or not job.get("manifest_tracks"):
        return {}
    files = [p for p in current_job_files(job) if p.is_file() and path_is_within(p, root)]
    by_path = {p.resolve().relative_to(root.resolve()).as_posix(): p.resolve() for p in files}
    rows = build_track_status_rows(job, build_file_rows(files, root))
    return {row["file_path"]: by_path[row["file_path"]] for row in rows
            if row.get("state") == "ready" and row.get("file_path") in by_path}


def export_digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def export_receipt_key(plan, relative, source_hash, fmt, bitrate, metadata):
    identity = [plan["catalog_url"], plan["export_slots"][relative], source_hash, fmt, bitrate, metadata]
    return hashlib.sha256(json.dumps(identity, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def export_audio_key(plan, relative, source_hash, fmt, bitrate, metadata):
    # Stable only for the same recording and occurrence, not editable text tags.
    identity = [plan["catalog_url"], plan["export_slots"][relative].partition(" - ")[0], metadata.get("recording_mbid"),
                metadata.get("track_mbid"), metadata.get("disc_number"), metadata.get("track_number"), source_hash, fmt, bitrate]
    return hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()


def reusable_export(plan, key, folder, target):
    receipts = plan["entry"].get("export_receipts", {})
    receipt = receipts.get(key) if isinstance(receipts, dict) else None
    return verified_export(plan, receipt, folder, target)


def verified_export(plan, receipt, folder, target):
    entry = plan["entry"]
    if not isinstance(receipt, dict):
        return None
    relative = receipt.get("path")
    if not isinstance(relative, str) or relative not in entry.get("files", []) or Path(relative).is_absolute():
        return None
    candidate = plan["destination_root"] / relative
    try:
        if (candidate == target or candidate.parent != target.parent or candidate.resolve() != candidate
                or not path_is_within(candidate, folder) or not candidate.is_file()
                or candidate.suffix.lower() != target.suffix.lower()):
            return None
        if export_digest(candidate) == receipt.get("sha256"):
            return candidate
    except OSError:
        pass
    return None


def run_export(job_id, files, folder, fmt, ffmpeg, cleanup=None, bitrate="auto", metadata=None, index_plan=None):
    canceled = False
    published, receipts = [], {}
    with exports_lock:
        exports[job_id]["phase"] = "converting"
        exports[job_id]["events"] = []
    try:
        for relative, path in files.items():
            with exports_lock:
                if exports[job_id].get("cancel_requested"):
                    canceled = True
                    break
                exports[job_id]["current"] = metadata[relative].get("name", path.name) if metadata is not None else path.name
            try:
                target = (folder / relative).with_suffix("." + fmt)
                if not path_is_within(target, folder) or (index_plan is not None and (target.parent.resolve() != target.parent or any(path_is_within(target, p) for p in (BASE_DIR, DATA_ROOT)))):
                    raise ValueError("Percorso di esportazione non valido")
                key = source_hash = None
                if index_plan is not None and "export_slots" in index_plan:
                    source_hash = export_digest(path)
                    key = export_receipt_key(index_plan, relative, source_hash, fmt, bitrate, metadata[relative])
                    audio_key = export_audio_key(index_plan, relative, source_hash, fmt, bitrate, metadata[relative])
                    existing = reusable_export(index_plan, key, folder, target) if index_plan.get("reuse") else None
                    refreshed = False
                    receipt_hash = index_plan["entry"]["export_receipts"][key]["sha256"] if existing is not None else None
                    if existing is None and fmt == "mp3" and index_plan.get("refresh_tags") and index_plan.get("reuse"):
                        old = index_plan["entry"].get("export_receipts", {})
                        matches = {}
                        for receipt in old.values() if isinstance(old, dict) else ():
                            if isinstance(receipt, dict) and receipt.get("audio_key") == audio_key:
                                candidate = verified_export(index_plan, receipt, folder, target)
                                if candidate is not None and candidate not in files.values():
                                    matches[candidate] = receipt
                        if len(matches) == 1:
                            existing, receipt = next(iter(matches.items()))
                            if export_digest(path) != source_hash:
                                raise ValueError("Source changed before tag refresh.")
                            receipt_hash = refresh_mp3_tags(existing, metadata[relative], expected_sha256=receipt["sha256"], ffmpeg=ffmpeg)
                            refreshed = True
                    if existing is not None:
                        receipts[key] = {"path": existing.relative_to(index_plan["destination_root"]).as_posix(),
                                         "sha256": receipt_hash, "audio_key": audio_key}
                        published.append(existing)
                        with exports_lock:
                            exports[job_id]["completed"] += 1
                            counter = "refreshed" if refreshed else "reused"
                            exports[job_id][counter] = exports[job_id].get(counter, 0) + 1
                            exports[job_id]["events"].append({"result": counter, "name": existing.relative_to(folder).as_posix()})
                        continue
                if metadata is not None:
                    export_audio(path, target, fmt, ffmpeg, bitrate, metadata=metadata[relative])
                elif fmt == "mp3":
                    export_audio(path, target, fmt, ffmpeg, bitrate)
                else:
                    export_audio(path, target, fmt, ffmpeg)
                published.append(target)
                with exports_lock:
                    exports[job_id]["completed"] += 1
                    exports[job_id]["events"].append({"result": "converted", "name": target.relative_to(folder).as_posix()})
                if key is not None and export_digest(path) == source_hash:
                    receipts[key] = {"path": target.relative_to(index_plan["destination_root"]).as_posix(),
                                     "sha256": export_digest(target), "audio_key": audio_key}
            except Exception as exc:
                with exports_lock:
                    exports[job_id]["errors"].append(f"{path.name}: {exc}")
    finally:
        if index_plan is not None and published:
            try:
                with index_lock:
                    root = index_plan["destination_root"]
                    current = _read_index_unlocked().get(index_plan["index_key"], {})
                    previous = [root / p for p in current.get("files", []) if isinstance(p, str) and not Path(p).is_absolute()
                                and Path(p).suffix.lower() == "." + fmt and path_is_within(root / p, root) and (root / p).is_file()]
                    _update_index_files_locked(index_plan, previous + published, receipts)
            except (OSError, RuntimeError) as exc:
                with exports_lock:
                    exports[job_id]["errors"].append(f"Index update: {exc}")
        if cleanup is not None:
            try:
                cleanup()
            except OSError as exc:
                with exports_lock:
                    exports[job_id]["errors"].append(f"Temporary source cleanup: {exc}")
        with exports_lock:
            state = exports[job_id]
            state["status"] = "canceled" if canceled else ("done" if not state["errors"] else ("partial" if state["completed"] else "error"))
            state["current"] = ""


@app.post("/api/export/<job_id>")
def api_export(job_id):
    job = safe_job(job_id)
    if not job:
        return jsonify({"error": "Download non trovato."}), 404
    if job["status"] in RUNNING_STATUSES:
        return jsonify({"error": "Attendi la fine del download."}), 409
    payload = request.get_json(silent=True)
    if payload is None:
        payload = {}
    if not isinstance(payload, dict):
        return jsonify({"error": "Richiesta non valida."}), 400
    fmt = str(payload.get("format") or "")
    if fmt not in AUDIO_FORMATS:
        return jsonify({"error": "Formato non supportato."}), 400
    try:
        bitrate = validate_export_bitrate(fmt, payload.get("bitrate", "auto"))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        return jsonify({"error": "FFmpeg non trovato. Esegui REPAIR e riprova."}), 503
    with exports_lock:
        if DESKTOP_EXPORT_TEST and desktop_export_closing:
            return jsonify({"error": "Desktop export test is closing."}), 409
        if safe_job(job_id) is not job:
            return jsonify({"error": "Download non più disponibile."}), 404
        if exports.get(job_id, {}).get("status") == "running":
            return jsonify({"error": "Esportazione già in corso."}), 409
        files = exportable_files(job)
        selected = payload.get("file")
        if selected:
            if not isinstance(selected, str) or selected not in files:
                return jsonify({"error": "Traccia non disponibile."}), 404
            files = {selected: files[selected]}
        if not files:
            return jsonify({"error": "Nessun MP3 associato al manifest disponibile."}), 404
        folder = job["archive_root"] / f"Esportazione {fmt.upper()} - {uuid.uuid4().hex[:8]}"
        try:
            folder.mkdir(exist_ok=False)
        except OSError as exc:
            return jsonify({"error": f"Impossibile creare la cartella: {exc}"}), 400
        exports[job_id] = dict(status="running", format=fmt, folder=str(folder), total=len(files), completed=0, errors=[], current="")
    threading.Thread(target=run_export, args=(job_id, files, folder, fmt, ffmpeg, None, bitrate), daemon=True).start()
    return jsonify({"ok": True})


def local_export_destination(raw_destination):
    if not isinstance(raw_destination, str) or not Path(raw_destination).is_absolute():
        raise ValueError("Select an absolute destination.")
    destination = Path(raw_destination).resolve(strict=True)
    if not destination.is_dir() or any(path_is_within(destination, root) for root in (BASE_DIR, DATA_ROOT)):
        raise ValueError("Choose an existing folder outside application data.")
    return destination


def local_export_plan(payload):
    if not isinstance(payload, dict) or payload.get("format") not in AUDIO_FORMATS:
        raise ValueError("Invalid export format.")
    validate_export_bitrate(payload["format"], payload.get("bitrate", "auto"))
    raw_files, raw_destination = payload.get("files"), payload.get("destination")
    if not isinstance(raw_files, list) or not 1 <= len(raw_files) <= 500:
        raise ValueError("Select 1–500 MP3 files.")
    destination = local_export_destination(raw_destination)
    files, seen, names = {}, set(), set()
    for raw in raw_files:
        if not isinstance(raw, str) or not Path(raw).is_absolute():
            raise ValueError("Invalid source path.")
        source = Path(raw).resolve(strict=True)
        if source.suffix.lower() != ".mp3" or not source.is_file():
            raise ValueError("Select MP3 files only.")
        if source in seen:
            continue
        seen.add(source)
        name, number = source.stem, 2
        while name.casefold() in names:
            name = f"{source.stem} ({number})"
            number += 1
        names.add(name.casefold())
        files[name + ".mp3"] = source
    return files, destination, payload["format"]


def spotdl_export_manifest(path):
    """Consume the original spotDL save format, without executing embedded source URLs."""
    if not isinstance(path, str) or not Path(path).is_absolute():
        raise ValueError("Select an absolute spotDL manifest path.")
    file = Path(path).resolve(strict=True)
    if file.suffix.lower() != ".spotdl" or not file.is_file():
        raise ValueError("Select a .spotdl manifest file.")
    try:
        songs = load_spotdl_manifest(file, strict=True)
    except (RuntimeError, UnicodeError) as exc:
        raise ValueError("Unreadable or invalid spotDL manifest.") from exc

    return spotdl_manifest_rows(songs, file.stem)


def spotdl_manifest_rows(songs, fallback_title):
    def text(value):
        if not isinstance(value, str) or len(value) > 1000 or any(ord(c) < 32 for c in value):
            raise ValueError("Invalid text in spotDL manifest.")
        return value.strip()

    playlist_url = songs[0].get("list_url")
    if (isinstance(playlist_url, str) and playlist_url.startswith("https://open.spotify.com/playlist/") and
            all(song.get("list_url") == playlist_url for song in songs) and any(song.get("list_position") is not None for song in songs)):
        positions = [song.get("list_position") for song in songs]
        if any(type(pos) is not int for pos in positions) or sorted(positions) != list(range(1, len(songs) + 1)):
            raise ValueError("Incomplete or invalid playlist positions in spotDL manifest.")
        songs.sort(key=lambda song: song["list_position"])
    rows = []
    collection_urls, collection_names = set(), set()
    for position, song in enumerate(songs, 1):
        name = text(song.get("name"))
        list_url = text(song.get("list_url") or "")
        if list_url:
            if not re.fullmatch(r"https://open\.spotify\.com/(?:album|playlist|artist)/[A-Za-z0-9]+", list_url):
                raise ValueError("Invalid collection URL in spotDL manifest.")
            collection_urls.add(list_url)
        list_name = text(song.get("list_name") or "")
        if list_name:
            collection_names.add(list_name)
        duration = song.get("duration")
        if not name or type(duration) not in (int, float) or not 0 < duration <= 86400 or not math.isfinite(duration):
            raise ValueError("Missing or invalid track title or duration.")
        row = dict(url=song["url"], name=name, duration=duration, list_position=position)
        isrc = text(song.get("isrc") or "").upper()
        if isrc and not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{3}[0-9]{7}", isrc):
            raise ValueError("Invalid ISRC in spotDL manifest.")
        row["isrcs"] = [isrc] if isrc else []
        for field in ("artists", "album_artist", "genres"):
            value = song.get(field) or []
            if isinstance(value, str):
                value = [value]
            if not isinstance(value, list) or len(value) > 100:
                raise ValueError("Invalid artist or genre list.")
            row[field] = [text(item) for item in value]
        for field in ("album_name", "date"):
            row[field] = text(song.get(field) or "")
        for field in ("track_number", "disc_number", "disc_count", "tracks_count", "year"):
            value = song.get(field)
            if value is not None and (type(value) is not int or not 0 <= value <= 99999):
                raise ValueError("Invalid numeric metadata in spotDL manifest.")
            row[field] = value
        if type(song.get("explicit")) is bool:
            row["explicit"] = song["explicit"]
        rows.append(row)
    # A save can contain several queries. Only use a collection identity when all
    # rows explicitly agree; never synthesize Spotify collection IDs.
    identity = "spotdl-manifest:" + hashlib.sha256(json.dumps(rows, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    collection = next(iter(collection_urls)) if len(collection_urls) == 1 and all(song.get("list_url") in collection_urls for song in songs) else None
    if collection is None and len(rows) == 1:
        collection = rows[0]["url"]
    title = next(iter(collection_names)) if collection and len(collection_names) == 1 else fallback_title
    return dict(source="spotdl", title=title, canonical_url=collection or identity,
                catalog_url=identity, entity_type=detect_spotify_type(collection) if collection else "music", tracks=rows)


_direct_catalog_cache = OrderedDict()
_direct_catalog_lock = threading.Lock()


def direct_spotdl_manifest(url, *, refresh=False):
    from spotdl_catalog import resolve_rows

    resolved = resolve_spotify_url(url)
    kind, identifier = urlsplit(resolved).path.strip("/").split("/")[-2:]
    canonical = f"https://open.spotify.com/{kind}/{identifier}"
    with _direct_catalog_lock:
        cached = _direct_catalog_cache.get(canonical)
        if not refresh and cached and time.monotonic() - cached[0] < PREVIEW_TTL:
            return cached[1]
        songs = validate_spotdl_rows(resolve_rows(canonical, *_spotdl_credentials), strict=True)
        if kind == "track":
            if len(songs) != 1 or songs[0]["url"] != canonical:
                raise ValueError("Track identity mismatch.")
            title = songs[0].get("name") or identifier
        else:
            if any(row.get("list_url") != canonical or row.get("list_length") != len(songs) for row in songs):
                raise ValueError("Incomplete or mismatched collection.")
            if kind == "album" and any(row.get("tracks_count") != len(songs) for row in songs):
                raise ValueError("Incomplete album.")
            if kind == "playlist" and any(type(row.get("list_position")) is not int for row in songs):
                raise ValueError("Missing playlist positions.")
            title = identifier
        manifest = spotdl_manifest_rows(songs, title)
        if manifest["canonical_url"] != canonical:
            raise ValueError("Catalog identity mismatch.")
        manifest["track_count"] = len(songs)
        _direct_catalog_cache[canonical] = (time.monotonic(), manifest)
        _direct_catalog_cache.move_to_end(canonical)
        while len(_direct_catalog_cache) > 8:
            _direct_catalog_cache.popitem(last=False)
        return manifest


def spotdl_export_files(manifest, sources, *, require_isrc=False):
    """Use v3.7 track URL / ISRC identities, with strict duration and conflict checks."""
    from mutagen.mp3 import MP3

    rows = manifest["tracks"]
    by_url = {}
    for path in sources:
        audio = MP3(path)
        tags = audio.tags
        if tags is None:
            raise ValueError(f"Missing identity tags: {path.name}")
        url = tags.get("WOAS")
        url = str(url.url) if url else ""
        isrcs = {str(code).upper() for code in tags["TSRC"].text} if "TSRC" in tags else set()
        if url and not re.fullmatch(r"https://open\.spotify\.com/track/[A-Za-z0-9]+", url):
            raise ValueError(f"Invalid Spotify identity: {path.name}")
        if any(not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{3}[0-9]{7}", code) for code in isrcs):
            raise ValueError(f"Invalid ISRC: {path.name}")
        identities = {row["url"] for row in rows if (row["url"] == url if url else
                      bool(isrcs) and isrcs.issubset(row["isrcs"]))}
        if len(identities) != 1:
            raise ValueError(f"Missing or ambiguous Spotify track match: {path.name}")
        identity = identities.pop()
        if identity in by_url:
            raise ValueError(f"Multiple selected files match one track: {path.name}")
        for row in rows:
            if row["url"] != identity:
                continue
            if require_isrc and (not isrcs or not row["isrcs"] or not isrcs.issubset(row["isrcs"])):
                raise ValueError(f"Missing or conflicting required ISRC: {path.name}")
            if isrcs and row["isrcs"] and not isrcs.issubset(row["isrcs"]):
                raise ValueError(f"Conflicting ISRC: {path.name}")
            if abs(audio.info.length - row["duration"]) > 2:
                raise ValueError(f"Track duration mismatch: {path.name}")
        by_url[identity] = path
    if set(by_url) != {row["url"] for row in rows}:
        raise ValueError("Select one matching MP3 for every distinct Spotify track.")
    return {f"{index:03d} - {safe_filename_component(row['name'])}.mp3": by_url[row["url"]]
            for index, row in enumerate(rows, 1)}


def spotdl_export_plan(payload):
    from mutagen import MutagenError

    files, destination, fmt = local_export_plan(payload)
    manifest = spotdl_export_manifest(payload["manifest_path"])
    try:
        files = spotdl_export_files(manifest, files.values())
    except (MutagenError, UnicodeError) as exc:
        raise ValueError("Unreadable audio or identity tags.") from exc
    metadata = catalog_export_metadata(files, manifest)
    for row in metadata.values():
        row["spotify_manifest_url"] = row["url"]
    return files, destination, fmt, metadata, manifest


def catalog_export_files(manifest, sources):
    """Associate explicitly selected MP3s by recording ID or ISRC and duration.

    This checks metadata consistency, not acoustic identity or ownership.
    Repeated recordings in a release intentionally produce repeated outputs.
    """
    from mutagen.mp3 import MP3
    from musicbrainz_preview import MBID

    rows = manifest["tracks"]
    if not rows or len(rows) > 500:
        raise ValueError("Invalid catalog track list.")
    by_recording = {}
    for path in sources:
        audio = MP3(path)
        tags = audio.tags
        if tags is None:
            raise ValueError(f"Missing identity tags: {path.name}")
        ufid = tags.get("UFID:http://musicbrainz.org")
        recording = ufid.data.decode("ascii") if ufid is not None else None
        if recording is not None and not MBID.fullmatch(recording):
            raise ValueError(f"Invalid recording identifier: {path.name}")
        isrc = set(str(s).upper() for s in tags["TSRC"].text) if "TSRC" in tags else set()
        if any(not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{3}[0-9]{7}", code) for code in isrc):
            raise ValueError(f"Invalid ISRC: {path.name}")
        identities = {row["recording_mbid"] for row in rows if
                      (recording == row["recording_mbid"] if recording is not None
                       else bool(isrc) and isrc.issubset(row["isrcs"]))}
        if len(identities) != 1:
            raise ValueError(f"Missing or ambiguous recording match: {path.name}")
        identity = identities.pop()
        for row in rows:
            if row["recording_mbid"] != identity:
                continue
            if isrc and row["isrcs"] and not isrc.issubset(row["isrcs"]):
                raise ValueError(f"Conflicting ISRC: {path.name}")
            if row["duration"] is None or abs(audio.info.length - row["duration"]) > 2:
                raise ValueError(f"Recording duration mismatch: {path.name}")
        if identity in by_recording:
            raise ValueError(f"Multiple selected files match one recording: {path.name}")
        by_recording[identity] = path
    if set(by_recording) != {row["recording_mbid"] for row in rows}:
        raise ValueError("Select one matching MP3 for every distinct recording.")
    return {f"{index:03d} - {safe_filename_component(row['name'])}.mp3": by_recording[row["recording_mbid"]]
            for index, row in enumerate(rows, 1)}


def catalog_export_metadata(files, manifest):
    """Use only verified catalog rows, not renderer-supplied tags."""
    return {name: {**row, "isrc": row["isrcs"][0] if len(row["isrcs"]) == 1 else None}
            for name, row in zip(files, manifest["tracks"], strict=True)}


def catalog_manifest_for_selection(payload):
    from musicbrainz_preview import catalog_manifest

    url, expected = payload.get("url"), payload.get("catalog_url")
    if not isinstance(url, str) or not isinstance(expected, str) or not validate_spotify_input(url)[0]:
        raise ValueError("Invalid catalog selection.")
    if SPOTDL_OFFICIAL:
        manifest = direct_spotdl_manifest(url)
        if manifest["catalog_url"] != expected:
            raise ValueError("Catalog selection changed; refresh the track list.")
        return manifest
    preview = fetch_spotify_preview(url)
    if preview.get("type") == "artist":
        return catalog_manifest(preview, expected)
    if preview.get("catalog_url") != expected:
        raise ValueError("Catalog selection changed; refresh the track list.")
    return catalog_manifest(preview)


def catalog_export_plan(payload):
    from mutagen import MutagenError

    files, destination, fmt = local_export_plan(payload)
    try:
        manifest = catalog_manifest_for_selection(payload)
        files = (spotdl_export_files if manifest.get("source") == "spotdl" else catalog_export_files)(manifest, files.values())
    except (MutagenError, UnicodeError) as exc:
        raise ValueError("Unreadable audio or identity tags.") from exc
    metadata = catalog_export_metadata(files, manifest)
    if manifest.get("source") == "spotdl":
        for row in metadata.values():
            row["spotify_manifest_url"] = row["url"]
    return files, destination, fmt, metadata, manifest


def catalog_layout_plan(payload, destination, files, metadata, manifest):
    """Use v3.7 layout profiles and naming; reserve names without overwriting."""
    layout = payload["layout"]
    fmt = payload["format"]
    if not isinstance(layout, str) or layout not in OUTPUT_LAYOUTS:
        raise ValueError("Invalid output layout.")
    plan = choose_download_plan(manifest["canonical_url"], manifest["title"],
                                manifest["entity_type"] if manifest.get("source") == "spotdl" else
                                "album" if manifest["catalog_url"].startswith("https://musicbrainz.org/release/") else "track",
                                destination, layout, export_format=fmt)
    folder = plan["archive_root"]
    names, tags, reserved = {}, {}, {}
    def component(value, fallback):
        return safe_folder_name(str(value or fallback))
    for old, source in files.items():
        row = metadata[old]
        artist = component((row.get("artists") or [None])[0], "Unknown artist")
        album_artist = component((row.get("album_artist") or [artist])[0], "Unknown artist")
        album = component(row.get("album_name"), "Unknown album")
        directory = layout_directory(folder, layout, album, artist, album_artist)
        if directory.resolve() != directory or not path_is_within(directory, folder) or any(path_is_within(directory, p) for p in (BASE_DIR, DATA_ROOT)):
            raise ValueError("Output folder escapes selected destination.")
        track, disc = row.get("track_number"), row.get("disc_number") or 1
        multi = disc > 1 or (row.get("disc_count") or 1) > 1
        prefix = (f"{disc}-{track:02d} " if multi else f"{track:02d} ") if track else ""
        if manifest.get("source") == "spotdl":
            prefix = f"{row['list_position']:03d} - "
        stem = safe_filename_component(prefix + row["name"])
        if stem.split(".", 1)[0].upper() in WINDOWS_RESERVED_NAMES:
            stem = "_" + stem
        directory_key = str(directory).casefold()
        if directory_key not in reserved:
            reserved[directory_key] = {p.name.casefold() for p in directory.iterdir()} if directory.is_dir() else set()
        used = reserved[directory_key]
        name, n = stem + "." + fmt, 2
        while name.casefold() in used:
            name = f"{stem} ({n}).{fmt}"
            n += 1
        used.add(name.casefold())
        relative = (directory / name).relative_to(folder).as_posix()
        names[relative], tags[relative] = source, row
    plan.update(catalog_url=manifest["catalog_url"], export_slots=dict(zip(names, files, strict=True)),
                reuse=payload.get("reuse", False), refresh_tags=payload.get("refresh_tags", False))
    return folder, names, tags, plan


def run_catalog_online_export(payload, folder, fmt, ffmpeg):
    from commons_audio import acquire

    def canceled():
        with exports_lock:
            return exports[LOCAL_EXPORT_JOB].get("cancel_requested", False)

    try:
        temporary = tempfile.TemporaryDirectory(prefix="ttf-commons-")
        with temporary as temp:
            if canceled():
                raise InterruptedError("Acquisition canceled.")
            manifest = catalog_manifest_for_selection(payload)
            spotify = manifest.get("source") == "spotdl"
            identity = "url" if spotify else "recording_mbid"
            if len({row[identity] for row in manifest["tracks"]}) != len(payload["commons_urls"]):
                raise ValueError("Provide one Commons source per distinct track.")
            if spotify and any(not row["isrcs"] for row in manifest["tracks"]):
                raise ValueError("Commons acquisition requires an ISRC for each Spotify track.")
            paths, evidence = acquire(payload["commons_urls"], Path(temp), canceled)
            files = (spotdl_export_files(manifest, paths, require_isrc=True) if spotify
                     else catalog_export_files(manifest, paths))
            metadata = catalog_export_metadata(files, manifest)
            if spotify:
                for row in metadata.values():
                    row["spotify_manifest_url"] = row["url"]
            plan = None
            if "layout" in payload:
                folder, files, metadata, plan = catalog_layout_plan(payload, folder, files, metadata, manifest)
            if canceled():
                raise InterruptedError("Acquisition canceled.")
            evidence_name = f"sources-{uuid.uuid4().hex}.json" if plan is not None else "sources.json"
            with (folder / evidence_name).open("x", encoding="utf-8") as output:
                json.dump({"sources": evidence, "outputs": {str(Path(name).with_suffix("." + fmt)): path.name for name, path in files.items()},
                           "catalog_url": payload["catalog_url"]}, output, indent=2)
            with exports_lock:
                exports[LOCAL_EXPORT_JOB].update(total=len(files), current="", folder=str(folder), phase="converting")
            run_export(LOCAL_EXPORT_JOB, files, folder, fmt, ffmpeg, cleanup=temporary.cleanup, bitrate=payload.get("bitrate", "auto"), metadata=metadata, index_plan=plan)
    except Exception as exc:
        with exports_lock:
            state = exports[LOCAL_EXPORT_JOB]
            state.update(status="canceled" if state.get("cancel_requested") or isinstance(exc, InterruptedError) else "error", current="")
            if state["status"] == "error":
                state["errors"].append(str(exc))


@app.post("/api/local-export")
def api_local_export():
    try:
        payload = request.get_json(silent=True)
        metadata = None
        plan = None
        if isinstance(payload, dict) and "reuse" in payload and (type(payload["reuse"]) is not bool or "layout" not in payload):
            raise ValueError("Invalid reuse option.")
        if isinstance(payload, dict) and "layout" in payload and (not isinstance(payload["layout"], str) or payload["layout"] not in OUTPUT_LAYOUTS or not DESKTOP_PREVIEW_CATALOG or not ({"catalog_url", "manifest_path"} & payload.keys())):
            raise ValueError("Invalid catalog output layout.")
        if isinstance(payload, dict) and "refresh_tags" in payload and (type(payload["refresh_tags"]) is not bool or
                (payload["refresh_tags"] and (payload.get("format") != "mp3" or payload.get("reuse") is not True or "layout" not in payload))):
            raise ValueError("Invalid tag refresh option.")
        online = isinstance(payload, dict) and "commons_urls" in payload
        if isinstance(payload, dict) and "manifest_path" in payload:
            if not DESKTOP_PREVIEW_CATALOG or online or "url" in payload or "catalog_url" in payload or "layout" not in payload or payload.get("refresh_tags"):
                raise ValueError("Invalid spotDL manifest export.")
            files, destination, fmt, metadata, manifest = spotdl_export_plan(payload)
        elif online:
            from commons_audio import titles
            if not DESKTOP_PREVIEW_CATALOG or payload.get("format") not in AUDIO_FORMATS or "files" in payload or not all(isinstance(payload.get(k), str) for k in ("url", "catalog_url")):
                raise ValueError("Invalid online catalog export.")
            titles(payload["commons_urls"])
            destination = local_export_destination(payload.get("destination"))
            fmt = payload["format"]
        elif isinstance(payload, dict) and ('url' in payload or 'catalog_url' in payload):
            if not DESKTOP_PREVIEW_CATALOG:
                raise ValueError('Catalog export is not enabled.')
            files, destination, fmt, metadata, manifest = catalog_export_plan(payload)
        else:
            files, destination, fmt = local_export_plan(payload)
        bitrate = validate_export_bitrate(fmt, payload.get("bitrate", "auto"))
    except (ValueError, TypeError, OSError) as exc:
        return jsonify({"error": str(exc)}), 400
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return jsonify({"error": "FFmpeg not available."}), 503
    with exports_lock:
        if desktop_export_closing or exports.get(LOCAL_EXPORT_JOB, {}).get("status") == "running":
            return jsonify({"error": "Export already running or closing."}), 409
        if DESKTOP_PREVIEW_CATALOG:
            with jobs_lock:
                if any(job["status"] in RUNNING_STATUSES for job in jobs.values()):
                    return jsonify({"error": "Finish the current download first."}), 409
        try:
            if "layout" in payload:
                folder = destination
                if not online:
                    folder, files, metadata, plan = catalog_layout_plan(payload, destination, files, metadata, manifest)
            else:
                folder = destination / f"Track to File {fmt.upper()} - {uuid.uuid4().hex[:12]}"
                folder.mkdir(exist_ok=False)
        except (OSError, ValueError, RuntimeError) as exc:
            return jsonify({"error": str(exc)}), 400
        exports[LOCAL_EXPORT_JOB] = dict(status="running", format=fmt, bitrate=bitrate, folder=str(folder), total=len(payload["commons_urls"]) if online else len(files), completed=0, reused=0, errors=[], events=[], phase="acquiring" if online else "converting", current="Acquiring Commons audio" if online else "")
        target, args = (run_catalog_online_export, (payload, folder, fmt, ffmpeg)) if online else (run_export, (LOCAL_EXPORT_JOB, files, folder, fmt, ffmpeg))
        threading.Thread(target=target, args=args, kwargs={} if online else {"bitrate": bitrate, "metadata": metadata, "index_plan": plan}, daemon=True).start()
    return jsonify({"ok": True})


def desktop_library_entry(key, entry):
    """Explicit desktop index membership only; never scan a shared directory."""
    fmt = entry.get("export_format")
    raw = entry.get("destination_root")
    layout = entry.get("layout")
    content = entry.get("content_folder")
    if not isinstance(fmt, str) or fmt not in AUDIO_FORMATS or not key.startswith(f"desktop-export:{fmt}:") or not isinstance(layout, str) or layout not in OUTPUT_LAYOUTS:
        return None
    if not isinstance(raw, str) or not Path(raw).is_absolute() or not isinstance(content, str):
        return None
    if content and (content in {".", ".."} or Path(content).name != content or "/" in content or "\\" in content):
        return None
    if bool(content) != (layout in DEDICATED_LAYOUTS):
        return None
    root = Path(raw)
    folder = root / content
    if folder.resolve() != folder or any(path_is_within(folder, p) for p in (BASE_DIR, DATA_ROOT)):
        return None
    files = entry.get("files")
    if not isinstance(files, list):
        return None
    present = set()
    tracked = set()
    for value in files:
        if not isinstance(value, str) or Path(value).is_absolute() or ".." in Path(value).parts:
            continue
        candidate = root / value
        if candidate.suffix.lower() != "." + fmt or not path_is_within(candidate, folder) or candidate.resolve() != candidate:
            continue
        tracked.add(value)
        if candidate.is_file():
            present.add(value)
    if not tracked:
        return None
    return dict(id=key, title=str(entry.get("title") or folder.name), format=fmt,
                layout=layout, folder=str(folder), available=len(present), tracked=len(tracked),
                can_open=folder.is_dir())


@app.get("/api/local-export/library")
def api_desktop_library():
    try:
        entries = [item for key, entry in load_index().items() if (item := desktop_library_entry(key, entry)) is not None]
    except (OSError, RuntimeError, ValueError) as exc:
        return jsonify({"error": str(exc)}), 500
    return jsonify({"entries": sorted(entries, key=lambda item: (item["title"].casefold(), item["id"]))})


@app.post("/api/local-export/folder")
def api_desktop_folder():
    payload = request.get_json(silent=True)
    key = payload.get("id") if isinstance(payload, dict) else None
    if not isinstance(key, str):
        return jsonify({"error": "Invalid library entry."}), 400
    try:
        item = desktop_library_entry(key, load_index().get(key, {}))
    except (OSError, RuntimeError, ValueError) as exc:
        return jsonify({"error": str(exc)}), 500
    if item is None or not item["can_open"]:
        return jsonify({"error": "Export folder unavailable."}), 404
    return jsonify({"folder": item["folder"]})


@app.get("/api/local-export")
def api_local_export_status():
    return api_export_status(LOCAL_EXPORT_JOB)


@app.post("/api/local-export/cancel")
def api_local_export_cancel():
    with exports_lock:
        state = exports.get(LOCAL_EXPORT_JOB, {})
        if state.get("status") != "running":
            return jsonify({"error": "No active export."}), 409
        state["cancel_requested"] = True
    return jsonify({"ok": True})


@app.get("/api/export/<job_id>")
def api_export_status(job_id):
    with exports_lock:
        state = exports.get(job_id)
        if not state:
            return jsonify({"status": "idle"})
        return jsonify({**state, "errors": list(state["errors"]), "events": list(state.get("events", []))})


@app.post("/api/export/<job_id>/open")
def api_open_export(job_id):
    with exports_lock:
        folder = exports.get(job_id, {}).get("folder")
    if not folder or not Path(folder).is_dir():
        return jsonify({"error": "Cartella di esportazione non disponibile."}), 404
    try:
        open_folder(Path(folder))
    except OSError as exc:
        return jsonify({"error": str(exc)}), 500
    return jsonify({"ok": True})


@app.get("/download/<job_id>")
def download_zip(job_id: str):
    job = safe_job(job_id)
    if not job:
        return "Download non trovato", 404
    if job["status"] in RUNNING_STATUSES:
        return "Download ancora in corso", 409

    mp3s = current_job_files(job)
    archive_root: Path | None = job.get("archive_root")
    if archive_root is None or not mp3s:
        return "Nessun MP3 disponibile", 404

    archive_name = f"{safe_folder_name(str(job.get('title') or job.get('folder_name') or 'Spotify download'))}.zip"
    archive_path = ARCHIVE_ROOT / f"{job_id}-{uuid.uuid4().hex[:8]}.zip"
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_STORED) as archive:
        for path in mp3s:
            try:
                arcname = path.resolve().relative_to(archive_root.resolve())
            except (OSError, ValueError):
                continue
            archive.write(path, arcname=arcname)

    response = send_file(archive_path, as_attachment=True, download_name=archive_name)

    @response.call_on_close
    def cleanup_archive() -> None:
        try:
            archive_path.unlink(missing_ok=True)
        except OSError:
            threading.Timer(30.0, lambda: archive_path.unlink(missing_ok=True)).start()

    return response


@app.get("/file/<job_id>/<path:filename>")
def download_single(job_id: str, filename: str):
    job = safe_job(job_id)
    if not job:
        return "Download non trovato", 404
    archive_root: Path | None = job.get("archive_root")
    if archive_root is None:
        return "Download non trovato", 404

    candidate = (archive_root / filename).resolve(strict=False)
    allowed = {path.resolve(strict=False) for path in current_job_files(job)}
    if candidate not in allowed or not candidate.is_file():
        return "File non trovato", 404
    return send_file(candidate, as_attachment=True, download_name=candidate.name)


def remove_folder_tree(folder: Path) -> None:
    if not folder.exists():
        return
    if os.name == "nt":
        subprocess.run(
            ["attrib", "-r", "-s", "-h", str(folder / "*"), "/S", "/D"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        subprocess.run(
            ["attrib", "-r", "-s", "-h", str(folder)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    shutil.rmtree(folder, ignore_errors=False)


def remove_tracked_files(files: list[Path], root: Path) -> int:
    parents: set[Path] = set()
    removed = 0
    for path in files:
        try:
            resolved = path.resolve(strict=False)
            if not path_is_within(resolved, root):
                continue
            parents.add(resolved.parent)
            was_present = resolved.is_file()
            resolved.unlink(missing_ok=True)
            if was_present and not resolved.exists():
                removed += 1
            metadata_cache.pop(str(resolved), None)
        except OSError:
            continue

    # Rimuove soltanto sottocartelle ormai vuote; la destinazione scelta non viene mai eliminata.
    for parent in sorted(parents, key=lambda item: len(item.parts), reverse=True):
        current = parent
        while current != root and path_is_within(current, root):
            try:
                current.rmdir()
            except OSError:
                break
            current = current.parent
    return removed


def open_folder(folder: Path) -> None:
    if os.name == "nt":
        os.startfile(folder)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(folder)], env=HOST_ENV)
    else:
        subprocess.Popen(["xdg-open", str(folder)], env=HOST_ENV)


@app.post("/api/open-folder/<job_id>")
def api_open_folder(job_id: str):
    job = safe_job(job_id)
    if not job or job.get("dir") is None:
        return jsonify({"error": "La cartella non è ancora disponibile."}), 404
    try:
        open_folder(job["dir"])
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500
    return jsonify({"ok": True})


@app.post("/api/open-downloads")
def api_open_downloads():
    try:
        open_folder(DOWNLOAD_ROOT)
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500
    return jsonify({"ok": True})


@app.get("/api/library")
def api_library():
    try:
        index = load_index()
    except RuntimeError as exc:
        return jsonify({"error": str(exc)}), 409
    rows: list[dict[str, Any]] = []
    for key, entry in index.items():
        if entry.get("export_format"):
            continue
        folder = entry_open_folder(entry)
        if not folder.exists():
            continue
        mp3s = indexed_entry_files(entry)
        try:
            latest_mtime = folder.stat().st_mtime
        except OSError:
            continue
        for path in mp3s:
            try:
                latest_mtime = max(latest_mtime, path.stat().st_mtime)
            except OSError:
                continue
        rows.append(
            {
                "id": key,
                "folder": folder.name,
                "destination": str(folder),
                "layout": entry.get("layout") or "content",
                "title": entry.get("title") or folder.name,
                "type": entry.get("type") or "music",
                "url": entry.get("url") or key.split("#dest=", 1)[0],
                "count": len(mp3s),
                "modified": latest_mtime,
                "modified_label": datetime.fromtimestamp(latest_mtime).strftime("%d/%m/%Y %H:%M"),
            }
        )
    rows.sort(key=lambda row: row["modified"], reverse=True)
    return jsonify({"items": rows[:12]})


@app.post("/api/library/open")
def api_library_open():
    payload = request.get_json(silent=True)
    if payload is None:
        payload = {}
    if not isinstance(payload, dict):
        return jsonify({"error": "Richiesta non valida."}), 400
    entry_id = str(payload.get("id") or "")
    try:
        index = load_index()
    except RuntimeError as exc:
        return jsonify({"error": str(exc)}), 409
    entry = index.get(entry_id)

    # Compatibilità con richieste del frontend v3.3 ancora aperto in una scheda.
    if entry is None and payload.get("folder"):
        folder_name = safe_folder_name(str(payload.get("folder", "")))
        entry = next((item for item in index.values() if item.get("folder") == folder_name), None)

    if not entry:
        return jsonify({"error": "Download non trovato nella libreria."}), 404
    folder = entry_open_folder(entry)
    if not folder.exists():
        return jsonify({"error": "Cartella non trovata."}), 404
    try:
        open_folder(folder)
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500
    return jsonify({"ok": True})


@app.post("/api/clear/<job_id>")
def api_clear(job_id: str):
    with exports_lock:
        if exports.get(job_id, {}).get("status") == "running":
            return jsonify({"error": "Attendi il completamento dell'esportazione."}), 409
        return _clear_job(job_id)


def _clear_job(job_id: str):
    job = safe_job(job_id)
    if not job:
        return jsonify({"error": "Download non trovato."}), 404
    if job["status"] in RUNNING_STATUSES:
        return jsonify({"error": "Non puoi eliminare i file mentre il download è in corso."}), 409

    plan = job.get("plan") if isinstance(job.get("plan"), dict) else None
    if not plan or not job.get("manifest_tracks"):
        return jsonify({"error": "Non posso identificare in sicurezza i file del download da cancellare."}), 409

    # Never delete a whole directory or every MP3 in it: some may belong to
    # another download or have been manually added by the user.
    allowed_urls = {
        str(row.get("identity") or "").split("#pos:", 1)[0]
        for row in job["manifest_tracks"] if row.get("identity")
    }
    allowed_isrcs: dict[str, int] = {}
    for row in job["manifest_tracks"]:
        isrc = str(row.get("isrc") or "").upper()
        if isrc:
            allowed_isrcs[isrc] = allowed_isrcs.get(isrc, 0) + 1

    root: Path = plan["destination_root"]
    candidates = current_job_files(job)
    owned_files: list[Path] = []
    skipped_files: list[Path] = []
    for path in candidates:
        if not path_is_within(path, root):
            skipped_files.append(path)
            continue
        try:
            tags = read_mp3_metadata(path, plan["archive_root"])
        except (OSError, ValueError):
            skipped_files.append(path)
            continue
        url = canonical_track_url(tags.get("spotify_url"))
        isrc = str(tags.get("isrc") or "").upper()
        if (url and url in allowed_urls) or (
            not url and isrc and allowed_isrcs.get(isrc) == 1
        ):
            owned_files.append(path)
        else:
            skipped_files.append(path)

    try:
        load_index()
    except RuntimeError as exc:
        return jsonify({"error": str(exc)}), 409
    try:
        removed_count = remove_tracked_files(owned_files, root)
        skipped_files.extend(path for path in owned_files if path.exists())
        if plan.get("dedicated"):
            try:
                plan["open_folder"].rmdir()  # Only if truly empty.
            except OSError:
                pass
    except OSError as exc:
        return jsonify({"error": f"Non riesco a eliminare i file: {exc}"}), 500

    key = str(job.get("index_key") or canonical_spotify_key(str(job.get("url", ""))))
    with index_lock:
        index = _read_index_unlocked()
        if skipped_files and key in index:
            # Keep remaining entries visible rather than orphaning the files.
            entry = dict(index[key])
            remaining = []
            for path in skipped_files:
                try:
                    remaining.append(path.resolve().relative_to(root.resolve()).as_posix())
                except (OSError, ValueError):
                    continue
            entry["files"] = remaining
            index[key] = entry
        else:
            index.pop(key, None)
        _write_index_unlocked(index)

    with jobs_lock:
        jobs.pop(job_id, None)
    return jsonify({"ok": True, "removed_count": removed_count, "skipped_count": len(skipped_files)})

def open_browser_when_ready() -> None:
    for _ in range(40):
        try:
            with socket.create_connection((HOST, PORT), timeout=0.15):
                webbrowser.open(f"http://{HOST}:{PORT}")
                return
        except OSError:
            time.sleep(0.1)
    webbrowser.open(f"http://{HOST}:{PORT}")


if __name__ == "__main__":
    # Do not silently rename or retag any pre-existing MP3 at application startup.
    if SESSION_TOKEN is not None:
        from waitress import create_server

        if DESKTOP_EXPORT_TEST:
            from desktop.export_fixture import seed_fixture, verify_fixture

            original_hashes = seed_fixture(sys.modules[__name__])
        server = create_server(app, host=HOST, port=0, threads=8)
        PORT = int(server.effective_port)
        print(f"TTF_DESKTOP_PORT={PORT}", flush=True)
        if DESKTOP_SPIKE:
            # Parent owns stdin. EOF also handles a crashed desktop parent.
            def parent_lifetime():
                global desktop_export_closing
                sys.stdin.buffer.read()
                if DESKTOP_EXPORT_TEST or DESKTOP_LOCAL_EXPORT or DESKTOP_PREVIEW_CATALOG:
                    # Reject new exports atomically, then let accepted work finish.
                    with exports_lock:
                        desktop_export_closing = True
                        active_at_close = any(state["status"] == "running" for state in exports.values())
                    while True:
                        with exports_lock, jobs_lock:
                            if not any(state["status"] == "running" for state in exports.values()) and not any(job["status"] in RUNNING_STATUSES for job in jobs.values()):
                                break
                        time.sleep(0.02)
                    if DESKTOP_EXPORT_TEST:
                        try:
                            verify_fixture(sys.modules[__name__], original_hashes, active_at_close)
                        except Exception as exc:
                            print(f"Export smoke failed: {exc}", file=sys.stderr, flush=True)
                            os._exit(1)
                os._exit(0)

            threading.Thread(target=parent_lifetime, daemon=True).start()
        server.run()
    else:
        threading.Thread(target=open_browser_when_ready, daemon=True).start()
        print(f"Spotify to MP3 avviato su http://{HOST}:{PORT}")
        print("Per chiudere: CTRL+C")
        serve(app, host=HOST, port=PORT, threads=8)
