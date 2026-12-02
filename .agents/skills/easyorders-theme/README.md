# easyorders-theme

Build a store's own design on EasyOrders, in two languages, and keep it working.

EasyOrders does not accept merchant theme uploads yet. This skill makes the design a CSS and JS layer over the active theme: an engine reads what the theme renders and puts the brand's markup in its place, page by page, including checkout. The platform's cart, checkout, orders and pixels keep working underneath.

## What you get

- **Design first** (`references/design-first.md`, `scripts/catalog.mjs`): the real catalogue pulled from the store, and an HTML store built from it for the owner to approve before anything runs on the live store.
- **Engine** (`engine/`): the loop, the failsafe, a splash and refresh curtain, the brand header and footer on checkout, a second-language layer, small hooks on the cart and store pages.
- **Theme adapters** (`engine/adapters/`): Hype today. Adding a theme is one file plus its notes.
- **Starter brand pack** (`template/`): a plain, working design to start a store from.
- **Scripts** (`scripts/`): start a brand pack, build, preview the local build on the live store, audit every route in both languages at phone and desktop width, write the head code with crawler links and JSON-LD.
- **References** (`references/`): what the platform allows, the theme's selectors, the experience every store gets, the right-to-left rules, SEO and GEO on EasyOrders, publishing and QA.

## Requirements

- Node 18+ to build; Node 22+ and Chrome or Chromium to preview and audit. `sh scripts/setup-deps.sh` checks.
- An EasyOrders store using a theme with an adapter (Hype).
- Publishing needs the store's dashboard: uploading two files and pasting the head code.

## Usage

```bash
node scripts/new.mjs --project ./my-store --name acme --store https://acme.myeasyorders.com
node scripts/build.mjs --project ./my-store
node scripts/probe.mjs --project ./my-store --local --path / --shot home.png
node scripts/audit.mjs --project ./my-store --local
node scripts/headcode.mjs --project ./my-store --css <upload link> --js <upload link>
```

## Example

"Make our EasyOrders store look like our landing page, in Arabic and English." The agent maps the store, starts a brand pack, ports the landing page's sections into it, previews and audits it with the local build, then walks the owner through the upload and head code, and sets up the sitemap, SEO settings and crawler links.
