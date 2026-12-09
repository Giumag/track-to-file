"""Exercise the actual desktop-mode server, using only loopback and no provider."""
import http.client
import os
import queue
import secrets
import subprocess
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HEADER = "X-Track-To-File-Session"
ENV = "TTF_DESKTOP_SESSION_TOKEN"


def main():
    token = secrets.token_hex(32)
    env = {**os.environ, ENV: token}
    # Invalid configuration must fail instead of silently enabling legacy mode.
    bad = subprocess.run([sys.executable, "-c", "import app"], cwd=ROOT, env={**env, ENV: ""}, capture_output=True, timeout=15)
    assert bad.returncode != 0 and b"Invalid desktop session configuration." in bad.stderr
    proc = subprocess.Popen([sys.executable, "-u", "app.py"], cwd=ROOT, env=env, stdout=subprocess.PIPE, text=True)
    try:
        lines = queue.Queue()
        threading.Thread(target=lambda: lines.put(proc.stdout.readline()), daemon=True).start()
        line = lines.get(timeout=15).strip()
        assert line.startswith("TTF_DESKTOP_PORT="), "No desktop readiness signal"
        port = int(line.split("=", 1)[1])
        host = f"127.0.0.1:{port}"

        def status(path, headers=None, method="GET", body=None):
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            try:
                conn.request(method, path, body=body, headers=headers or {})
                response = conn.getresponse()
                response.read()
                return response.status
            finally:
                conn.close()

        auth = {HEADER: token}
        for path in ("/", "/static/app.js", "/api/system", "/api/library", "/download/missing", "/file/missing/a.mp3"):
            assert status(path) == 403, path
            assert status(path, {HEADER: "0" * 64}) == 403, path
        assert status("/", auth) == 200
        assert status("/static/app.js", auth) == 200
        assert status("/api/system", auth) == 200
        assert status("/download/missing", auth) == 404
        assert status("/api/system", {**auth, "Host": "evil.invalid"}) == 403
        assert status("/api/system", {**auth, "Origin": "http://evil.invalid"}) == 403
        assert status("/api/system", {**auth, "Origin": f"http://{host}", "Sec-Fetch-Site": "same-origin"}) == 200
        assert status("/api/start", {"Content-Type": "application/json"}, "POST", "[]") == 403
        assert status("/api/start", {**auth, "Content-Type": "application/json"}, "POST", "[]") == 400
        for route in ("/api/preview", "/api/start"):
            for url in ("https://open.spotify.com/track/FIXTURE123", "https://spotify.link/fixture"):
                body = '{"url":"' + url + '"}'
                assert status(route, {**auth, "Content-Type": "application/json"}, "POST", body) == 403
        assert status("/api/library", auth) == 200
        print("PASS: real desktop-mode HTTP authentication, ephemeral port and existing origin guards")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
        proc.stdout.close()


if __name__ == "__main__":
    main()
