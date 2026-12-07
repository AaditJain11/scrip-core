# Configuration Reference (Schema 2)

`profile.yaml` and `sources.yaml` are machine-managed (no comments; S6). Unknown keys are rejected at every level.

## `profile.yaml` Top-Level Keys

| Key | Type | Required | Allowed / Default | Description |
| --- | --- | --- | --- | --- |
| `schema_version` | int | yes | `2` (migrations upgrade `0`/`1` -> `2`) | Config schema version |
| `owner_github_username` | string | yes | `"AUTO"` or GitHub login | Owner allowed to issue commands |
| `timezone` | string | yes | Valid IANA timezone (fallback `UTC`) | Local timezone for dates & schedules |
| `level` | string | yes | `learning the basics`, `curious generalist`, `experienced` | Reader level injected into prompts |
| `track_mix` | map | yes | Catalog track IDs -> weights summing to `1.0` | Target share per track (`0` = inactive) |
| `tracks` | map | yes | One entry per active track in `track_mix` | Per-track user choices |
| `daily` | map | yes | `deep_count`, `skim_count`, `deep_expiry_days`, `skim_expiry_days` | Daily pick counts & expiry windows |
| `lanes` | map | yes | `fresh`, `thread`, `archive`, `research` (sum `1.0`) | Lane allocation weights |
| `llm` | map | yes | `provider` (`gemini`), `model`, `lite_model`, `temperature`, `daily_call_budget` | Gemini model config |
| `allow_paywalled` | bool | no | Default `false` | Whether paywalled sources are eligible |
| `max_excerpt_chars` | int | no | `100..1000` (default `300`) | Max stored excerpt length |
| `blocked_domains` | list[str] | no | Default `[]` | Domains excluded from picks |
| `blocked_keywords` | list[str] | no | Default `[]` | Global generic blocked keywords |
| `limits` | map | no | Optional tuning overrides (see below) | Window, steering, and cap limits |

### Per-Track Keys (`tracks.<track_id>`)
- `topics` (list[str], required): Selected topic IDs from that track's catalog (min 3 in onboarding).
- `interests` (string, required): Short reader focus text (max 200 chars in onboarding).
- `preset` (string, required): Preset name from the track's catalog (`default`, `research-only`, `india`, `global`, `blank`, or `custom`).
- `region_mix` (map, finance only): `{india: <float>, global: <float>}` summing to `1.0`; forbidden on tracks with `region_enabled: false`.
- `overrides` (map, optional):
  - `topic_keywords`: Custom keyword map overriding catalog defaults.
  - `blocked_keywords`: Track-specific blocked keyword overrides.
  - `arxiv_categories`: Track-specific arXiv category overrides (must match track's `allowed_arxiv_prefixes`).

### Optional `limits` Keys
`fresh_window_days` (7), `fresh_window_relaxed_days` (14), `min_fresh_before_relax` (10), `prefilter_size` (40), `min_global_in_prefilter` (8), `min_per_track_in_prefilter` (8), `track_window_days` (7), `track_bonus` (0.50), `track_guard_gap` (0.15), `track_guard_min_score` (0.40), `region_window_days` (7), `topic_window_days` (30), `fetch_timeout_seconds` (15).

## `sources.yaml` Entry Keys
Each entry in `sources.yaml` requires:
- `id` (slug), `name` (display name), `homepage` (`https://` URL), `feed_url` (`https://` URL or `null` when disabled), `track` (catalog track ID), `region` (`india` or `global` when `region_enabled: true`; `null` otherwise), `tier` (`core`, `trusted`, `experimental`), `default_kind` (`explainer`, `analysis`, `research`, `story`, `news`), `kind_mode` (`auto` or `fixed`), `access` (`free` or `paywalled`), `topic_hints` (list of topic IDs), `archive` (`{enabled, type, url}`), `enabled` (`true` or `false`).

## Minimal Schema 2 Example
```yaml
schema_version: 2
owner_github_username: AUTO
timezone: UTC
level: curious generalist
track_mix: {ai-ml: 0.7, finance: 0.3}
tracks:
  ai-ml:
    topics: [llm-foundations, agents-tool-use, ml-systems-efficiency]
    interests: "LLMs, agents, and ML systems"
    preset: default
  finance:
    topics: [macro-economy, central-banking-rates, equity-markets]
    interests: "Macro and equity markets"
    preset: india
    region_mix: {india: 0.8, global: 0.2}
daily: {deep_count: 1, skim_count: 2, deep_expiry_days: 2, skim_expiry_days: 1}
lanes: {fresh: 0.35, thread: 0.30, archive: 0.20, research: 0.15}
llm: {provider: gemini, model: gemini-3.8-flash, lite_model: gemini-3.5-flash-lite, temperature: 0.2, daily_call_budget: 25}
```
