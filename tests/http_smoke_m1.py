"""Real Flask/Waitress loopback smoke. No provider, audio or external network calls."""
import http.client
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Spawn only a local test server; port zero lets the OS allocate a free port.
SERVER = '''
import sys
from pathlib import Path
from waitress import create_server
import app
root = Path(sys.argv[1])
app.DOWNLOAD_ROOT = root / 'downloads'
app.RUNTIME_ROOT = root / 'runtime'
app.INDEX_PATH = app.RUNTIME_ROOT / 'download_index.json'
app.DOWNLOAD_ROOT.mkdir()
app.RUNTIME_ROOT.mkdir()
server = create_server(app.app, host='127.0.0.1', port=0, threads=2)
app.PORT = int(server.effective_port)
print(app.PORT, flush=True)
server.run()
'''


def main():
    with tempfile.TemporaryDirectory() as temp:
        proc = subprocess.Popen([sys.executable, '-u', '-c', SERVER, temp], cwd=ROOT, stdout=subprocess.PIPE, text=True)
        try:
            # The CI job timeout is a second bound if the child fails before printing.
            import queue
            import threading
            lines = queue.Queue()
            threading.Thread(target=lambda: lines.put(proc.stdout.readline()), daemon=True).start()
            port = int(lines.get(timeout=15).strip())
            host = f'127.0.0.1:{port}'

            def status(path, method='GET', headers=None, body=None):
                conn = http.client.HTTPConnection('127.0.0.1', port, timeout=5)
                try:
                    conn.request(method, path, body=body, headers=headers or {})
                    response = conn.getresponse()
                    response.read()
                    return response.status
                finally:
                    conn.close()

            assert status('/') == 200
            assert status('/api/system') == 200
            assert status('/api/library') == 200
            assert status('/api/system', headers={'Host': 'evil.invalid'}) == 403
            assert status('/api/library', headers={'Origin': 'http://evil.invalid'}) == 403
            assert status('/api/library', headers={'Sec-Fetch-Site': 'cross-site'}) == 403
            assert status('/api/library', headers={'Sec-Fetch-Site': 'same-site'}) == 403
            assert status('/api/library', headers={'Origin': f'http://{host}', 'Sec-Fetch-Site': 'same-origin'}) == 200
            for path in ('/api/preview', '/api/start', '/api/pick-folder', '/api/library/open'):
                assert status(path, 'POST', {'Content-Type': 'application/json'}, '[]') == 400
            assert status('/api/start', 'POST', {'Origin': 'http://evil.invalid', 'Content-Type': 'application/json'}, '{}') == 403
            print('PASS: real Flask and Waitress HTTP smoke (loopback only)')
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
            proc.stdout.close()


if __name__ == '__main__':
    main()
