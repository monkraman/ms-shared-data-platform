# Traces: tasks to pick up

**Order (decided 30 Nov 2026): the whole backend first, every record in real database tables; the Traces
frontend is wired to the API last** (the "Last" group at the end). Do the groups in order; inside a group, in
task order unless a task says otherwise. Each backend task reads the Traces frontend's code (screens, `src/data`,
`src/state`, `src/utils`) to learn exactly what the feature does, then builds it in the backend.

Small, self-contained tasks from [TRACES_BUILD_PLAN.md](TRACES_BUILD_PLAN.md), written so any developer or
agent (Antigravity, Claude, a person) can do one without this conversation. Written 30 Nov 2026 on branch
`traces/client-api` (last commit `8e2588f`).

## Read first (every task)

1. [AGENTS.md](../AGENTS.md): rules for every change. Especially rule 2 (tenant safety), rule 6 (SaaS first:
   nothing shared names a client) and rule 7 (docs move with the code).
2. [TRACES_CLIENT_API.md](TRACES_CLIENT_API.md) and [TRACES_CLIENT_API_STATUS.md](TRACES_CLIENT_API_STATUS.md).
3. One task per branch from `traces/client-api` (or `main` once it is merged), one pull request each.

## How to check your work (every backend task)

```bash
cd backend
.venv/Scripts/python.exe -m ruff check app tests migrations
.venv/Scripts/python.exe -m ruff format --check app tests migrations
.venv/Scripts/python.exe -m pytest -q          # DB tests skip without TEST_DATABASE_URL; CI runs them
cd ../frontend && npm run api:generate         # after any route change; commit openapi.json and schema.ts
```

Never run tests against the Neon database in `backend/.env`. The Traces frontend checkout must be at
`EPR-PPWR-KHC-frontend-main/` (git-ignored) with `npm ci` run in it for the `scripts/make_*.mjs` generators.

Next migration number: **0029**, `down_revision = "0028_horizon_risk"`.

Mark a task done here (✅ and the PR) in the same pull request.

---

## Group 1: ship what is built (do first)

### T1. Open the pull request and get CI green
- Open https://github.com/monkraman/ms-shared-data-platform/compare/main...traces/client-api?expand=1 (4 commits).
- If CI fails, read the failing job. Likely places: DB tests in `backend/tests/test_client_api.py` (they never
  ran locally), Angular templates changed in `frontend/src/app/screens/{team,data-sources,validation,users}`.
- Done when: CI green, PR merged to `main`.

### T2. Seed the deployed database
- After the merge deploys (Render runs migrations 0012–0015), from `backend/` with `DATABASE_URL` pointing at the
  deployed database: `python -m app.seed regimes`, then `python -m app.seed khc` (KHC's obligations point at the regimes seed's obligations, so on a fresh database `khc` fails if run first).
- Done when: `GET /api/v1/client/fees` and `GET /api/v1/client/issues` (signed in as the Kraft Heinz org
  admin) return data in Swagger.

---

## Group 2: issues and one engine (B3, B2 item 7)

### T9. B3a: parameters for the remaining runnable rules ✅ (`traces/t9-standard-params`)
- Where: `backend/app/quality/reference/standard_params.json` (25 rules have parameters now: added V17, V18, V24, V25, V30, V32, V51, V52, V53, V56, V57, V96, V123), checkers in
  `backend/app/quality/standard.py` (`CHECKS`: added `is_number`, `required_if`, `fraction`, and `min_exclusive` on `range`).
- What: for each V code of rule type R2, R3, R4, R6, R7, R8, R12 in `app/client/reference/traces.json`
  (`rules.dpValidation`), add `{on, field, check, ...}`. Field names: `dpOfField` in the same file
  (`data_points`) and the field catalogue `backend/app/catalog/reference/`. Add a checker to `CHECKS` only if no
  existing one fits (e.g. `required_if` for R6, `unique` for R5 across records).
- Skip a rule whose field the platform does not store yet; list it in the build plan under B3a.
- Watch for names that differ between the standard and the data (as "Paper/board" vs "Paper and card" did):
  packaging level "transit" vs "Tertiary" (V12 skipped until confirmed with Raman). Do not change data to fit; ask Raman and note it.
- Done when: `tests/test_standard.py` passes (V18 on B4 "PE", F3 "metallised PP", G3 "PE" documented in `ALSO_FLAGGED`) and
  `test_saas.py` passes.

