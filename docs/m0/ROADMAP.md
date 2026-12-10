# Project status and roadmap

Updated 2026-12-10. This is the canonical operational status, roadmap, blocker and next-action record. The [parity matrix](PARITY_MATRIX.md) records functional acceptance; [decisions](DECISIONS.md) records significant decisions. Issues and PRs track actionable work; Actions records test evidence.

## Current checkpoint

- Development: `m2/desktop-spike`, [PR #10](https://github.com/Giumag/track-to-file/pull/10), draft. Last verified product-code SHA: `f0613528392aefb20a34fd28712a89402e904e94`. It contains all of main (`a6e93941c286f8f6fc556e513e8990f026488bdc`) and was 92 commits ahead before this infrastructure-only increment.
- Baseline: `baseline-v3.7` -> `1efce20e119e437a7df68ea214accd7b38a772b6`; preserve tag, manifest and history.
- On the verified SHA: [baseline](https://github.com/Giumag/track-to-file/actions/runs/48521655042) PASS (5m19s); [FFmpeg](https://github.com/Giumag/track-to-file/actions/runs/48521655087) PASS (10m13s); [spotDL runtime](https://github.com/Giumag/track-to-file/actions/runs/48521655047) PASS (15m31s); [release evidence](https://github.com/Giumag/track-to-file/actions/runs/48521655176) PASS (33s). Native Windows installer install/smoke/uninstall exercised internally with controlled metadata/audio; runtime 4.6.0 candidate, not an approved distribution. No live authorized Spotify-to-audio acceptance or personal PC install confirmed. No published release; evidence-only artifacts are not installers for users.
- UI language selection and offline preview contract tested at the verified SHA. Do not equate fixture success with live provider access.
- Keep #8 and #9: pinned runtime audit SHA `ecf4ba891a005785101badd0c2a471927b630da1` is consumed by the runtime workflow; 13 commits unique to audit history. Reconcile authorization PR #11 against current desktop routes and tests before consolidation; one unique commit, not assumed merged. Keep Commons branch (one unique commit) parked; desktop-session is already ancestral. No branch deletion, force push or merge in this increment.
- #1 and #2 retain their existing acceptance gates. Do not close them merely because a later desktop fixture passes.

## Priorities (owner-approved)

| Stage | Milestone mapping | Exit gate |
|---|---|---|
| A: Personal Windows x64 alpha | M0/M1/M2/M4/M5 essentials | Install and launch without developer tools; authorized Spotify link -> original spotDL -> selected output; real per-track/global status, errors, cancel/retry; preserve originals and profile. A controlled fixture is not live acceptance. |
| B: Core v3.7 parity | M4 | Track/album/EP/compilation/playlist/artist, matching, metadata, formats, quality, six layouts, duplicates, recovery and existing-file behavior verified or owner-approved gaps. |
| C: UX | M3 | Original accessible identity, persistent EN/IT language selector (not bilingual labels), themes, keyboard and native pickers; no credentials/setup burden in normal use when a permitted access path exists. |
| D: macOS | M5 | Native Intel and Apple Silicon DMG install, runtime and uninstall tests; keep shared code compatible. |
| E: Public beta | M5/M6 | License/security/provenance closure, verified corresponding sources and SHA, release docs, opt-in update notification; no automatic installation without verified integrity/recovery. |
| F: Stable | M7 | Main parity gates and native install/use verified; no critical blockers. |
| Later | M8+ | Linux, complementary catalog sources, maintenance and extensions. |

Electron + Python/Flask + original spotDL, FFmpeg and Mutagen are retained. Local processing/data; zero budget. MusicBrainz/Commons and local export are complementary, not substitutes for the target. No bypass of access controls, DRM or service terms. Source quality and output format/bitrate are separate.

## CI policy and baseline

The two language-only checkpoints `bcc7175` and `f061352` triggered four workflows each, because PR path filters compare the entire long-lived PR to main. Observed cumulative workflow wall durations: 29m38s and 31m36s, respectively (not runner billing minutes). The two Windows workflows each build FFmpeg; runtime also assembles Unix bundles. The baseline separately assembles an offline Windows package.

- On ordinary PR updates: keep baseline offline regressions, local HTTP/security, native process locks and Electron smokes. Cancel superseded PR baseline runs. Do not cancel manually triggered packaging or release evidence.
- Full offline Windows packaging and supplementary live MusicBrainz/Commons probes: baseline manual run or deliberate PR ready/reopen milestone. Full FFmpeg, spotDL runtime and release evidence: manual dispatch once workflow exists on main, or deliberate PR ready/reopen event while still on the development branch. No heavy runs on routine synchronize. The release-evidence workflow remains reusable from the FFmpeg packaging workflow. Existing checks and source verification remain intact; skipped gates are NOT RUN, never PASS.
- Before merging changes that affect runtime, packaging, security/locks or release inputs, run applicable milestone workflows at the reviewed SHA; before distribution run all release gates. If inputs changed after a PASS, rerun affected gates. Manual dispatch cannot be assumed available before the workflow is on main. Keep #10 draft until ready; reopen only as an explicit milestone fallback. Do not repeatedly toggle PR state just to run CI.
- No new executable cache or toolchain reuse in this increment: first avoid unnecessary builds. Retain verified source rebuilds and exact hashes. Future cache reuse requires keyed OS/arch/source/build flags/toolchain inputs and integrity verification; measure job durations and runner usage first.
- Branch protection admin endpoint returned 403; branches report unprotected, rulesets list empty. Verify required checks before further trigger changes or merge. Baseline name/jobs retained. This policy must not override configured required gates.
- Orchestration verified on `92d00e0709947e0dde5fc28dca69c502eb2c212b`: [baseline run 48527983020](https://github.com/Giumag/track-to-file/actions/runs/48527983020) PASS (10m19s), only one workflow triggered instead of four; three expensive workflows NOT RUN by design. Compared with 31m36s cumulative workflow duration on `f061352`, this avoids 21m17s of summed workflow wall duration (67.4%), not runner billing minutes; ordinary baseline still exceeds the 3–5m target. Do not optimize further ahead of the Windows access blocker.

## Next action

1. Infrastructure CI verified as above. Review #11 route differences and #8 pinned dependency closure before eventual merge.
2. Windows alpha access BLOCKED: upstream spotDL 4.6.0 defaults to SpotipyFree (https://github.com/spotDL/spotify-downloader/releases/tag/v4.6.0), which explicitly replaces the official API without using it (https://pypi.org/project/spotipyFree/1.9.15/). No permission for this access path established; do not enable it as a fallback. Official authorization still requires registered app access; a desktop PKCE flow could remove manual user credential entry but is not approval for audio acquisition. Spotify's 2026-12-08 tier update limits Personal apps to five users and public Business access requires verification (https://developer.spotify.com/personal/blog/2026-12-08-updates-to-spotify-for-developers). Spotify terms prohibit facilitating unauthorized copying (https://developer.spotify.com/terms). A permitted metadata and audio-source access path for the intended use remains unverified. No paid service or credential embedded.
3. This increment restricts manual credential setup to explicit developer mode, denies normal-mode configuration at IPC and HTTP boundaries, and makes the blocked direct download visible without implying that MusicBrainz is spotDL. Template and runtime regression coverage updated; new CI pending. No changes to original spotDL CLI, dependencies, packaging or parity claims. Do not produce another personal build merely to expose the same live-access blocker. Next: obtain documented permission for the actual service path or an upstream supported alternative within the same engine, then verify the authorized single-track job; only then expand to collections/formats.
4. Produce the next personal Windows candidate only after the actual access path and required package gates are established. No public binary redistribution before corresponding-source, license and security review. Verify interactive install and an authorized end-to-end job on the owner's PC, then progress/options/recovery. Do not rerun unchanged source/package gates without input or risk changes.

Owner action: none for infrastructure verification. Personal Windows testing becomes necessary once a suitable candidate exists. Do not ask the owner to supply secrets or interpret CI logs.
