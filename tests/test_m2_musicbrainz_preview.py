"""Deterministic catalog contract and authenticated route tests (no live service)."""
import io
import json
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import musicbrainz_preview as mb
from musicbrainz_preview import CatalogError
from spotify_links import SpotifyLinkError

ID = "12345678-1234-1234-1234-123456789abc"
URL = "https://open.spotify.com/track/ABC123"


def response(kind="recording", url=URL):
    return {"resource": url, "relations": [{"target-type": kind, kind: {
        "id": ID, "name" if kind == "artist" else "title": "Authorized catalog example"}}]}


def run(value, payload):
    raw = json.dumps(payload).encode()
    with patch.object(mb, "_next_request", 0), patch.object(mb, "build_opener") as builder:
        opener = builder.return_value
        opener.open.return_value = io.BytesIO(raw)
        result = mb.catalog_preview(value)
        req = opener.open.call_args.args[0]
        assert req.full_url.startswith("https://musicbrainz.org/ws/2/url?")
        query = parse_qs(urlsplit(req.full_url).query)
        assert query["resource"] == [payload["resource"]]
        assert req.get_header("User-agent").startswith("Track-to-File/")
        assert opener.open.call_args.kwargs["timeout"] == 10
        return result


def main():
    for kind, entity in mb.TARGETS.items():
        url = f"https://open.spotify.com/{kind}/ABC123"
        result = run(url.replace(".com/", ".com/intl-it/embed/") + "?si=secret", response(entity, url))
        assert result == {"title": "Authorized catalog example", "type": kind, "thumbnail": "", "source": "musicbrainz",
                          "canonical_url": url, "catalog_url": f"https://musicbrainz.org/{entity}/{ID}"}
    with patch.object(mb, "build_opener", side_effect=AssertionError("Unexpected network")):
        for url in ("https://spotify.link/abc", "https://evil.invalid/track/A", "https://open.spotify.com/playlist/A"):
            try:
                mb.catalog_preview(url)
            except (CatalogError, SpotifyLinkError):
                pass
            else:
                raise AssertionError(url)
    ambiguous = response()
    ambiguous["relations"].append({"target-type": "recording", "recording": {"id": "22345678-1234-1234-1234-123456789abc", "title": "Other"}})
    for payload in ({}, response(url=URL + "X"), ambiguous, {"resource": URL, "relations": []}):
        try:
            run(URL, payload)
        except CatalogError:
            pass
        else:
            raise AssertionError(payload)
    with patch.object(mb, "_next_request", 0), patch.object(mb, "build_opener") as builder:
        builder.return_value.open.return_value = io.BytesIO(json.dumps(response()).encode())
        mb.catalog_preview(URL)
        try:
            mb.catalog_preview(URL)
        except CatalogError:
            pass
        else:
            raise AssertionError("Rate limit not enforced")
        assert builder.return_value.open.call_count == 1
    assert mb.NoRedirect().redirect_request(None, None, 302, None, {}, "https://evil.invalid") is None
    print("PASS: exact relation, three types, canonicalization, no query leakage, no redirect, ambiguity and rate limit")


def test_route():
    import app
    token = "ab" * 32
    with patch.object(app, "SESSION_TOKEN", token), patch.object(app, "DESKTOP_SPIKE", "preview-catalog"), \
         patch.object(app, "DESKTOP_PREVIEW_CATALOG", True), patch.object(mb, "catalog_preview", return_value=run(URL, response())) as lookup:
        app.preview_cache.clear()
        client = app.app.test_client()
        base = f"http://127.0.0.1:{app.PORT}"
        auth = {app.SESSION_HEADER: token}
        assert client.get("/", base_url=base, headers=auth).status_code == 200
        assert b'data-preview-catalog="true"' in client.get("/", base_url=base, headers=auth).data
        assert client.post("/api/preview", json={"url": URL}, base_url=base).status_code == 403
        assert client.post("/api/start", json={"url": URL}, base_url=base, headers=auth).status_code == 403
        for _ in range(2):
            r = client.post("/api/preview", json={"url": URL}, base_url=base, headers=auth)
            assert r.status_code == 200 and r.json["source"] == "musicbrainz"
        assert lookup.call_count == 1
        assert client.post("/api/preview", json={"url": URL, "refresh": True}, base_url=base, headers=auth).status_code == 200
        assert lookup.call_count == 2
        lookup.side_effect = CatalogError("No catalog entry")
        assert client.post("/api/preview", json={"url": URL, "refresh": True}, base_url=base, headers=auth).status_code == 422
        app.preview_cache.clear()
    print("PASS: authenticated catalog route, cache, refresh and mutation denial (Flask test client; catalog mocked)")


def live_probe():
    # Public reference in MusicBrainz's own artist details; no private data or audio.
    try:
        result = mb.catalog_preview("https://open.spotify.com/artist/4Z8W4fKeB5YxbusRsdQVPb")
    except CatalogError as exc:
        print(f"::warning::BLOCKED live MusicBrainz preview: {exc}")
        return
    assert result["catalog_url"] == "https://musicbrainz.org/artist/a74b1b7f-71a5-4011-9441-d0b5e4122711", result
    print("PASS: live MusicBrainz public artist relation (no audio)")


if __name__ == "__main__":
    if "--live" in sys.argv:
        live_probe()
    else:
        main()
        if "--unit-only" not in sys.argv:
            test_route()
