/* The Blueprint explorer (blueprint/explorer/): the Knowledge Base mapped onto the Blueprint's architecture.
   For each layer (high-level component) and each of its components: the example tools the Blueprint lists in its
   section 6.2, found in the Knowledge Base or not yet; the specifications it recommends; and what else the
   Knowledge Base has for the component. A building block shows its components the same way, plus the resources
   aligned with it that no component holds yet. Drawn from assets/kb/hub.json into <div class="kb-explorer">.
   Why JavaScript: the view follows the chosen layer, building block and pilot; static pages would need one page
   per combination. Without JavaScript the page lists the components by layer. */
(function () {
  "use strict";
  const { esc, slug } = KB;
  const SHOW = 8;   // chips shown in an "Also in the Knowledge Base" row before "n more"

  function render(el, D) {
    const compsOf = bb => D.components.filter(c => c.bbs.includes(bb));
    const aligned = bb => D.resources.filter(r => (r.bb || []).includes(bb));
    const listedIds = c => new Set(c.bp.map(x => x[4]).filter(x => x && x !== "-"));
    const bpCount = comps => {   // distinct tools the Blueprint lists for these components, and how many the KB has
      const tools = new Map();
      comps.forEach(c => c.bp.forEach(x => tools.set(x[0], x[4])));
      const all = [...tools.values()];
      return { all: all.length, kb: all.filter(x => x && x !== "-").length, removed: all.filter(x => x === "-").length };
    };
    const tiers = b => b.tiers.map(t => t[0]).join("·");
    const layerOf = s => D.hlc.find(h => slug(h) === s);
    const params = KB.getParams();
    const state = {
      layer: params.get("layer") === "all" || layerOf(params.get("layer")) ? params.get("layer") : "",
      bb: D.bb["bb:" + params.get("bb")] ? "bb:" + params.get("bb") : "",
      pilot: D.pilot[params.get("pilot")] ? params.get("pilot") : "",
    };
    if (!state.layer && !state.bb) state.layer = "all";

    const layerBtn = (h, label) => {
      const n = bpCount(h === "all" ? D.components : D.components.filter(c => c.hlc === h));
      return `<button type="button" class="kb-ex__bb" data-layer="${h === "all" ? "all" : slug(h)}">
        <span>${h === "all" ? "" : `<span class="kb-swatch" style="--kb-c:var(--kb-hlc-${slug(h)})"></span>`}${esc(label)}</span>
        <span class="kb-tier" title="Example tools the Blueprint lists, and how many the Knowledge Base has">${n.all ? `${n.kb}/${n.all}` : ""}</span></button>`;
    };
    const bbBtn = b => `<button type="button" class="kb-ex__bb" data-bb="${b.id}"><span>${esc(D.label(b.id))}</span>
      <span class="kb-tier" title="${b.tiers.length ? "Tiers: " + esc(b.tiers.join(", ")) + ". " : ""}Resources aligned with it">${tiers(b)}${tiers(b) ? " · " : ""}${aligned(b.id).length}</span></button>`;
    el.innerHTML = `<div class="kb-ex">
      <nav class="kb-ex__list" aria-label="Layers and building blocks">
        <div><h3>Layers</h3>${layerBtn("all", "All layers")}${D.hlc.map(h => layerBtn(h, h)).join("")}</div>
        ${D.pillars.map(p => {
          const bbs = D.bbs.filter(b => b.pillar === p && (compsOf(b.id).length || aligned(b.id).length));
          return bbs.length ? `<div><h3>${esc(D.label(p))}</h3>${bbs.map(bbBtn).join("")}</div>` : "";
        }).join("")}
      </nav>
      <div class="kb-ex__main"><div class="kb-ex__head"></div><div class="kb-ex__body"></div></div>
    </div>`;

    const section = (title, body) => `<div class="kb-comp__row"><h5>${title}</h5>${body}</div>`;
    const ext = (url, text) => `<a href="${esc(url)}" target="_blank" rel="noopener">${text}</a>`;

    function chips(ids, used, max) {
      const one = id => `<a class="kb-chip kb-chip--kb${used.has(id) ? " kb-chip--used" : ""}" href="${esc(D.href(id))}"` +
        ` title="${esc(D.label((D.res[id] && D.res[id].ty || [""])[0]))}">${esc(D.label(id))}</a>`;
      if (!max || ids.length <= max) return `<p class="kb-chips">${ids.map(one).join("")}</p>`;
      return `<p class="kb-chips">${ids.slice(0, max).map(one).join("")}<button type="button" class="kb-chip kb-chip--more" data-more>` +
        `${ids.length - max} more</button><span hidden>${ids.slice(max).map(one).join("")}</span></p>`;
    }

    function block(c, used) {
      const a = state.pilot && D.pilot[state.pilot].adh[c.id];
      const listed = listedIds(c);
      const tables = [...new Set(c.bp.map(x => x[2]))];
      const bp = c.bp.map(([name, url, , cat, rec]) => {
        const k = cat ? `<small>${esc(cat)}</small>` : "";
        if (rec && rec !== "-") return `<a class="kb-chip kb-chip--bp${used.has(rec) ? " kb-chip--used" : ""}" href="${esc(D.href(rec))}">${esc(D.label(rec))}${k}</a>`;
        return `<a class="kb-chip kb-chip--gap" href="${esc(url)}" target="_blank" rel="noopener" title="${rec === "-" ? "Removed from the Knowledge Base" : "Not in the Knowledge Base yet"}">` +
          `${esc(name)}<small>${rec === "-" ? "removed" : "not in the KB yet"}</small></a>`;
      });
      const others = role => D.resources.filter(r => r.ro === role && (r.c || []).includes(c.id) && !listed.has(r.id) && !c.rec.includes(r.id))
        .sort((x, y) => used.has(y.id) - used.has(x.id) || x.t.localeCompare(y.t)).map(r => r.id);
      // Methodologies aligned with one of the component's own building blocks, not only with the pillar above them.
      const tools = others("role:tool"), methods = others("role:methodology").filter(id => (D.res[id].bb || []).some(b => c.bbs.includes(b)));
      const tests = D.resources.filter(r => (r.sb || []).some(s => c.rec.includes(s)));
      const n = bpCount([c]);
      return `<section class="kb-comp" style="--kb-c:var(--kb-hlc-${slug(c.hlc)})">
        <header class="kb-comp__head"><a href="${esc(D.href(c.id))}"><span class="kb-swatch"></span>${esc(D.label(c.id))}</a>
          ${state.pilot ? KB.levelBadge(D, a || undefined) : ""}</header>
        <p class="kb-caption">${esc(c.def)}</p>
        ${section(`Example tools in the Blueprint ${tables.map(t => ext(D.bpt[t][1], "§" + D.bpt[t][0])).join(" ")}` +
          (n.all ? `<span class="kb-n">${n.kb} of ${n.all} in the KB</span>` : ""),
          bp.length ? `<p class="kb-chips">${bp.join("")}</p>` : '<p class="kb-empty">The Blueprint lists no example tool for this component.</p>')}
        ${section(`Recommended specifications ${ext(D.bpspecs, "§4.2.5")}`, c.rec.length ? chips(c.rec, used)
          : `<p class="kb-empty">None.${c.none ? " " + esc(c.none) : ""}</p>`)}
        ${section(`Also in the Knowledge Base<span class="kb-n">${tools.length}</span>`, tools.length ? chips(tools, used, SHOW)
          : '<p class="kb-empty">No other tool in the Knowledge Base for this component yet.</p>')}
        ${methods.length ? section(`Methodologies and frameworks<span class="kb-n">${methods.length}</span>`, chips(methods, used, SHOW)) : ""}
        ${tests.length ? section(`Test with<span class="kb-n">${tests.length}</span>`, chips(tests.map(r => r.id), used, SHOW)) : ""}
      </section>`;
    }

    const byLayer = (comps, used) => D.hlc.filter(h => comps.some(c => c.hlc === h)).map(h => {
      const cs = comps.filter(c => c.hlc === h), n = bpCount(cs);
      return `<section class="kb-layer" style="--kb-c:var(--kb-hlc-${slug(h)})"><h3 class="kb-layer__head"><span class="kb-swatch"></span>${esc(h)}
        <span class="kb-n">${cs.length} component${cs.length > 1 ? "s" : ""}${n.all ? ` · ${n.kb} of ${n.all} Blueprint examples in the KB` : ""}</span></h3>
        <div class="kb-comps">${cs.map(c => block(c, used)).join("")}</div></section>`;
    }).join("");

    function summary(comps) {
      const n = bpCount(comps);
      const extra = new Set(comps.flatMap(c => { const l = listedIds(c);
        return D.resources.filter(r => r.ro === "role:tool" && (r.c || []).includes(c.id) && !l.has(r.id)).map(r => r.id); }));
      return `<p class="kb-ex__sum">${n.all ? `The Blueprint lists <strong>${n.all}</strong> example tool${n.all === 1 ? "" : "s"} here: <strong>${n.kb}</strong> in the Knowledge Base, <strong>${n.all - n.kb - n.removed}</strong> not yet${n.removed ? `, <strong>${n.removed}</strong> removed from it` : ""}. ` : ""}` +
        `The Knowledge Base has <strong>${extra.size}</strong> more tool${extra.size === 1 ? "" : "s"} the Blueprint does not list.</p>
        <ul class="kb-legend kb-legend--chips"><li><span class="kb-chip kb-chip--bp">Listed by the Blueprint</span></li>
        <li><span class="kb-chip kb-chip--gap">Listed, not in the KB yet</span></li><li><span class="kb-chip kb-chip--kb">In the KB only</span></li>
        ${state.pilot ? `<li><span class="kb-chip kb-chip--kb kb-chip--used">Used by ${esc(D.pilot[state.pilot].t)}</span></li>` : ""}</ul>`;
    }

    function draw() {
      const pilot = D.pilot[state.pilot];
      const used = new Set(pilot ? D.resources.filter(r => (r.p || []).includes(pilot.id)).map(r => r.id) : []);
      el.querySelectorAll(".kb-ex__bb").forEach(x => x.setAttribute("aria-pressed",
        state.bb ? x.dataset.bb === state.bb : x.dataset.layer === state.layer));
      const pilotSelect = `<label class="kb-select kb-select--inline"><span>Show a pilot's stack</span><select data-pilot>
        <option value="">None</option>${D.pilots.map(p => `<option value="${p.id}"${p.id === state.pilot ? " selected" : ""}>${esc(p.t)}</option>`).join("")}
        </select></label>`;
      let head, body;
      if (state.bb) {
        const b = D.bb[state.bb], comps = compsOf(b.id);
        const held = aligned(b.id).filter(r => !(r.c || []).length);
        head = `<p class="kb-eyebrow">${esc(D.label(b.pillar))} pillar${b.tiers.length ? " · " + esc(b.tiers.join(", ")) : ""}</p>
          <h2>${esc(D.label(b.id))}</h2><p class="kb-lede">${esc(b.def)}</p>
          <div class="kb-ex__tools"><a href="${esc(KB.site("resources_content/tech_resources/?bb=" + encodeURIComponent(b.id)))}">All ${aligned(b.id).length} resources aligned with it</a>${pilotSelect}</div>`;
        body = (comps.length ? summary(comps) + byLayer(comps, used)
          : `<p class="kb-empty">No component of the Blueprint's architecture provides this building block.</p>`) +
          (held.length ? `<section class="kb-layer"><h3 class="kb-layer__head">Aligned with this building block, not with a component yet<span class="kb-n">${held.length}</span></h3>
            <div class="kb-comps"><section class="kb-comp">${[["role:methodology", "Methodologies and frameworks"], ["role:standard", "Standards and specifications"],
              ["role:tool", "Tools, services and data"], ["role:test", "Tests and assessments"]].map(([role, name]) => {
                const ids = held.filter(r => r.ro === role).map(r => r.id);
                return ids.length ? section(`${name}<span class="kb-n">${ids.length}</span>`, chips(ids, used, 12)) : "";
              }).join("")}</section></div></section>` : "");
      } else {
        const h = layerOf(state.layer), comps = h ? D.components.filter(c => c.hlc === h) : D.components;
        const table = h && [...new Set(comps.flatMap(c => c.bp.map(x => x[2])))];
        head = `<p class="kb-eyebrow">${h ? "Layer of the Blueprint's architecture" : "The Blueprint's architecture"}</p>
          <h2>${esc(h || "All layers")}</h2>
          <p class="kb-lede">${h ? `${comps.length} component${comps.length > 1 ? "s" : ""}.${table.length ? ` The Blueprint's example tools for this layer are in ${table.map(t => ext(D.bpt[t][1], "§" + D.bpt[t][0])).join(" and ")}.` : " The Blueprint lists no example tools for this layer."}`
            : `${D.hlc.length} layers, ${D.components.length} components. The Blueprint lists example tools for each layer in ${ext(D.bptools, "section 6.2")}, as illustrations rather than prescriptions.`}</p>
          <div class="kb-ex__tools">${pilotSelect}</div>`;
        body = summary(comps) + byLayer(comps, used);
      }
      el.querySelector(".kb-ex__head").innerHTML = head;
      el.querySelector(".kb-ex__body").innerHTML = body;

      const p = new URLSearchParams();
      if (state.bb) p.set("bb", state.bb.slice(3)); else if (state.layer !== "all") p.set("layer", state.layer);
      if (state.pilot) p.set("pilot", state.pilot);
      KB.setParams(p);
    }

    el.addEventListener("click", e => {
      const t = e.target.closest("button");
      if (!t) return;
      if (t.dataset.more !== undefined) { t.nextElementSibling.hidden = false; t.remove(); return; }
      if (t.dataset.bb) { state.bb = t.dataset.bb; state.layer = ""; }
      else if (t.dataset.layer) { state.layer = t.dataset.layer; state.bb = ""; }
      else return;
      draw();
      if (el.getBoundingClientRect().top < 0) el.scrollIntoView({ behavior: "smooth", block: "start" });
    });
    el.addEventListener("change", e => {
      if (e.target.dataset.pilot !== undefined) { state.pilot = e.target.value; draw(); }
    });
    draw();
  }

  KB.mount(".kb-explorer", render);
})();
