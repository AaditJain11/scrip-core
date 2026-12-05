# QUESTIONS.md — Scrip Self-Host (Milestone S0)

## Resolved in S0 (Owner Decisions S21–S29)

1. **Q1 (`schema_version` & migrations — S10):** Resolved as Option A. Integer `schema_version`, `CURRENT_SCHEMA_VERSION = 1`, missing key treated as `0` and migrated `0 -> 1`. Runner accepts its migration list as a parameter so tests can inject a `1 -> 2` step. Newer-than-supported and failed migrations exit non-zero, write nothing, and open at most one `[scrip-error]` issue per day only when `GITHUB_TOKEN` and `GITHUB_REPOSITORY` are present and not a dry run.
2. **Q2 (`WORKFLOW_API` enforcement — S9):** Resolved as Option B. `WORKFLOW_API` must equal `"1"` when `GITHUB_ACTIONS == "true"` or when `WORKFLOW_API` is present; unset is allowed locally and in tests.
3. **Q3 (Bundled presets — S15):** Resolved. Preset files under `scrip/presets/` are mappings (`name`, `description`, `sources`, `default_topics` [all 13 ids], `default_region_mix`). `india.yaml` has the 5 verified India sources + `damodaran` + `bank-underground` (`india_heavy`); `global.yaml` has `damodaran` + `bank-underground` (`global_heavy`); `blank.yaml` has `sources: []` (`balanced`). `marginalrevolution-com` is excluded.
4. **Q4 (Sanitized test fixtures & template tests):** Resolved as Option A. Sanitized `tests/fixtures/profile.yaml` (`test-owner`) and `tests/fixtures/sources.yaml`; personal handle removed from `scrip/sources/arxiv.py` (neutral fallback `"scrip-user"`) and all tests; template-workflow tests deleted from core (moving to `scrip-template` in S1).
5. **Q5 (`AUTO` fallback & orphaned files — S4):** Resolved as Option B. `AUTO` resolves `GITHUB_REPOSITORY_OWNER`, else the owner prefix of `GITHUB_REPOSITORY`, else `ConfigError("owner_github_username is AUTO but no repository owner could be determined")`. Orphaned `scrip/add_paper.py` omitted from snapshot.

## Open (Non-Blocking for S0; Needed Before S1–S5)

6. **License (Section 6, 15.3):** No `LICENSE` file added in S0; awaiting owner choice (e.g., MIT) before S1/public launch.
7. **External URLs (Section 8.2, 8.3, 15.5):** Confirm in a browser before S3: template generate URL, Google AI Studio API key page, and Google Gemini API terms page.
