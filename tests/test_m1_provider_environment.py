"""Exercise private provider paths in a real subprocess, without provider traffic."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from provider_environment import prepare_provider_environment, expand_host_path, expand_host_user


def main():
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        host = root / "host à"
        host.mkdir()
        old = host / ".spotdl" / "config.json"
        old.parent.mkdir()
        old.write_bytes(b'{"load_config": true}')
        source = {**os.environ, "HOME": str(host), "USERPROFILE": str(host), "MUSIC_DIR": str(host / "Music"), "SPOTIPY_CLIENT_SECRET": "fixture", "NETRC": str(host / ".netrc"), "TTF_DESKTOP_SESSION_TOKEN": "fixture"}
        work, env = prepare_provider_environment(root / "state/.runtime", source)
        assert source["HOME"] == str(host) and source["SPOTIPY_CLIENT_SECRET"] == "fixture"
        for name in ("SPOTIPY_CLIENT_SECRET", "NETRC", "TTF_DESKTOP_SESSION_TOKEN"):
            assert name not in env
        for name in ("HOME", "USERPROFILE", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "DENO_DIR", "TMPDIR", "TMP", "TEMP"):
            assert Path(env[name]).is_dir() and Path(env[name]).is_relative_to(root / "state/.runtime/provider")
        script = "import json, tempfile; from pathlib import Path; print(json.dumps([str(Path.home()), str(Path.cwd()), tempfile.gettempdir()]))"
        observed = json.loads(subprocess.check_output([sys.executable, "-c", script], cwd=work, env=env, text=True))
        assert [Path(value) for value in observed] == [Path(env["HOME"]), work, Path(env["TMPDIR"])]
        assert expand_host_path("~/Music", host, source) == str(host) + "/Music"
        assert expand_host_path("$MUSIC_DIR", host, source) == str(host / "Music")
        assert expand_host_path("${MUSIC_DIR}", host, source) == str(host / "Music")
        assert expand_host_user("~/Music", host, source) == str(host) + "/Music"
        if os.name == "nt":
            assert expand_host_path("%MUSIC_DIR%", host, source) == str(host / "Music")
        assert old.read_bytes() == b'{"load_config": true}'
        if os.name != "nt":
            redirected = root / "redirected" / "provider"
            redirected.parent.mkdir()
            redirected.symlink_to(host, target_is_directory=True)
            try:
                prepare_provider_environment(redirected.parent, source)
            except OSError:
                pass
            else:
                raise AssertionError("Redirected provider directory accepted")
        print("PASS: provider environment, real child home/cwd/temp, host paths and source preservation")


if __name__ == "__main__":
    main()
