// Pentecost Box UI translations. Plain JavaScript, nothing loaded from the internet.
// Order: ?lang= in the address, then the language saved on the box (operator screens), then the browser/phone language,
// then English. On the listener page nothing is stored on the phone; it only uses ?lang= and the phone language.
(() => {
  "use strict";
  const RTL = new Set(["ar", "fa", "he", "ur"]);
  const cache = {};
  const I = { lang: "en", dict: {}, en: {}, available: [] };

  async function load(code) {
    if (cache[code]) return cache[code];
    try {
      const r = await fetch(`/static/locales/${encodeURIComponent(code)}.json`, { cache: "no-cache" });
      cache[code] = r.ok ? await r.json() : null;
    } catch (e) { cache[code] = null; }
    return cache[code];
  }

  function normalize(code, avail) {
    if (!code) return "";
    const c = code.replace("_", "-");
    const hit = avail.find((a) => a.toLowerCase() === c.toLowerCase());
    if (hit) return hit;
    const base = c.split("-")[0].toLowerCase();
    if (base === "pt") return avail.includes("pt-BR") ? "pt-BR" : "";
    if (base === "zh") return avail.includes("zh-Hans") ? "zh-Hans" : "";
    return avail.find((a) => a.toLowerCase() === base) || "";
  }

  function t(key, vars) {
    let s = (I.dict && I.dict[key] != null) ? I.dict[key] : (I.en[key] != null ? I.en[key] : null);
    if (s == null) return key;
    if (vars) for (const k of Object.keys(vars)) s = s.split("{" + k + "}").join(String(vars[k]));
    return s;
  }

  function apply(root) {
    root = root || document;
    root.querySelectorAll("[data-i18n]").forEach((el) => { el.textContent = t(el.getAttribute("data-i18n")); });
    for (const a of ["placeholder", "title", "aria-label", "alt"]) {
      root.querySelectorAll(`[data-i18n-${a}]`).forEach((el) => el.setAttribute(a, t(el.getAttribute(`data-i18n-${a}`))));
    }
    const base = I.lang.split("-")[0];
    document.documentElement.lang = I.lang;
    document.documentElement.dir = RTL.has(base) ? "rtl" : "ltr";
  }

  async function init(opts) {
    opts = opts || {};
    const en = await load("en");
    I.en = (en && en.strings) || {};
    I.available = (en && en._meta && en._meta.available) || ["en"];
    const q = new URLSearchParams(location.search).get("lang");
    const navs = (navigator.languages && navigator.languages.length ? navigator.languages : [navigator.language || "en"]);
    let pick = normalize(q, I.available);
    if (!pick && opts.saved) pick = normalize(opts.saved, I.available);
    if (!pick) for (const n of navs) { pick = normalize(n, I.available); if (pick) break; }
    I.lang = pick || "en";
    const d = I.lang === "en" ? en : await load(I.lang);
    I.dict = (d && d.strings) || {};
    apply();
    return I.lang;
  }

  window.PBI18N = I;
  window.t = t;
  I.t = t; I.apply = apply; I.init = init; I.normalize = normalize; I.load = load;
})();
