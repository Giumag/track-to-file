"""P0 desktop admission and real child process plumbing (synthetic spotDL module)."""
from collections import deque
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import subprocess
import sys
import tempfile

from test_v35_helpers import app

URL = 'https://open.spotify.com/track/FixtureA'
CREDENTIALS = ('fixture-id', 'fixture-secret', 'fixture-token')
SESSION = 'ab' * 32
PARENT = 'cd' * 32


def main():
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        dest = root / 'Music $literal à'
        dest.mkdir()
        data = root / 'data'
        data.mkdir()
        package = root / 'spotdl' / 'console'
        package.mkdir(parents=True)
        (package.parent / '__init__.py').touch()
        (package / '__init__.py').touch()
        (package.parent / '__main__.py').write_text(
            'from spotdl.console.entry_point import console_entry_point\n'
            'console_entry_point()\n', encoding='utf-8')
        (package / 'entry_point.py').write_text(
            'import sys\n'
            'def console_entry_point():\n'
            '    assert sys.argv[1:3] == ["save", "https://open.spotify.com/track/FixtureA"]\n'
            '    assert "--use-official-api" in sys.argv and "--no-cache" in sys.argv\n'
            '    assert sys.argv[sys.argv.index("--client-id")+1] == "fixture-id"\n'
            '    assert sys.argv[sys.argv.index("--client-secret")+1] == "fixture-secret"\n'
            '    assert sys.argv[sys.argv.index("--auth-token")+1] == "fixture-token"\n'
            '    print("fixture-id fixture-secret fixture-token")\n', encoding='utf-8')
        with patch.multiple(app, DESKTOP_SPIKE='preview-catalog', DESKTOP_PREVIEW_CATALOG=True,
                            SESSION_TOKEN=SESSION, LOCAL_EXPORT_TOKEN=PARENT, SPOTDL_OFFICIAL=True,
                            _spotdl_credentials=CREDENTIALS, PROVIDER_WORK=root, DATA_ROOT=data,
                            jobs={}, exports={}, processes={}, desktop_export_closing=False):
            auth = {app.SESSION_HEADER: SESSION}
            parent = {**auth, 'X-Track-To-File-Local-Export': PARENT}
            payload = dict(url=URL, destination_root=str(dest), bitrate='192k', layout='flat')
            def request(path, headers, method='POST', body=payload):
                return SimpleNamespace(host=f'127.0.0.1:{app.PORT}', headers=headers, path=path,
                                       method=method, get_json=lambda **_: body)
            with patch.object(app, 'request', request('/api/start', auth)):
                assert app.reject_external_requests()[1] == 403
            with patch.object(app, 'request', request('/api/start', parent)), \
                 patch.object(app.threading, 'Thread') as thread:
                assert app.reject_external_requests() is None
                response = app.api_start()
                job_id = response[0][0]['job_id']
                args = thread.call_args.kwargs
                assert args['target'] is app.run_spotdl
                assert args['args'][1] == URL
                assert args['args'][2]['destination_root'] == str(dest)
                assert args['args'][2]['bitrate'] == '192k'
                assert args['args'][2]['layout'] == 'flat'
                thread.return_value.start.assert_called_once()
                assert app.api_start()[1] == 409
            with patch.object(app, 'request', request('/api/status/' + job_id, auth, 'GET')):
                assert app.reject_external_requests() is None
            for route in ('/api/clear/' + job_id, '/api/cancel/' + job_id, '/api/open-folder/' + job_id):
                with patch.object(app, 'request', request(route, auth)):
                    assert app.reject_external_requests()[1] == 403
            for route in ('/api/cancel/' + job_id, '/api/open-folder/' + job_id):
                with patch.object(app, 'request', request(route, parent)):
                    assert app.reject_external_requests() is None
            with patch.object(app, 'SPOTDL_OFFICIAL', False), patch.object(app, 'request', request('/api/start', parent)):
                assert app.reject_external_requests()[1] == 403
            app.jobs[job_id]['status'] = 'error'
            for change in ({'url': 'https://open.spotify.com/album/FixtureAlbum'}, {'destination_root': str(data)}, {'destination_root': 'relative'}):
                with patch.object(app, 'request', request('/api/start', parent, body={**payload, **change})):
                    assert app.api_start()[1] == 400
            app.jobs[job_id] = {'logs': deque(), 'cancel_requested': False}
            cmd = app.build_manifest_command(URL, root / 'fixture.spotdl', entity_type='track', options={})
            with patch.object(app.subprocess, 'Popen', wraps=subprocess.Popen) as spawn:
                assert app.run_process(job_id, cmd) == 0, list(app.jobs[job_id]['logs'])
                assert all(secret not in str(spawn.call_args.args[0]) for secret in CREDENTIALS)
            assert list(app.jobs[job_id]['logs']) == ['[redacted] [redacted] [redacted]']
            assert not app.processes
            app.jobs[job_id]['cancel_requested'] = True
            with patch.object(app.subprocess, 'Popen') as spawn:
                assert app.run_process(job_id, cmd) == -1
                spawn.assert_not_called()
    print('PASS: desktop parent-only admission, native literal path, original worker dispatch, single active job, cancellation, real subprocess official flags and redacted credentials (synthetic CLI)')


if __name__ == '__main__':
    main()
