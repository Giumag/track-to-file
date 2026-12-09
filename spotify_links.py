"""Constrain app-owned Spotify HTTP requests before each network hop."""
from __future__ import annotations

import re
from urllib.error import HTTPError
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

SHORT_HOST = "spotify.link"
DIRECT_HOSTS = frozenset({"open.spotify.com", "www.spotify.com"})
SPOTIFY_HOSTS = DIRECT_HOSTS | {SHORT_HOST}
MUSIC_TYPES = frozenset({"track", "album", "playlist", "artist"})
MAX_REDIRECTS = 5
REDIRECT_CODES = frozenset({301, 302, 303, 307, 308})


class SpotifyLinkError(ValueError):
    """A link or redirect violates the supported Spotify URL policy."""


def _check_text(value: str) -> None:
    if not value or "\\" in value or any(ord(char) <= 32 or ord(char) == 127 for char in value):
        raise SpotifyLinkError("Invalid Spotify URL.")


def normalize_spotify_http(value: str, *, allow_http: bool = True) -> str:
    """Exact ASCII authorities only; upgrade legacy HTTP input before I/O."""
    _check_text(value)
    try:
        parsed = urlsplit(value)
        host = parsed.hostname
        default_port = 80 if parsed.scheme == "http" else 443
        if (parsed.scheme not in ({"http", "https"} if allow_http else {"https"})
                or host not in SPOTIFY_HOSTS
                or parsed.netloc.lower() not in {host, f"{host}:{default_port}"}):
            raise SpotifyLinkError("Unsupported Spotify URL authority or scheme.")
    except ValueError as exc:
        raise SpotifyLinkError("Invalid Spotify URL.") from exc
    return urlunsplit(("https", host, parsed.path or "/", parsed.query, ""))


def is_music_url(url: str) -> bool:
    parsed = urlsplit(url)
    if parsed.hostname not in DIRECT_HOSTS:
        return False
    parts = parsed.path.strip("/").split("/")
    if parts and re.fullmatch(r"intl-[A-Za-z0-9-]+", parts[0]):
        parts = parts[1:]
    if parts and parts[0] == "embed":
        parts = parts[1:]
    return len(parts) == 2 and parts[0] in MUSIC_TYPES and bool(re.fullmatch(r"[A-Za-z0-9]+", parts[1]))


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # urllib raises HTTPError; caller handles each Location explicitly.


def _open_once(opener, request: Request, timeout: float):
    try:
        return opener.open(request, timeout=timeout)
    except HTTPError as exc:
        if exc.code in REDIRECT_CODES:
            return exc  # Response-like; caller closes it.
        exc.close()
        raise


def _redirect_target(current: str, response) -> str:
    locations = response.headers.get_all("Location") or []
    if len(locations) != 1:
        raise SpotifyLinkError("Missing or ambiguous Spotify redirect.")
    _check_text(locations[0])
    return normalize_spotify_http(urljoin(current, locations[0]), allow_http=False)


def resolve_short_link(value: str, *, timeout: float = 15, opener=None) -> str:
    """Follow short-host hops only, stopping at a validated direct music URL."""
    current = normalize_spotify_http(value)
    if opener is None:
        opener = build_opener(_NoRedirect())
    seen = set()
    for _ in range(MAX_REDIRECTS + 1):
        if is_music_url(current):
            return current  # No need to fetch the destination page.
        if urlsplit(current).hostname != SHORT_HOST or current in seen:
            raise SpotifyLinkError("Spotify short link did not resolve to a music URL.")
        seen.add(current)
        if len(seen) > MAX_REDIRECTS:
            break
        req = Request(current, headers={"User-Agent": "Mozilla/5.0 SpotifyToMP3LocalApp/3.6.1"})
        with _open_once(opener, req, timeout) as response:
            if response.code not in REDIRECT_CODES:
                raise SpotifyLinkError("Spotify short link did not return a redirect.")
            current = _redirect_target(current, response)
    raise SpotifyLinkError("Too many Spotify redirects.")


def open_oembed(request: Request, *, timeout: float = 20):
    """Open only the HTTPS Spotify oEmbed endpoint, validating before each hop."""
    current = normalize_spotify_http(request.full_url, allow_http=False)
    opener = build_opener(_NoRedirect())
    seen = set()
    for _ in range(MAX_REDIRECTS + 1):
        parsed = urlsplit(current)
        if parsed.hostname != "open.spotify.com" or parsed.path != "/oembed" or current in seen:
            raise SpotifyLinkError("Unsupported Spotify oEmbed redirect.")
        seen.add(current)
        req = Request(current, headers={"User-Agent": "Mozilla/5.0 SpotifyToMP3LocalApp/3.6.1"})
        response = _open_once(opener, req, timeout)
        if response.code not in REDIRECT_CODES:
            return response  # Ownership transfers to the caller.
        with response:
            current = _redirect_target(current, response)
    raise SpotifyLinkError("Too many Spotify oEmbed redirects.")
