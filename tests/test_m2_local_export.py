"""Local-only conversion: real FFmpeg, deterministic cancellation at file boundaries."""
import hashlib
import shutil
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch

from test_v35_helpers import app
from mutagen import File


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    ffmpeg = shutil.which('ffmpeg')
    assert ffmpeg, 'FFmpeg required'
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        inputs = [root / 'first' / 'Caffè.mp3', root / 'second' / 'CAFFÈ.mp3']
        output = root / 'output $literal'
        output.mkdir()
        sentinel = output / 'keep.txt'
        sentinel.write_bytes(b'preserve')
        for path in inputs:
            path.parent.mkdir()
            subprocess.run([ffmpeg, '-hide_banner', '-loglevel', 'error', '-f', 'lavfi', '-i', 'sine=frequency=440:duration=1', '-metadata', 'title=Fixture', str(path)], check=True)
        hashes = [digest(p) for p in inputs]
        payload = dict(files=[str(p) for p in [*inputs, inputs[0]]], destination=str(output), format='flac')
        files, destination, fmt = app.local_export_plan(payload)
        assert len(files) == 2, files
        assert len({name.casefold() for name in files}) == 2, files
        # The planner returns canonical paths; Windows temporary paths may use
        # short names or aliases even when they identify the same directory.
        assert destination == output.resolve(strict=True), (destination, output)
        for invalid in [dict(files=[]), dict(files=['relative.mp3']), dict(files=[str(sentinel)]), dict(destination=str(app.BASE_DIR)), dict(destination=str(output / 'missing')), dict(format='unsupported'), dict(format='mp3', bitrate='999k'), dict(bitrate='320k'), dict(destination='relative')]:
            try:
                app.local_export_plan({**payload, **invalid})
            except (ValueError, OSError):
                pass
            else:
                raise AssertionError(invalid)
        # Request cancellation immediately after the first actual file is written.
        original = app.export_audio
        def convert_then_cancel(*args):
            original(*args)
            with app.exports_lock:
                app.exports[app.LOCAL_EXPORT_JOB]['cancel_requested'] = True
        job = app.LOCAL_EXPORT_JOB
        state = dict(status='running', format=fmt, folder=str(output), total=2, completed=0, errors=[], current='')
        app.exports[job] = state
        with patch.object(app, 'export_audio', side_effect=convert_then_cancel):
            app.run_export(job, files, output, fmt, ffmpeg)
        assert state['status'] == 'canceled' and state['completed'] == 1 and not state['errors']
        assert state['phase'] == 'converting' and len(state['events']) == 1
        assert state['events'][0]['result'] == 'converted'
        exported = list(output.glob('*.flac'))
        assert len(exported) == 1 and File(exported[0]).tags['title'][0] == 'Fixture'
        assert [digest(p) for p in inputs] == hashes and sentinel.read_bytes() == b'preserve'
        # The existing target must not be overwritten even on an accidental repeat.
        previous = digest(exported[0])
        state.update(status='running', completed=0, errors=[], cancel_requested=False)
        app.run_export(job, files, output, fmt, ffmpeg)
        assert state['status'] == 'partial' and state['completed'] == 1 and len(state['errors']) == 1
        assert len(state['events']) == 1 and state['events'][0]['result'] == 'converted'
        assert digest(exported[0]) == previous and [digest(p) for p in inputs] == hashes
        print('PASS: real FFmpeg, Unicode duplicate names, literal destination, invalid paths, boundary cancellation and no overwrite')


if __name__ == '__main__':
    main()
