# Track to File

Local desktop audio utility for Windows, macOS and Linux, for audio you own or are authorized to use. Experimental native packages exist and are tested internally; no public installer has been released. Do not treat this development snapshot as a stable release.

## Status

- Original v3.7 baseline: tag `baseline-v3.7`, commit `1efce20e119e437a7df68ea214accd7b38a772b6`.
- Development milestones: [current status, blockers and roadmap](docs/m0/ROADMAP.md), [parity matrix](docs/m0/PARITY_MATRIX.md), [decisions](docs/m0/DECISIONS.md), [audit](docs/m0/AUDIT.md).
- Original manual: [v3.7 README (Italian)](docs/legacy/README-v3.7.md). Historical docs are retained for audit, not current installation instructions.
- The original spotDL CLI creates MP3 files in the selected destination using controlled metadata and real fixture audio in the internal provider package. Live authorized provider access and public distribution remain open. See [desktop development](desktop/README.md#personal-windows-provider-trial-developer-only-not-a-release).
- All processing must remain local. External sources must be authorized and respect access controls and applicable terms. No DRM circumvention.

## Development and verification

Python 3.13 is the current test target. Offline script tests use temporary fixtures, synthetic audio, and mocks. See `docs/m1/VERIFICATION.md` for exact commands and limitations. The provider dependency closure and internal packaging are tested. Redistribution review and live service acceptance remain open.

The original manifest is for the immutable baseline, not the evolving main branch. Verify it by exporting the baseline tag into a temporary directory.

## License

Project code is licensed under GPL-3.0-or-later (SPDX: `GPL-3.0-or-later`). See [LICENSE](LICENSE). Third-party software retains its own licenses; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Contributions must be authorized for publication under the project license.
