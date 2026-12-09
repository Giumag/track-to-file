"""Mock provider transport with real generated audio, worker and FFmpeg."""
import hashlib
import io
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError
from urllib.parse import parse_qs, urlsplit

from test_m2_catalog_export import app, fixture, row, FIRST, URL, CATALOG
from mutagen import File
from mutagen.id3 import ID3, WOAS
import commons_audio as commons

PAGE = 'https://commons.wikimedia.org/wiki/File:Fixture.mp3'
MEDIA = 'https://upload.wikimedia.org/wikipedia/commons/a/ab/Fixture.mp3'
LICENSE = 'https://creativecommons.org/publicdomain/zero/1.0/'


def response(audio, **overrides):
    info = dict(url=MEDIA, size=len(audio), sha1=hashlib.sha1(audio).hexdigest(), mime='audio/mpeg',
                extmetadata={'LicenseUrl': {'value': LICENSE}, 'LicenseShortName': {'value': 'CC0'}})
    info.update(overrides)
    return json.dumps({'query': {'pages': [{'ns': 6, 'title': 'File:Fixture.mp3', 'imageinfo': [info]}]}}).encode()


def transport(metadata, audio):
    def open_url(url):
        if url.startswith('https://commons.wikimedia.org/w/api.php?'):
            assert parse_qs(urlsplit(url).query)['titles'] == ['File:Fixture.mp3']
            return io.BytesIO(metadata)
        assert url == MEDIA
        return io.BytesIO(audio)
    return open_url


def discovery():
    manifest = {'tracks': [row(FIRST, 'First', 'USABC2300001'), row(FIRST, 'Repeat', 'USABC2300001')]}
    good = json.loads(response(b'audio'))['query']['pages'][0]
    bad = {**good, 'imageinfo': [{**good['imageinfo'][0], 'extmetadata': {}}]}
    malicious = {**good, 'imageinfo': [{**good['imageinfo'][0], 'url': 'https://evil.invalid/Fixture.mp3'}]}
    payload = {'query': {'pages': [good, bad, malicious, {'ns': 0, 'title': 'Not a file'}]}, 'continue': {'gsroffset': 20}}
    with patch.object(commons, '_open', return_value=io.BytesIO(json.dumps(payload).encode())) as fetch:
        result = commons.discover(manifest)
        assert fetch.call_count == 1
        query = parse_qs(urlsplit(fetch.call_args.args[0]).query)
        assert urlsplit(fetch.call_args.args[0]).netloc == 'commons.wikimedia.org'
        assert query['generator'] == ['search'] and query['gsrnamespace'] == ['6'] and query['gsrlimit'] == ['20']
        assert query['gsrsearch'] == [f'"{FIRST}" OR "USABC2300001"']
        assert result == {'recordings': 1, 'limited': True, 'candidates': [{'title': 'Fixture.mp3', 'page': PAGE, 'bytes': 5, 'license': LICENSE}]}
    with patch.object(commons, '_open', return_value=io.BytesIO(b'{"batchcomplete":true}')):
        assert commons.discover(manifest)['candidates'] == []
    with patch.object(commons, '_open', return_value=io.BytesIO(b'{"error":{"code":"badsearch"}}')):
        try:
            commons.discover(manifest)
        except ValueError:
            pass
        else:
            raise AssertionError('Provider error misreported as empty results')
    for invalid in [[], [row('" OR evil', 'Invalid', 'USABC2300001')], [row(FIRST, 'Invalid', 'INVALID')],
                    [row(f'{i:08x}-1234-1234-1234-123456789abc', 'Track', 'USABC2300001') for i in range(21)]]:
        with patch.object(commons, '_open', side_effect=AssertionError('Network forbidden')):
            try:
                commons.discover({'tracks': invalid})
            except ValueError:
                pass
            else:
                raise AssertionError('Accepted invalid discovery manifest')
    print('PASS: bounded identifier discovery, deduplication, CC0/origin filtering, no audio downloads, empty/error distinction and invalid inputs')
    if '--unit-only' not in sys.argv:
        discovery_route(manifest, good)


