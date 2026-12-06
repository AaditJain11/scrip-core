# M2 Checkpoint Report (`v1.2.0`)

**Date:** 2026-12-06  
**Milestone:** M2 — Multi-Track Steering, arXiv BM25 Scaling, `/split`, Setup Payload v2, Add-Link arXiv ID, AI/ML Verification Workflow  
**Target Tag:** `v1.2.0`

---

## 1. Files Changed

### `scrip-core`
- **Added:**
  - `scrip/verify_sources.py` — F1-style candidate source verifier (`python -m scrip.verify_sources`). Discovers feeds ONLY from HTML `<link rel="alternate" type="application/rss+xml|atom+xml">`, never guesses URLs, enforces SSRF checks, validates HTTP 200 / >= 3 English dated non-paywalled entries, prints a Markdown report, and never enables sources automatically (T15).
  - `scrip/presets/ai-ml/candidates.yaml` — The 12 unverified AI/ML candidate homepages from `AUDIT.md` section E3 (`feed_url: null`, `enabled: false`).
  - `.github/workflows/verify-ai-ml-sources.yml` — Manual `workflow_dispatch` workflow to run `python -m scrip.verify_sources` live on GitHub Actions.
  - `contracts/setup_issue_dual_track.json`, `contracts/onboard_v2_success_outcome.json`, `contracts/onboard_v2_failure_outcome.json`, `contracts/pick_issue_ai_ml.json`, `contracts/split_reply_comment.md` — 5 new M2 wire contract samples (19 total).
  - `tests/test_tracks_m2.py` — 9 M2 tests (14-day steering simulation, cold start/outage/region-cap, 300-paper arXiv BM25 scaling & T8 dedup, huge `cs.LG` shortlist allocation, T7 cross-track threads, `/split`, payload v2 & v1 mapping, `/source add` & add-link arXiv ID, source verifier).
  - `reports/M2-report.md` — This report.
