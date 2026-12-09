"""Synthetic catalog for the opt-in desktop preview; never contacts a provider."""
from email.message import Message
from io import BytesIO
from types import SimpleNamespace
from urllib.parse import urlsplit
from urllib.response import addinfourl

from spotify_links import SHORT_HOST, SpotifyLinkError, is_music_url, normalize_spotify_http, resolve_short_link

TITLES = {
    ("track", "TTFTrack001"): "Demo track",
    ("album", "TTFAlbum001"): "Demo album / EP / compilation",
    ("playlist", "TTFPlaylist001"): "Demo playlist",
    ("artist", "TTFArtist001"): "Demo artist",
}
SHORT = "https://spotify.link/ttf-demo"


def _fixture_redirect(request, *, timeout):
    if request.full_url != SHORT:
        raise SpotifyLinkError("Unknown offline demo short link.")
    headers = Message()
    headers.add_header("Location", "https://open.spotify.com/track/TTFTrack001")
    return addinfourl(BytesIO(), headers, request.full_url, 302)


def fixture_preview(value):
    """Accept only known synthetic entries, with the original redirect policy."""
    url = normalize_spotify_http(value)
    if urlsplit(url).hostname == SHORT_HOST:
        url = resolve_short_link(url, opener=SimpleNamespace(open=_fixture_redirect))
    if not is_music_url(url):
        raise SpotifyLinkError("Invalid music link.")
    kind, identifier = urlsplit(url).path.strip("/").split("/")[-2:]
    title = TITLES.get((kind, identifier))
    if title is None:
        raise SpotifyLinkError("Not in the offline demo catalog.")
    return {"title": title, "type": kind, "thumbnail": "", "source": "fixture",
            "canonical_url": f"https://open.spotify.com/{kind}/{identifier}"}
