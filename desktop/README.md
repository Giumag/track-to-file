# M2 desktop spike (development only)

Electron + existing Python/Flask worker; no new application framework or UI rewrite. The alternative shells and acceptance criteria remain in `docs/m0/DECISIONS.md`. This is a read-only experiment: no preview, download, export, deletion, folder creation or external navigation. The worker uses a temporary data root, not user data. The parent supplies a random session capability only to the loopback worker, injects it into requests for the exact origin, denies popups/permissions/downloads, and closes the worker via stdin EOF. Crash cleanup of temporary directories is not guaranteed. Production active-job shutdown is deliberately not implemented.

Developer prerequisites: Python 3.13 with `requirements-ci.txt` (no spotDL), and Electron 45.6.1 (official binary release, not an installer for this project). Set `TTF_PYTHON` to an absolute interpreter path, then run `electron desktop/main.cjs`. Use `--smoke` for the real-window check. Do not disable Chromium sandbox. The existing Italian UI and labels are intentionally unchanged; M3 will address design/i18n. No packaging or auto-update yet.

CI verifies the Electron Linux x64 ZIP against its versioned upstream SHASUMS256.txt; independent pinned digest/provenance and full runtime license review are still release gates. Electron 45.6.1 was a completed stable release on 2026-12-03: https://github.com/electron/electron/releases/tag/v45.6.1 . Current patch selection must be reviewed before distribution.

On the disposable Ubuntu CI runner only, the verified Chromium `chrome-sandbox` helper is configured as root-owned with mode 4755, as required by the runtime. Electron and Python run as the ordinary runner user. Never use `--no-sandbox`; Linux distribution sandbox setup remains a packaging acceptance criterion.

The Linux `--smoke` mode uses software rendering for the virtual CI display; normal launches retain default acceleration. The smoke waits for `ready-to-show` and retries only a transient compositor error or an empty screenshot up to three attempts. Screenshot and worker exit remain mandatory CI gates.

The destination picker now uses Electron’s native directory dialog through a single sandboxed preload capability. It does not create folders, accept renderer-supplied paths or change the worker’s read-only gate. The real-window smoke exercises the existing UI button and IPC with a stubbed OS dialog result (selection and cancellation); manual native dialog validation on each platform is still required.
