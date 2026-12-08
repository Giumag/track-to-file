"""Real app startup must lock before importing or writing application state."""
import os
import queue
import secrets
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        data = root / 'state'
        env = {**os.environ, 'TTF_DESKTOP_SESSION_TOKEN': secrets.token_hex(32), 'TTF_DATA_ROOT': str(data)}
        env.pop('TTF_LEGACY_ROOT', None)
        worker = subprocess.Popen([sys.executable, '-u', 'app.py'], cwd=ROOT, env=env, stdout=subprocess.PIPE, text=True)
        try:
            lines = queue.Queue()
            threading.Thread(target=lambda: lines.put(worker.stdout.readline()), daemon=True).start()
            assert lines.get(timeout=15).startswith('TTF_DESKTOP_PORT=')
            index = data / '.runtime/download_index.json'
            index.write_bytes(b'{}')
            blocked_env = {**env, 'TTF_LEGACY_ROOT': str(root / 'missing-legacy')}
            blocked = subprocess.run([sys.executable, '-c', 'import app'], cwd=ROOT, env=blocked_env, capture_output=True, text=True, timeout=15)
            assert blocked.returncode != 0 and 'Another desktop worker is using this data directory.' in blocked.stderr, blocked.stderr
            assert index.read_bytes() == b'{}'
        finally:
            worker.kill()
            worker.wait(timeout=15)
            worker.stdout.close()
        restarted = subprocess.run([sys.executable, '-c', 'import app; print("RESTARTED")'], cwd=ROOT, env=env, capture_output=True, text=True, timeout=15)
        assert restarted.returncode == 0 and restarted.stdout.strip() == 'RESTARTED', restarted.stderr
        assert index.read_bytes() == b'{}'
        print('PASS: real desktop worker rejects concurrent startup before migration and restarts after kill')


if __name__ == '__main__':
    main()
