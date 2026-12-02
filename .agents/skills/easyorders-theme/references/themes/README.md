# Theme adapters

The engine knows nothing about any one theme. An adapter tells it where each part is and how to read it. Supporting another EasyOrders theme means writing one adapter. Every adapter written adds to what we know about the platform, so record what you measure.

## Known themes

| Theme | Adapter | Notes |
|---|---|---|
| `hype` | yes | `hype.md`. Liquid sections inside a React page. Same code as the CLI starter. |
| `luxify` | no | `luxify.md`. React only, no Liquid containers found. |

The store's theme is `appSettings.theme` in `__NEXT_DATA__`; `scripts/catalog.mjs` and `scripts/new.mjs` print it.

## The contract

`engine/adapters/<theme>.js` sets `EOKit.adapters.<theme>` and `EOKit.adapter` to an object with:

| Key | Shape |
|---|---|
| `name` | the theme id used in `easyorders-theme.json` |
| `header.find()` | the theme's header element, or null. Skip elements with `.kt-replaced` or inside `[data-kt]`. |
| `header.read(el)` | `{ items: [offer text], cats: [{href, name}] }` |
| `header.fallback()` | the same shape, used on checkout when no copy was saved yet |
| `header.adopt(brandEl)` | move the storefront's live parts (bag count, language button) into the brand header; set `data-kt="header"` |
| `footer.find()`, `footer.read(el)` | `{ cols: [{h, links: [{href, name}]}], social: [{href, name}], powered: bool }` |
| `sections.find()` | `[{ node, kind: "grid"|"collection"|"related", title, cards, viewAll }]` for every product list not yet replaced |
| `sections.read(node)` | the same for one node (used when "load more" adds cards) |
| `product.read()` | `{ slug, crumbs: {node, links}, gallery: {node, srcs}, details: {node, name, price, old, currency}, desc: {node, html, text}, hide: [nodes] }` with only the parts not yet replaced; null when nothing is left |
| `cart.names` | selector for item names in the cart drawer and the checkout summary |
| `cart.count()` | items in the bag (also on checkout) |
| `lang.button()`, `lang.switchTo(to)` | the storefront's language button; switch through its menu and return true, or return false to let the kit set the cookie and reload |
| `pages.content`, `pages.title` | selectors on `/pages/<slug>` |

Plus `engine/adapters/<theme>.css`: hide every part the brand rebuilds **only while `html.kt-js` is set**, with a 3-second failsafe that shows them again (copy the pattern from `hype.css`).

## Adding a theme

1. In a test store, activate the theme. Do **not** press its demo "import" unless the store is empty: it overwrites content and settings.
2. Dump the DOM of home, a collection, a product page, checkout and the cart drawer (the probe tool's `--eval` can print it). Note which nodes sit in Liquid containers and which are React-owned.
3. Write the adapter and its CSS. Start from `hype.js`; most platform parts (cart drawer, checkout, pages) are the same across themes, because the storefront draws them.
4. Write `references/themes/<theme>.md` like `hype.md`: the selector table, the page layout, the events, the quirks.
5. Run the starter brand pack on the test store with `--local` and the audit. Every route should show the brand header and footer and no theme part.
