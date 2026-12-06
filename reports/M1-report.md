# M1 Checkpoint Report (`v1.1.0`)

**Date:** 2026-12-06  
**Milestone:** M1 — Track Data Model & Schema 2 (No Behavior Change for Finance-Only)  
**Target Tag:** `v1.1.0`

---

## 1. Files Changed

### `scrip-core`
- **Added:**
  - `scrip/tracks/__init__.py` — Data-driven track catalog loader (`load_track_catalog`, `load_track`) and cross-file validator (`validate_track_catalog`).
  - `scrip/tracks/finance.yaml` — Finance and Markets catalog (exact 13 topics, keywords, `q-fin.` categories/prefixes, prompt rules, 3 prompt-pack stances, blocked keywords, presets).
  - `scrip/tracks/ai-ml.yaml` — AI and Machine Learning catalog (12 topics & keywords verbatim from `AUDIT.md` section E1 with 0 changes; `cs.LG`, `stat.ML`, `cs.AI`, `cs.CL`, `cs.CV`, `cs.NE`; prefixes `cs.`, `stat.`; 3 ML-paper prompt-pack stances with zero finance language; default blocked keywords).
  - `scrip/presets/finance/{india,global,blank}.yaml` — Moved finance presets under `presets/finance/` with `track: finance` on every source.
  - `scrip/presets/ai-ml/{default,research-only}.yaml` — arXiv-only AI/ML presets (`sources: []` until verified live per T15).
  - `scripts/generate_golden.py` — Pinned-ref golden generator (`--ref v1.0.0` via `git archive`).
  - `tests/golden/finance_only_v1_0_0.json` — Frozen v1.0.0 finance-only golden records (shortlist, 6 prompts, selected picks, issue renders, run log, stats).
  - `tests/test_golden_finance.py` — Byte-for-byte golden regression tests (both v1 and migrated v1->v2).
  - `tests/test_tracks_m1.py` — Catalog, schema 2, migration 1->2, generic share, AI/ML prompt-pack, and synthetic 3rd track (`climate-tech`) tests.
  - `reports/M1-report.md` — This report.
- **Modified:**
  - `pyproject.toml`, `scrip/__init__.py` — Version `1.1.0`; added `tracks/*.yaml` and `presets/*/*.yaml` to `package-data`.
  - `scrip/presets/__init__.py` — Track-scoped preset loading with backward-compatible finance defaults.
  - `scrip/models.py` — Added `Item.track: str = "finance"` and made `Item.region: str | None`.
  - `scrip/config.py` — Added `TrackProfileConfig`, schema 2 validation & catalog merge, 5 new `LimitsConfig` fields (`track_window_days`, `track_bonus`, `track_guard_gap`, `track_guard_min_score`, `min_per_track_in_prefilter`), dynamic `allowed_arxiv_prefixes` validation (removed hard-coded `q-fin.`), and `SourceConfig.track` + `region_enabled` rules.
  - `scrip/migrations.py` — Bumped `CURRENT_SCHEMA_VERSION = 2`; implemented atomic `1 -> 2` migration across `profile.yaml`, `sources.yaml`, `stats.json`, and `queue.json` with abort-before-write.
  - `scrip/sources/feeds.py` — Replaced `Asia/Kolkata` fallback with `UTC` (T17) and propagated `track=source.track`.
  - `scrip/topics.py` — Generalized `compute_share_7d`; `compute_region_share_7d` counts finance picks with a region only (T6); added `compute_track_counts_window` and `compute_track_share_7d`.
  - `scrip/prompts_pack.py` — Loads 3 stances and footer from track catalog (byte-identical for finance).
  - `scrip/threads.py` — Injected `domain_label` into `extract_single_thread` (byte-identical for `"finance"`).
  - `scrip/notes.py` — Generalized comment splitter prompt (`"finance reading reflection"` -> `"reading reflection"`).
  - `scrip/ranker.py` — Catalog-driven `build_classify_instruction` and `build_rank_instruction` (byte-identical for finance-only), region line gated by `region_enabled`, nullable `region` on promoted queue items.
  - `scrip/issues.py` — Added `track:<id>` label, conditional `region:<r>`, `**Track:** <display_name>` first header prefix, conditional `**Region:**`.
  - `scrip/daily.py` — Added `by_track` to `stats.json`, conditional `by_region`, `track` on run-log picks, and `track_share_7d` in run log.
  - `scrip/onboard.py` — Kept writing schema 1 in M1 (upgraded in M2) while reading catalog/tracks cleanly if base profile is schema 2.
  - `scripts/generate_contracts.py` & `contracts/pick_issue.json` — Updated preset path and regenerated contracts for M1 label/header additions.
  - `tests/test_issues.py`, `tests/test_migrations.py`, `tests/test_path_audit.py` — Minimal PRD-mandated expectation updates (`track:finance` label and `CURRENT_SCHEMA_VERSION == 2`).

### `scrip-template`
- `profile.yaml` — Updated to schema 2 defaults (finance-only, `track_mix: {finance: 1.0}`).
- `sources.yaml` — Added `track: finance` to all sources.
- `SCRIP_VERSION` — Pinned to `v1.1.0` (will be bumped to `v1.2.0` at M2).
- `tests/test_template.py` — Updated schema 2 assertions; kept all workflow files and `WORKFLOW_API: "1"` unchanged.

