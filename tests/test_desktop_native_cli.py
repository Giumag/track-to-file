"""Native spotDL command contract without dependencies or external access."""
import io
import json
import runpy
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app
from spotdl_catalog import SpotifyCatalogError

url = "https://open.spotify.com/track/FixtureA"
credential = ("fixture-client", "fixture-secret", "fixture-token")
args = ["download", url, "--format", "mp3", "--bitrate", "192k"]
observed = []

def native_entry(module, *, run_name):
    observed.append((module, run_name, list(sys.argv)))

with patch.object(sys, "argv", ["-c", *args]), \
     patch.object(sys, "stdin", io.StringIO(json.dumps(credential) + "\n")), \
     patch.object(runpy, "run_module", side_effect=native_entry):
    exec(app.OFFICIAL_CLI_BOOTSTRAP, {})
assert observed == [("spotdl", "__main__", ["spotdl", *args,
    "--use-official-api", "--no-cache", "--client-id", credential[0],
    "--client-secret", credential[1], "--auth-token", credential[2]])]
print("PASS: native spotDL module receives unchanged CLI arguments and authorized in-memory settings")

for error in (SpotifyCatalogError(403), SpotifyCatalogError(), ValueError("unconfirmed track"), OSError("network unavailable")):
    job = {"status": "queued", "cancel_requested": False, "logs": []}
    with patch.multiple(app, DESKTOP_PREVIEW_CATALOG=True, SPOTDL_OFFICIAL=True,
                        _spotdl_credentials=credential, jobs={"fixture": job}), \
         patch.object(app, "fetch_spotify_preview", side_effect=error), \
         patch.object(app, "run_process") as cli, \
         patch.object(app, "resolve_candidate_map") as search, \
         patch.object(app, "normalize_destination_root") as destination:
        app.run_spotdl("fixture", url, {})
        assert job["status"] == "error", job
        cli.assert_not_called()
        search.assert_not_called()
        destination.assert_not_called()
        assert all(credential[1] not in line for line in job["logs"])
        if isinstance(error, SpotifyCatalogError) and error.upstream_status == 403:
            assert any("HTTP 403" in line for line in job["logs"])
print("PASS: unconfirmed or unavailable official catalog stops before CLI, audio search or destination changes")
