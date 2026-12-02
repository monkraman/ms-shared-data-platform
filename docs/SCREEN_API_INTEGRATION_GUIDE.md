# Screen-by-Screen API Integration Guide

This guide maps **every screen** in the Compliance Hub / Traces frontend to its backend API endpoints, required permissions, returned data, and current build status (**Built** vs **Remaining**).

Share this with the **frontend team** for wiring screens and with the **backend team** to track what remains.

---

## 1. How Frontend Integration Works (Global Rules)

- **Base URL:** Call `/api/v1/...` on the same origin (proxied to `https://ms-shared-data-platform.onrender.com/api/v1/...` via `vercel.json`) so httpOnly refresh cookies (`ch_refresh`) work first-party.
- **Authentication header:** Send `Authorization: Bearer <access_token>` on every request after sign-in.
  - Access token lifetime: `60` minutes (`ACCESS_TOKEN_MINUTES`), stored in `sessionStorage` only (never `localStorage`).
  - On `401 Unauthorized`: call `POST /api/v1/auth/refresh` once (uses the httpOnly cookie) and retry; if refresh fails, redirect to sign-in.
- **Workspace / Tenant safety:** Never send a workspace ID in a header or body. The backend reads the active workspace solely from the signed JWT (`POST /api/v1/auth/switch-tenant` issues a new token).
- **Powers & UI visibility:** Read `GET /api/v1/client/access` on startup. Hide/disable actions where `powers[key]` is `false`, and handle `403 Forbidden` cleanly.
- **Optimistic locking (`409`):** For `PUT /api/v1/client/records/{area}` and `PUT /api/v1/client/state/{store}`, send back the `version` you read; a `409` means another user saved newer data.
- **Swagger UI:** `/docs` (with top-right **Authorize** button — paste `access_token` once).

---

## 2. Screen-by-Screen API Mapping

### Screen 1: Sign-in, Session & App Shell
| Item | Details |
| --- | --- |
| **Routes** | `/signin`, `(every signed-in page)` |
| **Status** | ✅ **Built** |
| **APIs** | • `POST /api/v1/auth/sign-in` (`{email, password}`) → `{access_token, token_type, expires_in, user, tenant, memberships}`<br>• `POST /api/v1/auth/refresh` → new `access_token`<br>• `POST /api/v1/auth/switch-tenant` (`{tenant_id}`) → new token for chosen workspace<br>• `POST /api/v1/auth/sign-out` → clears refresh cookie<br>• `GET /api/v1/auth/me` → current user, active workspace, roles, permissions<br>• `GET /api/v1/client/access` → `{access_level, powers, permissions}`<br>• `GET /api/v1/client/notifications` → workspace notifications & action nudges<br>• `POST /api/v1/client/notifications/{id}/read` → mark read<br>• `GET /api/v1/client/screens/{screen}` → one-call bootstrap bundle (`catalogue`, `reference`, `records`, `state`) |

---

### Screen 2: Home (`/home` / `/app/home`)
| Item | Details |
| --- | --- |
| **Routes** | `/home`, `/app/home` |
| **Status** | ✅ **Built** |
| **APIs** | • `GET /api/v1/home` *(Compliance Hub summary: EPR fees by RAM rating, PPWR declarations ready, data health, top hotspots, waiting counts)*<br>• **Or Traces screen calls:**<br>  - `GET /api/v1/client/fees` (`compliance.read`) → UK/DK fees & `totalGBP`<br>  - `GET /api/v1/client/issues` (`gaps.read`) → open gaps & validation findings<br>  - `GET /api/v1/client/obligations` (`compliance.read`) → upcoming deadlines<br>  - `GET /api/v1/client/actions` (`compliance.read`) → action tracker items & savings |

---

### Screen 3: Setup, Team & Data Connections (`/setup` / `/app/setup`)
| Item | Details |
| --- | --- |
| **Routes** | `/setup`, `/app/setup` |
| **Status** | ✅ **Built** *(Note: real live ERP/Snowflake/Trace One connectors & email invites are remaining; simulated sync works)* |
| **APIs** | • `GET /api/v1/client/setup` (`workspace.read`) → `{company, legal_entities, markets, regimes, team, sources}`<br>• `PUT /api/v1/client/setup` (`settings.manage`; changing admin roles requires `admins.manage`) → updates company, legal entities, markets, regimes, team<br>• `GET /api/v1/client/catalogue` (`products.read`) → vendors & factories<br>• `GET /api/v1/data-sources` / `POST /api/v1/data-sources/{system}/sync` *(simulated ERP/PLM sync)*<br>• `GET /api/v1/users` / `POST /api/v1/users` *(team management)* |

