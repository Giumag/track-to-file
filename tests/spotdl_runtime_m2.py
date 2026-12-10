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
             patch.object(app, '_spotdl_credentials', ('', '', '')), \
             patch.object(app, '_direct_catalog_cache', OrderedDict()), \
             patch.object(app, 'SESSION_TOKEN', 'ab'*32), \
             patch.object(app, 'DESKTOP_SPIKE', 'preview-catalog'), \
             patch.object(app, 'DESKTOP_PREVIEW_CATALOG', True), \
             patch.object(app, 'LOCAL_EXPORT_TOKEN', 'cd'*32), \
             patch.object(app, 'SPOTDL_OFFICIAL', False), \
             patch.object(app, 'DESKTOP_DEVELOPER_SPOTIFY', True):
            client = app.app.test_client()
            base = f'http://127.0.0.1:{app.PORT}'
            headers = {app.SESSION_HEADER: 'ab'*32}
            config_path = '/api/local-export/spotify-config'
            credentials = dict(client_id='fixture-id', client_secret=secret, access_token='')
            parent = {**headers, 'X-Track-To-File-Local-Export': 'cd'*32}
            with patch.object(app, 'DESKTOP_DEVELOPER_SPOTIFY', False):
                normal = client.get('/', base_url=base, headers=headers).get_data(as_text=True)
                assert 'id="spotifyConfig"' not in normal and 'id="spotdlUnavailable"' in normal
                assert client.post(config_path, json=credentials, base_url=base, headers=parent).status_code == 403
                assert not app.SPOTDL_OFFICIAL and init.call_count == 0
            assert 'spotifyConfig' in client.get('/', base_url=base, headers=headers).get_data(as_text=True)
            assert client.post(config_path, json=credentials, base_url=base).status_code == 403
            assert client.post(config_path, json=credentials, base_url=base, headers=headers).status_code == 403
            assert client.post(config_path, json={**credentials, 'client_secret': ''}, base_url=base, headers=parent).status_code == 400
            configured = client.post(config_path, json=credentials, base_url=base, headers=parent)
            assert configured.status_code == 200 and configured.json == {'ok': True}
            assert secret not in configured.get_data(as_text=True) and init.call_count == 0
            page = client.get('/', base_url=base, headers=headers).get_data(as_text=True)
            assert 'id="spotifyConfig"' not in page and secret not in page
            assert client.post(config_path, json=credentials, base_url=base, headers=parent).status_code == 409
            print('PASS: parent-only one-time Spotify setup, no network on setup, credentials not echoed')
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
            from spotipy.exceptions import SpotifyException
            from spotdl.utils import search
            for status in (400, 401, 403, 404, 429, 503):
                failure = SpotifyException(status, -1, secret)
                with patch.object(search, 'get_simple_songs', side_effect=failure):
                    result = client.post('/api/preview', json={'url': ROOT+'track/FixtureA', 'refresh': True},
                                         base_url=base, headers=headers)
                assert result.status_code == 502 and result.json['upstream_status'] == status, result.data
                assert f'HTTP {status}' in result.json['error'] and secret not in result.get_data(as_text=True)
            print('PASS: official Spotify service errors exposed safely without credentials or unofficial fallback')
            assert init.call_count == 1 and init.call_args.kwargs['client_secret'] == secret
            assert init.call_args.kwargs['no_cache'] is True and not free.called
            assert backend.SpotifyClient.is_using_official_api()
        print('PASS: actual pinned runtime imports, five provider classes, official client selection; synthetic metadata, no live acquisition')


def loopback_only(event, args):
    if event in {'socket.connect', 'socket.sendto'}:
        address = args[1]
        if isinstance(address, tuple) and address[0] not in {'127.0.0.1', '::1'}:
            raise RuntimeError('External network forbidden in audio fixture')
    if event in {'socket.getaddrinfo', 'socket.gethostbyname', 'socket.gethostbyaddr'}:
        if args[0] not in {None, 'localhost', '127.0.0.1', '::1'}:
            raise RuntimeError('External DNS forbidden in audio fixture')

