### Scrip Setup Check: FAIL

Core version: `v0.4.1`

- [ ] **private_repo**: Your repo is public, so anyone could read your notes.
  - Fix: On GitHub open Settings, then General, then Danger Zone, then Change visibility, and choose Private. Then press Check again.
- [x] **user_account**: Repository belongs to a user account.
- [x] **gemini_secret**: GEMINI_API_KEY is set.
- [x] **gemini_models**: Both configured models responded (gemini-3.8-flash, gemini-3.5-flash-lite).
- [x] **config_valid**: profile.yaml and sources.yaml are valid (schema_version=1, 7 source(s)).
- [x] **workflow_api**: WORKFLOW_API matches core (1).
- [x] **core_version**: Installed core matches SCRIP_VERSION (v0.4.1).
- [x] **schedule**: Next scheduled run: 2026-12-05 07:00 IST (cron '30 1 * * *')
- [x] **sample_feed**: Sample feed 'aftermarket-report' answered (1 item(s)).
- [x] **labels**: All 14 required labels exist.

<!-- scrip:check {"v":1,"ok":false,"core_version":"v0.4.1","checks":[{"id":"private_repo","ok":false,"detail":"Your repo is public, so anyone could read your notes.","fix":"On GitHub open Settings, then General, then Danger Zone, then Change visibility, and choose Private. Then press Check again."},{"id":"user_account","ok":true,"detail":"Repository belongs to a user account.","fix":null},{"id":"gemini_secret","ok":true,"detail":"GEMINI_API_KEY is set.","fix":null},{"id":"gemini_models","ok":true,"detail":"Both configured models responded (gemini-3.8-flash, gemini-3.5-flash-lite).","fix":null},{"id":"config_valid","ok":true,"detail":"profile.yaml and sources.yaml are valid (schema_version=1, 7 source(s)).","fix":null},{"id":"workflow_api","ok":true,"detail":"WORKFLOW_API matches core (1).","fix":null},{"id":"core_version","ok":true,"detail":"Installed core matches SCRIP_VERSION (v0.4.1).","fix":null},{"id":"schedule","ok":true,"detail":"Next scheduled run: 2026-12-05 07:00 IST (cron '30 1 * * *')","fix":null},{"id":"sample_feed","ok":true,"detail":"Sample feed 'aftermarket-report' answered (1 item(s)).","fix":null},{"id":"labels","ok":true,"detail":"All 14 required labels exist.","fix":null}]} -->
