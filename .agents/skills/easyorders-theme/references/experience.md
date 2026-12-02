# The experience every store gets

Components differ from store to store. These rules do not. They came from building one store end to end, and from what its owner pushed back on. Check a design against them before calling a page done.

## Nothing says "EasyOrders"

Shoppers who have bought from other EasyOrders stores recognise the layouts. Remove every tell:

- Brand header and footer on **every** route, checkout included (the kit places them there from a saved copy).
- Restyle or rebuild what the storefront draws: cart drawer (empty and full), checkout, thank-you page, store pages, search, 404. Wishlist and blog are reachable by URL: restyle or send them home.
- Brand logo in the checkout bar and the SEO settings. A store with no logo shares links with the platform's placeholder image.
- Store font and primary colour set to the brand's (checkout and storefront components read them).
- The platform's sample policy pages rewritten (they name couriers and terms the store does not use).
- A custom domain before launch. The "Powered by" line can only be removed with the platform's paid app; hiding it with CSS may break their terms, so ask the merchant.

## Pages

- **Product page:** no empty space beside or under the buy buttons. Photos stay in view on desktop (sticky column) while the details scroll beside them: name, short line, price, buy buttons, then a few promises (delivery, payment), then the product's facts as a designed card, then short answers that fold. Phone: full-width swipe gallery with dots, then the same order.
- **Gallery:** the browser's own swipe (scroll-snap), never a script that swaps one image. Arrows and thumbs on desktop, dots on phones. In right-to-left, offsets still work: scroll to `slide.offsetLeft - firstSlide.offsetLeft`.
- **Lists:** cards show the brand's name for the product, price, one fact line, and a quick add. Hover shows a second photo where there is one.
- **Collections:** a banner with the collection's word, line and photo; the grid below.
- **Checkout:** the brand's header and footer, brand type and inputs, no second set of page links under the form.

## Loading

- A splash on the first full load of a visit (the brand's mark, animated), then a short curtain on later full loads (refresh, new tab): the still mark until the page's main photo is decoded, then a circle opens onto the page. Never on in-store navigation (it never reloads). Skip both with reduced motion.
- The point: shoppers see the brand, not the storefront's grey placeholder boxes.

## Two languages

- Arabic and English from day one when the store sells in Egypt or the Gulf. See bilingual.md.
- An EN | عربي switch in the header and the phone menu, driving the storefront's own language menu.
- Every brand string has a pair. The audit lists any string left in the other language.

## Layering

- Brand header z-index under the cart drawer's 50.
- The storefront's toast and dialogs stay above the brand's chrome.

## The owner's eye

Things that came back from a store owner and are now rules:

- They notice when a small label moves to the wrong side in Arabic before anything else. Check every overlay on a photo in both directions.
- Empty states are part of the design (an empty cart looked like a different product).
- "Refresh takes a second to show anything" is a bug report: fix it with the curtain, not by making the splash longer.
- Customer copy never carries internal notes, demo wording or placeholder names.
- An old price shows the number only, struck through, after the current price. With the currency in it, the strike runs through the currency too, and in Arabic the currency jumps to the wrong side of the number.
- Two crossed marquee tapes under the hero were a favourite and were asked for again on the next store: a dark band holding one bold tape (brand colour, display face, uppercase, brand mark between items) and one light tape at the opposite angle (small facts: shipping, sizes, offers). They drift slowly and speed up with scroll speed. Give each item its own `dir`, because the band is `ltr` and mixed Arabic and Latin items scramble without it. Stop them when off screen and with reduced motion.
