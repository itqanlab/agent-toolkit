# Checking a store

## The audit

```bash
node scripts/audit.mjs --project <dir> --local      # the local build, before uploading
node scripts/audit.mjs --project <dir>              # the live files, after publishing
```

Every route (home, collections, every product and page from the sitemap, search, checkout, thank-you, a missing page) × every language × phone (390) and desktop (1440). It flags: no brand header or footer, a theme part still showing, sideways scrolling, an Arabic page that is not right-to-left, script errors, and brand text left untranslated. Full-page screenshots land next to `report.md`. Exit code 10 means problems were found.

Under 25 parallel browsers the storefront loads its footer late. The audit runs one browser per language and width, one page at a time, for that reason.

## What the audit cannot judge (look at the screenshots)

- Text over photos in right-to-left (bilingual.md has the rules).
- Empty states: cart with nothing in it, a collection with one product, search with no results.
- The cart drawer and checkout with items: add one product first (the probe's `--eval` can click a quick-add button), then open `/checkout`.
- The refresh curtain: record a reload frame by frame if refreshes feel slow (Page.startScreencast through the DevTools protocol).
- Hover states and the menu drawer on phones.

## Side by side

Compare English and Arabic screenshots of the same page next to each other, at both widths. Most placement bugs show up only that way.

## Thank-you page

It only renders after an order. Do not place a real order to see it without the merchant's yes. `/thanks` opened directly shows the template with no order.
