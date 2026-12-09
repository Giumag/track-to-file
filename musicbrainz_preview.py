"""Read-only open catalog lookup; a public URL is an identifier, not an audio source."""
import json
import re
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from spotify_links import SpotifyLinkError, is_music_url, normalize_spotify_http


class CatalogError(ValueError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


TARGETS = {"track": "recording", "album": "release", "artist": "artist"}
MAX_BYTES = 512 * 1024
_lock = threading.Lock()
_next_request = 0.0


def catalog_preview(value):
    """Return only a unique explicit MusicBrainz relation; never guess by title."""
    global _next_request
    url = normalize_spotify_http(value)
    if not is_music_url(url):
        raise SpotifyLinkError("Use a full public Spotify music link (no short links).")
    kind, identifier = urlsplit(url).path.strip("/").split("/")[-2:]
    target = TARGETS.get(kind)
    if target is None:
        raise CatalogError("Playlists are not indexed by MusicBrainz.")
    canonical = f"https://open.spotify.com/{kind}/{identifier}"
    query = urlencode({"resource": canonical, "inc": target + "-rels", "fmt": "json"})
    req = Request("https://musicbrainz.org/ws/2/url?" + query, headers={
        "User-Agent": "Track-to-File/0.1 (https://github.com/Giumag/track-to-file)",
        "Accept": "application/json",
    })
    with _lock:
        if time.monotonic() < _next_request:
            raise CatalogError("Catalog busy; try again in a moment.")
        try:
            with build_opener(NoRedirect()).open(req, timeout=10) as response:
                raw = response.read(MAX_BYTES + 1)
        except HTTPError as exc:
            exc.close()
            if exc.code == 404:
                raise CatalogError("No catalog entry for this link.") from exc
            raise CatalogError("Catalog unavailable; try again later.") from exc
        except (URLError, OSError) as exc:
            raise CatalogError("Catalog unavailable; try again later.") from exc
        finally:
            _next_request = time.monotonic() + 1.0
    if len(raw) > MAX_BYTES:
        raise CatalogError("Catalog response too large.")
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeError) as exc:
        raise CatalogError("Invalid catalog response.") from exc
    if not isinstance(data, dict) or data.get("resource") != canonical or not isinstance(data.get("relations"), list):
        raise CatalogError("Catalog did not return the exact requested link.")
    matches = {}
    for relation in data["relations"]:
        if not isinstance(relation, dict) or relation.get("target-type") != target or relation.get("ended") is True:
            continue
        entity = relation.get(target)
        if not isinstance(entity, dict):
            continue
        mbid = entity.get("id")
        title = entity.get("name" if target == "artist" else "title")
        if isinstance(mbid, str) and re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", mbid) and isinstance(title, str) and title.strip() and len(title) <= 500:
            if mbid in matches and matches[mbid] != title.strip():
                raise CatalogError("Conflicting catalog titles.")
            matches[mbid] = title.strip()
    if len(matches) != 1:
        raise CatalogError("No unique catalog relationship for this link.")
    mbid, title = next(iter(matches.items()))
    return {"title": title, "type": kind, "thumbnail": "", "source": "musicbrainz",
            "canonical_url": canonical, "catalog_url": f"https://musicbrainz.org/{target}/{mbid}"}
