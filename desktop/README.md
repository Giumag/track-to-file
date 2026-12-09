# M2 desktop spike (development only)

Electron + existing Python/Flask worker; no new application framework or UI rewrite. The alternative shells and acceptance criteria remain in `docs/m0/DECISIONS.md`. This is a read-only experiment: no preview, download, export, deletion, folder creation or external navigation. The default read-only worker uses a temporary data root, not user data; the explicit local-export preview uses a persistent per-user worker profile (see below). The parent supplies a random session capability only to the loopback worker, injects it into requests for the exact origin, denies popups/permissions/downloads, and closes the worker via stdin EOF. Normal window close and unexpected worker exit clean only this session’s temporary directory after the worker has exited. A forcibly killed parent cannot perform that cleanup; orphaned temporary directories may remain. Production active-job shutdown is deliberately not implemented.

Developer prerequisites: Python 3.13 with `requirements-ci.txt` (no spotDL), and Electron 45.6.1 (official binary release, not an installer for this project). Set `TTF_PYTHON` to an absolute interpreter path, then run `electron desktop/main.cjs`. Use `--smoke` for the real-window check. Do not disable Chromium sandbox. The existing Italian UI and labels are intentionally unchanged; M3 will address design/i18n. No packaging or auto-update yet.

CI verifies the Electron Linux x64 ZIP against its versioned upstream SHASUMS256.txt; independent pinned digest/provenance and full runtime license review are still release gates. Electron 45.6.1 was a completed stable release on 2026-12-03: https://github.com/electron/electron/releases/tag/v45.6.1 . Current patch selection must be reviewed before distribution.

On the disposable Ubuntu CI runner only, the verified Chromium `chrome-sandbox` helper is configured as root-owned with mode 4755, as required by the runtime. Electron and Python run as the ordinary runner user. Never use `--no-sandbox`; Linux distribution sandbox setup remains a packaging acceptance criterion.

The Linux `--smoke` mode uses software rendering for the virtual CI display; normal launches retain default acceleration. The smoke waits for `ready-to-show` and retries only a transient compositor error or an empty screenshot up to three attempts. Screenshot and worker exit remain mandatory CI gates.

The destination picker now uses Electron’s native directory dialog through a single sandboxed preload capability. It does not create folders, accept renderer-supplied paths or change the worker’s read-only gate. The real-window smoke exercises the existing UI button and IPC with a stubbed OS dialog result (selection and cancellation); manual native dialog validation on each platform is still required.

The Linux real-window smoke closes the window through the normal quit path and checks worker EOF and temporary-directory removal. A second invocation kills only its own read-only worker and requires an error exit with cleanup. `tests/test_m2_parent_lifetime.py` kills a subprocess parent of the actual Python worker and checks that its HTTP port closes and its profile lock is released; it is not an Electron-parent crash test. No production active-job shutdown or crash-time scratch sweeping is enabled.

`--smoke --smoke-export` is an explicit test-only mode using eight locally generated 60-second synthetic MP3s in the session scratch directory. It allows only status and export for the fixed fixture job; the normal desktop remains read-only. The existing UI exports one WAV, then starts a FLAC batch and closes the window. EOF closes export admission, drains accepted work without forced termination, and verifies output counts, source hashes and tags before cleanup. Failure retains scratch; no real user data, online provider, mid-file cancel or production shutdown support is enabled.

## Local MP3 export (developer preview)

Launch with `electron desktop/main.cjs --local-export`. The worker now uses the existing per-user data root: `%LOCALAPPDATA%/Track to File` on Windows, `~/Library/Application Support/Track to File` on macOS, and `$XDG_DATA_HOME/track-to-file` (default `~/.local/share/track-to-file`) on Linux. No implicit legacy import occurs. The parent never recursively removes this profile; the worker holds its existing OS lock before state initialization. The ordinary read-only launch and synthetic export smoke modes still use disposable profiles. Use File → Convert local MP3s, choose a format, select up to 500 authorized MP3s, select an existing destination outside application data, and confirm. A new output subfolder is retained after closing. The native menu supports cancellation between files; an in-progress file is allowed to finish. Closing asks for confirmation and drains accepted work. The original renderer remains restricted; only the main process can start local exports via a separate capability. The mode still requires developer-installed Python, FFmpeg and dependencies; no installer, online acquisition or production readiness is claimed.