def spotdl_online():
    track = 'https://open.spotify.com/track/Fixture123'
    code = 'USABC2300001'
    manifest = dict(source='spotdl', tracks=[
        dict(url=track, name=name, artists=['Artist'], album_name='Album',
             isrcs=[code], duration=1, list_position=position)
        for position, name in enumerate(('First', 'Repeat'), 1)])
    with patch.object(commons, '_open', return_value=io.BytesIO(b'{"batchcomplete":true}')) as fetch:
        assert commons.discover(manifest) == dict(candidates=[], recordings=1, limited=False)
        assert parse_qs(urlsplit(fetch.call_args.args[0]).query)['gsrsearch'] == ['"USABC2300001"']
    for row_data in (dict(manifest['tracks'][0], isrcs=[]),
                     dict(manifest['tracks'][0], url='https://invalid.example/track/Fixture'),
                     dict(manifest['tracks'][0], isrcs=['INVALID'])):
        with patch.object(commons, '_open', side_effect=AssertionError('Network forbidden')):
            try:
                commons.discover(dict(source='spotdl', tracks=[row_data]))
            except ValueError:
                pass
            else:
                raise AssertionError('Invalid discovery manifest accepted')
    ffmpeg = shutil.which('ffmpeg')
    assert ffmpeg
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        job = app.LOCAL_EXPORT_JOB
        payload = dict(commons_urls=[PAGE], url=URL, catalog_url='spotdl-manifest:'+'a'*64, format='flac')
        for label, source_code, expected in (('valid', code, 'done'),
                                             ('wrong', 'USABC2300002', 'error'),
                                             ('url-only', None, 'error')):
            source = root / (label + '.mp3')
            fixture(source, ffmpeg, isrc=source_code)
            tags = ID3(source)
            tags.add(WOAS(url=track))
            tags.save(source)
            audio = source.read_bytes()
            folder = root / label
            folder.mkdir()
            app.exports[job] = dict(status='running', format='flac', folder=str(folder), total=1,
                                    completed=0, errors=[], current='Acquiring Commons audio')
            with patch.object(app, 'catalog_manifest_for_selection', return_value=manifest), patch.object(commons, '_open', side_effect=transport(response(audio), audio)):
                app.run_catalog_online_export(payload, folder, 'flac', ffmpeg)
            assert app.exports[job]['status'] == expected, app.exports[job]
            if expected == 'done':
                outputs = sorted(folder.glob('*.flac'))
                assert [p.name for p in outputs] == ['001 - First.flac', '002 - Repeat.flac']
                assert [File(p).tags['SPOTIFY_URL'][0] for p in outputs] == [track, track]
                assert [File(p).tags['title'][0] for p in outputs] == ['First', 'Repeat']
                assert json.loads((folder / 'sources.json').read_text())['sources'][0]['sha256'] == hashlib.sha256(audio).hexdigest()
            else:
                assert not list(folder.iterdir())
            assert source.read_bytes() == audio
    print('PASS: spotDL ISRC-only discovery, authorized CC0 acquisition and ordered repeated audio, conflicting or missing ISRC refusal (mocked transport)')


def discovery_route(manifest, page):
    token = 'ab' * 32
    manifest = {**manifest, 'catalog_url': CATALOG}
    payload = {'url': URL, 'catalog_url': CATALOG, 'discover': True}
    with patch.object(app, 'SESSION_TOKEN', token), patch.object(app, 'DESKTOP_SPIKE', 'preview-catalog'), \
         patch.object(app, 'DESKTOP_PREVIEW_CATALOG', True), \
         patch.object(app, 'fetch_spotify_preview', return_value={'catalog_url': CATALOG}), \
         patch('musicbrainz_preview.catalog_manifest', return_value=manifest), \
         patch.object(commons, '_open', return_value=io.BytesIO(json.dumps({'query': {'pages': [page]}}).encode())) as fetch:
        client = app.app.test_client()
        base = f'http://127.0.0.1:{app.PORT}'
        auth = {app.SESSION_HEADER: token}
        assert client.post('/api/preview', json=payload, base_url=base).status_code == 403
        assert client.post('/api/preview', json={**payload, 'catalog_url': 'https://evil.invalid/'}, base_url=base, headers=auth).status_code == 422
        assert fetch.call_count == 0
        result = client.post('/api/preview', json=payload, base_url=base, headers=auth)
        assert result.status_code == 200 and result.json['candidates'][0]['page'] == PAGE, result.data
        assert fetch.call_count == 1
    print('PASS: authenticated discovery route, mismatched catalog rejected, no audio download')


