#!/usr/bin/env node
// Builds a store's two upload files from the engine, one theme adapter and the brand pack.
//   node scripts/build.mjs --project <dir> [--watch]
// <dir> holds easyorders-theme.json (see references/brand-pack.md). Output: <dir>/<out>/<name>.css and .js.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { loadConfig, arg } from "./lib/config.mjs";

const SKILL = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const eng = (...p) => path.join(SKILL, "engine", ...p);

function build(cfgPath) {
  const { cfg, dir } = loadConfig(cfgPath);
  const theme = cfg.theme || "hype";
  if (!fs.existsSync(eng("adapters", theme + ".js"))) throw new Error(`No adapter for theme "${theme}". Available: ${fs.readdirSync(eng("adapters")).filter((f) => f.endsWith(".js")).map((f) => f.slice(0, -3)).join(", ")}`);
  const read = (f) => fs.readFileSync(path.resolve(dir, f), "utf8");

  // what the engine reads at run time (never secrets: this file is public on the storefront)
  const runtime = { prefix: cfg.name, theme, collections: cfg.collections || [] };
  const copy = Object.entries(cfg.copy || {}).map(([lang, file]) => {
    const pairs = JSON.parse(read(file));
    return `EOKit.i18n.add(${JSON.stringify(lang)}, ${JSON.stringify(pairs)});`;
  });
  const js = [
    `/* ${cfg.name}: built by easyorders-theme. Edit the brand pack, not this file. */`,
    `window.__KT_CFG = ${JSON.stringify(runtime)};`,
    fs.readFileSync(eng("kit.js"), "utf8"),
    fs.readFileSync(eng("i18n.js"), "utf8"),
    fs.readFileSync(eng("adapters", theme + ".js"), "utf8"),
    ...copy,
    ...(cfg.js || []).map(read)
  ].join("\n");
  const css = [
    cfg.fonts ? `@import url('${cfg.fonts}');` : "",
    `/* ${cfg.name}: built by easyorders-theme. Edit the brand pack, not this file. */`,
    fs.readFileSync(eng("kit.css"), "utf8"),
    fs.existsSync(eng("adapters", theme + ".css")) ? fs.readFileSync(eng("adapters", theme + ".css"), "utf8") : "",
    ...(cfg.css || []).map(read)
  ].join("\n");

  const out = path.resolve(dir, cfg.out || "dist");
  fs.mkdirSync(out, { recursive: true });
  fs.writeFileSync(path.join(out, cfg.name + ".js"), js);
  fs.writeFileSync(path.join(out, cfg.name + ".css"), css);
  console.log(`built ${path.join(out, cfg.name)}.css (${(css.length / 1024).toFixed(0)} KB) and ${cfg.name}.js (${(js.length / 1024).toFixed(0)} KB)`);
  return { cfg, dir };
}

const cfgPath = arg("--project", ".");
const { cfg, dir } = build(cfgPath);
if (process.argv.includes("--watch")) {
  const files = [...(cfg.js || []), ...(cfg.css || []), ...Object.values(cfg.copy || {})].map((f) => path.resolve(dir, f));
  let t;
  for (const f of [...files, path.join(dir, "easyorders-theme.json")]) fs.watch(f, () => { clearTimeout(t); t = setTimeout(() => { try { build(cfgPath); } catch (e) { console.error(e.message); } }, 80); });
  console.log("watching the brand pack");
}