`--smoke --smoke-local-menu` exercises the real Electron menu callbacks and separate parent-only HTTP capability using synthetic MP3s outside the worker profile. OS selection, authorization and close dialog responses are stubbed. It checks all three pre-export cancellation paths, keep-open confirmation, cancellation at a file boundary, and drain on confirmed close; outputs and source hashes are checked after worker cleanup. Actual OS dialog interaction remains a separate manual test.

## Native desktop acceptance

CI #26 on Linux passed the local menu smoke, including source hashes and retained outputs. CI #29 passed the Windows x64 real-window smoke, including a verified archive checksum, non-empty screenshot and worker shutdown. The macOS job now attempts the same real-window smoke on native ARM64 (macos-15) and x64 (macos-15-intel) runners, with separate verified archives and screenshot/log artifacts. Neither job exercises actual OS dialog interaction or packaging. A hosted runner may lack a usable interactive desktop; record failure rather than disabling the sandbox or claiming a pass.

For manual dialog validation on each native OS, use a verified Electron binary, Python and FFmpeg as described above, and a disposable folder outside the app profile. Generate a synthetic input (or use your own authorized file):

```sh
ffmpeg -f lavfi -i "sine=frequency=440:duration=5" -n "Test tone.mp3"
```

Record the OS/version, CPU architecture, commit, Electron/Python/FFmpeg versions and PASS/FAIL/NOT RUN for each step. Launch with `--local-export` (not `--smoke`).

| Step | Expected |
|---|---|
| Open File > Convert local MP3s > WAV; cancel file picker | No output or export |
| Select input; cancel destination picker | No output or export |
| Select input and existing destination; cancel confirmation | No output or export |
| Repeat and confirm | New output subfolder, playable WAV, source unchanged |
| Repeat with multiple synthetic MP3s and cancel during an active batch | Accepted current file finishes; no new file starts after cancellation |
| Close during an active batch, choose Keep open, then Finish and close | First choice keeps window; second drains accepted work and exits |
| Reopen app and inspect output folder | Exported files remain; source hashes match pre-test hashes |

Use enough synthetic inputs for the batch to remain active. If it finishes before cancellation or closing, repeat with more inputs and do not mark the active-batch step PASS prematurely. Record screenshots of actual dialogs if possible; keep them free of personal paths and data. A manual pass is separate from the automated smoke and does not qualify as an installer test.

The `--smoke --smoke-persistent-profile` mode requires an explicit absolute disposable `TTF_SMOKE_PROFILE` and uses the local-export worker gate without opening the real dialogs. Linux CI launches it twice, checks the worker-reported download path and retained state, and verifies clean shutdown. This is not a user-settings, migration, installed-package or actual OS dialog test.

## Windows x64 assembly experiment (not a release)

`windows-preview.ps1` builds a disposable directory on the Windows CI runner, with an upstream Electron 45.6.1 executable, official CPython 3.13.17 embeddable distribution, a version-pinned worker-only wheel graph, and Gyan FFmpeg 9.1 essentials (candidate, not a production upgrade). All three archives must match their pinned SHA-256; wheel resolution records exact artifacts and hashes but is not a reviewed hash lock. The ordinary packaged launch enables authorized local export only. The package uses its own interpreter and FFmpeg, not a host Python or FFmpeg. Tests exercise all six formats, the window, and the native menu with simulated dialogs. Startup time is main-script-entry to window show; working-set values are for Electron only (not Python, and summation can double-count shared pages). Expanded size excludes downloaded archives. CI uploads evidence only, never the assembled binaries. No installer, clean-machine test, signature, CVE clearance, independent signature/provenance check or redistribution approval is claimed.

Upstream evidence: https://www.python.org/downloads/release/python-31317/ ; https://docs.python.org/3.13/using/windows.html#the-embeddable-package ; https://github.com/GyanD/codexffmpeg/releases/tag/9.1 ; https://www.ffmpeg.org/legal.html ; https://www.electronjs.org/docs/latest/tutorial/application-distribution . Preserve license notices in the staged runtime; before public distribution verify exact licenses, corresponding source and build configuration (including FFmpeg external libraries and Mutagen), wheel hash lock, advisories and Windows runtime prerequisites. Do not upload or release the assembled directory until those gates are satisfied.

CI #37 rejected Python before extraction: the official release page and the artifact-specific SPDX document report different SHA-256 values. This internal experiment now pins the exact artifact entry from https://www.python.org/ftp/python/3.13.17/python-3.13.17-embeddable-amd64.zip.spdx.json . The conflicting release-page digest is 9e35319bffedab8b36ad44d8f377cb4f1733bcec257a0b6d04d94f01486ddb38. Verify the signed release independently before any distribution; do not accept an observed digest merely because it was downloaded.
