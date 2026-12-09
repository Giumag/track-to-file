# Third-party notices (inventory draft, not distribution-ready)

spotDL MIT; Mutagen GPL-2.0-or-later; FFmpeg LGPL/GPL depending on actual build. Flask/Waitress and transitive dependencies must be verified against exact installed artifacts; yt-dlp distribution licensing and Deno/Python runtime notices also require verification. See DEPENDENCIES.md. No third-party binaries are shipped here. Project license GPL-3.0-or-later was approved by the rights holder on 2026-12-08. This does not relicense third-party software. Before release, include exact notices, licenses, source availability and build configuration where required.

## Windows offline alpha (source-built audio candidate)

This preview is limited to authorized local MP3 conversion. No spotDL, yt-dlp or Deno provider runtime is bundled. The tested installer remains internal.

| Component | Version | License / notice location |
| --- | --- | --- |
| Electron | 45.6.1 | MIT; root LICENSE and LICENSES.chromium.html, including Chromium and Node.js third-party notices |
| CPython | 3.14.11 (candidate) | Python Software Foundation license and incorporated notices; resources/python/LICENSE.txt |
| FFmpeg | 9.1 | LGPL candidate (no --enable-gpl or --enable-nonfree); resources/ffmpeg/LICENSE.md, COPYING.LGPLv2.1, COPYING.LGPLv3, ffmpeg-license.txt |
| LAME | 4.0 | LGPL; resources/ffmpeg/licenses/LAME-COPYING and LAME-LICENSE |
| libogg | 1.3.6 | BSD-style; resources/ffmpeg/licenses/libogg-COPYING |
| libvorbis | 1.3.7 | BSD-style; resources/ffmpeg/licenses/libvorbis-COPYING |
| Opus | 1.6.1 | BSD-style; resources/ffmpeg/licenses/Opus-COPYING |
| Mutagen | 1.47.0 | GPL-2.0-or-later; installed wheel metadata and pinned source archive |
| Flask, Waitress, Blinker, Click, ItsDangerous, Jinja2, MarkupSafe, Werkzeug, Colorama | Exact versions in desktop/windows-preview-requirements.txt | Preserve installed dist-info metadata and license files; individual review pending |

FFmpeg is a separate executable invoked by the application, not linked into Electron or Python. The audio source kit includes the exact five source archives, checksums, build recipe, signing material, compiler inventory and FFmpeg configuration. The same-run source kit also includes the pinned Mutagen sdist, wheel report and exact checked-out application source with commit identifier. Do not remove the license notices or restrict lawful modification/replacement of the audio executable. Publish the exact corresponding source kit alongside any future binary release, not a mutable upstream branch or expiring CI artifact.

Sources: https://ffmpeg.org/legal.html ; https://pypi.org/project/mutagen/1.47.0/ ; https://github.com/electron/electron/tree/v45.6.1 ; https://www.python.org/downloads/release/python-31411/ .

Still open: exact Electron/Chromium third-party source obligations, wheel license and provenance review, toolchain runtime notices, codec patent considerations, dependency vulnerability review, compiler version/license confirmation, and clean-machine manual test. Source-kit generation is a concrete compliance improvement, not legal clearance or public release authorization.

### Electron's separate FFmpeg shared library

The Electron 45.6.1 binary also includes its own FFmpeg DLL, distinct from the local conversion executable. Preserve the upstream DLL, MIT license and Chromium notices. Electron's release build arguments enable a shared FFmpeg component; the exact upstream revisions and Electron patches are documented at:

- Electron release: https://github.com/electron/electron/releases/tag/v45.6.1
- Electron dependency pins: https://github.com/electron/electron/blob/v45.6.1/DEPS
- Chromium 156.0.8078.129 dependency pins: https://github.com/chromium/chromium/blob/156.0.8078.129/DEPS
- Chromium FFmpeg base commit `9db86ce5b5b454dfc96c435f9f0723012980c37f`: https://chromium.googlesource.com/chromium/third_party/ffmpeg/+/9db86ce5b5b454dfc96c435f9f0723012980c37f
- Electron patch set: https://github.com/electron/electron/tree/v45.6.1/patches/ffmpeg
- Release build arguments: https://github.com/electron/electron/blob/v45.6.1/build/args/release.gn

These pins identify the base source and patch set, not a verified complete corresponding-source archive for the DLL. Confirm source availability and build/replacement requirements before redistribution; do not claim that the separate audio executable's source kit covers this DLL.

The wheel notice inventory now checks that every installed wheel in the pip report has a nonempty notice file and records its SHA-256. It does not certify license compatibility or security. Electron 45.6.2 (2026-12-08) has two documented functional fixes; the runtime remains at the previously tested 45.6.1 during this packaging checkpoint. Review before publishing. Release notes: https://releases.electronjs.org/release/v45.6.2 .

### Source retrieval and advisory evidence

The separate alpha-release-evidence CI workflow retrieves Electron's pinned commit `5be310e6f2e0fe786f6496fb7cfbf113f99c8139`, checks Chromium's pinned DEPS at `1a2e4e6fe632976b81792a677a258fff32de7c05`, archives the exact Chromium FFmpeg base and applies Electron's recorded patch order to archive the patched tree. It retains the full Electron source archive (including its build scripts and patch files), source hashes and revisions. It does not rebuild the DLL or guarantee complete corresponding-source compliance; check actual binary and required build inputs. The job also queries OSV for the pinned Python wheels and Electron package versions. Native CPython, Chromium, FFmpeg and toolchain advisories remain outside that package lookup. No binary asset is published. A failed or incomplete lookup is not a pass. Evidence collection runs independently of the expensive Windows build.

### Static Windows toolchain notices

The audio executable is statically linked; absence of imported MSYS2 DLLs does not remove copyright obligations. Copy the actual installed CRT, GCC, libgcc and winpthreads license directories into `resources/ffmpeg/licenses/` and the matching audio source kit. Require nonempty MinGW-w64 runtime notice, GCC Runtime Library Exception, GPLv3 and winpthreads notice. See the exact package inventory in `audio/toolchain.txt` and MSYS2 package manifests: https://packages.msys2.org/packages/mingw-w64-ucrt-x86_64-crt ; https://packages.msys2.org/packages/mingw-w64-ucrt-x86_64-gcc ; https://packages.msys2.org/packages/mingw-w64-ucrt-x86_64-libgcc ; https://packages.msys2.org/packages/mingw-w64-ucrt-x86_64-libwinpthread . This is notice retention, not a complete legal or patent assessment.
