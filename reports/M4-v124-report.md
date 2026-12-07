# Release `v1.2.4` Report — Public-Repo Safety Net, Setup Check Schema & Busy Crons (T34–T39)

## Summary
Completed Part 1 diagnosis (`reports/DIAG-private-repo.md`) and Part 2 fixes (T34–T39) across `scrip-core` (`v1.2.4`), `scrip-template` (pinned `v1.2.4`, single-commit repo), and `scrip-web`. Tag `v1.3.0` was **not** created (T24, T39).

## Files Changed
- **`scrip-core` (`v1.2.4`):**
  - `reports/DIAG-private-repo.md`: 7-point code diagnosis with file/line evidence and `TEMPLATE_REV` proposal.
  - `scrip/repo_guard.py`: T34 public-repo safety net (`PUBLIC_REPO_REFUSAL_MSG`, `PublicRepoError`, `check_repo_private` with per-`gh_client` caching, `fail_closed`, and `SCRIP_ALLOW_PUBLIC=1` CI-only override).
  - `scrip/onboard.py`: Wired `check_repo_private(..., fail_closed=True)` into `apply_setup_payload` and `main("apply")`; synced E501 wraps.
  - `scrip/daily.py`, `scrip/notes.py`: Wired `check_repo_private(..., fail_closed=False)` before any state/note/thread writes.
  - `scrip/setup_check.py`: T37 runs `run_migrations()` before `config_valid` and reports effective `schema_version`; T38 warns (non-blocking) on `:00` and `:30` crons with verbatim fix text.
  - `tests/test_v124_guards.py`, `tests/test_setup_check.py`, `tests/test_onboard.py`, `tests/test_tracks_m2.py`: Full T34 guard matrix, T37 migration display test, T38 busy-minute tests (`0`, `30`, `27`, `57`, `17`).
  - `scripts/generate_contracts.py`, `contracts/`: Regenerated all 20 contracts with effective `schema_version=2` and quiet cron `27 1 * * *`.
  - `pyproject.toml`, `scrip/__init__.py`: Bumped to `1.2.4`.
- **`scrip-template` (single-commit repo, pinned `v1.2.4`):**
  - `.github/workflows/*.yml`: Added `github.repository != 'AaditJain11/scrip-template'` to every non-CI workflow (T36); moved `daily.yml` (`27 1 * * *`) and `index.yml` (`27 2 * * 0`) off `:00`/`:30`.
  - `SCRIP_VERSION`: Pinned to `v1.2.4`.
  - `docs/TROUBLESHOOTING.md`: Documented public-repo refusal and busy-minute warning.
  - `tests/test_template.py`: Added `test_non_ci_workflows_guard_against_template_repo_and_never_allow_public_t36`.
- **`scrip-web`:**
  - `js/api.js`, `js/wizard-state.js`, `js/ui/wizard.js`: Added `fetchRepoFresh()` (`cache: "no-store"`) and `verifyRepoStillPrivate(client)` right before creating `[scrip-check]` (Step 4) and `Scrip setup` (Step 5b) (T35).
  - `js/cron.js`, `js/copy.js`, `COPY.md`: Shifted `:00` and `:30` UTC minutes 3 minutes earlier (`:57`/`:27`) with explanation (T38).
  - `fixtures/contracts/`: Synced all 20 regenerated contracts.
  - `tests/cron.test.js`, `tests/tracks-m3.test.js`: Added T35 stale-cache & mid-wizard flip tests and T38 half-hour timezone cron shift tests.

## Verification & Acceptance Criteria
- `scrip-core`: **183 passed, 0 failed** (including E2E + `test_contracts_drift.py`); privacy scan **PASS**; zero lines > 100 chars in modified files.
- `scrip-template`: **10 passed, 0 failed** (single-commit repo).
- `scrip-web`: **62 passed, 0 failed** (`security.test.js` & `fixtures-privacy.test.js` **PASS**).
- Acceptance Criteria 9 & 12 (naming & privacy): **PASS**.
- T34–T39 live GitHub verification on a public/flipped repo and template repo: **NOT TESTED LIVE** (ready for owner verification).
