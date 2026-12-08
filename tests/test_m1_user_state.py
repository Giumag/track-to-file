"""Offline path selection and loss-averse migration tests using synthetic fixtures."""
import hashlib
import json
import tempfile
from pathlib import Path

from test_v35_helpers import app
from user_state import desktop_data_root, import_legacy_index


def expect_error(fn, error):
    try:
        fn()
    except error:
        return
    raise AssertionError(f"Expected {error.__name__}")


def main():
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        base, home = root / "install", root / "home"
        base.mkdir()
        home.mkdir()
        assert desktop_data_root(base, home=home, platform="win32", environ={}) == home / "AppData/Local/Track to File"
        assert desktop_data_root(base, home=home, platform="darwin", environ={}) == home / "Library/Application Support/Track to File"
        assert desktop_data_root(base, home=home, platform="linux", environ={"XDG_DATA_HOME": "relative"}) == home / ".local/share/track-to-file"
        data = desktop_data_root(base, home=home, platform="linux", environ={"XDG_DATA_HOME": str(root / "xdg")})
        assert data == root / "xdg/track-to-file"
        for bad in ("", "relative", str(base), str(base / "state"), str(root)):
            expect_error(lambda: desktop_data_root(base, home=home, platform="linux", environ={"TTF_DATA_ROOT": bad}), ValueError)
        assert desktop_data_root(base, home=home, platform="linux", environ={"TTF_DATA_ROOT": str(data)}) == data
        old = base / ".runtime/download_index.json"
        old.parent.mkdir()
        audio = base / "downloads/Àlbum/song.mp3"
        audio.parent.mkdir(parents=True)
        audio.write_bytes(b"synthetic fixture, not real music")
        url = "https://open.spotify.com/album/TEST123"
        custom = root / "other music"
        custom_key = url + "#dest=custom"
        raw = {url: "Àlbum", custom_key: {"folder": "other music", "destination_root": str(custom), "layout": "flat", "files": ["x.mp3"], "extra": 42}}
        old.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
        original = old.read_bytes()
        audio_hash = hashlib.sha256(audio.read_bytes()).digest()
        target = data / ".runtime/download_index.json"
        downloads = data / "downloads"
        import_legacy_index(base, target, downloads)
        app.DOWNLOAD_ROOT = downloads
        app.RUNTIME_ROOT = target.parent
        app.INDEX_PATH = target
        result = app.load_index()
        old_key = app.destination_profile_key(url, audio.parent.parent, "content")
        assert old_key != url and app.destination_profile_key(url, downloads, "content") == url
        assert app.entry_open_folder(result[old_key]) == audio.parent
        assert result[custom_key] == raw[custom_key]
        assert old.read_bytes() == original and hashlib.sha256(audio.read_bytes()).digest() == audio_hash
        saved = target.read_bytes()
        expect_error(lambda: import_legacy_index(base, target, downloads), FileExistsError)
        assert target.read_bytes() == saved
        broken = data / "broken.json"
        for malformed in ("not json", "[]", '{"x": 42}', '{"x": {"folder": "a", "destination_root": "relative"}}'):
            old.write_text(malformed, encoding="utf-8")
            expect_error(lambda: import_legacy_index(base, broken, downloads), ValueError)
            assert not broken.exists() and old.read_text(encoding="utf-8") == malformed
        old.write_text(json.dumps({url: "Àlbum", old_key: {"folder": "Àlbum"}}), encoding="utf-8")
        expect_error(lambda: import_legacy_index(base, broken, downloads), ValueError)
        assert not broken.exists() and not list(data.glob(".index-import-*"))
        print("PASS: per-user path selection, legacy profile migration, non-overwrite and source preservation")


if __name__ == "__main__":
    main()
