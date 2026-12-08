# Roadmap and acceptance gates

| Milestone | Work and exit gate |
|---|---|
| M0 | Original hash, baseline local tag, tests, parity and audit; confirm rights/owner/name/license; publish only after gate; remote SHA and CI evidence required to close |
| M1 | Resolve and lock dependencies, audit licenses/CVEs, authenticated local boundary, safe paths and authorized providers; all baseline tests + real HTTP + local audio regression |
| M2 | Compare desktop spikes, bundle sidecar/runtime, native picker, per-user state, graceful shutdown, offline startup; measure RSS/startup/size and choose architecture |
| M3 | Original identity, system/light/dark, full EN/IT i18n, drag/drop, clipboard, keyboard, focus, contrast and visual tests at varied sizes |
| M4 | All parity rows proven or explicit approved gaps, authorized E2E, network and mock evidence separate, error/cancel/retry and migration tests |
| M5 | Native build + installation/uninstall smoke Windows x64/macOS x64+arm64/Linux x64, artifacts SHA and dependency notices; architecture claims only from observed runs |
| M6 | GitHub prerelease verified artifacts, signature key handling, upgrade N→N+1 and failure recovery, stable/preview channels; resolve OS signing blockers |
| M7 | Stable only when parity, safety, package/install and update matrix passes and approved docs ready |
| M8+ | Incremental security and provider maintenance, reproducible regression checks, issue triage |

No release in M0. Priorities: publication authority and lawful sources, then dependency closure and real server tests, then desktop. No paid services without consent.
