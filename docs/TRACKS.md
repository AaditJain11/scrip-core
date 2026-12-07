# Tracks Design & Adding a New Track

Tracks are **pure data** shipped in `scrip/tracks/*.yaml` (T2, T3). Adding a third track requires zero Python code changes — proven in `tests/test_tracks_m1.py` with a synthetic `climate-tech` track.

## Shipped Tracks
- **`finance` (`scrip/tracks/finance.yaml`):** 13 topics, arXiv `q-fin.*`, `region_enabled: true`, presets `india`, `global`, `blank`.
- **`ai-ml` (`scrip/tracks/ai-ml.yaml`):** 12 topics, arXiv `cs.LG`, `stat.ML`, `cs.AI`, `cs.CL`, `cs.CV`, `cs.NE` (`allowed_arxiv_prefixes: [cs., stat.]`), `region_enabled: false`, presets `default`, `research-only`.

## Rolling Split & Steering
Over a 7-day rolling window (including picks already selected in the current run), each candidate receives:
`track_adj(k) = clamp(T_k - A_k, -0.5, 0.5) * track_bonus` (`track_bonus = 0.50`).
A deficit guard prioritizes skim slots for any track falling more than `track_guard_gap` (`0.15`) behind target when a candidate scores `>= 0.40`. Single-track configs (`weight: 1.0`) have zero steering overhead; inactive tracks (`weight: 0`) fetch nothing.

## How to Add a Third Track
1. Create `scrip/tracks/<track_id>.yaml` with `id`, `display_name`, `domain_label`, `region_enabled`, `topics` (each with keywords), `arxiv_categories`, `allowed_arxiv_prefixes`, `arxiv_default_topic`, `prompt_rules`, `prompt_pack_stances`, `default_blocked_keywords`, and `presets`.
2. Add preset files under `scrip/presets/<track_id>/<preset>.yaml`.
3. Ensure `pyproject.toml` includes the YAML package data and run `pytest` (`validate_track_catalog()` validates cross-file consistency automatically).

## Migration Note (Scout)
The earlier standalone `ResearchPaper_Scout` repository is retired read-only once `v1.3.0` ships (T10). Bare arXiv ID intake and the AI/ML research prompt pack were ported into Scrip's `ai-ml` track; Scout's old notes and gaps are not migrated due to incompatible identifiers and front matter.
