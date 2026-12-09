"""Opt-in, read-only spotDL catalog using its official Spotify client."""
import re
import threading
from importlib.metadata import version

_lock = threading.Lock()


def resolve_rows(url, client_id, client_secret, token=""):
    if not re.fullmatch(r"https://open\.spotify\.com/(track|album|playlist|artist)/[A-Za-z0-9]+", url):
        raise ValueError("Invalid Spotify catalog link.")
    if not client_id or not client_secret:
        raise ValueError("Authorized Spotify app credentials are required.")
    # The 4.6 candidate has an explicit official API switch. Never fall back to
    # the free client, and never let this code initialize an audio provider.
    try:
        if version("spotdl") != "4.6.0":
            raise ValueError("Unsupported spotDL runtime")
        from spotdl.utils.spotify import SpotifyClient
        from spotdl.utils.search import get_simple_songs, reinit_song
        with _lock:
            if SpotifyClient._instance is None:
                SpotifyClient.init(client_id=client_id, client_secret=client_secret, auth_token=token or None,
                                   use_official_api=True, no_cache=True, max_retries=1)
            if not SpotifyClient.is_using_official_api():
                raise ValueError("Official client required")
            songs = get_simple_songs([url])
            if not 1 <= len(songs) <= 500:
                raise ValueError("Unsupported catalog size")
            rows = []
            for song in songs:
                row = reinit_song(song).json
                # The upstream Album adapter may emit the year as a string.
                if isinstance(row.get("year"), str) and re.fullmatch(r"[0-9]{4}", row["year"]):
                    row["year"] = int(row["year"])
                rows.append(row)
        return rows
    except Exception:
        # Upstream exceptions may contain credentials or request details.
        raise ValueError("spotDL official catalog unavailable. Check runtime, token and API permissions.") from None
