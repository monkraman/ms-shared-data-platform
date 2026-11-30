// Expected hotspots and fee-drill records from the Traces frontend's own functions
// (utils/hotspotRule.js and utils/feeDrill.js) on calc().
//
//   node backend/scripts/make_expected_hotspots.mjs
//
// tests/test_hotspots.py compares the backend's compute_hotspots() against this file.

import { writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { traces } from './traces_import.mjs';

const here = dirname(fileURLToPath(import.meta.url));
const { calc } = await traces('../utils/calc.js');
const { hotspotRule } = await traces('../utils/hotspotRule.js');
const { records } = await traces('../utils/feeDrill.js');

const fees = { ...calc(), scope: { uk: true, dk: true } };
const out = {
  markets: {
    uk: hotspotRule(fees, 'uk'),
    dk: hotspotRule(fees, 'dk'),
    both: hotspotRule(fees, 'both'),
  },
  records: records(fees),
};

const dest = resolve(here, '../seeds/khc/expected_hotspots.json');
writeFileSync(dest, JSON.stringify(out, null, 2) + '\n');
console.log(`Wrote ${dest} (${out.records.length} drill records)`);
