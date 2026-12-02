#!/usr/bin/env node
// Starts a brand pack for a store from the starter template.
//   node scripts/new.mjs --project <dir> --name <name> --store https://<store>.myeasyorders.com [--theme <id>]
// Without --theme it reads the store's active theme from the storefront.
// Writes <dir>/easyorders-theme.json and <dir>/brand/. Refuses to overwrite an existing brand pack.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { arg } from "./lib/config.mjs";

const SKILL = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const dir = path.resolve(arg("--project", "."));
const name = arg("--name", ""), store = arg("--store", "");
let theme = arg("--theme", null);
if (!/^[a-z0-9-]+$/.test(name) || !/^https:\/\/[^/]+/.test(store)) {
  console.error("Usage: node scripts/new.mjs --project <dir> --name <lowercase-name> --store https://<store>.myeasyorders.com [--theme hype]");
  process.exit(2);
}
if (!theme) {
  try {
    const html = await (await fetch(store.replace(/\/$/, "") + "/", { headers: { "user-agent": "Mozilla/5.0" } })).text();
    theme = JSON.parse(html.match(/<script id="__NEXT_DATA__"[^>]*>([\s\S]*?)<\/script>/)[1]).props.pageProps.appSettings.theme;
  } catch (e) { console.error(`Could not read the store's theme (${e.message}). Pass --theme.`); process.exit(2); }
}
const hasAdapter = fs.existsSync(path.join(SKILL, "engine", "adapters", theme + ".js"));
if (fs.existsSync(path.join(dir, "easyorders-theme.json"))) { console.error(`${dir} already has a brand pack. Nothing was changed.`); process.exit(2); }
fs.mkdirSync(path.join(dir, "brand"), { recursive: true });
for (const f of fs.readdirSync(path.join(SKILL, "template", "brand"))) {
  const target = path.join(dir, "brand", f);
  if (fs.existsSync(target)) { console.error(`${target} exists. Nothing was changed.`); process.exit(2); }
}
const cfg = JSON.parse(fs.readFileSync(path.join(SKILL, "template", "easyorders-theme.json"), "utf8"));
Object.assign(cfg, { name, store: store.replace(/\/$/, ""), theme });
fs.writeFileSync(path.join(dir, "easyorders-theme.json"), JSON.stringify(cfg, null, 2) + "\n");
for (const f of fs.readdirSync(path.join(SKILL, "template", "brand"))) fs.copyFileSync(path.join(SKILL, "template", "brand", f), path.join(dir, "brand", f));
console.log(`Brand pack started in ${dir} for theme "${theme}":\n  easyorders-theme.json\n  brand/render.js, brand/style.css, brand/copy.ar.json\nNext: node scripts/catalog.mjs --project ${dir}, then the HTML design (references/design-first.md).`);
if (!hasAdapter) console.log(`No adapter for "${theme}" yet, so build.mjs will refuse until one exists. The HTML design does not need one. See references/themes/README.md.`);
