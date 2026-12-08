from __future__ import annotations

import importlib.util
import sys
import tempfile
import types
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

# Lightweight stubs: these helper tests intentionally do not need Flask/Waitress
# nor network access. They exercise deterministic v3.5 filesystem/index/search logic.
flask = types.ModuleType("flask")


class DummyFlask:
    def __init__(self, *args, **kwargs):
        self.config = {}

    def before_request(self, function):
        return function

    def get(self, *args, **kwargs):
        return lambda function: function

    def post(self, *args, **kwargs):
        return lambda function: function


flask.Flask = DummyFlask
flask.jsonify = lambda *args, **kwargs: (args, kwargs)
flask.render_template = lambda *args, **kwargs: None
flask.request = types.SimpleNamespace(get_json=lambda silent=True: {})
flask.send_file = lambda *args, **kwargs: None
flask.send_from_directory = lambda *args, **kwargs: None
sys.modules["flask"] = flask

waitress = types.ModuleType("waitress")
waitress.serve = lambda *args, **kwargs: None
sys.modules["waitress"] = waitress

spec = importlib.util.spec_from_file_location("spotify_app_v35_test", PROJECT_ROOT / "app.py")
assert spec and spec.loader
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)


def main() -> None:
    with tempfile.TemporaryDirectory() as temp_dir:
        root = Path(temp_dir)
        app.BASE_DIR = root / "project"
        app.BASE_DIR.mkdir()
        app.DOWNLOAD_ROOT = app.BASE_DIR / "downloads"
        app.RUNTIME_ROOT = app.BASE_DIR / ".runtime"
        app.ARCHIVE_ROOT = app.RUNTIME_ROOT / "archives"
        app.JOBS_ROOT = app.RUNTIME_ROOT / "jobs"
        app.INDEX_PATH = app.RUNTIME_ROOT / "download_index.json"
        app.LAYOUT_MIGRATION_MARKER = app.RUNTIME_ROOT / "layout_v3_1.done"
        for path in (app.DOWNLOAD_ROOT, app.ARCHIVE_ROOT, app.JOBS_ROOT):
            path.mkdir(parents=True, exist_ok=True)

        url = "https://open.spotify.com/album/ABC123"

        # Default v3.3-compatible profile: same URL reuses the same folder/key.
        plan1 = app.choose_download_plan(url, "Album Test", "album", app.DOWNLOAD_ROOT.resolve(), "content")
        plan2 = app.choose_download_plan(url, "Album Test", "album", app.DOWNLOAD_ROOT.resolve(), "content")
        assert plan1["content_folder"] == "Album Test"
        assert plan2["content_folder"] == "Album Test"
        assert plan1["index_key"] == url

        # The same Spotify URL can coexist in different destination/layout profiles.
        custom = root / "Music"
        custom.mkdir()
        flat = app.choose_download_plan(url, "Album Test", "album", custom.resolve(), "flat")
        artist_album = app.choose_download_plan(url, "Album Test", "album", custom.resolve(), "artist_album")
        assert flat["index_key"] != artist_album["index_key"]
        assert app.load_index()[flat["index_key"]]["files"] == []

        # All important output-template branches use the expected placeholders.
        template = app.output_template_for(artist_album, "album", {"playlist_numbering": False})
        assert "{album-artist}" in template and "{album}" in template and "{track-number}" in template
        playlist_template = app.output_template_for(flat, "playlist", {"playlist_numbering": True})
        assert "{list-position}" in playlist_template

        # Corrupted index paths cannot escape the selected destination.
        assert app.entry_content_folder({"content_folder": "../escape"}) == ""
        assert app.entry_content_folder({"content_folder": "Album valido"}) == "Album valido"

        # Filename normalization: single disc -> NN Title, multi-disc -> D-NN Title.
        rename_root = root / "rename"
        rename_root.mkdir()
        original_reader = app.read_mp3_metadata

        first = rename_root / "raw-a.mp3"
        first.write_bytes(b"a")
        metadata = {str(first): {"title": "Second Song", "track": "2/10", "disc": "1/1", "path": first.name}}
        app.read_mp3_metadata = lambda path, base: metadata[str(path)]
        out = app.normalize_downloaded_filenames([first], rename_root, "track")
        assert out[0].name == "02 Second Song.mp3"

        # Regression v3.4: a temporary spotDL name must not leak the disc
        # prefix on a single-disc album even if the ID3 reader cannot provide a title.
        fallback_file = rename_root / "1-03 Third Song.mp3"
        fallback_file.write_bytes(b"fallback")
        metadata = {
            str(fallback_file): {"title": fallback_file.stem, "track": "", "disc": "1/1", "path": fallback_file.name}
        }
        out = app.normalize_downloaded_filenames([fallback_file], rename_root, "album")
        assert out[0].name == "03 Third Song.mp3"

        # A declared total of two discs must keep the disc prefix even when only
        # disc 1 is currently present (for example after a partial download).
        partial_multi = rename_root / "1-04 Partial Multi.mp3"
        partial_multi.write_bytes(b"multi")
        metadata = {
            str(partial_multi): {"title": "Partial Multi", "track": "4/12", "disc": "1/2", "path": partial_multi.name}
        }
        out = app.normalize_downloaded_filenames([partial_multi], rename_root, "album")
        assert out[0].name == "1-04 Partial Multi.mp3"
        assert app.parse_tag_total("1/1") == 1
        assert app.parse_tag_total("1/2") == 2

        disc1 = rename_root / "raw-b.mp3"
        disc2 = rename_root / "raw-c.mp3"
        disc1.write_bytes(b"b")
        disc2.write_bytes(b"c")
        metadata = {
            str(disc1): {"title": "Disc One", "track": "4", "disc": "1", "path": disc1.name},
            str(disc2): {"title": "Disc Two", "track": "4", "disc": "2", "path": disc2.name},
        }
        out = app.normalize_downloaded_filenames([disc1, disc2], rename_root, "album")
        assert sorted(path.name for path in out) == ["1-04 Disc One.mp3", "2-04 Disc Two.mp3"]

        playlist_file = rename_root / "7 Playlist Song.mp3"
        playlist_file.write_bytes(b"d")
        metadata = {
            str(playlist_file): {"title": "Playlist Song", "track": "2", "disc": "1", "path": playlist_file.name}
        }
        out = app.normalize_downloaded_filenames(
            [playlist_file], rename_root, "playlist", playlist_numbering=True
        )
        assert out[0].name == "07 Playlist Song.mp3"

        # Legacy startup migration keeps the old naming rule; v3.4 does not
        # silently mass-migrate existing libraries to the new convention.
        legacy_root = root / "legacy"
        legacy_root.mkdir()
        legacy = legacy_root / "legacy.mp3"
        legacy.write_bytes(b"e")
        metadata = {
            str(legacy): {"title": "Old Song", "artist": "Old Artist", "track": "3", "disc": "1", "path": legacy.name}
        }
        app.normalize_legacy_library_filenames(legacy_root, "playlist")
        assert (legacy_root / "03 - Old Artist - Old Song.mp3").exists()
        app.read_mp3_metadata = original_reader

        # Windows picker routing: Windows 10 prefers the long-standing Shell
        # picker; Windows 11 keeps WinForms first. No GUI is opened in this test.
        original_os_name = app.os.name
        had_getwindowsversion = hasattr(app.sys, "getwindowsversion")
        original_getwindowsversion = getattr(app.sys, "getwindowsversion", None)
        original_shell_picker = app._pick_windows_folder_shell
        original_winforms_picker = app._pick_windows_folder_winforms
        try:
            app.os.name = "nt"
            calls = []
            app._pick_windows_folder_shell = lambda initial: (calls.append("shell") or ("ok", initial, ""))
            app._pick_windows_folder_winforms = lambda initial: (calls.append("winforms") or ("ok", initial, ""))

            app.sys.getwindowsversion = lambda: types.SimpleNamespace(build=19045)
            assert app.pick_destination_folder(root) == root
            assert calls == ["shell"]

            calls.clear()
            app.sys.getwindowsversion = lambda: types.SimpleNamespace(build=22631)
            assert app.pick_destination_folder(root) == root
            assert calls == ["winforms"]
        finally:
            app.os.name = original_os_name
            app._pick_windows_folder_shell = original_shell_picker
            app._pick_windows_folder_winforms = original_winforms_picker
            if had_getwindowsversion:
                app.sys.getwindowsversion = original_getwindowsversion
            else:
                delattr(app.sys, "getwindowsversion")

        # Shared-destination deletion removes only tracked MP3s and empty child
        # folders, never the base directory or unrelated files.
        shared = root / "Shared"
        child = shared / "Album"
        child.mkdir(parents=True)
        tracked = child / "02 Tracked.mp3"
        unrelated = shared / "keep-me.txt"
        tracked.write_bytes(b"mp3")
        unrelated.write_text("keep", encoding="utf-8")
        app.remove_tracked_files([tracked], shared)
        assert shared.exists()
        assert unrelated.exists()
        assert not tracked.exists()
        assert not child.exists()

        # v3.5: Spotify manifest / resolved download commands never reintroduce
        # the old broad custom search query. Numbered playlists disable the
        # global scan so repeated Spotify tracks can occupy two positions.
        manifest_path = root / "manifest.spotdl"
        errors_path = root / "errors.txt"
        manifest_cmd = app.build_manifest_command(
            url, manifest_path, entity_type="album", options={"playlist_numbering": False}
        )
        assert "--search-query" not in manifest_cmd
        assert "--lyrics" in manifest_cmd
        assert "--playlist-retain-track-cover" not in manifest_cmd
        numbered_manifest_cmd = app.build_manifest_command(
            "https://open.spotify.com/playlist/PLAY123", manifest_path,
            entity_type="playlist", options={"playlist_numbering": True},
        )
        assert "--playlist-retain-track-cover" not in numbered_manifest_cmd
        normal_cmd = app.build_resolved_download_command(
            manifest_path, output_template="x/{title}.{output-ext}", errors_file=errors_path,
            overwrite_mode="skip", bitrate="auto", entity_type="album",
            options={"playlist_numbering": False},
        )
        assert "--scan-for-songs" in normal_cmd
        numbered_cmd = app.build_resolved_download_command(
            manifest_path, output_template="x/{list-position} {title}.{output-ext}", errors_file=errors_path,
            overwrite_mode="skip", bitrate="auto", entity_type="playlist",
            options={"playlist_numbering": True},
        )
        assert "--scan-for-songs" not in numbered_cmd
        assert "--search-query" not in numbered_cmd

        # Playlist-order tags are applied only after source matching. The source
        # manifest keeps the real Spotify album for accurate candidate scoring.
        source_song = {
            "url": "https://open.spotify.com/track/ORDER123",
            "name": "Ordered Song", "artist": "Artist", "artists": ["Artist"],
            "album_name": "Real Album", "album_artist": "Real Album Artist",
            "cover_url": "https://img.example/real.jpg",
            "track_number": 4, "tracks_count": 10, "disc_number": 1, "disc_count": 1,
            "list_name": "My Playlist", "list_position": 7, "list_length": 20,
        }
        numbered_row = app.apply_playlist_numbering_metadata(source_song)
        assert source_song["album_name"] == "Real Album"
        assert numbered_row["album_name"] == "My Playlist"
        assert numbered_row["track_number"] == 7 and numbered_row["tracks_count"] == 20
        assert numbered_row["album_artist"] == "Real Album Artist"
        assert numbered_row["cover_url"].endswith("real.jpg")

        # v3.5: two repeated entries in a numbered playlist are independently
        # recognized by Spotify URL + playlist track number.
        repeated_url = "https://open.spotify.com/track/TRACK123"
        repeated_manifest = [
            {"url": repeated_url, "name": "Repeat", "artists": ["Artist"], "artist": "Artist",
             "album_name": "Album", "duration": 200, "track_number": 1, "list_position": 1, "list_length": 2},
            {"url": repeated_url, "name": "Repeat", "artists": ["Artist"], "artist": "Artist",
             "album_name": "Album", "duration": 200, "track_number": 2, "list_position": 2, "list_length": 2},
        ]
        presence_root = root / "presence"
        presence_root.mkdir()
        pos1 = presence_root / "01 Repeat.mp3"
        pos2 = presence_root / "02 Repeat.mp3"
        pos1.write_bytes(b"1")
        pos2.write_bytes(b"2")
        original_reader = app.read_mp3_metadata
        rows = {
            str(pos1): {"spotify_url": repeated_url, "track": "1/2", "isrc": "", "title": "Repeat", "artist": "Artist", "album": "Album", "duration": "3:20"},
            str(pos2): {"spotify_url": repeated_url, "track": "2/2", "isrc": "", "title": "Repeat", "artist": "Artist", "album": "Album", "duration": "3:20"},
        }
        app.read_mp3_metadata = lambda path, base: rows[str(path)]
        presence = app.manifest_presence(repeated_manifest, [pos1, pos2], presence_root, True)
        assert len(presence["present"]) == 2
        assert app.manifest_declared_count(repeated_manifest) == 2
        app.read_mp3_metadata = original_reader

        # v3.5 resolver: ISRC is queried explicitly and a live/wrong-version
        # result cannot beat the exact catalog result. No network is used here.
        calls = []
        original_provider_results = app._provider_results
        exact_result = types.SimpleNamespace(
            url="https://music.youtube.com/watch?v=EXACT", name="Exact Song", duration=180,
            author="Exact Artist", artists=("Exact Artist",), verified=True, isrc_search=True,
            album="Exact Album", explicit=False, views=1000,
        )
        live_result = types.SimpleNamespace(
            url="https://www.youtube.com/watch?v=LIVE", name="Exact Song (Live)", duration=181,
            author="Exact Artist", artists=None, verified=False, isrc_search=False,
            album=None, explicit=None, views=999999,
        )
        def fake_provider_results(provider, query, mode):
            calls.append((provider, query, mode))
            if provider == "youtube-music" and query == "ISRC123":
                return [exact_result]
            if provider == "youtube":
                return [live_result]
            return []
        app._provider_results = fake_provider_results
        resolved = app.resolve_song_candidates({
            "url": "https://open.spotify.com/track/EXACT123", "name": "Exact Song",
            "artists": ["Exact Artist"], "artist": "Exact Artist", "album_name": "Exact Album",
            "duration": 180, "isrc": "ISRC123", "explicit": False,
        })
        app._provider_results = original_provider_results
        assert resolved["candidates"]
        assert resolved["candidates"][0]["url"].endswith("EXACT")
        assert all(not item["url"].endswith("LIVE") for item in resolved["candidates"])
        assert ("youtube-music", "ISRC123", "isrc") in calls
        assert ("piped", "ISRC123", "isrc") in calls

        # A many-featured-artist track must also try the primary-artist query;
        # broad discovery is allowed but strict matching still decides acceptance.
        calls = []
        primary_exact = types.SimpleNamespace(
            url="https://music.youtube.com/watch?v=PRIMARY", name="Feature Song", duration=210,
            author="Lead Artist", artists=("Lead Artist", "Guest One", "Guest Two"), verified=True,
            isrc_search=False, album="Feature Album", explicit=False, views=500,
        )
        def fake_feature_results(provider, query, mode):
            calls.append((provider, query, mode))
            if provider == "youtube-music" and query == "Feature Song Lead Artist":
                return [primary_exact]
            return []
        app._provider_results = fake_feature_results
        feature = app.resolve_song_candidates({
            "url": "https://open.spotify.com/track/FEATURE123", "name": "Feature Song",
            "artists": ["Lead Artist", "Guest One", "Guest Two"], "artist": "Lead Artist",
            "album_name": "Feature Album", "duration": 210, "isrc": "", "explicit": False,
        })
        app._provider_results = original_provider_results
        assert feature["candidates"] and feature["candidates"][0]["url"].endswith("PRIMARY")
        assert ("youtube-music", "Feature Song Lead Artist", "songs") in calls


        # Provider wrapper retries one transient exception and then returns the
        # successful results without weakening matching criteria.
        original_once = app._provider_results_once
        original_sleep = app.time.sleep
        transient_calls = []
        def flaky_once(provider, query, mode):
            transient_calls.append((provider, query, mode))
            if len(transient_calls) == 1:
                raise RuntimeError("temporary provider failure")
            return [exact_result]
        app._provider_results_once = flaky_once
        app.time.sleep = lambda seconds: None
        try:
            recovered = app._provider_results("youtube-music", "ISRC123", "isrc")
        finally:
            app._provider_results_once = original_once
            app.time.sleep = original_sleep
        assert recovered == [exact_result]
        assert len(transient_calls) == app.PROVIDER_SEARCH_ATTEMPTS == 2

        # The resolver keeps more than the old three-source ceiling when several
        # distinct high-confidence sources are available.
        original_provider_results = app._provider_results
        many_results = [
            types.SimpleNamespace(
                url=f"https://music.youtube.com/watch?v=GOOD{i}", name="Exact Song", duration=180,
                author="Exact Artist", artists=("Exact Artist",), verified=True, isrc_search=True,
                album="Exact Album", explicit=False, views=1000 - i,
            )
            for i in range(7)
        ]
        def fake_many_results(provider, query, mode):
            if provider == "youtube-music" and query == "ISRC123":
                return many_results
            return []
        app._provider_results = fake_many_results
        try:
            many = app.resolve_song_candidates({
                "url": "https://open.spotify.com/track/EXACT123", "name": "Exact Song",
                "artists": ["Exact Artist"], "artist": "Exact Artist", "album_name": "Exact Album",
                "duration": 180, "isrc": "ISRC123", "explicit": False,
            })
        finally:
            app._provider_results = original_provider_results
        assert len(many["candidates"]) == app.MAX_VALIDATED_CANDIDATES == 5

        # Metadata retries are merged by URL + playlist position, so repeated
        # playlist occurrences survive and missing fields can be filled.
        repeated = "https://open.spotify.com/track/REP123"
        first_manifest = [
            {"url": repeated, "name": "Repeat", "list_position": 1, "list_length": 3, "isrc": ""},
            {"url": "https://open.spotify.com/track/OTHER", "name": "Other", "list_position": 2, "list_length": 3},
        ]
        second_manifest = [
            {"url": repeated, "name": "Repeat", "list_position": 1, "list_length": 3, "isrc": "ISRC-ONE"},
            {"url": "https://open.spotify.com/track/OTHER", "name": "Other", "list_position": 2, "list_length": 3},
            {"url": repeated, "name": "Repeat", "list_position": 3, "list_length": 3, "isrc": "ISRC-ONE"},
        ]
        merged = app.merge_spotify_manifests(first_manifest, second_manifest)
        assert len(merged) == 3
        assert [item["list_position"] for item in merged] == [1, 2, 3]
        assert merged[0]["isrc"] == "ISRC-ONE"

        # Every batch contains a Spotify URL at most once. This resets spotDL's
        # in-process known-song map between repeated playlist occurrences.
        batches = app.split_duplicate_spotify_url_batches(second_manifest)
        assert len(batches) == 2
        assert len({app.canonical_track_url(item["url"]) for item in batches[0]}) == len(batches[0])
        assert len({app.canonical_track_url(item["url"]) for item in batches[1]}) == len(batches[1])

        # The same external source is not allowed to stand for two materially
        # different Spotify recordings. The stronger match keeps it; the other
        # track falls back to another already-validated source.
        source = "https://www.youtube.com/watch?v=SHARED"
        collision_results = {
            "https://open.spotify.com/track/A": {"candidates": [
                {"url": source, "match": {"score": 99}},
                {"url": "https://www.youtube.com/watch?v=A2", "match": {"score": 94}},
            ]},
            "https://open.spotify.com/track/B": {"candidates": [
                {"url": source, "match": {"score": 91}},
                {"url": "https://www.youtube.com/watch?v=B2", "match": {"score": 90}},
            ]},
        }
        collision_songs = {
            "https://open.spotify.com/track/A": {"name": "Song A", "artists": ["Artist A"], "duration": 200, "isrc": "ISRCA"},
            "https://open.spotify.com/track/B": {"name": "Song B", "artists": ["Artist B"], "duration": 240, "isrc": "ISRCB"},
        }
        removed = app.suppress_cross_track_candidate_collisions(collision_results, collision_songs)
        assert removed == 1
        assert collision_results["https://open.spotify.com/track/A"]["candidates"][0]["url"] == source
        assert all(item["url"] != source for item in collision_results["https://open.spotify.com/track/B"]["candidates"] )

    print("PASS: v3.5 helper/index/layout/naming/picker/manifest/resolver tests")


if __name__ == "__main__":
    main()
