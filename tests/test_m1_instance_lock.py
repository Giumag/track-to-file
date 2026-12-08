"""Real process contention, independent profiles and crash recovery; no providers."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHILD = """
import sys
from pathlib import Path
from instance_lock import acquire_instance_lock, InstanceBusyError
try:
    fd = acquire_instance_lock(Path(sys.argv[1]))
except InstanceBusyError:
    print('BUSY', flush=True)
    raise SystemExit(73)
print('LOCKED', flush=True)
if sys.argv[2] == 'hold':
    sys.stdin.read()
"""


def attempt(path):
    return subprocess.run([sys.executable, '-c', CHILD, str(path), 'once'], cwd=ROOT, capture_output=True, text=True, timeout=15)


def main():
    with tempfile.TemporaryDirectory() as temp:
        runtime = Path(temp) / 'profile à' / '.runtime'
        holder = subprocess.Popen([sys.executable, '-u', '-c', CHILD, str(runtime), 'hold'], cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        try:
            import queue
            import threading

            lines = queue.Queue()
            threading.Thread(target=lambda: lines.put(holder.stdout.readline()), daemon=True).start()
            assert lines.get(timeout=15).strip() == 'LOCKED'
            lock = runtime / 'desktop.lock'
            assert lock.is_file() and lock.stat().st_size == 0
            identity = lock.stat()
            for _ in range(3):
                blocked = attempt(runtime)
                assert blocked.returncode == 73 and blocked.stdout.strip() == 'BUSY', blocked.stderr
            independent = attempt(Path(temp) / 'other' / '.runtime')
            assert independent.returncode == 0 and independent.stdout.strip() == 'LOCKED', independent.stderr
            holder.kill()
            holder.wait(timeout=15)
            resumed = attempt(runtime)
            assert resumed.returncode == 0 and resumed.stdout.strip() == 'LOCKED', resumed.stderr
            assert lock.stat().st_ino == identity.st_ino and lock.read_bytes() == b''
            assert attempt(runtime).returncode == 0
        finally:
            if holder.poll() is None:
                holder.kill()
                holder.wait(timeout=15)
            holder.stdin.close()
            holder.stdout.close()
        if os.name != 'nt':
            target = Path(temp) / 'do-not-touch'
            target.write_bytes(b'preserve')
            other = Path(temp) / 'symlink'
            other.mkdir()
            (other / 'desktop.lock').symlink_to(target)
            rejected = attempt(other)
            assert rejected.returncode != 0 and target.read_bytes() == b'preserve'
        print('PASS: OS process lock, separate profiles, abrupt exit recovery and persistent lock file')


if __name__ == '__main__':
    main()
