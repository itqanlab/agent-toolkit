# Theme: Luxify (no adapter yet)

Measured on one live store (Arabic, about 130 products) on 1 Dec 2026. Nothing here was tested with an adapter.

## How to tell

`__NEXT_DATA__.props.pageProps.appSettings.theme` is `"luxify"`. `scripts/catalog.mjs` prints it. On that store `themeSettings.is_custom_theme` was false and every `homeSections.*_template` and `productSections.*_template` was an empty string.

## What that means for an overlay

- The page is drawn by React only. No Liquid section containers were found, so the "insert inside a Liquid container" rule in `platform.md` has nowhere to apply. Brand markup has to go under `<body>`, outside `#__next`, with the theme's parts hidden by CSS. This is not tested.
- Class names are Tailwind utilities plus a few stable hooks. The ones seen:

| Part | Hooks |
|---|---|
| Header | `.luxify_header`, `.luxify_header_container`, `.luxify_header_logo`, `.luxify_bottom_text` (the red bar under the header) |
| Home sections | `.home_section_top_container`, `.home_section_top_title`, `.home_slider_container` (Swiper), `.home_products_grid_container`, `.home_products_grid_card` |
| Category cards | `.luxify_category_card`, `.luxify_category_card_img`, `.luxify_category_card_name` |
| Footer | `.luxify_footer`, `.luxify_footer_links_container`, `.luxify_footer_link` |
| Product page | the shared storefront layout (`.p_content_container`, `.p_details_container`); gallery images were not inside a `.ab-gallery` |

- Product pages show the storefront's own size buttons, colour swatches (image type), a countdown and a "viewing now" counter when the product has `is_fake_timer` / `is_fake_visitors` on.
- Cart drawer, checkout and store pages are the storefront's (see `platform.md`), the same as on Hype.

## Before writing the adapter

Ask the owner whether switching the store to a Hype theme is acceptable. Hype already has an adapter, and its Liquid containers make the overlay safer. If they keep Luxify, follow `README.md` in this folder on a test store first.
