"""Prove the desktop source gate stops before network, filesystem or job work."""
import os
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = """
from unittest.mock import patch
import app
client = app.app.test_client()
headers = {app.SESSION_HEADER: app.SESSION_TOKEN, 'Host': f'127.0.0.1:{app.PORT}'}
with patch.object(app, 'fetch_spotify_preview') as preview, \\
     patch.object(app, 'resolve_spotify_url') as resolve, \\
     patch.object(app, 'normalize_destination_root') as destination, \\
     patch.object(app, 'run_spotdl') as provider:
    for route in ('/api/preview', '/api/start'):
        for url in ('https://open.spotify.com/track/FIXTURE123', 'https://spotify.link/fixture'):
            for extra in ({}, {'authorized': True, 'consent': True}):
                response = client.post(route, json={'url': url, **extra}, headers=headers)
                assert response.status_code == 403 and 'autorizzazione' in response.json['error']
        assert client.post(route, json={'url': 'invalid'}, headers=headers).status_code == 400
    for function in (preview, resolve, destination, provider):
        function.assert_not_called()
    assert not app.jobs
"""

with tempfile.TemporaryDirectory() as temp:
    env = {**os.environ, "TTF_DATA_ROOT": str(Path(temp).resolve() / "state"),
           "TTF_DESKTOP_SESSION_TOKEN": secrets.token_hex(32)}
    env.pop("TTF_LEGACY_ROOT", None)
    subprocess.run([sys.executable, "-c", SCRIPT], cwd=ROOT, env=env, check=True, timeout=30)
print("PASS: desktop source authorization defaults to deny before network or job creation")
