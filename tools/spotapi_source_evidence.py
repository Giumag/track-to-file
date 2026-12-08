"""Compare exact SpotAPI wheel payload with a pinned upstream Git tree, without importing either."""
import json
import subprocess
import sys
import zipfile
from pathlib import Path, PurePosixPath

PIN = "2e7c51ccd12ef9b19e214d8a8fa3a4b139355f0b"
source, wheels, output = map(Path, sys.argv[1:])
def git(*args):
    return subprocess.check_output(["git", "-C", str(source), *args])
assert git("rev-parse", "HEAD").decode().strip() == PIN
matches = list(wheels.glob("spotapi-1.2.8-*.whl"))
if len(matches) != 1:
    raise ValueError("Expected one exact SpotAPI wheel")
tree = set(git("ls-tree", "-r", "--name-only", "HEAD").decode().splitlines())
def normalize(data):
    return data.replace(b"\r\n", b"\n")
compared, mismatched, missing = [], [], []
with zipfile.ZipFile(matches[0]) as archive:
    for item in archive.infolist():
        path = PurePosixPath(item.filename)
        if item.is_dir() or not path.parts:
            continue
        if path.parts[0] in {"spotapi", "v2"}:
            name = path.as_posix()
        elif path.name == "LICENSE" and path.parts[0].endswith(".dist-info"):
            name = "LICENSE"
        else:
            continue
        if name not in tree:
            missing.append(name)
            continue
        compared.append(name)
        actual, expected = archive.read(item), git("show", "HEAD:" + name)
        if actual != expected and not (
            (path.suffix in {".py", ".pyi", ".json", ".sample", ".typed"} or name == "LICENSE")
            and normalize(actual) == normalize(expected)
        ):
            mismatched.append(name)
runtime = {p for p in tree if p.startswith(("spotapi/", "v2/")) and "/_tests/" not in p and p.endswith((".py", ".pyi"))}
omitted = sorted(runtime - set(compared))
report = {"source_commit": PIN, "wheel": matches[0].name, "compared": sorted(compared),
          "missing_in_source": sorted(missing), "different": sorted(mismatched),
          "missing_runtime_modules_in_wheel": omitted, "license_compared": "LICENSE" in compared}
output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
print("SpotAPI source comparison: compared", len(compared), "missing", len(missing),
      "different", len(mismatched), "omitted", len(omitted))
if not compared or missing or mismatched or omitted or not report["license_compared"]:
    raise SystemExit("SpotAPI wheel/source correspondence not established; review evidence")
print("PASS: compared SpotAPI package payload and license match pinned source (text line endings normalized)")
