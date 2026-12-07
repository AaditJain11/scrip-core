# Diagnosis Report — Public Repo Guard, `schema_version=0`, Template Self-Runs & Busy Crons

## Observed Facts (from Owner)
- **Repo:** `<unknown>` (not guessed)
- **How started:** `<unknown>`
- **Wizard used:** `<unknown>`
- **Log observed:** Setup Check `FAIL` on core `v1.2.3` with `private_repo` failing (`"Your repo is public"`), all other 9 checks passing, `config_valid` reporting `"schema_version=0, 12 source(s)"`, and `schedule` reporting `"Next scheduled run: 2026-12-07 07:00 IST (cron '30 1 * * *')"`.

---

## 1. Ways a PUBLIC repo can get past Wizard Step 3 and reach `[scrip-check]` or `[scrip-setup]`

- **Stale cached `GET /repos` response (ETag in `js/api.js`):**
  - Step 3 (`testConnection` in `scrip-web/js/api.js:409–462`): **RULED OUT**. `testConnection` instantiates `new GitHubApiClient({ ..., cacheStorage: null })` (`api.js:409`) and calls `client.request("/repos/...", { useCache: false })` (`api.js:440`), which sets `init.cache = "no-store"` (`api.js:136–138`).
  - Steps 4 and 5b (`scrip-web/js/ui/wizard.js:461–469` and `750–762`): **CONFIRMED GAP**. Neither `triggerSelfCheck` nor `runOnboarding` re-queries `GET /repos/{repo}` before creating the check issue or setup issue. A repo flipped from private → public *after* Step 3 passes proceeds directly to creating issues.
- **Fine-grained token response shape:** **RULED OUT**. `scrip-web/js/api.js:455–462` checks strict boolean equality `repoInfo.private === true`; any `false`, `null`, or missing field fails the `private` check.
- **Legacy persisted step mapping & reload resume logic:** **CONFIRMED**. `scrip-web/js/ui/wizard.js:195–201` calls `deriveWizardStepFromState(state, { signedIn: true, repoPrivate: true, ... })` with hardcoded `repoPrivate: true` without querying GitHub, and `scrip-web/js/wizard-state.js:158–170` resumes directly at `step4`/`step5a`/`step5b` from `localStorage["scrip.wizard"]`.
- **Check started outside the wizard:** **CONFIRMED**. `setup-check.yml` can be triggered directly via GitHub Actions **Run workflow** (`workflow_dispatch`) or by opening a `[scrip-check]` issue on GitHub without using Scrip Web.

---

## 2. Core Write Entry Points — Current `private` Repo Checks

Grep of `scrip-core/scrip/` confirms `gh_client.get_repo_info()` is called **only** in `scrip/setup_check.py:172`.

| Entry Point | Checks `repo.private`? | Status |
| --- | --- | --- |
| `scrip/onboard.py` (`apply`) | No | **CONFIRMED MISSING** |
| `scrip/daily.py` (`run_daily` / `main`) | No | **CONFIRMED MISSING** |
| `scrip/notes.py` (`handle_issue_comment_event` / `main`) | No | **CONFIRMED MISSING** |
| `scrip/add_link.py` (`main`) | No | **CONFIRMED MISSING** |
| `scrip/index.py` (`main`) | No | **CONFIRMED MISSING** |

---

## 3. Why `config_valid` Reports `schema_version=0` on `v1.2.3`

- **CONFIRMED:** `scrip/setup_check.py` (`run_setup_check()` and `main()`, lines `248–272` and `500–565`) **never calls `run_migrations()`** (unlike `daily.py`, `notes.py`, `onboard.py`, `add_link.py`, and `index.py`).
- At `scrip/setup_check.py:255–265`, it parses raw `profile.yaml` with `yaml.safe_load` and `load_profile()`. On a pre-self-host `profile.yaml` lacking `schema_version`, `load_profile()` defaults `schema_version` to `0`, so `config_valid` prints `schema_version=0` instead of running migrations first and reporting the effective schema version (`2`).

