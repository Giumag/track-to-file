"""Exercise desktop startup and migrated library with real Flask, no providers."""
import json
import os
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        legacy = root / "legacy"
        old = legacy / ".runtime/download_index.json"
        old.parent.mkdir(parents=True)
        folder = legacy / "downloads/Àlbum"
        folder.mkdir(parents=True)
        audio = folder / "song.mp3"
        audio.write_bytes(b"synthetic fixture")
        url = "https://open.spotify.com/album/TEST123"
        old.write_text(json.dumps({url: "Àlbum"}, ensure_ascii=False), encoding="utf-8")
        original = old.read_bytes()
        data = root / "state"
        env = {**os.environ, "TTF_DESKTOP_SESSION_TOKEN": secrets.token_hex(32), "TTF_DATA_ROOT": str(data), "TTF_LEGACY_ROOT": str(legacy)}
        script = """
import json
import app
client = app.app.test_client()
headers = {app.SESSION_HEADER: app.SESSION_TOKEN, 'Host': f'127.0.0.1:{app.PORT}'}
system = client.get('/api/system', headers=headers)
library = client.get('/api/library', headers=headers)
assert system.status_code == library.status_code == 200
assert not app.path_is_within(app.RUNTIME_ROOT, app.BASE_DIR)
for protected in (app.DATA_ROOT, app.RUNTIME_ROOT, app.BASE_DIR / '.runtime'):
    try:
        app.normalize_destination_root(str(protected))
    except ValueError:
        pass
    else:
        raise AssertionError('Internal destination accepted')
print(json.dumps({'system': system.json, 'library': library.json}))
"""
        def run(environment):
            result = subprocess.run([sys.executable, "-c", script], cwd=ROOT, env=environment, capture_output=True, text=True, timeout=30)
            if result.returncode:
                raise RuntimeError(result.stderr)
            return json.loads(result.stdout)

        first = run(env)
        assert Path(first["system"]["downloads"]) == data / "downloads"
        items = first["library"]["items"]
        assert len(items) == 1 and Path(items[0]["destination"]) == folder and items[0]["count"] == 1
        assert (data / ".runtime/jobs").is_dir() and (data / ".runtime/archives").is_dir()
        target = data / ".runtime/download_index.json"
        saved = target.read_bytes()
        env.pop("TTF_LEGACY_ROOT")
        second = run(env)
        assert first["library"] == second["library"] and target.read_bytes() == saved
        assert old.read_bytes() == original and audio.read_bytes() == b"synthetic fixture"
        print("PASS: real Flask desktop state initialization, library migration and restart")


if __name__ == "__main__":
    main()
