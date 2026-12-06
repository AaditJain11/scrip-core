# Part 1 Report — Onboarding Outcomes Fix (`scrip-core` `v1.2.3` & `scrip-template`)

## Summary
Implemented T27, T28, T31, and T32: three explicit onboarding outcomes (`success`, `nopicks`, `failed`), workflow outcome plumbing (`APPLY_OUTCOME`, `DAILY_OUTCOME`, `COMMIT_OUTCOME`), legacy missing-variable fallback, regenerated contracts (`20` samples including `onboard_nopicks_outcome.json`), and `on-setup.yml` workflow-structure tests.

## Files Changed
- `scrip-core`:
  - `scrip/issues.py`: Added `scrip-setup-nopicks` to `SYSTEM_LABELS` (now 15) and `DEFAULT_LABEL_COLORS`.
  - `scrip/onboard.py`: Implemented `success`, `nopicks` (label `scrip-setup-nopicks`, plain-text comment starting with `"Your settings are saved."`, `<= 600` chars, secret redaction, exact closing line), and `failed` (`"Could not save your settings."` on commit failure), plus missing-variables fallback reading the run log.
  - `scripts/generate_contracts.py`, `docs/CONTRACTS.md`, `contracts/`: Added `onboard_nopicks_outcome.json` and regenerated all 20 contract samples.
  - `tests/test_onboard.py`: Added `test_finish_onboarding_outcome_matrix_t27_t28_t32` covering all 7 outcome matrix cases plus secret redaction and 600-char cap.
  - `pyproject.toml`, `scrip/__init__.py`: Bumped to `1.2.3`.
  - `ASSUMPTIONS.md`: Recorded conservative Section 14 closing-line assumption.
- `scrip-template`:
  - `.github/workflows/on-setup.yml`: Added step IDs (`apply`, `daily`, `commit`, `finish`), `if: always() && steps.apply.outcome == 'success'` on `commit`, and `APPLY_OUTCOME`/`DAILY_OUTCOME`/`COMMIT_OUTCOME` env vars on `finish`.
  - `SCRIP_VERSION`: Pinned to `v1.2.3`.
  - `tests/test_template.py`: Added `test_on_setup_workflow_structure_t28_t32`.

## Tests & Verification
- Core test suite (`SCRIP_RUN_E2E=1`): **178 passed, 0 failed** (including `test_finish_onboarding_outcome_matrix_t27_t28_t32` and `test_contracts_drift.py`).
- Template test suite: **9 passed, 0 failed** (including `test_on_setup_workflow_structure_t28_t32`).
- Privacy scan (`scripts/privacy_scan.py`): **PASS**.
- Live GitHub verification on `aaditjunk1`: **NOT TESTED LIVE** (ready for owner verification).