def live_transport():
    # A short public CC0 pronunciation file, not a catalog-matched song.
    page = 'https://commons.wikimedia.org/wiki/File:En-us-en_passant.mp3'
    with tempfile.TemporaryDirectory() as temp:
        try:
            original_info = commons._file_info
            def inspect_info(record, title, remaining=commons.MAX_TOTAL):
                try:
                    return original_info(record, title, remaining)
                except ValueError:
                    # Public fixture only; log observed API evidence without relaxing the gate.
                    print('Live probe original URL:', repr(record.get('imageinfo', [{}])[0].get('url'))[:512])
                    raise
            with patch.object(commons, '_file_info', side_effect=inspect_info):
                paths, evidence = commons.acquire([page], Path(temp), lambda: False)
        except (URLError, TimeoutError) as exc:
            print(f'::warning::BLOCKED live Commons transport: {exc}')
            return
        assert len(paths) == len(evidence) == 1
        assert hashlib.sha256(paths[0].read_bytes()).hexdigest() == evidence[0]['sha256']
        print(f'PASS: live Commons CC0 transport ({evidence[0]["bytes"]} bytes; not a song match)')


def main():
    ffmpeg = shutil.which('ffmpeg')
    assert ffmpeg
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        source = root / 'fixture.mp3'
        fixture(source, ffmpeg, FIRST, 'USABC2300001')
        audio = source.read_bytes()
        for invalid in [[], [PAGE, PAGE], [PAGE + '?a=1'], [PAGE.replace('https:', 'http:')],
                        [PAGE.replace('commons.wikimedia.org', 'commons.wikimedia.org.evil')],
                        [PAGE.replace('Fixture', '%2fetc')], [PAGE.replace('.mp3', '.ogg')]]:
            with patch.object(commons, '_open', side_effect=AssertionError('network forbidden')):
                try:
                    commons.acquire(invalid, root, lambda: False)
                except ValueError:
                    pass
                else:
                    raise AssertionError(invalid)
        utm = '?utm_source=commons.wikimedia.org&utm_campaign=imageinfo&utm_content=original'
        target = root / 'tracking'
        target.mkdir()
        with patch.object(commons, '_open', side_effect=transport(response(audio, url=MEDIA + utm), audio)):
            paths, evidence = commons.acquire([PAGE], target, lambda: False)
            assert paths[0].read_bytes() == audio and evidence[0]['media'] == MEDIA
        cases = [({'extmetadata': {}}, audio, 1),
                 ({'url': MEDIA + '?other=value'}, audio, 1),
                 ({'url': MEDIA + utm + '&utm_source=evil'}, audio, 1),
                 ({'url': MEDIA + utm + '#fragment'}, audio, 1),
                 ({'extmetadata': {'LicenseUrl': {'value': LICENSE}, 'LicenseShortName': {'value': 'CC0'}, 'Restrictions': {'value': 'restricted'}}}, audio, 1),
                 ({'url': MEDIA.replace('upload.wikimedia.org', '127.0.0.1')}, audio, 1),
                 ({'mime': 'text/html'}, audio, 1), ({'size': commons.MAX_FILE + 1}, audio, 1),
                 ({'sha1': '0' * 40}, audio, 2), ({}, audio[:-1], 2), ({}, audio + b'X', 2)]
        for index, (override, body, calls) in enumerate(cases):
            target = root / f'reject-{index}'
            target.mkdir()
            with patch.object(commons, '_open', side_effect=transport(response(audio, **override), body)) as fetch:
                try:
                    commons.acquire([PAGE], target, lambda: False)
                except ValueError:
                    pass
                else:
                    raise AssertionError(override)
                assert fetch.call_count == calls
        with patch.object(commons, '_open', side_effect=AssertionError('network forbidden')):
            try:
                commons.acquire([PAGE], root, lambda: True)
            except InterruptedError:
                pass
            else:
                raise AssertionError('Cancellation ignored')
        manifest = {'tracks': [row(FIRST, 'First', 'USABC2300001'), row(FIRST, 'Repeat', 'USABC2300001')]}
        payload = dict(commons_urls=[PAGE], url=URL, catalog_url=CATALOG, format='flac')
        job = app.LOCAL_EXPORT_JOB
        for label, body, expected in [('success', audio, 'done'), ('bad', b'not audio', 'error')]:
            folder = root / label
            folder.mkdir()
            app.exports[job] = dict(status='running', format='flac', folder=str(folder), total=1, completed=0, errors=[], current='Acquiring Commons audio')
            with patch.object(app, 'catalog_manifest_for_selection', return_value=manifest), patch.object(commons, '_open', side_effect=transport(response(body), body)):
                app.run_catalog_online_export(payload, folder, 'flac', ffmpeg)
            assert app.exports[job]['status'] == expected, app.exports[job]
            if expected == 'done':
                assert sorted(p.name for p in folder.glob('*.flac')) == ['001 - First.flac', '002 - Repeat.flac']
                assert [File(p).tags['title'][0] for p in sorted(folder.glob('*.flac'))] == ['First', 'Repeat']
                evidence = json.loads((folder / 'sources.json').read_text())
                assert evidence['sources'][0]['sha256'] == hashlib.sha256(audio).hexdigest()
                assert evidence['outputs'] == {'001 - First.flac': '001.mp3', '002 - Repeat.flac': '001.mp3'}
            else:
                assert not list(folder.iterdir())
        assert source.read_bytes() == audio
        print('PASS: Commons explicit CC0 and origin/size/hash gates, cancellation, real ordered FFmpeg export from mocked acquired audio, provenance and invalid audio rejection')
        if '--unit-only' not in sys.argv:
            route(root, payload, manifest, audio)


