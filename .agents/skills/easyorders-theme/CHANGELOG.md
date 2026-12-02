# Changelog

Latest: https://agent-toolkit.itqanlab.com/s/easyorders-theme/CHANGELOG.md

## [1.1.0] - 2026-12-01

### Added

- A design-first step: the design is built as a standalone HTML store from the real catalogue, in both languages, with a review notes panel, and approved by the owner before the brand pack touches the store (`references/design-first.md`).
- `scripts/catalog.mjs`: reads store settings, categories, every product with its sizes, colours and description, category membership, and optionally the photos, from the storefront's public endpoints.
- Notes on the Luxify theme, measured on a live store, and a table of known themes.
- The storefront's catalogue endpoints, the rate limit and the photo host's user-agent check in `platform.md`.
- Two owner preferences in `experience.md`: the old price as a bare struck number, and the crossed marquee tapes under the hero.

### Changed

- `scripts/new.mjs` reads the store's active theme instead of assuming Hype, and still starts the brand pack when the theme has no adapter yet.

## [1.0.0] - 2026-11-29

### Added

- An engine that runs a brand's own design over an EasyOrders theme, with a CSS failsafe, and keeps the platform's cart, checkout and pixels working.
- A theme adapter for Hype, the theme family behind EasyOrders' modern themes and its CLI starter.
- The brand header and footer on checkout, from a copy saved on other pages.
- A second-language layer with pattern rules, two-language store pages and translated page titles.
- A splash on the first visit and a short curtain on refresh.
- A starter brand pack, and scripts to build, preview the local build on the live store, audit every route in both languages, and write the head code with crawler links and JSON-LD.
- Platform, theme, experience, two-language, SEO and GEO, publishing and QA references from a full store build.
