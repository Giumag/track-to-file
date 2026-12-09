# Functional parity matrix — baseline v3.7

2026-12-08. Evidence refers to unchanged source and original tests rerun locally. PASS-F = deterministic fixture/mock; PASS-R = actual local operation; INSPECTED = source only; NOT RUN = no corresponding real verification. Every row still requires desktop parity before stable.

| Requirement | Baseline implementation / evidence | Observed | Remaining acceptance |
|---|---|---|---|
| Spotify track, album, EP, compilation, playlist, artist; URI, locale/embed, short links | `validate_spotify_input`, `detect_spotify_type`, `resolve_spotify_url`; EP/compilation via album; helpers | PASS-F / INSPECTED | Authorized metadata fixtures for each type; real allowed catalog access and redirect validation |
| Preview title, artwork, canonical URL, refresh and cache | `fetch_spotify_preview`, v361, browser smoke | PASS-F | Real HTTP with authorized metadata; expiry, errors, safe thumbnail policy |
| Original five providers | `_resolver_provider`: YouTube Music, YouTube, Piped, SoundCloud, Bandcamp | PASS-F resolver; NOT RUN real services | Validate individual provider permissions and availability; explicit disablement if not permitted; no access bypass |
| Strict title/artists/album/ISRC/duration/explicit/version | `track_matcher.score_candidate`, `resolve_song_candidates`, `is_fast_catalog_match`; matching, helpers, v37 | PASS-F | Golden positive/negative corpus; no relaxed thresholds; ISRC lookup is not proof of same master |
| Fast path, fallback, retry, cancellation | v37: 14→1 calls, ambiguous candidates rejected, exclusions, simulated rescue; v361 reuse | PASS-F | Authorized real acquisition/controlled source, failure injection, no wrong recording |
| Manifest ordering, duplicates, coverage, playlist numbering | `merge_spotify_manifests`, `split_duplicate_spotify_url_batches`, `manifest_presence`, v36 and helpers | PASS-F | Multi-disc, duplicate positions, missing catalog entries, exact ordering in desktop |
| MP3 quality auto/128/192/256/320 kbps | `api_start`, `build_resolved_download_command`; synthetic MP3 in tests | INSPECTED / PASS-R synthetic | ffprobe each quality with authorized input; do not imply source quality improvement |
| Export WAV, FLAC, M4A/AAC, Opus, Ogg Vorbis, AIFF | `audio_export.export_audio`, `api_export`, v37 real conversions; browser mocked API | PASS-R conversions / PASS-F UI | Single/all selection; duration, codec, tags and supported artwork, source hash unchanged, collisions and failed export recovery |
| ID3 metadata/cover/ISRC/Spotify URL/track/disc/year/genre | `read_mp3_metadata`, `refresh_mp3_tags`, v37/v361 | PASS-R generated MP3 | Real authorized fixtures incl missing/Unicode tags and reader compatibility |
| Six layouts: content, flat, album, artist, artist_album, content_artist_album | `OUTPUT_LAYOUTS`, `output_template_for`, helpers/static | PASS-F | Real filesystem on all supported OS; shared directories and case collisions |
| Destination selector, manual absolute path, remembered settings/reset | `pick_destination_folder`, Windows Shell/WinForms, macOS/Tk fallback; JS localStorage | PASS-F / INSPECTED | Native picker on Windows 10/11, macOS, Linux; canceled/denied/Unicode paths; persisted per-user settings |
| Naming and file collision safety | `safe_filename_component`, `normalize_downloaded_filenames`, helpers | PASS-F | Real paths case-insensitive, reserved names, long names, collision during write |
| Index, existing files, legacy matching and reuse | `choose_download_plan`, `manifest_presence`, `update_index_files`, v36/v37 | PASS-F; corrupt index unchanged | Atomicity with crash/concurrent writes, migration and restart, user-owned files untouched |
| Explicit refresh metadata only | `refresh_mp3_tags`, v37 | PASS-R synthetic | Preserve source, artwork, unrelated files; fault injection/rollback |
| Progress, track filters, logs, status cache and restore | `api_status`, `status_file_rows`, JS `pollStatus`, `restoreActiveJob`; v36/v361/browser | PASS-F; real Chromium | Real backend, UI responsiveness, stable terminal statuses, restart/crash behavior |
| Cancellation and retry missing | `api_cancel`, `terminate_job_process`, JS `retryMissingBtn` | PASS-F cancellation of search; INSPECTED OS termination | Cancel live child/process tree, no orphan, retry valid files only |
| Library, open destination/downloads/export folder | `/api/library`, `/api/open-folder`, `/api/open-downloads`, JS | PASS-F / INSPECTED | Real native shell open, error handling, indexed membership |
| Single-file download and temporary ZIP | `/file`, `/download`, archive cleanup | INSPECTED | Real HTTP streaming, membership/traversal, cleanup after interrupted client |
| Clear job safely | `_clear_job`, v36 | PASS-F | Real shared folder, symlinks, TOCTOU, denied permissions, preserve unrelated audio |
| Local-only API and origin guard | `local_request_allowed`, `reject_external_requests`, v37 | PASS-F | Real HTTP adversarial test, auth capability, redirect validation, no unauthenticated mutation |
| Launcher/bootstrap/repair and Deno/FFmpeg detection | `bootstrap.py`, START/REPAIR; v361 setup fixture | PASS-F / syntax | Self-contained installers, no setup downloads at run time, offline startup, pinned binaries |
| OS library metadata integration | `apply_music_folder_template` and README Explorer/Spotlight | INSPECTED | Native OS verification or documented safe equivalent |
| Local app data, themes, EN/IT, keyboard, notifications, updates, drag/drop, safe shutdown | Original browser UI; desktop additions | NOT RUN / new work | M2–M6 acceptance; no active job interruption, accessibility, update verification |

