# Scrip Architecture

Scrip is split into three public repositories (`scrip-core`, `scrip-template`, `scrip-web`) plus each user's private `example-user/scrip` repository.

## Module Map (`scrip-core`)
- `scrip/config.py`: Strict schema 1 & 2 loaders/validators for `profile.yaml` and `sources.yaml`, merging `scrip/tracks/*.yaml` catalogs.
- `scrip/tracks/`: Data-driven track catalogs (`finance.yaml`, `ai-ml.yaml`) and cross-file validator.
- `scrip/presets/`: Bundled starter presets (`finance/{india,global,blank}.yaml`, `ai-ml/{default,research-only}.yaml`).
- `scrip/migrations.py`: Atomic ordered migrations (`0 -> 1 -> 2`), aborting before any write on failure.
- `scrip/repo_guard.py`: T34 public-repo safety net (`check_repo_private`), cached once per `GitHubClient`.
- `scrip/sources/`: Polite HTTP client (`http.py`, SSRF + `robots.txt`), RSS/Atom parser (`feeds.py`), arXiv client (`arxiv.py`).
- `scrip/candidates.py`, `scrip/ranker.py`, `scrip/topics.py`, `scrip/bm25.py`: Multi-track lane gathering, arXiv BM25 top-20 scaling, 40-item shortlist allocation, Gemini classify/rank (1+1 calls), 7-day track & region steering, deficit guard.
- `scrip/daily.py`: Daily pipeline orchestrator, expiry (`expiry.py`), idempotent issue creation (`issues.py`), run log (`store.py`).
- `scrip/notes.py`, `scrip/threads.py`, `scrip/sources_mgmt.py`, `scrip/queue_mgmt.py`: Comment handler, reflection splitter, curiosity thread lifecycle, slash commands.
- `scrip/onboard.py`, `scrip/setup_check.py`, `scrip/update_check.py`, `scrip/verify_sources.py`, `scrip/add_link.py`, `scrip/index.py`: Onboarding, 10-point diagnostic, `/update`, live feed verifier, BYO links, sitemap indexer.

## Daily Flow (`python -m scrip.daily`)
```text
GitHub Actions cron (27 1 * * *) / dispatch
  -> check_workflow_api (WORKFLOW_API=1)
  -> run_migrations (0 -> 1 -> 2)
  -> load_profile + load_sources (CWD-relative)
  -> check_repo_private (fail-open with warning; refuses if private=false)
  -> expire_overdue_picks -> fetch enabled RSS feeds + arXiv (BM25 top-20/track)
  -> prefilter 40 shortlist (largest remainder across tracks + lanes)
  -> Gemini classify (uncached only, 1 call) + rank (1 call)
  -> select 1 deep + 2 skims (7d track steering + deficit guard + finance region cap)
  -> create pick issues idempotently -> write runs/YYYY-MM-DD.log.json & state JSONs
```

## Comment Flow (`python -m scrip.notes`)
```text
GitHub issue_comment (owner-only, non-bot, non-PR)
  -> check_workflow_api -> run_migrations -> check_repo_private (fail-open)
  -> if slash command (/split, /more, /mute, /source, /boost, /drop, /resolve, /promote, /unqueue, /update):
       validate -> update state/config -> post reply
  -> else if shortcut (skip / later / no gaps) or reflection text:
       parse Understood/Gaps (lite LLM splitter fallback) -> write notes/YYYY-MM-DD-slug.md
       -> extract & resolve curiosity threads -> close pick issue -> post confirmation
```

## Setup Flow (`on-setup.yml`)
```text
Owner opens [scrip-setup] issue with <!-- scrip:setup {json} -->
  -> Step 1 (apply): check_repo_private (fail-closed) -> is_fresh_scrip_repo -> validate v2/v1 -> write profile.yaml & sources.yaml
  -> Step 2 (daily, if apply ok): run first scrip.daily
  -> Step 3 (commit, if always() && apply ok): commit & push saved settings + run log
  -> Step 4 (finish, if always()): inspect APPLY/DAILY/COMMIT outcomes + run log
       -> success (picks > 0) | nopicks (scrip-setup-nopicks) | failed (scrip-setup-failed)
```

## Update Flow (`update-check.yml` + `/update`)
```text
Weekly cron (17 3 * * 1) -> GET /repos/AaditJain11/scrip-core/releases/latest
  -> if newer semver: open/edit single scrip-update issue with <!-- scrip:update {"version":"vX.Y.Z"} -->
Owner comments /update on scrip-update issue
  -> verify tag via GitHub API -> write SCRIP_VERSION atomically -> close issue -> reply confirmation
```

## State Files (CWD-Relative)
- `profile.yaml`, `sources.yaml`: Machine-managed schema 2 config (no comments).
- `seen.json`: Map of `item_id -> {status, date, title, url}` for dedup and read tracking.
- `queue.json`: User-queued items (`add-link` / `later`) with `track` and nullable `region`.
- `threads.json`: Curiosity threads (`t_1`, ...) with `status` (`open`, `stale`, `addressed`, `dropped`), `track`, and boost flags.
- `stats.json`: Daily counters under `days[YYYY-MM-DD]` (`picks`, `notes`, `skipped`, `expired`, `by_region`, `by_track`, `by_topic`, `by_lane`, `by_kind`).
- `topics.json`, `steering.json`, `source_state.json`: 90-day topic cache, 14-day `/more`/`/mute` steering, per-source health & ETag state.
- `notes/*.md`, `runs/*.log.json`, `index/*.json`: Saved Markdown notes, daily run logs, optional archive indexes.
