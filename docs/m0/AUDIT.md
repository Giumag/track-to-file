# M0 source and publication audit

Original archive SHA-256: `2bb614271779fdb44a1b2e4a3d16077964f1eb534f065ecdafdb71609dac5437`. 51 ZIP entries, 6 directories, 45 files including manifest, 386030 uncompressed bytes. ZIP CRC and safe extraction passed. 44 manifest records all match; manifest itself is covered by archive SHA, not self-hashed. Original code is unchanged in the baseline tag. No signature or independently supplied trusted checksum: integrity, not authorship/authenticity.

Inventory: app.py (Flask/Waitress API, local index, job orchestration); track_matcher.py (recording validation); audio_export.py (FFmpeg and Mutagen); bootstrap.py (venv provisioning); START/REPAIR scripts; static JS/CSS and HTML; six script tests and one Chromium smoke; original README, changelog, upgrade guides, historical reports/logs, manifest. Runtime/download placeholders empty at import. No LICENSE file. A heuristic scan of textual files for hard-coded token/key/password patterns, private keys, emails and home paths found one apparent match in a test (`localhost@evil.example`), a fixture. No audio or populated runtime shipped. This is not a comprehensive secret/history/ownership scan; rights and origin remain unconfirmed. Keep local until rights and license confirmed; no public upload.

## Prioritized risks
- P0: no project license/provenance; Mutagen GPL-2.0-or-later is imported directly, so conservative proposal GPL-3.0-or-later for combined distribution, subject to complete dependency review and owner approval. Do not assign license to code not owned/authorized.
- P0: third-party terms and rights not equivalent to matching accuracy. Provider functionality must not bypass access restrictions; restrict to authorized sources, document incompatible providers. Review Spotify Developer Policy and each service's rules before enabling a public acquisition feature. Offer local user-owned audio and explicitly licensed sources where necessary; log parity gaps.
- P0: no reproducible full dependency closure, no installed spotDL/yt-dlp in audit environment, runtime binaries not pinned; bootstrap upgrades pip/deps and tolerates failed runtime downloads. Require hashes, SBOM, audit, provenance and exact binary config.
- P1: fixed 127.0.0.1:5050 and host/origin checks do not authenticate local callers; requests without Origin can pass. Real HTTP tests pending. Use private authenticated IPC or ephemeral loopback with capability and strict origin/host, no broad bridge.
- P1: short URL redirects are followed by urllib without final-host allowlist in `resolve_spotify_url`; add scheme/hostname/port/userinfo and redirect checks, block private targets. Validate all externally supplied paths and sources.
- P1: runtime/index/downloads inside program directory; unsuitable for read-only install, user separation and upgrades. Preserve migration, atomic writes and file ownership. Jobs live in memory; no restart recovery. Test shutdown/cancel and child tree cleanup.
- P1: `sys.executable -m spotdl` assumes an actual Python interpreter; a frozen app binary is not one. Prototype dedicated bundled CPython or explicit worker entrypoint before packaging choice.
- P1: update signatures and OS code signing absent; no claim of safe auto-install or stable.
- P2: hard-coded Italian UI; inspect all dynamic strings, accessible focus and native interactions; visual QA not yet complete. Potential frontend rendering and remote thumbnail issues require CSP/escaping tests.

Source inspection is targeted, not exhaustive line-by-line manual review or penetration test. Historical reports are retained as history, not fresh verification. Original source may contain additional risks.

## Follow-up (2026-12-08)

Owner confirmed publication rights and GPL-3.0-or-later. The initial public README commit exists; source import is still blocked by unavailable Git transport in the execution environment. Preserve the baseline history and tag via the verified Git bundle. No third-party binaries or personal data are included. Historical risks above are retained as audit evidence.
