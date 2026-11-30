# Traces: build plan (backend APIs and frontend wiring)

Goal: every number and record the Traces frontend shows comes from the backend, every change is saved there,
and the backend does the work (fees, ratings, gaps, filings, DoCs), so what the client was shown is real.
Status of each feature: [TRACES_FEATURE_COVERAGE.md](TRACES_FEATURE_COVERAGE.md). API reference:
[TRACES_CLIENT_API.md](TRACES_CLIENT_API.md). Written 30 Nov 2026; tick steps off here as they are done.

Two tracks run side by side:

- **Track A, frontend wiring** (Traces repository). Uses APIs that exist today. When A is done, all data comes
  from the backend and every edit is saved there, though some numbers are still worked out in the browser.
- **Track B, backend** (this repository). Moves each calculation and action into the backend, one step at a
  time. After each B step, the frontend swaps one browser calculation for one API call.

Rules for anyone (person or agent) doing a step:

- One step per branch and pull request. CI green before merge.
- Backend: follow [AGENTS.md](../AGENTS.md). New tables get RLS if they hold client data; every endpoint
  uses `require_permission` with the power from `app/core/permissions.py`; run `npm run api:generate` in
  `frontend/` after route changes. Next migration number: see [TRACES_CLIENT_API_STATUS.md](TRACES_CLIENT_API_STATUS.md).
- Frontend: follow the Traces repository's `CLAUDE.md`. Screens do not change; only where data comes from.
- **Prove numbers match.** A step that moves a calculation includes a test that the backend gives the same
  result as the browser did for the Kraft Heinz seed (see B2).

---

## Track A: frontend wiring (APIs that exist today)

Today the frontend calls only `POST /auth/sign-in`, `/auth/refresh`, `/auth/me`, `/auth/sign-out` and
`GET /client/catalogue` (`src/services/catalogue.js`, loaded before the first render by `main.jsx`).
Everything else comes from `src/data/*.js` and local storage.

### A1. Load all data at start-up

In `src/services/`, next to `catalogue.js`, add `bootData()`. After the session is restored (as
`bootCatalogue` does), call in parallel:

| Call | Gives |
| --- | --- |
| `GET /client/catalogue` | SKUs, components, vendors, plants (already wired) |
| `GET /client/reference` | All reference sections: `fees`, `rpd`, `rules`, `data_points`, `horizon`, `materials`, `vendor_forms`, `organisation`, `access`, `flows`, `documents` |
| `GET /client/records` | All workspace records: `workspace`, `setup`, `issues`, `compliance`, `insights`, `supply_chain`, `data_collection` |
| `GET /client/state/<store>` × 5 | `khc-demo-state-v3`, `dp-pages-v2`, `khc-vendor-portal-v1`, `kh-scenario-modelling-v7`, `kh-scenario-assumptions-v1` |
| `GET /client/access` | User type and powers |

Put each part into the data file that owns it **in place, before the app renders**, exactly as `loadCatalogue()`
in `seed.js` does: arrays with `splice(0, length, ...new)`, objects with `Object.assign` (clear first).
Each section and record keeps the export names of its file (`reference.fees.YEAR2` → `fees.js` `YEAR2`;
`records.issues.gaps` → `seed.js` `gaps`). Swagger lists the file behind each.

- Exports that are plain values (`PERIOD`, `DATASET_VERSION`) become `export let` with a setter in their file.
- A record with `stored: false` keeps the built-in data (an empty workspace stays a demo).
- One `hydrate(name, data)` function per data file; `bootData` calls them. No screen changes.

Done when: with a seeded workspace and local storage cleared, every screen shows the same as before, and the
network tab shows these calls at start-up.

### A2. Save the stores in the backend instead of local storage

Where each store reads and writes local storage (`state/DemoContext.jsx`, `state/dpState.js`,
`state/vendorPortal.js`, `scenarios/scenarioApp.js`):

- Read: the value `bootData` loaded (keep the existing `load()` fill-ins for older shapes).
- Write: `PUT /client/state/<store>` with `{ data, version }`, debounced (about 1 s), **only after a change
  the user made** (not on load). Keep the returned `version`.
- 409 (someone else saved): load the store again, re-apply nothing, show a toast "Updated by someone else;
  reloaded". 403 (no power): undo the change in the store and show the message the API returns.
- Keep local storage only as an offline fallback, or drop it.

