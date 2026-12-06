# scrip-core

The versioned, pip-installable Python package powering **Scrip** — a private, curiosity-driven daily reading agent for **AI & Machine Learning**, **Finance & Markets**, or **Both**, running on GitHub Actions.

- **Template repository (for users):** [`AaditJain11/scrip-template`](https://github.com/AaditJain11/scrip-template)
- **Web interface & guided setup:** [`AaditJain11/scrip-web`](https://github.com/AaditJain11/scrip-web) · [Live App](https://AaditJain11.github.io/scrip-web/)

## Installation

User repositories pin a release tag in `SCRIP_VERSION` and install directly from GitHub:

```bash
pip install "scrip @ git+https://github.com/AaditJain11/scrip-core@v1.2.3"
python -c "import scrip; print(scrip.__version__)"
```

All runtime dependencies (`pyyaml`, `requests`, `feedparser`, `defusedxml`) are pinned with `==` in `pyproject.toml`. Requires **Python 3.11+**.

## Tracks & Rolling Split

Tracks are pure data shipped in `scrip/tracks/` (`finance.yaml` and `ai-ml.yaml`):
- **Single track (`ai-ml` or `finance`):** `track_mix` is `1.0` for that track; inactive tracks (weight `0`) fetch nothing.
- **Both tracks:** Users choose a split in 10% steps (`50/50`, `70/30`, `30/70`, or any 10% step) during the 6-step wizard or anytime via `/split` (for example `/split ai-ml 70` or `/split ai-ml=70 finance=30`). Daily picks steer toward the target split over a rolling 7-day window (`track_bonus = 0.50`, deficit guard on skim slots).
- **Region isolation:** `region_mix`, region steering, and the one-global-per-day cap apply only to tracks with `region_enabled: true` (`finance`). AI/ML items have `region: null`.
- **Bundled presets (`scrip/presets/`):**
  - `finance`: `india`, `global`, `blank`
  - `ai-ml`: `default` (8 live-verified feeds: BAIR Blog, The Gradient, Lil'Log, Ahead of AI, Jay Alammar, Chip Huyen, Eugene Yan, Simon Willison — most publish infrequently, so AI/ML leans on arXiv `cs.LG`, `stat.ML`, `cs.AI`, `cs.CL`, `cs.CV`, `cs.NE` scored locally with BM25 top-20) and `research-only` (arXiv only).

## Onboarding Outcomes (`scrip.onboard`)

`python -m scrip.onboard apply` validates setup payloads (`v: 2` multi-track, plus backward-compatible `v: 1` mapped to finance-only) on fresh repos only. After the first daily run and commit, `python -m scrip.onboard finish` reads `APPLY_OUTCOME`, `DAILY_OUTCOME`, `COMMIT_OUTCOME`, and the run log (falling back to the run log if older workflows omit the env vars) and closes the setup issue with one of three outcomes:
1. **`success`**: Settings saved and at least 1 pick opened; closes with a summary comment.
2. **`nopicks`**: Settings saved and committed, but the first daily run failed or opened 0 picks; applies label `scrip-setup-nopicks` and posts a plain-text notice (`<= 600` chars, no secrets) starting with `"Your settings are saved."`.
3. **`failed`**: Payload rejected, apply crashed, or commit failed (`"Could not save your settings."`); applies label `scrip-setup-failed`.

## Core Design & Guarantees

- **CWD-relative paths:** Every config read and state write (`profile.yaml`, `sources.yaml`, `seen.json`, `queue.json`, `threads.json`, `stats.json`, `topics.json`, `steering.json`, `source_state.json`, `notes/`, `runs/`, `index/`) is strictly relative to the current working directory.
- **Dynamic owner resolution (`AUTO`):** `owner_github_username: AUTO` resolves from `GITHUB_REPOSITORY_OWNER`, falling back to the owner prefix of `GITHUB_REPOSITORY`.
- **Workflow API guard (`WORKFLOW_API`):** Enforces exact match `WORKFLOW_API=1` in GitHub Actions (or whenever set).
- **Schema migrations (`scrip/migrations.py`):** Ordered atomic migrations (`1 -> 2` supported) run at the start of every CLI entry point and abort before writing on any failure.
- **Safety:** Zero shell interpolation of untrusted text, untrusted-text delimiters in LLM prompts, SSRF checks on fetched URLs, private-repo enforcement, and no full article text stored.

## CLI Entry Points

| Module | Purpose |
| --- | --- |
| `python -m scrip.daily [--dry-run]` | Expiry, feed/arXiv fetch, BM25 prefilter, Gemini classify/rank, track & region steering, pick issue creation, run log |
| `python -m scrip.notes` | Reflection note saving, curiosity threads, slash commands (`/more`, `/mute`, `/split`, `/source`, `/promote`, `/unqueue`, `/resolve`, `/drop`, `/boost`, `/update`) |
| `python -m scrip.add_link` | Bring-your-own-link intake (URL or bare arXiv ID, track-aware) |
| `python -m scrip.index` | Weekly sitemap archive indexer and auto-disabled feed recovery |
| `python -m scrip.setup_check` | 10-point self-host diagnostic (15 required labels including `scrip-setup-nopicks`) |
| `python -m scrip.onboard apply\|finish` | Fresh-repo setup validation (`v: 2` and `v: 1`) and 3-outcome completion |
| `python -m scrip.update_check` | Weekly `/releases/latest` semver check managing the single `scrip-update` issue |
| `python -m scrip.verify_sources` | Live `<link rel="alternate">` verifier for AI/ML candidate sources (never auto-enables) |

## Wire Contracts & Development

Machine-generated wire samples live in [`contracts/`](contracts/) (`20` files) and are verified by `tests/test_contracts_drift.py`.

```bash
ruff check .
pytest
SCRIP_PRIVACY_DENYLIST=path/to/denylist.txt python scripts/privacy_scan.py
```

## Privacy Notice

> Your notes stay in your private GitHub repo. This website does not store them. To find topics in your notes, Scrip sends them to Google's Gemini. On Google's free tier, Google may use that text to improve its products, and people may review it. If that is not OK, turn on billing for your Gemini key; paid use is not used that way. [Read Google's terms](https://ai.google.dev/gemini-api/terms)
>
> The access key you give this website can read your private notes and post to your issues. Keep it private and let it expire.
