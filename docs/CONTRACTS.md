# Scrip Core Wire Contracts (`contracts/`)

This document catalogs the real wire formats produced and consumed by `scrip-core`. Every file under `contracts/` is generated directly by running the actual `scrip-core` code paths with mocked network/GitHub/Gemini clients (`python scripts/generate_contracts.py --write`) and verified against drift by `tests/test_contracts_drift.py`.

All user account names in samples use `example-user` and user repositories use `example-user/scrip`.

---

## 1. Setup Check Comment on a `[scrip-check]` Issue

- **Triggering issue:** Title starts with `[scrip-check]` **or** carries label `scrip-check` (owner-only).
- **Reply:** Posted as a comment on the triggering issue, then the issue is closed.
- **Machine-readable part:** Hidden HTML comment at the end of the comment body matching `<!--\s*scrip:check\s+(\{.*?\})\s*-->`.
  - JSON keys: `v` (`1`), `ok` (`true` iff all 6 blocking checks pass), `core_version` (`"vX.Y.Z"`), `checks` (array of `{id, ok, detail, fix}`).
  - Blocking check IDs: `private_repo`, `user_account`, `gemini_secret`, `gemini_models`, `config_valid`, `workflow_api`.
  - Non-blocking check IDs: `core_version`, `schedule`, `sample_feed`, `labels`.
- **Samples:**
  - `contracts/setup_check_comment_pass.md` — all 10 checks pass (`ok: true`).
  - `contracts/setup_check_comment_public_repo.md` — blocking failure on `private_repo` (`ok: false`).
  - `contracts/setup_check_comment_invalid_gemini_key.md` — blocking failure on `gemini_models` (`HTTP 401`, `ok: false`).
  - `contracts/setup_check_comment_missing_secret.md` — blocking failure on `gemini_secret` + skipped `gemini_models` (`ok: false`).
  - `contracts/setup_check_comment_org_repo.md` — blocking failure on `user_account` (`Organization`, `ok: false`).

---

## 2. Setup Check Result Issue (`workflow_dispatch`)

- **Sample:** `contracts/setup_check_dispatch_issue.json`
- **Title prefix:** `[scrip-check-result] ` (exact title: `[scrip-check-result] Setup Check PASS` or `[scrip-check-result] Setup Check FAIL`).
- **Labels:** `["scrip-check-result"]` (never `scrip-check`, so it cannot re-trigger itself). Created and immediately closed.
- **Machine-readable part:** Same `<!-- scrip:check {...} -->` JSON block at the end of `body`, plus the identical Markdown checklist written to `$GITHUB_STEP_SUMMARY`.

---

## 3. Onboarding Setup Issue (Website → Repo)

- **Sample:** `contracts/setup_issue.json` (built from `tests/fixtures/setup_payload_valid.json`).
- **Title prefix:** `[scrip-setup]` (exact website title: `[scrip-setup] Start my Scrip`).
- **Labels:** `["scrip", "scrip-setup"]` (workflow triggers on owner + either `[scrip-setup]` title prefix or `scrip-setup` label).
- **Machine-readable part:** Hidden HTML comment `<!-- scrip:setup {...} -->` in `body` matching `<!--\s*scrip:setup\s+(\{.*?\})\s*-->`.
  - JSON keys: `v` (`1`), `preset` (`"india" | "global" | "blank"`), `topics` (≥ 3 valid topic IDs), `region_mix` (`"india_heavy" | "balanced" | "global_heavy"`), `interests` (`<= 200` chars), `level` (`"learning the basics" | "curious generalist" | "experienced"`), `timezone` (valid IANA string), `extra_sources` (≤ 5 `{url, region, tier}` objects).

---

## 4. Onboarding Finish Comments (Success & Failure)

- **Success sample:** `contracts/onboard_success_comment.md`
  - **Target:** Comment posted on the triggering `[scrip-setup]` issue, then issue is closed.
  - **Labels added:** None.
  - **Machine-readable / key phrase:** Human-readable summary starting with `Setup complete! Applied preset \`<preset>\` (...)` and reporting `First daily run opened **<N>** pick(s).` (read from the newest `runs/<date>.log.json`). The website detects completion by watching for the closed setup issue and new `pick` issues.
- **Failure sample:** `contracts/onboard_failure_outcome.json`
  - **Target:** Comment posted on the triggering `[scrip-setup]` issue, then issue is closed.
  - **Labels added:** `["scrip-setup-failed"]`.
  - **Machine-readable / key signal:** Presence of label `scrip-setup-failed` plus bulleted list of every validation or freshness error under `Setup could not be applied. No files were changed:`.

