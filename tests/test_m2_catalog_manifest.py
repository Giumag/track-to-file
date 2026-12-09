"""Ordered catalog metadata contract; never infer Spotify identity or audio rights."""
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import musicbrainz_preview as mb

ID = "12345678-1234-1234-1234-123456789abc"
TRACK = "22345678-1234-1234-1234-123456789abc"
OTHER = "32345678-1234-1234-1234-123456789abc"
REC = {"id": ID, "title": "Recording", "length": 123000,
       "artist-credit": [{"name": "Artist"}], "isrcs": ["USABC2300001"]}


def preview(kind):
    return {"type": kind, "source": "musicbrainz", "canonical_url": f"https://open.spotify.com/{kind}/ABC123",
            "catalog_url": f"https://musicbrainz.org/{mb.TARGETS[kind]}/{ID}"}


def release():
    return {"id": ID, "title": "Album", "date": "2024-06-03", "artist-credit": [{"name": "Various Artists"}], "media": [
        {"position": 1, "track-count": 1, "tracks": [{"position": 1, "id": TRACK, "title": "First", "recording": REC}]},
        {"position": 2, "track-count": 1, "tracks": [{"position": 1, "id": OTHER, "title": "Repeat", "recording": REC}]}]}


def main():
    with patch.object(mb, "_catalog_json", return_value=REC) as lookup:
        result = mb.catalog_manifest(preview("track"))
        assert result["track_count"] == 1 and result["tracks"][0]["duration"] == 123
        assert lookup.call_args.args[0].startswith("recording/" + ID + "?")
    with patch.object(mb, "_catalog_json", return_value=release()) as lookup:
        result = mb.catalog_manifest(preview("album"))
        rows = result["tracks"]
        assert lookup.call_args.args[0].startswith("release/" + ID + "?")
        assert lookup.call_args.kwargs == {"wait": True}
        assert [(r["disc_number"], r["track_number"], r["list_position"]) for r in rows] == [(1, 1, 1), (2, 1, 2)]
        assert rows[0]["recording_mbid"] == rows[1]["recording_mbid"] == ID
        assert rows[0]["track_mbid"] != rows[1]["track_mbid"]
        assert all(r["album_artist"] == ["Various Artists"] and r["date"] == "2024-06-03" and r["disc_count"] == 2 and r["tracks_count"] == 1 for r in rows)
        assert rows[0]["artists"] == ["Artist"] and rows[0]["isrcs"] == ["USABC2300001"]
        assert all("url" not in r and "audio_url" not in r for r in rows)
    for invalid in ({**release(), "id": OTHER}, {**release(), "media": []},
                    {**release(), "media": [{**release()["media"][0], "track-count": 2}]},
                    {**release(), "media": [{**release()["media"][0], "position": 2}]}):
        with patch.object(mb, "_catalog_json", return_value=invalid):
            try:
                mb.catalog_manifest(preview("album"))
            except mb.CatalogError:
                pass
            else:
                raise AssertionError(invalid)
    with patch.object(mb, "_catalog_json", side_effect=AssertionError("Unexpected lookup")):
        for invalid in (preview("artist"), {**preview("track"), "catalog_url": "https://evil.invalid/recording/" + ID}):
            try:
                mb.catalog_manifest(invalid)
            except mb.CatalogError:
                pass
            else:
                raise AssertionError(invalid)
    print("PASS: ordered multi-disc manifest, repeat recordings, credits, duration, ISRC, incomplete and unsafe data rejection")


