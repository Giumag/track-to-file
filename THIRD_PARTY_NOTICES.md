# Third-party notices (inventory draft, not distribution-ready)

spotDL MIT; Mutagen GPL-2.0-or-later; FFmpeg LGPL/GPL depending on actual build. Flask/Waitress and transitive dependencies must be verified against exact installed artifacts; yt-dlp distribution licensing and Deno/Python runtime notices also require verification. See DEPENDENCIES.md. No third-party binaries are shipped here. Project license GPL-3.0-or-later was approved by the rights holder on 2026-12-08. This does not relicense third-party software. Before release, include exact notices, licenses, source availability and build configuration where required.

## Windows offline alpha (source-built audio candidate)

This preview is limited to authorized local MP3 conversion. No spotDL, yt-dlp or Deno provider runtime is bundled. The tested installer remains internal.

| Component | Version | License / notice location |
| --- | --- | --- |
| Electron | 45.6.1 | MIT; root LICENSE and LICENSES.chromium.html, including Chromium and Node.js third-party notices |
| CPython | 3.13.17 | Python Software Foundation license and incorporated notices; resources/python/LICENSE.txt |
| FFmpeg | 9.1 | LGPL candidate (no --enable-gpl or --enable-nonfree); resources/ffmpeg/LICENSE.md, COPYING.LGPLv2.1, COPYING.LGPLv3, ffmpeg-license.txt |
| LAME | 4.0 | LGPL; resources/ffmpeg/licenses/LAME-COPYING and LAME-LICENSE |
| libogg | 1.3.6 | BSD-style; resources/ffmpeg/licenses/libogg-COPYING |
| libvorbis | 1.3.7 | BSD-style; resources/ffmpeg/licenses/libvorbis-COPYING |
| Opus | 1.6.1 | BSD-style; resources/ffmpeg/licenses/Opus-COPYING |
| Mutagen | 1.47.0 | GPL-2.0-or-later; installed wheel metadata and pinned source archive |
| Flask, Waitress, Blinker, Click, ItsDangerous, Jinja2, MarkupSafe, Werkzeug, Colorama | Exact versions in desktop/windows-preview-requirements.txt | Preserve installed dist-info metadata and license files; individual review pending |

FFmpeg is a separate executable invoked by the application, not linked into Electron or Python. The audio source kit includes the exact five source archives, checksums, build recipe, signing material, compiler inventory and FFmpeg configuration. The same-run source kit also includes the pinned Mutagen sdist, wheel report and exact checked-out application source with commit identifier. Do not remove the license notices or restrict lawful modification/replacement of the audio executable. Publish the exact corresponding source kit alongside any future binary release, not a mutable upstream branch or expiring CI artifact.

Sources: https://ffmpeg.org/legal.html ; https://pypi.org/project/mutagen/1.47.0/ ; https://github.com/electron/electron/tree/v45.6.1 ; https://www.python.org/downloads/release/python-31317/ .

Still open: exact Electron/Chromium third-party source obligations, wheel license and provenance review, toolchain runtime notices, codec patent considerations, dependency vulnerability review, compiler version/license confirmation, and clean-machine manual test. Source-kit generation is a concrete compliance improvement, not legal clearance or public release authorization.
