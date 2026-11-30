// What the Traces frontend works out for Kraft Heinz, so the backend can be checked against it:
//
//   backend/seeds/khc/expected_fees.json   ratings per component (prepare() in seed.js, ratePack() in
//                                           utils/ratingRules.js) and calc() (utils/calc.js) for a few cases
//
//   node backend/scripts/make_expected_fees.mjs     (from the repository root; needs `npm ci` in the frontend)
//
// tests/test_fees.py loads it: the backend's fees and ratings must equal these.

import { writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { traces } from './traces_import.mjs';

const here = dirname(fileURLToPath(import.meta.url));
const seed = await traces('seed');
const { calc } = await traces('../utils/calc.js');

const ratings = {};
for (const s of seed.skus) {
  for (const c of s.components) {
    ratings[c.id] = { sku: s.id, weight: c.weight, uk: c.ram, dk: c.dk, uk27: c.ram2027, dkMaterial: c.dkMaterial, item: c.ratedBy.item };
  }
}

// The cases the screens use: today, the F1 correction, a rating change, a recycled-content change
// (re-rates the pack), weight, growth and a UK rate uplift.
const cases = {
  default: {},
  f1: { f1: true },
  ratings: { overrides: { A1: { ram: 'Green', dk: 'Green' }, A2: { ram: 'Green', dk: 'Green' } } },
  recycled: { overrides: { B1: { weight: 35, recycled: 30 } } },
  weight: { overrides: { C1: { weight: 260 } } },
  growth: { growth: { A: 10, B: -5 }, ukUplift: 5 },
};
const fees = {};
for (const [name, opts] of Object.entries(cases)) {
  const r = calc(opts);
  fees[name] = { options: opts, uk: r.uk, dk: r.dk, totalGBP: r.totalGBP, bySku: r.bySku, lines: r.lines };
}

const out = resolve(here, '../seeds/khc/expected_fees.json');
writeFileSync(out, JSON.stringify({ ratings, fees }, null, 1) + '\n');
console.log(`Wrote ${out}: ${Object.keys(ratings).length} components, ${Object.keys(fees).length} cases.`);
