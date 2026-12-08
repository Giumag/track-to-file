"""Offline, isolated v3.6 backend integration and security regressions.

No real Spotify/provider access and no personal MP3 are needed.
"""
from __future__ import annotations
import importlib.util
import json
import sys
import tempfile
from collections import deque
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('v35_helpers', HERE / 'test_v35_helpers.py')
assert spec and spec.loader
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
app = module.app


def work_root(root: Path) -> None:
    app.BASE_DIR = root
    app.DOWNLOAD_ROOT = root / 'downloads'
    app.RUNTIME_ROOT = root / '.runtime'
    app.JOBS_ROOT = app.RUNTIME_ROOT / 'jobs'
    app.ARCHIVE_ROOT = app.RUNTIME_ROOT / 'archives'
    app.INDEX_PATH = app.RUNTIME_ROOT / 'download_index.json'
    app.LAYOUT_MIGRATION_MARKER = app.RUNTIME_ROOT / 'layout_v3_1.done'
    for folder in (app.DOWNLOAD_ROOT, app.JOBS_ROOT, app.ARCHIVE_ROOT):
        folder.mkdir(parents=True, exist_ok=True)


def fake_song(name: str, track_id: str, pos: int, length: int = 3) -> dict:
    return dict(
        url=f'https://open.spotify.com/track/{track_id}',
        name=name,
        artists=['Artista demo'],
        album_name='Album reale',
        duration=180,
        list_position=pos,
        list_length=length,
        track_number=pos,
        disc_number=1,
        isrc=f'ISRC{pos}',
    )


def check_manifest_rows() -> None:
    songs = [fake_song('Brano uno', 'AA', 1), fake_song('Brano due', 'BB', 3)]
    rows = app.make_manifest_track_rows(songs, 3, True)
    assert len(rows) == 3
    assert [row['number'] for row in rows] == ['01', '03', '—']
    assert rows[0]['title'] == 'Brano uno'
    assert rows[1]['album'] == 'Album reale'
    assert rows[-1]['unknown'] is True
    assert rows[-1]['title'] == 'Traccia non restituita da Spotify'
    duplicate = app.make_manifest_track_rows([fake_song('Ripetuta', 'AA', 1), fake_song('Ripetuta', 'AA', 9)], 2, True)
    assert duplicate[0]['identity'] != duplicate[1]['identity']
    assert duplicate[0]['key'] != duplicate[1]['key']

    job = dict(
        status='resolving', entity_type='playlist',
        options={'playlist_numbering': True},
        manifest_tracks=rows,
        present_identities=set(),
        track_progress={rows[0]['identity']: 'searching', rows[1]['identity']: 'matched'},
    )
    display = app.build_track_status_rows(job, [])
    assert [row['state'] for row in display] == ['searching', 'matched', 'unknown']
    file_row = {'spotify_url': songs[0]['url'], 'track': '1/3', 'duration': '3:00', 'path': '01 Brano uno.mp3', 'isrc': 'ISRC1'}
    display = app.build_track_status_rows(job, [file_row])
    assert display[0]['state'] == 'ready' and display[0]['file_path'] == '01 Brano uno.mp3'
    assert display[1]['state'] == 'matched'
    job['status'] = 'partial'
    display = app.build_track_status_rows(job, [file_row])
    assert display[1]['state'] == 'missing'
    assert display[2]['state'] == 'missing'