---

### Screen 4: Data Collection, Explorer & Component Library (`/data`, `/data/components`)
| Item | Details |
| --- | --- |
| **Routes** | `/data`, `/data/components`, `/app/data` |
| **Status** | ✅ **Built** |
| **APIs** | • `GET /api/v1/client/catalogue` (`products.read`) → `{skus, components, vendors, factories, markets}`<br>• `GET /api/v1/reference/fields` (signed-in) → active field catalogue `{key: {label, dp, level, type, allowed}}` (served from DB cache)<br>• `GET /api/v1/reference/{section}` (`workspace.read`) → `data_points`, `fees`, `materials`, `organisation`, `vendor_forms`<br>• `GET /api/v1/data-overview` (`data.read`) → coverage % by source & data point<br>• `POST /api/v1/imports` / `PUT /api/v1/imports/{id}/mapping` / `POST /api/v1/imports/{id}/approve` *(CSV upload pipeline)* |

---

### Screen 5: Data Gaps & Vendor Requests (`/gaps` / `/app/gaps`)
| Item | Details |
| --- | --- |
| **Routes** | `/gaps`, `/app/gaps` |
| **Status** | ✅ **Built** *(Note: public unauthenticated token links `/vendor/form/:token` are remaining — see Section 3)* |
| **APIs** | • `GET /api/v1/client/issues` (`gaps.read`) → `{UK: {gaps, flags, findings, suggestions}, DK: {...}}`<br>• `POST /api/v1/client/issues/{key}/estimate` (`estimates.accept`) → apply proposed estimate<br>• `POST /api/v1/client/issues/{key}/request` (`requests.send`) → raise a data request for a gap/issue<br>• `POST /api/v1/client/issues/{key}/value` (`gaps.resolve`) → manually enter value (validated against standard)<br>• `GET /api/v1/client/requests` (`gaps.read`) → list vendor/internal data requests & answers<br>• `POST /api/v1/client/requests` (`requests.send`) → send new request (`{rid, recipient, due, ...}`)<br>• `POST /api/v1/client/requests/{id}/withdraw` (`requests.send`) → withdraw request |

---

### Screen 6: Data Validation, Write-back & Dataset Lock (`/validation`, `/validation/lock`)
| Item | Details |
| --- | --- |
| **Routes** | `/validation`, `/validation/lock`, `/app/validation` |
| **Status** | ✅ **Built** *(Note: live SQL write-back to Snowflake/SAP is intentionally CSV export for SAP/Trace One; Snowflake stays read-only)* |
| **APIs** | • `GET /api/v1/client/issues` (`gaps.read`) → validation findings & suggested corrections<br>• `POST /api/v1/client/issues/{key}/approve` (`estimates.accept`) → accept correction & queue write-back<br>• `POST /api/v1/client/issues/{key}/dismiss` (`estimates.accept`) → dismiss finding<br>• `GET /api/v1/client/writeback` (`gaps.read`) → write-back queue items (`sap`, `trace_one`, `snowflake`)<br>• `POST /api/v1/client/writeback/{system}/export` (`data.writeback`) → generates mass-change CSV for `sap` or `trace_one` (returns `422` for `snowflake`)<br>• `GET /api/v1/client/dataset` (`workspace.read`) → latest dataset lock version & status<br>• `POST /api/v1/client/dataset/lock` (`dataset.approve`) → freeze dataset version<br>• `POST /api/v1/client/dataset/unlock` (`dataset.approve`) → unlock dataset |

---

### Screen 7: SKU Library & Product Passport (`/sku`, `/passport`)
| Item | Details |
| --- | --- |
| **Routes** | `/sku`, `/passport`, `/app/products` |
| **Status** | ✅ **Built** |
| **APIs** | • `GET /api/v1/client/catalogue` (`products.read`) → SKUs, components, sales, partners<br>• `GET /api/v1/client/ratings` (`compliance.read`) → UK RAM v1.1, RAM 2027, DK Bilag 14 ratings + rule reasons<br>• `GET /api/v1/client/fees` (`compliance.read`) → per-SKU & per-component fees<br>• `GET /api/v1/client/evidence` (`workspace.read`) → uploaded certificates/evidence<br>• `POST /api/v1/client/files` (`products.manage`) → upload file (base64 JSON ≤ 10 MB, stored in S3/MinIO)<br>• `GET /api/v1/client/files/{file_id}` (`workspace.read`) → metadata + signed download URL<br>• `GET /api/v1/products/{sku}` / `PATCH /api/v1/products/{sku}` / `PATCH /api/v1/products/{sku}/components/{code}` *(direct field edits & audit history)* |

