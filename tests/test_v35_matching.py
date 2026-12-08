from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from track_matcher import score_candidate  # noqa: E402


def expected(**overrides):
    data = {
        "name": "Blinding Lights",
        "artists": ["The Weeknd"],
        "artist": "The Weeknd",
        "album_name": "After Hours",
        "duration": 200,
        "isrc": "USUG11904206",
        "explicit": False,
    }
    data.update(overrides)
    return data


def candidate(**overrides):
    data = {
        "name": "The Weeknd - Blinding Lights (Official Audio)",
        "artists": ["The Weeknd"],
        "author": "The Weeknd - Topic",
        "album": "After Hours",
        "duration": 200,
        "verified": True,
        "isrc_search": True,
        "source": "youtube-music",
        "explicit": False,
    }
    data.update(overrides)
    return data


def main() -> None:
    good = score_candidate(expected(), candidate())
    assert good["accepted"] and good["score"] >= 95

    # A plausible title is not enough: wrong versions must be rejected even if
    # artist and duration look perfect.
    assert not score_candidate(expected(), candidate(name="Blinding Lights (Live)", verified=False, isrc_search=False, source="youtube"))["accepted"]
    assert not score_candidate(expected(), candidate(name="Blinding Lights Remix", verified=False, isrc_search=False, source="youtube"))["accepted"]
    assert not score_candidate(expected(), candidate(name="Blinding Lights (Acoustic)", verified=False, isrc_search=False, source="youtube"))["accepted"]

    # Wrong artist and large duration drift are hard failures.
    assert not score_candidate(expected(), candidate(name="Blinding Lights", artists=[], author="Wrong Artist", verified=False, isrc_search=False, source="youtube"))["accepted"]
    assert not score_candidate(expected(), candidate(duration=209, verified=False, isrc_search=False, source="youtube"))["accepted"]

    # If Spotify itself names a version, the same marker is accepted; losing a
    # defining version is rejected.
    live_song = expected(name="Blinding Lights - Live", duration=204)
    live_candidate = candidate(name="Blinding Lights Live", duration=204, isrc_search=False)
    assert score_candidate(live_song, live_candidate)["accepted"]
    assert not score_candidate(live_song, candidate(name="Blinding Lights", duration=204, isrc_search=False))["accepted"]

    # Remaster years are part of the recording/version identity: a similarly
    # named remaster from another year is not silently accepted.
    remaster = expected(name="Example Song - 2011 Remaster", duration=200)
    assert score_candidate(remaster, candidate(name="Example Song - 2011 Remaster", duration=200, isrc_search=False))["accepted"]
    assert not score_candidate(remaster, candidate(name="Example Song - 2009 Remaster", duration=200, isrc_search=False))["accepted"]

    # Clean/explicit disagreement is penalized and cannot silently outrank an
    # otherwise equivalent exact result.
    exact = score_candidate(expected(explicit=True), candidate(explicit=True, isrc_search=False))
    mismatch = score_candidate(expected(explicit=True), candidate(explicit=False, isrc_search=False))
    assert exact["score"] > mismatch["score"]
    assert not mismatch["accepted"]

    # A source explicitly labelled clean must not replace an unqualified/explicit
    # Spotify recording merely because title, artist and duration are similar.
    assert not score_candidate(expected(explicit=True), candidate(name="Blinding Lights (Clean)", explicit=None, isrc_search=False))["accepted"]

    print("PASS: v3.5 strict title/artist/version/duration matching tests")


if __name__ == "__main__":
    main()