Done when: a change made in one browser shows in another after reload, and a Manager trying to lock the
dataset gets the 403 message.

### A3. User type and powers from the backend

Replace `accessForRole(role)` (`data/access.js`) with `access_level` from `GET /client/access`, and `can()`
with its `powers`. Keep "View as" as a preview only (it changes what is shown, not what the backend allows).

### A3b. Demo data only in the demo workspace

When a record or store comes back `stored: false`, the frontend keeps its built-in data. That data is Kraft
Heinz's. Keep it only when the workspace is the demo one (`active_tenant.slug` is `khc-europe`, or a flag the
backend adds later); every other workspace starts empty (empty lists, empty catalogue). Otherwise a new client
sees Kraft Heinz's SKUs, vendors and people.

Shared reference text carries `{company}` where it names the client; the API fills it in, so show it as given.

### A4. Public links (vendor form, client sources form, onboarding)

Leave them on built-in data until B5 serves token links.

---

## Track B: backend, in build order

Each step lists the APIs it adds and what the frontend then changes. Endpoints live under `/api/v1/client/`
unless noted.

### B1. Powers and user types ✅ (30 Nov 2026)
`GET /client/access`; twelve powers enforced. Frontend: A3.

### B2. Regime registry, ratings and one fee engine ✅ (30 Nov 2026)

Done: items 1–7 below (`app/modules/{fees,registry,epr}.py`, `app/modules/ratings/`, `api/v1/compliance.py`,
migration 0015, `seeds/regimes/regimes.json` including SB 54, `tests/test_fees.py`: same totals, lines and
ratings as Traces in six cases; `GET /modules/epr/{regime}` matches `GET /client/fees`; `app/modules/reference/regimes.json`
removed). Left: the frontend change below. Rates for the same period live as one rate set per regime (rates by
material and rating in JSON) rather than one row per rate.

What the browser does today: `utils/calc.js` `calc()` (used by 22 screens and components) and
`utils/ratingRules.js` `ratePack()` (UK RAM v1.1 and 2027, Denmark Bilag 14), with rates in `data/fees.js`
and `calc.js` (`YEAR1`, `YEAR2`, `DK_RATE`, `DK_MOD`, `FX`).

Backend work:

1. **Tables** (platform data, no tenant RLS; platform admins edit): `regimes` (id, name, country, module,
   currency, kind, fee channels, unit, rates status and note, source) and `regime_rates` (regime, material,
   rating or none, rate, `valid_from`, `valid_to`, source). FX rates in `fx_rates` (currency, per EUR, date).
   A new country of an existing kind is rows only.
2. **Seed** `python -m app.seed regimes`: UK 2025/26 (`YEAR1`, flat per tonne), UK 2026/27 (`YEAR2`, per
   tonne by RAM rating), Denmark 2026 (`DK_RATE` DKK per kg, modulation Green −20%, Yellow 0, Red +35%,
   status *indicative*), FX of 11 Nov 2026. The platform's existing `regimes.json` (EPR UK, DK, SB 54) moves
   into the same tables.
3. **Ratings** `app/modules/ratings/`: one module per rating scheme, a direct port of `ratingRules.js`
   (`uk_ram` with versions v1.1 and 2027, `dk_bilag14`), returning the rating and its reasons per part, and
   `rate_pack(parts)` as in the frontend. Rating schemes are code (they are rules with logic); which scheme a
   regime uses is data.
4. **Calculators** `app/modules/fees.py`: one per regime `kind`: `weight_rate_by_rating` (UK: tonnes × rate
   for material and rating; household only) and `weight_rate_modulated` (Denmark: kg × rate × (1 +
   modulation)). Input: the catalogue in Traces' shape, options `overrides`, `growth`, `uk_uplift`, `f1`.
   Output: exactly `calc()`'s shape (`lines` with `uk` and `dk` parts, `uk`, `dk`, `bySku`, `totalGBP`), with
   one part per market the workspace has, so a third market adds a part without code.
5. **APIs**
   - `GET /client/fees` → `calc()` for the workspace (options as query or defaults).
   - `POST /client/fees` with `{ overrides, growth, uk_uplift, f1 }` → the same for a scenario (not saved).
   - `GET /client/ratings` → per component: UK 2026, UK 2027, DK rating and reasons (what `prepare()` adds).
   - `GET /client/regimes` → regimes, rates in force and their status, FX.
