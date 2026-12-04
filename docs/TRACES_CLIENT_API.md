# Traces client API

The Traces (KHC) client frontend reads every value from files in its `src/data/` and saves its edits in the
browser. This API serves the same data per workspace, in the same shapes, so each screen can switch from its
imports to the API without changing how it uses the data.

Swagger: `/docs` on the API (local and staging), group **Traces client**. Every route needs a signed-in user
whose token carries the workspace (`POST /api/v1/auth/sign-in`, then `switch-tenant` if they have several).

## Routes

| Route | What it returns |
| --- | --- |
| `GET /api/v1/client/screens/<screen>` | Everything one screen reads, in one call (table below) |
| `GET /api/v1/client/catalogue` | SKUs with components, vendors, factories: `seed.js` `skus`, `vendors`, `plants`. Stored as products and partners |
| `GET /api/v1/client/reference`, `/reference/<section>` | Platform-wide reference, the same for every workspace |
| `GET /api/v1/client/records`, `GET`/`PUT /records/<area>` | The workspace's own records |
| `GET`/`PUT /api/v1/client/state/<store>` | What the frontend kept in local storage, now kept per workspace |
| `GET`/`POST /api/v1/client/fees` | Traces' `calc()` worked out by the backend for the workspace's markets; POST takes changes (overrides, growth, uplift) for a scenario, nothing saved |
| `GET /api/v1/client/ratings` | UK RAM 2026 and 2027 and Danish ratings per component with their reasons (what `prepare()` adds) |
| `GET /api/v1/client/regimes` | Regimes, their rates by period with status, FX |
| `GET /api/v1/client/issues` | Findings, gaps (with estimates) and suggested corrections per market, worked out by the validation standard from the stored data (`dpSample.js` `dpData` shape) |
| `POST /api/v1/client/issues/{key}/accept` | Accept an estimated value for a gap (`estimates.accept`); writes with `source: estimate`, resolves `gap_states`, audited |
| `POST /api/v1/client/issues/{key}/request` | Request primary data for an issue (`requests.send`); marks `requested` in `gap_states`, audited |
| `POST /api/v1/client/issues/{key}/approve` | Approve an evidence-backed correction (`estimates.accept`); writes with `source: correction`, resolves `gap_states`, audited |
| `POST /api/v1/client/issues/{key}/dismiss` | Dismiss an issue (`estimates.accept`); marks `dismissed` in `gap_states`, audited |
| `POST /api/v1/client/issues/{key}/value` | Fix an issue with a typed value (`gaps.resolve`); validated by the standard first, writes with `source: manual`, audited |
| `GET /api/v1/client/requests` | List vendor and department data requests (`gaps.read`) |
| `POST /api/v1/client/requests` | Create a vendor or department data request (`requests.send`), audited |
| `POST /api/v1/client/requests/{request_id}/withdraw` | Withdraw a data request (`requests.send`), audited |
| `GET /api/v1/client/notifications` | List reminders and notifications for the signed-in user |
| `POST /api/v1/client/notifications/{notification_id}/read` | Mark a notification as read |
| `GET`/`PUT /api/v1/client/setup` | Workspace setup (company, markets, legal entities, team metadata) from real tables (`settings.manage` to save; admin roles require `admins.manage`) |
| `GET /api/v1/client/obligations` | Workspace obligations (with last year's filing) and personal calendar reminders |
| `GET /api/v1/client/calendar.ics` | iCalendar (`.ics`) feed of workspace obligations and personal reminders |
| `POST /api/v1/client/reminders`, `DELETE /reminders/{id}` | Add or delete a personal calendar reminder |
| `POST /api/v1/client/files` | Upload a file to S3/MinIO (`products.manage`), size/type checked, SHA-256 hashed, audited |
| `GET /api/v1/client/files/{file_id}` | Get file metadata and signed S3/MinIO download URL |
| `GET /api/v1/client/evidence` | List evidence and stored files in the workspace |
| `GET /api/v1/client/dataset`, `POST /dataset/lock`, `/unlock` | Dataset lock status and frozen versions (`dataset.approve`) |
| `GET /api/v1/client/reports`, `GET /reports/uk-rpd`, `GET /reports/dk-report` | List exported reports; generate & download UK RPD or Denmark CSV from locked dataset (`reports.download`) |
| `GET /api/v1/client/filings`, `POST /filings/{id}/submit` | List filings; submit a filing with receipt/invoice (`filings.submit`) |
| `GET /api/v1/client/docs`, `POST /docs/{sku}/sign`, `GET /docs/{id}/file`, `POST /docs/{id}/share`, `GET /docs/shares` | DoC status per SKU; sign & freeze DoC (`docs.sign`); get issued file URL (`docs.download`); record sharing (`docs.sign`) |
| `GET /api/v1/client/writeback`, `POST /writeback/{system}/export` | Write-back queue; export SAP or Trace One mass-change CSV (`data.writeback`; Snowflake read-only) |
| `GET /api/v1/client/standard` | The validation standard: every V code, and the parameters of those the backend runs |
| `GET /api/v1/client/access` | The user's type (Super admin, Admin, Manager, Viewer) and each power by its `access.js` key |

A record or store that was never saved comes back as `{"stored": false, "data": null}`: the screen keeps its
built-in data, as it does for an empty catalogue. Records and stores are saved whole:
`PUT {"data": ..., "version": <the version you read>}`. If someone else saved in between, the answer is 409
with the current `version`; load again and retry. Leave `version` out to save regardless.

**Reference sections:** `fees`, `rpd`, `rules`, `data_points`, `horizon`, `materials`, `vendor_forms`,
`organisation`, `access`, `flows`, `documents`.
**Workspace areas** (permission to save): `workspace` and `setup` (`settings.manage`), `issues`
(`gaps.resolve`), `compliance` and `insights` (`actions.manage`), `supply_chain` and `data_collection`
(`products.manage`).
**Stores** (`products.manage` to save; a viewer reads them and gets 403 on a save): `main`, `data-points`,
`vendor-portal`, `scenarios`, `scenario-assumptions`. Their first names, the browser storage keys
(`khc-demo-state-v3`, `dp-pages-v2`, `khc-vendor-portal-v1`, `kh-scenario-modelling-v7`,
`kh-scenario-assumptions-v1`), still work and reach the same store; the data stays under the first name, so the
rename moved nothing. `/client/screens/<screen>` returns `state` under the new names.

**Powers on saves:** a store save that changes a part belonging to a power the user lacks (the dataset lock,
an issued DoC, a correction written back, saved scenarios, admins on the team, ...) is refused with 403 and
the missing `permissions`. Read `GET /client/access` instead of working the user type out from the role, and
save a store only when the user changed something.

**Shared and per client:** reference sections are the same for every workspace and name no client; where
their text names the client it carries `{company}`, filled in with the workspace's name. A client's examples,
tracked requirements and departments are its records (`data_collection`, `compliance`, `setup`). Markets are the
workspace's countries; a workspace with none set gets no market.

Each section and area keeps the export names of the frontend file it comes from: `reference.fees.YEAR2` is
`fees.js` `YEAR2`, `records.issues.gaps` is `seed.js` `gaps`. Swagger lists the source files for each one.

## What each screen reads

Worked out from the screen's imports, followed through its components, utils and state down to the data files
(`scripts/make_traces_data.mjs`). Screens read a lot in common because they share the app's stores.

| Screen | Route in Traces | Catalogue | Reference | Records | Stores |
| --- | --- | --- | --- | --- | --- |
| `shell` | `(every signed-in page)` | yes | data_points, fees, horizon, materials, organisation, vendor_forms | compliance, data_collection, insights, issues, setup, supply_chain, workspace | data-points, main, vendor-portal |
| `home` | `/home` | yes | data_points, fees, horizon, materials, organisation, vendor_forms | compliance, data_collection, insights, issues, setup, supply_chain, workspace | data-points, main |
| `setup` | `/setup` | yes | access, data_points, fees, flows, horizon, organisation, rules, vendor_forms | compliance, data_collection, insights, issues, setup, workspace | data-points, main |
| `change-log` | `/change-log` | yes |  | issues |  |
| `component-library` | `/data/components` | yes | fees, organisation | insights, issues, setup, workspace | main |
| `data-collection` | `/data` | yes | data_points, fees, organisation, vendor_forms | data_collection, insights, issues, setup, workspace | data-points, main |
| `data-gaps` | `/gaps` | yes | data_points, fees, flows, organisation, rules, vendor_forms | data_collection, insights, issues, setup, workspace | data-points, main |
| `data-validation` | `/validation` | yes | data_points, fees, organisation, rules, vendor_forms | data_collection, insights, issues, setup, workspace | data-points, main |
| `sku-library` | `/sku` | yes | documents, fees, materials, organisation | compliance, data_collection, insights, issues, setup, supply_chain, workspace | main |
| `product-passport` | `/passport` | yes | fees, organisation | compliance, insights, issues, setup, workspace | main |
| `compliance` | `/compliance` | yes | data_points, documents, fees, horizon, organisation, rules, vendor_forms | compliance, data_collection, insights, issues, setup, workspace | data-points, main |
| `hotspots-scenarios` | `/hotspots-scenarios` | yes | fees, materials, organisation | compliance, insights, issues, setup, supply_chain, workspace | main |
| `horizon` | `/horizon` | yes | fees, horizon, organisation | compliance, insights, issues, setup, workspace | main |
| `compliance-risk` | `/risk` | yes | fees, horizon, organisation | compliance, insights, issues, setup, workspace | main |
| `actions` | `/actions` | yes | fees, materials, organisation | compliance, insights, issues, setup, supply_chain, workspace | main |
| `vendor-portal-app` | `/portal` | yes | data_points, fees, organisation, vendor_forms | compliance, data_collection, insights, issues, setup, workspace | data-points, main, vendor-portal |
| `vendor-form` | `/vendor/form/:token` | yes | data_points, vendor_forms | data_collection, workspace | data-points |
| `client-sources-form` | `/client/sources/:token` | yes | data_points, fees, organisation, vendor_forms | data_collection, insights, issues, setup, workspace | data-points, main |
| `vendor-onboarding` | `/vendor/onboard/:token` | yes | data_points, fees, vendor_forms | data_collection, insights, issues, setup, workspace | data-points, main |
| `vendor-portal-demo` | `/vendor/portal` | yes | fees | insights, issues, setup, workspace | main |
| `vendor-document-upload` | `/vendor/upload` | yes | fees | insights, issues, setup, workspace | main |
| `vendor-correction` | `/vendor/correction` | yes | fees | insights, issues, setup, workspace | main |

## Wiring a screen (frontend, later)

1. Add the route to `src/services/api/endpoints.js` and call it with `apiFetch`, as `services/catalogue.js` does.
2. Put what comes back into the data file that owns it, in place, before the screen renders, as
   `loadCatalogue()` in `seed.js` does for SKUs. Every import then sees the workspace's data and the screens
   stay as they are.
3. For a store, load it where the store reads local storage (`state/DemoContext.jsx`, `state/dpState.js`, ...)
   and save it with `PUT /client/state/<store>` where it writes, sending back the `version`.

## Keeping it in step with the frontend

The reference, the Kraft Heinz records and the screen map are generated from the frontend's own files. The
scripts read a checkout of the Traces frontend at `EPR-PPWR-KHC-frontend-main/` in the repository root, with
`npm ci` run in it (git ignores that folder: it is the Traces team's repository):

```bash
node backend/scripts/make_khc_seed.mjs       # catalogue: seeds/khc/catalogue.json
node backend/scripts/make_traces_data.mjs    # reference, screens, seeds/khc/records.json
python -m app.seed khc                       # from backend/, after `python -m app.seed demo` and `python -m app.seed regimes`
```

Run them again when the frontend's data files change. A new data export must go into a section or area in
`make_traces_data.mjs` and `app/client/areas.py` (the test `tests/test_client_api.py` checks they agree).

## Not yet

- Records are served as the frontend shows them. Gaps, flags, recommendations and obligations are not yet
  computed by the platform's gap, validation and EPR engines, and Traces still works out fees and ratings in
  the browser. Moving each one onto the engines comes next, so the same number shows everywhere.
- Vendor and client form links (`/vendor/form/:token`, `/client/sources/:token`, `/vendor/onboard/:token`)
  open without signing in; their routes here still need a signed-in user until token links are served.
- Sending emails, real Snowflake and Trace One connections, reading values from uploaded documents, and
  writing corrections back to source systems.
