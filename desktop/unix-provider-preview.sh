#!/usr/bin/env bash
# Internal native bundle only. No package or binary upload.
set -euo pipefail
[[ $# == 4 && ! -e $1 ]]
source_root=$(cd "$(dirname "$0")/.." && pwd)
archive=$(realpath "$2")
wheels=$(realpath "$3")
lock=$(realpath "$4")
mkdir "$1"
work=$(cd "$1" && pwd)
mkdir "$work/evidence" "$work/stage"
case "$(uname -s):$(uname -m)" in
    Darwin:arm64) platform=darwin; arch=arm64 ;;
    Darwin:x86_64) platform=darwin; arch=x64 ;;
    Linux:x86_64) platform=linux; arch=x64 ;;
    *) echo 'Unsupported native bundle target' >&2; exit 1 ;;
esac
asset="electron-v45.6.1-$platform-$arch.zip"
base=https://github.com/electron/electron/releases/download/v45.6.1
curl --fail --location --retry 2 -o "$work/$asset" "$base/$asset"
curl --fail --location --retry 2 -o "$work/SHASUMS256.txt" "$base/SHASUMS256.txt"
(cd "$work" && awk -v asset="$asset" '
    { sub(/\r$/, "") }
    $2 == asset || $2 == "*" asset {
      count++
      if (NF != 2 || length($1) != 64 || $1 !~ /^[[:xdigit:]]+$/) exit 1
      print $1 "  " asset
    }
    END { if (count != 1) exit 1 }
' SHASUMS256.txt | tee evidence/electron-sha256.txt | shasum -a 256 -c -)
if [[ $platform == darwin ]]; then
    ditto -x -k "$work/$asset" "$work/stage"
    resources="$work/stage/Electron.app/Contents/Resources"
else
    unzip -q "$work/$asset" -d "$work/stage"
    resources="$work/stage/resources"
fi
# The Python archive has already passed upstream release-attestation verification.
tar -xzf "$archive" -C "$resources"
python="$resources/python/bin/python3"
"$python" -E -s -c 'import sys; assert sys.version_info[:3] == (3, 13, 18); print(sys.version); print(sys.executable)' | tee "$work/evidence/python.log"
"$python" -E -s -m pip --isolated install --no-index --only-binary=:all: --find-links "$wheels" --require-hashes -r "$lock"
"$python" -E -s -m pip check
# Reuse the signed-source audio recipe on this native host.
bash "$source_root/desktop/build-audio-ffmpeg.sh" "$work/audio" 2>&1 | tee "$work/evidence/audio-build.log"
(cd "$work/audio" && shasum -a 256 -c evidence/binary-sha256.txt)
mkdir "$resources/ffmpeg" "$resources/app"
cp "$work/audio/ffmpeg" "$work/audio/ffprobe" "$resources/ffmpeg/"
cp "$work/audio/evidence/"{COPYING.LGPLv2.1,COPYING.LGPLv3,LICENSE.md} "$resources/ffmpeg/"
cp -R "$work/audio/evidence/licenses" "$resources/ffmpeg/"
for file in app.py audio_export.py track_matcher.py user_state.py instance_lock.py provider_environment.py spotify_links.py musicbrainz_preview.py commons_audio.py spotdl_catalog.py VERSION LICENSE THIRD_PARTY_NOTICES.md static templates; do
    cp -R "$source_root/$file" "$resources/app/"
done
mkdir "$resources/app/desktop" "$resources/app/tests"
for file in main.cjs preload.cjs local_menu_smoke.cjs export_fixture.py; do
    cp "$source_root/desktop/$file" "$resources/app/desktop/"
done
cp "$source_root/tests/spotdl_runtime_m2.py" "$resources/app/tests/"
cp "$source_root/desktop/windows-preview-formats.py" "$resources/app/preview-formats.py"
printf '%s\n' '{"name":"track-to-file","productName":"Track to File","version":"0.1.0-alpha.1","main":"desktop/main.cjs","private":true}' > "$resources/app/package.json"
# Move the complete bundle before launching: no dependency on its build path.
mv "$work/stage" "$work/Relocated Preview"
if [[ $platform == darwin ]]; then
    bundle="$work/Relocated Preview/Electron.app"
    resources="$bundle/Contents/Resources"
    launcher="$bundle/Contents/MacOS/Electron"
    # Ad-hoc signing is internal-only; no Gatekeeper changes or notarization claims.
    codesign --force --deep --sign - "$bundle"
    codesign --verify --deep --strict "$bundle"
else
    bundle="$work/Relocated Preview"
    resources="$bundle/resources"
    launcher="$bundle/electron"
    # The verified Chromium helper is configured on the disposable CI runner only.
    [[ -f "$bundle/chrome-sandbox" && ! -L "$bundle/chrome-sandbox" ]]
    sudo chown root:root "$bundle/chrome-sandbox"
    sudo chmod 4755 "$bundle/chrome-sandbox"
    [[ $(stat -c '%u:%g:%a' "$bundle/chrome-sandbox") == 0:0:4755 ]]
fi
python="$resources/python/bin/python3"
unset PYTHONHOME PYTHONPATH PYTHONUSERBASE PYTHONSTARTUP PYTHONINSPECT TTF_PYTHON
export PYTHONNOUSERSITE=1
export PATH="$resources/ffmpeg:/usr/bin:/bin"
"$python" -E -s "$resources/app/tests/spotdl_runtime_m2.py" | tee "$work/evidence/catalog.log"
"$python" -E -s "$resources/app/tests/spotdl_runtime_m2.py" --audio-contract | tee "$work/evidence/audio-contract.log"
"$python" -E -s "$resources/app/preview-formats.py" | tee "$work/evidence/formats.log"
export TTF_SMOKE_PROFILE="$work/profile"
mkdir "$TTF_SMOKE_PROFILE"
export TTF_SMOKE_SCREENSHOT="$work/evidence/window.png"
if [[ $platform == linux ]]; then
    # The spaced relocation passed Python/audio tests, but Chromium's Linux
    # zygote failed to exec the truncated executable path (run 48365290952).
    # Exercise the normal space-free mount layout without disabling sandboxing.
    mv "$bundle" "$work/relocated-preview"
    bundle="$work/relocated-preview"
    launcher="$bundle/electron"
    export PATH="$bundle/resources/ffmpeg:/usr/bin:/bin"
    printf '%s\n' 'BLOCKED: Electron Linux launch from a spaced bundle path; runtime/audio tested before relocation to space-free bundle.' | tee "$work/evidence/linux-path-limit.txt"
    xvfb-run -a "$launcher" --smoke --smoke-persistent-profile 2>&1 | tee "$work/evidence/window.log"
else
    "$launcher" --smoke --smoke-persistent-profile 2>&1 | tee "$work/evidence/window.log"
fi
grep -Fx 'PASS: worker uses persistent test profile' "$work/evidence/window.log"
grep -Fx 'PASS: real Electron window, worker EOF and temporary cleanup on window close' "$work/evidence/window.log"
echo 'PASS: relocated native bundle with embedded Python, source-built FFmpeg, actual spotDL audio pipeline and Electron window (no distribution)'
