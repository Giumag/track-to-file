from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from typing import Any

MEDIA_NOISE = {
    "official", "audio", "video", "lyrics", "lyric", "visualizer", "visualiser",
    "hd", "4k", "hq", "music", "youtube", "provided", "topic",
}

VERSION_MARKERS = {
    "live": ("live", "concert"),
    "remix": ("remix", "mix"),
    "remaster": ("remaster", "remastered"),
    "acoustic": ("acoustic", "unplugged"),
    "instrumental": ("instrumental", "karaoke"),
    "cover": ("cover",),
    "sped_up": ("sped up", "speed up", "spedup"),
    "slowed": ("slowed", "slow reverb", "slowed reverb"),
    "reverb": ("reverb", "reverbed"),
    "nightcore": ("nightcore",),
    "bass_boosted": ("bass boosted", "bassboosted"),
    "8d": ("8d", "8d audio"),
    "radio_edit": ("radio edit", "radio version"),
    "edit": ("edit", "single edit"),
    "extended": ("extended", "extended mix"),
    "demo": ("demo",),
    "mono": ("mono", "mono version"),
    "stereo": ("stereo", "stereo version"),
    "clean": ("clean", "clean version"),
}

STRICT_MISSING_MARKERS = {
    "live", "remix", "acoustic", "instrumental", "cover", "sped_up", "slowed",
    "nightcore", "bass_boosted", "8d", "radio_edit", "edit", "extended", "demo",
    "mono", "stereo", "clean",
}

SOURCE_BONUS = {
    "youtube-music": 4.0,
    "youtubemusic": 4.0,
    "piped": 3.0,
    "bandcamp": 2.0,
    "soundcloud": 1.0,
    "youtube": 0.0,
}


def normalize_text(value: Any) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.casefold().replace("&", " and ")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def compact_text(value: Any) -> str:
    return normalize_text(value).replace(" ", "")


def similarity(left: Any, right: Any) -> float:
    a = normalize_text(left)
    b = normalize_text(right)
    if not a or not b:
        return 0.0
    ratio = SequenceMatcher(None, a, b).ratio() * 100.0
    a_tokens = set(a.split())
    b_tokens = set(b.split())
    if not a_tokens or not b_tokens:
        return ratio
    overlap = len(a_tokens & b_tokens) / max(1, min(len(a_tokens), len(b_tokens))) * 100.0
    return max(ratio, overlap * 0.96)


def _remove_artist_prefix(title: str, artists: list[str]) -> str:
    normalized_title = normalize_text(title)
    for artist in artists:
        artist_norm = normalize_text(artist)
        if artist_norm and normalized_title.startswith(artist_norm + " "):
            return normalized_title[len(artist_norm):].strip()
    return normalized_title


def _clean_candidate_title(title: str, artists: list[str]) -> str:
    text = _remove_artist_prefix(title, artists)
    tokens = [token for token in text.split() if token not in MEDIA_NOISE]
    # Common channel/video suffixes do not describe a different recording.
    while tokens and tokens[-1] in MEDIA_NOISE:
        tokens.pop()
    return " ".join(tokens)


def version_markers(title: Any, artists: list[str] | None = None) -> set[str]:
    text = _remove_artist_prefix(str(title or ""), artists or [])
    found: set[str] = set()
    for marker, phrases in VERSION_MARKERS.items():
        for phrase in phrases:
            phrase_norm = normalize_text(phrase)
            if re.search(rf"(?:^|\s){re.escape(phrase_norm)}(?:\s|$)", text):
                found.add(marker)
                break
    return found


