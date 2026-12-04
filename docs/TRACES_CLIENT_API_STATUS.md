# Traces client API: status and next steps

Branch `traces/client-api`. How the API works: [TRACES_CLIENT_API.md](TRACES_CLIENT_API.md).
Last checked: 30 Nov 2026.

## Done

| Piece | Where | Checked |
| --- | --- | --- |
| Routes: one per screen (22), catalogue, reference, records, stores | `app/api/v1/client.py` | Swagger lists every route |
| Catalogue from products and partners | `app/catalog/{client_view,partners}.py`, migration 0012 | `test_client_view.py` |
| Records and stores, saved whole with a version (409 on a stale save), audited | `app/client/`, migration 0013 | `test_client_api.py` (DB tests run in CI) |
| Permissions per area; tenant RLS on `partners` and `client_records` | `app/client/areas.py`, migrations | DB tests |
| Generated data: reference, screen map, KHC catalogue and records | `scripts/make_*.mjs`, `seeds/khc/`, `app/client/reference/` | Regenerated 30 Nov: no change |
| Seed: `python -m app.seed khc` | `app/seed.py` | Runs on Windows too (selector event loop) |
| Typed client | `frontend/src/app/core/api/{openapi.json,schema.ts}` | `npm run api:generate`: updated for `/client/writeback` |
| Powers: `admin` role (migration 0014), twelve powers on endpoints and store saves, `GET /client/access` | `app/core/permissions.py`, `app/client/powers.py` | `test_powers.py`; DB tests in `test_client_api.py` run in CI |
| Fee engine (B2): regime registry (migration 0015), ratings, `/client/fees`, `/client/ratings`, `/client/regimes`, platform `/modules/epr/{regime}` | `app/modules/{fees,registry,epr}.py`, `app/modules/ratings/`, `seeds/regimes/regimes.json` | `test_fees.py`: same numbers as Traces' `calc()` in 6 cases, same 24 ratings, platform EPR matches `/client/fees` |
| Validation standard (B3a + B3b + B3c): `/client/issues`, `/client/issues/{key}/{accept,request,approve,dismiss,value}`, `/client/standard`; seed with source defects & gaps | `app/quality/{standard,estimates}.py`, `app/quality/reference/standard_params.json`, `scripts/make_khc_seed.mjs` | `test_standard.py`, `test_client_api.py`: findings, gaps, estimates and actions |
| Data requests & notifications (B4 T15–T16): `data_requests`, `data_request_answers` (0016), `notifications` (0017), `/client/requests`, `/client/notifications`, `requests.remind` job, `seeds/khc/requests.json` | `app/quality/{requests,notifications}.py`, `app/api/v1/client.py`, `app/seed.py` | `test_requests.py`, `test_client_api.py` (DB tests run in CI) |
| Workspace setup (B6 T20): `legal_entities` & `memberships` columns (0018), `GET`/`PUT /client/setup`, `seeds/khc/setup.json` | `app/client/setup.py`, `app/platform/models.py`, `app/api/v1/client.py`, `app/seed.py` | `test_setup.py`, `test_client_api.py` (DB tests run in CI) |
| Obligations & calendar (B6 T21): `obligations` (platform), `workspace_obligations`, `calendar_reminders` (0019), `/client/obligations`, `/client/calendar.ics`, `/client/reminders` | `app/modules/obligations.py`, `seeds/{regimes,khc}/obligations.json`, `app/api/v1/client.py`, `app/seed.py` | `test_obligations.py`, `test_saas.py`, `test_client_api.py` (DB tests run in CI) |
| File storage (B7 T25): `files` (0020), S3/MinIO SigV4 presigned URLs, `POST`/`GET /client/files`, `GET /client/evidence` | `app/core/storage.py`, `app/core/config.py`, `app/api/v1/client.py` | `test_storage.py`, `test_client_api.py` (DB tests run in CI) |
| Dataset lock, UK RPD, DK report & filings (B6 T22–T24): `dataset_versions` (0021), `filings` (0022), `/client/dataset/{lock,unlock}`, `/client/reports/{uk-rpd,dk-report}`, `/client/filings/{id}/submit`, `seeds/khc/filings.json` | `app/modules/{datasets,filings,reports/{uk_rpd,dk_report}}.py`, `app/api/v1/client.py`, `app/seed.py` | `test_datasets.py`, `test_uk_rpd.py`, `test_filings.py`, `test_client_api.py` (DB tests run in CI) |
| Declarations of Conformity (B7 T26–T27): `docs` (0023), `doc_shares` (0024), `tenants.doc_signatory`, `/client/docs/{sku}/sign`, `/docs/{id}/{file,share}`, `/docs/shares` | `app/modules/{docs,ppwr_doc}.py`, `app/api/v1/client.py` | `test_docs.py`, `test_client_api.py` (DB tests run in CI) |
| Write-back (B8 T28): `writeback_items` (0025), `GET /client/writeback`, `POST /client/writeback/{system}/export` (SAP & Trace One; Snowflake read-only) | `app/ingestion/writeback.py`, `app/api/v1/client.py` | `test_writeback.py`, `test_client_api.py` (DB tests run in CI) |
| Action tracker (B9 T29): `action_items` extended (0026: steps history, assignee, nudges, shelved), `/client/actions` CRUD/step/nudge/shelve, `startActions` seeded | `app/modules/actions.py`, `app/modules/models.py`, `app/api/v1/client.py`, `app/seed.py` | `test_actions.py`, `test_client_api.py` (DB tests run in CI) |
| Scenarios & hotspots (B9 T30): `scenarios` (0027), `GET`/`POST`/`DELETE /client/scenarios`, `GET /client/hotspots` (`hotspotRule.js` + `feeDrill.js` parity) | `app/modules/hotspots.py`, `app/modules/models.py`, `app/api/v1/client.py`, `scripts/make_expected_hotspots.mjs` | `test_hotspots.py`, `test_client_api.py` (DB tests run in CI) |
| Change log (B9 T31): `GET /client/change-log`, `GET /client/change-log/export` (`reports.download`, mapped from `audit_events`) | `app/client/change_log.py`, `app/api/v1/client.py` | `test_change_log.py`, `test_client_api.py` (DB tests run in CI) |
| Horizon & compliance risk (B9 T32): `horizon_lead_classes` (platform), `horizon_requirements` & `compliance_risks` (0028), `GET /client/horizon`, `GET /client/risk`, `seeds/{regimes/horizon_lead,khc/horizon_risk}.json` | `app/modules/horizon_risk.py`, `app/modules/models.py`, `app/api/v1/client.py`, `app/seed.py` | `test_horizon_risk.py`, `test_saas.py`, `test_client_api.py` (DB tests run in CI) |
| SaaS hardening: no client in shared reference, markets only from the workspace | `scripts/make_traces_data.mjs`, `app/api/v1/client.py` | `test_saas.py`: a second client gets only its own fees, issues and name |
| Docs | AGENTS.md, README, build plan, SYSTEM_DESIGN, TRACES_CLIENT_API | |

