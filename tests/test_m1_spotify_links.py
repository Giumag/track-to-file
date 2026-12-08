"""Offline redirect tests with urllib's actual opener/redirect processor and fake TLS transport."""
from email.message import Message
from io import BytesIO
from urllib.request import HTTPSHandler, ProxyHandler, Request, build_opener
from urllib.response import addinfourl
from unittest.mock import patch

from test_v35_helpers import app
import spotify_links as links

SHORT = 'https://spotify.link/demo'
MUSIC = 'https://open.spotify.com/intl-it/album/ABC123?si=demo'
OEMBED = 'https://open.spotify.com/oembed?url=fixture'


class Transport(HTTPSHandler):
    def __init__(self, routes):
        super().__init__()
        self.routes = routes
        self.seen = []
        self.responses = []

    def https_open(self, request):
        url = request.full_url
        self.seen.append(url)
        status, locations = self.routes[url]  # Any unexpected hop fails the test.
        headers = Message()
        for location in locations:
            headers.add_header('Location', location)
        response = addinfourl(BytesIO(b'{"title":"Synthetic fixture"}'), headers, url, status)
        response.msg = 'fixture'
        self.responses.append(response)
        return response


def simulate(routes, operation, *, rejected=False):
    transport = Transport(routes)
    with patch.object(links, 'build_opener', side_effect=lambda *handlers: build_opener(ProxyHandler({}), transport, *handlers)):
        try:
            result = operation()
        except links.SpotifyLinkError:
            assert rejected, transport.seen
            result = None
        else:
            assert not rejected, transport.seen
    assert all(r.closed for r in transport.responses), transport.seen
    return result, transport.seen


def preview():
    with links.open_oembed(Request(OEMBED)) as response:
        return response.read()


def main():
    for value in ('spotify:track:ABC123', 'SPOTIFY:ALBUM:ABC123', MUSIC,
                  'http://open.spotify.com:80/playlist/ABC123',
                  'https://www.spotify.com/artist/ABC123',
                  'https://open.spotify.com/embed/track/ABC123', SHORT):
        assert app.validate_spotify_input(value)[0], value
    assert app.resolve_spotify_url('SPOTIFY:ALBUM:ABC123') == 'https://open.spotify.com/album/ABC123'
    assert app.resolve_spotify_url('http://open.spotify.com:80/track/ABC123') == 'https://open.spotify.com/track/ABC123'
    for value in ('https://open.spotify.com:123/track/ABC', 'https://spotify.link:80/x',
                  'https://spotify.link:443@127.0.0.1/x', 'https://open.spotify.com@evil.invalid/track/A',
                  'https://open.spotify.com.evil.invalid/track/A', 'https://open.spotify.com./track/A',
                  'https://spotify.link\\@evil.invalid/x', 'https://spotify.link/a\nb',
                  'file:///etc/passwd', 'https://open.spotify.com/track',
                  'https://open.spotify.com/track/ABC/extra', 'https://open.spotify.com/episode/A'):
        assert not app.validate_spotify_input(value)[0], value
    result, seen = simulate({SHORT: (302, ['/second']), 'https://spotify.link/second': (307, [MUSIC])}, lambda: app.resolve_spotify_url(SHORT))
    assert result == MUSIC and seen == [SHORT, 'https://spotify.link/second']
    for target in ('http://open.spotify.com/track/A', 'https://127.0.0.1/track/A', 'https://[::1]/track/A',
                   '//169.254.169.254/latest/meta-data/', 'https://evil.invalid/x',
                   'https://open.spotify.com:444/track/A', 'https://spotify.link:443@evil.invalid/x',
                   'https://open.spotify.com.evil.invalid/track/A', 'file:///etc/passwd',
                   'https://open.spotify.com/episode/A', 'https://open.spotify.com/track/A\\foo'):
        # urllib itself can reject a disallowed redirect scheme before returning HTTPError;
        # it is still a rejected redirect and must never reach another transport.
        result, seen = simulate({SHORT: (302, [target])}, lambda: app.resolve_spotify_url(SHORT), rejected=True)
        assert seen == [SHORT], target
    for status, targets in ((200, []), (302, []), (302, [MUSIC, MUSIC]), (302, [SHORT])):
        _, seen = simulate({SHORT: (status, targets)}, lambda: app.resolve_spotify_url(SHORT), rejected=True)
        assert seen == [SHORT]
    chain = {f'https://spotify.link/{i}': (302, [f'/{i+1}']) for i in range(links.MAX_REDIRECTS)}
    _, seen = simulate(chain, lambda: app.resolve_spotify_url('https://spotify.link/0'), rejected=True)
    assert len(seen) == links.MAX_REDIRECTS
    moved = OEMBED + '&redirected=1'
    result, seen = simulate({OEMBED: (302, [moved]), moved: (200, [])}, preview)
    assert b'Synthetic fixture' in result and seen == [OEMBED, moved]
    for target in (MUSIC, SHORT, 'https://evil.invalid/oembed', 'http://open.spotify.com/oembed'):
        _, seen = simulate({OEMBED: (302, [target])}, preview, rejected=True)
        assert seen == [OEMBED]
    with patch.object(app, 'resolve_short_link', side_effect=links.SpotifyLinkError('blocked')) as resolver, patch.object(app.threading, 'Thread') as thread:
        app.preview_cache.clear()
        assert app.canonical_spotify_key(SHORT) == SHORT and resolver.call_count == 0
        with patch.object(app.request, 'get_json', return_value={'url': SHORT}), patch.object(app, 'normalize_destination_root', return_value=app.DOWNLOAD_ROOT):
            assert app.api_start()[1] == 400
            assert app.api_preview()[1] == 502
        thread.assert_not_called()
    print('PASS: strict Spotify authorities, redirect allowlist, bounded hops, oEmbed guard and failed-start isolation (fake transport)')


if __name__ == '__main__':
    main()
