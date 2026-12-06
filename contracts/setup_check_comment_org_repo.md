### Scrip Setup Check: FAIL

Core version: `v0.4.1`

- [x] **private_repo**: Repository is private.
- [ ] **user_account**: Scrip works with personal accounts only. Create the copy under your own username.
  - Fix: Create a private repo from scrip-template under your own account.
- [x] **gemini_secret**: GEMINI_API_KEY is set.
- [x] **gemini_models**: Both configured models responded (gemini-3.8-flash, gemini-3.5-flash-lite).
- [x] **config_valid**: profile.yaml and sources.yaml are valid (schema_version=1, 7 source(s)).
- [x] **workflow_api**: WORKFLOW_API matches core (1).
- [x] **core_version**: Installed core matches SCRIP_VERSION (v0.4.1).
- [x] **schedule**: Next scheduled run: 2026-12-05 07:00 IST (cron '30 1 * * *')
- [x] **sample_feed**: Sample feed 'aftermarket-report' answered (1 item(s)).
- [x] **labels**: All 14 required labels exist.

<!-- scrip:check {"v":1,"ok":false,"core_version":"v0.4.1","checks":[{"id":"private_repo","ok":true,"detail":"Repository is private.","fix":null},{"id":"user_account","ok":false,"detail":"Scrip works with personal accounts only. Create the copy under your own username.","fix":"Create a private repo from scrip-template under your own account."},{"id":"gemini_secret","ok":true,"detail":"GEMINI_API_KEY is set.","fix":null},{"id":"gemini_models","ok":true,"detail":"Both configured models responded (gemini-3.8-flash, gemini-3.5-flash-lite).","fix":null},{"id":"config_valid","ok":true,"detail":"profile.yaml and sources.yaml are valid (schema_version=1, 7 source(s)).","fix":null},{"id":"workflow_api","ok":true,"detail":"WORKFLOW_API matches core (1).","fix":null},{"id":"core_version","ok":true,"detail":"Installed core matches SCRIP_VERSION (v0.4.1).","fix":null},{"id":"schedule","ok":true,"detail":"Next scheduled run: 2026-12-05 07:00 IST (cron '30 1 * * *')","fix":null},{"id":"sample_feed","ok":true,"detail":"Sample feed 'aftermarket-report' answered (1 item(s)).","fix":null},{"id":"labels","ok":true,"detail":"All 14 required labels exist.","fix":null}]} -->