def artist_tests():
    artist = preview("artist")
    edition = {**release(), "artist-credit": [{"name": "Artist", "artist": {"id": ID}}]}
    selection = "https://musicbrainz.org/release/" + ID
    with patch.object(mb, "_catalog_json", return_value={"release-count": 26, "release-offset": 25, "releases": [edition]}) as lookup:
        result = mb.artist_releases(artist, 25)
        assert result["next_offset"] is None and result["release_count"] == 26
        assert result["releases"][0]["catalog_url"] == selection
        assert "artist=" + ID in lookup.call_args.args[0] and "offset=25" in lookup.call_args.args[0]
    with patch.object(mb, "_catalog_json", return_value=edition):
        manifest = mb.catalog_manifest(artist, selection)
        assert manifest["canonical_url"] == selection and manifest["catalog_url"] == selection
        assert manifest["track_count"] == 2 and manifest["tracks"][1]["list_position"] == 2
    for payload in ({"release-count": 2, "release-offset": 0, "releases": [edition]},
                    {"release-count": 1, "release-offset": 0, "releases": [release()]},
                    {"release-count": 2, "release-offset": 0, "releases": [edition, edition]}):
        with patch.object(mb, "_catalog_json", return_value=payload):
            try:
                mb.artist_releases(artist)
            except mb.CatalogError:
                pass
            else:
                raise AssertionError(payload)
    with patch.object(mb, "_catalog_json", return_value=release()):
        try:
            mb.catalog_manifest(artist, selection)
        except mb.CatalogError:
            pass
        else:
            raise AssertionError("Unrelated release accepted")
    with patch.object(mb, "_catalog_json", side_effect=AssertionError("Unexpected lookup")):
        for call in (lambda: mb.artist_releases(artist, True), lambda: mb.artist_releases(artist, -1),
                     lambda: mb.catalog_manifest(artist, "https://evil.invalid/release/" + ID)):
            try:
                call()
            except mb.CatalogError:
                pass
            else:
                raise AssertionError("Invalid artist selection accepted")
    print("PASS: paged artist editions, exact selection, ordered tracks, separate release identity, rejected incomplete or unrelated releases")


def route():
    import app
    token = "ab" * 32
    with patch.object(app, "SESSION_TOKEN", token), patch.object(app, "DESKTOP_SPIKE", "preview-catalog"), \
         patch.object(app, "DESKTOP_PREVIEW_CATALOG", True), patch.object(mb, "catalog_preview", return_value=preview("album")), \
         patch.object(mb, "_catalog_json", return_value=release()):
        app.preview_cache.clear()
        client = app.app.test_client()
        base = f"http://127.0.0.1:{app.PORT}"
        payload = {"url": preview("album")["canonical_url"], "manifest": True}
        assert client.post("/api/preview", json=payload, base_url=base).status_code == 403
        r = client.post("/api/preview", json=payload, base_url=base, headers={app.SESSION_HEADER: token})
        assert r.status_code == 200 and r.json["track_count"] == 2, r.data
        with patch.object(mb, "catalog_preview", return_value=preview("artist")), patch.object(mb, "_catalog_json") as lookup:
            app.preview_cache.clear()
            payload = {"url": preview("artist")["canonical_url"], "manifest": True}
            auth = {app.SESSION_HEADER: token}
            edition = {**release(), "artist-credit": [{"name": "Artist", "artist": {"id": ID}}]}
            lookup.return_value = {"release-count": 1, "release-offset": 0, "releases": [edition]}
            r = client.post("/api/preview", json=payload, base_url=base, headers=auth)
            assert r.status_code == 200 and r.json["release_count"] == 1, r.data
            payload["catalog_url"] = r.json["releases"][0]["catalog_url"]
            lookup.return_value = edition
            r = client.post("/api/preview", json=payload, base_url=base, headers=auth)
            assert r.status_code == 200 and r.json["track_count"] == 2, r.data
            assert app.catalog_manifest_for_selection(payload) == r.json
            lookup.return_value = release()
            assert client.post("/api/preview", json=payload, base_url=base, headers=auth).status_code == 422
        app.preview_cache.clear()
    print("PASS: authenticated manifest route (mocked catalog)")


def live():
    # Direct release example from the public MusicBrainz API documentation.
    # This tests enumeration, not a Spotify relationship or audio access.
    sample = {"type": "album", "source": "musicbrainz", "canonical_url": "",
              "catalog_url": "https://musicbrainz.org/release/59211ea4-ffd2-4ad9-9a4e-941d3148024a"}
    try:
        result = mb.catalog_manifest(sample)
    except mb.CatalogError as exc:
        if str(exc) != "Catalog unavailable; try again later.":
            raise
        print(f"::warning::BLOCKED live release lookup: {exc}")
        return
    assert result["track_count"] > 0 and result["tracks"][0]["list_position"] == 1
    print(f"PASS: live MusicBrainz release manifest ({result['track_count']} tracks; direct catalog ID)")


if __name__ == "__main__":
    if "--live" in sys.argv:
        live()
    else:
        main()
        artist_tests()
        if "--unit-only" not in sys.argv:
            route()