Local run on 30 Nov: 74 tests passed, 73 DB tests skipped (no local PostgreSQL; CI runs them). Ruff clean. The Angular build and tests could not run here (Node 22.14; Angular needs 22.22.3 or later); TypeScript type-check passed, CI runs the rest.

## What you need to do

1. **Commit and open a PR** from `traces/client-api` to `main`. Wait for CI (it runs the DB tests).
2. **Merge.** Render runs `alembic upgrade head` (migrations 0012 to 0015) before the API starts.
3. **Load Kraft Heinz** once on the deployed database, from `backend/` with `DATABASE_URL` pointing at it:
   `python -m app.seed regimes` (fee rates, FX and platform obligations), then `python -m app.seed khc`. KHC
   needs the `khc-europe` workspace (from `python -m app.seed demo`) and the regimes seed's obligations, so on a
   fresh database run `regimes` first. Both are safe to run again.
4. **Tell the Traces team** the routes are live: Swagger `/docs`, group "Traces client", and send them
   [TRACES_CLIENT_API.md](TRACES_CLIENT_API.md) ("Wiring a screen").
5. Remove the temporary Cloudflare tunnel origin from `backend/app/main.py` when their testing ends.

## Next (not started)

Every feature the client was shown, with its backend status and the build order:
[TRACES_FEATURE_COVERAGE.md](TRACES_FEATURE_COVERAGE.md).

- Compute gaps, flags, recommendations and obligations with the platform's gap, validation and EPR engines
  instead of serving the stored records, so Traces and the platform show the same numbers.
- Token links for the vendor and client forms (`/vendor/form/:token`, `/client/sources/:token`,
  `/vendor/onboard/:token`): today they need a signed-in user.
- Emails, real Snowflake and Trace One connections, reading values from uploaded documents.

## Working in parallel (Antigravity or another agent)

- Keep to separate files: this work lives in `backend/app/client`, `api/v1/client.py`,
  `app/catalog/{client_view,partners}.py`, `seeds/khc/`, `scripts/make_*.mjs`. Shared files that both may
  touch: `app/models.py`, `app/api/router.py`, `app/seed.py`, the docs, and the generated client.
- Migrations: the next one is `0016`, and its `down_revision` must be `0015_regime_registry`. Two branches that
  both add a 0016 must be put in one line before merging.
- After any backend route change, run `npm run api:generate` in `frontend/` and commit both generated files;
  CI fails otherwise.
- `EPR-PPWR-KHC-frontend-main/` is the Traces team's repository, ignored by git. Change it in their repository,
  not here.
- Update this file when a step above is done.
