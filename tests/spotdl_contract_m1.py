"""Offline contract check with the actual candidate wheel, not provider mocks."""
import inspect
import json
import os
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path
from unittest.mock import patch


def deny_network(event, args):
    if event in {"socket.connect", "socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr", "socket.sendto"}:
        raise RuntimeError(f"Network access is not allowed in this test: {event}")


sys.addaudithook(deny_network)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory(prefix="ttf-contract-") as temp:
    root = Path(temp)
    with patch.dict(os.environ, {"HOME": temp, "USERPROFILE": temp, "XDG_CONFIG_HOME": temp, "XDG_CACHE_HOME": temp}):
        import app
        from spotdl.providers.audio import BandCamp, Piped, SoundCloud, YouTube, YouTubeMusic
        from spotdl.types.result import Result
        from spotdl.types.song import Song
        from spotdl.utils.arguments import parse_arguments

        assert version("spotdl") == os.environ["SPOTDL_CANDIDATE"]
        import spotapi
        from SpotipyFree import Spotify as FreeSpotify
        from spotdl.utils import spotify as spotify_backend

        assert version("spotipyfree") == "1.9.15"
        assert version("spotapi") == "1.2.8"
        assert spotify_backend.FreeSpotify is FreeSpotify
        assert spotapi.__file__
        print("PASS: real spotDL / SpotipyFree / SpotAPI pinned dependency imports (no client initialized)")
        url = "https://open.spotify.com/track/FIXTURE123"
        manifest = root / "fixture.spotdl"
        errors = root / "errors.txt"
        commands = [app.build_manifest_command(url, manifest, entity_type="album", options={})]
        for bitrate in ("auto", "128k", "192k", "256k", "320k"):
            for numbered in (False, True):
                commands.append(app.build_resolved_download_command(
                    manifest, output_template=str(root / "{title}.{output-ext}"), errors_file=errors,
                    overwrite_mode="skip", bitrate=bitrate, entity_type="playlist",
                    options={"playlist_numbering": numbered},
                ))
        for command in commands:
            with patch.object(sys, "argv", ["spotdl", *command[3:]]):
                parsed = parse_arguments()
            assert parsed.audio_providers == (["youtube-music"] if command[3] == "save" else ["youtube"])
            assert parsed.lyrics_providers == []
            if command[3] == "download":
                assert parsed.bitrate == command[command.index("--bitrate") + 1]
                assert parsed.overwrite == "skip"
                assert bool(parsed.scan_for_songs) == ("--scan-for-songs" in command)
        print(f"PASS: {len(commands)} real CLI argument combinations")

        for provider in (BandCamp, Piped, SoundCloud, YouTube, YouTubeMusic):
            inspect.signature(provider).bind(output_format="mp3", search_query=None, filter_results=True)
            kwargs = {"filter": "songs", "ignore_spelling": True, "limit": 50} if provider is YouTubeMusic else ({"filter": "music_songs"} if provider is Piped else {})
            inspect.signature(provider.get_results).bind(None, "fixture", **kwargs)
        print("PASS: five provider signatures (no clients initialized)")

        song = Song(name="Fixture", artists=["Artist"], artist="Artist", genres=[], disc_number=1,
                    disc_count=1, album_name="Album", album_artist="Artist", duration=2, year=2026,
                    date="2026-01-01", track_number=1, tracks_count=1, song_id="FIXTURE123",
                    explicit=False, publisher="", url=url, isrc="USABC2600001", cover_url=None,
                    copyright_text=None, list_position=1, list_length=1)
        manifest.write_text(json.dumps([song.json]), encoding="utf-8")
        rows = app.load_spotdl_manifest(manifest)
        assert len(rows) == 1 and Song.from_dict(rows[0]) == song
        result = Result(source="youtube-music", url="https://example.invalid/fixture", verified=True,
                        name="Fixture", duration=2, author="Artist", result_id="fixture",
                        artists=("Artist",), isrc_search=True, explicit=False, album="Album", views=10)
        candidate = app._result_candidate(result, "youtube-music", "fixture")
        assert candidate["duration"] == 2 and candidate["artists"] == ["Artist"]
        assert candidate["isrc_search"] is True and candidate["explicit"] is False
        assert candidate["album"] == "Album" and candidate["verified"] is True
        print("PASS: actual Song manifest round-trip and Result metadata mapping")
