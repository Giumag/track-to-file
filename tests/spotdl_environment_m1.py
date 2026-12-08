"""Actual candidate config/cache helpers inside the authenticated desktop worker."""
import os
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = r"""
import os, sys
from pathlib import Path
from importlib.metadata import version

def deny_network(event, args):
    if event in {"socket.connect", "socket.getaddrinfo", "socket.gethostbyname",
                 "socket.gethostbyaddr", "socket.sendto"}:
        raise RuntimeError("External network is not allowed in this test: " + event)

sys.addaudithook(deny_network)
import app
assert version("spotdl") == "4.6.0"
from spotdl.utils import config
root = app.RUNTIME_ROOT / "provider"
home = root / "home"
assert Path.home() == home
assert app.PROVIDER_WORK == root / "work"
for path in (config.get_spotdl_path(), config.get_config_file(), config.get_cache_path(),
             config.get_spotify_cache_path(), config.get_temp_path(), config.get_errors_path(),
             Path(config.SPOTIFY_OPTIONS["cache_path"])):
    assert path.resolve().is_relative_to(home), path
assert not config.get_config_file().exists()
assert not any(k.upper().startswith("SPOTIPY_") for k in os.environ)
assert "NETRC" not in os.environ and "TTF_DESKTOP_SESSION_TOKEN" not in os.environ
print("PASS: actual candidate config/cache/temp/error paths inside desktop profile")
"""

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp).resolve()
    host = root / "host"
    host.mkdir()
    for old in (host / ".spotdl", host / ".config" / "spotdl"):
        old.mkdir(parents=True)
        (old / "config.json").write_text('{"load_config":true}', encoding="utf-8")
    env = {**os.environ, "HOME": str(host), "USERPROFILE": str(host),
           "TTF_DATA_ROOT": str(root / "state"), "TTF_DESKTOP_SESSION_TOKEN": secrets.token_hex(32),
           "SPOTIPY_CLIENT_SECRET": "fixture", "NETRC": str(host / ".netrc")}
    env.pop("TTF_LEGACY_ROOT", None)
    subprocess.run([sys.executable, "-c", SCRIPT], cwd=ROOT, env=env, check=True, timeout=60)
    for old in (host / ".spotdl", host / ".config" / "spotdl"):
        assert (old / "config.json").read_text(encoding="utf-8") == '{"load_config":true}'
        assert len(list(old.iterdir())) == 1
