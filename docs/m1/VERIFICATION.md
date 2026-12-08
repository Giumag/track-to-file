# M1 checkpoint verification — 2026-12-08

## Observed results

Run `for test in tests/test_*.py tests/browser_smoke_v36.py; do python "$test" || exit 1; done` in the source tree. All seven original scripts and the new local security script passed on Linux, Python 3.13.5, Mutagen 1.47.0 and Playwright 1.57.0. The original expectations were not changed. Chromium is real; API responses and provider acquisition are mocked. The audio tests perform real local synthetic conversions; no copyrighted media or external services were accessed.

New test: `tests/test_m1_local_security.py`, including exact loopback Host, cross-origin and same-site browser denial (all methods), valid same-origin, malformed authorities, protected Git directories and invalid JSON values. Direct non-browser callers are still not authenticated. No session capability or private IPC yet.

Python, JS and shell syntax checks PASS. Workflow YAML parsed locally (not validation by GitHub Actions). New `tests/http_smoke_m1.py` syntax PASS; execution BLOCKED because Flask/Waitress are not installed and package acquisition is unavailable in this container. It uses real HTTP on an ephemeral loopback port and does not request external services. It must pass in CI before declaring real HTTP tested. The workflow pins action commit SHAs verified against upstream tags: checkout v7.0.1 and setup-python v7.1.0. Direct CI requirements specify Flask 3.1.3, Waitress 3.0.2 (official PyPI), Mutagen and Playwright as in the original local tests. These are not a fully hashed lock or a production dependency update. Current workflow execution NOT RUN. The original tag is exported separately to verify its manifest; changed main files are not expected to match original hashes.

## Release blockers

- Source import and original tag still local; GitHub transport unavailable. Remote README commit is included as an ancestor of local main, with the original history preserved.
- Real HTTP, full resolved dependency graph and CVE audit, platform installations, updates, provider authorization and trademark clearance remain incomplete.
- No dependency upgrades applied to the application. No installer or release created.
- Next: synchronize main and baseline tag without force; verify CI and fix actual failures. Design per-session authenticated IPC; test data directory migration and protected redirects separately. Do not improve acquisition from unauthorized sources or bypass restrictions.
