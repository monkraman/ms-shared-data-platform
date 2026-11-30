// Builds backend/seeds/khc/catalogue.json from the Traces (KHC) frontend's seed data, so the
// backend stores the same SKUs, components, vendors and factories the client saw in the demo.
//
//   node backend/scripts/make_khc_seed.mjs      (from the repository root)
//
// Values that answer a data point use the field catalogue's keys (weight_g, material, ...);
// the rest (vendor site, factory, rating inputs, ...) are kept under keys starting with "x_",
// which carry no data point and so never count towards gaps or completeness.

import { mkdirSync, writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { traces } from './traces_import.mjs';

const here = dirname(fileURLToPath(import.meta.url));
const front = resolve(here, '../../EPR-PPWR-KHC-frontend-main/src/data/seed.js');
const { skus, vendors, plants, entities, PERIOD } = await import(new URL(`file:///${front.replace(/\\/g, '/')}`));

const json = (v) => (v === undefined || v === null ? '' : JSON.stringify(v));

const products = skus.map((s) => ({
  sku: s.code,
  product_fields: {
    product_name: s.name,
    brand: s.brand,
    gtin: s.gtin,
    x_ref: s.id,
    x_format: s.format,
    x_pack_type: s.packType,
    x_plant: s.plant,
    x_plants: json(s.plants),
    x_ram: s.ram,
    x_dk: s.dk,
    x_ppwr_grade: s.ppwrGrade,
    x_prev_units: json(s.prevUnits),
  },
  passport_fields: {},
  components: s.components.map((c, i) => {
    // A shared piece (a case or pallet wrap) is stored as its own weight and the units it carries.
    const weight = c.piece ? c.piece.weight : c.weight;
    const units = c.piece ? c.piece.units : 1;
    const polymer = c.rate?.f?.polymer;
    return {
      component_id: c.id,
      component_name: c.name,
      packaging_level: c.level,
      units_per_pack: units,
      material: c.material,
      polymer: c.material === 'Plastic' && polymer ? polymer : '',
      weight_g: weight,
      weight_source: 'Measured',
      recycled_content_pct: c.recycled ?? 0,
      supplier_id: c.vendor,
      x_position: i + 1,
      x_spec: c.spec,
      x_site: c.site,
      x_plastic: c.plastic || '',
      x_ram: c.ram,
      x_dk: c.dk,
      x_household: c.household === false ? 'No' : 'Yes',
      x_piece: json(c.piece),
      x_devex_spec: c.devexSpec || '',
      x_rate: json(c.rate),
    };
  }),
  sales: Object.entries(s.units)
    .filter(([, n]) => n > 0)
    .map(([market, n]) => ({
      id: `${s.code}-${market}`,
      period: PERIOD,
      market,
      channel: 'Household',
      units_placed: n,
      units_exported: 0,
    })),
}));

// The data as the source systems give it: the frontend's own list of what is wrong in it (dpSample.js findings)
// is written into the records, and the evidence each suggested correction cites (a vendor spec sheet, a test
// report) is kept next to the value (`x_evidence`), so the backend's validation finds the same issues from the data.
const { dpData } = await traces('dpSample');   // its imports need the bundler's resolution (traces_import.mjs)
const recordOf = (rid) => {
  for (const p of products) {
    if (rid === p.sku) return p.product_fields;
    const c = p.components.find((x) => x.component_id === rid);
    if (c) return c;
    const line = p.sales.find((l) => rid === `${l.id}-${String(PERIOD).slice(0, 4)}`);
    if (line) return line;
  }
  return null;
};
let defects = 0;
let gaps = 0;
for (const mk of Object.keys(dpData)) {
  for (const f of dpData[mk].findings) {
    const rec = recordOf(f.rid);
    if (!rec) continue;
    if (f.field === 'pack_gtins') {   // the GTINs with units in this market's sales ledger
      const line = products.find((p) => p.sku === f.rid).sales.find((l) => l.market === mk);
      line.gtins = `${f.value} · ${f.gtin}`;
    }
    rec[f.field] = f.value;
    defects += 1;
  }
  for (const g of dpData[mk].gaps) {
    const rec = recordOf(g.rid);
    if (!rec) continue;
    const fld = g.field === 'sales_channel' ? 'channel' : g.field;
    if (fld in rec && rec[fld] !== '') {
      rec[fld] = '';
      gaps += 1;
    }
  }
  for (const x of dpData[mk].suggestions) {
    const rec = recordOf(x.rid);
    if (!rec) continue;
    const ev = rec.x_evidence ? JSON.parse(rec.x_evidence) : {};
    ev[x.field] = { value: x.to, basis: x.basis, ref: x.ref || '', rule: x.rule };
    rec.x_evidence = JSON.stringify(ev);
  }
}

const partners = [
  ...vendors.map(({ id, name, country, cc, city, ...details }) => ({
    kind: 'supplier', code: id, name, country: cc, city, details: { country_name: country, ...details },
  })),
  ...plants.map(({ id, name, town, country, ll }) => ({
    kind: 'plant', code: id, name, country: '', city: town, details: { country_name: country, ll },
  })),
];

const out = resolve(here, '../seeds/khc/catalogue.json');
mkdirSync(dirname(out), { recursive: true });
writeFileSync(out, JSON.stringify({ tenant: 'khc-europe', period: PERIOD, entities, partners, products }, null, 2) + '\n');
console.log(`Wrote ${out}: ${products.length} products, ${partners.length} partners, ${defects} source defects, ${gaps} gaps.`);
