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
    url = normalize_spotify_http(value)
    if not is_music_url(url):
        raise SpotifyLinkError("Use a full public Spotify music link (no short links).")
    kind, identifier = urlsplit(url).path.strip("/").split("/")[-2:]
    target = TARGETS.get(kind)
    if target is None:
        raise CatalogError("Playlists are not indexed by MusicBrainz.")
    canonical = f"https://open.spotify.com/{kind}/{identifier}"
    query = urlencode({"resource": canonical, "inc": target + "-rels", "fmt": "json"})
    data = _catalog_json("url?" + query)
    if data.get("resource") != canonical or not isinstance(data.get("relations"), list):
        raise CatalogError("Catalog did not return the exact requested link.")
    return _preview_relation(data, target, kind, canonical)


def _catalog_json(path, *, wait=False):
    global _next_request
    req = Request("https://musicbrainz.org/ws/2/" + path, headers={
        "User-Agent": "Track-to-File/0.1 (https://github.com/Giumag/track-to-file)",
        "Accept": "application/json",
    })
    with _lock:
        delay = _next_request - time.monotonic()
        if delay > 0:
            if not wait:
                raise CatalogError("Catalog busy; try again in a moment.")
            time.sleep(delay)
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
    if not isinstance(data, dict):
        raise CatalogError("Invalid catalog response.")
    return data


def _preview_relation(data, target, kind, canonical):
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


MBID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")


