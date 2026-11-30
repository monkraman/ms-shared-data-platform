// Builds the data the Traces client frontend reads, from that frontend's own data files:
//
//   backend/app/client/reference/traces.json   platform-wide reference (fee tables, rules, data point map, ...)
//   backend/seeds/khc/records.json             the Kraft Heinz workspace's records (gaps, flags, obligations, ...)
//
//   node backend/scripts/make_traces_data.mjs      (from the repository root; needs `npm ci` in the frontend)
//
// The SKUs, components, vendors and factories are not here: they are stored as products and
// partners (make_khc_seed.mjs → seeds/khc/catalogue.json) and served by GET /client/catalogue.
// Left in the frontend on purpose: screen settings (tabs, colours, labels, translations of the DoC),
// the world map outline, and every function that derives a value from this data.
//
// Section and area names must match backend/app/client/areas.py (tests/test_client_api.py checks it).

import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { traces, FRONTEND_DATA } from './traces_import.mjs';

const here = dirname(fileURLToPath(import.meta.url));
const m = {};
for (const name of [
  'seed', 'fees', 'feeOutlook', 'feeHistory', 'filingHistory', 'rpdRules', 'dpRules', 'dpCollect', 'dataPoints',
  'dpSample', 'dpRequests', 'dpOwners', 'dpSources', 'dpConnections', 'writeBack', 'setupDefaults', 'access',
  'flows', 'docData', 'tenant',
]) m[name] = await traces(name);

// materialSwitch.js keeps its table private (only switchesFor is exported); read the literal from the file.
function materialSwitches() {
  const src = readFileSync(resolve(FRONTEND_DATA, 'materialSwitch.js'), 'utf8');
  const start = src.indexOf('const BY_KIND = ');
  const end = src.indexOf('\n};', start);
  if (start < 0 || end < 0) throw new Error('materialSwitch.js: BY_KIND not found');
  return new Function(`return ${src.slice(start + 'const BY_KIND = '.length, end + 2)}`)();
}

const pick = (mod, ...keys) => Object.fromEntries(keys.map((k) => {
  if (!(k in m[mod])) throw new Error(`${mod}.js has no export ${k}`);
  return [k, m[mod][k]];
}));

// The client's name in shared text becomes {company}; the API fills in each workspace's own name.
function company(v) {
  if (typeof v === 'string') return v.replace(/Kraft Heinz|Heinz/g, '{company}');
  if (Array.isArray(v)) return v.map(company);
  if (v && typeof v === 'object') return Object.fromEntries(Object.entries(v).map(([k, x]) => [k, company(x)]));
  return v;
}

// ── Reference: the same for every workspace (nothing here may name a client) ─
const reference = {
  fees: { ...pick('fees', 'MATERIALS', 'YEAR1', 'YEAR2', 'DK_BASE', 'DK_MODIFIER', 'DKK_PER_GBP', 'DRS_START'),
    ...pick('seed', 'RATE_TABLE'), ...pick('feeOutlook', 'FEE_YEARS') },
  rpd: pick('rpdRules', 'LISTS', 'RPD_COLUMNS'),
  rules: {
    ...pick('dpRules', 'DP_VERSION', 'IMPACT', 'SCOPE', 'dpRuleTypes', 'dpValidation', 'dpEstimation', 'dpNotEstimable',
      'dpCorrection', 'dpCorrectionSteps', 'dpFillSteps', 'dpEarlierIds'),
    ...pick('seed', 'RULESET', 'estimationRules', 'validationRules', 'correctionRules'),
  },
  data_points: {
    ...pick('dpCollect', 'dpMap', 'dpOfField', 'dpAsked', 'dpAskLabels'),
    ...pick('dataPoints', 'dataPoints', 'sources', 'outputs', 'MANDATORY_OUTPUTS'),
    ...pick('dpSample', 'dpLabels'),
  },
  horizon: pick('seed', 'STAGES', 'ppwrReqs', 'REGIME_LABEL'),
  materials: { switches: materialSwitches() },
  vendor_forms: pick('dpRequests', 'QUESTIONS', 'VENDOR_FORMS', 'CYCLE', 'REMIND_EVERY', 'CHECK', 'MARKET'),
  organisation: {
    ...pick('dpSources', 'SOURCE_GROUPS', 'SYSTEMS', 'SOURCE_OF_COL', 'BY', 'COMPANY'),
    ...pick('writeBack', 'WB_SYSTEMS'),
    ...pick('setupDefaults', 'SETUP_MARKETS', 'SETUP_REGIMES', 'PRODUCER_ROLES', 'PRODUCER_ROLE_INFO', 'COMPANY_SIZES',
      'ACCESS_LEVELS', 'ACCESS_INFO', 'DATA_OWNERS'),
  },
  access: { ACCESS: m.access.ACCESS, POWERS: m.access.POWERS, LEVEL_LABEL: m.access.LEVEL_LABEL, LEVELS: m.access.ACCESS_LEVELS },
  flows: company(pick('flows', 'FLOWS')),
  documents: pick('docData', 'PACK_TYPE', 'TF_REF'),
};

