#!/usr/bin/env bash
# Source evidence and advisory lookup only. No binary distribution or builds.
set -euo pipefail
out="$(realpath -m "$1")"
mkdir -p "$out"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
electron=5be310e6f2e0fe786f6496fb7cfbf113f99c8139
chromium=1a2e4e6fe632976b81792a677a258fff32de7c05
ffmpeg=9db86ce5b5b454dfc96c435f9f0723012980c37f
# Refuse to silently audit a different Electron version.
grep -Fq 'electron-v45.6.1-win32-x64.zip' desktop/windows-preview.ps1
fetch_commit() {
    git init -q "$1"
    git -C "$1" fetch --no-tags --depth=1 "$2" "$3"
    test "$(git -C "$1" rev-parse FETCH_HEAD)" = "$3"
    git -C "$1" checkout --detach -q FETCH_HEAD
}
fetch_commit "$work/electron" https://github.com/electron/electron.git "$electron"
fetch_commit "$work/ffmpeg" https://chromium.googlesource.com/chromium/third_party/ffmpeg.git "$ffmpeg"
grep -Fq '156.0.8078.129' "$work/electron/DEPS"
grep -Fq 'is_component_ffmpeg = true' "$work/electron/build/args/release.gn"
curl --fail --silent --show-error --location --retry 2 --max-time 90 \
    "https://raw.githubusercontent.com/chromium/chromium/$chromium/DEPS" \
    -o "$out/chromium-DEPS.txt"
grep -Fq "$ffmpeg" "$out/chromium-DEPS.txt"
git -C "$work/electron" archive --format=tar.gz --prefix=electron-45.6.1/ \
    -o "$out/electron-45.6.1-source.tar.gz" "$electron"
git -C "$work/ffmpeg" archive --format=tar.gz --prefix=chromium-ffmpeg-base/ \
    -o "$out/chromium-ffmpeg-base.tar.gz" "$ffmpeg"
# Electron applies patches in the order recorded in .patches.
while IFS= read -r patch || [ -n "$patch" ]; do
    [ -n "$patch" ] || continue
    case "$patch" in */*|..*|-*) echo "Unexpected patch name: $patch" >&2; exit 1;; esac
    git -C "$work/ffmpeg" apply --index "$work/electron/patches/ffmpeg/$patch"
done < "$work/electron/patches/ffmpeg/.patches"
tree="$(git -C "$work/ffmpeg" write-tree)"
git -C "$work/ffmpeg" archive --format=tar.gz --prefix=chromium-ffmpeg-patched/ \
    -o "$out/chromium-ffmpeg-patched.tar.gz" "$tree"
printf 'electron=%s\nchromium=%s\nffmpeg_base=%s\nffmpeg_patched_tree=%s\n' \
    "$electron" "$chromium" "$ffmpeg" "$tree" > "$out/source-revisions.txt"
(cd "$out"; sha256sum *.tar.gz chromium-DEPS.txt source-revisions.txt > SHA256SUMS.txt)
echo 'PASS: pinned Electron source, Chromium FFmpeg base and applied Electron patches'
# Public package/version identifiers only. No personal data and no application telemetry.
python3 - "$out" <<'PY'
import datetime
import json
from pathlib import Path
import re
import sys
import urllib.request

queries = []
for line in Path("desktop/windows-preview-requirements.txt").read_text().splitlines():
    if not line.strip() or line.lstrip().startswith("#"):
        continue
    m = re.fullmatch(r"([A-Za-z0-9_.-]+)==([^ ]+) --hash=sha256:[0-9a-f]{64}", line)
    if not m:
        raise ValueError(f"Unexpected lock entry: {line}")
    queries.append({"package": {"name": m[1], "ecosystem": "PyPI"}, "version": m[2]})
queries.append({"package": {"name": "electron", "ecosystem": "npm"}, "version": "45.6.1"})
request = urllib.request.Request("https://api.osv.dev/v1/querybatch",
                                 data=json.dumps({"queries": queries}).encode(),
                                 headers={"Content-Type": "application/json"})
with urllib.request.urlopen(request, timeout=60) as response:
    result = json.load(response)["results"]
if len(result) != len(queries) or any("next_page_token" in r for r in result):
    raise ValueError("Incomplete OSV result; manual review required")
report = {"checked_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
          "scope": "Locked PyPI wheels and Electron npm package; not a full native runtime CVE audit",
          "results": [{"query": q, "result": r} for q, r in zip(queries, result)]}
(Path(sys.argv[1]) / "osv-report.json").write_text(json.dumps(report, indent=2) + "\n")
hits = [(q["package"]["name"], v["id"]) for q, r in zip(queries, result) for v in r.get("vulns", [])]
if hits:
    print("Advisories require review:", hits)
    raise SystemExit(1)
print(f"PASS: OSV returned no advisories for {len(queries)} queried package versions")
PY
