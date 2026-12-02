# Design first: an HTML store for the owner to approve

Before any brand pack runs on the live store, build the design as a standalone HTML store and get the owner's yes on it. Store owners judge from their phone. A page they can tap through, with their own products, gets a clear answer in one round. Screenshots of a half-built overlay do not.

This step needs no adapter, so it also works on a theme the skill cannot run on yet.

## What the HTML store is

One page with views on the hash (`#home`, `#c-<collection>`, `#p-<slug>`, `#checkout`, `#thanks`), driven by the real catalogue:

| View | Must show |
|---|---|
| Home | the brand header and footer, the store's real collections, product lists, and anything the brand has that the theme cannot show (films, a story, a customiser) |
| Collection | banner, size filter and sort that work, the grid |
| Product | swipe gallery, real sizes and colours from the options, price and saving, buy and add to bag, the description's own feature lines, related products |
| Bag | a drawer, empty and full, with quantities and totals |
| Checkout | the fields EasyOrders asks for (name, mobile, governorate or city, address, notes), payment, summary. The form submits nowhere |
| Thank you | order summary and a line saying no real order was sent |

Both languages from the start, with a switch in the header (`references/bilingual.md`). Follow `references/experience.md`: what it asks of the overlay is what the owner approves here.

## Real content only

```bash
node scripts/catalog.mjs --project <dir> --images 3
```

writes `<dir>/design/data/catalog.json` (store settings, categories, products with options, descriptions and categories) and the first three photos of each product to `<dir>/design/img/`. Pick the products the page shows from it. Resize the photos to one crop (4:5 at 720×900 suits product cards) and WebP before publishing.

- Prices, sizes, colours and names come from the catalogue. Never invent one.
- English names, when the store is Arabic only, are yours. Say so in the review notes.
- Store-wide facts (shipping cost, currency, colours, font, theme) come from `settings`. Facts the catalogue cannot prove (payment methods, delivery days, return terms) go in the review notes as questions, and the page copy stays general.
- The storefront's sample policy pages are not facts. Rewrite them with the owner later.
- Existing brand films and photo shoots are worth more than stock. Cut short silent web copies (540×960, H.264, no audio, under 1.5 MB each) with a poster frame, and play them only while in view.

## A review notes panel

Put a small floating button on the page that opens a list of every point that needs the owner's yes: assumptions, removed features (fake countdowns and "people viewing now" counters, for example), copy you wrote, unapproved media, store settings that will change. The owner reads it on the page; nothing gets lost in chat.

## Look at it before sending

Serve the folder over HTTP and check phone (390) and desktop (1440) in both languages: home, a product page, a collection, the bag with an item, checkout. Look for sideways scrolling at 390 (`document.documentElement.scrollWidth`), text over photos in right-to-left, and a hero headline that pushes its media aside on desktop. Full-page captures of long pages can hang at desktop width; take viewport shots at section offsets instead.

## Share it

Publish it where the owner can open it on a phone (an artifact page, or the team's client hub). Keep the source next to the brand pack:

```
<project>/
  design/            the HTML store: index.src.html, build step, data/, img/, video/
  brand/             the brand pack, ported from design/ after approval
  easyorders-theme.json
```

## After the yes

Port the approved page into the brand pack: tokens and component CSS go into `brand/style.css` almost as they are; each view becomes render functions in `brand/render.js` that take what the adapter reads instead of `catalog.json`. Then continue with "Two languages" in `SKILL.md`.
