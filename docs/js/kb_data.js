/* Shared by kb_catalogue.js, kb_explorer.js and kb_stack.js: loads assets/kb/hub.json (written at build time by
   docs/overrides/hooks/kb_pages.py) once, indexes it, and holds the helpers the three views share.
   Why JavaScript: filtering the catalogue and following the Blueprint's chains need state in the browser.
   Every view mounts on generated Markdown that stays readable without JavaScript. */
(function () {
  "use strict";
  const ROOT = new URL("..", document.currentScript.src);   // this file is at <site>/js/
  let loading = null;

  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g,
    c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const slug = s => String(s).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");

  function index(D) {
    D.res = Object.fromEntries(D.resources.map(r => [r.id, r]));
    D.comp = Object.fromEntries(D.components.map(c => [c.id, c]));
    D.bb = Object.fromEntries(D.bbs.map(b => [b.id, b]));
    D.pilot = Object.fromEntries(D.pilots.map(p => [p.id, p]));
    D.hlcOf = r => [...new Set((r.c || []).map(c => D.comp[c].hlc))]
      .sort((a, b) => D.hlc.indexOf(a) - D.hlc.indexOf(b));
    D.recommended = new Set(D.components.flatMap(c => c.rec));
    D.label = id => (D.res[id] && D.res[id].t) || (D.pilot[id] && D.pilot[id].t) || D.labels[id] || id;
    D.href = id => {
      const u = (D.res[id] && D.res[id].u) || (D.comp[id] && D.comp[id].u) || (D.pilot[id] && D.pilot[id].u) || D.urls[id];
      return u == null ? null : new URL(u, ROOT).href;
    };
    D.link = (id, text) => {
      const h = D.href(id);
      return h ? `<a href="${esc(h)}">${esc(text || D.label(id))}</a>` : esc(text || D.label(id));
    };
    D.links = ids => (ids || []).map(id => D.link(id)).join(", ");
    return D;
  }

  // Adherence levels (Derived._adherence in scripts/kb/kblib.py): 0 not covered … 3 tested.
  const LEVEL_ICON = [
    '<svg class="kb-ico" viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="6.2" fill="none" stroke="var(--kb-missing)" stroke-width="1.4" stroke-dasharray="2.4 2"/></svg>',
    '<svg class="kb-ico" viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="6.2" fill="none" stroke="var(--kb-warn)" stroke-width="1.6"/><path d="M8 1.8a6.2 6.2 0 0 0 0 12.4z" fill="var(--kb-warn)"/></svg>',
    '<svg class="kb-ico" viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="6.2" fill="none" stroke="var(--kb-ok)" stroke-width="1.6"/><path d="M4.9 8.2l2.1 2.1 4.1-4.3" fill="none" stroke="var(--kb-ok)" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    '<svg class="kb-ico" viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="7" fill="var(--kb-ok)"/><path d="M4.6 8.3l2.2 2.2 4.6-4.8" fill="none" stroke="var(--md-default-bg-color)" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  ];
  const FAILED_ICON = '<svg class="kb-ico" viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="7" fill="var(--kb-bad)"/><path d="M8 4.2v4.6" stroke="var(--md-default-bg-color)" stroke-width="1.8" stroke-linecap="round"/><circle cx="8" cy="11.4" r="1.1" fill="var(--md-default-bg-color)"/></svg>';

  window.KB = {
    esc, slug, LEVEL_ICON, FAILED_ICON,
    site: path => new URL(path, ROOT).href,
    load() {
      if (!loading) {
        loading = fetch(new URL("assets/kb/hub.json", ROOT))
          .then(r => { if (!r.ok) throw new Error(`hub.json: ${r.status}`); return r.json(); })
          .then(index);
        loading.catch(() => { loading = null; });
      }
      return loading;
    },
    // Run a view on every page Material shows (instant navigation swaps pages without reloading scripts).
    mount(selector, render) {
      const run = () => document.querySelectorAll(selector).forEach(el => {
        if (el.dataset.kbMounted) return;
        el.dataset.kbMounted = "1";
        KB.load().then(D => render(el, D)).catch(err => { console.warn("Knowledge Base view:", err); });
      });
      if (window.document$) window.document$.subscribe(run); else document.addEventListener("DOMContentLoaded", run);
    },
    // Query-string state, so a filtered view can be linked and survives the back button.
    getParams: () => new URLSearchParams(location.search),
    setParams(params) {
      const q = params.toString();
      history.replaceState(history.state, "", location.pathname + (q ? "?" + q : "") + location.hash);
    },
    levelBadge(D, a) {   // a = [level, resources, results, failed] or undefined
      const level = a ? a[0] : 0;
      return `<span class="kb-pill">${a && a[3] ? FAILED_ICON : LEVEL_ICON[level]}${esc(D.levels[level])}${a && a[3] ? " · a test failed" : ""}</span>`;
    },
  };
})();
