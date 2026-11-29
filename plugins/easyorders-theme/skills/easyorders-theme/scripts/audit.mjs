#!/usr/bin/env node
// Checks every route of the store in every language at phone and desktop width, and saves full-page screenshots.
//   node scripts/audit.mjs --project <dir> [--local] [--out <dir>] [--routes "/,/collections"] [--widths 390,1440]
// Routes default to: home, /collections, the store's sitemap (collections, products, pages), search, checkout,
// thank-you and a missing page. Languages come from "languages" in easyorders-theme.json.
// Writes <out>/report.md and one screenshot per route, language and width. Read-only on the store.
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { loadConfig, arg } from "./lib/config.mjs";
import { launch } from "./lib/browser.mjs";

const { cfg, dir } = loadConfig(arg("--project", "."));
const out = path.resolve(arg("--out", path.join(os.tmpdir(), `eo-audit-${cfg.name}-${Date.now()}`)));
fs.mkdirSync(out, { recursive: true });
const local = process.argv.includes("--local") ? path.resolve(dir, cfg.out || "dist") : null;
const langs = cfg.languages || ["en"];
const widths = arg("--widths", "390,1440").split(",").map(Number);

async function routes() {
  const given = arg("--routes", null);
  if (given) return given.split(",");
  const r = new Set(["/", "/collections"]);
  try {
    const xml = await (await fetch(cfg.store + "/sitemap.xml")).text();
    for (const m of xml.matchAll(/<loc>([^<]+)<\/loc>/g)) { const u = new URL(m[1]); if (u.pathname !== "/") r.add(u.pathname); }
  } catch { console.warn("No sitemap.xml (is the sitemap app installed?). Checking the default routes only."); }
  ["/search", "/checkout", "/thanks", "/this-page-does-not-exist"].forEach((p) => r.add(p));
  return [...r];
}

// Runs inside the page. The brand's sourceLang is the language its markup is written in.
const KEEP = ["Powered by", "EasyOrders", ...(cfg.keep || [])].map((w) => w.toLowerCase());
const CHECK = (sourceLang) => `(() => {
  const keep = ${JSON.stringify(KEEP)};
  // names meant to stay in Latin letters (brand, products) are not untranslated text
  const kept = (t) => t.split(/[^A-Za-z]+/).filter((w) => w.length > 2).every((w) => keep.some((k) => k.split(" ").includes(w.toLowerCase())));
  const vis = (e) => { if (!e) return false; const r = e.getBoundingClientRect(), s = getComputedStyle(e); return r.height > 0 && s.display !== "none" && s.visibility !== "hidden"; };
  const lang = (document.cookie.match(/(?:^|;\\s*)lang=([a-z]{2})/) || [])[1] || "en";
  const theme = [".ab-theme", "footer.ab-footer", ".ab-pd", ".ab-gallery"].filter((s) => [...document.querySelectorAll(s)].some((e) => !e.classList.contains("kt-replaced") && vis(e)));
  const leftover = new Set();
  if (lang !== ${JSON.stringify(sourceLang)}) {
    const latin = lang === "ar";
    document.querySelectorAll("[data-kt]").forEach((root) => {
      const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT); let n;
      while ((n = w.nextNode())) {
        const t = n.data.trim(); if (!t || n.parentElement.closest("script,style,svg,code,[data-kt-keep]") || !vis(n.parentElement)) continue;
        if (n.parentElement.closest("[translate=no]")) continue;
        if (latin ? /[A-Za-z]{3}/.test(t) && !/[\\u0600-\\u06FF]/.test(t) && !kept(t) : /[\\u0600-\\u06FF]/.test(t)) leftover.add(t.slice(0, 60));
      }
    });
  }
  return {
    header: vis(document.querySelector("[data-kt=header]")),
    footer: !!document.querySelector("[data-kt=footer]"),
    themeVisible: theme,
    overflow: document.documentElement.scrollWidth > innerWidth + 1,
    crawlVisible: [...document.querySelectorAll("nav[class*=crawl]")].some(vis),
    dir: document.documentElement.dir || "ltr",
    lang,
    h1: (document.querySelector("h1") || {}).textContent?.trim().slice(0, 40) || "",
    untranslated: [...leftover].slice(0, 12)
  };
})()`;

const list = await routes();
const rows = [], problems = [];
for (const width of widths) {
  for (const lang of langs) {
    const b = await launch({ width, height: width < 800 ? 844 : 900, local, name: cfg.name });
    await b.lang(cfg.store, lang);
    for (const r of list) {
      await b.go(cfg.store + r, 8000);
      await b.scrollThrough();
      let c;
      try { c = await b.eval(CHECK(cfg.sourceLang || "en")); } catch (e) { c = { error: e.message }; }
      const file = path.join(out, `${lang}-${width}${r.replace(/[^a-z0-9]+/gi, "_") || "_home"}.jpg`);
      await b.shot(file, true);
      const issues = [];
      if (c.error) issues.push("check failed: " + c.error);
      else {
        if (!c.header) issues.push("no brand header");
        if (!c.footer) issues.push("no brand footer");
        if (c.themeVisible.length) issues.push("theme parts showing: " + c.themeVisible.join(", "));
        if (c.overflow) issues.push("scrolls sideways");
        if (c.crawlVisible) issues.push("head-code crawler links showing (class must be kt-crawl)");
        if (lang === "ar" && c.dir !== "rtl") issues.push("Arabic page is not right-to-left");
        if (c.untranslated.length) issues.push("not translated: " + c.untranslated.map((t) => `"${t}"`).join(", "));
      }
      if (b.logs.some((l) => l.startsWith("error"))) issues.push("script errors: " + b.logs.filter((l) => l.startsWith("error")).slice(0, 2).join(" | "));
      rows.push({ route: r, lang, width, h1: c.h1 || "", issues, file: path.basename(file) });
      if (issues.length) problems.push(`${r} (${lang}, ${width}px): ${issues.join("; ")}`);
      process.stdout.write(issues.length ? "x" : ".");
    }
    await b.close();
  }
}
const md = [`# Audit: ${cfg.store}`, "", `${new Date().toISOString().slice(0, 16)} · ${local ? "local build" : "live files"} · ${rows.length} page views`, "",
  problems.length ? "## Problems\n\n" + problems.map((p) => "- " + p).join("\n") : "## No problems found",
  "", "## Every page", "", "| Route | Lang | Width | H1 | Issues | Screenshot |", "|---|---|---|---|---|---|",
  ...rows.map((r) => `| ${r.route} | ${r.lang} | ${r.width} | ${r.h1.replace(/\|/g, "/")} | ${r.issues.length ? r.issues.join("; ").replace(/\|/g, "/") : "ok"} | ${r.file} |`)].join("\n");
fs.writeFileSync(path.join(out, "report.md"), md + "\n");
console.log(`\n${problems.length} problem(s). Report: ${path.join(out, "report.md")}`);
process.exitCode = problems.length ? 10 : 0;