// ── Workspace records: the Kraft Heinz workspace ───────────────────────────
const records = {
  workspace: { ...pick('seed', 'PERIOD', 'DATASET_VERSION', 'entities'), ...pick('tenant', 'tenant', 'people') },
  setup: { ...pick('setupDefaults', 'setupDefaults'), ...pick('dpOwners', 'DEPTS') },
  issues: pick('seed', 'gaps', 'flags'),
  compliance: {
    ...pick('seed', 'obligations', 'evidence', 'history', 'ppwrMatrix', 'horizon', 'horizonRules', 'LEAD'),
    ...pick('filingHistory', 'filingHistory'),
  },
  insights: { ...pick('seed', 'recs', 'recEvidence', 'startActions'), ...pick('feeHistory', 'feeHistory') },
  supply_chain: pick('seed', 'skuFlow', 'provenance'),
  data_collection: { ...pick('dpSample', 'DP_COMPANY', 'dpData'), ...pick('dpConnections', 'CONNECTIONS'), ...pick('dataPoints', 'dpExamples') },
};

// JSON.stringify drops undefined and functions; fail loudly instead of losing a value silently.
function check(value, path) {
  if (typeof value === 'function') throw new Error(`${path} is a function`);
  if (value && typeof value === 'object') for (const [k, v] of Object.entries(value)) check(v, `${path}.${k}`);
}
check(reference, 'reference');
check(records, 'records');

// ── Which data each screen reads ───────────────────────────────────────────
// Follows a screen's imports (components, utils, state, other screens) down to the data files and
// notes each exported name it reaches. A data file that is reached also counts what it imports from
// other data files, since its functions derive from them (issues.js reads gaps and flags in seed.js).
const SRC = resolve(FRONTEND_DATA, '..');
const SCREENS = [
  // id, route, file (from src/), public (opened from a link, no sign-in)
  ['shell', '(every signed-in page)', 'components/AppShell.jsx', false],
  ['home', '/home', 'screens/Home.jsx', false],
  ['setup', '/setup', 'screens/Setup.jsx', false],
  ['change-log', '/change-log', 'screens/ChangeLog.jsx', false],
  ['component-library', '/data/components', 'screens/ComponentLibrary.jsx', false],
  ['data-collection', '/data', 'screens/DpCollection.jsx', false],
  ['data-gaps', '/gaps', 'screens/DpGaps.jsx', false],
  ['data-validation', '/validation', 'screens/DpValidation.jsx', false],
  ['sku-library', '/sku', 'screens/SkuLibrary.jsx', false],
  ['product-passport', '/passport', 'screens/ProductPassport.jsx', false],
  ['compliance', '/compliance', 'screens/ComplianceModule.jsx', false],
  ['hotspots-scenarios', '/hotspots-scenarios', 'screens/HotspotsScenarios.jsx', false],
  ['horizon', '/horizon', 'screens/HorizonModule.jsx', false],
  ['compliance-risk', '/risk', 'screens/RiskModule.jsx', false],
  ['actions', '/actions', 'screens/ActionTracker.jsx', false],
  ['vendor-portal-app', '/portal', 'screens/vendor/VendorPortalApp.jsx', false],
  ['vendor-form', '/vendor/form/:token', 'screens/DpVendorForm.jsx', true],
  ['client-sources-form', '/client/sources/:token', 'screens/ClientSources.jsx', true],
  ['vendor-onboarding', '/vendor/onboard/:token', 'screens/VendorOnboarding.jsx', true],
  ['vendor-portal-demo', '/vendor/portal', 'screens/VendorPortal.jsx', true],
  ['vendor-document-upload', '/vendor/upload', 'screens/VendorDocUpload.jsx', true],
  ['vendor-correction', '/vendor/correction', 'screens/VendorCorrection.jsx', true],
];
// The browser stores each state file keeps (see src/data/README.md, "Saved in the browser").
const STORES = {
  'state/DemoContext.jsx': ['khc-demo-state-v3'],
  'state/dpState.js': ['dp-pages-v2'],
  'state/vendorPortal.js': ['khc-vendor-portal-v1'],
  'scenarios/scenarioApp.js': ['kh-scenario-modelling-v7', 'kh-scenario-assumptions-v1'],
};
// Names that are the catalogue (GET /client/catalogue) or derive only from it.
const CATALOGUE = new Set(['seed.skus', 'seed.vendors', 'seed.plants', 'seed.skuById', 'seed.vendorById', 'seed.vendorSites',
  'seed.allComponents', 'seed.compById', 'seed.sellsIn', 'seed.plantsOf', 'seed.plantFor', 'seed.plantById', 'seed.rateSku',
  'seed.loadCatalogue', 'seed.catalogueSource', 'components.compKey', 'components.skusUsing', 'dpCollect.dpVendors',
  'dpCollect.dpWeights', 'dpCollect.dpPoint', 'dpVendorInfo.dpVendorInfo', 'dpVendorInfo.vendorInfo', 'dpVendorInfo.vName',
  'dpVendorInfo.vendorOf', 'dpVendorInfo.vendorComps', 'dpVendorInfo.vendorsShown', 'materialSwitch.switchesFor',
  'seed.recById']);
