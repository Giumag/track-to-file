"""Actual read-only worker exits when its pipe-owning parent is killed."""
import http.client
import os
import queue
import secrets
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from instance_lock import InstanceBusyError, acquire_instance_lock

PARENT = """
import subprocess, sys
worker = subprocess.Popen([sys.executable, '-u', 'app.py'], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True)
print(worker.stdout.readline().strip(), flush=True)
worker.wait()
"""


def main():
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        data = root / 'state'
        sentinel = root / 'keep.txt'
        sentinel.write_bytes(b'preserve')
        token = secrets.token_hex(32)
        env = {**os.environ, 'TTF_DESKTOP_SESSION_TOKEN': token,
               'TTF_DESKTOP_SPIKE': '1', 'TTF_DATA_ROOT': str(data)}
        env.pop('TTF_LEGACY_ROOT', None)
        parent = subprocess.Popen([sys.executable, '-u', '-c', PARENT], cwd=ROOT,
                                  env=env, stdout=subprocess.PIPE, text=True)
        try:
            lines = queue.Queue()
            threading.Thread(target=lambda: lines.put(parent.stdout.readline()), daemon=True).start()
            line = lines.get(timeout=15).strip()
            assert line.startswith('TTF_DESKTOP_PORT='), line
            port = int(line.split('=', 1)[1])

            def status():
                conn = http.client.HTTPConnection('127.0.0.1', port, timeout=1)
                try:
                    conn.request('GET', '/api/system', headers={'X-Track-To-File-Session': token})
                    response = conn.getresponse()
                    response.read()
                    return response.status
                finally:
                    conn.close()

            assert status() == 200
            try:
                fd = acquire_instance_lock(data / '.runtime')
            except InstanceBusyError:
                pass
            else:
                os.close(fd)
                raise AssertionError('Worker lock not held before parent crash')
            parent.kill()
            parent.wait(timeout=5)
            # EOF should terminate the actual worker, not merely disconnect the UI.
            deadline = time.monotonic() + 10
            while True:
                try:
                    fd = acquire_instance_lock(data / '.runtime')
                except InstanceBusyError:
                    pass
                else:
                    os.close(fd)
                    try:
                        status()
                    except (OSError, http.client.HTTPException):
                        break
                if time.monotonic() >= deadline:
                    raise AssertionError('Worker lock or HTTP endpoint survived parent crash')
                time.sleep(0.05)
            assert sentinel.read_bytes() == b'preserve'
            print('PASS: actual worker EOF on parent crash, port closed, profile lock released')
        finally:
            if parent.poll() is None:
                parent.kill()
                parent.wait(timeout=5)
            parent.stdout.close()


if __name__ == '__main__':
    main()
