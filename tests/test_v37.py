"""Deterministic v3.7 regression tests, no network or private files."""
from pathlib import Path
from unittest.mock import patch
import importlib.util
import base64
import hashlib
import json
import shutil
import subprocess
import tempfile
import types
from collections import deque

spec = importlib.util.spec_from_file_location('helpers', Path(__file__).with_name('test_v35_helpers.py'))
helpers = importlib.util.module_from_spec(spec); spec.loader.exec_module(helpers)
app = helpers.app
from audio_export import AUDIO_FORMATS, export_audio, find_ffmpeg, refresh_mp3_tags
from mutagen import File
from mutagen.id3 import ID3, TIT2, TPE1, TALB, TRCK, TPOS, TSRC, WOAS, APIC
from mutagen.mp3 import MP3

url = 'https://open.spotify.com/track/EXACT123'
song = dict(url=url, name='Exact Song', artists=['Exact Artist'], artist='Exact Artist',
            album_name='Exact Album', duration=2, isrc='USABC2600001', explicit=False,
            track_number=1, disc_number=1, disc_count=1, tracks_count=1)
def result(id='EXACT', **kw):
    row = dict(url=f'https://music.youtube.com/watch?v={id}', name='Exact Song', duration=2,
               author='Exact Artist', artists=['Exact Artist'], verified=True,
               isrc_search=True, album='Exact Album', explicit=False, views=100)
    row.update(kw); return types.SimpleNamespace(**row)

def provider(provider_name, query, mode):
    return [result()] if provider_name=='youtube-music' and query==song['isrc'] else []

with patch.object(app, '_provider_results', side_effect=provider) as calls:
    deep = app.resolve_song_candidates(song)
    full_calls = calls.call_count
    calls.reset_mock()
    quick = app.resolve_song_candidates(song, quick=True)
    quick_calls = calls.call_count
assert quick['deferred'] and quick['candidates'][0]['url']==deep['candidates'][0]['url']
assert quick_calls==1 and full_calls>quick_calls
print(f'PASS: exact-catalog fixture: {full_calls} provider calls (full search) -> {quick_calls} (quick); same top URL')
for changed in [dict(album='Wrong Album'),dict(name='Exact Song - Live'),dict(duration=11),dict(explicit=True),dict(artists=['Other']),dict(duration=None)]:
    with patch.object(app,'_provider_results',return_value=[result(**changed)]):
        found=app.resolve_song_candidates(song,quick=True)
        assert not found['deferred'],changed
print('PASS: ambiguous title, album, artist, duration, explicit and unknown duration never use fast path')
with patch.object(app,'_provider_results',side_effect=provider) as calls:
    assert not app.resolve_song_candidates(song,quick=True,canceled=lambda:True)['candidates']
    assert not calls.call_count
print('PASS: canceled search issues no provider requests')
# Rescue must exclude exhausted URLs before candidate ranking, and retain later alternatives.
other=dict(song,url='https://open.spotify.com/track/OTHER',isrc='USABC2600002')
old={url:quick,other['url']:{'candidates':[{'url':'https://youtu.be/OTHER_SOURCE'}]}}
exclusions=app.recovery_exclusions(old,[song,other],[song])
assert {'youtube:EXACT','youtube:OTHER_SOURCE'} <= exclusions[url]
with patch.object(app,'_provider_results',return_value=[result(),result('OTHER_SOURCE'),result('NEW')]):
    recovered=app.resolve_song_candidates(song,exclude_sources=exclusions[url])
    assert [c['url'] for c in recovered['candidates']]==['https://music.youtube.com/watch?v=NEW']
print('PASS: recovery excludes previously failed and conflicting sources before ranking')
assert app.local_request_allowed(f'127.0.0.1:{app.PORT}',f'http://127.0.0.1:{app.PORT}','same-origin','POST')
assert not app.local_request_allowed('evil.example')
assert not app.local_request_allowed(f'127.0.0.1:{app.PORT}','https://evil.example','cross-site','POST')
assert not app.local_request_allowed('localhost@evil.example')
print('PASS: local-host and cross-origin guard')