### T10. B3b: gaps (missing values) ✅ (`traces/t10-gaps`)
- Where: `backend/app/quality/standard.py` (`issues()` computes `gaps` per market from `dpMap` and `standard_params.json`).
- What: for each market, each data point the market needs (`dpMap`) that maps to a field on a record kind,
  a record without a value is a gap: `{sku, rid, field, owner, sys, est, basis}` as in
  `EPR-PPWR-KHC-frontend-main/src/data/dpSample.js` (`req` and `est`). Owner and system from the data point's
  source in `dpMap` (`src`: sales → Snowflake, pack → Trace One, vendor → Vendor, heinz → Company record).
- Seed: `backend/scripts/make_khc_seed.mjs` writes the defects from `dpData[mk].findings`; do the same for
  `dpData[mk].gaps` (remove the value from the record, or leave the field absent). Regenerate:
  `node backend/scripts/make_khc_seed.mjs` and `node backend/scripts/make_expected_fees.mjs` (also write gaps to
  `expected_issues.json`).
- Test: extend `tests/test_standard.py`: the gaps the engine finds equal the frontend's `dpData[mk].gaps`
  (record, field), with any difference documented as for findings. Keep `test_fees.py` passing (a missing
  weight must not silently become 0 in fees: skip the component and count it, as `epr.py` does).

### T11. B3b: estimates ✅ (`traces/t11-estimates`)
- What: the estimation rules (`rules.dpEstimation` in `traces.json`, E01–E11) as methods next to the
  platform's `similar_average` and `fixed` (`backend/app/quality/estimates.py`): same component on a sibling SKU
  (same vendor and spec), average of similar parts, material from the part kind, channel → household,
  provisional rating. A gap whose rule can estimate gets `est: {value, rule}` and `basis`.
- Test: the estimates for the Kraft Heinz gaps equal `dpSample.js` (A2 Plastic E05, B2 3 g E01, B4 350 g E02,
  B3 Yellow E08, sales channel Household E11).

### T12. B3c: actions on issues ✅ (`traces/t12-issue-actions`)
- Endpoints in `backend/app/api/v1/client.py`, each with `require_permission`:
  `POST /client/issues/{key}/accept` (`estimates.accept`), `/request` (`requests.send`), `/approve` and
  `/dismiss` (`estimates.accept`), `/value` (fix with a value; validate it with the standard first).
- Store decisions per workspace in `gap_states` (tenant RLS; see `backend/app/quality/models.py`); an approved
  correction or accepted estimate writes the value into the record with `source` `correction` or `estimate`
  (`backend/app/catalog/service.py`), audited.