def _text(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 500:
        raise CatalogError("Incomplete catalog metadata.")
    return value.strip()


def _id(value):
    if not isinstance(value, str) or not MBID.fullmatch(value):
        raise CatalogError("Invalid catalog identifier.")
    return value


def _artists(entity):
    credits = entity.get("artist-credit") or []
    if not isinstance(credits, list) or not all(isinstance(c, dict) for c in credits):
        raise CatalogError("Invalid artist credits.")
    return [_text(c.get("name")) for c in credits]


def _row(track, recording, disc, position, album, index):
    if not isinstance(recording, dict):
        raise CatalogError("Incomplete recording metadata.")
    length = track.get("length")
    if length is None:
        length = recording.get("length")
    if length is not None and (type(length) is not int or length <= 0):
        raise CatalogError("Invalid recording duration.")
    isrcs = recording.get("isrcs") or []
    if not isinstance(isrcs, list) or not all(isinstance(s, str) and re.fullmatch(r"[A-Z]{2}[A-Z0-9]{3}[0-9]{7}", s) for s in isrcs):
        raise CatalogError("Invalid recording ISRCs.")
    return {"recording_mbid": _id(recording.get("id")), "track_mbid": _id(track.get("id")) if album else None,
            "name": _text(track.get("title")), "artists": _artists(track) or _artists(recording),
            "album_name": album, "disc_number": disc, "track_number": position, "list_position": index,
            "duration": length / 1000 if length is not None else None, "isrcs": sorted(set(isrcs))}


def artist_id(preview):
    match = re.fullmatch(r"https://musicbrainz\.org/artist/(" + MBID.pattern + r")", preview.get("catalog_url", ""))
    if not match or preview.get("source") != "musicbrainz" or preview.get("type") != "artist":
        raise CatalogError("Invalid artist preview.")
    return match[1]


def artist_credit_contains(entity, mbid):
    credits = entity.get("artist-credit")
    return isinstance(credits, list) and any(
        isinstance(c, dict) and isinstance(c.get("artist"), dict) and c["artist"].get("id") == mbid
        for c in credits)


def artist_releases(preview, offset=0):
    """Browse exact credited editions, one bounded page at a time."""
    mbid = artist_id(preview)
    if type(offset) is not int or not 0 <= offset <= 10000:
        raise CatalogError("Invalid release page.")
    data = _catalog_json("release?" + urlencode({"artist": mbid, "inc": "artist-credits", "limit": 25,
                                                 "offset": offset, "fmt": "json"}), wait=True)
    count, releases = data.get("release-count"), data.get("releases")
    if (type(count) is not int or count < 0 or data.get("release-offset") != offset or
            not isinstance(releases, list) or len(releases) != min(25, max(0, count - offset))):
        raise CatalogError("Incomplete artist release page.")
    rows = []
    seen = set()
    for release in releases:
        if not isinstance(release, dict) or not artist_credit_contains(release, mbid):
            raise CatalogError("Release artist mismatch.")
        identifier = _id(release.get("id"))
        if identifier in seen:
            raise CatalogError("Duplicate release identifier.")
        seen.add(identifier)
        rows.append({"catalog_url": f"https://musicbrainz.org/release/{identifier}", "title": _text(release.get("title")),
                     "date": str(release.get("date") or "")[:10], "country": str(release.get("country") or "")[:10],
                     "disambiguation": str(release.get("disambiguation") or "")[:500]})
    next_offset = offset + len(rows)
    return {"catalog_url": preview["catalog_url"], "releases": rows, "release_count": count, "offset": offset,
            "next_offset": next_offset if next_offset < count and next_offset <= 10000 else None}


def catalog_manifest(preview, release_url=None):
    """Resolve an already validated preview to ordered metadata, never to audio URLs."""
    kind = preview.get("type")
    credited_artist = None
    if kind == "artist" and release_url is not None:
        credited_artist = artist_id(preview)
        preview = {**preview, "type": "album", "catalog_url": release_url, "canonical_url": release_url}
        kind = "album"
    target = {"track": "recording", "album": "release"}.get(kind)
    if not target:
        raise CatalogError("Track lists require an exact track or album link.")
    match = re.fullmatch(r"https://musicbrainz\.org/" + target + r"/(" + MBID.pattern + r")", preview.get("catalog_url", ""))
    if not match or preview.get("source") != "musicbrainz":
        raise CatalogError("Invalid catalog preview.")
    mbid = match[1]
    inc = "artist-credits+isrcs" if kind == "track" else "recordings+artist-credits+isrcs+media"
    data = _catalog_json(target + "/" + mbid + "?" + urlencode({"inc": inc, "fmt": "json"}), wait=True)
    if data.get("id") != mbid:
        raise CatalogError("Catalog identifier mismatch.")
    if credited_artist and not artist_credit_contains(data, credited_artist):
        raise CatalogError("Release artist mismatch.")
    if kind == "track":
        rows = [_row(data, data, None, None, None, 1)]
    else:
        album = _text(data.get("title"))
        media = data.get("media")
        if not isinstance(media, list) or not media:
            raise CatalogError("Release has no track list.")
        rows = []
        for disc, medium in enumerate(media, 1):
            if not isinstance(medium, dict) or medium.get("position") != disc:
                raise CatalogError("Incomplete or unordered release media.")
            tracks = medium.get("tracks")
            if not isinstance(tracks, list) or not tracks or medium.get("track-count") != len(tracks):
                raise CatalogError("Incomplete release track list.")
            for position, track in enumerate(tracks, 1):
                if not isinstance(track, dict) or track.get("position") != position or len(rows) >= 500:
                    raise CatalogError("Incomplete, unordered or oversized track list.")
                row = _row(track, track.get("recording"), disc, position, album, len(rows) + 1)
                row.update(album_artist=_artists(data), disc_count=len(media), tracks_count=len(tracks))
                date = data.get("date")
                if isinstance(date, str) and re.fullmatch(r"[0-9]{4}(?:-[0-9]{2}){0,2}", date):
                    row["date"] = date
                rows.append(row)
        if len({r["track_mbid"] for r in rows}) != len(rows):
            raise CatalogError("Duplicate release track identifier.")
    return {"source": "musicbrainz", "canonical_url": preview["canonical_url"], "catalog_url": preview["catalog_url"],
            "title": _text(data.get("title")), "tracks": rows, "track_count": len(rows)}