---

### Screen 8: Compliance, Reports, Filings & DoCs (`/compliance`, `/compliance/uk`, `/compliance/dk`, `/compliance/ppwr`, `/compliance/doc`)
| Item | Details |
| --- | --- |
| **Routes** | `/compliance`, `/compliance/uk`, `/compliance/dk`, `/compliance/ppwr`, `/compliance/doc`, `/app/compliance` |
| **Status** | ✅ **Built** *(Note: Denmark & SB 54 fee tables use placeholder rates until official rates are loaded; email sending for DoC share is recorded without SMTP)* |
| **APIs** | • `GET /api/v1/client/fees` (`compliance.read`) → EPR fees per market & SKU<br>• `GET /api/v1/client/ratings` (`compliance.read`) → RAM & Bilag 14 ratings<br>• `GET /api/v1/client/reports` (`reports.download`) → list exported reports<br>• `GET /api/v1/client/reports/uk-rpd` (`reports.download`) → Defra UK RPD CSV from locked dataset (`422` if Defra checks fail)<br>• `GET /api/v1/client/reports/dk-report` (`reports.download`) → Denmark PRO report<br>• `GET /api/v1/client/obligations` (`compliance.read`) → workspace deadlines & status<br>• `GET /api/v1/client/calendar.ics` (`compliance.read`) → iCalendar export<br>• `POST /api/v1/client/reminders` / `DELETE /api/v1/client/reminders/{id}` (`workspace.read`) → personal reminders<br>• `GET /api/v1/client/filings` (`compliance.read`) → filings list & history<br>• `POST /api/v1/client/filings/{id}/submit` (`filings.submit`) → submit filing with receipt/invoice<br>• `GET /api/v1/client/docs` (`compliance.read`) → PPWR DoC status per SKU<br>• `POST /api/v1/client/docs/{sku}/sign` (`docs.sign`) → sign & freeze DoC in `files`<br>• `GET /api/v1/client/docs/{doc_id}/file` (`docs.download`) → frozen DoC + signed URL<br>• `POST /api/v1/client/docs/{doc_id}/share` (`docs.sign`) & `GET /api/v1/client/docs/shares` (`compliance.read`) |

---

### Screen 9: Hotspots & Scenarios (`/hotspots-scenarios`, `/app/insights`, `/app/scenarios`)
| Item | Details |
| --- | --- |
| **Routes** | `/hotspots-scenarios`, `/app/insights`, `/app/scenarios` |
| **Status** | ✅ **Built** |
| **APIs** | • `GET /api/v1/client/hotspots` (`compliance.read`) → hotspots per market (`uk`, `dk`, `both`) using 75% cumulative / 1.5× intensity rule + 48 fee-drill records<br>• `POST /api/v1/client/fees` (`compliance.read`) → live what-if calculation (`{overrides, growth, uplift, on}`, not saved)<br>• `GET /api/v1/client/scenarios` (`compliance.read`) → list saved scenarios<br>• `POST /api/v1/client/scenarios` (`scenarios.model`) → save scenario (`{name, owner, changes, growth, uplift, pack_cost}`)<br>• `DELETE /api/v1/client/scenarios/{scenario_id}` (`scenarios.model`) → delete saved scenario |

---

### Screen 10: Action Tracker (`/actions`, `/app/actions`)
| Item | Details |
| --- | --- |
| **Routes** | `/actions`, `/app/actions` |
| **Status** | ✅ **Built** |
| **APIs** | • `GET /api/v1/client/actions` (`compliance.read`) → actions with `status`, `assignee_id`, `due`, `assigned`, `history`, `nudges`, `shelved`<br>• `POST /api/v1/client/actions` (`actions.manage`) → create action<br>• `PATCH /api/v1/client/actions/{action_id}` (`actions.manage`) → update `owner`, `assignee_id`, `due`<br>• `POST /api/v1/client/actions/{action_id}/step` (`actions.manage`) → move step (`Proposed` → `Accepted` → `In trial` → `Verified`)<br>• `POST /api/v1/client/actions/{action_id}/nudge` (`actions.manage`) → send nudge (`{to}`)<br>• `POST /api/v1/client/actions/{action_id}/shelve` (`actions.manage`) → shelve/unshelve (`{shelved: true|false}`) |

