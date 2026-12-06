# Milestone S1 Report — Template & Setup Check (`v0.2.0`)

## 1. Files Changed
- **Core (`scrip-core` `v0.2.0`):**
  - Added: `scrip/setup_check.py`, `tests/test_setup_check.py`, `ASSUMPTIONS.md`, `reports/S1-report.md`
  - Modified: `pyproject.toml` (`0.2.0`), `scrip/__init__.py` (`0.2.0`), `scrip/issues.py` (self-host labels + `get_repo_info`, `get_latest_release`, `tag_exists`), `scrip/workflow_api.py` (exact S22 message), `tests/test_s0_packaging_and_presets.py` (semver version check)
- **Template (`scrip-template`):**
  - Created fresh working tree (no git history, no `LICENSE`): `.github/workflows/{daily, on-comment, on-add-link, index, setup-check, on-setup, update-check, template-ci}.yml`, `.github/ISSUE_TEMPLATE/add-link.yml`, `tests/test_template.py`, `SCRIP_VERSION`, `profile.yaml` (no comments, `AUTO`, `schema_version: 1`), `sources.yaml` (no comments, `india` preset), empty state JSONs, `.gitkeep` dirs, `.gitignore`, `README.md`, `docs/CONFIG.md`, `docs/TROUBLESHOOTING.md`.

## 2. Tests Added by Name
- `tests/test_setup_check.py` (6 tests): `test_all_ten_checks_pass_and_comment_format_matches_7_2`, `test_public_repo_org_owned_missing_secret_and_bad_workflow_api_fail_blocking`, `test_invalid_gemini_key_vs_model_unavailable_vs_rate_limit_distinct_messages`, `test_custom_cron_and_sample_feed_failure_are_non_blocking_warnings`, `test_both_output_paths_issue_triggered_and_workflow_dispatch`, `test_newer_schema_version_fails_config_valid`
- `scrip-template/tests/test_template.py` (8 tests): `test_all_yaml_files_parse_and_required_workflows_exist`, `test_every_workflow_validates_scrip_version_sets_workflow_api_and_timeouts`, `test_template_ci_guarded_to_template_repo_only`, `test_s28_committing_workflows_stage_profile_yaml`, `test_moved_daily_workflow_schedule_and_dry_run_gate`, `test_moved_index_workflow_matches_b13_1_spec`, `test_moved_add_link_form_and_workflow_schemas`, `test_s6_s37_config_no_comments_and_empty_state_files`

## 3. CI-Equivalent Result
- Core test suite: **147/147 passed** locally (`unittest` with offline `/tmp` `feedparser` shim).
- Template test suite: **8/8 passed** locally.
- Privacy scan (secret patterns): **PASS** on both core and template (`D:\scrip-denylist.txt` scan `NOT TESTED LIVE` in offline sandbox).
- `ruff` & live GitHub Actions: `NOT TESTED LIVE`.

## 4. Acceptance Criteria
| ID | Status | Evidence |
| --- | --- | --- |
| 1 | NOT TESTED LIVE | Requires second GitHub account + S3 wizard. |
| 2 | PASS (unit); live NOT TESTED LIVE | `test_public_repo_org_owned_missing_secret_and_bad_workflow_api_fail_blocking` verifies `private_repo` fails with blocking message. |
| 3 | PASS (unit); live NOT TESTED LIVE | `user_account` fails with exact 8.4 message for `Organization`. |
| 4 | PASS (unit); live NOT TESTED LIVE | `test_invalid_gemini_key_vs_model_unavailable_vs_rate_limit_distinct_messages` + `gemini_secret` check produce distinct messages and fixes. |
| 7 | PASS (unit); live NOT TESTED LIVE | `test_every_workflow_validates_scrip_version_sets_workflow_api_and_timeouts` checks `grep -Eq '^v[0-9]+\.[0-9]+\.[0-9]+$'` before `pip install` in all 8 workflows. |
| 11, 12 | PASS (secrets); deny-list NOT TESTED LIVE | `privacy_scan.py` passed on both core and template with 0 secret matches. |

## 5. Deviations
None.

## 6. `QUESTIONS.md` Entries
No new blocking questions; Q6 (license) and Q7 (external URLs) remain open for later milestones.

## 7. Bugs Found in Reused Code
None; caught `fetch_source_feed(http, source)` argument order and `FeedFetchOutcome.parse_result` attribute during S1 unit testing and fixed immediately.

## 8. Confirmations
- Private `AaditJain11/Scrip` untouched (read-only).
- No secrets printed; `setup_check` reports only presence of `GEMINI_API_KEY`.
- No `LICENSE` added to core or template.
