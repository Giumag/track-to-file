"""Actual spotDL resolver and desktop manifest contract; synthetic API metadata only."""
import copy
from collections import OrderedDict
import os
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path
from unittest.mock import patch

ROOT = 'https://open.spotify.com/'


def deny_network(event, args):
    if event in {'socket.connect', 'socket.getaddrinfo', 'socket.gethostbyname',
                 'socket.gethostbyaddr', 'socket.sendto'}:
        raise RuntimeError('Network forbidden in runtime contract: ' + event)


class FixtureClient:
    """Only the official metadata API boundary is replaced; no provider clients."""

    def __init__(self):
        self.artist_meta = {'id': 'FixtureArtist', 'name': 'Fixture Artist', 'genres': ['fixture']}
        self.album_meta = dict(id='FixtureAlbum', name='Fixture Album', album_type='album',
                               artists=[self.artist_meta], release_date='2025-01-02',
                               total_tracks=2, label='Fixture', images=[], copyrights=[],
                               external_urls={'spotify': ROOT+'album/FixtureAlbum'})
        self.tracks = [dict(id=identifier, name=name, artists=[self.artist_meta],
                            album=dict(self.album_meta), duration_ms=2000, disc_number=1,
                            track_number=number, type='track', explicit=False,
                            external_ids={'isrc': f'USABC250000{number}'},
                            external_urls={'spotify': ROOT+'track/'+identifier})
                       for number, (identifier, name) in enumerate((('FixtureA', 'First'), ('FixtureB', 'Second')), 1)]
        self.album_meta['tracks'] = {'items': [{'disc_number': 1}, {'disc_number': 1}]}

    def track(self, url):
        return copy.deepcopy(next(t for t in self.tracks if url == t['external_urls']['spotify']))

    def artist(self, url):
        assert url in ('FixtureArtist', ROOT+'artist/FixtureArtist')
        return copy.deepcopy(self.artist_meta)

    def album(self, url):
        assert url in ('FixtureAlbum', ROOT+'album/FixtureAlbum')
        return copy.deepcopy(self.album_meta)

    def album_tracks(self, url):
        assert url == ROOT+'album/FixtureAlbum'
        return {'items': copy.deepcopy(self.tracks), 'next': None}

    def artist_albums(self, url, *, include_groups):
        assert url == ROOT+'artist/FixtureArtist' and include_groups == 'album,single,compilation'
        return {'items': [copy.deepcopy(self.album_meta)], 'next': None}

    def playlist(self, url):
        assert url == ROOT+'playlist/FixturePlaylist'
        return dict(name='Fixture Playlist', description='', external_urls={'spotify': url},
                    owner={'display_name': 'Fixture Artist'}, images=[])

    def playlist_items(self, url):
        assert url == ROOT+'playlist/FixturePlaylist'
        return {'items': [{'track': copy.deepcopy(self.tracks[i])} for i in (0, 1, 0)], 'next': None}


def main():
    sys.addaudithook(deny_network)
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    with tempfile.TemporaryDirectory(prefix='ttf-runtime-') as home, patch.dict(os.environ, {
            'HOME': home, 'USERPROFILE': home, 'XDG_CONFIG_HOME': home, 'XDG_CACHE_HOME': home}):
        import spotapi
        import app
        from SpotipyFree import Spotify as FreeSpotify
        from spotdl.utils import spotify as backend
        from spotdl.providers.audio import BandCamp, Piped, SoundCloud, YouTube, YouTubeMusic
        assert version('spotdl') == '4.6.0'
        assert version('spotipyfree') == '1.9.15' and version('spotapi') == '1.2.8'
        assert backend.FreeSpotify is FreeSpotify and spotapi.__file__
        assert all(cls.get_results for cls in (BandCamp, Piped, SoundCloud, YouTube, YouTubeMusic))
        fixture = FixtureClient()
        secret = 'fixture-only-not-a-real-credential'
        expected = {
            'track/FixtureA': ['FixtureA'],
            'album/FixtureAlbum': ['FixtureA', 'FixtureB'],
            'playlist/FixturePlaylist': ['FixtureA', 'FixtureB', 'FixtureA'],
            'artist/FixtureArtist': ['FixtureA', 'FixtureB'],
        }
        with patch.object(backend.SpotifyClient, '_instance', None), \
             patch.object(backend.SpotifyClient, '_use_official_api', False), \
             patch.object(backend, '_init_official_spotify_client', return_value=fixture) as init, \
             patch.object(backend, '_init_free_spotify_client', side_effect=AssertionError('Free client forbidden')) as free, \
             patch.object(app, '_spotdl_credentials', ('fixture-id', secret, '')), \
             patch.object(app, '_direct_catalog_cache', OrderedDict()), \
             patch.object(app, 'SESSION_TOKEN', 'ab'*32), \
             patch.object(app, 'DESKTOP_SPIKE', 'preview-catalog'), \
             patch.object(app, 'DESKTOP_PREVIEW_CATALOG', True), \
             patch.object(app, 'SPOTDL_OFFICIAL', True):
            client = app.app.test_client()
            base = f'http://127.0.0.1:{app.PORT}'
            headers = {app.SESSION_HEADER: 'ab'*32}
            for path, track_ids in expected.items():
                url = ROOT + path
                payload = {'url': url, 'manifest': True}
                assert client.post('/api/preview', json=payload, base_url=base).status_code == 403
                result = client.post('/api/preview', json=payload, base_url=base, headers=headers)
                assert result.status_code == 200, result.data
                manifest = result.json
                assert manifest['canonical_url'] == url
                assert manifest['entity_type'] == path.split('/')[0]
                assert manifest['track_count'] == len(track_ids)
                assert [row['url'] for row in manifest['tracks']] == [ROOT+'track/'+t for t in track_ids]
                assert [row['list_position'] for row in manifest['tracks']] == list(range(1, len(track_ids)+1))
                assert all(row['duration'] == 2 and row['year'] == 2025 and row['isrcs'] for row in manifest['tracks'])
                assert app.catalog_manifest_for_selection({'url': url, 'catalog_url': manifest['catalog_url']}) == manifest
                assert secret not in result.get_data(as_text=True)
                print('PASS: actual spotDL resolver and desktop manifest:', path.split('/')[0])
            assert init.call_count == 1 and init.call_args.kwargs['client_secret'] == secret
            assert init.call_args.kwargs['no_cache'] is True and not free.called
            assert backend.SpotifyClient.is_using_official_api()
        print('PASS: actual pinned runtime imports, five provider classes, official client selection; synthetic metadata, no live acquisition')


if __name__ == '__main__':
    main()
