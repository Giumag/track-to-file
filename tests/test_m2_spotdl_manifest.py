"""Native v3.7 spotDL save format, ordered repeats and real authorized-local exports."""
import json
import shutil
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from mutagen import File
from mutagen.id3 import ID3, TSRC, WOAS
from test_m2_catalog_export import app, fixture, digest

TRACK = 'https://open.spotify.com/track/'
PLAYLIST = 'https://open.spotify.com/playlist/Fixture123'
ISRC1, ISRC2 = 'USABC2300001', 'USABC2300002'


def main():
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        index = root / 'state' / 'index.json'
        manifest_path = root / 'fixture.spotdl'
        source1, source2, wrong = [root / name for name in ('one.mp3', 'two.mp3', 'wrong.mp3')]
        ffmpeg = shutil.which('ffmpeg')
        assert ffmpeg
        for source, code in ((source1, ISRC1), (source2, ISRC2), (wrong, ISRC2)):
            fixture(source, ffmpeg, isrc=code)
        for source, track in ((source1, 'First'), (wrong, 'First')):
            tags = ID3(source)
            tags.add(WOAS(url=TRACK + track))
            tags.save(source)
        original = [digest(p) for p in (source1, source2, wrong)]
        base = dict(artists=['Fixture Artist'], album_artist='Fixture Artist', album_name='Fixture Album',
                    duration=1, disc_number=1, disc_count=1, tracks_count=2, year=2025, date='2025-01-02',
                    list_name='Fixture Playlist', list_url=PLAYLIST, list_length=3, explicit=False,
                    download_url='https://invalid.example/never-fetch')
        a = dict(base, url=TRACK+'First', isrc=ISRC1, name='Prima', track_number=1, list_position=1)
        b = dict(base, url=TRACK+'Second', isrc=ISRC2, name='Seconda', track_number=2, list_position=2)
        songs = [a, b, dict(a, list_position=3)]
        def write(rows):
            manifest_path.write_text(json.dumps(rows), encoding='utf-8')
        write(songs)
        manifest = app.spotdl_export_manifest(str(manifest_path))
        assert manifest['canonical_url'] == PLAYLIST and manifest['entity_type'] == 'playlist'
        assert manifest['title'] == 'Fixture Playlist'
        assert [x['url'] for x in manifest['tracks']] == [a['url'], b['url'], a['url']]
        assert not any('download_url' in row for row in manifest['tracks'])
        write([songs[2], songs[0], songs[1]])
        assert app.spotdl_export_manifest(str(manifest_path)) == manifest
        for rows in ([a,b], [a,None,b], [a,b,a], [dict(a,url='https://bad.example/'+a['url']),b,a],
                     [dict(a,duration=float('nan')),b,a], [dict(a,list_url='https://bad.example/playlist/x'),b,a],
                     [dict(a,list_length='three'),b,a], []):
            write(rows)
            try:
                app.spotdl_export_manifest(str(manifest_path))
            except ValueError:
                pass
            else:
                raise AssertionError('Invalid manifest accepted')
        write(songs)
        assert app.spotdl_export_manifest(str(manifest_path)) == manifest
        for paths in ([source1], [source1,source2,wrong], [wrong,source2], [source1,source1,source2]):
            try:
                app.spotdl_export_files(manifest, paths)
            except ValueError:
                pass
            else:
                raise AssertionError('Invalid source match accepted')
        try:
            app.spotdl_export_files({**manifest, 'tracks': [dict(x,duration=15) for x in manifest['tracks']]}, [source1,source2])
        except ValueError:
            pass
        else:
            raise AssertionError('Duration mismatch accepted')
        # A distinct track sharing the same ISRC cannot be selected by ISRC alone.
        try:
            app.spotdl_export_files({**manifest, 'tracks': [*manifest['tracks'], dict(manifest['tracks'][1], url=TRACK+'Other')]}, [source1,source2])
        except ValueError:
            pass
        else:
            raise AssertionError('Ambiguous ISRC accepted')
        job = app.LOCAL_EXPORT_JOB
        with patch.object(app, 'INDEX_PATH', index), patch.object(app, 'RUNTIME_ROOT', index.parent):
            for fmt in app.AUDIO_FORMATS:
                destination = root / fmt
                destination.mkdir()
                payload = dict(manifest_path=str(manifest_path), files=[str(source2),str(source1)],
                               destination=str(destination), format=fmt, layout='content', reuse=True)
                files, dest, _, metadata, selected = app.spotdl_export_plan(payload)
                assert list(files.values()) == [source1,source2,source1]
                folder, names, tags, plan = app.catalog_layout_plan(payload, dest, files, metadata, selected)
                assert list(names) == [f'001 - Prima.{fmt}', f'002 - Seconda.{fmt}', f'003 - Prima.{fmt}']
                app.exports[job] = dict(status='running', format=fmt, total=3, completed=0, errors=[], current='')
                app.run_export(job, names, folder, fmt, ffmpeg, metadata=tags, index_plan=plan)
                assert app.exports[job]['status'] == 'done' and app.exports[job]['completed'] == 3, app.exports[job]
                target = folder / f'002 - Seconda.{fmt}'
                result = File(target)
                if fmt in ('mp3','wav','aiff'):
                    assert result.tags['WOAS'].url == b['url'] and str(result.tags['TIT2']) == 'Seconda'
                elif fmt == 'm4a':
                    assert result.tags['----:com.apple.iTunes:SPOTIFY_URL'][0].decode() == b['url']
                else:
                    assert result.tags['SPOTIFY_URL'] == [b['url']]
                again, new_names, new_tags, new_plan = app.catalog_layout_plan(payload, dest, files, metadata, selected)
                app.exports[job] = dict(status='running', format=fmt, total=3, completed=0, errors=[], current='')
                app.run_export(job, new_names, again, fmt, ffmpeg, metadata=new_tags, index_plan=new_plan)
                assert app.exports[job]['status'] == 'done' and app.exports[job]['reused'] == 3, app.exports[job]
                assert len(list(folder.iterdir())) == 3
                print('PASS: spotDL manifest ordered repeated tracks, tags, exact reuse: '+fmt)
        assert [digest(p) for p in (source1,source2,wrong)] == original
        print('PASS: native spotDL manifest, invalid/partial lists, conflicts, ambiguous identity, duration and original SHA-256')


if __name__ == '__main__':
    main()
