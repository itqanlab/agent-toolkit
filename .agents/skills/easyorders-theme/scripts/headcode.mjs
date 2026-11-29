#!/usr/bin/env node
// Writes the store's head code: the two upload links, plain crawler links to every product, collection and page,
// and one JSON-LD block (Organization, WebSite, the product list).
//   node scripts/headcode.mjs --project <dir> [--css <upload url>] [--js <upload url>] [--label v3]
// The links default to "live" in easyorders-theme.json. Output: <out>/head-code.html, also printed.
// EasyOrders renders head code at the top of <body>, not in <head>: links and JSON-LD work there,
// <link rel="canonical">, hreflang and <meta> tags do not (see references/seo-geo.md).
import fs from "node:fs";
import path from "node:path";
import { loadConfig, arg } from "./lib/config.mjs";

const { cfg, dir } = loadConfig(arg("--project", "."));
const live = cfg.live || {};
const css = arg("--css", live.css), js = arg("--js", live.js);
if (!css || !js) { console.error("Give the upload links with --css and --js, or set live.css and live.js in easyorders-theme.json."); process.exit(2); }
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const store = cfg.store + "/";
const seo = cfg.seo || {};
const products = cfg.products || [], collections = cfg.collections || [], pages = cfg.pages || [];

const links = [
  ...collections.map((c) => [`/collections/${c.slug}`, c.label || c.name]),
  ...products.map((p) => [`/products/${p.slug}`, p.label || [p.name, p.description].filter(Boolean).join(", ")]),
  ...pages.map((p) => [`/pages/${p.slug}`, p.label || p.name])
];
const org = seo.organization || {};
const graph = [
  { "@type": "Organization", "@id": store + "#org", name: org.name || cfg.name, ...(org.alternateName ? { alternateName: org.alternateName } : {}), url: store,
    ...(org.logo ? { logo: org.logo } : {}), ...(org.description ? { description: org.description } : {}),
    ...(org.country ? { areaServed: { "@type": "Country", name: org.countryName || org.country } } : {}),
    ...(org.city || org.country ? { address: { "@type": "PostalAddress", ...(org.city ? { addressLocality: org.city } : {}), ...(org.country ? { addressCountry: org.country } : {}) } } : {}),
    ...(org.sameAs && org.sameAs.length ? { sameAs: org.sameAs } : {}) },
  { "@type": "WebSite", "@id": store + "#site", name: org.name || cfg.name, ...(org.alternateName ? { alternateName: org.alternateName } : {}), url: store,
    inLanguage: cfg.languages || ["en"], publisher: { "@id": store + "#org" } }
];
if (products.length) graph.push({ "@type": "ItemList", name: (org.name || cfg.name) + " products", numberOfItems: products.length,
  itemListElement: products.map((p, i) => ({ "@type": "ListItem", position: i + 1, url: `${cfg.store}/products/${p.slug}`, name: p.name })) });

const html = [
  `<!-- ${cfg.name} ${arg("--label", "")} (built by easyorders-theme). Re-upload both files after changes and update these links. -->`.replace("  ", " "),
  cfg.fonts ? '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>' : "",
  `<link rel="stylesheet" href="${esc(css)}">`,
  `<script src="${esc(js)}"></script>`,
  links.length ? `<!-- Crawler links: product grids load in the browser, so crawlers that skip JavaScript find no products. The brand shows the same links in its footer and this block stays hidden. -->\n<nav class="kt-crawl" aria-label="${esc(org.name || cfg.name)}">\n${links.map(([h, t]) => `<a href="${esc(h)}">${esc(t)}</a>`).join("\n")}\n</nav>` : "",
  `<script type="application/ld+json">\n${JSON.stringify({ "@context": "https://schema.org", "@graph": graph })}\n</script>`
].filter(Boolean).join("\n") + "\n";

const out = path.resolve(dir, cfg.out || "dist");
fs.mkdirSync(out, { recursive: true });
fs.writeFileSync(path.join(out, "head-code.html"), html);
process.stdout.write(html);
console.error(`\nwritten to ${path.join(out, "head-code.html")} (${html.length} characters)`);
