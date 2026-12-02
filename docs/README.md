# Documentation index

Start with [../AGENTS.md](../AGENTS.md) for the repository map and the rules every change follows.

## Plans (current)

| Document | What it covers |
| --- | --- |
| [SYSTEM_DESIGN.md](SYSTEM_DESIGN.md) | **System design (HLD):** architecture, tenancy, storage and lineage, import and re-sync rules, validation, gaps, compliance, operations. Kept current with every change |
| [SCREEN_BY_SCREEN_BUILD_PLAN.md](SCREEN_BY_SCREEN_BUILD_PLAN.md) | Screen order, status, definition of done, specs for screens 1–2 |
| [TARGET_ARCHITECTURE_AND_IMPROVEMENT_PLAN.md](TARGET_ARCHITECTURE_AND_IMPROVEMENT_PLAN.md) | Target architecture: modules, data model, ingestion, quality, tenancy, roadmap |
| [FOUNDATION_GUIDE.md](FOUNDATION_GUIDE.md) | How a screen uses the foundation (backend and frontend), with checklists |
| [BACKEND_MASTERS_AND_API_PLAN.md](BACKEND_MASTERS_AND_API_PLAN.md) | Where masters live (code, JSON or database), API test order, backend work left |
| [IMPROVEMENTS.md](IMPROVEMENTS.md) | Improvements we chose to postpone, with where they live |

## Product and domain

| Document | What it covers |
| --- | --- |
| [PRODUCT_CONTEXT.md](PRODUCT_CONTEXT.md) | Who the product is for and why |
| [REQUIREMENTS.md](REQUIREMENTS.md) | Functional requirements |
| [COMPLIANCE_MODULES.md](COMPLIANCE_MODULES.md) | EPR, PPWR, DPP and LCA modules |
| [COMPLIANCE_HUB_SYSTEM_FLOW_SPEC.md](COMPLIANCE_HUB_SYSTEM_FLOW_SPEC.md) | End-to-end system flow |
| [REGULATORY_DATA_DICTIONARY_SPEC.csv](REGULATORY_DATA_DICTIONARY_SPEC.csv) | Regulatory data points |
| [INGESTION_AND_DATA_QUALITY.md](INGESTION_AND_DATA_QUALITY.md) | Ingestion channels and gap rules |
| [INTEGRATION_GUIDE_SNOWFLAKE_DEVEX.md](INTEGRATION_GUIDE_SNOWFLAKE_DEVEX.md) | Snowflake and Trace One Devex integration |

## Engineering

| Document | What it covers |
| --- | --- |
| [ARCHITECTURE.md](ARCHITECTURE.md), [SHARED_DATA_FOUNDATION_ARCHITECTURE_SPEC.md](SHARED_DATA_FOUNDATION_ARCHITECTURE_SPEC.md) | Earlier architecture notes (the target plan supersedes them where they differ) |
| [DATA_MODEL.md](DATA_MODEL.md), [DATABASE_SCHEMA_PLAN.md](DATABASE_SCHEMA_PLAN.md) | Data model drafts |
| [SECURITY_AND_TENANCY.md](SECURITY_AND_TENANCY.md) | Security and tenancy |
| [TEST_STRATEGY.md](TEST_STRATEGY.md) | Testing approach |
| [../backend/seeds/csv-tests/README.md](../backend/seeds/csv-tests/README.md) | Manual CSV import test pack: nine files, steps and expected results |
| [DECISIONS.md](DECISIONS.md) | Decision log |
| [TRACES_CLIENT_API.md](TRACES_CLIENT_API.md) | The Traces client frontend's API: one route per screen, what each reads, how to regenerate the data and wire a screen |
| [SCREEN_API_INTEGRATION_GUIDE.md](SCREEN_API_INTEGRATION_GUIDE.md) | Screen-by-screen API integration guide for the frontend team: exact endpoints, permissions, data returned, and remaining backlog |
| [TRACES_TASKS.md](TRACES_TASKS.md) | Small tasks to pick up next (T1–T14), each with where, what and when it is done |
| [TRACES_BUILD_PLAN.md](TRACES_BUILD_PLAN.md) | Build plan: wiring the Traces frontend to the API (track A) and the backend steps B1–B9 with their endpoints |
| [TRACES_FEATURE_COVERAGE.md](TRACES_FEATURE_COVERAGE.md) | Every feature the Traces frontend shows the client, what the backend does for each, and the build order |
| [TRACES_CLIENT_API_STATUS.md](TRACES_CLIENT_API_STATUS.md) | Traces client API: what is done, steps to ship it, what comes next, working in parallel |

## Code-level references

- API contracts for screens 3–8 (screen 2's types come from the OpenAPI schema): `frontend/src/app/core/api/contracts.ts`
- Client workspaces API: `backend/app/api/v1/workspaces.py`; migration `20261112_0004_workspaces.py`
- Sign-in and session: `backend/app/platform/sign_in.py`, `frontend/src/app/core/session/` (see AGENTS.md, "Sign-in and session")
- Products, import, gaps: `backend/app/catalog`, `backend/app/ingestion`, `backend/app/quality` (see AGENTS.md, "Client data")
- Permissions: `backend/app/core/permissions.py`; frontend navigation permissions: `frontend/src/app/core/navigation/nav-items.ts`