def audio_fixture_client():
    fixture = FixtureClient()
    fixture.tracks[0]['name'] = 'Fixture tone'
    return fixture


def enable_cli_fixture():
    """Only in the test child: replace Spotify metadata and the unrelated YTM probe."""
    sys.addaudithook(loopback_only)
    from spotdl.utils import spotify as backend
    import importlib
    entry = importlib.import_module('spotdl.console.entry_point')
    backend._init_official_spotify_client = lambda **kwargs: audio_fixture_client()
    backend._init_free_spotify_client = lambda **kwargs: (_ for _ in ()).throw(AssertionError('Free client forbidden'))
    entry.check_ytmusic_connection = lambda: True


def desktop_worker_contract(app, root, source, good, requests):
    """Real Flask admission, original worker, actual CLI child and loopback audio."""
    import hashlib
    import time
    from mutagen.id3 import ID3
    from mutagen.mp3 import MP3
    from spotdl.utils import spotify as backend

    destination = root / 'selected music'
    destination.mkdir()
    data = root / 'desktop-data'
    jobs_root = data / 'jobs'
    jobs_root.mkdir(parents=True)
    credentials = ('fixture-id', 'fixture-secret', '')
    session, parent = 'ab' * 32, 'cd' * 32
    auth = {app.SESSION_HEADER: session}
    parent_auth = {**auth, 'X-Track-To-File-Local-Export': parent}
    url = ROOT + 'track/FixtureA'
    payload = dict(url=url, destination_root=str(destination.resolve()), layout='flat', bitrate='192k')
    original = hashlib.sha256(source.read_bytes()).hexdigest()
    unrelated = destination / 'keep.txt'
    unrelated.write_text('leave me alone', encoding='utf-8')
    # Prepend test-only boundary replacements to the *unchanged* production bootstrap.
    bootstrap = ('import sys; sys.dont_write_bytecode = True; sys.path.insert(0, '
                 + repr(str(Path(__file__).resolve().parent))
                 + '); from spotdl_runtime_m2 import enable_cli_fixture; enable_cli_fixture()\n'
                 + app.OFFICIAL_CLI_BOOTSTRAP)
    with patch.multiple(app, DESKTOP_SPIKE='preview-catalog', DESKTOP_PREVIEW_CATALOG=True,
                        SESSION_TOKEN=session, LOCAL_EXPORT_TOKEN=parent, SPOTDL_OFFICIAL=True,
                        _spotdl_credentials=credentials, OFFICIAL_CLI_BOOTSTRAP=bootstrap,
                        _direct_catalog_cache=OrderedDict(), DATA_ROOT=data, RUNTIME_ROOT=data,
                        JOBS_ROOT=jobs_root, INDEX_PATH=data / 'index.json', DOWNLOAD_ROOT=data / 'downloads',
                        PROVIDER_WORK=root, jobs={}, exports={}, processes={}, desktop_export_closing=False), \
         patch.object(backend.SpotifyClient, '_instance', None), \
         patch.object(backend.SpotifyClient, '_use_official_api', False), \
         patch.object(backend, '_init_official_spotify_client', return_value=audio_fixture_client()), \
         patch.object(backend, '_init_free_spotify_client', side_effect=AssertionError('Free client forbidden')), \
         patch.object(app, '_provider_results', return_value=[good]):
        client = app.app.test_client()
        base = f'http://127.0.0.1:{app.PORT}'
        assert client.post('/api/start', json=payload, base_url=base, headers=auth).status_code == 403

        def download():
            response = client.post('/api/start', json=payload, base_url=base, headers=parent_auth)
            assert response.status_code == 200, response.get_data(as_text=True)
            job_id = response.json['job_id']
            deadline = time.monotonic() + 120
            while time.monotonic() < deadline:
                status = client.get('/api/status/' + job_id, base_url=base, headers=auth)
                assert status.status_code == 200, status.get_data(as_text=True)
                job = app.safe_job(job_id)
                if job['status'] not in app.RUNNING_STATUSES:
                    assert job['status'] == 'done' and job['present_count'] == 1, list(job['logs'])
                    assert len(job['files']) == 1, job['files']
                    return job['files'][0]
                time.sleep(0.1)
            app.terminate_job_process(job_id)
            raise AssertionError('Original worker timed out')

        # A denied official catalog must stop before CLI/provider acquisition.
        from spotipy.exceptions import SpotifyException
        from spotdl.utils import search
        with patch.object(search, 'get_simple_songs', side_effect=SpotifyException(403, -1, credentials[1])), \
             patch.object(app, 'run_process') as denied_cli:
            response = client.post('/api/start', json=payload, base_url=base, headers=parent_auth)
            assert response.status_code == 200
            denied_id = response.json['job_id']
            deadline = time.monotonic() + 10
            while app.safe_job(denied_id)['status'] in app.RUNNING_STATUSES and time.monotonic() < deadline:
                time.sleep(0.05)
            denied = app.safe_job(denied_id)
            assert denied['status'] == 'error', denied['status']
            assert 'HTTP 403' in ' '.join(denied['logs']) and credentials[1] not in ' '.join(denied['logs'])
            denied_cli.assert_not_called()
            assert not list(destination.glob('*.mp3'))
        print('PASS: original desktop job stops on Spotify HTTP 403 before CLI or audio acquisition')
        before = len(requests)
        output = download()
        assert output.parent == destination.resolve() and output.is_file(), output
        assert requests[before:] and set(requests[before:]) == {'/' + source.name}, requests
        tags = ID3(output)
        assert tags['TIT2'].text[0] == 'Fixture tone' and tags['WOAS'].url == url
        assert tags['TSRC'].text[0] == 'USABC2500001'
        media = MP3(output)
        assert 1.8 < media.info.length < 2.3 and abs(media.info.bitrate - 192000) <= 1000
        digest = hashlib.sha256(output.read_bytes()).hexdigest()
        before = len(requests)
        assert download() == output and len(requests) == before
        assert hashlib.sha256(output.read_bytes()).hexdigest() == digest
        assert hashlib.sha256(source.read_bytes()).hexdigest() == original
        assert unrelated.read_text(encoding='utf-8') == 'leave me alone'
        assert len(list(destination.glob('*.mp3'))) == 1
    print('PASS: parent admission -> original run_spotdl -> actual CLI save/download -> selected MP3, tags, repeated download without overwrite (controlled metadata and audio)')


