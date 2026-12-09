"""Catalog-to-file checks using real generated MP3s, FFmpeg and mocked catalog metadata."""
import hashlib
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from mutagen import File
from mutagen.id3 import ID3, TIT2, TSRC, UFID

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
if '--unit-only' in sys.argv:
    from test_v35_helpers import app
else:
    import app
import musicbrainz_preview as mb

FIRST = '12345678-1234-1234-1234-123456789abc'
SECOND = '22345678-1234-1234-1234-123456789abc'
URL = 'https://open.spotify.com/album/ABC123'
CATALOG = 'https://musicbrainz.org/release/' + FIRST


def row(identity, name, isrc, duration=1):
    return dict(recording_mbid=identity, name=name, isrcs=[isrc], duration=duration)


def fixture(path, ffmpeg, recording=None, isrc=None):
    subprocess.run([ffmpeg, '-hide_banner', '-loglevel', 'error', '-f', 'lavfi', '-i',
                    'sine=frequency=440:duration=1', str(path)], check=True)
    tags = ID3(path)
    tags.add(TIT2(encoding=3, text=['Original fixture']))
    if recording:
        tags.add(UFID(owner='http://musicbrainz.org', data=recording.encode('ascii')))
    if isrc:
        tags.add(TSRC(encoding=3, text=[isrc]))
    tags.save(path)


def reject(manifest, sources):
    try:
        app.catalog_export_files(manifest, sources)
    except ValueError:
        return
    raise AssertionError('Invalid association was accepted')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    ffmpeg = shutil.which('ffmpeg')
    assert ffmpeg
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        one, two, bad = [root / name for name in ('Caffè.mp3', 'two.mp3', 'bad.mp3')]
        fixture(one, ffmpeg, FIRST, 'USABC2300001')
        fixture(two, ffmpeg, isrc='USABC2300002')
        fixture(bad, ffmpeg, SECOND, 'USABC2300001')
        hashes = [digest(p) for p in (one, two, bad)]
        a, b = row(FIRST, 'First', 'USABC2300001'), row(SECOND, 'Second', 'USABC2300002')
        manifest = {'tracks': [a, b, {**a, 'name': 'Repeat'}]}
        single = {'tracks': [a]}
        assert list(app.catalog_export_files(single, [one]).values()) == [one]
        files = app.catalog_export_files(manifest, [two, one])
        assert list(files.items()) == [('001 - First.mp3', one), ('002 - Second.mp3', two), ('003 - Repeat.mp3', one)]
        for invalid, sources in [(manifest, [one]), (manifest, [one, two, bad]),
                                 (single, [two]), (manifest, [one, bad]), (single, [one, one]),
                                 ({'tracks': [{**a, 'duration': 10}]}, [one]),
                                 ({'tracks': [{**a, 'duration': None}]}, [one]),
                                 ({'tracks': [b, {**a, 'isrcs': b['isrcs']}]}, [two])]:
            reject(invalid, sources)
        output = root / 'output'
        output.mkdir()
        for selected, label in [(single, 'single'), (manifest, 'batch')]:
            sources = [one] if label == 'single' else [two, one]
            plan = app.catalog_export_files(selected, sources)
            folder = output / label
            folder.mkdir()
            job = app.LOCAL_EXPORT_JOB
            app.exports[job] = dict(status='running', format='flac', folder=str(folder), total=len(plan), completed=0, errors=[], current='')
            app.run_export(job, plan, folder, 'flac', ffmpeg)
            assert app.exports[job]['status'] == 'done' and app.exports[job]['completed'] == len(plan)
            result = sorted(folder.glob('*.flac'))
            assert [p.stem for p in result] == [Path(p).stem for p in plan]
            assert all(File(p).tags['title'][0] == 'Original fixture' for p in result)
        canceled_folder = output / 'canceled'
        canceled_folder.mkdir()
        app.exports[job] = dict(status='running', format='flac', folder=str(canceled_folder), total=len(files), completed=0, errors=[], current='')
        original = app.export_audio
        def convert_then_cancel(*args):
            original(*args)
            with app.exports_lock:
                app.exports[job]['cancel_requested'] = True
        with patch.object(app, 'export_audio', side_effect=convert_then_cancel):
            app.run_export(job, files, canceled_folder, 'flac', ffmpeg)
        assert app.exports[job]['status'] == 'canceled' and app.exports[job]['completed'] == 1
        assert [p.name for p in canceled_folder.glob('*.flac')] == ['001 - First.flac']
        assert [digest(p) for p in (one, two, bad)] == hashes
        print('PASS: exact UFID/ISRC and duration, ambiguous/conflicting/incomplete rejection, real single and ordered repeated batch FFmpeg export; cancellation, tags and source hashes preserved')
        if '--unit-only' not in sys.argv:
            route(root, one, two, manifest)
        assert [digest(p) for p in (one, two, bad)] == hashes


def route(root, one, two, manifest):
    token, capability = 'ab' * 32, 'cd' * 32
    with patch.object(app, 'SESSION_TOKEN', token), patch.object(app, 'LOCAL_EXPORT_TOKEN', capability), \
         patch.object(app, 'DESKTOP_SPIKE', 'preview-catalog'), patch.object(app, 'DESKTOP_PREVIEW_CATALOG', True), \
         patch.object(app, 'fetch_spotify_preview', return_value={'catalog_url': CATALOG}), \
         patch.object(mb, 'catalog_manifest', return_value=manifest):
        client = app.app.test_client()
        base = f'http://127.0.0.1:{app.PORT}'
        auth = {app.SESSION_HEADER: token}
        parent = {**auth, 'X-Track-To-File-Local-Export': capability}
        endpoint = '/api/local-export'
        payload = dict(files=[str(two), str(one)], destination=str(root / 'output'), format='wav', url=URL, catalog_url=CATALOG)
        for headers in ({}, auth, {**auth, 'X-Track-To-File-Local-Export': token}):
            assert client.post(endpoint, json=payload, base_url=base, headers=headers).status_code == 403
        assert client.post('/api/start', json={}, base_url=base, headers=parent).status_code == 403
        for invalid in ({**payload, 'catalog_url': 'https://evil.invalid/'}, {**payload, 'files': [str(one)]}):
            assert client.post(endpoint, json=invalid, base_url=base, headers=parent).status_code == 400
        response = client.post(endpoint, json=payload, base_url=base, headers=parent)
        assert response.status_code == 200, response.data
        deadline = time.monotonic() + 15
        while True:
            state = client.get(endpoint, base_url=base, headers=parent).json
            if state['status'] != 'running':
                break
            assert time.monotonic() < deadline
            time.sleep(.05)
        assert state['status'] == 'done' and state['completed'] == 3, state
        assert [p.stem for p in sorted(Path(state['folder']).glob('*.wav'))] == ['001 - First', '002 - Second', '003 - Repeat']
    print('PASS: parent-only catalog route, re-resolved manifest, blocked acquisition, real WAV batch (mocked network)')


if __name__ == '__main__':
    main()
