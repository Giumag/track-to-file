"""Per-user desktop paths and conservative, opt-in legacy index import."""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path


def desktop_data_root(base: Path, *, home: Path, platform: str, environ) -> Path:
    override = environ.get("TTF_DATA_ROOT")
    if override is not None:
        root = Path(override)
        if not root.is_absolute():
            raise ValueError("TTF_DATA_ROOT must be an absolute path.")
    elif platform == "win32":
        local = Path(environ.get("LOCALAPPDATA") or "")
        root = (local if local.is_absolute() else home / "AppData" / "Local") / "Track to File"
    elif platform == "darwin":
        root = home / "Library" / "Application Support" / "Track to File"
    else:
        xdg = Path(environ.get("XDG_DATA_HOME") or "")
        root = (xdg if xdg.is_absolute() else home / ".local" / "share") / "track-to-file"
    root, base = root.resolve(), base.resolve()
    if root == base or base in root.parents or root in base.parents:
        raise ValueError("Desktop data and installation paths must not overlap.")
    return root


def import_legacy_index(legacy_base: Path, target: Path, new_downloads: Path) -> None:
    """Publish a complete new index without replacing any existing target.

    Call only before starting the desktop server, with legacy app stopped.
    No audio, source index, or existing desktop index is modified.
    """
    if not legacy_base.is_absolute():
        raise ValueError("Legacy installation path must be absolute.")
    legacy_base = legacy_base.resolve()
    source = legacy_base / ".runtime" / "download_index.json"
    if target.exists() or target.is_symlink():
        raise FileExistsError("Desktop index already exists; automatic merge is not supported.")
    if not source.is_file():
        raise FileNotFoundError("Legacy download index not found.")
    raw = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Legacy index must be an object.")
    migrated = {}
    for key, value in raw.items():
        if isinstance(value, str):
            entry = {"folder": value}
        elif isinstance(value, dict) and (isinstance(value.get("folder"), str) or isinstance(value.get("destination_root"), str)):
            entry = dict(value)
        else:
            raise ValueError("Unsupported legacy index entry; source preserved.")
        path = Path(entry.get("destination_root") or legacy_base / "downloads")
        if not path.is_absolute():
            raise ValueError("Relative legacy destination; manual reconciliation required.")
        path = path.resolve()
        entry["destination_root"] = str(path)
        layout = entry.get("layout", "content")
        if layout not in {"content", "flat", "album", "artist", "artist_album", "content_artist_album"}:
            raise ValueError("Unsupported legacy layout; source preserved.")
        # The old default used an unsuffixed canonical URL. Re-key only this
        # profile when it no longer points at the new default download root.
        if "#dest=" not in key and (path != new_downloads.resolve() or layout != "content"):
            identity = f"{path}\0{layout}".encode("utf-8", errors="surrogatepass")
            key = f"{key}#dest={hashlib.sha256(identity).hexdigest()[:16]}"
        if key in migrated:
            raise ValueError("Legacy profile collision; manual reconciliation required.")
        migrated[key] = entry
    target.parent.mkdir(parents=True, exist_ok=True)
    # A same-directory hard link publishes a fully written file, atomically
    # refusing an existing destination even if it appeared during import.
    # Unsupported filesystems fail closed rather than falling back to replace.
    fd, name = tempfile.mkstemp(prefix=".index-import-", dir=target.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(migrated, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.link(name, target)
    finally:
        os.unlink(name)