No row establishes real provider parity or legal permission merely because a mock passes. No universal availability claim. Lossless export from MP3 is transcoding, not lossless acquisition.

## P1 desktop preview checkpoint

The opt-in offline demo exposes the existing link/metadata screen through authenticated POST `/api/preview`. `tests/test_m2_preview_fixture.py` covers the synthetic four-type catalog, canonical URL, placeholder (no remote artwork), restricted short redirect, unknown IDs, refresh and denied mutations. The Electron `--smoke-preview` checks actual UI rendering when run. This is fixture scope only; live metadata, artwork, acquisition and full desktop parity remain open. See CI results for observed HTTP and Electron outcomes; do not infer passes from test presence.

## P1 open-catalog increment

The optional MusicBrainz preview resolves exact public track, album and artist URL relationships to titles and catalog IDs. Local mocked transport checks pass; live probe and authenticated route require separate observed evidence. No artwork, playlist enumeration, short-link resolution, Spotify API access or acquisition in this mode. P1 remains partial.

## P2 ordered catalog manifest

Track/album enumeration uses the exact MusicBrainz relation, preserving ordered occurrences, credits, duration and ISRCs where present. Deterministic unit tests pass; authenticated route and actual network enumeration require separate evidence. No Spotify track identity, audio source authorization, artist/playlist enumeration or export integration is implied.

P2 catalog-to-file increment: exact recording ID or unambiguous ISRC and duration checks for explicitly selected authorized MP3s, ordered full batch through the existing six-format worker. Existing tags and originals preserved; no acquisition or release-specific tag rewrite. Local synthetic FFmpeg and metadata checks passed. Mocked catalog HTTP test is provided for CI; actual native catalog selection and installed builds still require verification.

P2 online acquisition increment: explicitly selected Commons original CC0 MP3 pages, license metadata, exact origin, bounded download and hash checks, existing recording ID/ISRC and duration match, ordered output plus source provenance. Does not establish acoustic identity, legal ownership or broad catalog availability. Mocked transport and actual FFmpeg tests do not establish live provider/native UI or installed-build acceptance; automatic source discovery, original provider parity and other source types remain open.

