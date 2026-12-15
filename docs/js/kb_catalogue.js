/* The resource catalogue on the Technical and Non-technical Resources pages: cards with filters, drawn from
   assets/kb/hub.json into <div class="kb-catalogue" data-audience="…"> (marker <!-- kb:catalogue --> in the page).
   Why JavaScript: filtering ~300 resources by several facets at once; a static page would hold them all, and
   was slow. Each card links to the resource's own page. The filter state is kept in the query string.
   Both pages filter by kind (what a resource is) and by methodology stage. The technical page adds the Blueprint's
   layers, MIMs, components and EIRA types; the non-technical page instead shows the Blueprint's non-technical
   pillars as a board of building blocks, and whether a resource comes from LDT4SSC or from the ecosystem. */
(function () {
  "use strict";
  const { esc, slug } = KB;
  const PAGE = 48;
  // MIM colours, as on the earlier resource cards.
  const MIM = { "mim:mim0": "#d1589f", "mim:mim1": "#f58122", "mim:mim2": "#facd0f", "mim:mim3": "#88b25b",
    "mim:mim4": "#f3888e", "mim:mim5": "#d398c5", "mim:mim6": "#566cb4", "mim:mim7": "#deae7e", "mim:mim8": "#c0b3a9" };
  const MULTI = ["layer", "mim", "ws", "st"];
  const SINGLE = ["kind", "bb", "comp", "type", "pilot", "src", "rec", "sort", "q"];
  const FILTERS = SINGLE.filter(k => k !== "sort");
  const LDT4SSC = "agent:ldt4ssc";
  const CROSS = "cross";   // the board's tile for resources in no non-technical building block
  // The Blueprint's mark: a green check, on cards and on the filter that keeps only what the Blueprint names.
  const CHECK = '<svg viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="7.5" fill="currentColor"/><path d="M4.6 8.3l2.2 2.2 4.6-4.8" fill="none" stroke="#fff" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/></svg>';

  function render(el, D) {
    const audience = el.dataset.audience || "technical";
    const nt = audience === "non-technical";
    const all = D.resources.filter(r => (r.au || []).includes(audience));
    // Kinds: each narrower kind's top kind, their order in the list, and their definitions.
    const top = {}, order = {}, def = {};
    (D.kinds || []).forEach(k => {
      [k.id, ...k.n].forEach(id => { top[id] = k.id; order[id] = Object.keys(order).length; });
      def[k.id] = k.def;
    });
    const ntBbs = new Set(D.bbs.filter(b => (D.ntpillars || []).includes(b.pillar)).map(b => b.id));
    const kindOf = r => (r.k || []).flatMap(k => [k, top[k]]);
    const values = (r, key) => ({ layer: D.hlcOf(r), mim: r.mim || [], ws: r.ws || [], st: r.st || [], kind: kindOf(r),
      bb: nt ? ((r.bb || []).filter(b => ntBbs.has(b)).length ? r.bb.filter(b => ntBbs.has(b)) : [CROSS]) : r.bb || [],
      comp: r.c || [], type: r.ty || [], pilot: r.p || [],
      src: [(r.pub || []).includes(LDT4SSC) ? "ldt4ssc" : "eco"] }[key] || []);
    const counts = {};
    const count = key => counts[key] || (counts[key] = all.reduce((n, r) => {
      new Set(values(r, key)).forEach(v => { n[v] = (n[v] || 0) + 1; }); return n; }, {}));
    const state = {};
    const params = KB.getParams();
    MULTI.forEach(k => { state[k] = new Set((params.get(k) || "").split(",").filter(Boolean)); });
    SINGLE.forEach(k => { state[k] = params.get(k) || ""; });
    let shown = PAGE;

    // A label that takes the width of its bold self from the start, so a chip, step or switch that turns bold once
    // chosen keeps its size, and nothing after it moves.
    const steady = text => `<span class="kb-steady" data-text="${esc(text)}">${esc(text)}</span>`;
    const chip = (key, id, text, extra = "", lead = "", tail = "") =>
      `<button type="button" class="kb-chip" data-f="${key}" data-v="${esc(id)}"${extra}>${lead}${steady(text)}<small>${count(key)[id] || 0}</small>${tail}</button>`;
    const chips = (key, ids, label = id => D.label(id)) => ids.map(id =>
      key === "layer" ? chip(key, id, label(id), ` style="--kb-c:var(--kb-hlc-${slug(id)})"`) :
      // MIMs in the colours of the dots on the cards, with their full name on hover.
      key === "mim" ? chip(key, id, label(id), ` style="--kb-c:${MIM[id] || "#999"}" title="${esc(D.label(id))}"`) :
      chip(key, id, label(id))).join("");
    const options = (key, ids, label = id => D.label(id)) => ids.map(id =>
      `<option value="${esc(id)}"${state[key] === id ? " selected" : ""}>${esc(label(id))} (${count(key)[id] || 0})</option>`).join("");
    const present = key => Object.keys(count(key));
    const byLabel = ids => ids.sort((a, b) => D.label(a).localeCompare(D.label(b)));
    const group = (title, body, cls = "") => body ? `<div class="kb-filter${cls}"><span class="kb-filter__label">${title}</span><div class="kb-chips">${body}</div></div>` : "";
    const select = (key, title, body) => body ? `<label class="kb-select"><span>${title}</span><select data-f="${key}"><option value="">All</option>${body}</select></label>` : "";

    // Kind: the top kinds. One with narrower kinds carries a caret; once chosen (it, or a narrower kind under it),
    // its chip becomes a tab over a drawer that holds its narrower kinds. The drawer opens under the line of chips
    // the tab is on (placeDrawer), so that no chip moves but those on the lines below. Drawn again on each update.
    const kindTops = (D.kinds || []).map(k => k.id).filter(id => count("kind")[id]);
    const narrower = id => (D.kinds.find(x => x.id === id) || { n: [] }).n.filter(n => count("kind")[n]);
    const kindChips = () => {
      let drawer = "";
      const chipsHtml = kindTops.map(id => {
        const subs = narrower(id), open = subs.length > 0 && top[state.kind] === id;
        if (open) drawer = `<div class="kb-drawer" role="group" aria-label="${esc(D.label(id))}">${subs.map(n =>
          chip("kind", n, D.label(n), ` data-sub="1" title="${esc(D.label(n))}"`)).join("")}</div>`;
        return chip("kind", id, D.label(id), ` title="${esc(def[id] || "")}"` + (subs.length ? ` aria-expanded="${open}"` : ""),
          subs.length ? '<span class="kb-caret" aria-hidden="true"></span>' : "");
      }).join("");
      return chipsHtml + drawer;
    };
    // The drawer goes after the last chip on its tab's line. Then one outline is drawn around the tab and the drawer
    // together, as a single SVG path measured from where they are: one line, so nothing to line up at any zoom. Its
    // top runs along the bottom edge of the chips on the tab's line, covering their own.
    const placeDrawer = () => {
      const box = el.querySelector("[data-kinds]"), tab = box && box.querySelector('[aria-expanded="true"]'), drawer = box && box.querySelector(".kb-drawer");
      const old = box && box.querySelector(".kb-outline");
      if (old) old.remove();
      if (!tab || !drawer || !box.offsetParent) return;
      box.appendChild(drawer);   // at the end first, so the lines of chips are measured without it
      let last = tab;
      box.querySelectorAll(":scope > .kb-chip").forEach(c => { if (c.offsetTop === tab.offsetTop) last = c; });
      last.after(drawer);
      const o = box.getBoundingClientRect(), tr = tab.getBoundingClientRect(), dr = drawer.getBoundingClientRect();
      const w = 1, h = w / 2;                     // the chips' own border: 1px, centred 0.5px in
      const x0 = dr.left - o.left + h, x1 = dr.right - o.left - h, yb = dr.bottom - o.top - h;
      const y = tr.bottom - o.top - h;            // the line the chips on the tab's line end on
      let tx0 = tr.left - o.left + h, tx1 = tr.right - o.left - h;
      const ty = tr.top - o.top + h, r = Math.min(8, (yb - y) / 2), rt = Math.min(9, (y - ty) / 2);
      // A tab at an end of its line runs straight into the drawer's side; one near an end gets a corner that fits.
      const flushL = tx0 - x0 < 2, flushR = x1 - tx1 < 2;
      if (flushL) tx0 = x0;
      if (flushR) tx1 = x1;
      const rl = Math.min(r, tx0 - x0), rr = Math.min(r, x1 - tx1);
      const f = n => n.toFixed(2);
      const d = [flushL ? `M${f(x0)} ${f(ty + rt)}` : `M${f(x0)} ${f(y + rl)} Q${f(x0)} ${f(y)} ${f(x0 + rl)} ${f(y)} L${f(tx0)} ${f(y)} L${f(tx0)} ${f(ty + rt)}`,
        `Q${f(tx0)} ${f(ty)} ${f(tx0 + rt)} ${f(ty)} L${f(tx1 - rt)} ${f(ty)} Q${f(tx1)} ${f(ty)} ${f(tx1)} ${f(ty + rt)}`,
        flushR ? "" : `L${f(tx1)} ${f(y)} L${f(x1 - rr)} ${f(y)} Q${f(x1)} ${f(y)} ${f(x1)} ${f(y + rr)}`,
        `L${f(x1)} ${f(yb - r)} Q${f(x1)} ${f(yb)} ${f(x1 - r)} ${f(yb)} L${f(x0 + r)} ${f(yb)} Q${f(x0)} ${f(yb)} ${f(x0)} ${f(yb - r)} Z`].join(" ");
      drawer.classList.toggle("kb-drawer--flushl", flushL);
      drawer.classList.toggle("kb-drawer--flushr", flushR);
      box.insertAdjacentHTML("beforeend", `<svg class="kb-outline" aria-hidden="true" width="${f(o.width)}" height="${f(o.height)}"` +
        ` viewBox="0 0 ${f(o.width)} ${f(o.height)}"><path d="${d}" stroke-width="${w}"/></svg>`);
    };
    // Stage: the methodology's four steps, in order and in its colours. Shown once a quarter of the page's
    // resources have stages, so that a handful (the technical stages are still being confirmed) does not mislead.
    const stageBar = all.filter(r => (r.st || []).length).length >= all.length / 4 ? `<div class="kb-filter"><span class="kb-filter__label">Stage</span>
      <div class="kb-stepbar" role="group" aria-label="Methodology stage">${D.stages.map(s =>
        `<button type="button" class="kb-stage" data-f="st" data-v="${s}" style="--kb-c:var(--kb-${slug(s)})">${steady(D.label(s))}<small>${count("st")[s] || 0}</small></button>`).join("")}</div></div>` : "";

    const bbOpts = D.pillars.map(p => {
      const ids = byLabel(present("bb").filter(b => b === p || (D.bb[b] && D.bb[b].pillar === p)));
      return ids.length ? `<optgroup label="${esc(D.label(p))}">${options("bb", ids)}</optgroup>` : "";
    }).join("") + options("bb", byLabel(present("bb").filter(b => !D.bb[b] && !D.pillars.includes(b))));
    const compOpts = D.hlc.map(h => {
      const ids = byLabel(present("comp").filter(c => D.comp[c].hlc === h));
      return ids.length ? `<optgroup label="${esc(h)}">${options("comp", ids)}</optgroup>` : "";
    }).join("");
    const selects = (nt ? "" : select("bb", "Building block", bbOpts) + select("comp", "Component", compOpts) +
      select("type", "Type (EIRA)", options("type", byLabel(present("type"))))) + select("pilot", "Used by pilot", options("pilot", byLabel(present("pilot"))));
    const anyBp = all.some(r => D.recommended.has(r.id) || (r.bl || []).length);

    // The non-technical pillars of the Blueprint, as a board: a column per pillar, a tile per building block,
    // empty ones too, and a row for the resources that cut across them.
    const tile = (id, label) => `<button type="button" class="kb-bbtile${count("bb")[id] ? "" : " kb-bbtile--empty"}" data-f="bb" data-v="${esc(id)}"` +
      `${id !== CROSS && D.bb[id] ? ` title="${esc(D.bb[id].def)}"` : ""}><span>${esc(label)}</span><small>${count("bb")[id] || 0}</small></button>`;
    const board = nt ? `<div class="kb-ntboard" role="group" aria-label="Building blocks of the Blueprint">
      ${(D.ntpillars || []).map(p => `<div class="kb-ntboard__col"><p class="kb-ntboard__pillar">${esc(D.label(p))}</p>
        ${byLabel(D.bbs.filter(b => b.pillar === p).map(b => b.id)).map(b => tile(b, D.label(b))).join("")}</div>`).join("")}
      <div class="kb-ntboard__cross">${tile(CROSS, "Cross-cutting: across pillars")}</div></div>` : "";
    const srcSwitch = nt ? `<div class="kb-filter kb-filter--inline"><span class="kb-filter__label">From</span><div class="kb-seg" role="group">
      ${[["", "All"], ["ldt4ssc", "LDT4SSC"], ["eco", "The ecosystem"]].map(([v, t]) =>
        `<button type="button" class="kb-seg__btn" data-f="src" data-v="${v}">${steady(t)}${v ? `<small>${count("src")[v] || 0}</small>` : ""}</button>`).join("")}</div></div>` : "";

    el.innerHTML = `<div class="kb-cat${nt ? " kb-cat--nt" : ""}">
      ${board}
      <div class="kb-filters">
        <input type="search" class="kb-search" placeholder="Search titles, descriptions and publishers" value="${esc(state.q)}" aria-label="Search">
        <details class="kb-filters__more"${matchMedia("(min-width: 60em)").matches ? " open" : ""}><summary>Filters</summary><div class="kb-filters__body">
        ${kindTops.length ? `<div class="kb-filter"><span class="kb-filter__label">Kind</span><div class="kb-chips kb-chips--kinds" data-kinds></div></div>` : ""}
        ${stageBar}
        ${nt ? srcSwitch : group("Blueprint layer", chips("layer", D.hlc.filter(h => count("layer")[h])))}
        ${nt ? "" : group("MIM", chips("mim", present("mim").sort(), id => D.label(id).split(" ")[0]))}
        ${group("Work strand", chips("ws", present("ws").sort(), id => D.label(id).split(" ")[0]))}
        ${selects ? `<div class="kb-selects">${selects}</div>` : ""}
        ${anyBp ? `<div class="kb-filter kb-filter--inline"><span class="kb-filter__label">Blueprint</span><div class="kb-chips">
          <button type="button" class="kb-bpmark kb-bpmark--toggle" data-toggle="rec" aria-pressed="${!!state.rec}"
            title="Only what the Blueprint recommends (standards) or lists as an example (tools)">${CHECK}In the Blueprint</button></div></div>` : ""}
        </div></details>
      </div>
      <div class="kb-results"><p class="kb-count" aria-live="polite"></p>
        <label class="kb-select kb-select--inline"><span>Sort by</span><select data-f="sort"><option value="">Title</option>
          <option value="kind"${state.sort === "kind" ? " selected" : ""}>Kind</option>
          ${nt ? `<option value="stage"${state.sort === "stage" ? " selected" : ""}>Stage</option>` :
            `<option value="type"${state.sort === "type" ? " selected" : ""}>Type (EIRA)</option><option value="layer"${state.sort === "layer" ? " selected" : ""}>Blueprint layer</option>`}</select></label></div>
      <div class="kb-cards"></div>
      <p class="kb-more"></p>
    </div>`;

    const matches = r => MULTI.every(k => !state[k].size || values(r, k).some(v => state[k].has(v))) &&
      ["kind", "bb", "comp", "type", "pilot", "src"].every(k => !state[k] || values(r, k).includes(state[k])) &&
      (!state.rec || D.recommended.has(r.id) || (r.bl || []).length) &&
      (!state.q || [r.t, r.d, (r.pub || []).map(D.label).join(" ")].join(" ").toLowerCase().includes(state.q.toLowerCase()));
    const first = (xs, rank) => Math.min(99, ...(xs || []).map(rank).filter(n => n >= 0));
    const sorters = {
      "": (a, b) => a.t.localeCompare(b.t),
      kind: (a, b) => first(a.k, k => order[k]) - first(b.k, k => order[k]) || a.t.localeCompare(b.t),
      stage: (a, b) => first(a.st, s => D.stages.indexOf(s)) - first(b.st, s => D.stages.indexOf(s)) || a.t.localeCompare(b.t),
      type: (a, b) => D.label((a.ty || [""])[0]).localeCompare(D.label((b.ty || [""])[0])) || a.t.localeCompare(b.t),
      layer: (a, b) => ((D.hlc.indexOf(D.hlcOf(a)[0]) + 1) || 99) - ((D.hlc.indexOf(D.hlcOf(b)[0]) + 1) || 99) || a.t.localeCompare(b.t),
    };

    function card(r) {
      const layers = nt ? [] : D.hlcOf(r);
      // One badge style for everything on a card: kind, layer, building block, type. Clicking one filters.
      const badge = (key, id, text, cls, style, title) => `<button type="button" class="kb-badge kb-badge--${cls}" data-f="${key}" data-v="${esc(id)}"` +
        `${style ? ` style="${style}"` : ""} title="${esc(title || D.label(id))}">${esc(text || D.label(id))}</button>`;
      const shortType = id => D.label(id).replace(/\s*\([^)]*\)\s*$/, "");   // "Data Persistence (ApplicationComponent)" → "Data Persistence"
      const kinds = (r.k || []).map(k => badge("kind", k, null, "kind", null, `${D.label(top[k])}: ${D.label(k)}`));
      const ws = r.ws || [];
      const badges = nt
        ? kinds.concat((r.bb || []).filter(b => ntBbs.has(b)).map(b => badge("bb", b, null, "bb")),
          ws.length && ws.length < 3 ? ws.map(w => badge("ws", w, D.label(w).split(" ")[0], "type")) : [])
        : kinds.concat(layers.map(h => badge("layer", h, h, "layer", `--kb-c:var(--kb-hlc-${slug(h)})`)),
          (r.ty || []).map(t => badge("type", t, "EIRA: " + shortType(t), "type")));
      const bp = [];
      if (D.recommended.has(r.id)) bp.push("recommends it");
      if ((r.bl || []).length) bp.push(`lists it, ${r.bl.map(t => "§" + D.bpt[t][0]).join(", ")}`);
      // Not a filter: a mark, a green check, that the Blueprint recommends or lists it (the details on hover).
      const mark = bp.length ? `<p class="kb-bpmark" title="The LDT4SSC Interoperability Blueprint ${esc(bp.join(" and "))}">` +
        CHECK +
        `In the Blueprint<span class="kb-bpmark__how">${D.recommended.has(r.id) ? " · recommended" : ""}</span></p>` : "";
      // Its MIMs as coloured dots, and below them the stages it helps with: the methodology's four steps, the
      // ones that apply filled in. Each mark names itself on hover.
      const dots = (r.mim || []).length ? `<span class="kb-marks__row">${r.mim.map(m =>
        `<span class="kb-dot" style="background:${MIM[m] || "#999"}" title="${esc(D.label(m))}"></span>`).join("")}</span>` : "";
      const steps = (r.st || []).length ? `<span class="kb-marks__row kb-steps">${D.stages.map(s =>
        `<i class="${r.st.includes(s) ? "on" : ""}" style="--kb-c:var(--kb-${slug(s)})" title="${esc(D.label(s))}${r.st.includes(s) ? "" : " (not this stage)"}"></i>`).join("")}</span>` : "";
      const meta = [];
      if (!nt && (r.c || []).length && r.c.length < 6) meta.push(["Components", D.links(r.c)]);
      if ((r.pub || []).length) meta.push(["Publisher", D.links(r.pub)]);
      if ((r.p || []).length) meta.push(["Used by", D.links(r.p)]);
      return `<article class="kb-card"${layers.length ? ` style="--kb-c:var(--kb-hlc-${slug(layers[0])})"` : ""}>
        <div class="kb-card__head"><a class="kb-card__title" href="${esc(D.href(r.id))}">${esc(r.t)}</a>
          ${dots || steps ? `<span class="kb-marks">${dots}${steps}</span>` : ""}</div>
        ${mark}<div class="kb-card__badges">${badges.join("")}</div>
        <p class="kb-card__desc">${esc(r.d || "")}</p>
        ${meta.length ? `<dl class="kb-card__meta">${meta.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join("")}</dl>` : ""}
        <div class="kb-card__links">${r.lp ? `<a href="${esc(r.lp)}" target="_blank" rel="noopener">${r.run ? "Run online" : "Website"} ↗</a>` : ""}${r.repo ? `<a href="${esc(r.repo)}" target="_blank" rel="noopener">Source ↗</a>` : ""}<a href="${esc(D.href(r.id))}">Details →</a></div>
      </article>`;
    }

    function update() {
      const list = all.filter(matches).sort(sorters[state.sort] || sorters[""]);
      const active = MULTI.reduce((n, k) => n + state[k].size, 0) + FILTERS.filter(k => state[k]).length;
      el.querySelector(".kb-count").innerHTML = `Showing <strong>${list.length}</strong> of ${all.length} resources` +
        (active ? ` · <button type="button" class="kb-linkbtn" data-clear>Clear ${active} filter${active > 1 ? "s" : ""}</button>` : "");
      el.querySelector(".kb-cards").innerHTML = list.slice(0, shown).map(card).join("") ||
        '<p class="kb-empty">No resource matches these filters.</p>';
      el.querySelector(".kb-more").innerHTML = list.length > shown ? `<button type="button" class="md-button" data-more>Show all ${list.length}</button>` : "";
      const kinds = el.querySelector("[data-kinds]");
      if (kinds) { kinds.innerHTML = kindChips(); placeDrawer(); }
      el.querySelectorAll(".kb-filters .kb-chip, .kb-stage").forEach(b => b.setAttribute("aria-pressed",
        MULTI.includes(b.dataset.f) ? state[b.dataset.f].has(b.dataset.v) : state[b.dataset.f] === b.dataset.v));
      el.querySelectorAll(".kb-bbtile, .kb-seg__btn").forEach(b => b.setAttribute("aria-pressed", String(state[b.dataset.f] === b.dataset.v)));
      const rec = el.querySelector("[data-toggle=rec]");
      if (rec) rec.setAttribute("aria-pressed", String(!!state.rec));
      const p = new URLSearchParams();
      MULTI.forEach(k => state[k].size && p.set(k, [...state[k]].join(",")));
      SINGLE.forEach(k => state[k] && p.set(k, state[k]));
      KB.setParams(p);
    }

    el.addEventListener("click", e => {
      const t = e.target.closest("button");
      if (!t) return;
      const inFilters = !!t.closest(".kb-filters, .kb-ntboard");
      if (t.dataset.more !== undefined) { shown = Infinity; update(); return; }
      if (t.dataset.toggle === "rec") { state.rec = state.rec ? "" : "1"; shown = PAGE; update(); return; }
      if (t.dataset.clear !== undefined) {
        MULTI.forEach(k => state[k].clear()); FILTERS.forEach(k => { state[k] = ""; });
        el.querySelectorAll(".kb-filters select").forEach(s => { if (s.dataset.f !== "sort") s.value = ""; });
        el.querySelector(".kb-search").value = "";
      } else if (MULTI.includes(t.dataset.f)) {
        const s = state[t.dataset.f];
        s.has(t.dataset.v) && inFilters ? s.delete(t.dataset.v) : s.add(t.dataset.v);
      } else if (t.dataset.f) {   // a kind chip, a board tile, the source switch, or a badge on a card
        const f = t.dataset.f, v = t.dataset.v;
        // Choosing again what is chosen clears it; a narrower kind chosen again goes back to its whole top kind.
        if (f === "kind" && inFilters && t.dataset.sub) state.kind = state.kind === v ? top[v] : v;
        else state[f] = inFilters && state[f] === v ? "" : v;
        const sel = el.querySelector(`select[data-f="${f}"]`); if (sel) sel.value = state[f];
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
    // The drawer follows its tab when the chips wrap differently, and once the filters open.
    let resizing;
    window.addEventListener("resize", () => { clearTimeout(resizing); resizing = setTimeout(placeDrawer, 100); });
    el.querySelector(".kb-filters__more").addEventListener("toggle", placeDrawer);
    if (document.fonts) document.fonts.ready.then(placeDrawer);
    let timer;
    el.querySelector(".kb-search").addEventListener("input", e => {
      clearTimeout(timer);
      timer = setTimeout(() => { state.q = e.target.value.trim(); shown = PAGE; update(); }, 150);
    });
    update();
  }

  KB.mount(".kb-catalogue", render);
})();