def check_manifest_flow(root: Path) -> None:
    url = 'https://open.spotify.com/album/ABC123'
    job_id = '012345abcdef'
    app.jobs[job_id] = {
        'id': job_id, 'status': 'queued', 'url': url,
        'created_at': app.now_ts(), 'started_at': None,
        'finished_at': None, 'logs': deque(maxlen=900),
        'options': {'destination_root': str(app.DOWNLOAD_ROOT), 'layout': 'content'},
        'cancel_requested': False, 'files': [], 'manifest_tracks': [],
        'track_progress': {}, 'present_identities': set(),
    }
    before_fetch = app.fetch_spotify_preview
    before_run = app.run_process
    before_resolve = app.resolve_candidate_map
    before_apply = app.apply_music_templates_files
    checked = []
    app.fetch_spotify_preview = lambda _: {'title': 'Album demo', 'type': 'album', 'canonical_url': url}
    def run_cmd(_job_id, cmd):
        if 'save' in cmd:
            path = Path(cmd[cmd.index('--save-file')+1])
            path.write_text(json.dumps([fake_song('Prima traccia', 'A1', 1, 2), fake_song('Seconda traccia', 'B2', 2, 2)]),encoding='utf-8')
            return 0
        raise AssertionError('Unexpected audio network attempt during offline manifest test')
    def resolve(_job_id, song_list):
        # This happens before MP3 generation: expected songs must already be
        # available through the exact status payload used by the frontend.
        job = app.jobs[_job_id]
        assert job['status'] == 'resolving'
        assert len(job['manifest_tracks']) == 2
        fake_status = app.api_status(_job_id)[0][0]
        assert len(fake_status['tracks']) == 2
        assert fake_status['files'] == []
        checked.append(True)
        return {}
    try:
        app.fetch_spotify_preview = app.fetch_spotify_preview
        app.run_process = run_cmd
        app.resolve_candidate_map = resolve
        app.apply_music_templates_files = lambda *args, **kwargs: None
        app.run_spotdl(job_id, url, {'destination_root': str(app.DOWNLOAD_ROOT), 'layout': 'content', 'playlist_numbering': False})
        assert checked == [True]
        assert app.jobs[job_id]['status'] == 'error'  # no audio source intentionally offered
        assert app.jobs[job_id]['failed_count'] == 2
    finally:
        app.fetch_spotify_preview = before_fetch
        app.run_process = before_run
        app.resolve_candidate_map = before_resolve
        app.apply_music_templates_files = before_apply
        app.jobs.pop(job_id, None)


def check_deletion_preserves_foreign_mp3(root: Path) -> None:
    job_id = 'f00000000000'
    url = 'https://open.spotify.com/track/OWN'
    dest = app.DOWNLOAD_ROOT
    folder = dest / 'Playlist con file aggiunti'
    folder.mkdir()
    ours = folder / '01 Brano nostro.mp3'
    foreign = folder / '02 Brano non nostro.mp3'
    note = folder / 'copertina.txt'
    ours.write_bytes(b'fake-mp3-own'); foreign.write_bytes(b'fake-mp3-other'); note.write_text('File utente')
    plan = app.choose_download_plan(url, folder.name, 'track', dest, 'content')
    # The chosen plan belongs to an indexed directory managed by this job.
    # Simulate that both files are visible to the old broad rglob scanner.
    plan['open_folder'] = folder
    plan['scan_root'] = folder
    plan['archive_root'] = folder
    plan['existing_files'] = [ours, foreign]
    app.jobs[job_id] = dict(status='done',plan=plan,files=[ours,foreign],index_key=plan['index_key'],
        url=url,manifest_tracks=[dict(identity=url,isrc='ISRC-OWN')])
    original = app.read_mp3_metadata
    app.read_mp3_metadata = lambda path, root: {
        'spotify_url': url if path == ours else 'https://open.spotify.com/track/FOREIGN',
        'isrc': 'ISRC-OWN' if path == ours else 'ISRC-FOREIGN'}
    try:
        payload = app.api_clear(job_id)[0][0]
        assert payload['ok'] and payload['removed_count'] == 1 and payload['skipped_count'] == 1
        assert not ours.exists()
        assert foreign.read_bytes() == b'fake-mp3-other'
        assert note.read_text() == 'File utente'
        assert folder.is_dir()
    finally:
        app.read_mp3_metadata = original
        app.jobs.pop(job_id, None)




def check_parallel_index_updates(root: Path) -> None:
    # Multiple completed jobs writing distinct profiles must not lose each
    # other's JSON index entries (load/mutate/save is one transaction).
    import concurrent.futures
    plans = [
        {'index_key': f'concurrent-{i}', 'entry': {
            'destination_root': str(app.DOWNLOAD_ROOT), 'folder': f'Download {i}',
            'layout': 'content'}, 'destination_root': app.DOWNLOAD_ROOT}
        for i in range(24)
    ]
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        list(executor.map(lambda plan: app.update_index_files(plan, []), plans))
    index = app.load_index()
    assert all(f'concurrent-{i}' in index for i in range(24))


def main() -> None:
    check_manifest_rows()
    with tempfile.TemporaryDirectory(prefix='v36-tests-') as d:
        root = Path(d) / 'app'
        root.mkdir()
        work_root(root)
        check_manifest_flow(root)
        check_deletion_preserves_foreign_mp3(root)
        check_parallel_index_updates(root)
    print('PASS: v3.6 backend manifest→status before audio, playlist duplicates/gaps, track state reconciliation, safe deletion, concurrent index writes')

def test_v36():
    main()


if __name__ == '__main__':
    main()