def audio_contract():
    """Use actual spotDL/yt-dlp/FFmpeg on controlled WAV or Opus/WebM audio."""
    import hashlib
    import math
    import shutil
    import struct
    import subprocess
    import threading
    import wave
    from functools import partial
    from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

    sys.addaudithook(loopback_only)
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    ffmpeg = shutil.which('ffmpeg')
    assert ffmpeg, 'FFmpeg must be available in the tested runtime'
    with tempfile.TemporaryDirectory(prefix='ttf-spotdl-audio-') as home, patch.dict(os.environ, {
            'HOME': home, 'USERPROFILE': home, 'XDG_CONFIG_HOME': home, 'XDG_CACHE_HOME': home,
            'NO_PROXY': '127.0.0.1,localhost', 'no_proxy': '127.0.0.1,localhost'}):
        import app
        from mutagen.id3 import ID3
        from mutagen.mp3 import MP3
        from spotdl.download.downloader import Downloader
        from spotdl.types.result import Result
        from spotdl.types.song import Song

        root = Path(home)
        public = root / 'fixture'
        public.mkdir()
        source = public / 'tone.wav'
        with wave.open(str(source), 'wb') as audio:
            audio.setparams((1, 2, 44100, 0, 'NONE', 'not compressed'))
            audio.writeframes(b''.join(struct.pack('<h', int(5000 * math.sin(2 * math.pi * 440 * i / 44100)))
                                       for i in range(88200)))
        if '--webm-fixture' in sys.argv:
            encoded = public / 'tone.webm'
            subprocess.run([ffmpeg, '-nostdin', '-v', 'error', '-i', str(source),
                            '-c:a', 'libopus', '-b:a', '96k', str(encoded)], check=True)
            source = encoded
        original = hashlib.sha256(source.read_bytes()).hexdigest()
        requests = []

        class Handler(SimpleHTTPRequestHandler):
            def do_GET(self):
                requests.append(self.path)
                super().do_GET()

            def log_message(self, *_args):
                pass

        with ThreadingHTTPServer(('127.0.0.1', 0), partial(Handler, directory=public)) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            downloader = None
            try:
                url = f'http://127.0.0.1:{server.server_port}/{source.name}'
                song = Song.from_missing_data(name='Fixture tone', artist='Fixture Artist', artists=['Fixture Artist'],
                    genres=['fixture'], album_id='FixtureAlbum', album_name='Fixture Album', album_artist='Fixture Artist',
                    album_type='album', duration=2, year=2025, date='2025-01-02', disc_number=1, disc_count=1,
                    track_number=1, tracks_count=1, song_id='FixtureA', url=ROOT+'track/FixtureA',
                    isrc='USABC2500001', explicit=False, publisher='Fixture')
                good = Result(source='youtube-music', url=url, verified=True, name=song.name, duration=2,
                              author=song.artist, artists=tuple(song.artists), result_id='local-fixture',
                              isrc_search=True, explicit=False, album=song.album_name)
                bad = Result(**{**good.json, 'url': url+'?wrong-duration', 'duration': 60})
                with patch.object(app, '_provider_results', return_value=[bad, good]):
                    match = app.resolve_song_candidates(song.json, quick=True)
                    assert match['deferred'] and [c['url'] for c in match['candidates']] == [url]
                    rescue = app.resolve_song_candidates(song.json, exclude_sources={url})
                    assert not rescue['candidates'], rescue
                rows = app.resolved_manifest_rows([song.json], {song.url: match}, 0)
                assert len(rows) == 1 and rows[0]['download_url'] == url
                resolved = Song.from_dict(rows[0])
                downloader = Downloader(settings={
                    'audio_providers': ['youtube'], 'lyrics_providers': [], 'ffmpeg': ffmpeg,
                    'format': 'mp3', 'bitrate': '192k', 'output': str(root / 'output' / '{title}.{output-ext}'),
                    'overwrite': 'skip', 'skip_album_art': True, 'simple_tui': True, 'threads': 1,
                    'scan_for_songs': False, 'fetch_albums': False, 'sponsor_block': False, 'generate_lrc': False})
                _, output = downloader.search_and_download(resolved)
                assert output is not None and output.is_file(), downloader.errors
                assert requests and set(requests) == {'/' + source.name}, requests
                tags = ID3(output)
                assert tags['TIT2'].text[0] == song.name and tags['WOAS'].url == song.url
                assert tags['TSRC'].text[0] == song.isrc
                media = MP3(output)
                assert 1.8 < media.info.length < 2.3 and abs(media.info.bitrate - 192000) <= 1000
                output_hash = hashlib.sha256(output.read_bytes()).hexdigest()
                before = len(requests)
                _, reused = downloader.search_and_download(resolved)
                assert reused == output and len(requests) == before
                assert hashlib.sha256(output.read_bytes()).hexdigest() == output_hash
                assert hashlib.sha256(source.read_bytes()).hexdigest() == original
                print('PASS: original v3.7 matcher and resolved manifest -> actual spotDL/yt-dlp loopback download, FFmpeg MP3, tags, skip and source preservation')
                desktop_worker_contract(app, root, source, good, requests)
                print('PASS: original desktop acquisition fixture container:', source.suffix)
            finally:
                if downloader is not None:
                    downloader.loop.close()
                server.shutdown()
                thread.join(timeout=5)


if __name__ == '__main__':
    if '--audio-contract' in sys.argv:
        audio_contract()
    else:
        main()
