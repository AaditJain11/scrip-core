# Milestone S4 Report — Update Flow, Migrations & E2E Harness (`v0.4.0`)

## 1. Files Changed
- **Added:** `scrip/update_check.py`, `docs/RELEASING.md`, `tests/test_update_flow.py`, `reports/S4-report.md`
- **Modified:** `scrip/notes.py` (`/update` command + `VALID_COMMANDS_REPLY`), `tests/e2e_selfhost/test_e2e_selfhost.py` (added update-flow E2E + strict check on all template workflow modules), `pyproject.toml` (`0.4.0`), `scrip/__init__.py` (`0.4.0`), `scrip-template/SCRIP_VERSION` (`v0.4.0`)

## 2. Tests Added by Name
- `tests/test_update_flow.py` (3 tests): `test_semver_compare_edge_cases_and_prerelease_ignored`, `test_update_check_opens_edits_and_closes_when_up_to_date`, `test_update_command_happy_path_and_all_security_guards`
- `tests/e2e_selfhost/test_e2e_selfhost.py`: extended `test_e2e_setup_check_onboard_and_first_daily_run` to cover `run_update_check` -> `/update` -> `SCRIP_VERSION` rewrite + issue close; enforced all 7 template workflow modules resolve in installed core.
- Migrations (existing `tests/test_migrations.py`, verified unchanged): `test_custom_migration_step_1_to_2_and_chain_0_to_2`, `test_failed_migration_aborts_before_write_and_opens_error_issue`, `test_newer_than_supported_aborts_without_write_and_opens_single_error_issue`.

## 3. CI-Equivalent Result
- Core + E2E test suite (installed to isolated dir, executed from empty temp CWD): **157/157 passed** locally (`unittest` with offline `/tmp` `feedparser` shim).
- Template test suite: **8/8 passed** locally.
- Privacy scan (`--check-git-history`, secret patterns): **PASS** on both `scrip-core` and `scrip-template` (`D:\scrip-denylist.txt` `NOT TESTED LIVE`).
- `ruff` & live GitHub Actions: `NOT TESTED LIVE`.

## 4. Acceptance Criteria
| ID | Status | Evidence |
| --- | --- | --- |
| 8 | PASS (unit + E2E); live NOT TESTED LIVE | `test_update_command_happy_path_and_all_security_guards` + E2E harness verify non-owner ignored, wrong label/hostile version/missing tag rejected, owner `/update` rewrites only `SCRIP_VERSION`. |
| 9 | PASS (unit); live NOT TESTED LIVE | `tests/test_migrations.py` tests injected `1 -> 2` step, failing step abort-before-write, and newer-than-supported rejection. |
| 10 | PASS (local); CI NOT TESTED LIVE | All 157 tests ran from an empty temp dir against isolated installed `scrip` `0.4.0`. |
| 11, 12 | PASS (secrets + git history); deny-list NOT TESTED LIVE | `privacy_scan.py --check-git-history` passed with 0 matches on both repos. |

## 5. Deviations
None.

## 6. `QUESTIONS.md` Entries
None added (Q6 license and Q7 external URLs remain open for S3/S5).

## 7. Bugs Found in Reused Code
None in S4.

## 8. Confirmations
- Private `AaditJain11/Scrip` untouched (read-only).
- `/update` reads target version ONLY from `<!-- scrip:update {"version": "..."} -->`, validates semver regex, and verifies tag existence on `AaditJain11/scrip-core` via GitHub API before writing `SCRIP_VERSION`.
- Release notes placed inside fenced `text` code block (untrusted text).
