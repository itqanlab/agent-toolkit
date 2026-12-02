#!/usr/bin/env node
// Pulls a store's real catalogue for the design: store settings, categories, products with
// their sizes, colours and descriptions, and which category each product is in. Read only.
//   node scripts/catalog.mjs --project <dir> [--out <dir>/design/data] [--images 0] [--delay 900]
//   node scripts/catalog.mjs --store https://<store>.myeasyorders.com --out <dir>
// --images N also downloads the first N photos of every product to <out>/../img/<slug>-<i>.<ext>.
// Uses the same public endpoints the storefront calls from the browser. The API answers 429
// when called fast, so calls are spaced and retried.
import fs from "node:fs";
import path from "node:path";
import { arg, loadConfig } from "./lib/config.mjs";

const API = "https://api.easy-orders.net/api/v1";
const UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36";
let store = arg("--store", null), out = arg("--out", null);
if (!store) {
  const { cfg, dir } = loadConfig(arg("--project", "."));
  store = cfg.store;
  out = out || path.join(dir, "design", "data");
}
if (!/^https:\/\/[^/]+$/.test(store.replace(/\/$/, "")) || !out) {
  console.error("Usage: node scripts/catalog.mjs --project <dir> | --store https://<store>.myeasyorders.com --out <dir>");
  process.exit(2);
}
store = store.replace(/\/$/, "");
const images = +arg("--images", 0), delay = +arg("--delay", 900);
const sleep = ms => new Promise(r => setTimeout(r, ms));

async function get(url, { json = true, headers = {} } = {}) {
  for (let i = 0; i < 6; i++) {
    const r = await fetch(url, { headers: { "user-agent": UA, origin: store, referer: store + "/", ...headers } });
    if (r.status === 429) { await sleep(5000 * (i + 1)); continue; }
    if (!r.ok) throw new Error(`${r.status} ${url}`);
    await sleep(delay);
    return json ? r.json() : Buffer.from(await r.arrayBuffer());
  }
  throw new Error(`still rate limited after retries: ${url}`);
}

// Store settings come from the page's __NEXT_DATA__ (theme name, font, colours, logo, shipping).
const html = (await get(store + "/", { json: false })).toString();
const nd = html.match(/<script id="__NEXT_DATA__"[^>]*>([\s\S]*?)<\/script>/);
const app = nd ? JSON.parse(nd[1]).props.pageProps.appSettings || {} : {};
const settings = Object.fromEntries(["name", "title", "theme", "lang", "font", "primary_color", "secondary_color", "logo", "icon", "shipping_cost", "currency_symbol", "top_header_text", "meta_description"].map(k => [k, app[k] ?? null]));

const flat = [];
const walk = (cs, parent = null) => (cs || []).forEach(c => {
  if (!flat.some(x => x.id === c.id)) flat.push({ id: c.id, slug: c.slug, name: c.name, thumb: c.thumb, parent, in_header: !!c.show_in_header, position: c.position });
  walk(c.children, c.slug);
});
walk(await get(`${API}/categories?filter=hidden||eq||false&limit=100&sort=position,DESC`));

const products = new Map();
const keep = p => ({
  slug: p.slug, name: (p.name || "").trim(), price: p.price, sale: p.sale_price || null,
  images: p.images && p.images.length ? p.images : (p.thumb ? [p.thumb] : []),
  options: (p.variations || []).map(v => ({ name: (v.name || "").trim(), type: v.type, values: (v.props || []).map(x => ({ name: (x.name || "").trim(), image: x.value || null })) })),
  description: p.description || "", categories: [], hidden: !!p.hidden
});
async function pages(query, onItem) {
  for (let page = 1; ; page++) {
    const r = await get(`${API}/products?limit=50&page=${page}&join=variations.props${query}`);
    const list = Array.isArray(r) ? r : r.data || [];
    list.forEach(onItem);
    if (Array.isArray(r) || !r.next_page || !list.length) break;
  }
}
await pages("", p => { if (!p.hidden) products.set(p.slug, keep(p)); });
for (const c of flat) {
  await pages(`&category_id=${c.id}`, p => {
    if (!products.has(p.slug)) products.set(p.slug, keep(p));
    const x = products.get(p.slug);
    if (!x.categories.includes(c.slug)) x.categories.push(c.slug);
  });
  c.count = [...products.values()].filter(p => p.categories.includes(c.slug)).length;
  process.stderr.write(`${c.slug}: ${c.count}\n`);
}

fs.mkdirSync(out, { recursive: true });
const result = { store, fetched: new Date().toISOString(), settings, categories: flat, products: [...products.values()] };
fs.writeFileSync(path.join(out, "catalog.json"), JSON.stringify(result, null, 1));
console.log(`${result.products.length} products, ${flat.length} categories, theme "${settings.theme}" -> ${path.join(out, "catalog.json")}`);

if (images > 0) {
  const dir = path.join(out, "..", "img");
  fs.mkdirSync(dir, { recursive: true });
  let n = 0;
  for (const p of result.products) for (const [i, u] of p.images.slice(0, images).entries()) {
    const ext = (u.split("?")[0].match(/\.(jpe?g|png|webp|gif)$/i) || [, "jpg"])[1].toLowerCase();
    const f = path.join(dir, `${p.slug}-${i}.${ext}`);
    if (fs.existsSync(f)) continue;
    try { fs.writeFileSync(f, await get(u, { json: false })); n++; } catch (e) { console.error("skip", u, e.message); }
  }
  console.log(`${n} photos -> ${dir} (full size: resize before you publish a page with them)`);
}