6. **Parity test.** `scripts/make_traces_data.mjs` also writes `seeds/khc/expected_fees.json`: `calc()` and
   `ratePack()` run by Node on the Traces data files, default and with three scenarios. `tests/test_fees.py`
   checks the backend gives the same to the penny and the same ratings.
7. The platform's `GET /modules/epr/{regime}` and scenario use the same tables and calculators.

Frontend then: `calc()` becomes a call to `GET /client/fees` (cached per options; scenarios use `POST`);
`prepare()` takes ratings from `GET /client/ratings`; rates come from `GET /client/regimes`. Screens unchanged.

### B3. Gaps and validation from the engines

**What Traces does today.** The gaps, findings and suggested corrections on Data gaps and Data validation
(`data/dpSample.js`, and `gaps`/`flags` in `seed.js`) are written by hand as demo scenarios. They are not
worked out from the catalogue, which is clean and complete. The validation standard (`dpRules.js`, 123 V
codes of 14 rule types R1–R14) is shown as text; its `setting` is prose, not something a program can run.
So running an engine on today's data finds nothing, and the screens would go empty.

**Design.**
- **The data as it arrives.** Each stored value keeps its source (already true: `source` on every value).
  The Kraft Heinz seed is changed to hold the values as the source systems give them, defects included: the
  missing values behind each gap (A1 material split, A1 PFAS declaration, C1 heavy metals, ...) and the wrong
  ones behind each finding (D1 recycled 250%, F1 heavy metals 42,000, F3 split adding to 110%, G1 units per
  pack 0, F's UK exports above units placed, ...). Evidence that a correction cites (a vendor spec sheet
  giving 25%) is stored as a second source for the same field, so a correction comes from data too.
- **The standard as data.** Each V code gets machine-readable parameters next to its text: the field it
  checks, and for its rule type the list, range, pattern, condition, parts or comparison. Rule types run by
  code (one checker per type); a rule is data. 97 of the 123 rules can run on stored values (R1–R8, R12).
  R9 (calculated), R10 (dates), R11 (document attached), R13 (applies from a year) and R14 (person confirms)
  need dates, files (B7) and approvals; they stay shown, not run, until then.
- **One rule library.** The platform's gap rules (`gap_rules`) and field-catalogue validation are replaced by
  this standard, scoped by market (`scopeOf`) and by the data points each market needs (`dpMap`).
- **Estimates.** The estimation rules (`dpEstimation`, E01–E11) become methods next to the platform's
  `similar_average` and `fixed`: same component on a sibling SKU, average of similar parts, material from the
  part kind, channel → household, provisional rating.

**Sub-steps** (one PR each):
- **B3a** Standard as data with parameters; one checker per rule type; `GET /client/issues` returns
  `{UK: {findings, gaps, suggestions}, DK: {...}}` in `dpData`'s shape. Test: on the Kraft Heinz data the
  engine finds exactly the findings in `dpSample.js`.
- **B3b done (30 Nov 2026):** Gaps (R1 present, R6 conditional) with their owner and system from `dpMap` (`standard.issues()` computes `gaps` per market, `make_khc_seed.mjs` clears gap fields, `fees.py` skips and counts missing weights — T10); estimation methods E01–E15 (`app/quality/estimates.py`, rules as data in `standard_params.json`, wired into `standard.issues()` — T11); tested in `tests/test_standard.py`.
- **B3c done (30 Nov 2026):** Actions in `app/api/v1/client.py`: `POST /client/issues/{key}/accept` (`estimates.accept`), `/request` (`requests.send`), `/approve` and `/dismiss` (`estimates.accept`), `/value` (`gaps.resolve`, validated by the standard first); decisions stored per workspace in `gap_states` (`tenant_id`, RLS), values written with `source` `estimate`, `correction` or `manual` and audited; `test_fees.py` uses `standard.approve_suggestion`.
- **B3d** The main demo's `gaps`/`flags` (`seed.js`, `issues.js`) and the data points module's findings join
  into one list (the Traces team's planned merge), so Home, SKU library and Data gaps count the same issues.

**Decisions (30 Nov 2026):**
1. Kraft Heinz is seeded with the defects as the source systems give them: `make_khc_seed.mjs` writes the
   frontend's own list of what is wrong (`dpSample.js` findings) into the records and keeps the evidence each
   correction cites (`x_evidence`).
2. Materials use the fee tables' names (Plastic, Glass, Steel, Aluminium, Paper and card, Fibre-based
   composite, Wood, Other); V16 checks against them.

