/* easyorders-theme engine ("the kit").
   A store's design runs as an overlay on top of an EasyOrders theme: the kit reads what the theme renders
   (header, footer, product lists, product page), hands that data to the brand's own render functions, and
   puts the brand's markup in place. The theme's nodes stay in the page, hidden with .kt-replaced, so the
   storefront's cart, checkout, events and pixels keep working.

   Two rules hold everywhere:
   - Brand markup goes inside the theme's Liquid containers, or directly under <body>. Never inside a node
     the storefront's React tree owns. Only attributes may be set on those.
   - If the kit never runs, nothing breaks: the theme's parts are hidden only while html.kt-js is set, and a
     CSS failsafe shows them again after 3 seconds.

   The theme specifics (selectors, how to read each part) live in an adapter: engine/adapters/<theme>.js.
   The brand pack registers render functions with EOKit.header(), .footer(), .sections(), .product() and
   .build(), and behaviour with EOKit.after(). See references/brand-pack.md. */
(function () {
  "use strict";
  if (window.EOKit) return;
  var root = document.documentElement;
  root.classList.add("kt-js");
  var K = (window.EOKit = { cfg: window.__KT_CFG || {}, adapters: {}, adapter: null, ready: false });
  var builders = [], afters = [];

  /* ---------- helpers ---------- */
  K.$$ = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };
  K.esc = function (s) { return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); };
  K.txt = function (el) { return el ? el.textContent.replace(/\s+/g, " ").trim() : ""; };
  K.slugOf = function (href) { var m = String(href || "").match(/\/products\/([^/?#]+)/); return m ? decodeURIComponent(m[1]) : ""; };
  K.num = function (s) { var m = String(s || "").replace(/,/g, "").match(/\d+(\.\d+)?/); return m ? parseFloat(m[0]) : null; };
  K.fmt = function (n) { return n == null ? "" : Number(n).toLocaleString("en-US"); };
  K.replaced = function (el) { if (el) el.classList.add("kt-replaced"); };
  K.el = function (tag, cls, html) { var e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e; };

  // The language plugin keeps the visitor's choice in a "lang" cookie. The page data only holds the store default.
  K.lang = function () {
    var c = document.cookie.match(/(?:^|;\s*)lang=([a-z]{2})/);
    if (c) return c[1];
    try { return (JSON.parse(document.getElementById("__NEXT_DATA__").textContent).props.pageProps.appSettings.lang || "en").slice(0, 2); } catch (e) { return "en"; }
  };
  K.isAr = function () { return K.lang() === "ar"; };

  // Per-browser copy of what pages with a theme header saw, so checkout (which has none) can rebuild it.
  K.cache = function (k, v) {
    var key = (K.cfg.prefix || "kt") + "-" + k + "-" + K.lang();
    try {
      if (v === undefined) return JSON.parse(localStorage.getItem(key) || "null");
      localStorage.setItem(key, JSON.stringify(v));
    } catch (e) { return null; }
  };

  // The storefront draws checkout (with items, or its empty-bag page) without any theme part.
  K.checkout = function () { return /^\/checkout\/?$/.test(location.pathname) || !!document.querySelector(".checkout_container"); };
  K.page = function () {
    var p = location.pathname.replace(/\/$/, "");
    if (p === "") return "home";
    if (/^\/products\//.test(p)) return "product";
    if (/^\/collections\/./.test(p)) return "collection";
    if (p === "/collections") return "collections";
    if (/^\/search/.test(p)) return "search";
    if (/^\/pages\//.test(p)) return "page";
    if (p === "/checkout") return "checkout";
    if (p === "/thanks") return "thanks";
    return "other";
  };

  /* ---------- the loop ---------- */
  K.build = function (name, fn) { builders.push({ name: name, fn: fn }); };
  K.after = function (fn) { afters.push(fn); };
  // The storefront flips its own layout with an inline style, not on <html>: set lang and dir so CSS can use [dir].
  K.setDir = function () {
    var l = K.lang(), d = l === "ar" ? "rtl" : "ltr";
    if (root.getAttribute("lang") !== l) root.setAttribute("lang", l);
    if (root.getAttribute("dir") !== d) root.setAttribute("dir", d);
  };
  K.transform = function () {
    if (!K.adapter) { console.warn("[kit] no theme adapter loaded"); return; }
    K.setDir();
    builders.forEach(function (b) { try { b.fn(); } catch (e) { console.warn("[kit] " + b.name, e); } });
    afters.forEach(function (fn) { try { fn(); } catch (e) { console.warn("[kit] after", e); } });
    try { K.i18n.run(); } catch (e) { console.warn("[kit] i18n", e); }
  };
  var pending = false;
  K.schedule = function () { if (pending) return; pending = true; requestAnimationFrame(function () { pending = false; K.transform(); }); };
  // Runs the loop: while the page parses, and on every later DOM change (the storefront renders most sections
  // in the browser, and moving around the store swaps them without a reload). A brand that already has its own
  // loop can call EOKit.transform() itself instead of EOKit.start().
  K.start = function () {
    var early = new MutationObserver(K.schedule);
    early.observe(root, { childList: true, subtree: true });
    var go = function () {
      early.disconnect();
      K.transform();
      new MutationObserver(function (muts) {
        for (var i = 0; i < muts.length; i++) if (muts[i].addedNodes.length) { K.schedule(); return; }
      }).observe(document.body, { childList: true, subtree: true });
    };
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", go); else go();
  };
  var markReady = function () { K.ready = true; root.classList.add("kt-ready"); };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", markReady); else markReady();

  /* ---------- curtain: a full splash on the first load of a visit, a short one on later full loads ----------
     o.markup(quick) returns the inner HTML. o.main(page) returns a selector for the photo that matters on that
     page; the curtain lifts once it is decoded (or at o.max). o.origin is a selector inside the curtain the
     opening circle grows from. Skipped with reduced motion. Moving around the store never reloads the page,
     so neither version shows then. */
  K.curtain = function (o) {
    var seen = false;
    try { seen = sessionStorage.getItem("kt-splash") === "1"; sessionStorage.setItem("kt-splash", "1"); } catch (e) {}
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches || !document.body) return;
    var quick = seen;
    var el = K.el("div", (o.className || "kt-curtain") + (quick ? " quick" : ""), o.markup(quick));
    el.setAttribute("aria-hidden", "true");
    document.body.appendChild(el);
    root.classList.add("kt-loading");
    if (quick) root.classList.add("kt-quick");
    var t0 = performance.now(), done = 0;
    var step = function () { done++; el.style.setProperty("--p", (done / 2).toFixed(2)); };
    var fontsP = (document.fonts && document.fonts.ready ? document.fonts.ready : Promise.resolve()).then(function () { el.classList.add("fonts-in"); step(); });
    var sel = o.main ? o.main(K.page()) : "";
    var mainP = new Promise(function (res) {
      var tries = 0;
      (function look() {
        var img = sel && document.querySelector(sel);
        if (img) { (img.decode ? img.decode() : Promise.resolve()).catch(function () {}).then(res); return; }
        if (!sel && K.ready) return res();
        if (++tries > 60) return res();
        setTimeout(look, 50);
      })();
    }).then(step);
    var max = quick ? (o.quickMax || 2500) : (o.max || 3000), min = quick ? (o.quickMin || 300) : (o.min || 1700);
    Promise.race([Promise.all([fontsP, mainP]), new Promise(function (r) { setTimeout(r, max); })]).then(function () {
      setTimeout(function () {
        el.style.setProperty("--p", "1");
        var d = o.origin && el.querySelector(o.origin);
        if (d) { var b = d.getBoundingClientRect(); el.style.setProperty("--x", (b.left + b.width / 2) + "px"); el.style.setProperty("--y", (b.top + b.height / 2) + "px"); }
        root.classList.remove("kt-loading");
        el.classList.add("open");
        setTimeout(function () { el.remove(); }, quick ? 700 : 950);
      }, Math.max(0, min - (performance.now() - t0)));
    });
  };

  /* ---------- language switch: any [data-kt-setlang="ar|en"] button ----------
     It drives the storefront's own language menu, so the storefront keeps its cookie and reload logic. */
  document.addEventListener("click", function (e) {
    var b = e.target.closest && e.target.closest("[data-kt-setlang]");
    if (!b || b.getAttribute("aria-pressed") === "true") return;
    var to = b.getAttribute("data-kt-setlang");
    if (K.adapter && K.adapter.lang && K.adapter.lang.switchTo(to)) return;
    document.cookie = "lang=" + to + ";path=/;max-age=31536000";
    location.reload();
  });

  /* ---------- header and footer ----------
     render(data) returns an Element. data carries what the theme shows (offers, collections, footer columns)
     plus count, ar, alone (true on checkout) and langs (the language plugin is on). */
  K.header = function (render) {
    K.build("header", function () {
      var A = K.adapter, alone = K.checkout();
      var theme = alone ? null : A.header.find();
      if (alone ? document.getElementById("kt-alone-shell") : !theme || theme.classList.contains("kt-replaced")) return;
      var data;
      if (theme) { data = A.header.read(theme); K.cache("header", data); }
      else data = K.cache("header") || A.header.fallback();
      data.alone = alone; data.ar = K.isAr(); data.count = A.cart.count(); data.langs = alone || !!A.lang.button();
      var el = render(data);
      if (theme) { theme.parentElement.insertBefore(el, theme); K.replaced(theme); }
      else { el.id = "kt-alone-shell"; document.body.insertBefore(el, document.body.firstChild); root.classList.add("kt-alone"); }
      A.header.adopt(el);
    });
  };
  K.footer = function (render) {
    K.build("footer", function () {
      var A = K.adapter, alone = K.checkout();
      var f = alone ? null : A.footer.find();
      if (alone ? document.getElementById("kt-alone-foot") : !f || f.classList.contains("kt-replaced")) return;
      var data;
      if (f) { data = A.footer.read(f); K.cache("footer", data); }
      else data = K.cache("footer") || { cols: [], social: [], powered: true };
      data.alone = alone; data.ar = K.isAr();
      var el = render(data);
      el.setAttribute("data-kt", "footer");
      if (f) { f.parentElement.insertBefore(el, f); K.replaced(f); }
      else { el.id = "kt-alone-foot"; document.body.appendChild(el); }
    });
  };

  /* ---------- product lists (home grids, collections, search, related) ----------
     render(list) returns an Element. list: { kind: "grid"|"collection"|"related", title, cards, viewAll }.
     Each card: { slug, id, name, price, old, currency, imgs }. When the storefront adds cards ("load more"),
     the list is rendered again. */
  K.sections = function (render) {
    K.build("sections", function () {
      K.adapter.sections.find().forEach(function (list) {
        var el = render(list);
        if (!el) return;
        el.setAttribute("data-kt", "list");
        list.node.parentElement.insertBefore(el, list.node);
        K.replaced(list.node);
        var count = list.cards.length;
        new MutationObserver(function () {
          var fresh = K.adapter.sections.read(list.node);
          if (!fresh || fresh.cards.length === count) return;
          count = fresh.cards.length;
          var next = render(fresh);
          if (next) { next.setAttribute("data-kt", "list"); el.replaceWith(next); el = next; }
        }).observe(list.node, { childList: true, subtree: true });
      });
    });
  };

  /* ---------- product page ----------
     render(p) returns { crumbs, gallery, details, desc } (any of them, Elements). p: { slug, crumbs: {node, links},
     gallery: {node, srcs}, details: {node, name, price, old, currency}, desc: {node, html, text}, hide: [nodes] }.
     Each returned part replaces the matching theme part. The storefront's quantity and buy buttons stay. */
  K.product = function (render) {
    K.build("product", function () {
      var p = K.adapter.product.read();
      if (!p) return;
      var out = render(p) || {};
      ["crumbs", "gallery", "details", "desc"].forEach(function (k) {
        if (out[k] && p[k] && p[k].node) { out[k].setAttribute("data-kt", k); p[k].node.parentElement.insertBefore(out[k], p[k].node); K.replaced(p[k].node); }
      });
      (p.hide || []).forEach(K.replaced);
    });
  };

  /* ---------- small hooks on storefront parts (attributes only) ---------- */
  // cart drawer and checkout summary: lookup(name) returns a second name to show under it (CSS: [data-kt-alt]::after)
  K.cartNames = function (lookup) {
    K.after(function () {
      K.$$(K.adapter.cart.names).forEach(function (h) {
        if (h.hasAttribute("data-kt-alt")) return;
        var alt = lookup(K.txt(h));
        if (alt) h.setAttribute("data-kt-alt", alt);
      });
    });
  };
  // Store pages (/pages/...) written in Arabic, then English, in the dashboard's page editor: show the visitor's half.
  K.bilingualPages = function () {
    K.after(function () {
      var ed = document.querySelector(K.adapter.pages.content);
      if (!ed) return;
      var ar = K.isAr();
      Array.prototype.forEach.call(ed.children, function (el) {
        var t = el.textContent, hasAr = /[؀-ۿ]/.test(t), hasLat = /[A-Za-z]{3}/.test(t);
        if (!hasAr && !hasLat) return;
        el.classList.toggle("kt-other-lang", ar ? !hasAr : hasAr && !hasLat);
      });
    });
  };
  // Titles of store pages typed in one language: show another one through an attribute on the storefront's heading.
  K.pageTitles = function (map) {
    K.after(function () {
      var h = document.querySelector(K.adapter.pages.title);
      if (!h || h.hasAttribute("data-kt-title")) return;
      var t = map[K.lang()] && map[K.lang()][K.txt(h)];
      if (t) h.setAttribute("data-kt-title", t);
    });
  };
})();
