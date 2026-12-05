# Milestone S2 Report — Onboarding & First Run (`v0.3.0`)

## 1. Files Changed
- **Added:** `scrip/onboard.py`, `tests/fixtures/setup_payload_valid.json`, `tests/test_onboard.py`, `tests/e2e_selfhost/__init__.py`, `tests/e2e_selfhost/test_e2e_selfhost.py`, `reports/S2-report.md`
- **Modified:** `pyproject.toml` (`0.3.0`), `scrip/__init__.py` (`0.3.0`), `tests/test_setup_check.py` (dynamic `scrip.__version__`), `ASSUMPTIONS.md`, `scrip-template/SCRIP_VERSION` (`v0.3.0`)

## 2. Tests Added by Name
- `tests/test_onboard.py` (5 tests): `test_valid_payload_for_each_preset`, `test_invalid_fields_alone_and_all_together_write_nothing`, `test_non_fresh_repo_refused_with_exact_s31_message`, `test_extra_sources_valid_duplicate_ssrf_and_unreachable`, `test_hostile_strings_and_cli_apply_finish_and_idempotence`
- `tests/e2e_selfhost/test_e2e_selfhost.py` (2 tests): `test_template_workflow_modules_all_resolve_in_installed_core`, `test_e2e_setup_check_onboard_and_first_daily_run`

## 3. CI-Equivalent Result
- Core + E2E test suite: **154/154 passed** locally (`unittest` with offline `/tmp` `feedparser` shim and `SCRIP_TEMPLATE_DIR`).
- Privacy scan (secret patterns): **PASS** on both core and template (`D:\scrip-denylist.txt` `NOT TESTED LIVE`).
- `ruff` & live GitHub Actions: `NOT TESTED LIVE`.

## 4. Acceptance Criteria
| ID | Status | Evidence |
| --- | --- | --- |
| 5 | PASS (unit); live NOT TESTED LIVE | `test_invalid_fields_alone_and_all_together_write_nothing` verifies every invalid field is collected and nothing is written. |
| 6 | PASS (offline E2E); live NOT TESTED LIVE | `test_e2e_setup_check_onboard_and_first_daily_run` applies valid payload, runs `run_daily`, opens pick issues, and posts summary. |
| 11, 12 | PASS (secrets); deny-list NOT TESTED LIVE | `privacy_scan.py` passed on both core and template. |

## 5. Deviations
None.

## 6. `QUESTIONS.md` Entries
None added.

## 7. Bugs Found in Reused Code
- Caught during S2 testing: `load_sources(..., allowed_topics=profile.topics)` rejects preset `topic_hints` outside a user's chosen topic subset. Fixed in `scrip/onboard.py` by intersecting preset `topic_hints` with the chosen topics before saving `sources.yaml`.

## 8. Confirmations
- Private `AaditJain11/Scrip` untouched (read-only).
- SSRF validation reused from `scrip/sources_mgmt.py` for all `extra_sources`.
- No shell interpolation of any issue body or free-text field.
