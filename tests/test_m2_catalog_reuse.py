"""Verified indexed reuse and missing-output recovery; actual synthetic audio."""
import shutil
import tempfile
from pathlib import Path
from unittest.mock import patch

from test_m2_catalog_export import app, fixture, digest, row, FIRST, URL, CATALOG


def main():
    ffmpeg = shutil.which('ffmpeg')
    assert ffmpeg
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        index = root / 'state' / 'download_index.json'
        source = root / 'source.mp3'
        fixture(source, ffmpeg, FIRST, 'USABC2300001')
        original = digest(source)
        destination = root / 'output'
        destination.mkdir()
        rows = [{**row(FIRST, 'Repeat', 'USABC2300001'), 'track_number': i} for i in (1, 2)]
        manifest = dict(title='Selection', canonical_url=URL, catalog_url=CATALOG, tracks=rows)
        files = app.catalog_export_files(manifest, [source])
        job = app.LOCAL_EXPORT_JOB
        payload = dict(url=URL, catalog_url=CATALOG, format='mp3', layout='flat', reuse=True)

        def run(*, bitrate='auto', cancel=False, reuse=True):
            metadata = app.catalog_export_metadata(files, manifest)
            folder, names, tags, plan = app.catalog_layout_plan({**payload, 'reuse': reuse}, destination, files, metadata, manifest)
            app.exports[job] = dict(status='running', format='mp3', total=2, completed=0, errors=[], current='', reused=0)
            original_export = app.export_audio
            def perform(*args, **kwargs):
                original_export(*args, **kwargs)
                if cancel:
                    app.exports[job]['cancel_requested'] = True
            with patch.object(app, 'export_audio', side_effect=perform) as exporter:
                app.run_export(job, names, folder, 'mp3', ffmpeg, bitrate=bitrate, metadata=tags, index_plan=plan)
                return app.exports[job].copy(), exporter.call_count, plan

        with patch.object(app, 'INDEX_PATH', index), patch.object(app, 'RUNTIME_ROOT', index.parent):
            state, calls, plan = run(cancel=True)
            assert state['status'] == 'canceled' and calls == 1 and state['completed'] == 1
            first = destination / '01 Repeat.mp3'
            first_hash = digest(first)
            state, calls, _ = run()
            assert state['status'] == 'done' and calls == 1 and state['reused'] == 1
            assert [event['result'] for event in state['events']] == ['reused', 'converted']
            second = destination / '02 Repeat.mp3'
            assert second.is_file() and digest(first) == first_hash
            state, calls, _ = run()
            assert state['status'] == 'done' and calls == 0 and state['reused'] == 2
            assert [event['result'] for event in state['events']] == ['reused', 'reused']
            assert len(list(destination.glob('*.mp3'))) == 2
            second.unlink()
            state, calls, _ = run()
            assert calls == 1 and state['reused'] == 1 and second.is_file()
            first.write_bytes(b'changed by user')
            state, calls, _ = run()
            assert calls == 1 and state['reused'] == 1 and first.read_bytes() == b'changed by user'
            assert (destination / '01 Repeat (2).mp3').is_file()
            state, calls, _ = run(bitrate='192k')
            assert calls == 2 and state['reused'] == 0
            # Changed known metadata is not equivalent to an existing export.
            rows[1]['date'] = '2024'
            state, calls, _ = run()
            assert calls == 1 and state['reused'] == 1
            state, calls, _ = run(reuse=False)
            assert calls == 2 and state['reused'] == 0
            state, calls, _ = run()
            assert calls == 0 and state['reused'] == 2
            entry = app.load_index()[plan['index_key']]
            assert all(record['path'] in entry['files'] for record in entry['export_receipts'].values())
            assert digest(source) == original and first.read_bytes() == b'changed by user'
        print('PASS: verified indexed reuse, partial cancellation/recovery, deleted or modified output, quality and metadata change, opt-out, no overwrite')


if __name__ == '__main__':
    main()
