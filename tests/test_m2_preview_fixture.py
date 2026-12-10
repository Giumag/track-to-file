"""Offline catalog and authenticated HTTP regression; no provider runtime."""
import http.client
import json
import os
import queue
import secrets
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from desktop.preview_fixture import SHORT, TITLES, fixture_preview
from spotify_links import SpotifyLinkError


def test_catalog():
    with patch('spotify_links.build_opener', side_effect=AssertionError('Network forbidden')):
        for (kind, identifier), title in TITLES.items():
            canonical = f'https://open.spotify.com/{kind}/{identifier}'
            expected = dict(title=title, type=kind, thumbnail='', source='fixture', canonical_url=canonical)
            assert fixture_preview(canonical) == expected
            assert fixture_preview(f'https://open.spotify.com/intl-it/embed/{kind}/{identifier}?si=demo') == expected
        assert fixture_preview(SHORT) == fixture_preview('https://open.spotify.com/track/TTFTrack001')
        for url in ('https://open.spotify.com/track/unknown', 'https://spotify.link/unknown',
                    'https://open.spotify.com.evil.invalid/track/TTFTrack001',
                    'https://open.spotify.com:444/track/TTFTrack001', 'https://open.spotify.com/episode/TTFTrack001',
                    'https://open.spotify.com/album/TTFTrack001', 'https://open.spotify.com/track/TTFTrack001/extra'):
            try:
                fixture_preview(url)
            except SpotifyLinkError:
                pass
            else:
                raise AssertionError(f'Unexpected fixture: {url}')
    print('PASS: offline catalog, four types, locale/embed, strict short redirect and rejected unknown/invalid links; no network')


def test_http():
    token = secrets.token_hex(32)
    with tempfile.TemporaryDirectory() as profile:
        env = {**os.environ, 'TTF_DESKTOP_SESSION_TOKEN': token, 'TTF_DESKTOP_SPIKE': 'preview-fixture', 'TTF_DATA_ROOT': profile, 'TTF_UI_LANGUAGE': 'en'}
        env.pop('TTF_LEGACY_ROOT', None)
        proc = subprocess.Popen([sys.executable, '-u', 'app.py'], cwd=ROOT, env=env,
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        try:
            lines = queue.Queue()
            threading.Thread(target=lambda: lines.put(proc.stdout.readline()), daemon=True).start()
            line = lines.get(timeout=15).strip()
            assert line.startswith('TTF_DESKTOP_PORT='), line
            port = int(line.split('=', 1)[1])
            auth = {'X-Track-To-File-Session': token}

            def call(path, payload=None, headers=None, method='POST'):
                conn = http.client.HTTPConnection('127.0.0.1', port, timeout=5)
                try:
                    conn.request(method, path, body=json.dumps(payload) if payload is not None else None,
                                 headers={'Content-Type': 'application/json', **(headers or {})})
                    response = conn.getresponse()
                    return response.status, response.read()
                finally:
                    conn.close()

            assert call('/', headers=auth, method='GET')[0] == 200
            page = call('/', headers=auth, method='GET')[1]
            assert b'data-preview-fixture="true"' in page and b'Offline demo' in page
            assert b'<html lang="en">' in page and b'Demo offline:' not in page
            for headers in ({}, {'X-Track-To-File-Session': '0' * 64}, {**auth, 'Origin': 'http://evil.invalid'},
                            {**auth, 'Host': 'evil.invalid'}, {**auth, 'Sec-Fetch-Site': 'cross-site'}):
                assert call('/api/preview', {'url': SHORT}, headers)[0] == 403
            for path in ('/api/start', '/api/pick-folder', '/api/local-export', '/api/local-export/cancel', '/api/clear', '/api/export/deca0de00001'):
                assert call(path, {}, auth)[0] == 403, path
            assert call('/api/preview', headers=auth, method='GET')[0] == 403
            for (kind, identifier), title in TITLES.items():
                url = f'spotify:{kind}:{identifier}'
                for refresh in (False, False, True):
                    status, raw = call('/api/preview', {'url': url, 'refresh': refresh}, auth)
                    assert status == 200, raw
                    assert json.loads(raw) == fixture_preview(f'https://open.spotify.com/{kind}/{identifier}')
            assert call('/api/preview', {'url': SHORT}, auth)[0] == 200
            assert call('/api/preview', {'url': 'https://open.spotify.com/track/unknown'}, auth)[0] == 404
            assert call('/api/preview', {'url': 'https://spotify.link/unknown'}, auth)[0] == 404
            assert call('/api/preview', {'url': 'https://evil.invalid/track/A'}, auth)[0] == 400
            assert call('/api/preview', [], auth)[0] == 400
            print('PASS: real loopback preview authorization, supported inputs, refresh, malformed/unknown inputs and mutation denial')
        finally:
            proc.stdin.close()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
            proc.stdout.close()
        assert proc.returncode == 0, proc.returncode


if __name__ == '__main__':
    test_catalog()
    if '--unit-only' not in sys.argv:
        test_http()
