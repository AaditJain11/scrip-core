# Troubleshooting (`scrip-core`)

Every major error and warning message produced by `scrip-core`, its cause, and exact fix.

## Public-Repo Refusal (T34)
- **Message:** `This repo is public, so Scrip will not save anything. On GitHub open Settings, then General, then Danger Zone, then Change visibility, and choose Private.`
- **Cause:** `scrip/repo_guard.py` detected `repo.private == False` during `onboard apply`, `daily`, or `notes`.
- **Fix:** Switch the repository visibility to **Private** on GitHub and re-run **Scrip Setup Check**.

## Onboarding Outcomes (T27, T28)
- **Success:** Setup issue closes without `scrip-setup-failed` or `scrip-setup-nopicks` and opens `>= 1` pick.
- **Saved with no picks (`scrip-setup-nopicks`):** Comment starts with `Your settings are saved.` Settings were committed, but the first daily run crashed or opened 0 picks (e.g., Gemini 429/503 or bad key). Check **Actions → Scrip Daily Picks** or wait for the next scheduled run.
- **Failed (`scrip-setup-failed`):** Either payload validation failed (`Setup could not be applied. No files were changed:`), the repo is not fresh (`Setup can only be applied to a brand-new Scrip...`), or the commit step failed (`Could not save your settings.`). Fix the listed items and retry.

## Busy Cron Minute Warning (T38)
- **Message:** `Next scheduled run: ... — busy minute :00` (or `:30`)
- **Fix:** `GitHub is busy at these times and picks can arrive hours late. Choose a quieter minute such as 27 or 57.` Edit `.github/workflows/daily.yml` (for example `cron: '27 1 * * *'`).

## Workflow & Migration Errors
- **`Your workflow files are out of date. Copy the newest workflows from the template.` (`WORKFLOW_API` mismatch):** Update `.github/workflows/*.yml` from `AaditJain11/scrip-template`.
- **`schema_version N is newer than supported`:** Update `SCRIP_VERSION` to the latest `scrip-core` tag via `/update`.
- **Migration aborted:** Any error during `0 -> 1 -> 2` migration aborts before writing and opens a `scrip-error` issue; inspect `profile.yaml` and `sources.yaml` against [CONFIG.md](CONFIG.md).

## Gemini & Feed Errors
- **`The secret GEMINI_API_KEY isn't set`:** Add `GEMINI_API_KEY` under **Settings → Secrets and variables → Actions**.
- **Invalid Gemini key vs. rate limit (429) vs. model unavailable:** Setup Check distinguishes all three; verify key validity in Google AI Studio, wait a minute on 429, or update `llm.model`/`llm.lite_model` in `profile.yaml`.
- **Source auto-disabled (`source-health` issue):** A feed failed 5 days in a row; `scrip.index` probes and re-enables it automatically once it recovers, or drop it with `/source drop <id>`.
