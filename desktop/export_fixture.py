"""Synthetic audio fixture, only for the explicit desktop export smoke mode."""
import hashlib
import shutil
import subprocess
import sys

from mutagen import File
from mutagen.id3 import ID3, TIT2, TPE1, WOAS


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def seed_fixture(engine):
    assert engine.DESKTOP_EXPORT_TEST
    folder = engine.DOWNLOAD_ROOT / 'Synthetic export fixture'
    folder.mkdir()
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        raise RuntimeError('FFmpeg required for synthetic export smoke')
    first = folder / 'Tone 01.mp3'
    subprocess.run([ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin',
                    '-f', 'lavfi', '-i', 'sine=frequency=440:duration=60',
                    '-n', str(first)], check=True, timeout=15)
    files, manifest = [], []
    for number in range(1, 9):
        title = f'Tone {number:02}'
        path = folder / (title + '.mp3')
        if path != first:
            shutil.copyfile(first, path)
        url = f'https://open.spotify.com/track/SYNTHETIC{number}'
        tags = ID3(path)
        tags.setall('TIT2', [TIT2(encoding=3, text=[title])])
        tags.setall('TPE1', [TPE1(encoding=3, text=['Synthetic fixture'])])
        tags.setall('WOAS', [WOAS(url=url)])
        tags.save(path)
        files.append(path)
        manifest.append(dict(url=url, name=title, artists=['Synthetic fixture'], duration=60))
    engine.jobs[engine.DESKTOP_FIXTURE_JOB] = dict(
        status='done', created_at=engine.now_ts(), logs=[], title='Synthetic export fixture',
        entity_type='album', archive_root=folder, dir=folder, destination_path=str(folder),
        expected_count=len(files), present_count=len(files),
        manifest_tracks=engine.make_manifest_track_rows(manifest, len(files), False))
    return {path: digest(path) for path in files}


def verify_fixture(engine, original_hashes, active_at_close):
    if not active_at_close:
        raise AssertionError('No active export at parent EOF')
    state = engine.exports[engine.DESKTOP_FIXTURE_JOB]
    if state['status'] != 'done' or state['format'] != 'flac' or state['completed'] != len(original_hashes):
        raise AssertionError(f'Incomplete export: {state}')
    folder = next(iter(original_hashes)).parent
    wavs = list(folder.glob('Esportazione WAV - */*.wav'))
    flacs = list(folder.glob('Esportazione FLAC - */*.flac'))
    if len(wavs) != 1 or len(flacs) != len(original_hashes):
        raise AssertionError('Unexpected output count')
    for path in [*wavs, *flacs]:
        audio = File(path)
        title = audio.tags['TIT2'].text[0] if path.suffix == '.wav' else audio.tags['title'][0]
        if title != path.stem or abs(audio.info.length - 60) > 0.75:
            raise AssertionError(f'Output metadata or duration mismatch: {path.name}')
    for path, expected in original_hashes.items():
        if digest(path) != expected:
            raise AssertionError(f'Source modified: {path.name}')
    print('PASS: real WAV and FLAC outputs, tags, duration and all source hashes; active batch drained',
          file=sys.stderr, flush=True)
