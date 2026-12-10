"""Opt-in, read-only spotDL catalog using its official Spotify client."""
import re
import threading
from importlib.metadata import version

_lock = threading.Lock()


class SpotifyCatalogError(ValueError):
    """Sanitized service failure; do not retain the upstream response or secrets."""

    def __init__(self, status=None):
        self.upstream_status = status
        messages = {
            400: "Spotify HTTP 400: request or app credentials rejected.",
            401: "Spotify HTTP 401: credentials or access token invalid or expired.",
            403: "Spotify HTTP 403: access denied. Check app, account and API permissions.",
            404: "Spotify HTTP 404: content unavailable to this app or account.",
            429: "Spotify HTTP 429: rate limit reached. Try again later.",
        }
        message = messages.get(status)
        if message is None:
            message = (f"Spotify HTTP {status}: service unavailable. Try again later."
                       if status is not None and 500 <= status <= 599 else
                       "spotDL official catalog unavailable. Check runtime, connection, token and API permissions.")
        super().__init__(message)

    @property
    def stop_download(self):
        return self.upstream_status in (400, 401, 403, 404, 429)


def catalog_error(exc):
    # Only expose an HTTP status, never upstream message, URL, headers or body.
    status = getattr(exc, "http_status", None)
    if type(status) is not int:
        status = getattr(getattr(exc, "response", None), "status_code", None)
    return SpotifyCatalogError(status if type(status) is int and 400 <= status <= 599 else None)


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
    except Exception as exc:
        # Upstream exceptions may contain credentials or request details.
        raise catalog_error(exc) from None
