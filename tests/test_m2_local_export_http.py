"""Real Flask/Waitress, separate parent capability, persistent local output."""
import hashlib
import http.client
import json
import os
import queue
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from mutagen import File

ROOT = Path(__file__).resolve().parents[1]


def main():
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        state, output = root / 'state', root / 'output'
        output.mkdir()
        source = root / 'local.mp3'
        subprocess.run([shutil.which('ffmpeg'), '-hide_banner', '-loglevel', 'error', '-f', 'lavfi', '-i', 'sine=frequency=440:duration=2', '-metadata', 'title=Local', str(source)], check=True)
        original = hashlib.sha256(source.read_bytes()).hexdigest()
        session, capability = secrets.token_hex(32), secrets.token_hex(32)
        env = {**os.environ, 'TTF_DESKTOP_SESSION_TOKEN': session, 'TTF_LOCAL_EXPORT_TOKEN': capability,
               'TTF_DESKTOP_SPIKE': 'local-export', 'TTF_DATA_ROOT': str(state)}
        env.pop('TTF_LEGACY_ROOT', None)
        proc = subprocess.Popen([sys.executable, '-u', 'app.py'], cwd=ROOT, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        try:
            lines = queue.Queue()
            threading.Thread(target=lambda: lines.put(proc.stdout.readline()), daemon=True).start()
            line = lines.get(timeout=15).strip()
            assert line.startswith('TTF_DESKTOP_PORT='), line
            port = int(line.split('=', 1)[1])
            auth = {'X-Track-To-File-Session': session, 'Content-Type': 'application/json'}
            parent = {**auth, 'X-Track-To-File-Local-Export': capability}

            def call(path, headers, payload=None):
                conn = http.client.HTTPConnection('127.0.0.1', port, timeout=5)
                try:
                    conn.request('GET' if payload is None else 'POST', path, headers=headers,
                                 body=None if payload is None else json.dumps(payload))
                    response = conn.getresponse()
                    return response.status, json.loads(response.read())
                finally:
                    conn.close()

            path = '/api/local-export'
            payload = dict(files=[str(source)], destination=str(output), format='wav')
            for headers in ({}, auth, {**auth, 'X-Track-To-File-Local-Export': session}):
                assert call(path, headers, payload)[0] == 403
                assert call(path + '/cancel', headers, {})[0] == 403
            assert call('/api/start', parent, {})[0] == 403
            assert call(path + '/cancel', parent, {})[0] == 409
            assert call(path, parent, {**payload, 'destination': str(state)})[0] == 400
            assert call(path, parent, payload)[0] == 200
            deadline = time.monotonic() + 15
            while True:
                code, result = call(path, parent)
                assert code == 200
                if result['status'] != 'running':
                    break
                assert time.monotonic() < deadline
                time.sleep(0.05)
            assert result['status'] == 'done' and result['completed'] == 1, result
            for invalid in ({**payload, 'format': 'mp3', 'bitrate': '999k'}, {**payload, 'bitrate': '320k'}):
                assert call(path, parent, invalid)[0] == 400
            for bitrate in ('auto', '192k'):
                assert call(path, parent, {**payload, 'format': 'mp3', 'bitrate': bitrate})[0] == 200
                deadline = time.monotonic() + 15
                while True:
                    code, result = call(path, parent)
                    assert code == 200
                    if result['status'] != 'running':
                        break
                    assert time.monotonic() < deadline
                    time.sleep(.05)
                assert result['status'] == 'done' and result['completed'] == 1 and result['bitrate'] == bitrate, result
                target = Path(result['folder']) / source.name
                assert File(target).tags['TIT2'].text[0] == 'Local'
                if bitrate == 'auto':
                    assert hashlib.sha256(target.read_bytes()).hexdigest() == original
                else:
                    assert abs(File(target).info.bitrate - 192000) <= 1000
            proc.stdin.close()
            assert proc.wait(timeout=10) == 0
            shutil.rmtree(state)
            exported = list(output.glob('*/*.wav'))
            assert len(exported) == 1 and File(exported[0]).tags['TIT2'].text[0] == 'Local'
            assert hashlib.sha256(source.read_bytes()).hexdigest() == original
            print('PASS: parent-only local export through real HTTP, acquisition blocked, output retained after profile cleanup')
        finally:
            if proc.poll() is None:
                if not proc.stdin.closed:
                    proc.stdin.close()
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)
            proc.stdout.close()


if __name__ == '__main__':
    main()
