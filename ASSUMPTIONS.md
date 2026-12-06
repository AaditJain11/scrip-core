# ASSUMPTIONS.md — Scrip Self-Host (S1, S2, S4)

1. **Section 10 (`setup_check` `sample_feed` with `blank` preset):** When `sources.yaml` has zero enabled feeds (the `blank` preset), `sample_feed` reports `ok: true` with `"No enabled RSS/Atom feeds configured (arXiv research only)."` rather than failing, so blank-preset users can still achieve an all-green Setup Check.
2. **Section 10 (`setup_check` non-blocking warnings):** Overall `result["ok"]` is `true` iff all 6 blocking checks (`private_repo`, `user_account`, `gemini_secret`, `gemini_models`, `config_valid`, `workflow_api`) pass, per the Blocking column in Section 10.
3. **Section 17 (S35 pip caching):** `actions/setup-python@v5` uses `cache: pip` with `cache-dependency-path: SCRIP_VERSION` so pip caches are keyed directly on `SCRIP_VERSION`.
4. **Section 7.1 (`onboard` preset `topic_hints` filtering):** When a user selects a subset of the 13 topics, preset sources have their `topic_hints` filtered to the user's chosen topics so `load_sources(..., allowed_topics=profile.topics)` validates cleanly.

## Tracks M1 (v1.1.0)
- **Section 3.1:** In schema 2 `profile.yaml`, top-level `allow_paywalled`, `max_excerpt_chars`, `blocked_domains`, and `blocked_keywords` default to `False`, `600`, `[]`, and `[]` respectively when omitted (matching the compact example in section 3.1), and are strictly validated when present.
- **Section 3.2:** `load_sources` enforces required `track` when `require_track=True` (used by all schema-2 runtime paths) while defaulting missing `track` to `finance` when `require_track=False` so all legacy v1 fixture tests remain unchanged.
- **Section 5 / T12:** `scrip:meta` keeps its exact 17 keys for backward compatibility; track identity is carried via the `track:<id>` label and `**Track:**` header line.
