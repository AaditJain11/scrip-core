# ASSUMPTIONS.md — Scrip Self-Host (S1, S2, S4)

1. **Section 10 (`setup_check` `sample_feed` with `blank` preset):** When `sources.yaml` has zero enabled feeds (the `blank` preset), `sample_feed` reports `ok: true` with `"No enabled RSS/Atom feeds configured (arXiv research only)."` rather than failing, so blank-preset users can still achieve an all-green Setup Check.
2. **Section 10 (`setup_check` non-blocking warnings):** Overall `result["ok"]` is `true` iff all 6 blocking checks (`private_repo`, `user_account`, `gemini_secret`, `gemini_models`, `config_valid`, `workflow_api`) pass, per the Blocking column in Section 10.
3. **Section 17 (S35 pip caching):** `actions/setup-python@v5` uses `cache: pip` with `cache-dependency-path: SCRIP_VERSION` so pip caches are keyed directly on `SCRIP_VERSION`.
4. **Section 7.1 (`onboard` preset `topic_hints` filtering):** When a user selects a subset of the 13 topics, preset sources have their `topic_hints` filtered to the user's chosen topics so `load_sources(..., allowed_topics=profile.topics)` validates cleanly.
