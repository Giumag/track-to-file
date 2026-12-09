"""Collect upstream source archives for the provider's identified copyleft packages.

Evidence only: matching version and archive digest do not prove complete corresponding source.
No package build, import or archive extraction is performed.
"""
import hashlib
import json
from pathlib import Path
import re
import sys
from urllib.parse import quote, urlsplit
from urllib.request import urlopen

PROJECTS = ('certifi', 'mutagen', 'pykakasi', 'spotapi', 'text-unidecode', 'unidecode')
SPOTAPI_SHA256 = '8535c820522e05e6959742e9e636d52a3c151b37130460ff47a46cae283577a1'
LIMIT = 64 * 1024 * 1024


def canonical(name):
    return re.sub(r'[-_.]+', '-', name).lower()


def fetch(url, host, limit):
    with urlopen(url, timeout=60) as response:
        final = urlsplit(response.geturl())
        if final.scheme != 'https' or final.netloc != host:
            raise ValueError(f'Unexpected download origin: {final.netloc}')
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError('Download exceeds size limit')
    return data


def collect(report, output, get=fetch):
    installed = {}
    for item in report['install']:
        metadata = item['metadata']
        name = canonical(metadata['name'])
        if name in installed:
            raise ValueError(f'Duplicate installed package: {name}')
        installed[name] = metadata['version']
    output.mkdir(parents=True, exist_ok=False)
    evidence = []
    for name in PROJECTS:
        version = installed[name]
        api = f'https://pypi.org/pypi/{name}/{quote(version, safe="")}/json'
        release = json.loads(get(api, 'pypi.org', 8 * 1024 * 1024))
        if canonical(release['info']['name']) != name or release['info']['version'] != version:
            raise ValueError(f'Unexpected release identity: {name} {version}')
        source, = [f for f in release['urls'] if f['packagetype'] == 'sdist' and not f.get('yanked')]
        filename = source['filename']
        expected = source['digests']['sha256']
        origin = urlsplit(source['url'])
        if (not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._+-]*\.(tar\.gz|zip)', filename)
                or origin.scheme != 'https' or origin.netloc != 'files.pythonhosted.org'
                or not re.fullmatch(r'[a-f0-9]{64}', expected)):
            raise ValueError(f'Invalid source archive metadata: {name}')
        if name == 'spotapi' and (version != '1.2.8' or expected != SPOTAPI_SHA256):
            raise ValueError('Source-built SpotAPI input changed')
        data = get(source['url'], 'files.pythonhosted.org', LIMIT)
        if len(data) != source['size'] or hashlib.sha256(data).hexdigest() != expected:
            raise ValueError(f'Source archive mismatch: {filename}')
        with (output / filename).open('xb') as file:
            file.write(data)
        evidence.append({'name': name, 'version': version, 'filename': filename,
                         'sha256': expected, 'url': source['url']})
        print(f'PASS: source archive {filename} SHA256 {expected}')
    (output / 'source-archives.json').write_text(json.dumps({
        'distribution_approved': False, 'archives': evidence}, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    report, output = map(Path, sys.argv[1:])
    collect(json.loads(report.read_text(encoding='utf-8-sig')), output)
