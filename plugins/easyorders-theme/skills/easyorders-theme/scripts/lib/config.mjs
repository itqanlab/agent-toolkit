// Shared helpers for the scripts: argument parsing and the brand pack config.
import fs from "node:fs";
import path from "node:path";

export function arg(name, fallback) {
  const i = process.argv.indexOf(name);
  return i > -1 && process.argv[i + 1] && !process.argv[i + 1].startsWith("--") ? process.argv[i + 1] : fallback;
}

// Reads <dir>/easyorders-theme.json (or the file itself when a file is given) and checks the fields every script needs.
export function loadConfig(p) {
  let file = path.resolve(p);
  if (fs.existsSync(file) && fs.statSync(file).isDirectory()) file = path.join(file, "easyorders-theme.json");
  if (!fs.existsSync(file)) {
    console.error(`No brand pack config at ${file}.\nCreate one with: node scripts/new.mjs --project <dir> --name <name> --store https://<store>.myeasyorders.com`);
    process.exit(2);
  }
  const cfg = JSON.parse(fs.readFileSync(file, "utf8"));
  for (const k of ["name", "store"]) if (!cfg[k]) { console.error(`easyorders-theme.json is missing "${k}".`); process.exit(2); }
  if (!/^[a-z0-9-]+$/.test(cfg.name)) { console.error(`"name" must be lowercase letters, digits and hyphens: it names the upload files.`); process.exit(2); }
  cfg.store = cfg.store.replace(/\/$/, "");
  return { cfg, dir: path.dirname(file), file };
}

// Finds a Chrome or Chromium binary for the headless tools.
export function chromePath() {
  const env = process.env.CHROME_PATH;
  const candidates = [env,
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/usr/bin/google-chrome", "/usr/bin/google-chrome-stable", "/usr/bin/chromium", "/usr/bin/chromium-browser",
    "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe", "C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe"
  ].filter(Boolean);
  const hit = candidates.find((c) => fs.existsSync(c));
  if (!hit) {
    console.error("Chrome or Chromium is needed for previews and audits.\n  macOS: install Google Chrome\n  Debian/Ubuntu: sudo apt install chromium\nOr set CHROME_PATH to the binary.");
    process.exit(2);
  }
  return hit;
}