---

## 2. Verification & Tests

- **Core test suite:** `167/167` tests PASSED via `python3 -m unittest discover -s tests -p "test_*.py"` (offline sandbox; `pytest` and `ruff` binaries are not installed in this VM, so full unittest + Python AST/style verification was executed).
  - New M1 tests:
    - `tests.test_golden_finance.TestGoldenFinanceOnly.test_finance_only_v1_matches_golden_byte_for_byte`
    - `tests.test_golden_finance.TestGoldenFinanceOnly.test_finance_only_migrated_v2_matches_golden_byte_for_byte`
    - `tests.test_tracks_m1.TestTrackCatalogAndM1.test_bundled_track_catalog_validates`
    - `tests.test_tracks_m1.TestTrackCatalogAndM1.test_ai_ml_prompt_pack_has_no_finance_language`
    - `tests.test_tracks_m1.TestTrackCatalogAndM1.test_catalog_validator_rejects_inconsistent_prefixes`
    - `tests.test_tracks_m1.TestTrackCatalogAndM1.test_schema2_profile_and_sources_validation`
    - `tests.test_tracks_m1.TestTrackCatalogAndM1.test_migration_1_to_2_realistic_and_abort_before_write`
    - `tests.test_tracks_m1.TestTrackCatalogAndM1.test_generic_share_and_finance_only_region_share`
    - `tests.test_tracks_m1.TestTrackCatalogAndM1.test_synthetic_third_track_zero_code_change`
- **Template test suite:** `8/8` tests PASSED.
- **Privacy scan:** `python3 scripts/privacy_scan.py` PASSED (note: `SCRIP_PRIVACY_DENYLIST` / `D:\scrip-denylist.txt` is on the owner's Windows host and must be re-run locally with `SCRIP_PRIVACY_DENYLIST` set).
- **Product-name compliance check (T1):** Verified 0 occurrences of the rejected alternate name (case-insensitive) across `scrip-core` and `scrip-template`.

---

## 3. Acceptance Criteria (1–12) at M1

| # | Criterion | Status at M1 | Evidence |
| --- | --- | :---: | --- |
| 1 | Finance-only output byte-identical to v1.0.0 after migration | **PASS** | `tests/test_golden_finance.py` (2/2 pass against `tests/golden/finance_only_v1_0_0.json` with only PRD-mandated additions: `track:finance`, `**Track:**`, `by_track`, generic splitter) |
| 2 | Schema 1 profile migrates to 2 & `/update` works live | **PARTIAL / NOT TESTED LIVE** | Offline migration 1->2 PASS in `test_tracks_m1.py`; live `/update` on `aaditjunk1` is NOT TESTED LIVE |
| 3 | Two active tracks within 5 pts in 7-day simulation | **DEFERRED TO M2** | Implemented in M2 (`v1.2.0`) |
| 4 | Region cap and region share involve only finance items | **PASS** | `compute_region_share_7d` + `test_generic_share_and_finance_only_region_share` |
| 5 | 300-paper `cs.LG` fixture <= 20/track, 0 extra LLM calls | **DEFERRED TO M2** | Implemented in M2 (`v1.2.0`) |
| 6 | Synthetic third track works with no code change | **PASS** | `test_synthetic_third_track_zero_code_change` (`climate-tech`) |
| 7 | Invalid payload writes nothing; v1 payload works | **DEFERRED TO M2** | Payload v2 implemented in M2 (`v1.2.0`) |
| 8 | `/split` changes `track_mix`; invalid changes nothing | **DEFERRED TO M2** | Implemented in M2 (`v1.2.0`) |
| 9 | Name stays Scrip everywhere (T1) | **PASS** | Case-insensitive grep across both repos = 0 matches |
| 10 | AI/ML sources enabled only if verified live | **PASS** | `scrip/presets/ai-ml/default.yaml` and `research-only.yaml` have `sources: []` |
| 11 | Wizard offers AI/ML, Finance, Both at 375px | **OUT OF SCOPE (M3)** | Website M3 not part of this batch |
| 12 | Privacy scan passes on every repo | **PASS (offline)** | `scripts/privacy_scan.py` passed; re-run with `SCRIP_PRIVACY_DENYLIST` on Windows host |

---

## 4. Deviations & Bugs Found
- **Deviations:** None from PRD. `ASSUMPTIONS.md` records that schema 2 optional top-level keys (`allow_paywalled`, `max_excerpt_chars`, `blocked_domains`, `blocked_keywords`) default safely when omitted (matching PRD section 3.1's compact YAML) and that `load_sources(..., require_track=False)` preserves backward compatibility for existing v1 fixture tests while schema 2 callers enforce `require_track=True`.
- **Bugs caught & fixed during M1:**
  - `scrip/onboard.py` hardcoded `new_profile["schema_version"] = CURRENT_SCHEMA_VERSION`, which wrote schema 1 flat keys with `schema_version: 2` when `CURRENT_SCHEMA_VERSION` bumped to 2. Fixed to write `1` in M1 (upgraded to schema 2 in M2).
  - `scrip/ranker.py` coerced promoted queue `region` via `str(q["region"])`, which would have turned `None` into `"None"` for non-region tracks. Fixed to preserve `None`.
