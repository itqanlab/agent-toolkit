# The brand pack

Everything that makes one store look like itself lives in the store's own project, never in this skill: its config, render functions, styles and copy. `scripts/new.mjs` starts one from `template/`.

## easyorders-theme.json

| Key | Meaning |
|---|---|
| `name` | lowercase id. Names the upload files (`<name>.css`, `<name>.js`) and the browser cache keys. |
| `store` | `https://<store>.myeasyorders.com` (or the custom domain) |
| `theme` | the adapter: `hype` |
| `languages` | e.g. `["en", "ar"]` (the audit checks each) |
| `sourceLang` | the language the brand markup is written in |
| `fonts` | a Google Fonts CSS URL, imported first (optional) |
| `css`, `js` | brand files in load order, relative to the project |
| `copy` | `{ "ar": "brand/copy.ar.json" }`: translation pairs per language |
| `out` | build folder, default `dist` |
| `collections`, `products`, `pages` | `[{ slug, name, description?, label? }]` (`label` overrides the crawler link text, for example both languages) for the head-code crawler links and JSON-LD. `collections` also feeds the checkout header when no copy was saved. |
| `keep` | words meant to stay in Latin letters in Arabic (brand and product names). The audit does not report them; `translate="no"` on an element does the same. |
| `seo.organization` | `name`, `alternateName`, `description`, `logo`, `city`, `country` (ISO code), `countryName`, `sameAs` |
| `live` | the current upload links `{ css, js }`, kept up to date after each publish |

The runtime receives only `name`, `theme` and `collections`. The built files are public; never put a secret in the config.

## EOKit: what render.js uses

| Call | Does |
|---|---|
| `EOKit.header(fn)` | `fn(d)` returns the header Element. `d`: `items` (offer texts), `cats` ([{href, name}]), `count`, `ar`, `alone` (on checkout), `langs` (show the language switch). Put `data-kt-bag` on the bag button so the storefront's live count moves into it. |
| `EOKit.footer(fn)` | `fn(d)`: `cols`, `social`, `powered`, `ar`, `alone` |
| `EOKit.sections(fn)` | `fn(list)` for every product list: `kind` ("grid", "collection", "related"), `title`, `viewAll`, `cards` ([{slug, id, name, price, old, currency, imgs}]). Keep the `quick-add` event on add buttons. |
| `EOKit.product(fn)` | `fn(p)` returns `{ crumbs, gallery, details, desc }` (any of them). `p` carries the theme's data for each. |
| `EOKit.build(name, fn)` | any other rebuild, run on every pass (check your own "already built" marker) |
| `EOKit.after(fn)` | behaviour after every pass (galleries, menus, counters) |
| `EOKit.curtain({ markup, main, origin, className })` | splash and refresh curtain. Style `.kt-curtain` (look) and `html.kt-loading` / `html.kt-quick` (what waits). |
| `EOKit.cartNames(fn)` | `fn(name)` returns a second name shown under each cart and order-summary item |
| `EOKit.bilingualPages()` | show the visitor's half of store pages written in two languages |
| `EOKit.pageTitles({ en: {...}, ar: {...} })` | store page headings in the other language |
| `EOKit.i18n.add / rule / roots`, `EOKit.t(s)` | see bilingual.md. Always `EOKit.i18n.roots("[data-kt]")` at least. |
| `EOKit.start()` | run the loop. A brand with its own loop calls `EOKit.transform()` instead. |
| helpers | `$$`, `esc`, `txt`, `num`, `fmt`, `slugOf`, `el(tag, class, html)`, `lang()`, `isAr()`, `page()`, `checkout()`, `cache(k, v)`, `replaced(el)` |

## Classes and attributes the engine sets

| Name | On | Meaning |
|---|---|---|
| `kt-js` | html | the kit runs: theme parts it rebuilds are hidden (3 s failsafe) |
| `kt-ready` | html | DOMContentLoaded passed |
| `kt-loading`, `kt-quick` | html | the curtain is up (quick = refresh version) |
| `kt-alone` | html | checkout, brand chrome outside the storefront tree |
| `kt-replaced` | theme node | rebuilt, hidden |
| `data-kt="header|footer|list|gallery|details|crumbs|desc"` | brand node | inserted by the kit |
| `data-kt-alt`, `data-kt-title` | storefront node | second name, translated title |
| `kt-crawl` | head code nav | crawler links, hidden |
| `lang`, `dir` | html | from the visitor's language |

## Making it the store's own

The starter is deliberately plain. A real store gets its own components: start from the store's approved landing page or design, port its tokens and sections into `style.css` and `render.js`, and keep the experience rules in experience.md. One project's full brand pack (header with offers bar, scent cards, story section, finder, swipe gallery with a facts card, checkout chrome) took about a day once its landing page existed.