def _channel_artist(value: Any) -> str:
    text = normalize_text(value)
    text = re.sub(r"\btopic\b", "", text)
    text = re.sub(r"\bofficial\b", "", text)
    text = re.sub(r"\bvevo\b", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _artist_score(expected: list[str], candidate: dict[str, Any]) -> float:
    if not expected:
        return 100.0

    names: list[str] = []
    raw_artists = candidate.get("artists") or []
    if isinstance(raw_artists, str):
        raw_artists = [raw_artists]
    for value in raw_artists:
        if value:
            names.append(_channel_artist(value))
    if candidate.get("author"):
        names.append(_channel_artist(candidate["author"]))

    title_norm = normalize_text(candidate.get("name"))
    expected_norm = [_channel_artist(value) for value in expected if value]
    expected_norm = [value for value in expected_norm if value]
    if not expected_norm:
        return 100.0

    scores: list[float] = []
    for artist in expected_norm:
        best = max((similarity(artist, name) for name in names if name), default=0.0)
        if artist and artist in title_norm:
            best = max(best, 88.0)
        scores.append(best)

    primary = scores[0] if scores else 0.0
    if len(scores) == 1:
        return primary
    # Primary artist is essential; featured artists are useful but some official
    # uploads do not repeat every guest in the channel field.
    guests = sum(scores[1:]) / len(scores[1:])
    return primary * 0.72 + guests * 0.28


def _duration_score(expected: Any, candidate: Any) -> tuple[float, float | None]:
    try:
        expected_f = float(expected)
        candidate_f = float(candidate)
    except (TypeError, ValueError):
        return 55.0, None
    if expected_f <= 0 or candidate_f <= 0:
        return 55.0, None
    diff = abs(expected_f - candidate_f)
    if diff <= 2.0:
        return 100.0, diff
    if diff <= 4.0:
        return 96.0, diff
    if diff <= 6.0:
        return 88.0, diff
    if diff <= 8.0:
        return 76.0, diff
    if diff <= 12.0:
        return 52.0, diff
    return 0.0, diff


def score_candidate(song: dict[str, Any], candidate: dict[str, Any]) -> dict[str, Any]:
    expected_title = str(song.get("name") or "")
    expected_artists = [str(v) for v in (song.get("artists") or []) if v]
    if not expected_artists and song.get("artist"):
        expected_artists = [str(song["artist"])]

    candidate_title = str(candidate.get("name") or "")
    clean_title = _clean_candidate_title(candidate_title, expected_artists)
    title_score = max(
        similarity(expected_title, candidate_title),
        similarity(expected_title, clean_title),
    )
    artist_score = _artist_score(expected_artists, candidate)
    duration_score, duration_diff = _duration_score(song.get("duration"), candidate.get("duration"))

    album_expected = str(song.get("album_name") or "")
    album_candidate = str(candidate.get("album") or "")
    album_score = similarity(album_expected, album_candidate) if album_candidate else 70.0

    expected_markers = version_markers(expected_title, expected_artists)
    candidate_markers = version_markers(clean_title)
    extra_markers = sorted(candidate_markers - expected_markers)
    missing_markers = sorted((expected_markers - candidate_markers) & STRICT_MISSING_MARKERS)
    expected_version_years = set(re.findall(r"\b(?:19|20)\d{2}\b", normalize_text(expected_title))) if expected_markers else set()
    candidate_version_years = set(re.findall(r"\b(?:19|20)\d{2}\b", normalize_text(candidate_title))) if candidate_markers else set()

    reasons: list[str] = []
    accepted = True
    if extra_markers:
        accepted = False
        reasons.append("versione diversa: " + ", ".join(extra_markers))
    if missing_markers:
        accepted = False
        reasons.append("manca la versione Spotify: " + ", ".join(missing_markers))
    if expected_version_years and expected_version_years != candidate_version_years:
        accepted = False
        reasons.append(
            "anno/versione differente: Spotify "
            + ", ".join(sorted(expected_version_years))
            + " vs sorgente "
            + (", ".join(sorted(candidate_version_years)) or "non indicato")
        )
    if title_score < 74.0:
        accepted = False
        reasons.append(f"titolo poco compatibile ({title_score:.0f})")
    if artist_score < 58.0:
        accepted = False
        reasons.append(f"artista poco compatibile ({artist_score:.0f})")
    if duration_diff is not None and duration_diff > 8.0:
        accepted = False
        reasons.append(f"durata differente di {duration_diff:.0f}s")

    verified = bool(candidate.get("verified"))
    isrc_search = bool(candidate.get("isrc_search")) and bool(song.get("isrc"))
    source = normalize_text(candidate.get("source")).replace(" ", "-")

    score = (
        title_score * 0.40
        + artist_score * 0.25
        + duration_score * 0.25
        + album_score * 0.10
        + (5.0 if verified else 0.0)
        + (6.0 if isrc_search else 0.0)
        + SOURCE_BONUS.get(source, 0.0)
    )
    score = min(100.0, score)

    # Generic uploads need a stronger threshold than verified music-catalog hits.
    threshold = 79.0 if verified else 87.0
    if isrc_search and verified:
        threshold = 76.0
    if source in {"soundcloud", "bandcamp"} and not verified:
        threshold = 90.0

    explicit_expected = song.get("explicit")
    explicit_candidate = candidate.get("explicit")
    if isinstance(explicit_expected, bool) and isinstance(explicit_candidate, bool):
        if explicit_expected != explicit_candidate:
            accepted = False
            score -= 10.0
            reasons.append("versione explicit/clean non coincidente")

    if score < threshold:
        accepted = False
        reasons.append(f"confidenza {score:.0f} < {threshold:.0f}")

    return {
        "accepted": accepted,
        "score": round(max(0.0, score), 2),
        "threshold": threshold,
        "title_score": round(title_score, 2),
        "artist_score": round(artist_score, 2),
        "duration_score": round(duration_score, 2),
        "duration_diff": None if duration_diff is None else round(duration_diff, 2),
        "album_score": round(album_score, 2),
        "expected_markers": sorted(expected_markers),
        "candidate_markers": sorted(candidate_markers),
        "reasons": reasons,
    }
