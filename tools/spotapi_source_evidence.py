"""Compare the published SpotAPI 1.2.8 source archive and audited wheel, without importing or building either."""
import hashlib
import io
import json
import tarfile
import zipfile
from pathlib import PurePosixPath
from urllib.parse import urlsplit
from urllib.request import urlopen

WHEEL_SHA256 = "dc5716b215ef207b97249a70347965981c30102899dbe727b1b5f1e643ba179e"
LIMIT = 16 * 1024 * 1024


def fetch(url, host):
    if urlsplit(url).scheme != "https" or urlsplit(url).netloc != host:
        raise ValueError("Unexpected artifact URL")
    with urlopen(url, timeout=30) as response:
        if urlsplit(response.geturl()).netloc != host or urlsplit(response.geturl()).scheme != "https":
            raise ValueError("Unexpected artifact redirect")
        data = response.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ValueError("Artifact size exceeds bound")
    return data


def compare(wheel_bytes, sdist_bytes):
    def package(path):
        return path.parts and path.parts[0] in {"spotapi", "v2"}

    def put(entries, name, data):
        if name in entries:
            raise ValueError("Duplicate archive entry")
        entries[name] = data

    wheel, source = {}, {}
    with zipfile.ZipFile(io.BytesIO(wheel_bytes)) as archive:
        for item in archive.infolist():
            path = PurePosixPath(item.filename)
            if item.is_dir() or not path.parts:
                continue
            if package(path):
                put(wheel, path.as_posix(), archive.read(item))
            elif path.name == "LICENSE" and path.parts[0].endswith(".dist-info"):
                put(wheel, "LICENSE", archive.read(item))
    size, count = 0, 0
    with tarfile.open(fileobj=io.BytesIO(sdist_bytes), mode="r|gz") as archive:
        for item in archive:
            count += 1
            size += item.size
            if count > 10000 or size > 64 * 1024 * 1024:
                raise ValueError("Source archive expansion exceeds bound")
            path = PurePosixPath(item.name)
            if not item.isfile() or path.is_absolute() or ".." in path.parts or len(path.parts) < 2:
                continue
            path = PurePosixPath(*path.parts[1:])
            if package(path) or path.as_posix() == "LICENSE":
                put(source, path.as_posix(), archive.extractfile(item).read())
    compared = sorted(set(wheel) & set(source))
    missing = sorted(set(wheel) - set(source))
    different = [name for name in compared if wheel[name] != source[name] and not (
        (PurePosixPath(name).suffix in {".py", ".pyi", ".json", ".sample", ".typed"} or name == "LICENSE")
        and wheel[name].replace(b"\r\n", b"\n") == source[name].replace(b"\r\n", b"\n"))]
    omitted = sorted(name for name in set(source) - set(wheel)
                     if name.startswith(("spotapi/", "v2/")) and name.endswith((".py", ".pyi")) and "/_tests/" not in name)
    return dict(compared=compared, missing_in_sdist=missing, different=different,
                missing_runtime_modules_in_wheel=omitted,
                exact_package_and_license=bool(compared and "LICENSE" in compared and not missing and not different and not omitted))


def published_sdist_evidence(wheel_path):
    wheel = wheel_path.read_bytes()
    if hashlib.sha256(wheel).hexdigest() != WHEEL_SHA256:
        raise ValueError("Wheel is not the previously audited 1.2.8 artifact")
    metadata = json.loads(fetch("https://pypi.org/pypi/spotapi/1.2.8/json", "pypi.org"))
    sdists = [item for item in metadata["urls"] if item["packagetype"] == "sdist" and item["filename"].lower() == "spotapi-1.2.8.tar.gz"]
    if len(sdists) != 1:
        raise ValueError("Expected one published 1.2.8 source archive")
    item = sdists[0]
    source = fetch(item["url"], "files.pythonhosted.org")
    digest = hashlib.sha256(source).hexdigest()
    if digest != item["digests"]["sha256"]:
        raise ValueError("Source archive SHA-256 mismatch")
    return {"wheel_sha256": WHEEL_SHA256, "sdist_sha256": digest, "sdist_url": item["url"], **compare(wheel, source)}


def main():
    import subprocess
    import sys
    from pathlib import Path

    source, wheels, output = map(Path, sys.argv[1:])
    pin = "2e7c51ccd12ef9b19e214d8a8fa3a4b139355f0b"
    def git(*args):
        return subprocess.check_output(["git", "-C", str(source), *args])
    if git("rev-parse", "HEAD").decode().strip() != pin:
        raise ValueError("Unexpected upstream comparison commit")
    matches = list(wheels.glob("spotapi-1.2.8-*.whl"))
    if len(matches) != 1:
        raise ValueError("Expected one exact SpotAPI wheel")
    # The pinned Git snapshot is retained as independent evidence. It is not
    # necessarily the source of the published 1.2.8 distribution.
    raw = matches[0].read_bytes()
    if hashlib.sha256(raw).hexdigest() != WHEEL_SHA256:
        raise ValueError("Wheel is not the previously audited 1.2.8 artifact")
    entries = set(git("ls-tree", "-r", "--name-only", "HEAD").decode().splitlines())
    tree = io.BytesIO()
    with tarfile.open(fileobj=tree, mode="w:gz") as archive:
        for name in sorted(entries):
            if not (name == "LICENSE" or name.startswith(("spotapi/", "v2/"))):
                continue
            data = git("show", "HEAD:" + name)
            item = tarfile.TarInfo("upstream/" + name)
            item.size = len(data)
            archive.addfile(item, io.BytesIO(data))
    upstream = compare(raw, tree.getvalue())
    report = {"source_commit": pin, "wheel": matches[0].name,
              "wheel_sha256": WHEEL_SHA256, "upstream_git_comparison": upstream,
              "release_approved": False, "live_access_approved": False}
    try:
        report["published_sdist"] = published_sdist_evidence(matches[0])
    except Exception as exc:
        report["published_sdist_error"] = str(exc)
        output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        raise
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if not report["published_sdist"]["exact_package_and_license"]:
        raise SystemExit("SpotAPI wheel/published source correspondence not established")
    print("PASS: exact audited SpotAPI wheel matches published source package and license")
    if not upstream["exact_package_and_license"]:
        print("REVIEW: pinned Git snapshot differs; see retained evidence")
    print("Candidate evidence only: no release or live service access approval")


if __name__ == "__main__":
    main()
