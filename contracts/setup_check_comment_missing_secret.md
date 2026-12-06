### Scrip Setup Check: FAIL

Core version: `v0.4.1`

- [x] **private_repo**: Repository is private.
- [x] **user_account**: Repository belongs to a user account.
- [ ] **gemini_secret**: The secret `GEMINI_API_KEY` isn't set. Add it, then check again.
  - Fix: Open Settings -> Secrets and variables -> Actions and add GEMINI_API_KEY.
- [ ] **gemini_models**: Skipped model check because GEMINI_API_KEY is missing.
  - Fix: Add the GEMINI_API_KEY repository secret, then check again.
- [x] **config_valid**: profile.yaml and sources.yaml are valid (schema_version=1, 7 source(s)).
- [x] **workflow_api**: WORKFLOW_API matches core (1).
- [x] **core_version**: Installed core matches SCRIP_VERSION (v0.4.1).
- [x] **schedule**: Next scheduled run: 2026-12-05 07:00 IST (cron '30 1 * * *')
- [x] **sample_feed**: Sample feed 'aftermarket-report' answered (1 item(s)).
- [x] **labels**: All 15 required labels exist.

<!-- scrip:check {"v":1,"ok":false,"core_version":"v0.4.1","checks":[{"id":"private_repo","ok":true,"detail":"Repository is private.","fix":null},{"id":"user_account","ok":true,"detail":"Repository belongs to a user account.","fix":null},{"id":"gemini_secret","ok":false,"detail":"The secret `GEMINI_API_KEY` isn't set. Add it, then check again.","fix":"Open Settings -> Secrets and variables -> Actions and add GEMINI_API_KEY."},{"id":"gemini_models","ok":false,"detail":"Skipped model check because GEMINI_API_KEY is missing.","fix":"Add the GEMINI_API_KEY repository secret, then check again."},{"id":"config_valid","ok":true,"detail":"profile.yaml and sources.yaml are valid (schema_version=1, 7 source(s)).","fix":null},{"id":"workflow_api","ok":true,"detail":"WORKFLOW_API matches core (1).","fix":null},{"id":"core_version","ok":true,"detail":"Installed core matches SCRIP_VERSION (v0.4.1).","fix":null},{"id":"schedule","ok":true,"detail":"Next scheduled run: 2026-12-05 07:00 IST (cron '30 1 * * *')","fix":null},{"id":"sample_feed","ok":true,"detail":"Sample feed 'aftermarket-report' answered (1 item(s)).","fix":null},{"id":"labels","ok":true,"detail":"All 15 required labels exist.","fix":null}]} -->