- Done when: after approving H1's correction (48 → 50 g) the fees equal the frontend's (`test_fees.py` then
  needs no corrections applied by hand: remove `_skus()`'s correction step).

### T13. B2 item 7: the platform's EPR screens on the new engine ✅ (`traces/t13-epr-on-registry`)
- `backend/app/modules/epr.py` and `GET /modules/epr/{regime}` read `app/modules/reference/regimes.json`. Move
  them onto the registry (`app/modules/registry.py`, `fees.py`) and add SB 54 to `seeds/regimes/regimes.json`.
- Done when: the platform's Compliance screen shows the same fee as `GET /client/fees` for the same workspace,
  and `regimes.json` in `app/modules/reference` is gone.

### T14. Tell the Traces team
- V120 on H1 (48 g vs a 50 g spec sheet) is inside the rule's 20%, but `dpSample.js` flags it.
- V22 on F3 applies to the UK too (the UK needs DP08 and F is sold there); `dpSample.js` lists it for Denmark only.
- Materials: the agreed list is the fee tables' (Paper and card, Fibre-based composite, ...); `dpRules.js` V16
  still says "Paper/board".
- Their fees (`calc()`) use corrected values (H1 50 g) while their Data validation shows the held ones (48 g);
  the backend uses held values until a correction is approved.

---

## Group 3: requests, reminders, notifications (B4)

Read in the frontend: `screens/DpVendorRequests.jsx`, `screens/DpSend.jsx`, `screens/DpGaps.jsx` ("Request
data"), `components/Notifications.jsx`, `data/dpRequests.js` (QUESTIONS, VENDOR_FORMS, CYCLE, REMIND_EVERY),
`state/dpState.js` (`sent`, `responses`, `csent`, `cresp`, `asked`).

### T15. Requests table and endpoints ✅ (`traces/t15-requests`)
- Table `data_requests` (tenant RLS): who it goes to (partner code or department), kind (collection, missing
  data, confirmation), the issues and data points asked, due date, status (sent, answered, withdrawn,
  overdue), sent by, timestamps. Answers in `data_request_answers` (field, value, file id later, answered by).
- `POST /client/requests` (`requests.send`), `GET /client/requests`, `POST /client/requests/{id}/withdraw`.
  `POST /client/issues/{key}/request` (T12) creates one.
- Seed: Kraft Heinz's requests (`dpRequests.js` `vendorRequests`) into the table.
- Done when: the vendor requests screen's list can be built from `GET /client/requests` alone.

### T16. Reminders and notifications ✅ (`traces/t16-notifications`)
- Table `notifications` (tenant RLS: user or role, kind, text, link, read at). `GET /client/notifications`,
  `POST /client/notifications/{id}/read`.
- A daily job (`app/core/jobs.py`) marks overdue requests and adds a reminder every `REMIND_EVERY` days until
  answered. No email yet: notifications only, as the client asked.
- Done when: a test moves the clock and sees the reminders appear.

## Group 4: links and logins (B5)

Read: `screens/DpVendorForm.jsx`, `screens/ClientSources.jsx`, `screens/VendorOnboarding.jsx`,
`screens/vendor/VendorPortalApp.jsx`, `state/vendorPortal.js`, `state/viewAs.js`, `data/dpSources.js`.

### T17. Token links (no sign-in)
- Table `access_links` (tenant, purpose: vendor form, client sources form or vendor onboarding, target, token
  hash, expires, used). Tokens are random, stored hashed, expire, one purpose each.
- `GET /public/forms/{token}` (the form's questions and the values held), `POST /public/forms/{token}`
  (answers; each value checked by the standard; stored as a request answer with `source` vendor).
- Rate-limit and audit every use. Done when: a test opens a link and answers, and an expired link is refused.

### T18. Vendor users
- A membership role `vendor` tied to a partner (`partners.code`); RLS so a vendor sees only its own
  components, requests and documents. Invite (temporary password, as for team members) and register.
- `GET /vendor/home` (open requests, components supplied, SKUs, countries); answering inside the portal.
- Done when: a vendor user of V-FILM cannot read V-BOT's components (test).

### T19. Department users and "View as"
- `department` on the membership (Sales, Master data, Packaging, Finance, Compliance: `DEPTS`, now in the
  workspace's `setup` record); their tasks are the issues routed to their department (`deptOf`).
- "View as" a user type, vendor or department: read only, audited (`audit_events`).

## Group 5: setup, dataset and filings (B6)

Read: `screens/Setup.jsx`, `data/setupDefaults.js`, `screens/ComplianceModule.jsx`, `screens/RiskModule.jsx`,
`components/ObligationsCalendar.jsx`, `data/rpdRules.js`, `data/filingHistory.js`, `seed.js` (obligations).

### T20. Setup into real tables ✅ (`traces/t20-setup-tables`)
- Company profile, legal entities per country (role, registration number, size, reporting year, turnover),
  markets and regimes, team data-owner groups and countries: into the platform's tables (`tenants`,
  `legal_entities`, `memberships`) or new tenant tables, not the `setup` JSON record.
- `GET`/`PUT /client/setup` (`settings.manage`; admin roles only with `admins.manage`). Seed Kraft Heinz from
  `setupDefaults`.

### T21. Obligations and calendar ✅ (`traces/t21-obligations`)
- Table `obligations` per regime (platform: what is filed, to whom, deadline rule) and
  `workspace_obligations` (tenant: due dates for this client, owner, status). Personal reminders in
  `calendar_reminders`.
- `GET /client/obligations`, `GET /client/calendar.ics`. Seed from `seed.js` obligations and `filingHistory.js`.

### T22. Dataset lock and versions ✅ (`traces/t22-dataset-lock`)
- `POST /client/dataset/lock` and `/unlock` (`dataset.approve`): a frozen copy (version number, who, when) of
  the values a filing uses; fees and files are worked out from the locked version.

### T23. UK RPD file ✅ (`traces/t23-uk-rpd`)
- Port `data/rpdRules.js` (Defra's codes, columns, checks) to `app/modules/reports/uk_rpd.py`;
  `GET /client/reports/uk-rpd` (`reports.download`) builds the CSV from the locked dataset and refuses with the
  list of errors when a Defra check fails. Each export is stored (T25) and listed.
- Test: the backend's file equals the frontend's `rpdFile()` for Kraft Heinz (write the expected file with a
  script, as `make_expected_fees.mjs` does). The frontend has `scripts/check-rpd.mjs`.

### T24. Denmark report and filings ✅ (`traces/t24-dk-filings`)
- `GET /client/reports/dk-report`; table `filings` (obligation, period, file, submitted by, receipt, invoice,
  status); `POST /client/filings/{id}/submit` (`filings.submit`). Seed last year's from `filingHistory.js`.

## Group 6: files and Declarations of Conformity (B7)

Read: `screens/DocTools.jsx`, `data/docData.js`, `data/docI18n.jsx`, `utils/docPdf.js`, `utils/docx.js`,
`screens/VendorDocUpload.jsx`, `docs/danish-doc-notes.md`.

### T25. File storage ✅ (`traces/t25-file-storage`)
- S3-compatible storage (MinIO locally, as in `docker-compose.yml`); table `files` (tenant RLS: name, type,
  size, hash, uploaded by, linked record). `POST /client/files`, `GET /client/files/{id}` (signed URL). Size
  and type limits. Evidence library: `GET /client/evidence`.

### T26. DoC build, sign and issue ✅ (`traces/t26-doc-sign`)
- Port `buildDoc` (`docData.js`) next to `app/modules/ppwr_doc.py` and keep one of the two; `GET /client/docs`
  (status per SKU: draft, ready, issued, and what holds each up), `POST /client/docs/{sku}/sign` (`docs.sign`,
  the named signer); the issued PDF is stored (T25) and frozen; `GET /client/docs/{id}/file` (`docs.download`).
- Signature settings per workspace.

### T27. DoC requests and sharing ✅ (`traces/t27-doc-shares`)
- Table `doc_shares` (who asked, sent to, language, file, when); `POST /client/docs/{id}/share`. Email waits for
  an email service decision: record the share, send nothing.

## Group 7: write-back (B8)

Read: `screens/WriteBack.jsx`, `screens/DpValidation.jsx` (WriteBack), `screens/DpConnections.jsx`,
`state/dpSync.js`, `data/writeBack.js`, `docs/feedback-plan-24nov.md` section 1.

### T28. Send-back queue and files ✅ (`traces/t28-writeback`)
- Table `writeback_items` (tenant: record, field, value in the system, value in the platform, why, system,
  status accepted, sent, still old or confirmed). Approved corrections and vendor answers whose home system
  is SAP or Trace One join it.
- `GET /client/writeback`, `POST /client/writeback/{system}/export` (`data.writeback`): SAP material-master
  mass-change CSV (keyed on material number) and a Trace One import file. The next sync marks each item
  confirmed or still old. Snowflake stays read-only (no SQL UPDATE).

## Group 8: insights and the rest (B9)

### T29. Action tracker in full ✅ (`traces/t29-actions`)
- `action_items` gains steps history, assignee, nudges and shelving (`state/DemoContext.jsx` `actionMeta`,
  `screens/ActionTracker.jsx`, `components/ActionFlow.jsx`). Seed `startActions`.

### T30. Saved scenarios and hotspots ✅ (`traces/t30-scenarios-hotspots`)
- Table `scenarios` (tenant: name, owner, changes, growth, uplift, pack cost); `GET`/`POST`/`DELETE
  /client/scenarios` (`scenarios.model`). Port `utils/hotspotRule.js` (75% of the fee, 1.5× intensity) and the
  `utils/feeDrill.js` records onto the `/client/fees` lines: `GET /client/hotspots`, with a parity test.

### T31. Change log ✅ (`traces/t31-change-log`)
- `GET /client/change-log` from `audit_events` in the frontend's shape (`state/activity.js` KINDS), CSV export
  (`reports.download`).

### T32. Horizon and compliance risk from data ✅ (`traces/t32-horizon-risk`)
- The tracked requirements (`records.compliance.horizon`, `LEAD`) into tables with dates; readiness per
  requirement from the issues engine; compliance risk (`screens/RiskModule.jsx` keeps its risks inside the
  screen today) from obligations, filings and issues.

## Last: frontend wiring (Traces repository; only after the backend groups are done)

Do these in the Traces frontend's own repository and follow its `CLAUDE.md`. Steps and "done when" for each are
in [TRACES_BUILD_PLAN.md](TRACES_BUILD_PLAN.md), track A.

### T3. A1: load all data at start-up
### T4. A3b: built-in demo data only in the demo workspace
### T5. A2: save the five stores in the backend (debounced PUT with `version`, 409 and 403 handled)
### T6. A3: user type and powers from `GET /client/access`
### T7. Fees from the backend
- Replace the body of `calc()` (`src/utils/calc.js`) with the result of `GET /client/fees` (default) or
  `POST /client/fees` (with `{overrides, growth, uplift: {uk: ukUplift}}`; `f1` is
  `overrides: {A1: {weight: 25.8}}`). Cache per options. Ratings from `GET /client/ratings` in `prepare()`.
- Done when: Home, SKU library, Compliance and Hotspots show the same fees as before.
### T8. Data validation findings from `GET /client/issues`
- `dpSample.js` `dpData[mk].findings` and `.suggestions` come from the API (gaps still from the file until B3b).

---

## Before production (not tasks for an agent)

Hosting in a UK/EU region, single sign-on and MFA, an email service, `DEMO_SIGN_IN=false`, official Danish rates
and a native review of the Danish DoC text.
