"""Deterministic local boundary regression tests; no external access."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from test_v35_helpers import app


def main():
    host = f"127.0.0.1:{app.PORT}"
    for method in ("GET", "HEAD", "OPTIONS", "POST"):
        assert app.local_request_allowed(host, f"http://{host}", "same-origin", method)
        assert app.local_request_allowed(host, None, None, method)
        for origin in ("null", "https://example.invalid", f"http://localhost:{app.PORT}"):
            assert not app.local_request_allowed(host, origin, None, method)
        for site in ("cross-site", "same-site", "invalid"):
            assert not app.local_request_allowed(host, None, site, method)
    assert app.local_request_allowed(host, None, "none", "GET")
    assert app.local_request_allowed(f"localhost:{app.PORT}")
    for bad in (None, "", host + "/", host + "?", host + "#", host + "@localhost", host + "\n", " " + host, "localhost:", "localhost:99999", "evil.invalid", "[::1]:5050"):
        assert not app.local_request_allowed(bad), bad
    with TemporaryDirectory() as temp:
        root = Path(temp)
        with patch.object(app, "BASE_DIR", root), patch.object(app, "RUNTIME_ROOT", root / ".runtime"), patch.object(app, "DOWNLOAD_ROOT", root / "downloads"):
            for name in (".git", ".git/objects", ".github", ".github/workflows", ".runtime", ".venv", "templates", "static"):
                try:
                    app.normalize_destination_root(str(root / name))
                except ValueError:
                    pass
                else:
                    raise AssertionError(name)
            assert app.normalize_destination_root(str(root / "downloads")) == root / "downloads"
    for payload in ([], [1], False, True, 0, 1, "", "bad"):
        with patch.object(app.request, "get_json", return_value=payload):
            for handler in (app.api_pick_folder, app.api_preview, app.api_start, app.api_library_open):
                assert handler()[1] == 400, (handler.__name__, payload)
    print("PASS: host and origin guards, protected Git directories, malformed JSON payloads (stubs)")


if __name__ == "__main__":
    main()
