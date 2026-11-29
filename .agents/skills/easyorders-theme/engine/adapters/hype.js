/* Theme adapter: Hype (EasyOrders "Hype Perfumes", "Hype Fashion" and the CLI starter theme share this markup).
   Everything the kit needs to know about one theme lives here: where each part is, and how to read it.
   Selectors were measured on a live Hype store. When the theme changes, fix them here and note it in
   references/themes/hype.md. */
(function (K) {
  "use strict";
  var $$ = K.$$, txt = K.txt, num = K.num, slugOf = K.slugOf;
  var live = function (sel) { return K.$$(sel).filter(function (n) { return !n.classList.contains("kt-replaced") && !n.closest("[data-kt]"); }); };

  // Hype prints some headings in both languages ("You may also like قد يعجبك أيضا"): keep the visitor's half
  function oneLang(title) {
    var m = title.match(/^([^؀-ۿ]+?)\s+([؀-ۿ].*)$/);
    return m ? (K.isAr() ? m[2] : m[1]) : title;
  }

  function readCards(root) {
    var out = [], seen = {};
    $$("a[href*='/products/']", root).forEach(function (a) {
      var slug = slugOf(a.getAttribute("href"));
      if (!slug || seen[slug]) return;
      var card = a; // climb to the largest ancestor that still holds only this product
      while (card.parentElement && card.parentElement !== root) {
        var slugs = {};
        $$("a[href*='/products/']", card.parentElement).forEach(function (x) { slugs[slugOf(x.getAttribute("href"))] = 1; });
        if (Object.keys(slugs).length > 1) break;
        card = card.parentElement;
      }
      seen[slug] = 1;
      var btn = card.querySelector("[onclick*='productId']");
      var id = btn ? ((btn.getAttribute("onclick").match(/productId:\s*'([^']+)'/) || [])[1] || "") : "";
      var priceEl = card.querySelector("[class*='price']:not([class*='old']):not([class*='row'])") || card.querySelector("[class*='price']");
      var oldEl = card.querySelector("[class*='price-old'], del, s");
      out.push({
        slug: slug, id: id, name: txt(card.querySelector("[class*='name']")) || txt(a),
        price: num(txt(priceEl)), old: oldEl ? num(txt(oldEl)) : null,
        currency: txt(card.querySelector(".ab-currency")) || "",
        imgs: $$("img", card).map(function (i) { return i.getAttribute("src"); }).filter(Boolean)
      });
    });
    return out;
  }

  var SECTIONS = "section[class*='ab-featured-products'], section.ab-plist, section[class*='ab-products-grid'], section[class*='ab-home-products-grid'], section:has(.ab-pgrid-card), section:has(.ab-plist-card)";
  function readSection(sec) {
    var cards = readCards(sec);
    if (!cards.length) return null;
    var path = location.pathname.replace(/\/$/, "");
    var related = /related|similar/i.test(sec.className) || K.page() === "product";
    var viewAll = sec.querySelector("a[href*='/collections/']");
    return {
      node: sec, cards: cards,
      kind: related ? "related" : /^\/(collections\/|search)/.test(path) ? "collection" : "grid",
      title: oneLang(txt(sec.querySelector("h1, h2, h3"))),
      viewAll: viewAll ? viewAll.getAttribute("href") : ""
    };
  }

  K.adapters.hype = K.adapter = {
    name: "hype",
    header: {
      find: function () { return live(".ab-theme")[0] || null; },
      read: function (theme) {
        var seen = {}, items = [];
        $$(".ab-ann-marquee-item, .ab-ann-slide, .ab-ann-simple > span:not(.ab-ann-sep)", theme).forEach(function (s) {
          var t = s.textContent.trim(); if (t && !seen[t]) { seen[t] = 1; items.push(t); }
        });
        var cats = $$(".ab-nav > a, .ab-nav .ab-dropdown-panel a", theme)
          .filter(function (a) { return !a.closest(".ab-nav-more") && /\/collections\//.test(a.getAttribute("href") || ""); })
          .map(function (a) { return { href: a.getAttribute("href"), name: txt(a) }; });
        return { items: items, cats: cats };
      },
      fallback: function () { return { items: [], cats: (K.cfg.collections || []).map(function (c) { return { href: "/collections/" + c.slug, name: c.name }; }) }; },
      // keep the storefront's own live parts working inside the brand header
      adopt: function (el) {
        el.setAttribute("data-kt", "header");
        var count = document.getElementById("header-cart-count"), bag = el.querySelector("[data-kt-bag]");
        if (count && bag) { count.classList.add("kt-sr"); bag.appendChild(count); }
        var lang = document.getElementById("header-lang-btn");
        if (lang) { lang.classList.add("kt-lang-src"); el.appendChild(lang); }
        $$("#eo-mobile-menu, #eo-mobile-overlay").forEach(K.replaced);
      }
    },
    footer: {
      find: function () { return live("footer.ab-footer")[0] || null; },
      read: function (f) {
        var cols = $$(".ab-footer-desktop .ab-footer-nav-col", f).map(function (c) {
          return { h: txt(c.querySelector("h4")), links: $$("a", c).map(function (a) { return { href: a.getAttribute("href"), name: txt(a) }; }) };
        }).filter(function (c) { return c.links.length; });
        var social = $$(".ab-footer-desktop .ab-footer-social-icons a, .ab-footer-desktop a[target=_blank][href*='facebook'], .ab-footer-desktop a[target=_blank][href*='instagram']", f)
          .map(function (a) { return { href: a.getAttribute("href"), name: a.getAttribute("aria-label") || txt(a) }; });
        return { cols: cols, social: social, powered: /powered by/i.test(f.textContent) };
      }
    },
    sections: {
      find: function () { return live(SECTIONS).filter(function (s) { return s.querySelector("a[href*='/products/']"); }).map(readSection).filter(Boolean); },
      read: readSection,
      cards: readCards
    },
    product: {
      read: function () {
        var slug = slugOf(location.pathname);
        if (!slug || !document.getElementById("product-id")) return null;
        var p = { slug: slug, hide: live(".ab-pd-actions, .ab-pd-extras, .ab-fake-counter, .ab-fake-stock, .ab-fake-visitor") }, any = false;
        var bc = live(".ab-breadcrumbs")[0];
        if (bc) { any = true; p.crumbs = { node: bc, links: $$(".ab-breadcrumbs-item", bc).map(function (li) { var a = li.querySelector("a"); return { href: a ? a.getAttribute("href") : "", name: txt(li) }; }) }; }
        var g = live(".ab-gallery")[0];
        if (g) {
          var srcs = [];
          $$(".ab-gallery-thumbs img, .ab-gallery-thumbs video, .ab-gallery-main img, .ab-gallery-main video", g).forEach(function (m) { var s = m.getAttribute("src"); if (s && srcs.indexOf(s) < 0) srcs.push(s); });
          if (srcs.length) { any = true; p.gallery = { node: g, srcs: srcs }; }
        }
        var pd = live(".ab-pd")[0];
        if (pd) {
          any = true;
          var oldEl = pd.querySelector("[class*='old'], del, s");
          p.details = {
            node: pd, name: txt(pd.querySelector("h1")),
            price: num(txt(pd.querySelector("[class*='price']:not([class*='old']):not([class*='row'])") || pd.querySelector("[class*='price']"))),
            old: oldEl ? num(txt(oldEl)) : null, currency: txt(pd.querySelector(".ab-currency")) || ""
          };
        }
        var d = document.querySelector("#product-id .lq-desc-item, #product-id [class*='lq-desc']");
        var dr = d ? (d.closest("[class*='lq-desc-wrap'], .lq-desc, section") || d.parentElement) : null;
        if (dr && !dr.classList.contains("kt-replaced")) {
          var body = dr.querySelector(".ql-editor, .lq-desc-content");
          any = true; p.desc = { node: dr, html: body ? body.innerHTML : "", text: body ? body.textContent.trim() : "" };
        }
        return any || p.hide.length ? p : null;
      }
    },
    cart: {
      // cart drawer item names, and the checkout order summary names
      names: ".cart-item h3, .checkout_cart_item p.truncate",
      count: function () {
        var c = document.getElementById("header-cart-count");
        if (c && !c.hidden) return parseInt(c.textContent, 10) || 0;
        var n = 0; $$(".checkout_cart_item p.m-0").forEach(function (q) { n += parseInt(q.textContent, 10) || 0; });
        return n;
      }
    },
    lang: {
      button: function () { return document.getElementById("header-lang-btn"); },
      // open the storefront's language menu and pick the option; it sets the cookie and reloads
      switchTo: function (to) {
        var src = this.button();
        if (!src) return false;
        var want = to === "ar" ? /^(العربية|عربي)$/ : /^English$/;
        document.documentElement.classList.add("kt-lang-switching");
        src.dispatchEvent(new CustomEvent("lang-click", { bubbles: true, detail: { anchor: src } }));
        var tries = 0;
        (function pick() {
          var opt = $$("button").filter(function (x) { return !x.closest("[data-kt]") && want.test(x.textContent.trim()); })[0];
          if (opt) { opt.click(); return; }
          if (++tries < 40) setTimeout(pick, 50); else document.documentElement.classList.remove("kt-lang-switching");
        })();
        return true;
      }
    },
    pages: {
      content: ".page_content .ql-editor",
      title: ".app_container>.bg-white:has(.page_content) h1"
    }
  };
})(window.EOKit);
