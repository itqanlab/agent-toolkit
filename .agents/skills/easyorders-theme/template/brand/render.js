/* Starter brand pack: render functions. Copied into a store project by scripts/new.mjs, then made the store's own.
   Everything here is the brand's markup; the engine (EOKit) decides where it goes. Keep class names with the
   brand's own prefix (here "b-") so they never clash with the theme. Write the text in one language and add
   the other language's pairs to copy.<lang>.json. */
(function (K) {
  "use strict";
  var esc = K.esc, fmt = K.fmt;
  var BRAND = { name: "ACME", mark: '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9" fill="currentColor"/></svg>' };
  var NAV = [{ name: "Shop", href: "/collections" }, { name: "About", href: "/pages/about" }];

  /* curtain: the brand mark on the brand colour, until the page's main photo is ready */
  K.curtain({
    markup: function () { return '<div class="b-curtain-mark">' + BRAND.mark + "<span>" + BRAND.name + "</span></div>"; },
    main: function (page) { return { home: ".b-hero img", product: ".b-gal-slide img", collection: ".b-card img" }[page] || ""; },
    origin: ".b-curtain-mark svg"
  });

  K.header(function (d) {
    var pill = d.langs ? '<div class="b-lang" role="group" aria-label="Language"><button type="button" data-kt-setlang="en" aria-pressed="' + !d.ar + '">EN</button><button type="button" data-kt-setlang="ar" aria-pressed="' + d.ar + '" lang="ar">عربي</button></div>' : "";
    var links = NAV.concat(d.cats.slice(0, 4));
    return K.el("div", "b-shell",
      (d.items.length ? '<div class="b-annc"><p>' + d.items[0] + "</p></div>" : "") +
      '<header class="b-hdr"><a class="b-brand" href="/">' + BRAND.mark + "<b>" + BRAND.name + "</b></a>" +
      '<nav class="b-nav" aria-label="Main">' + links.map(function (l) { return '<a href="' + esc(l.href) + '">' + esc(l.name) + "</a>"; }).join("") + "</nav>" +
      '<div class="b-tools">' + pill + '<a class="b-icon" href="/search" aria-label="Search">⌕</a>' +
      '<button type="button" class="b-bag" data-kt-bag aria-label="Bag" onclick="this.dispatchEvent(new CustomEvent(\'cart-click\',{bubbles:true}))">Bag <span>' + d.count + "</span></button></div></header>");
  });

  K.footer(function (d) {
    return K.el("footer", "b-foot", '<div class="b-wrap"><div class="b-foot-cols">' +
      d.cols.map(function (c) { return '<nav aria-label="' + esc(c.h) + '"><h3>' + esc(c.h) + "</h3>" + c.links.map(function (l) { return '<a href="' + esc(l.href) + '">' + esc(l.name) + "</a>"; }).join("") + "</nav>"; }).join("") +
      '</div><p class="b-foot-end">© ' + new Date().getFullYear() + " " + BRAND.name + "</p></div>");
  });

  function card(c) {
    return '<article class="b-card"><a href="/products/' + esc(c.slug) + '"><img src="' + esc(c.imgs[0] || "") + '" alt="' + esc(c.name) + '" loading="lazy" decoding="async"></a>' +
      '<a class="b-card-name" href="/products/' + esc(c.slug) + '">' + esc(c.name) + "</a>" +
      '<p class="b-price">' + fmt(c.price) + " <small>" + esc(c.currency) + "</small></p>" +
      (c.id ? '<button type="button" class="b-btn" onclick="event.preventDefault();this.dispatchEvent(new CustomEvent(\'quick-add\',{bubbles:true,detail:{productId:\'' + esc(c.id) + '\'}}))">Add to bag</button>' : "") + "</article>";
  }
  K.sections(function (list) {
    return K.el("section", "b-list b-list-" + list.kind, '<div class="b-wrap"><h2>' + esc(list.title || "Products") + '</h2><div class="b-grid">' + list.cards.map(card).join("") + "</div></div>");
  });

  // product page: swipe gallery, then name and price beside it; the storefront's buy buttons follow untouched
  K.product(function (p) {
    var out = {};
    if (p.gallery) out.gallery = K.el("div", "b-gallery", '<div class="b-gal-track" tabindex="0">' + p.gallery.srcs.map(function (s, i) {
      return '<figure class="b-gal-slide"><img src="' + esc(s) + '" alt="" ' + (i ? 'loading="lazy"' : 'fetchpriority="high"') + "></figure>";
    }).join("") + "</div>");
    if (p.details) out.details = K.el("div", "b-pd", "<h1>" + esc(p.details.name) + '</h1><p class="b-price">' + fmt(p.details.price) + " <small>" + esc(p.details.currency) + "</small></p>");
    return out;
  });

  K.bilingualPages();
  K.i18n.roots("[data-kt]");
  K.start();
})(window.EOKit);
