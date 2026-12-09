"""Fixed synthetic network responses for the developer-only real Electron smoke."""
import hashlib
import io
import json
import os
import runpy
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from mutagen.id3 import ID3, TIT2, UFID, TSRC

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import commons_audio
import musicbrainz_preview as mb
from test_m2_catalog_manifest import ID, REC, release

URL = 'https://open.spotify.com/album/ABC123'
ARTIST_URL = 'https://open.spotify.com/artist/ABC123'
MEDIA = 'https://upload.wikimedia.org/wikipedia/commons/a/ab/Fixture.mp3'


def main():
    root = Path(os.environ.pop('TTF_CATALOG_SMOKE_ROOT'))
    assert root.is_absolute() and root.is_dir() and os.environ.get('TTF_DESKTOP_SPIKE') == 'preview-catalog'
    source = root / 'Fixture.mp3'
    subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-f', 'lavfi', '-i', 'sine=frequency=440:duration=1', '-n', str(source)], check=True)
    tags = ID3(source)
    tags.add(TIT2(encoding=3, text=['Original fixture']))
    tags.add(UFID(owner='http://musicbrainz.org', data=ID.encode('ascii')))
    tags.add(TSRC(encoding=3, text=['USABC2300001']))
    tags.save(source)
    audio = source.read_bytes()
    song = dict(url='https://open.spotify.com/track/Fixture123', name='First', artists=['Artist'],
                album_artist='Various Artists', album_name='Album', duration=1, isrc='USABC2300001',
                track_number=1, disc_number=1, list_url='https://open.spotify.com/playlist/Fixture123',
                list_name='Native playlist', list_length=2)
    (root / 'Fixture.spotdl').write_text(json.dumps([{**song, 'list_position': 1},
                                                   {**song, 'list_position': 2}]), encoding='utf-8')
    recording = {**REC, 'length': 1000}
    catalog = release()
    catalog['artist-credit'][0]['artist'] = {'id': ID}
    for medium in catalog['media']:
        medium['tracks'][0]['recording'] = recording

    def catalog_json(path, *, wait=False):
        if path.startswith('url?'):
            resource = parse_qs(urlsplit(path).query)['resource']
            if resource == [ARTIST_URL]:
                return {'resource': ARTIST_URL, 'relations': [{'target-type': 'artist', 'artist': {'id': ID, 'name': 'Artist'}}]}
            assert resource == [URL]
            return {'resource': URL, 'relations': [{'target-type': 'release', 'release': {'id': ID, 'title': 'Album'}}]}
        if path.startswith('release?'):
            assert parse_qs(urlsplit(path).query)['artist'] == [ID]
            return {'release-count': 1, 'release-offset': 0, 'releases': [catalog]}
        assert path.startswith('release/' + ID + '?')
        if (root / 'updated-metadata').exists():
            catalog['date'] = '2025-01-02'
        return catalog

    def open_url(url):
        if url.startswith('https://commons.wikimedia.org/w/api.php?'):
            query = parse_qs(urlsplit(url).query)
            if query.get('generator') == ['search']:
                assert query['gsrsearch'] == [f'"{ID}" OR "USABC2300001"']
            else:
                assert query['titles'] == ['File:Fixture.mp3']
            info = dict(url=MEDIA, size=len(audio), sha1=hashlib.sha1(audio).hexdigest(), mime='audio/mpeg',
                        extmetadata={'LicenseUrl': {'value': 'https://creativecommons.org/publicdomain/zero/1.0/'}, 'LicenseShortName': {'value': 'CC0'}})
            return io.BytesIO(json.dumps({'query': {'pages': [{'ns': 6, 'title': 'File:Fixture.mp3', 'imageinfo': [info]}]}}).encode())
        assert url == MEDIA
        hold = root / 'hold-next-download'
        if hold.exists():
            (root / 'download-held').touch()
            deadline = time.monotonic() + 15
            while hold.exists():
                if time.monotonic() > deadline:
                    raise RuntimeError('Smoke transfer hold timed out')
                time.sleep(0.05)
        failure = root / 'fail-next-download'
        if failure.exists():
            failure.unlink()
            return io.BytesIO(b'invalid')
        return io.BytesIO(audio)

    mb._catalog_json = catalog_json
    commons_audio._open = open_url
    runpy.run_path(str(ROOT / 'app.py'), run_name='__main__')


if __name__ == '__main__':
    main()
