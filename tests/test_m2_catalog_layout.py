"""Real outputs in all six v3.7 layouts, explicit index membership, no overwrite."""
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
        rows = [{**row(FIRST, 'Caffè', 'USABC2300001'), 'artists': ['Artist'], 'album_artist': ['Various Artists'],
                 'album_name': 'Edizione à', 'disc_number': i, 'disc_count': 2, 'track_number': 1}
                for i in (1, 2)]
        manifest = dict(title='Selection', canonical_url=URL, catalog_url=CATALOG, tracks=rows)
        files = app.catalog_export_files(manifest, [source])
        metadata = app.catalog_export_metadata(files, manifest)
        job = app.LOCAL_EXPORT_JOB
        prefixes = {'content': 'Selection', 'flat': '', 'album': 'Edizione à', 'artist': 'Artist',
                    'artist_album': 'Various Artists/Edizione à', 'content_artist_album': 'Selection/Various Artists/Edizione à'}
        with patch.object(app, 'INDEX_PATH', index), patch.object(app, 'RUNTIME_ROOT', index.parent):
            for layout, prefix in prefixes.items():
                destination = root / layout
                destination.mkdir()
                expected = destination / prefix
                if layout not in app.DEDICATED_LAYOUTS:
                    expected.mkdir(parents=True, exist_ok=True)
                    sentinel = expected / '1-01 CAFFÈ.flac'
                    sentinel.write_bytes(b'foreign file')
                else:
                    sentinel = None
                payload = dict(url=URL, catalog_url=CATALOG, format='flac', layout=layout)
                folder, names, tags, plan = app.catalog_layout_plan(payload, destination, files, metadata, manifest)
                assert set(names.values()) == {source}
                targets = [folder / name for name in names]
                first_name = '1-01 Caffè (2).flac' if sentinel else '1-01 Caffè.flac'
                assert targets == [expected / first_name, expected / '2-01 Caffè.flac'], targets
                app.exports[job] = dict(status='running', format='flac', total=2, completed=0, errors=[], current='')
                app.run_export(job, names, folder, 'flac', ffmpeg, metadata=tags, index_plan=plan)
                assert app.exports[job]['status'] == 'done', app.exports[job]
                assert all(p.is_file() for p in targets)
                entry = app.load_index()[plan['index_key']]
                assert entry['export_format'] == 'flac' and entry['layout'] == layout
                assert set(entry['files']) == {p.relative_to(destination).as_posix() for p in targets}
                hashes = [digest(p) for p in targets]
                # Restart-style plan reuse: choose new names and preserve existing outputs.
                again, new_names, new_tags, new_plan = app.catalog_layout_plan(payload, destination, files, metadata, manifest)
                assert again == folder and new_plan['index_key'] == plan['index_key']
                assert not set(names) & set(new_names)
                app.exports[job] = dict(status='running', format='flac', total=2, completed=0, errors=[], current='')
                app.run_export(job, new_names, again, 'flac', ffmpeg, metadata=new_tags, index_plan=new_plan)
                assert app.exports[job]['status'] == 'done'
                assert len(app.load_index()[plan['index_key']]['files']) == 4
                assert [digest(p) for p in targets] == hashes
                if sentinel:
                    assert sentinel.read_bytes() == b'foreign file'
                assert digest(source) == original
                print('PASS: layout ' + layout + ', real FLAC, ordered naming, explicit index and collision-safe repeat')
            assert len(app.load_index()) == 6
            # Distinct format does not inherit legacy MP3 membership.
            destination = root / 'flat'
            payload = dict(url=URL, catalog_url=CATALOG, format='mp3', layout='flat')
            folder, names, tags, plan = app.catalog_layout_plan(payload, destination, files, metadata, manifest)
            app.exports[job] = dict(status='running', format='mp3', total=2, completed=0, errors=[], current='', cancel_requested=True)
            app.run_export(job, names, folder, 'mp3', ffmpeg, metadata=tags, index_plan=plan)
            assert app.exports[job]['status'] == 'canceled' and app.load_index()[plan['index_key']]['files'] == []
            app.exports[job].update(status='running', completed=0, cancel_requested=False)
            original_export = app.export_audio
            def cancel_after_one(*args, **kwargs):
                original_export(*args, **kwargs)
                app.exports[job]['cancel_requested'] = True
            with patch.object(app, 'export_audio', side_effect=cancel_after_one):
                app.run_export(job, names, folder, 'mp3', ffmpeg, metadata=tags, index_plan=plan)
            assert app.exports[job]['status'] == 'canceled' and app.exports[job]['completed'] == 1
            assert app.load_index()[plan['index_key']]['files'] == [next(iter(names))]
            # Refuse traversal through preexisting directory links.
            linked = root / 'linked'
            linked.mkdir()
            try:
                (linked / 'Artist').symlink_to(root / 'flat', target_is_directory=True)
            except OSError:
                print('BLOCKED: symlink creation unavailable')
            else:
                try:
                    app.catalog_layout_plan({**payload, 'layout': 'artist'}, linked, files, metadata, manifest)
                except ValueError:
                    pass
                else:
                    raise AssertionError('Directory link accepted')
            bad = b'{corrupt'
            index.write_bytes(bad)
            try:
                app.catalog_layout_plan(payload, destination, files, metadata, manifest)
            except RuntimeError:
                pass
            else:
                raise AssertionError('Corrupt index accepted')
            assert index.read_bytes() == bad
        print('PASS: all six layouts, no foreign index membership, source hashes, cancellation, corrupt index preserved')


if __name__ == '__main__':
    main()
