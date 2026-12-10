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
"$python" -E -s -B -c 'import sys; assert sys.version_info[:3] == (3, 13, 18); print(sys.version); print(sys.executable)' | tee "$work/evidence/python.log"
"$python" -E -s -B -m pip --isolated install --no-index --only-binary=:all: --find-links "$wheels" --require-hashes -r "$lock"
"$python" -E -s -B -m pip check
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
export PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1
export PATH="$resources/ffmpeg:/usr/bin:/bin"
"$python" -E -s -B "$resources/app/tests/spotdl_runtime_m2.py" | tee "$work/evidence/catalog.log"
"$python" -E -s -B "$resources/app/tests/spotdl_runtime_m2.py" --audio-contract | tee "$work/evidence/audio-contract.log"
"$python" -E -s -B "$resources/app/preview-formats.py" | tee "$work/evidence/formats.log"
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

# Test the real installation format on the native runner. Keep only evidence.
unset TTF_SMOKE_SCREENSHOT TTF_SMOKE_PROFILE
mkdir "$work/installed-profile"
export TTF_SMOKE_PROFILE="$work/installed-profile"
export TTF_SMOKE_SCREENSHOT="$work/evidence/installed-window.png"
if [[ $platform == darwin ]]; then
    # Ensure the runtime and GUI smoke have not changed signed resources.
    codesign --verify --deep --strict --verbose=4 "$bundle"
    # Copy from a read-only mounted DMG as an ordinary user. This does not
    # validate Gatekeeper/notarization or interactive drag-and-drop.
    mkdir "$work/dmg-content" "$work/dmg-mount" "$work/installed"
    ditto "$bundle" "$work/dmg-content/Track to File.app"
    ln -s /Applications "$work/dmg-content/Applications"
    image="$work/Track-to-File-alpha-$arch.dmg"
    hdiutil create -srcfolder "$work/dmg-content" -volname 'Track to File Alpha' -format UDZO "$image" > "$work/evidence/dmg-create.log"
    hdiutil verify "$image" >> "$work/evidence/dmg-create.log"
    shasum -a 256 "$image" > "$work/evidence/installer-sha256.txt"
    hdiutil attach -readonly -nobrowse -mountpoint "$work/dmg-mount" "$image" > "$work/evidence/dmg-mount.log"
    trap 'hdiutil detach "$work/dmg-mount"' EXIT
    ditto "$work/dmg-mount/Track to File.app" "$work/installed/Track to File.app"
    hdiutil detach "$work/dmg-mount" >> "$work/evidence/dmg-mount.log"
    trap - EXIT
    bundle="$work/installed/Track to File.app"
    codesign --verify --deep --strict --verbose=4 "$bundle"
    resources="$bundle/Contents/Resources"
    launcher="$bundle/Contents/MacOS/Electron"
else
    # AppImage is still a goal. On Ubuntu's restricted user-namespace
    # configuration a normal FUSE mount cannot supply a root setuid helper.
    # This internal .deb preserves the verified Chromium sandbox without
    # disabling it, altering host security settings or adding maintainer scripts.
    package=track-to-file-alpha
    prefix=/opt/$package
    command=/usr/bin/$package
    [[ ! -e "$prefix" && ! -e "$command" ]]
    if dpkg-query -W "$package" >/dev/null 2>&1; then
        echo 'A pre-existing package is installed; refusing to replace it' >&2
        exit 1
    fi
    mkdir -p "$work/deb/DEBIAN" "$work/deb/opt/$package" "$work/deb/usr/bin" "$work/deb/usr/share/applications"
    cp -a --no-preserve=ownership "$bundle/." "$work/deb/opt/$package/"
    chmod 4755 "$work/deb/opt/$package/chrome-sandbox"
    cat > "$work/deb/DEBIAN/control" <<'CONTROL'
Package: track-to-file-alpha
Version: 0.1.0~alpha1
Section: sound
Priority: optional
Architecture: amd64
Maintainer: Track to File contributors
Depends: libgtk-3-0t64, libnss3, libasound2t64, libgbm1, libxss1, libatk-bridge2.0-0t64, libdrm2, libxkbcommon0
Description: Internal Track to File native runtime test candidate
 Not cleared for distribution; intended only for the Ubuntu 24.04 CI runner.
CONTROL
    printf '%s\n' '#!/bin/sh' 'exec /opt/track-to-file-alpha/electron "$@"' > "$work/deb/usr/bin/$package"
    chmod 755 "$work/deb/usr/bin/$package"
    cat > "$work/deb/usr/share/applications/$package.desktop" <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=Track to File Alpha
Exec=track-to-file-alpha
Terminal=false
Categories=AudioVideo;Audio;
DESKTOP
    image="$work/track-to-file-alpha_0.1.0~alpha1_amd64.deb"
    dpkg-deb --root-owner-group --build "$work/deb" "$image" > "$work/evidence/deb-create.log"
    shasum -a 256 "$image" > "$work/evidence/installer-sha256.txt"
    trap 'sudo dpkg --remove "$package"' EXIT
    sudo dpkg --install "$image" | tee "$work/evidence/install.log"
    [[ $(stat -c '%u:%g:%a' "$prefix/chrome-sandbox") == 0:0:4755 ]]
    [[ $(stat -c '%u:%g' "$prefix") == 0:0 && ! -w "$prefix" ]]
    bundle="$prefix"
    resources="$bundle/resources"
    launcher="$command"
fi
export PATH="$resources/ffmpeg:/usr/bin:/bin"
"$resources/python/bin/python3" -E -s -B "$resources/app/tests/spotdl_runtime_m2.py" 2>&1 | tee "$work/evidence/installed-catalog.log"
"$resources/python/bin/python3" -E -s -B "$resources/app/tests/spotdl_runtime_m2.py" --audio-contract 2>&1 | tee "$work/evidence/installed-audio.log"
if [[ $platform == linux ]]; then
    xvfb-run -a "$launcher" --smoke --smoke-persistent-profile 2>&1 | tee "$work/evidence/installed-window.log"
else
    "$launcher" --smoke --smoke-persistent-profile 2>&1 | tee "$work/evidence/installed-window.log"
fi
grep -Fx 'PASS: worker uses persistent test profile' "$work/evidence/installed-window.log"
grep -Fx 'PASS: real Electron window, worker EOF and temporary cleanup on window close' "$work/evidence/installed-window.log"
printf '%s\n' 'user-owned sentinel' > "$TTF_SMOKE_PROFILE/unowned.txt"
if [[ $platform == linux ]]; then
    sudo dpkg --remove "$package" | tee "$work/evidence/uninstall.log"
    trap - EXIT
    [[ ! -e "$command" && ! -e "$prefix/electron" ]]
else
    codesign --verify --deep --strict --verbose=4 "$bundle"
    rm -rf -- "$work/installed/Track to File.app"
    [[ ! -e "$bundle" ]]
fi
grep -Fx 'user-owned sentinel' "$TTF_SMOKE_PROFILE/unowned.txt"
echo "PASS: internal $platform $arch installer, installed runtime and audio pipeline, retained user data (no distribution)"
