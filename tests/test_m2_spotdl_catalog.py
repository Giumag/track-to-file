"""Direct-link spotDL contract: offline upstream double and authenticated Flask route."""
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import spotdl_catalog as adapter

ROOT = 'https://open.spotify.com/'
SECRET = 'fixture-secret-not-a-real-credential'


def rows(kind):
    url = ROOT + kind + '/Fixture'
    row = dict(url=ROOT+'track/Fixture', name='First', artists=['Artist'],
               album_artist='Artist', album_name='Album', duration=1, year='2025',
               track_number=1, disc_number=1, tracks_count=2, isrc='USABC2500001')
    if kind == 'track':
        return [row]
    return [dict(row, list_url=url, list_name='Collection', list_length=2, list_position=1),
            dict(row, list_url=url, list_name='Collection', list_length=2, list_position=2)]


def reject(call):
    try:
        call()
    except ValueError as exc:
        assert SECRET not in str(exc)
    else:
        raise AssertionError('Invalid or unauthorized request accepted')


def adapter_test():
    class Client:
        _instance = None
        official = False
        @classmethod
        def init(cls, **kw):
            assert kw == dict(client_id='fixture-id', client_secret=SECRET, auth_token=None,
                              use_official_api=True, no_cache=True, max_retries=1)
            cls._instance = object()
            cls.official = True
        @classmethod
        def is_using_official_api(cls):
            return cls.official
    spotify = ModuleType('spotdl.utils.spotify')
    spotify.SpotifyClient = Client
    search = ModuleType('spotdl.utils.search')
    search.get_simple_songs = lambda queries: [SimpleNamespace(json=row) for row in rows(queries[0].split('/')[-2])]
    search.reinit_song = lambda song: song
    with patch.dict(sys.modules, {'spotdl.utils.spotify': spotify, 'spotdl.utils.search': search}), patch.object(adapter, 'version', return_value='4.6.0'):
        for kind in ('track', 'album', 'playlist', 'artist'):
            result = adapter.resolve_rows(ROOT + kind + '/Fixture', 'fixture-id', SECRET)
            assert result[0]['year'] == 2025 and len(result) == (1 if kind == 'track' else 2)
        reject(lambda: adapter.resolve_rows('https://invalid.example/track/Fixture', 'fixture-id', SECRET))
        reject(lambda: adapter.resolve_rows(ROOT+'track/Fixture', '', SECRET))
        Client.official = False
        reject(lambda: adapter.resolve_rows(ROOT+'track/Fixture', 'fixture-id', SECRET))
        Client.official = True
        with patch.object(search, 'get_simple_songs', side_effect=RuntimeError(SECRET)):
            reject(lambda: adapter.resolve_rows(ROOT+'track/Fixture', 'fixture-id', SECRET))
        with patch.object(adapter, 'version', return_value='4.5.2'):
            reject(lambda: adapter.resolve_rows(ROOT+'track/Fixture', 'fixture-id', SECRET))
    print('PASS: spotDL adapter four entity types, explicit official mode, version, credential and failure checks (upstream double)')


def route_test():
    import app
    from collections import OrderedDict
    import musicbrainz_preview as mb
    token = 'ab'*32
    headers = {app.SESSION_HEADER: token}
    base = f'http://127.0.0.1:{app.PORT}'
    def lookup(url, *args):
        return [dict(row, year=2025) for row in rows(url.split('/')[-2])]
    with patch.object(app, 'SESSION_TOKEN', token), patch.object(app, 'DESKTOP_SPIKE', 'preview-catalog'), patch.object(app, 'DESKTOP_PREVIEW_CATALOG', True), patch.object(app, 'SPOTDL_OFFICIAL', True), patch.object(app, '_spotdl_credentials', ('fixture-id', SECRET, '')), patch.object(app, '_direct_catalog_cache', OrderedDict()), patch.object(adapter, 'resolve_rows', side_effect=lookup) as resolve, patch.object(mb, 'catalog_preview', side_effect=AssertionError('No fallback')):
        client = app.app.test_client()
        for kind in ('track', 'album', 'playlist', 'artist'):
            url = ROOT + kind + '/Fixture'
            payload = {'url': url}
            assert client.post('/api/preview', json=payload, base_url=base).status_code == 403
            response = client.post('/api/preview', json=payload, headers=headers, base_url=base)
            assert response.status_code == 200 and response.json['type'] == kind, response.data
            expected = response.json['catalog_url']
            response = client.post('/api/preview', json={**payload, 'manifest': True}, headers=headers, base_url=base)
            assert response.status_code == 200 and response.json['catalog_url'] == expected, response.data
            assert response.json['track_count'] == (1 if kind == 'track' else 2)
            assert app.catalog_manifest_for_selection({**payload, 'catalog_url': expected}) == response.json
            reject(lambda: app.catalog_manifest_for_selection({**payload, 'catalog_url': 'wrong'}))
            with patch('commons_audio.discover', return_value={'recordings': 1, 'limited': False, 'candidates': []}) as discover:
                result = client.post('/api/preview', json={**payload, 'catalog_url': expected, 'discover': True}, headers=headers, base_url=base)
                assert result.status_code == 200 and result.json['catalog_url'] == expected, result.data
                assert discover.call_args.args[0]['source'] == 'spotdl'
                assert client.post('/api/preview', json={**payload, 'catalog_url': 'wrong', 'discover': True}, headers=headers, base_url=base).status_code == 422
                assert discover.call_count == 1
            assert SECRET not in response.get_data(as_text=True)
        assert resolve.call_count == 4
        url = ROOT+'playlist/Fixture'
        resolve.side_effect = lambda *a: [dict(rows('playlist')[0], list_length=2, year=2025)]
        response = client.post('/api/preview', json={'url': url, 'manifest': True, 'refresh': True}, headers=headers, base_url=base)
        assert response.status_code != 200
    print('PASS: authenticated direct spotDL preview, cached lists, identity, partial list rejection and authorized discovery identity (mock catalog)')


if __name__ == '__main__':
    adapter_test()
    if '--adapter-only' not in sys.argv:
        route_test()