def route(root, payload, manifest, audio):
    token, capability = 'ab' * 32, 'cd' * 32
    with patch.object(app, 'SESSION_TOKEN', token), patch.object(app, 'LOCAL_EXPORT_TOKEN', capability), \
         patch.object(app, 'DESKTOP_SPIKE', 'preview-catalog'), patch.object(app, 'DESKTOP_PREVIEW_CATALOG', True), \
         patch.object(app, 'catalog_manifest_for_selection', return_value=manifest), \
         patch.object(commons, '_open', side_effect=transport(response(audio), audio)) as fetch:
        client = app.app.test_client()
        base = f'http://127.0.0.1:{app.PORT}'
        auth = {app.SESSION_HEADER: token}
        parent = {**auth, 'X-Track-To-File-Local-Export': capability}
        endpoint = '/api/local-export'
        payload = {**payload, 'destination': str(root)}
        for headers in ({}, auth):
            assert client.post(endpoint, json=payload, base_url=base, headers=headers).status_code == 403
        for invalid in ({**payload, 'commons_urls': ['https://evil.invalid/']}, {**payload, 'files': []}):
            assert client.post(endpoint, json=invalid, base_url=base, headers=parent).status_code == 400
        assert fetch.call_count == 0
        r = client.post(endpoint, json=payload, base_url=base, headers=parent)
        assert r.status_code == 200, r.data
        deadline = time.monotonic() + 15
        while True:
            state = client.get(endpoint, base_url=base, headers=parent).json
            if state['status'] != 'running':
                break
            assert time.monotonic() < deadline
            time.sleep(.05)
        assert state['status'] == 'done' and state['completed'] == 2, state
        assert fetch.call_count == 2
    print('PASS: parent-only online export route, rejected unauthorized inputs, real worker and FFmpeg (mocked network)')


if __name__ == '__main__':
    if '--live' in sys.argv:
        live_transport()
    else:
        discovery()
        main()
        spotdl_online()