with tempfile.TemporaryDirectory(prefix='v37-') as td:
    root=Path(td)
    app.BASE_DIR=root; app.DOWNLOAD_ROOT=root/'downloads'; app.RUNTIME_ROOT=root/'.runtime'; app.JOBS_ROOT=app.RUNTIME_ROOT/'jobs'; app.ARCHIVE_ROOT=app.RUNTIME_ROOT/'archives'; app.INDEX_PATH=app.RUNTIME_ROOT/'download_index.json'
    for p in (app.DOWNLOAD_ROOT,app.JOBS_ROOT,app.ARCHIVE_ROOT):p.mkdir(parents=True,exist_ok=True)
    # Index corruption is not replaced with an empty index.
    app.INDEX_PATH.write_text('{broken',encoding='utf-8')
    try: app.choose_download_plan(url,'Demo','track',app.DOWNLOAD_ROOT,'content')
    except RuntimeError: pass
    else: raise AssertionError('Corrupt index was accepted')
    assert app.INDEX_PATH.read_text()=='{broken'
    app.INDEX_PATH.unlink()
    print('PASS: corrupt index remains byte-for-byte unchanged')
    ffmpeg=find_ffmpeg()
    assert ffmpeg, 'FFmpeg needed for v3.7 media tests'
    cover=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a0uUAAAAASUVORK5CYII=')
    def make_mp3(path, identity=url, duration=2):
        subprocess.run([ffmpeg,'-hide_banner','-loglevel','error','-f','lavfi','-i',f'sine=frequency=440:duration={duration}','-y',str(path)],check=True)
        tags=ID3(path);tags.add(TIT2(encoding=3,text=['Exact Song']));tags.add(TPE1(encoding=3,text=['Exact Artist']));tags.add(TALB(encoding=3,text=['Exact Album']));tags.add(TRCK(encoding=3,text=['1/1']));tags.add(TPOS(encoding=3,text=['1/1']));tags.add(TSRC(encoding=3,text=[song['isrc']]));tags.add(WOAS(url=identity));tags.add(APIC(encoding=3,mime='image/png',type=3,desc='Cover',data=cover));tags.save(path)
    # Execute the real orchestrator with mocked Spotify/provider commands.
    # The first verified source fails; the deep rescue succeeds with a different URL.
    jid='abcdefabcdef'; app.jobs[jid]={'status':'queued','created_at':app.now_ts(),'logs':deque(maxlen=900),'options':{'destination_root':str(app.DOWNLOAD_ROOT),'layout':'content'},'cancel_requested':False,'files':[]}
    attempts=[]
    def run_cmd(jobid,cmd):
        if 'save' in cmd:
            Path(cmd[cmd.index('--save-file')+1]).write_text(json.dumps([song]),encoding='utf-8');return 0
        assert 'download' in cmd and '--overwrite' in cmd
        payload=json.loads(Path(cmd[cmd.index('download')+1]).read_text())
        selected=payload[0]['download_url']; attempts.append(selected)
        if selected.endswith('EXACT'):return 1
        make_mp3(app.jobs[jid]['archive_root']/'1-01 Exact Song.mp3');return 0
    def mock_resolve(jobid,songs,*,quick=True,exclusions=None):
        if quick:return {url:app.resolve_song_candidates(song,quick=True)}
        assert 'youtube:EXACT' in exclusions[url]
        return {url:{'candidates':[{'url':'https://music.youtube.com/watch?v=NEW'}],'deferred':False}}
    with patch.object(app,'fetch_spotify_preview',return_value={'title':'Exact Song','type':'track','canonical_url':url}),patch.object(app,'_provider_results',side_effect=provider),patch.object(app,'run_process',side_effect=run_cmd),patch.object(app,'resolve_candidate_map',side_effect=mock_resolve),patch.object(app,'apply_music_templates_files'):
        app.run_spotdl(jid,url,app.jobs[jid]['options'])
    job=app.jobs[jid]
    assert job['status']=='done',list(job['logs'])
    assert job['present_count']==1 and job['failed_count']==0
    assert attempts==['https://music.youtube.com/watch?v=EXACT','https://music.youtube.com/watch?v=NEW'], attempts
    source=job['files'][0];assert source.name=='01 Exact Song.mp3'
    print('PASS: full simulated job: first verified URL fails, deep rescue succeeds, final coverage 1/1')
    # Add an unrelated file and same-ID wrong-duration file: neither is associated with this manifest.
    foreign=source.parent/'Other.mp3';make_mp3(foreign,other['url'])
    wrong=source.parent/'Wrong duration.mp3';make_mp3(wrong,url,duration=15)
    presence=app.manifest_presence([song],[source,foreign,wrong],source.parent,False)
    assert presence['associated_files']==[source]
    print('PASS: foreign and wrong-duration MP3 are excluded from final membership')
    job['files']=[source,foreign,wrong]
    assert list(app.exportable_files(job))==[source.name]
    original=hashlib.sha256(source.read_bytes()).hexdigest()
    for fmt in AUDIO_FORMATS:
        dst=root/'Esportazione à'/('01 Prova.'+fmt)
        export_audio(source,dst,fmt,ffmpeg)
        output=File(dst);assert 1.8 < output.info.length < 2.3
        if fmt in {'mp3','wav','aiff'}:
            assert output.tags['TIT2'].text[0]=='Exact Song' and output.tags.getall('APIC')[0].data==cover
        elif fmt=='m4a':
            assert output.tags['\xa9nam'][0]=='Exact Song' and bytes(output.tags['covr'][0])==cover
        elif fmt=='flac':
            assert output.tags['title'][0]=='Exact Song' and output.pictures[0].data==cover
        else:
            from mutagen.flac import Picture
            assert output.tags['title'][0]=='Exact Song' and Picture(base64.b64decode(output.tags['metadata_block_picture'][0])).data==cover
        assert hashlib.sha256(source.read_bytes()).hexdigest()==original
        try:export_audio(source,dst,fmt,ffmpeg)
        except FileExistsError:pass
        else:raise AssertionError('Export overwrite permitted')
        print(f'PASS: actual {fmt.upper()} conversion, duration, title, cover, no overwrite, original SHA-256 unchanged')
    # MP3 Auto must preserve bytes; each fixed setting must actually encode at that bitrate.
    assert hashlib.sha256((root/'Esportazione à'/'01 Prova.mp3').read_bytes()).hexdigest()==original
    for bitrate in ('128k', '192k', '256k', '320k'):
        dst=root/'Esportazione à'/('Fixed '+bitrate+'.mp3')
        export_audio(source,dst,'mp3',ffmpeg,bitrate)
        checked=MP3(dst)
        assert abs(checked.info.bitrate-int(bitrate[:-1])*1000)<=1000, (bitrate,checked.info.bitrate)
        assert checked.tags['TIT2'].text[0]=='Exact Song' and checked.tags.getall('APIC')[0].data==cover
        assert checked.tags['WOAS'].url==url and 1.8 < checked.info.length < 2.3
        assert hashlib.sha256(source.read_bytes()).hexdigest()==original
        try:export_audio(source,dst,'mp3',ffmpeg,bitrate)
        except FileExistsError:pass
        else:raise AssertionError('MP3 overwrite permitted')
        print(f'PASS: fixed MP3 {bitrate}, measured bitrate, ID3 artwork, URL, source SHA-256 and no overwrite')
    for fmt, bitrate in [('mp3','invalid'), ('mp3',None), ('mp3',320), ('mp3',[]), ('flac','320k')]:
        invalid=root/('invalid.'+fmt)
        try:export_audio(source,invalid,fmt,ffmpeg,bitrate)
        except ValueError:pass
        else:raise AssertionError('Invalid bitrate accepted')
        assert not invalid.exists()
    # Run API handler with stubbed Flask; actual worker and conversion remain real.
    class ImmediateThread:
        def __init__(self,target,args,daemon):self.target=target;self.args=args
        def start(self):self.target(*self.args)
    with patch.object(app.request,'get_json',return_value={'format':'wav','file':'../Other.mp3'}):
        assert app.api_export(jid)[1]==404
    with patch.object(app.request,'get_json',return_value={'format':'wav','file':source.name}),patch.object(app,'threading',types.SimpleNamespace(Thread=ImmediateThread)):
        assert app.api_export(jid)[0][0]['ok']
    # Replace only the app module reference: Windows subprocess uses real threading.Thread.
    status=app.api_export_status(jid)[0][0]; assert status['status']=='done' and status['completed']==1 and Path(status['folder'],source.with_suffix('.wav').name).exists(), status
    assert hashlib.sha256(source.read_bytes()).hexdigest()==original
    print('PASS: export API selection rejects traversal; real export worker and status succeed')
    # Metadata refresh preserves source identity and audio duration without a downloader.
    refresh_mp3_tags(source,{**song,'name':'Nuovo titolo'})
    assert ID3(source)['TIT2'].text[0]=='Nuovo titolo' and ID3(source)['WOAS'].url==url
    assert ID3(source).getall('APIC')[0].data==cover and 1.8 < MP3(source).info.length < 2.3
    assert foreign.exists() and wrong.exists()
    print('PASS: direct tag refresh preserves source URL, artwork, duration, unrelated files')
