#!/usr/bin/env node
// Open one store page in headless Chrome, optionally with the local build in place of the live upload files.
//   node scripts/probe.mjs --project <dir> [--path /products/x] [--lang ar] [--width 390] [--height 844]
//                          [--local] [--wait 8000] [--eval "<js expression>"] [--shot file.png] [--full]
// --local serves <out>/<name>.css and .js from the project instead of the uploaded ones. Nothing is uploaded.
import path from "node:path";
import os from "node:os";
import { loadConfig, arg } from "./lib/config.mjs";
import { launch } from "./lib/browser.mjs";

const { cfg, dir } = loadConfig(arg("--project", "."));
const width = +arg("--width", 390), height = +arg("--height", width < 800 ? 844 : 900);
const local = process.argv.includes("--local") ? path.resolve(dir, cfg.out || "dist") : null;
const b = await launch({ width, height, local, name: cfg.name });
try {
  const lang = arg("--lang", null);
  if (lang) await b.lang(cfg.store, lang);
  await b.go(cfg.store + arg("--path", "/"), +arg("--wait", 8000));
  const expr = arg("--eval", null);
  if (expr) { const v = await b.eval(expr); console.log(typeof v === "string" ? v : JSON.stringify(v, null, 1)); }
  const shot = arg("--shot", null);
  if (shot) { if (process.argv.includes("--full")) await b.scrollThrough(); console.log("screenshot:", await b.shot(path.resolve(shot), process.argv.includes("--full"))); }
  if (b.logs.length) console.log("console:\n  " + b.logs.join("\n  "));
} finally { await b.close(); }
void os;