const INSIGHTS_FNS = new Set(['seed.recById']);

// `${module}.${export}` → 'reference:<section>' | 'records:<area>', matched by the value itself.
const origin = {};
for (const [kind, tree] of [['reference', reference], ['records', records]]) {
  for (const [section, entries] of Object.entries(tree)) {
    for (const [mod, exp] of Object.entries(m)) {
      for (const [k, v] of Object.entries(exp)) {
        if (typeof v === 'function') continue;
        if (Object.entries(entries).some(([ek, ev]) => ev === v && (ek === k || typeof v === 'object'))) origin[`${mod}.${k}`] ??= `${kind}:${section}`;
      }
    }
  }
}
origin['materialSwitch.switchesFor'] = 'reference:materials';

const IMPORT = /import\s+(?:(\*\s+as\s+\w+|\w+)\s*,?\s*)?(?:\{([^}]*)\})?\s*(?:from\s*)?['"]([^'"]+)['"]|import\(\s*['"]([^'"]+)['"]\s*\)/g;
function resolveFile(fromFile, spec) {
  const base = resolve(dirname(fromFile), spec);
  for (const f of [base, `${base}.js`, `${base}.jsx`, resolve(base, 'index.js'), resolve(base, 'index.jsx')]) {
    try { readFileSync(f); return f; } catch { /* next */ }
  }
  return null;
}
const rel = (f) => f.slice(SRC.length + 1).replace(/\\/g, '/');
const modName = (f) => rel(f).replace(/^data\//, '').replace(/\.jsx?$/, '');

function needsOf(entry) {
  const seen = new Set();
  const names = new Set();
  const stores = new Set();
  const walk = (file) => {
    if (seen.has(file)) return;
    seen.add(file);
    const r = rel(file);
    (STORES[r] || []).forEach((s) => stores.add(s));
    const isData = r.startsWith('data/');
    for (const x of readFileSync(file, 'utf8').matchAll(IMPORT)) {
      const spec = x[3] || x[4];
      if (!spec.startsWith('.') || /\.(css|png|jpe?g|webp|svg)$/.test(spec)) continue;
      const target = resolveFile(file, spec);
      if (!target) continue;
      if (rel(target).startsWith('data/')) {
        const mod = modName(target);
        const named = (x[2] || '').split(',').map((s) => s.trim().split(/\s+as\s+/)[0]).filter(Boolean);
        // a default or namespace import, or a dynamic one, reads the whole file
        const all = !x[2] || x[1] || x[4];
        (all ? Object.keys(m[mod] || {}) : named).forEach((n) => names.add(`${mod}.${n}`));
        if (all && !m[mod]) names.add(`${mod}.*`);
        walk(target);
      } else if (!isData) {
        walk(target);
      }
    }
  };
  walk(resolve(SRC, entry));
  const reference_ = new Set();
  const records_ = new Set();
  let catalogue = false;
  for (const n of names) {
    if (CATALOGUE.has(n)) catalogue = true;
    if (INSIGHTS_FNS.has(n)) records_.add('insights');
    const o = origin[n];
    if (o?.startsWith('reference:')) reference_.add(o.slice(10));
    if (o?.startsWith('records:')) records_.add(o.slice(8));
  }
  return { catalogue, reference: [...reference_].sort(), records: [...records_].sort(), state: [...stores].sort() };
}
// every data file name a screen can reach must be known: either served (origin), the catalogue, or a helper
const screens = Object.fromEntries(SCREENS.map(([id, path, file, pub]) => [id, { path, file: `src/${file}`, public: pub, ...needsOf(file) }]));

const write = (rel, data) => {
  const file = resolve(here, '..', rel);
  mkdirSync(dirname(file), { recursive: true });
  writeFileSync(file, JSON.stringify(data, null, 1) + '\n');
  console.log(`${rel}: ${Object.keys(data).join(', ')}`);
};
write('app/client/reference/traces.json', reference);
write('seeds/khc/records.json', { tenant: 'khc-europe', records });
write('app/client/reference/screens.json', screens);