P2 identifier discovery: explicit search from the selected catalog manifest, bounded Commons candidate results with the existing license/origin gate, user selection before native consent. No automated identity or ownership inference. Mocked discovery and real FFmpeg tests do not establish live catalog-matched acquisition. Live transport probe is not a song match. Original provider parity, artist/playlist enumeration, MP3 quality and release-specific metadata/layout/job behavior remain open.

P2 MP3 output: Auto preserves original bytes; 128/192/256/320 kbps use libmp3lame with validation and source-tag preservation. Local and catalog UI expose the choices; IPC and worker reject invalid combinations. Does not restore lost quality or demonstrate original provider acquisition. Release-specific retagging and default desktop consolidation remain open.

P2 edition tags: original text-tag helper reused before output publication across seven formats, including track/disc totals and unique ISRC; MP3 Auto preserves encoded audio for matched exports and bytes for ordinary local export. Source artwork preserved, not certified edition art. Real synthetic FFmpeg/Mutagen checks cover ordered repeated recordings, originals unchanged and native container tag reads. Live metadata completeness and native catalog path need separate verification.

P2 unified desktop: the ordinary launch uses a persistent per-user profile and one screen with catalog lookup and plain offline conversion. Same native consent and parent-only export endpoint; incomplete catalog selections fail. Local synthetic regressions and Chromium with mocked IPC pass; extended Electron and Windows assembly/profile smokes require CI evidence. Legacy unavailable controls are hidden, not removed. No claim of full parity or installed validation.

P2 layouts: all six original directory rules exposed in the unified catalog export path for local and Commons sources. Reuse destination reservation, atomic index and safe naming helpers. Format-specific profiles record only published outputs; existing files are preserved with suffixes, including case collisions. Local real FLAC tests cover all layouts and repeated exports; actual Electron/native and installed validation remain pending. No existing-file reuse, update-tags-in-place, visible export library, retry or playlist-position parity claim.

P2 recovery increment: optional verified output reuse via existing format-specific index receipts, exact source and output SHA-256 plus occurrence/edition/quality checks. Repeat with the same authorized sources to create only missing outputs after a normal partial job/cancel; modified and unindexed files remain untouched. Local real MP3 tests pass; extended Electron and installed validation pending. Hard-crash recovery, in-place retagging, retry without reselecting sources and visible library are still gaps.

P2 indexed library/retry: list only desktop indexed catalog outputs, available/tracked counts, parent-authorized native folder opening by entry ID and session-only retry of the last unsuccessful accepted catalog export with fresh consent and verified reuse. Nine local regression scripts PASS, HTTP/Electron and actual native shell opening pending. Plain conversion library, persistent retry, complete job/log UI and existing-file tag refresh remain open.

P2 visible export job: shared progress panel for local, catalog and retry paths, indeterminate preparation/acquisition, actual completed/reused counts and current track, in-session output/error log, parent-only cancellation with safe-boundary feedback. Existing worker and polling reused. Local audio/event and browser tests do not establish native Electron acceptance; extended cancellation smoke requires CI. Persistent history, tag refresh and full catalog/provider parity remain open.

P2 explicit existing-file tag refresh: MP3 only, opt-in and native consent, exact indexed receipt plus stable source/recording/occurrence/quality identity, unique verified existing output in the expected folder. Reuse original atomic refresh helper; verify encoded stream hash, preserve artwork and selected sources, update receipt and current log. Older receipts require exact reuse before changed-metadata refresh; unverified files and other formats remain collision-safe new exports. Local real MP3 tests pass; native Electron route pending. Full legacy existing-file adoption, edition artwork, artist/playlist/provider and installed acceptance remain gaps.

P2 artist editions: browse paginated MusicBrainz releases credited to the exact artist relation, select an edition by its MBID, revalidate artist credit and enumerate ordered tracks through the existing worker. Selected release uses its real MusicBrainz URL as the index identity, not a fabricated Spotify album ID. One edition at a time; no complete Spotify discography, playlist support or new audio rights implied. Deterministic contract tests and extended Electron fixture provided; live and integrated acceptance remain separate.