---

## 4. Can Template Workflows Run Inside Public `AaditJain11/scrip-template`?

- **CONFIRMED.** Only `template-ci.yml:16` has `if: github.repository == 'AaditJain11/scrip-template'`.
- **Scheduled workflows with NO repository guard:**
  - `daily.yml:5` (`cron: '30 1 * * *'`) — runs daily on `scrip-template`, fails on missing `GEMINI_API_KEY`, and can open `[scrip-error]` issues in the public template repo.
  - `index.yml:5` (`cron: '0 2 * * 0'`) — runs weekly on `scrip-template`.
  - `update-check.yml:5` (`cron: '17 3 * * 1'`) — runs weekly on `scrip-template` and can open `scrip-update` issues there.
- **Event workflows (`on-comment.yml`, `on-add-link.yml`, `on-setup.yml`, `setup-check.yml`):** Guard on `github.event.sender.login == github.repository_owner` (blocking non-owners), but still fire inside the public template repo if the owner triggers them via issue or `workflow_dispatch`.

---

## 5. Existing Cron Lines & Minutes

- `scrip-template/.github/workflows/daily.yml:5`: `cron: '30 1 * * *'` — minute **30** (busy GitHub peak slot).
- `scrip-template/.github/workflows/index.yml:5`: `cron: '0 2 * * 0'` — minute **0** (busy GitHub peak slot).
- `scrip-template/.github/workflows/update-check.yml:5`: `cron: '17 3 * * 1'` — minute **17** (quiet).
- `scrip-web/js/cron.js:46–56` (`localTimeToUtcCron`): emits exact `utcMinute` with no `:00`/`:30` avoidance (e.g., `07:00 Asia/Kolkata` → `30 1 * * *`, `07:30 Asia/Kolkata` → `0 2 * * *`).

---

## 6. How a Repo Can Have 12 Sources

Code paths that write `sources.yaml`:
1. `scrip/onboard.py` (`apply_setup_payload`): combines chosen track presets + up to 5 `extra_sources`.
2. `scrip/sources_mgmt.py` (`/source add` via `scrip/notes.py`): appends 1 source per command (cap 40).
3. `scrip/add_link.py`: does **not** write `sources.yaml` (writes `queue.json` or opens a pick issue).

Bundled preset counts:
- `finance/india.yaml`: **7** sources
- `finance/global.yaml`: **2** sources
- `finance/blank.yaml`: **0** sources
- `ai-ml/default.yaml`: **8** sources
- `ai-ml/research-only.yaml`: **0** sources

Combinations that produce **12** sources:
- `finance/india` (7) + 5 `extra_sources` (or 5 `/source add` calls) = **12**
- `ai-ml/default` (8) + `finance/blank` (0) + 4 extra = **12**
- `ai-ml/default` (8) + `finance/global` (2) + 2 extra = **12**
- Pre-self-host `sources.yaml` (which carried 12 sources across enabled/disabled finance feeds with `schema_version=0`) = **12**

---

## 7. Proposal Only (Not Built): Detecting Outdated User Workflows (`TEMPLATE_REV`)

- **Design:** Add `TEMPLATE_REV: "2"` (monotonic integer) to template workflow `env:` blocks alongside `WORKFLOW_API: "1"`. In `scrip/setup_check.py`, compare `os.environ.get("TEMPLATE_REV")` against `RECOMMENDED_TEMPLATE_REV` in `scrip-core`; if missing or lower, emit a **non-blocking** `workflow_rev` warning listing what improved (e.g. 3-outcome `on-setup.yml`, `sources.yaml` commit in `daily.yml`) with a link to `scrip-template`.
- **Cost:** ~15 lines in `setup_check.py` + 1 env line per template workflow + 1 unit test.
- **Risks:** (a) False positives for users who intentionally forked/customized workflows without bumping `TEMPLATE_REV`; (b) users must still copy workflow updates manually (or via a PAT with `workflows` scope), since default `GITHUB_TOKEN` cannot modify `.github/workflows/*.yml`.
