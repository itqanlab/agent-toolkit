---
name: easyorders-theme
description: "Build a custom, bilingual store design on top of an EasyOrders theme and publish it through the dashboard. Triggers: 'design my EasyOrders store', 'custom theme for EasyOrders', 'make my store not look like EasyOrders', 'restyle the checkout', 'add Arabic to my store', 'fix RTL on my store', 'audit my store pages', 'publish the store design', 'EasyOrders SEO', 'easyorders theme'. Works today, while EasyOrders does not accept merchant theme uploads: the design runs as a CSS and JS layer over the active theme (Hype first), keeps the platform's cart, checkout and pixels working, and covers every page including checkout. Starts with an HTML store built from the real catalogue for the owner to approve, then a starter design, a build, a live preview with the local build, a route-by-route audit in both languages, a head-code generator for SEO and AI crawlers, and the platform knowledge from a full store build."
license: MIT
compatibility: "Requires Node 18 or newer for builds and Node 22 or newer plus Chrome or Chromium for previews and audits; scripts/setup-deps.sh checks both. Needs network access to the store. Publishing is done in the EasyOrders dashboard by the merchant, or by an agent driving their browser with their approval."
metadata:
  author: itqanlab
  version: 1.1.0
  category: commerce
  short: "Custom bilingual store designs on EasyOrders"
  starter: "make my EasyOrders store look like our brand"
---

# EasyOrders theme

Builds a store's own design on EasyOrders and keeps it working. The store keeps its platform: cart, checkout, orders, pixels and fraud checks stay EasyOrders'. Everything a shopper sees becomes the brand's.

## Who you are doing this for

A store owner or the team building for them. They judge by what they see on their phone, in both languages. Show screenshots, not selectors. Never publish, delete, buy an app or change a store setting without their yes; say what will change first.

## How it works (read before changing anything)

EasyOrders does not let merchants upload a theme yet. So the design is two files (CSS and JS), uploaded in the dashboard and linked from its head code. On every page, the engine (`engine/kit.js`) reads what the active theme rendered, hands it to the brand's render functions, puts the brand's markup in place and hides the theme's. A theme adapter (`engine/adapters/<theme>.js`) holds everything theme-specific. The brand pack (config, render functions, CSS, copy) lives in the store's own project.

Two safety rules hold everywhere: brand markup goes inside the theme's Liquid containers or under `<body>`, never inside nodes React owns; and if the script never runs, a CSS failsafe shows the theme again after 3 seconds. `references/platform.md` explains why.

## Start a store

```bash
sh scripts/setup-deps.sh
node scripts/new.mjs --project <store project dir> --name <id> --store https://<store>.myeasyorders.com
node scripts/build.mjs --project <dir>
node scripts/probe.mjs --project <dir> --local --path / --shot home.png
```

`--local` shows the local build on the live store without uploading anything. Only the agent's headless browser sees it.

Then, in this order:

1. **Map the store.** `node scripts/catalog.mjs --project <dir>` reads the theme, store settings, categories and every product with its options. In the dashboard: languages app, demo content (delete with the owner's yes: hidden products still have public URLs). Only `hype` has an adapter today; `references/themes/README.md` lists what is known about the others. See `references/platform.md`.
2. **Design first, in HTML.** Build the design as a standalone HTML store from the real catalogue, in both languages, with a review notes panel, and get the owner's yes before touching the store (`references/design-first.md`). This step needs no adapter.
3. **Port the design.** Move the approved page's tokens and sections into `brand/style.css` and `brand/render.js`. Port its tokens and sections into `brand/style.css` and `brand/render.js`. Follow `references/experience.md`: it lists what every store gets (no empty space on the product page, swipe gallery, curtain on refresh, brand header and footer on every route including checkout, no EasyOrders tells).
4. **Two languages.** `references/bilingual.md`: pairs in `brand/copy.ar.json`, and the right-to-left rules for text over photos.
5. **Store-owned pages.** Restyle the cart drawer (empty and full), checkout, thank-you page, store pages, search and 404 through their hooks (`references/platform.md`, "Parts the storefront owns").
6. **Check.** `node scripts/audit.mjs --project <dir> --local`, then read `report.md` and look at the screenshots side by side (`references/qa.md`).
7. **Publish** (`references/publish.md`): upload both files, generate the head code with `scripts/headcode.mjs`, paste it, check live.
8. **SEO and GEO** (`references/seo-geo.md`): sitemap app, SEO settings, real policy and About/FAQ pages, crawler links and JSON-LD from the head code. Domain and Search Console wait until the name and content are final.

## Scripts

| Script | Does |
|---|---|
| `scripts/new.mjs` | starts a brand pack from `template/`, with the store's active theme |
| `scripts/catalog.mjs [--images N]` | the real catalogue for the design: settings, categories, products with options; photos with `--images` |
| `scripts/build.mjs [--watch]` | engine + adapter + brand pack → `<out>/<name>.css` and `.js` |
| `scripts/probe.mjs` | one page in headless Chrome: `--local`, `--lang ar`, `--width`, `--eval`, `--shot`, `--full` |
| `scripts/audit.mjs` | every route × language × width, with checks and screenshots |
| `scripts/headcode.mjs` | the head code: upload links, crawler links, JSON-LD |

All take `--project <dir>`. Nothing writes to the store; publishing is a dashboard step.

## Another theme

Write an adapter: `references/themes/README.md` has the contract and the steps, `references/themes/hype.md` the worked example, `references/themes/luxify.md` what is measured on a theme without one. Each adapter adds to what this skill knows about the platform. Record what you measure there.

## Updates

This skill is versioned. Its version is `metadata.version` in the header of this file. `CHANGELOG.md` in this folder lists what changed in each version, newest first.

To check for a newer version, open the address on the `Latest:` line of `CHANGELOG.md` and compare its top version with the installed one. If the newer one is ahead, read every entry between the two and tell the user what changed before anything is updated. A `Breaking` section means the user has to do something. To update, reinstall the skill from its source repository, the same way it was installed.
