# EasyOrders: what the platform lets a design do

Measured on live stores in late 2026. "Measured" means seen on a store; anything else is marked as a reading.

## The one route open to merchants

- Merchants cannot upload their own Liquid theme yet. EasyOrders support said custom theme upload is coming "in the future". Their own themes (Hype and others) are uploaded by EasyOrders.
- What a merchant can do today: pick an existing theme, then add CSS and JS on top.
  1. Upload files in **تصميم المتجر → رفع ملفات التصاميم** (`/#/upload-assets`). Each upload gets a new URL on `files.easy-orders.net`, cached by browsers for a day. That is why every change is a new upload with a new name.
  2. Link them in **الإعدادات → اضافة كود للهيد** (`/#/header-code`).
- The kit is built for this route. When theme upload opens, the same brand pack can feed a Liquid build (the CSS carries over as is).

## Head code

- Rendered by the server on every page, so its scripts run and its links are in the HTML crawlers read.
- It lands at the top of `<body>` (inside `#__next`), **not** in `<head>`. JSON-LD and plain links work there. `<link rel="canonical">`, hreflang and `<meta>` tags placed there are ignored by search engines.
- The page has two Save buttons; use the one in the head-code card and wait for "تم التعديل بنجاح". Once, a save did not reach the server.

## How the storefront is built

- Next.js, server rendered, with `__NEXT_DATA__` in the page. React owns most of the tree.
- Theme sections are Liquid templates rendered into containers with `dangerouslySetInnerHTML`. Inserting your own nodes **inside those containers** is safe. Inserting nodes inside React-owned elements is not (React may throw or wipe them on its next render). Setting attributes on React-owned elements is safe enough and is how the kit labels them.
- Moving around the store does not reload the page: links inside templates are routed by the app. Sections are swapped in place, so any rebuild must run again on DOM changes (the kit's loop does this).
- Home page sections and product grids on collection pages render in the browser. Crawlers that skip JavaScript see "Loading..." boxes.
- Template output is HTML-escaped: Liquid needs `| raw` for merchant HTML and `| json | raw` inside JSON-LD.
- The storefront sets `font-family` directly on `span, p, a, h1…, button, label, input, dd, dt`. A brand stylesheet must make those `inherit` (`html body :is(...){font-family:inherit}`) or the store font wins everywhere.
- The store's palette and fonts (Settings → اعدادات المتجر: primary colour, font) still drive checkout and storefront components. Set them to the brand's values. A theme's demo import can overwrite them.

## Parts the storefront owns (restyle only)

| Part | Hooks | Notes |
|---|---|---|
| Cart drawer | `[data-cart="root|panel|title|content|empty-state|empty-title|empty-subtitle|close-button"]`, `li.cart-item`, `.qty-box-wrapper`, `.custom-trash-btn` | Headless UI dialog, z-index 50. Keep the brand header below 50 or it covers the drawer's top. The `data-cart` hooks exist whether the cart is empty or not; prefer them. |
| Checkout | `.checkout_container`, `.checkout_form`, `.checkout_order_summary`, `.checkout_cart_item`, `#checkout-button`, `.global_input`, `.checkout_header`, `.checkout_store_pages`, `.checkout_bg_left/right` | No theme part at all on `/checkout`. The theme header is in the DOM but hidden. The form sets a system font on its own elements. |
| Thank-you page | `.ab-thanks`, `.ab-thanks-icon`, `.ab-thanks-title`, `.ab-thanks-message`, `.ab-thanks-home-btn` | It is a Liquid section, so it can be rebuilt. Texts can also be edited in تعديل صفحة الشكر. |
| Store pages `/pages/<slug>` | `.page_content .ql-editor`, `h1 span` | Written in the dashboard's page editor (تصميم المتجر → الصفحات). Server rendered, so crawlers read them. |
| Search, wishlist, blog, 404 | plain Tailwind markup | Reachable by URL; restyle what customers can reach. |
| Toasts, language menu | Tailwind | The language menu is `div.origin-center.shadow-lg` with one button per language. |

## Languages

- The free app **تعدد اللغات** adds a language menu (Arabic, English, French, Spanish, Italian, German). It stores the choice in a `lang` cookie and reloads.
- It translates only the storefront's own text (cart, checkout, buy buttons, "Home"). Product names, descriptions, category names, page text and theme markup stay as the merchant typed them. The product editor has no per-language fields.
- `__NEXT_DATA__` keeps reporting the store default language. Read the `lang` cookie for the visitor's choice.
- The storefront flips its layout with an inline style and does not set `dir` on `<html>`. The kit sets `lang` and `dir`.
- Same URL for every language, no hreflang, no `<html lang>` from the server.

## Dashboard facts worth knowing

- Hiding a product does not unpublish its URL: it still answers 200 and the sitemap lists it. Delete demo products (with the merchant's yes) before installing the sitemap app.
- A category needs an image to save. A product meta description is capped at 160 characters.
- Store settings that touch the design: primary colour, font, favicon (الايقونة المصغرة), logo and SEO title/description (اعدادات ال SEO).
- Apps worth knowing: Sitemap (free), Google Merchant (free), Google Tag Manager, pixels (Meta, TikTok, Snapchat: add the ID only, events are sent automatically), Conversion API (use it or the pixel, not both), bundles, free-shipping minimum, multi-language, "Powered by" removal ($2 a month).
- Public API (products, orders, categories, webhooks) has no theme endpoints.

## Reading a store's catalogue (no key)

The storefront reads its catalogue in the browser from `https://api.easy-orders.net/api/v1`, with the store's address as the `origin` header. The same calls work from a script (`scripts/catalog.mjs`):

| Call | Returns |
|---|---|
| `GET /categories?filter=hidden\|\|eq\|\|false&limit=100` | the category tree (`children`), with `slug`, `thumb`, `show_in_header` |
| `GET /products?limit=50&page=N&join=variations.props` | `{data, next_page, total, totalPages}`: products with `variations[].props` (sizes, colours with their image), `description` HTML, `images` |
| the same with `&category_id=<id>` | the products in one category; the only way to learn membership, since products carry no category list |
| `GET /products?limit=N` without `join` | a plain array, without options |

- Store settings (theme name, font, primary colour, logo, flat shipping cost, currency) are in `__NEXT_DATA__.props.pageProps.appSettings` on any page.
- Fast calls get `429 Too Many Requests`. About one call a second with a back-off works.
- Product photos on `files.easy-orders.net` answer 403 without a browser user agent.
