"""Desktop library reads only explicit export membership; native folder requests use an ID."""
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from test_m2_catalog_export import app


def main():
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        index = root / 'state' / 'index.json'
        destination = root / 'music'
        folder = destination / 'Album'
        folder.mkdir(parents=True)
        (folder / '01.flac').write_bytes(b'output')
        (folder / 'foreign.flac').write_bytes(b'foreign')
        key = 'desktop-export:flac:fixture'
        entry = dict(export_format='flac', layout='content', destination_root=str(destination),
                     content_folder='Album', title='Album', files=['Album/01.flac', 'Album/02.flac',
                     'Album/01.flac', '../escape.flac', str(folder / 'foreign.flac'), 'Album/other.mp3'])
        expected = dict(id=key, title='Album', format='flac', layout='content', folder=str(folder),
                        available=1, tracked=2, can_open=True)
        assert app.desktop_library_entry(key, entry) == expected
        for invalid in [dict(content_folder='..'), dict(content_folder='a/b'), dict(content_folder='a\\b'),
                        dict(destination_root='relative'), dict(destination_root=str(app.BASE_DIR)),
                        dict(export_format=[]), dict(layout=[]), dict(files=[]), dict(content_folder='')]:
            assert app.desktop_library_entry(key, {**entry, **invalid}) is None, invalid
        assert app.desktop_library_entry('legacy', entry) is None
        (folder / '01.flac').unlink()
        assert app.desktop_library_entry(key, entry)['available'] == 0
        with patch.object(app, 'INDEX_PATH', index), patch.object(app, 'RUNTIME_ROOT', index.parent):
            app.save_index({key: entry, 'legacy': {'folder': 'Legacy'}})
            if '--unit-only' not in sys.argv:
                route(key, {**expected, 'available': 0})
        print('PASS: desktop library explicit membership, missing outputs, invalid and legacy entries excluded')


def route(key, expected):
    token, capability = 'ab' * 32, 'cd' * 32
    with patch.object(app, 'SESSION_TOKEN', token), patch.object(app, 'LOCAL_EXPORT_TOKEN', capability), \
         patch.object(app, 'DESKTOP_SPIKE', 'preview-catalog'), patch.object(app, 'DESKTOP_PREVIEW_CATALOG', True):
        client = app.app.test_client()
        base = f'http://127.0.0.1:{app.PORT}'
        auth = {app.SESSION_HEADER: token}
        parent = {**auth, 'X-Track-To-File-Local-Export': capability}
        library, folder = '/api/local-export/library', '/api/local-export/folder'
        for headers in ({}, auth):
            assert client.get(library, base_url=base, headers=headers).status_code == 403
            assert client.post(folder, json={'id': key}, base_url=base, headers=headers).status_code == 403
        assert client.get(library, base_url=base, headers=parent).json == {'entries': [expected]}
        assert client.post(folder, json={'id': key}, base_url=base, headers=parent).json == {'folder': expected['folder']}
        assert client.post(folder, json={'id': '/etc'}, base_url=base, headers=parent).status_code == 404
        assert client.post(folder, json={'folder': '/etc'}, base_url=base, headers=parent).status_code == 400
    print('PASS: library/folder parent-only API, unknown ID rejected')


if __name__ == '__main__':
    main()
