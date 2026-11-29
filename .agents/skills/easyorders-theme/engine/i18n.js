/* Second-language layer.
   The storefront's language plugin translates only the storefront's own parts (cart, checkout, buy buttons) and
   sets <html lang dir>. It never translates merchant text, and the brand's markup is written in one language.
   So when the visitor's language differs from the one the brand wrote in, this walks the brand's markup and swaps
   every string it has a pair for. Unknown strings are left alone.

   EOKit.i18n.add(lang, pairs)      pairs: { "source text": "translation" }. Translations may hold <b>, <u>, <br>.
   EOKit.i18n.rule(lang, re, fn)    for strings with numbers or lists: fn(match) returns the translation.
   EOKit.i18n.roots(selector)       where to look (the brand's own markup only).
   EOKit.i18n.attrs([names])        more attributes to translate (aria-label, title, placeholder are built in).
   A map may also exist for the language the markup is written in: it fixes strings the merchant typed in the
   dashboard in the other language (page titles in the footer, for example).
   EOKit.t(text)                    one string, for code that builds text at run time.
   A string like "A · B · C" that has no pair as a whole is translated part by part, longest runs first. */
(function (K) {
  "use strict";
  var MAPS = {}, RULES = {}, ROOTS = [], SEP = " · ";
  var ATTRS = ["aria-label", "title", "placeholder", "data-pause", "data-play", "data-done"];
  var norm = function (s) { return String(s).replace(/<[^>]+>/g, "").replace(/\s+/g, " ").trim(); };

  function one(map, rules, s) {
    if (Object.prototype.hasOwnProperty.call(map, s)) return map[s];
    for (var i = 0; i < rules.length; i++) { var m = s.match(rules[i][0]); if (m) return rules[i][1](m, list); }
    return null;
  }
  var cur = { map: {}, rules: [] };
  function list(s) {
    var parts = s.split(SEP), out = [], i = 0;
    while (i < parts.length) {
      var hit = null, j;
      for (j = parts.length; j > i; j--) { hit = one(cur.map, cur.rules, parts.slice(i, j).join(SEP)); if (hit != null) break; }
      if (hit != null) { out.push(hit); i = j; } else { out.push(parts[i]); i++; }
    }
    return out.join(SEP);
  }
  function tr(s) {
    var n = norm(s);
    if (!n || /^[\d\s.,·:/+–-]*$/.test(n)) return null;
    var hit = one(cur.map, cur.rules, n);
    if (hit != null) return hit;
    if (n.indexOf(SEP) > 0) { var l = list(n); if (l !== n) return l; }
    return null;
  }
  // only <b>, <u>, <i>, <br> and plain spans inside: swapping the whole text cannot drop a styled block
  function inlineOnly(el) {
    var all = el.getElementsByTagName("*");
    for (var i = 0; i < all.length; i++) if (!/^(B|U|I|EM|STRONG|SMALL|BR|SPAN)$/.test(all[i].tagName) || (all[i].tagName === "SPAN" && all[i].className)) return false;
    return true;
  }
  function walk(el, sel) {
    if (el.nodeType === 3) { var t = tr(el.data); if (t != null && t.indexOf("<") < 0) el.data = t; return; }
    if (el.nodeType !== 1 || /^(SCRIPT|STYLE|svg|CODE)$/.test(el.tagName) || el.hasAttribute("data-kt-keep")) return;
    for (var a = 0; a < ATTRS.length; a++) { var v = el.getAttribute(ATTRS[a]); if (v) { var tv = tr(v); if (tv != null) el.setAttribute(ATTRS[a], tv); } }
    if (el.children.length && el.children.length < 4 && inlineOnly(el)) {
      var whole = tr(el.textContent);
      if (whole != null) { if (whole.indexOf("<") >= 0) el.innerHTML = whole; else el.textContent = whole; return; }
    }
    for (var c = el.firstChild; c; c = c.nextSibling) walk(c, sel);
  }

  K.i18n = {
    add: function (lang, pairs) { var m = MAPS[lang] || (MAPS[lang] = {}); for (var k in pairs) m[norm(k)] = pairs[k]; },
    rule: function (lang, re, fn) { (RULES[lang] || (RULES[lang] = [])).push([re, fn]); },
    roots: function (sel) { ROOTS.push(sel); },
    attrs: function (list) { ATTRS = ATTRS.concat(list); },
    separator: function (s) { SEP = s; },
    run: function () {
      var lang = K.lang();
      // a map for the source language is allowed too: it fixes strings typed in the dashboard in another language
      if (!MAPS[lang] || !ROOTS.length) return;
      cur = { map: MAPS[lang], rules: RULES[lang] || [] };
      var sel = ROOTS.join(", "), roots = document.querySelectorAll(sel);
      for (var i = 0; i < roots.length; i++) if (!roots[i].parentElement.closest(sel)) walk(roots[i], sel);
    }
  };
  K.t = function (s) {
    var lang = K.lang();
    if (!MAPS[lang]) return s;
    cur = { map: MAPS[lang], rules: RULES[lang] || [] };
    var t = tr(s);
    return t == null ? s : t;
  };
})(window.EOKit);