**B3a done (30 Nov 2026):** `app/quality/standard.py`, parameters in `app/quality/reference/standard_params.json`
(25 rules: V05, V06, V13, V14, V16, V17, V18, V22, V24, V25, V30, V31, V32, V33, V51, V52, V53, V56, V57, V58,
V96, V120, V121, V123, V126; checkers include `is_number`, `required_if`, `fraction`, `min_exclusive`),
`GET /client/issues`, `GET /client/standard`. `tests/test_standard.py`: the engine finds the frontend's findings
and suggestions from the data, with documented differences: V16 on G2 (agreed name), V120 on H1 (4% is inside
the rule's 20%; tell the Traces team), V22 on F3 also in the UK (the UK needs the split too), and V18 on B4/G3
(`PE`) and F3 (`metallised PP`, not in the polymer list). Skipped rules (fields not stored yet or deferred):
V12 (`Tertiary` vs `transit`, ask Raman), V19/V20 (text-split parsing), V26/V27 (`colour`), V29 (`additives`),
V35 (`recycled_content_cert`), V38 (`reusable_or_single_use`), V39 (`food_contact`), V45 (`soc_declaration_ref`),
V47–V49 (`empty_space_ratio`), V54/V55 (`uk_nation`), V59–V66, V74–V86, V91/V94/V100, V103–V119, V122, V124,
V125, V128. A value that fails V58 (exports above units placed) is not used in fees until corrected.

**Original outline:**
- Traces' estimation rules (E1–E9) and validation standard (`dpRules.js`, V01–V119) into the rule library,
  with regime, country and dates.
- `GET /client/issues` → gaps and findings computed (replaces `records.issues` and `dpSample.js` findings).
- `POST /client/issues/{id}/accept` (estimate, `estimates.accept`), `/request` (`requests.send`),
  `/approve`, `/dismiss` (`estimates.accept`), `/value` (fix with a value).
- Frontend then: Data gaps, Data validation, SKU record and Home read `GET /client/issues`; buttons call the
  actions instead of changing the store.

### B4. Requests, reminders and notifications
- Tables `requests` (to a vendor or department, data points asked, due date, status) and `notifications`.
- `POST /client/requests`, `GET /client/requests`, `POST /client/requests/{id}/withdraw`; a daily job sends
  reminders every 7 days until answered; `GET /client/notifications`, `POST /client/notifications/{id}/read`.
- Frontend then: Vendor requests, Data gaps "Request data", the bell.

### B5. Token links and vendor and department logins
- `GET /public/forms/{token}`, `POST /public/forms/{token}` (answers, files), no sign-in; tokens expire.
- Vendor user type tied to a partner, invite and register, RLS so a vendor sees only its components;
  department on the membership; "View as" read-only and audited.
- Frontend then: vendor form, client sources form, onboarding, vendor portal.

### B6. Dataset lock, filings and reports
- `POST /client/dataset/lock` and `/unlock` (`dataset.approve`): freezes a version of the data.
- `GET /client/reports/uk-rpd` (Defra file, port of `rpdRules.js`, with its checks) and `/dk-report`
  (`reports.download`); each export stored.
- Tables `obligations` (per regime: what, when, to whom) and `filings`; `GET /client/obligations`,
  `POST /client/filings/{id}/submit` (`filings.submit`).
- Frontend then: Compliance, Compliance risk, Calendar.

### B7. Declarations of Conformity and files
- File storage (S3-compatible) with `POST /client/files`, `GET /client/files/{id}`.
- `GET /client/docs`, `POST /client/docs/{sku}/sign` (`docs.sign`, the signer per DoC), the issued PDF kept;
  `GET /client/docs/{id}/file` (`docs.download`); `POST /client/docs/{id}/share` (email, log).
- Frontend then: DoC tools, library, requests and sharing, evidence.

### B8. Write-back
- `GET /client/writeback` (per system: product, field, value in the system, value in the platform, why,
  status), `POST /client/writeback/{system}/export` (the system's upload file), status "still old" after the
  next sync.
- Frontend then: Data validation write-back, Data sources.

### B9. Later
Product passport publish, reading values from uploaded documents, real Snowflake and Trace One connectors,
change log endpoint (`GET /client/change-log` from `audit_events`), currencies from `fx_rates`.
