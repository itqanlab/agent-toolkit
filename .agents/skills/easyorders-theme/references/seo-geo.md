# SEO and GEO on EasyOrders

GEO is being found and quoted by AI answer engines (ChatGPT search, Perplexity, Google AI Overviews). Most of their crawlers do not run JavaScript, so what counts is the server HTML.

## What crawlers see (measured with plain HTTP)

| Page | In the server HTML |
|---|---|
| Product | name, price, the full description, Product JSON-LD, Open Graph |
| Home | the announcement bar and menu only; sections are "Loading..." boxes |
| Collection | title only; no product links |
| Store pages `/pages/<slug>` | full text |
| Every page | no canonical, no `<html lang>`, no hreflang |

Product pages link to no other product either. Without help, a crawler that skips JavaScript reaches no product.

## Setup, in order

1. **Delete demo content** first (with the merchant's yes). Hidden products still answer at their URLs and go into the sitemap. Deleted URLs answer 410.
2. **Sitemap app** (free). `/sitemap.xml` then lists products, collections and pages. It caches; recheck after a while.
3. **SEO settings** (`/#/seo-settings`): home title (60 characters or less), meta description (120 to 160), logo (wide PNG on the brand colour; a transparent logo can show black in some share previews), favicon.
4. **Store pages** with real content: shipping, returns, About, FAQ. Only facts the store already states elsewhere; flag the ones the merchant has to confirm (prices, couriers, return windows). This text is what AI engines quote.
5. **Head code** from `scripts/headcode.mjs`: plain links to every product, collection and page (hidden by the brand CSS, shown in the brand footer), and one JSON-LD graph: Organization, WebSite, an ItemList of the products.
6. **Search Console and Bing Webmaster Tools.** Bing feeds ChatGPT search and Copilot. Meta-tag verification does not work (head code is in the body); use DNS, which needs the custom domain, or the Google tag.
7. **Custom domain** before Google builds history on the platform subdomain. Then resubmit the sitemap.

## Cannot be fixed on this platform (ask EasyOrders)

- Canonical tags, server `<html lang>`/`dir`, hreflang, separate language URLs.
- `llms.txt`, `robots.txt` content, `manifest.json`.
- Server-rendered home sections and collection grids.
- Product JSON-LD claims one five-star review on every product, with no review behind it. Rich results can be lost for that.

## Wait for the final name

If the brand name or content is not final, do steps 1 to 5 and leave the domain, Search Console, Bing and bilingual product names until it is.

## Product names

The product name drives the title, H1, og:title and JSON-LD name. An Arabic-only name is not found by English searches, and store search only matches names. Consider "الاسم Name".
