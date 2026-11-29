# Theme: Hype

Hype is EasyOrders' "modern" theme family (Hype Perfumes, Hype Fashion). The CLI starter theme (`npm i -g easyorders`, `easyorders create`) is the same code, so its source is the best map of Hype's markup. Adapter: `engine/adapters/hype.js` and `hype.css`.

## Where each part is

| Part | Selector | What the adapter reads |
|---|---|---|
| Header | `.ab-theme` (inside a Liquid container) | offers: `.ab-ann-marquee-item, .ab-ann-slide, .ab-ann-simple > span:not(.ab-ann-sep)`; collections: `.ab-nav > a, .ab-nav .ab-dropdown-panel a` with `/collections/` |
| Bag count | `#header-cart-count` | the storefront updates it; the adapter moves it into the brand's `[data-kt-bag]` |
| Language button | `#header-lang-btn` (empty, no icon) | present only with the multi-language app; dispatches `lang-click` |
| Mobile menu | `#eo-mobile-menu`, `#eo-mobile-overlay` | hidden |
| Footer | `footer.ab-footer` | columns `.ab-footer-desktop .ab-footer-nav-col` (h4 + links), social links, "Powered by" |
| Product lists | `section[class*='ab-featured-products'], section.ab-plist, section[class*='ab-products-grid'], section[class*='ab-home-products-grid']`, or any section with `.ab-pgrid-card` / `.ab-plist-card` | cards from `a[href*='/products/']`: name, price, old price, currency `.ab-currency`, images, product id from the button's `onclick` (`productId:'…'`) |
| Related products | `section.ab-plist` on a product page | heading printed in two languages ("You may also like قد يعجبك أيضا"): keep one half |
| Product page root | `#product-id` | |
| Breadcrumbs | `.ab-breadcrumbs`, `.ab-breadcrumbs-item` | |
| Gallery | `.ab-gallery` (`-main`, `-thumbs`, `-track`) | image and video sources |
| Details | `.ab-pd` (`h1.ab-pd-name`, `.ab-pd-price`) | name, price, old price |
| Hidden extras | `.ab-pd-actions` (wishlist), `.ab-pd-extras` (share), `.ab-fake-counter`, `.ab-fake-stock`, `.ab-fake-visitor` | the share icons come back after render in some languages; CSS hides them too |
| Description | `#product-id .lq-desc-wrap` (tabs on desktop, accordion on mobile, `.ql-editor` body) | |

## Page layout the storefront owns (React)

Product page: `.product_container > div (crumbs) + .p_content_container (.p_gallery_container + .p_details_container) + div (description)`. The storefront's quantity and buy buttons sit inside `.p_details_container` after the details container. `.p_details_container` is sticky by default. A brand that wants the details beside the photos uses `display:contents` on `.p_content_container` and a grid on `.product_container` (see the starter's style.css), and sets `.p_details_container{position:relative!important}`.

## Events the theme markup sends (keep them on rebuilt buttons)

- `cart-click` (bubbling CustomEvent): opens the cart drawer.
- `quick-add` with `detail.productId`: adds one item.
- `lang-click` with `detail.anchor`: opens the language menu.
- `go-home` (thank-you page).

## Known quirks

- The header is `position: fixed` in Hype; a brand header usually is too. Keep its z-index under 50 (cart drawer).
- `--ab-main-container-top-padding` adds space under the header: set it to 0 when the brand header has its own spacer.
- Theme toggle `#header-theme-toggle` and the mobile bottom bar `.ab-mobile-bottom-nav` are hidden by the adapter CSS.
- Home builder blocks save their template HTML into the store's layout. A block's markup is then whatever was saved, even after the template changes.
