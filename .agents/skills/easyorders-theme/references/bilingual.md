# Two languages and right-to-left

## How the second language works

1. Install the free **تعدد اللغات** app. It adds the storefront's language menu and a `lang` cookie (see platform.md).
2. Write the brand's markup in one language (`sourceLang`, usually English).
3. Put every pair in `copy.<lang>.json`: `{ "English text": "النص العربي" }`. Translations may hold `<b>`, `<u>`, `<br>`.
4. Strings with numbers or lists: `EOKit.i18n.rule("ar", /^(\d+) items$/, m => m[1] + " منتجات")`.
5. Strings joined with " · " are translated part by part when the whole has no pair.
6. Text typed by the merchant in the dashboard (page titles, footer column names) in the other language: add a map for the source language (`EOKit.i18n.add("en", { "سياسة الشحن": "Delivery" })`) and `EOKit.pageTitles(...)` for the page heading.
7. Store pages: write them in the dashboard in Arabic, then English, one paragraph per block, and call `EOKit.bilingualPages()`. Each visitor sees their half; crawlers read both.

If the brand already has a landing page with both languages, export its copy into `copy.ar.json` with a script, so the store says exactly what the landing page says.

## Rules learned the hard way

- **Never swap the text of an element that holds styled blocks.** The kit only swaps a whole element when its children are inline (`b, u, i, em, strong, small, br`, plain `span`). An earlier version flattened a styled quote into plain text.
- **Numbers with signs** ("10+", "8–10") flip in a right-to-left line. Wrap them with isolate marks: `"⁦" + value + "⁩"`.
- **Counters** like "1 / 3": `dir="ltr"` on the element.
- **Big Arabic words** need more line height (about 1.35 to 1.4) than Latin ones, or the hamza and dots clip a small label above them.
- **Arabic letters look smaller** than wide uppercase Latin at the same size. Display text needs a larger Arabic size.
- **Letter-spacing breaks Arabic.** Remove it on any element that can hold Arabic (breadcrumbs, mono labels).

## Right-to-left placement

Most layout simply mirrors: grids, cards, product page columns, footer columns, the header. Use logical properties (`inset-inline-start`, `margin-inline-end`) and it happens for free.

**Text on top of a photo is the exception.** A photo cannot be mirrored (labels on a product would read backwards), so the empty part of the photo stays on the same physical side in both languages. For each block with text over a photo:

| Item | Rule |
|---|---|
| Hero copy | sits on the photo's empty side in both languages; in Arabic it is right-aligned inside that column |
| Small line above the hero copy | follows the copy and ends at the same edge |
| Video pause button | stays with the video on desktop; on phones it takes the side the text leaves free |
| Gradient behind the copy | same side as the copy |
| Quote over a photo | the English spot in both languages on desktop; on phones, full width and right-aligned in Arabic |

Check it with screenshots side by side (English | Arabic) at desktop and phone width. The audit captures them.