---

### Screen 11: Horizon Scanning & Compliance Risk (`/horizon`, `/risk`, `/app/horizon`)
| Item | Details |
| --- | --- |
| **Routes** | `/horizon`, `/risk`, `/app/horizon` |
| **Status** | ✅ **Built** |
| **APIs** | • `GET /api/v1/client/horizon` (`compliance.read`) → tracked requirements, lead-time classes (`LEAD`), step start-by dates, phase (`now`/`collecting`/`upcoming`), and readiness % computed from open issues<br>• `GET /api/v1/client/risk` (`compliance.read`) → compliance risk grouped into `now`, `next`, `done` from workspace obligations, filings, open issues, and risks |

---

### Screen 12: Change Log (`/change-log`)
| Item | Details |
| --- | --- |
| **Routes** | `/change-log` |
| **Status** | ✅ **Built** |
| **APIs** | • `GET /api/v1/client/change-log` (`workspace.read`, optional `?kind=&q=&limit=`) → workspace audit trail mapped to `KINDS` + field diffs<br>• `GET /api/v1/client/change-log/export` (`reports.download`) → CSV export |

---

### Screen 13: Platform Admin (Monk Spaces Internal)
| Item | Details |
| --- | --- |
| **Routes** | `/app/admin/*` |
| **Status** | ✅ **Built** for Workspaces, Users, Data Points, Fields, Gap Rules, Validation Rules · ⏳ **Remaining** for P0-4..P0-7 masters |
| **APIs** | • **Workspaces:** `GET`/`POST`/`PATCH /api/v1/admin/tenants` (`platform.tenants.*`)<br>• **Users:** `GET`/`POST`/`PATCH /api/v1/admin/users` (`platform.users.manage`)<br>• **Data points:** `GET /api/v1/admin/data-points` (`platform.datapoints.read`), `POST`/`PATCH /api/v1/admin/data-points` (`platform.datapoints.manage`)<br>• **Field catalogue:** `GET /api/v1/admin/fields` (`platform.datapoints.read`, `?dp=&level=&active=`), `POST`/`PATCH /api/v1/admin/fields` (`platform.datapoints.manage`)<br>• **Gap rules:** `GET`/`POST`/`PATCH /api/v1/admin/gap-rules` (`platform.rules.manage`)<br>• **Validation rules:** `GET`/`POST`/`PATCH /api/v1/admin/validation-rules` (`platform.rules.manage`), `POST /api/v1/admin/validation-rules/{code}/test` (dry-run) |

---

## 3. What Is Still Remaining to Build (Backend Backlog)

These items are **not built yet** and should be planned next:

1. **Vendor & Public Token Screens (Traces T17–T19):**
   - `/vendor/form/:token`, `/client/sources/:token`, `/vendor/onboard/:token` (`GET`/`POST /public/forms/{token}` with hashed, expiring tokens)
   - `/portal` (`GET /vendor/home` — vendor user role scoped by `partners.code` via RLS)
   - Department user routing (`department` on `memberships`) & audited read-only `"View as"`
2. **Remaining Platform Admin Masters ([BACKEND_MASTERS_AND_API_PLAN.md](BACKEND_MASTERS_AND_API_PLAN.md) P0-4 to P0-7):**
   - `P0-4`: Regimes, rate sets & FX admin (`/admin/regimes`, `/admin/fx-rates`)
   - `P0-5`: Obligations & horizon milestones admin (`/admin/obligations`, `/admin/horizon-milestones`)
   - `P0-6`: Assessment thresholds admin (`/admin/assessment-rules`)
3. **External Integrations & Cleanup (P1/P2):**
   - Real SMTP email delivery (vendor requests, DoC sharing, user invites, password reset)
   - Real ERP/PLM/Snowflake connectors (currently simulated sync + CSV write-back)
   - Scheduled background syncs & API cleanup (deprecating duplicate `/actions` vs `/client/actions` routes, splitting `client.py` into sub-routers)
