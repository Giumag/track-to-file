# Dependency audit (partial, 2026-12-08)

| Dependency | Baseline | Official evidence / candidate | Action |
|---|---|---|---|
| Flask | >=3.1,<4 | https://pypi.org/project/Flask/ ; https://github.com/pallets/flask/security/advisories | Resolve exact patch, BSD license text and transitive Jinja/Werkzeug/Click/ItsDangerous/MarkupSafe/Blinker; audit before lock |
| Waitress | >=3.0,<4 | https://pypi.org/project/waitress/ | Exact latest patch and advisories pending; real HTTP regressions |
| Mutagen | >=1.47,<2; 1.47.0 tested | 1.48.1 candidate, GPL-2.0-or-later: https://pypi.org/project/mutagen/ | Compare metadata/cover output, all six exports; license gate |
| spotDL | ==4.5.2 | 4.6.0 released 2026-10-26; 4.5.2 MIT, Python >=3.10,<3.15: https://pypi.org/project/spotdl/4.5.2/ ; https://pypi.org/project/spotdl/ | Keep baseline pin; check internal provider classes, CLI args, manifest schema and compatible transitive constraints before update |
| yt-dlp | transitive, unresolved | https://pypi.org/project/yt-dlp/ ; https://github.com/yt-dlp/yt-dlp/security/advisories | Verify resolved version, license of exact distribution and patch all applicable advisories. GHSA-vx4q-3cr2-7cg2 (CVE-2026-50574), GHSA-69qj-pvh9-c5wg, GHSA-6v4j-43gg-vj32 (CVE-2026-55404) among relevant upstream reports; baseline applicability NOT determined |
| FFmpeg | system or spotDL download; 7.1.5 tested | https://www.ffmpeg.org/legal.html | Exact build, codec flags, LGPL/GPL obligations and corresponding source, integrity and CVE scan; verify codec parity |
| Deno | system/spotDL download, unpinned | https://github.com/denoland/deno/releases | Verify version, license, runtime compatibility, signed provenance and advisories; no silent download |
| CPython | launcher 3.10–3.14; 3.13.5 tested | https://www.python.org/downloads/ | Supported 3.13 patch candidate, exact patch/PSF notice/audit pending; native builds |
| Electron (candidate only) | none | 45.6.1 stable 2026-12-03: https://releases.electronjs.org/release/v45.6.1 | Check current stable before spike; lock npm and audit; no installation in M0 |

No dependency upgrade was applied. A complete graph, exact versions for some components, exhaustive CVE and SPDX review are BLOCKED/NOT RUN: Python package install returned no matching Flask distribution in this environment. No claim of vulnerability-free baseline. In M1 use clean environment, resolve baseline with `pip install --dry-run --report`, then per-platform hashed locks, SBOM and `pip-audit`/OSV checks (including binaries and npm/Rust if selected). Verify advisories against exact versions, fail release on unresolved high/critical risk, preserve rollback and rerun unchanged suites per incremental change. Audit source and licenses for all wheel contents/bundled binaries before publication. Do not substitute latest independently if spotDL constraints conflict.
