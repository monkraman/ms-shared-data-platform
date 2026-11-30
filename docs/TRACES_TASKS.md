# Traces: tasks to pick up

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

Next migration number: **0016**, `down_revision = "0015_regime_registry"`.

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
  deployed database: `python -m app.seed khc`, then `python -m app.seed regimes`.
- Done when: `GET /api/v1/client/fees` and `GET /api/v1/client/issues` (signed in as the Kraft Heinz org
  admin) return data in Swagger.

---

## Group 2: frontend wiring (Traces repository, not this one)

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

## Group 3: backend (this repository)

### T9. B3a: parameters for the remaining runnable rules
- Where: `backend/app/quality/reference/standard_params.json` (12 rules have parameters today), checkers in
  `backend/app/quality/standard.py` (`CHECKS`).
- What: for each V code of rule type R2, R3, R4, R6, R7, R8, R12 in `app/client/reference/traces.json`
  (`rules.dpValidation`), add `{on, field, check, ...}`. Field names: `dpOfField` in the same file
  (`data_points`) and the field catalogue `backend/app/catalog/reference/`. Add a checker to `CHECKS` only if no
  existing one fits (e.g. `required_if` for R6, `unique` for R5 across records).
- Skip a rule whose field the platform does not store yet; list it in the build plan under B3a.
- Watch for names that differ between the standard and the data (as "Paper/board" vs "Paper and card" did):
  packaging level "transit" vs "Tertiary". Do not change data to fit; ask Raman and note it.
- Done when: `tests/test_standard.py` still passes (it fails on any new finding in the Kraft Heinz data; if a
  new rule finds a real problem, add it to the test's documented differences with the reason) and
  `test_saas.py` passes.

### T10. B3b: gaps (missing values)
- Where: `backend/app/quality/standard.py` (`issues()` returns `gaps: []` today).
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

### T11. B3b: estimates
- What: the estimation rules (`rules.dpEstimation` in `traces.json`, E01–E11) as methods next to the
  platform's `similar_average` and `fixed` (`backend/app/quality/estimates.py`): same component on a sibling SKU
  (same vendor and spec), average of similar parts, material from the part kind, channel → household,
  provisional rating. A gap whose rule can estimate gets `est: {value, rule}` and `basis`.
- Test: the estimates for the Kraft Heinz gaps equal `dpSample.js` (A2 Plastic E05, B2 3 g E01, B4 350 g E02,
  B3 Yellow E08, sales channel Household E11).

### T12. B3c: actions on issues
- Endpoints in `backend/app/api/v1/client.py`, each with `require_permission`:
  `POST /client/issues/{key}/accept` (`estimates.accept`), `/request` (`requests.send`), `/approve` and
  `/dismiss` (`estimates.accept`), `/value` (fix with a value; validate it with the standard first).
- Store decisions per workspace in `gap_states` (tenant RLS; see `backend/app/quality/models.py`); an approved
  correction or accepted estimate writes the value into the record with `source` `correction` or `estimate`
  (`backend/app/catalog/service.py`), audited.
- Done when: after approving H1's correction (48 → 50 g) the fees equal the frontend's (`test_fees.py` then
  needs no corrections applied by hand: remove `_skus()`'s correction step).

### T13. B2 item 7: the platform's EPR screens on the new engine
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

## Later (bigger; plan before starting)

B4 requests, reminders and notifications; B5 token links and vendor and department logins; B6 dataset lock,
RPD and DK files, filings; B7 DoCs and file storage; B8 write-back; B9 passport, document reading, connectors.
Endpoints and order: [TRACES_BUILD_PLAN.md](TRACES_BUILD_PLAN.md), track B. Before production: hosting in a
UK/EU region, single sign-on and MFA, `DEMO_SIGN_IN=false`.
