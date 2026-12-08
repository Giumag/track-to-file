"""Offline regression tests; run in a disposable project copy."""
from pathlib import Path
from unittest.mock import patch
import importlib.util
import io
import json
import tempfile
import time
import shutil
import subprocess
import types

spec = importlib.util.spec_from_file_location('helpers', Path(__file__).with_name('test_v35_helpers.py'))
helpers = importlib.util.module_from_spec(spec); spec.loader.exec_module(helpers)
app = helpers.app
import bootstrap

url = 'https://open.spotify.com/album/ABC123'
app.preview_cache.clear()
with patch.object(app, 'urlopen', side_effect=lambda *a, **k: io.BytesIO(b'{"title":"Demo","thumbnail_url":""}')) as network:
    a = app.fetch_spotify_preview(url)
    a['title'] = 'mutated'
    assert app.fetch_spotify_preview(url)['title'] == 'Demo'
    assert network.call_count == 1
    app.fetch_spotify_preview(url, refresh=True)
    assert network.call_count == 2
    old = app.preview_cache[url][1]
    app.preview_cache[url] = (time.monotonic() - 61, old)
    app.fetch_spotify_preview(url)
    assert network.call_count == 3
print('PASS: preview reuse, copy isolation, explicit refresh, TTL (2 calls -> 1 for preview+start)')

with tempfile.TemporaryDirectory() as td:
    root = Path(td)
    job = {'status':'resolving', 'archive_root':root, 'plan':{}}
    with patch.object(app, 'current_job_files', return_value=[]) as scan, patch.object(app, 'build_file_rows', return_value=[]):
        with patch.object(app.time, 'monotonic') as clock:
            for i in range(10):
                clock.return_value = i * 1.2
                app.status_file_rows(job)
        assert scan.call_count == 4, scan.call_count
        job['status'] = 'done'
        app.status_file_rows(job); app.status_file_rows(job)
        assert scan.call_count == 6
    print('PASS: 10 simulated polls -> 4 scans; terminal checks always fresh (60% fewer scans in this test)')
    with patch.object(app, 'current_job_files', return_value=[]) as scan, patch.object(app, 'build_file_rows', return_value=[]):
        job['status'] = 'running'
        app.status_file_rows(job); app.status_file_rows(job)
        job['plan'] = {'new': True}; app.status_file_rows(job)
        assert scan.call_count == 2
    print('PASS: scope change invalidates status cache')
    if shutil.which('ffmpeg'):
        folder = root/'album'; folder.mkdir(); mp3 = folder/'01 Test.mp3'
        subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-f','lavfi','-i','sine=frequency=440:duration=1','-metadata','title=Test','-metadata','artist=Demo','-y',str(mp3)],check=True)
        from mutagen.id3 import ID3, WOAS, TSRC
        tags = ID3(mp3); tags.add(WOAS(url='https://open.spotify.com/track/ABC123')); tags.add(TSRC(encoding=3,text=['TEST123'])); tags.save(mp3)
        a=app.read_mp3_metadata(mp3, root); b=app.read_mp3_metadata(mp3, folder)
        assert a['path']=='album/01 Test.mp3' and b['path']=='01 Test.mp3'
        assert b['spotify_url'].endswith('ABC123') and b['isrc']=='TEST123' and b['title']=='Test'
        b['title']='mutated'; assert app.read_mp3_metadata(mp3, folder)['title']=='Test'
        print('PASS: actual generated MP3, ID3/WOAS/ISRC, relative path cache, cache copy')
    else: print('SKIP: generated MP3 test requires FFmpeg')
    state=root/'setup_state.json'; state.write_text('{}')
    stale={'requirements_sha256':'test','platform':bootstrap.sys.platform,'setup_revision':bootstrap.SETUP_REVISION}
    with patch.object(bootstrap,'STATE',state), patch.object(bootstrap,'venv_is_usable',return_value=False), patch.object(bootstrap,'create_venv') as create, patch.object(bootstrap,'load_state',return_value=stale), patch.object(bootstrap,'requirements_hash',return_value='test'), patch.object(bootstrap,'install_dependencies') as install, patch.object(bootstrap.subprocess,'call',return_value=0):
        assert bootstrap.main()==0 and create.call_count==1 and install.call_count==1 and not state.exists()
    print('PASS: recreated virtual environment cannot reuse stale setup state')

song={'url':'https://open.spotify.com/track/ABC123','name':'Test','artists':['Demo'],'album_name':'','duration':180}
# Mock results deliberately nonmatching: no network or audio retrieval.
result=types.SimpleNamespace(url='https://example.invalid/audio',name='Different',duration=42,author='Other',artists=['Other'],verified=False)
with patch.object(app,'_provider_results',return_value=[result]) as calls:
    resolved=app.resolve_song_candidates(song)
    assert not resolved['candidates']
    keys=[x.args for x in calls.call_args_list]
    assert len(keys)==len(set(keys)), keys
print('PASS: duplicate successful provider responses reused; invalid candidate still rejected')

# A transition during polling must not publish the stale active cache as final.
from collections import deque
job_id='123456abcdef'
job={'status':'running','archive_root':Path('/tmp'),'created_at':app.now_ts(),'logs':deque(['start']),'files':[]}
app.jobs[job_id]=job
final_row={'path':'01 Final.mp3','title':'Final'}
def finish_during_poll(j):
    j['status']='done'
    j['logs'].append('done')
    return []
with patch.object(app,'status_file_rows',side_effect=finish_during_poll), patch.object(app,'current_job_files',return_value=[]), patch.object(app,'build_file_rows',return_value=[final_row]) as scan:
    payload=app.api_status(job_id)[0][0]
    assert payload['status']=='done' and payload['files']==[final_row] and payload['logs']==['start','done'] and scan.call_count==1
app.jobs.pop(job_id)
print('PASS: terminal transition during polling forces fresh result; logs snapshot coherent')