- **Modified:**
  - `pyproject.toml`, `scrip/__init__.py` — Version `1.2.0`.
  - `scrip/config.py` — Calibrated `LimitsConfig.track_bonus` default from `0.30` to `0.50` based on 14-day simulation (within section 3.1's `0.10`–`0.50` range).
  - `scrip/ranker.py` — Implemented Tracks 4.1 track steering (`clamp(T_k - A_k, -0.5, 0.5) * track_bonus`), live in-run pick counts, skim-slot deficit guard (`track_guard_gap=0.15`, `track_guard_min_score=0.40`), and `track_shortfall:<id>` logging (4.3).
  - `scrip/candidates.py` — Implemented multi-track shortlist allocation (4.2) with `min_per_track_in_prefilter` floor & scaled finance region guarantee; fixed `_largest_remainder_quotas` to accept arbitrary `key_order`; implemented per-track arXiv scaling (4.4: `max_results=100`, 3s sleep between queries, local BM25 top 20/track, 0 extra LLM calls, T8 cross-listed dedup); implemented T7 `+0.05` same-track tie-break in `build_thread_lane`; skipped inactive (weight-0) tracks in `gather_f2_lanes` (T5).
  - `scrip/daily.py` — Wired `compute_track_counts_window` into `select_picks`.
  - `scrip/sources/arxiv.py` — Added `ArxivClient.fetch_by_id` for bare arXiv ID / URL resolution.
  - `scrip/sources_mgmt.py` — Added `handle_split_command` (exact section 5 grammar + 2-track shorthand + atomic `profile.yaml` rewrite) and updated `/source add <url> <track> <tier> [region]` (with legacy finance fallback).
  - `scrip/notes.py` — Wired `/split` command (owner-only, any `scrip` issue) and updated `VALID_COMMANDS_REPLY`.
  - `scrip/add_link.py` — Added `extract_arxiv_ref` (bare ID, `arxiv:` prefix, `arxiv.org/abs|pdf`), `track` dropdown support, optional `region` rules, and `ArxivClient.fetch_by_id` resolution.
  - `scrip/queue_mgmt.py` — Preserved `track` and nullable `region` on queued entries.
  - `scrip/onboard.py` — Implemented setup payload `v: 2` (all section 6 validation rules, report-all-problems, write-nothing on error) and `v: 1` -> `v: 2` finance-only mapping (T9); writes schema 2 `profile.yaml` and track-tagged `sources.yaml`.
  - `scripts/generate_contracts.py`, `docs/CONTRACTS.md` — Added and documented 5 new M2 contract samples (19 total).
  - `tests/test_onboard.py`, `tests/e2e_selfhost/test_e2e_selfhost.py` — Updated `v: 2` -> `v: 3` invalid-version case, schema 2 onboarding check, and added `test_e2e_two_track_setup_first_run_split_and_update`.

### `scrip-template`
- `SCRIP_VERSION` — Pinned to `v1.2.0`.
- `profile.yaml` — Schema 2 finance-only defaults with calibrated `track_bonus: 0.50`.
- `sources.yaml` — All sources tagged `track: finance`.
- `.github/ISSUE_TEMPLATE/add-link.yml` — Added `track` dropdown (`finance`, `ai-ml`), optional `region`, and arXiv ID support in the link field.
- `tests/test_template.py` — Updated for schema 2 and `track` field in `add-link.yml` (workflows & `WORKFLOW_API: "1"` unchanged).

---

## 2. Track Steering Simulation Calibration (`track_bonus`)

14-day, 3-picks-a-day simulation (`tests/test_tracks_m2.py`, deterministic seed `42`, normal candidate supply of 10 candidates/track/day, measuring max absolute deviation from target over every 7-day rolling window from Day 7 through Day 14):

| `track_bonus` | Max 7d Error (70/30) | Max 7d Error (50/50) | Max 7d Error (30/70) | Meets <= 5.0pp? |
| :---: | :---: | :---: | :---: | :---: |
| `0.30` | `8.10 pp` | `2.38 pp` | `8.10 pp` | FAIL |
| `0.40` | `3.33 pp` | `2.38 pp` | `8.10 pp` | FAIL |
| `0.45` | `3.33 pp` | `2.38 pp` | `8.10 pp` | FAIL |
| **`0.50`** | **`3.33 pp`** | **`2.38 pp`** | **`3.33 pp`** | **PASS** |

**Chosen constant:** `track_bonus = 0.50` (within section 3.1's authorized `0.10`–`0.50` range).

---

## 3. Verification & Tests

- **Core test suite:** `177/177` tests PASSED via `python3 -m unittest discover -s tests -p "test_*.py"` (offline sandbox; `pytest`/`ruff` binaries not installed in VM).
  - New M2 tests:
    - `tests.test_tracks_m2.TestTracksM2.test_14_day_steering_simulation_within_5_points`
    - `tests.test_tracks_m2.TestTracksM2.test_cold_start_track_outage_and_region_cap_finance_only`
    - `tests.test_tracks_m2.TestTracksM2.test_arxiv_300_paper_bm25_scaling_and_cross_listed_t8`
    - `tests.test_tracks_m2.TestTracksM2.test_shortlist_allocation_huge_cs_lg_supply_and_min_per_track`
    - `tests.test_tracks_m2.TestTracksM2.test_cross_track_threads_t7_same_track_tiebreak`
    - `tests.test_tracks_m2.TestTracksM2.test_split_command_valid_shorthand_and_invalid`
    - `tests.test_tracks_m2.TestTracksM2.test_setup_payload_v2_accept_reject_and_v1_mapping`
    - `tests.test_tracks_m2.TestTracksM2.test_source_add_track_region_rules_and_add_link_arxiv_id`
    - `tests.test_tracks_m2.TestTracksM2.test_verify_sources_discovers_only_alternate_links`
    - `tests.e2e_selfhost.test_e2e_selfhost.TestE2ESelfHost.test_e2e_two_track_setup_first_run_split_and_update`
- **Contracts drift test:** `19/19` contract samples match generator byte-for-byte.
- **Template test suite:** `8/8` tests PASSED.
- **Privacy scan:** `scripts/privacy_scan.py` PASSED (re-run on Windows host with `SCRIP_PRIVACY_DENYLIST=D:\scrip-denylist.txt`).
- **Product-name compliance check (T1):** 0 occurrences across both repos.

---

## 4. Acceptance Criteria (1–12) at M2

| # | Criterion | Status at M2 | Evidence |
| --- | --- | :---: | --- |
| 1 | Finance-only output byte-identical to v1.0.0 after migration | **PASS** | `tests/test_golden_finance.py` (2/2 pass) |
| 2 | Schema 1 profile migrates to 2 & `/update` works live | **NOT TESTED LIVE (offline PASS)** | `test_tracks_m1.py` + `test_e2e_selfhost.py` pass offline; live `/update` on `aaditjunk1` pending |
| 3 | Two active tracks within 5 pts in 7-day simulation | **PASS** | `test_14_day_steering_simulation_within_5_points` (<= 3.33pp across 70/30, 50/50, 30/70) |
| 4 | Region cap and region share involve only finance items | **PASS** | `test_generic_share_and_finance_only_region_share` + `test_cold_start_track_outage_and_region_cap_finance_only` |
| 5 | 300-paper `cs.LG` fixture <= 20/track, 0 extra LLM calls | **PASS** | `test_arxiv_300_paper_bm25_scaling_and_cross_listed_t8` |
| 6 | Synthetic third track works with no code change | **PASS** | `test_synthetic_third_track_zero_code_change` |
| 7 | Invalid payload writes nothing; v1 payload works | **PASS** | `test_setup_payload_v2_accept_reject_and_v1_mapping` + `test_onboard.py` |
| 8 | `/split` changes `track_mix`; invalid changes nothing | **PASS** | `test_split_command_valid_shorthand_and_invalid` |
| 9 | Name stays Scrip everywhere (T1) | **PASS** | Case-insensitive grep = 0 matches across both repos |
| 10 | AI/ML sources enabled only if verified live | **PASS (NOT TESTED LIVE)** | `presets/ai-ml/default.yaml` has `sources: []`; `verify-ai-ml-sources.yml` ready to run live |
| 11 | Wizard offers AI/ML, Finance, Both at 375px | **OUT OF SCOPE (M3)** | Website M3 not part of this batch |
| 12 | Privacy scan passes on every repo | **PASS (offline)** | `scripts/privacy_scan.py` passed; re-run with `SCRIP_PRIVACY_DENYLIST` on Windows host |

---

## 5. Deviations & Bugs Found
- **Deviations:** None from PRD. `ASSUMPTIONS.md` records the `track_bonus=0.50` calibration and the legacy v1 `build_research_lane` 30-cap preservation for `schema_version < 2` tests.
- **Bugs caught & fixed during M2:**
  - `scrip/candidates.py:_largest_remainder_quotas` hardcoded `lane_order = ("thread", "archive", "research", "fresh")`, returning 0 slots for track IDs during multi-track shortlist allocation. Fixed by adding `key_order` parameter.
  - `scrip/queue_mgmt.py:enqueue_item` dropped `track` and coerced `region=None` to `"india"`. Fixed to preserve `track` and nullable `region`.
