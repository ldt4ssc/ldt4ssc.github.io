/* The resource catalogue on the Technical and Non-technical Resources pages: cards with filters, drawn from
   assets/kb/hub.json into <div class="kb-catalogue" data-audience="…"> (marker <!-- kb:catalogue --> in the page).
   Why JavaScript: filtering ~300 resources by several facets at once; a static page would hold them all, and
   was slow. Each card links to the resource's own page. The filter state is kept in the query string. */
(function () {
  "use strict";
  const { esc, slug } = KB;
  const PAGE = 48;
  // MIM colours, as on the earlier resource cards.
  const MIM = { "mim:mim0": "#d1589f", "mim:mim1": "#f58122", "mim:mim2": "#facd0f", "mim:mim3": "#88b25b",
    "mim:mim4": "#f3888e", "mim:mim5": "#d398c5", "mim:mim6": "#566cb4", "mim:mim7": "#deae7e", "mim:mim8": "#c0b3a9" };
  const MULTI = ["layer", "role", "mim", "ws"];
  const SINGLE = ["bb", "comp", "type", "pilot", "rec", "sort", "q"];
  // The Blueprint's mark: a green check, on cards and on the filter that keeps only what the Blueprint names.
  const CHECK = '<svg viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="7.5" fill="currentColor"/><path d="M4.6 8.3l2.2 2.2 4.6-4.8" fill="none" stroke="#fff" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/></svg>';

  function render(el, D) {
    const audience = el.dataset.audience || "technical";
    const all = D.resources.filter(r => (r.au || []).includes(audience));
    const count = key => { const n = {}; all.forEach(r => values(r, key).forEach(v => { n[v] = (n[v] || 0) + 1; })); return n; };
    const values = (r, key) => ({ layer: D.hlcOf(r), role: [r.ro], mim: r.mim || [], ws: r.ws || [], bb: r.bb || [],
      comp: r.c || [], type: r.ty || [], pilot: r.p || [] }[key] || []);
    const state = {};
    const params = KB.getParams();
    MULTI.forEach(k => { state[k] = new Set((params.get(k) || "").split(",").filter(Boolean)); });
    SINGLE.forEach(k => { state[k] = params.get(k) || ""; });
    let shown = PAGE;

    const chips = (key, ids, label = id => D.label(id)) => ids.map(id =>
      `<button type="button" class="kb-chip" data-f="${key}" data-v="${esc(id)}" aria-pressed="${state[key].has(id)}"` +
      (key === "layer" ? ` style="--kb-c:var(--kb-hlc-${slug(id)})"` : "") + `>${esc(label(id))}<small>${count(key)[id] || 0}</small></button>`).join("");
    const options = (key, ids, label = id => D.label(id)) => ids.map(id =>
      `<option value="${esc(id)}"${state[key] === id ? " selected" : ""}>${esc(label(id))} (${count(key)[id] || 0})</option>`).join("");
    const present = key => Object.keys(count(key));
    const byLabel = ids => ids.sort((a, b) => D.label(a).localeCompare(D.label(b)));
    const group = (title, body) => body ? `<div class="kb-filter"><span class="kb-filter__label">${title}</span><div class="kb-chips">${body}</div></div>` : "";
    const select = (key, title, body) => body ? `<label class="kb-select"><span>${title}</span><select data-f="${key}"><option value="">All</option>${body}</select></label>` : "";

    const bbOpts = D.pillars.map(p => {
      const ids = byLabel(present("bb").filter(b => b === p || (D.bb[b] && D.bb[b].pillar === p)));
      return ids.length ? `<optgroup label="${esc(D.label(p))}">${options("bb", ids)}</optgroup>` : "";
    }).join("") + options("bb", byLabel(present("bb").filter(b => !D.bb[b] && !D.pillars.includes(b))));
    const compOpts = D.hlc.map(h => {
      const ids = byLabel(present("comp").filter(c => D.comp[c].hlc === h));
      return ids.length ? `<optgroup label="${esc(h)}">${options("comp", ids)}</optgroup>` : "";
    }).join("");

    el.innerHTML = `<div class="kb-cat">
      <div class="kb-filters">
        <input type="search" class="kb-search" placeholder="Search titles, descriptions and publishers" value="${esc(state.q)}" aria-label="Search">
        <details class="kb-filters__more"${matchMedia("(min-width: 60em)").matches ? " open" : ""}><summary>Filters</summary><div class="kb-filters__body">
        ${group("Blueprint layer", chips("layer", D.hlc.filter(h => count("layer")[h])))}
        ${group("Role", chips("role", ["role:methodology", "role:standard", "role:tool", "role:test"].filter(r => count("role")[r])))}
        ${group("MIM", chips("mim", present("mim").sort(), id => D.label(id).split(" ")[0]))}
        ${group("Work strand", chips("ws", present("ws").sort(), id => D.label(id).split(" ")[0]))}
        <div class="kb-selects">
          ${select("bb", "Building block", bbOpts)}${select("comp", "Component", compOpts)}
          ${select("type", "Type (EIRA)", options("type", byLabel(present("type"))))}${select("pilot", "Used by pilot", options("pilot", byLabel(present("pilot"))))}
        </div>
        <div class="kb-filter kb-filter--inline"><span class="kb-filter__label">Blueprint</span><div class="kb-chips">
          <button type="button" class="kb-bpmark kb-bpmark--toggle" data-toggle="rec" aria-pressed="${!!state.rec}"
            title="Only what the Blueprint recommends (standards) or lists as an example (tools)">${CHECK}In the Blueprint</button></div></div>
        </div></details>
      </div>
      <div class="kb-results"><p class="kb-count" aria-live="polite"></p>
        <label class="kb-select kb-select--inline"><span>Sort by</span><select data-f="sort"><option value="">Title</option>
          <option value="type"${state.sort === "type" ? " selected" : ""}>Type (EIRA)</option><option value="layer"${state.sort === "layer" ? " selected" : ""}>Blueprint layer</option></select></label></div>
      <div class="kb-cards"></div>
      <p class="kb-more"></p>
    </div>`;

    const matches = r => MULTI.every(k => !state[k].size || values(r, k).some(v => state[k].has(v))) &&
      ["bb", "comp", "type", "pilot"].every(k => !state[k] || values(r, k).includes(state[k])) &&
      (!state.rec || D.recommended.has(r.id) || (r.bl || []).length) &&
      (!state.q || [r.t, r.d, (r.pub || []).map(D.label).join(" ")].join(" ").toLowerCase().includes(state.q.toLowerCase()));
    const sorters = {
      "": (a, b) => a.t.localeCompare(b.t),
      type: (a, b) => D.label((a.ty || [""])[0]).localeCompare(D.label((b.ty || [""])[0])) || a.t.localeCompare(b.t),
      layer: (a, b) => ((D.hlc.indexOf(D.hlcOf(a)[0]) + 1) || 99) - ((D.hlc.indexOf(D.hlcOf(b)[0]) + 1) || 99) || a.t.localeCompare(b.t),
    };

    function card(r) {
      const layers = D.hlcOf(r);
      // One badge style for everything on a card: layer, role, type, and what the Blueprint says. Clicking one filters.
      const badge = (key, id, text, cls, style) => `<button type="button" class="kb-badge kb-badge--${cls}" data-f="${key}" data-v="${esc(id)}"` +
        `${style ? ` style="${style}"` : ""} title="${esc(D.label(id))}">${esc(text || D.label(id))}</button>`;
      const shortType = id => D.label(id).replace(/\s*\([^)]*\)\s*$/, "");   // "Data Persistence (ApplicationComponent)" → "Data Persistence"
      const badges = layers.map(h => badge("layer", h, h, "layer", `--kb-c:var(--kb-hlc-${slug(h)})`))
        .concat(r.ro ? [badge("role", r.ro, null, "role")] : [], (r.ty || []).map(t => badge("type", t, "EIRA: " + shortType(t), "type")));
      const bp = [];
      if (D.recommended.has(r.id)) bp.push("recommends it");
      if ((r.bl || []).length) bp.push(`lists it, ${r.bl.map(t => "§" + D.bpt[t][0]).join(", ")}`);
      // Not a filter: a mark, a green check, that the Blueprint recommends or lists it (the details on hover).
      const mark = bp.length ? `<p class="kb-bpmark" title="The LDT4SSC Interoperability Blueprint ${esc(bp.join(" and "))}">` +
        CHECK +
        `In the Blueprint<span class="kb-bpmark__how">${D.recommended.has(r.id) ? " · recommended" : ""}</span></p>` : "";
      const meta = [];
      if ((r.c || []).length && r.c.length < 6) meta.push(["Components", D.links(r.c)]);
      if ((r.pub || []).length) meta.push(["Publisher", D.links(r.pub)]);
      if ((r.p || []).length) meta.push(["Used by", D.links(r.p)]);
      return `<article class="kb-card"${layers.length ? ` style="--kb-c:var(--kb-hlc-${slug(layers[0])})"` : ""}>
        <div class="kb-card__head"><a class="kb-card__title" href="${esc(D.href(r.id))}">${esc(r.t)}</a>
          <span class="kb-dots">${(r.mim || []).map(m => `<span class="kb-dot" style="background:${MIM[m] || "#999"}" title="${esc(D.label(m))}"></span>`).join("")}</span></div>
        ${mark}<div class="kb-card__badges">${badges.join("")}</div>
        <p class="kb-card__desc">${esc(r.d || "")}</p>
        ${meta.length ? `<dl class="kb-card__meta">${meta.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join("")}</dl>` : ""}
        <div class="kb-card__links">${r.lp ? `<a href="${esc(r.lp)}" target="_blank" rel="noopener">${r.run ? "Run online" : "Website"} ↗</a>` : ""}${r.repo ? `<a href="${esc(r.repo)}" target="_blank" rel="noopener">Source ↗</a>` : ""}<a href="${esc(D.href(r.id))}">Details →</a></div>
      </article>`;
    }

    function update() {
      const list = all.filter(matches).sort(sorters[state.sort] || sorters[""]);
      const active = MULTI.reduce((n, k) => n + state[k].size, 0) + ["bb", "comp", "type", "pilot", "rec", "q"].filter(k => state[k]).length;
      el.querySelector(".kb-count").innerHTML = `Showing <strong>${list.length}</strong> of ${all.length} resources` +
        (active ? ` · <button type="button" class="kb-linkbtn" data-clear>Clear ${active} filter${active > 1 ? "s" : ""}</button>` : "");
      el.querySelector(".kb-cards").innerHTML = list.slice(0, shown).map(card).join("") ||
        '<p class="kb-empty">No resource matches these filters.</p>';
      el.querySelector(".kb-more").innerHTML = list.length > shown ? `<button type="button" class="md-button" data-more>Show all ${list.length}</button>` : "";
      el.querySelectorAll(".kb-filters .kb-chip").forEach(b => b.setAttribute("aria-pressed", state[b.dataset.f].has(b.dataset.v)));
      el.querySelector("[data-toggle=rec]").setAttribute("aria-pressed", String(!!state.rec));
      const p = new URLSearchParams();
      MULTI.forEach(k => state[k].size && p.set(k, [...state[k]].join(",")));
      SINGLE.forEach(k => state[k] && p.set(k, state[k]));
      KB.setParams(p);
    }

    el.addEventListener("click", e => {
      const t = e.target.closest("button");
      if (!t) return;
      if (t.dataset.more !== undefined) { shown = Infinity; update(); return; }
      if (t.dataset.toggle === "rec") { state.rec = state.rec ? "" : "1"; shown = PAGE; update(); return; }
      if (t.dataset.clear !== undefined) {
        MULTI.forEach(k => state[k].clear()); ["bb", "comp", "type", "pilot", "rec", "q"].forEach(k => { state[k] = ""; });
        el.querySelectorAll(".kb-filters select").forEach(s => { if (s.dataset.f !== "sort") s.value = ""; });
        el.querySelector(".kb-search").value = "";
      } else if (MULTI.includes(t.dataset.f)) {
        const s = state[t.dataset.f];
        s.has(t.dataset.v) && t.closest(".kb-filters") ? s.delete(t.dataset.v) : s.add(t.dataset.v);
      } else if (t.dataset.f) {   // a type badge on a card
        state[t.dataset.f] = t.dataset.v;
        const sel = el.querySelector(`select[data-f="${t.dataset.f}"]`); if (sel) sel.value = t.dataset.v;
      } else return;
      shown = PAGE; update();
      if (t.closest(".kb-card")) el.scrollIntoView({ behavior: "smooth", block: "start" });
    });
    el.addEventListener("change", e => {
      const f = e.target.dataset.f;
      if (!f) return;
      state[f] = e.target.type === "checkbox" ? (e.target.checked ? "1" : "") : e.target.value;
      shown = PAGE; update();
    });
    let timer;
    el.querySelector(".kb-search").addEventListener("input", e => {
      clearTimeout(timer);
      timer = setTimeout(() => { state.q = e.target.value.trim(); shown = PAGE; update(); }, 150);
    });
    update();
  }

  KB.mount(".kb-catalogue", render);
})();
