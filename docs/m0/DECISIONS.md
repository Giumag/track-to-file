# Architecture decision record (provisional)

## ADR-001: Preserve Python core and existing web UI for first desktop spike

| Option | Packaging / UX | Cost and security | Risk |
|---|---|---|---|
| Electron + Python sidecar | Bundled Chromium; existing HTML/CSS/JS; native dialogs, clipboard and lifecycle via main process | Free OSS tooling; sandbox, contextIsolation, minimal IPC; Chromium patch cadence | Larger disk/RSS; sidecar and signatures still required |
| Tauri v2 + Python sidecar | System WebView; existing UI with Rust shell; signed updater | Free tooling; smaller shell likely, actual RSS unmeasured | WebView variations, Rust and Linux WebKit dependencies; signed updater does not replace OS signing |
| Python + Qt/PySide or pywebview | Native dialogs, potentially fewer runtimes; pywebview preserves web UI | Qt LGPL/GPL compliance, system WebView variation; updater work | Qt Widgets rewrite would threaten parity; packaging complexity |

Recommendation: Electron + Python as first reversible spike, not final decision. Preserve app.py/matcher/export until measurable regression-free changes. Tauri sidecar is comparison candidate. Compare cold-start median/p95 (10 starts), idle RSS (process tree), installer size, UI latency, safe cancellation, offline install and identical fixture output on supported OS. Reject any candidate failing baseline invariants. No benchmark performed yet.

Separate per-user data, packaged immutable binaries, user output. Main-process typed allowlisted IPC; renderer sandbox, no Node integration, context isolation, no arbitrary URLs/processes. If HTTP temporarily retained, use ephemeral loopback, high-entropy per-session capability, origin checks, no secrets in URL/log. Validate paths and subprocess args; fixed trusted binaries and cwd. No telemetry. No cloud. Use process groups/Windows Job Objects; explicit graceful shutdown and busy-job gate.

## ADR-002: Packaging and updates

First target Windows x64, macOS x64 and arm64, Linux x64; actual support only after installed smoke/E2E. Native build runners; no manual Python/Node/FFmpeg/Deno for users. Build .exe, .dmg per architecture, .AppImage; optional .deb later. Bundle validated interpreter/worker, binaries, lockfiles, notices and corresponding source where required. PyInstaller is not a cross-compiler; test subprocess behavior before use.

GitHub Releases, stable vs opt-in preview. Signed metadata and assets, embedded public key, anti-rollback/version/channel checks, atomic staging and verified recovery; protect keys outside repo; pause when jobs active. OS signing is separate: Apple Developer ID notarization normally requires $99/year membership, budget zero is a blocker absent waiver/existing credentials. Windows SmartScreen/reputation/signing also uncertain; no bypass. Linux AppImage update requires separate verified replacement. If safe automatic update cannot be achieved, manual verified release download only after user accepts limitation; no false stable.

## ADR-003: Proposed public identity/license

Working name candidate `Riveltone`, not cleared. Name search and trademark/app-store clearance not complete. GPL-3.0-or-later proposed because Mutagen is GPL-2.0-or-later and used in-process; full closure and FFmpeg build flags must be audited. Await rights confirmation and choice of GitHub owner. No final brand, LICENSE, or public repository created.

Sources: https://www.electronjs.org/docs/latest/tutorial/security/ ; https://v2.tauri.app/plugin/updater/ ; https://v2.tauri.app/distribute/ ; https://www.pyinstaller.org/en/stable/ ; https://developer.apple.com/programs/ ; https://www.ffmpeg.org/legal.html ; https://docs.github.com/en/actions/reference/runners/github-hosted-runners . Checked 2026-12-08.

## ADR-004: Confirmed project identity and licensing (2026-12-08)

Owner approved `Giumag/track-to-file`, Track to File, GPL-3.0-or-later, and confirmed rights to publish the original sources. Supersedes ADR-003's provisional name and approval gate. Trademark clearance and full third-party redistribution audit are still pending. The legacy baseline tag remains unchanged.

## ADR-005: Desktop product and CI realignment (2026-12-10)

Owner approved Windows-first incremental delivery using the existing Electron/Python/Flask architecture and original spotDL engine, with FFmpeg and Mutagen. Supersedes provisional architecture comparison and milestone sequencing in ADR-001/002; no competing framework spike or mandatory benchmark without a measured problem. Retain security, provenance, source authorization and parity gates. macOS follows Windows/core parity/UX; Linux and complementary catalogs are secondary. Update notification precedes any assisted update installation. No paid services without owner consent.

Routine PR updates run baseline checks; expensive package/runtime/source-evidence workflows run at deliberate milestones or manual dispatch when available. This avoids cumulative PR path-filter rebuilds. Preserve existing job bodies, hashes and license/security gates, and record exact-SHA evidence before release. See [canonical roadmap/status](ROADMAP.md) for measured baseline, trigger limitations and acceptance. No source/runtime cache introduced until integrity and actual benefits can be verified.