---

## 5. Update Issue & `/update` Reply

- **Update issue sample:** `contracts/update_issue.json`
  - **Title format:** `Scrip <version> is available` (prefix `Scrip `, suffix ` is available`).
  - **Labels:** `["scrip", "scrip-update"]`. Only one open `scrip-update` issue exists at a time; newer releases edit it, and once up to date it is closed with comment `Up to date.`.
  - **Machine-readable part:**
    - Hidden HTML comment `<!-- scrip:update {"version":"vX.Y.Z"} -->` matching `<!--\s*scrip:update\s+(\{.*?\})\s*-->` (sole source of truth for `/update`).
    - Untrusted release notes enclosed in a fenced `` ```text `` block (truncated to 3,000 chars).
- **`/update` reply sample:** `contracts/update_reply_comment.md`
  - **Target:** Owner comments `/update` on the open `scrip-update` issue.
  - **Exact reply line:** `Updating to <version>. Your next run will use it.` (then issue is closed and only `SCRIP_VERSION` is modified).

---

## 6. Daily Run Log & Pick Issue

- **Run log sample:** `contracts/daily_run_log.json` (written to `runs/<YYYY-MM-DD>.log.json`).
  - **Labels / title:** Repository file (not an issue).
  - **Machine-readable part:** Entire file is JSON. Key fields consumed by Scrip Web's health strip and Week Report: `date`, `trigger`, `started_at`, `finished_at`, `sources[]`, `lane_counts`, `llm_calls`, `llm_degraded`, `picks[]`, `warnings[]`.
- **Pick issue sample:** `contracts/pick_issue.json`
  - **Title prefix:** `[deep] ` or `[skim] ` (title truncated to 120 chars).
  - **Labels:** `["scrip", "pick", "<deep|skim>", "kind:<kind>", "region:<india|global>", "lane:<lane>", "topic:<primary_topic>"]`.
  - **Machine-readable part:**
    - Hidden HTML comment `<!-- scrip:meta {...} -->` matching `<!--\s*scrip:meta\s+(\{.*?\})\s*-->` with `item_id`, `url`, `title`, `source_id`, `source_name`, `kind`, `region`, `tier`, `lane`, `topics`, `excerpt`, `expires_on`, `role`, `thread_ids`.
    - Collapsible `<details>` prompt pack block for copy-to-chat.

---

## 7. Failed Run `[scrip-error]` Issue

- **Sample:** `contracts/scrip_error_issue.json`
- **Title prefix:** `[scrip-error] ` (e.g. `[scrip-error] all sources failed on <YYYY-MM-DD>` or `[scrip-error] schema migration failed on <YYYY-MM-DD>`).
- **Labels:** `["scrip-error"]` (or `["scrip", "scrip-error"]` for schema migration failures).
- **Machine-readable part:** Open issue presence with label `scrip-error` and title prefix `[scrip-error] ` drives the pink `"Last run failed. See why"` state in Scrip Web's health strip.

---

## Regenerating & Drift Protection

```bash
python scripts/generate_contracts.py --write
pytest -v tests/test_contracts_drift.py
```

`tests/test_contracts_drift.py` regenerates all 14 samples in memory and fails CI if any committed file in `contracts/` differs by even a single byte.

## Tracks v2 Contract Samples (added in v1.2.0)

- `contracts/setup_issue_dual_track.json` — Dual-track `<!-- scrip:setup {"v":2,...} -->` issue payload (`ai-ml` 70% + `finance` 30%).
- `contracts/onboard_v2_success_outcome.json` — Successful `apply_setup_payload` return for a v2 dual-track payload.
- `contracts/onboard_v2_failure_outcome.json` — Multi-error rejection outcome for an invalid v2 payload (writes nothing).
- `contracts/pick_issue_ai_ml.json` — AI and Machine Learning pick issue (`track:ai-ml`, no `region:*` label, no `**Region:**`, ML prompt pack).
- `contracts/split_reply_comment.md` — Confirmation comment posted for `/split ai-ml 60`.
- `contracts/onboard_nopicks_outcome.json`: Onboarding `nopicks` outcome (label `scrip-setup-nopicks`, plain-text comment starting with `Your settings are saved.`, `<= 600` chars) (T27, T31).
