# Owner Checklist — Private Upgrade, Usability Test & v1.3.0 Launch (T26)

This checklist covers the owner-only steps after `v1.2.3` and M3 (`scrip-web`) are live and verified on the test account.

## 1. Upgrade Your Private Scrip Instance via `/update`
1. Confirm the test account passes all five live checks on `v1.2.3`.
2. In your private Scrip repository, open **Actions → Scrip Update Check → Run workflow**.
3. Open the newly created (or updated) issue labeled `scrip-update` and comment:
   ```text
   /update
   ```
4. Confirm the bot replies `Updating to v1.2.3. Your next run will use it.` and commits `SCRIP_VERSION = v1.2.3`.
5. Run **Actions → Scrip Daily Picks → Run workflow** once and verify:
   - `profile.yaml` migrated cleanly to `schema_version: 2` (`track_mix: {finance: 1.0}` and `tracks.finance` with your original overrides preserved).
   - `sources.yaml` gained `track: finance` on every entry.
   - `stats.json` gained `by_track: {finance: <picks>}` on historical days.
   - Your existing `notes/`, `threads.json`, and `seen.json` are untouched, and daily picks look identical to before.

## 2. Enable AI & Machine Learning on Your Private Instance (Optional)
Because onboarding (`scrip.onboard`) intentionally refuses non-fresh repositories (S31), add the `ai-ml` track directly by editing `profile.yaml` and `sources.yaml` on `main`:

1. In `profile.yaml`, update `track_mix` (e.g., `70/30` or `50/50`) and add `tracks.ai-ml`:
   ```yaml
   track_mix:
     ai-ml: 0.5
     finance: 0.5
   tracks:
     ai-ml:
       preset: default
       topics:
         - llm-foundations
         - agents-tool-use
         - reinforcement-learning
         - representation-learning
         - generative-models
         - evaluation-benchmarks
         - interpretability-safety
         - ml-systems-efficiency
         - time-series-forecasting
         - probabilistic-ml-statistics
         - applied-ml-engineering
         - optimization-theory
       interests: "LLMs, agents, ML systems, and evaluation"
     finance:
       # keep your existing finance block unchanged
   ```
2. In `sources.yaml`, append the 8 verified AI/ML feed entries from `scrip-core`'s `scrip/presets/ai-ml/default.yaml` (all with `track: ai-ml`, `region: null`, `enabled: true`), or leave `sources.yaml` finance-only if you want arXiv-only AI/ML papers.
3. Run **Actions → Scrip Setup Check → Run workflow** to confirm `config_valid` passes, then trigger a daily run (or wait for tomorrow's scheduled run).
4. Adjust the balance anytime by commenting `/split ai-ml 70` (or any 10% step) on any `scrip` issue.

## 3. Run the Usability Test (3 Participants)
1. Follow `docs/USABILITY.md` in `scrip-web` (silent observation, no hints).
2. Check S18 targets:
   - At least **80%** finish unaided.
   - Median completion time **≤ 12 minutes**.
   - **0** public repos created.
   - **0** secrets exposed.
3. Log every hesitation or error in the stuck-point log and address any blockers before tagging `v1.3.0`.

## 4. Archive `ResearchPaper_Scout` (Read-Only)
1. Confirm you no longer need scheduled runs on `ResearchPaper_Scout` (disable its workflows first if any are still active).
2. On GitHub, open `ResearchPaper_Scout` → **Settings → General → Danger Zone → Archive this repository**.
3. Notes and gaps from Scout are intentionally not migrated into Scrip (T10).

## 5. Decide & Tag `v1.3.0`
Only after your first week of combined picks looks solid and usability targets are met:
1. Bump `scrip/__init__.py` and `pyproject.toml` in `scrip-core` to `1.3.0`, run `ruff check .`, `pytest`, and `privacy_scan.py`, commit, and push an annotated tag:
   ```bash
   git tag -a v1.3.0 -m "v1.3.0"
   git push origin main v1.3.0
   ```
2. Publish a GitHub Release for `v1.3.0` on `scrip-core` (non-draft, non-prerelease) with release notes containing explicit **What's new** and **Action needed** sections (parsed by the Scrip Web update banner).
3. Update `SCRIP_VERSION` in `scrip-template` to `v1.3.0` and push `main`.
