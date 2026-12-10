"""Explicit refresh of verified indexed MP3 copies; preserve encoded audio."""
import shutil
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch

from mutagen.id3 import ID3
from test_m2_catalog_export import app, fixture, digest, row, FIRST, URL, CATALOG


def main():
    ffmpeg = shutil.which('ffmpeg')
    assert ffmpeg
    def audio_hash(path):
        return subprocess.check_output([ffmpeg, '-v', 'error', '-i', str(path), '-map', '0:a:0', '-c:a', 'copy', '-f', 'hash', '-'])
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        index = root / 'state' / 'index.json'
        source = root / 'source.mp3'
        fixture(source, ffmpeg, FIRST, 'USABC2300001')
        original = digest(source)
        destination = root / 'output'
        destination.mkdir()
        rows = [{**row(FIRST, 'Repeat', 'USABC2300001'), 'track_number': i} for i in (1, 2)]
        manifest = dict(title='Selection', canonical_url=URL, catalog_url=CATALOG, tracks=rows)
        job = app.LOCAL_EXPORT_JOB
        def run(refresh=False, bitrate='auto'):
            files = app.catalog_export_files(manifest, [source])
            metadata = app.catalog_export_metadata(files, manifest)
            payload = dict(format='mp3', layout='flat', reuse=True, refresh_tags=refresh)
            folder, names, tags, plan = app.catalog_layout_plan(payload, destination, files, metadata, manifest)
            app.exports[job] = dict(status='running', format='mp3', total=2, completed=0, errors=[], current='', reused=0)
            app.run_export(job, names, folder, 'mp3', ffmpeg, bitrate=bitrate, metadata=tags, index_plan=plan)
            return app.exports[job].copy(), plan
        with patch.object(app, 'INDEX_PATH', index), patch.object(app, 'RUNTIME_ROOT', index.parent):
            state, plan = run()
            assert state['status'] == 'done'
            first, second = sorted(destination.glob('*.mp3'))
            hashes = [audio_hash(p) for p in (first, second)]
            rows[0]['name'] = 'Corrected title'
            rows[1]['date'] = '2025'
            with patch.object(app, 'export_audio', side_effect=AssertionError('Do not re-encode')):
                state, _ = run(refresh=True)
                assert state['status'] == 'done' and state['refreshed'] == 2, state
                assert [e['result'] for e in state['events']] == ['refreshed', 'refreshed']
                assert str(ID3(first)['TIT2']) == 'Corrected title'
                assert str(ID3(second)['TDRC']) == '2025'
                assert hashes == [audio_hash(p) for p in (first, second)]
                state, _ = run(refresh=True)
                assert state['reused'] == 2 and state['status'] == 'done', state
            assert len(list(destination.glob('*.mp3'))) == 2
            receipts = app.load_index()[plan['index_key']]['export_receipts']
            assert len(receipts) == 2 and all(r['audio_key'] for r in receipts.values())
            # Refuse a changed output and leave it intact; generate a new safe copy.
            second.write_bytes(b'changed by user')
            rows[1]['date'] = '2026'
            state, _ = run(refresh=True)
            assert state['status'] == 'done' and state['reused'] == 1 and second.read_bytes() == b'changed by user'
            assert len(list(destination.glob('*.mp3'))) == 3
            # A different bitrate cannot qualify for tag-only refresh.
            state, _ = run(refresh=True, bitrate='192k')
            assert state['status'] == 'done' and not state.get('refreshed')
            assert len(list(destination.glob('*.mp3'))) == 5
            assert digest(source) == original
        # Failed verification never publishes the temporary edit.
        expected = digest(first)
        try:
            app.refresh_mp3_tags(first, {'name': 'unsafe'}, expected_sha256='0'*64, ffmpeg=ffmpeg)
        except ValueError:
            pass
        else:
            raise AssertionError('Changed target accepted')
        with patch('audio_export.subprocess.check_output', side_effect=[b'before', b'after']):
            try:
                app.refresh_mp3_tags(first, {'name': 'unsafe'}, expected_sha256=expected, ffmpeg=ffmpeg)
            except ValueError:
                pass
            else:
                raise AssertionError('Audio hash mismatch accepted')
        assert digest(first) == expected and not list(destination.glob('.*.tmp'))
    print('PASS: explicit verified MP3 tag refresh, unchanged encoded stream, reuse, changed-file refusal, quality separation and failed verification rollback')


if __name__ == '__main__':
    main()
