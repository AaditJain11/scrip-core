# scrip-core

The versioned, pip-installable Python package powering **Scrip** — a curiosity-driven daily finance reading agent running on GitHub Actions.

- **Template repository (for users):** [`AaditJain11/scrip-template`](https://github.com/AaditJain11/scrip-template)
- **Web interface & guided setup:** [`AaditJain11/scrip-web`](https://github.com/AaditJain11/scrip-web) · [Live App](https://AaditJain11.github.io/scrip-web/)

---

## Installation

User repositories pin a release tag in `SCRIP_VERSION` and install directly from GitHub:

```bash
pip install "scrip @ git+https://github.com/AaditJain11/scrip-core@v1.0.0"
python -c "import scrip; print(scrip.__version__)"
```

All runtime dependencies (`pyyaml`, `requests`, `feedparser`, `defusedxml`) are pinned with `==` in `pyproject.toml`. Requires **Python 3.11+**.

---

## Core Design & Guarantees

- **CWD-relative paths:** Every config read and state write (`profile.yaml`, `sources.yaml`, `seen.json`, `queue.json`, `threads.json`, `stats.json`, `topics.json`, `steering.json`, `source_state.json`, `notes/`, `runs/`, `index/`) is strictly relative to the current working directory — never the package install path. CI verifies this by running the entire test suite from an empty temp directory against the installed wheel.
- **Bundled presets (`scrip/presets/`):** Ships verified starter source presets (`india.yaml`, `global.yaml`, `blank.yaml`) loaded via `importlib.resources`.
- **Dynamic owner resolution (`AUTO`):** `owner_github_username: AUTO` resolves from `GITHUB_REPOSITORY_OWNER`, falling back to the owner prefix of `GITHUB_REPOSITORY`.
- **Workflow API guard (`WORKFLOW_API`):** Enforces exact match `WORKFLOW_API=1` in GitHub Actions (or whenever set), failing loudly if template workflows are out of date.
- **Schema migrations (`scrip/migrations.py`):** Ordered atomic migrations run at the start of every CLI entry point. Failed or newer-than-supported schema versions abort before writing anything and open at most one `[scrip-error]` issue per day when live.

---

## CLI Entry Points

| Module | Purpose |
| --- | --- |
| `python -m scrip.daily [--dry-run]` | Daily expiry, feed/arXiv fetch, topic/thread ranking, pick issue creation, run log |
| `python -m scrip.notes` | Reflection note saving, curiosity thread extraction/resolution, slash commands (`/more`, `/mute`, `/source`, `/promote`, `/unqueue`, `/resolve`, `/drop`, `/boost`, `/update`) |
| `python -m scrip.add_link` | Bring-your-own-link intake (queue or immediate pick/note) |
| `python -m scrip.index` | Weekly sitemap archive indexer and auto-disabled feed recovery |
| `python -m scrip.setup_check` | 10-point self-host diagnostic (`private_repo`, `user_account`, `gemini_secret`, `gemini_models`, `config_valid`, `workflow_api`, `core_version`, `schedule`, `sample_feed`, `labels`) |
| `python -m scrip.onboard apply\|finish` | Fresh-repo onboarding payload validation, atomic config write, and post-first-run summary |
| `python -m scrip.update_check` | Weekly `/releases/latest` semver check opening/editing/closing the single `scrip-update` issue |
| `python -m scrip.dry_run` | Source verification dry run |

---

## Wire Contracts & Drift Protection

Machine-generated wire samples produced by the real code paths live in [`contracts/`](contracts/) and are documented in [`docs/CONTRACTS.md`](docs/CONTRACTS.md). `tests/test_contracts_drift.py` regenerates every sample in memory and fails CI if any committed sample drifts by even a single byte.

```bash
python scripts/generate_contracts.py --write
```

---

## Development, Testing & Privacy Scan

```bash
python -m pip install .
python -m pip install pytest==9.2.0 ruff==0.17.6
ruff check scrip tests scripts
pytest -v
python scripts/privacy_scan.py --root . --check-git-history
```

To scan against a private deny-list file (kept outside git):

```bash
SCRIP_PRIVACY_DENYLIST=/path/to/denylist.txt python scripts/privacy_scan.py --root . --check-git-history
```

---

## Releasing & Security

- Release runbook & tag protection (`v*` ruleset): [`docs/RELEASING.md`](docs/RELEASING.md)
- Clean-install verification: `.github/workflows/clean-install.yml` and `scripts/clean_install_check.sh`

## Privacy & Data Notice

> Your notes stay in your private GitHub repo. This website does not store them. To find topics in your notes, Scrip sends them to Google's Gemini. On Google's free tier, Google may use that text to improve its products, and people may review it. If that is not OK, turn on billing for your Gemini key; paid use is not used that way. [Read Google's terms](https://ai.google.dev/gemini-api/terms)
>
> The access key you give this website can read your private notes and post to your issues. Keep it private and let it expire.

---

## License

[MIT](LICENSE)
