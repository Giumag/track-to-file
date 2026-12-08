"""Check actual desktop app startup and subprocess isolation using synthetic input."""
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
        host = root / "home à"
        host.mkdir()
        music = host / "Music"
        music.mkdir()
        data = root / "state"
        marker = root / "observed.json"
        env = {**os.environ, "HOME": str(host), "USERPROFILE": str(host), "TTF_DATA_ROOT": str(data), "TTF_DESKTOP_SESSION_TOKEN": secrets.token_hex(32), "MUSIC_DIR": str(music), "SPOTIPY_CLIENT_SECRET": "fixture"}
        env.pop("TTF_LEGACY_ROOT", None)
        script = '''
import json, os, sys, tempfile
from pathlib import Path
from unittest.mock import patch
import app
from flask import Flask
assert isinstance(app.app, Flask)
marker = Path(sys.argv[1])
assert Path.home() == app.RUNTIME_ROOT / 'provider/home'
assert Path(tempfile.gettempdir()) == app.RUNTIME_ROOT / 'provider/tmp'
assert app.normalize_destination_root('~/Music') == app.HOST_HOME / 'Music'
assert app.normalize_destination_root('$MUSIC_DIR') == app.HOST_HOME / 'Music'
assert 'SPOTIPY_CLIENT_SECRET' not in os.environ
assert 'TTF_DESKTOP_SESSION_TOKEN' not in os.environ
child = "import json, os, sys, tempfile; from pathlib import Path; Path(sys.argv[1]).write_text(json.dumps([str(Path.home()), str(Path.cwd()), tempfile.gettempdir(), 'TTF_DESKTOP_SESSION_TOKEN' in os.environ, 'SPOTIPY_CLIENT_SECRET' in os.environ]))"
assert app.run_process('fixture', [sys.executable, '-c', child, str(marker)]) == 0
if os.name != 'nt':
    with patch.object(app.subprocess, 'Popen') as launch:
        app.open_folder(app.HOST_HOME / 'Music')
        assert launch.call_args.kwargs['env']['HOME'] == str(app.HOST_HOME)
        assert 'TTF_DESKTOP_SESSION_TOKEN' not in launch.call_args.kwargs['env']
client = app.app.test_client()
assert client.get('/api/system', headers={app.SESSION_HEADER: app.SESSION_TOKEN, 'Host': f'127.0.0.1:{app.PORT}'}).status_code == 200
'''
        result = subprocess.run([sys.executable, '-c', script, str(marker)], cwd=ROOT, env=env, capture_output=True, text=True, timeout=30)
        if result.returncode:
            raise RuntimeError(result.stderr)
        observed = json.loads(marker.read_text())
        provider = data / '.runtime/provider'
        assert [Path(value) for value in observed[:3]] == [provider / 'home', provider / 'work', provider / 'tmp']
        assert observed[3:] == [False, False]
        assert list(host.iterdir()) == [music]
        print('PASS: real Flask desktop worker provider environment, child cwd and native host path expansion')


if __name__ == '__main__':
    main()
