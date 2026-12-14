/* A pilot's technical stack, on its Journey page: the Blueprint's architecture as a board of components, each
   showing the pilot's adherence level and what the pilot runs for it, with a detail panel for the selected one
   and the building blocks it covers. Drawn from assets/kb/hub.json into <div class="kb-stack" data-pilot="…">,
   after the layout of kb/_import/ldt-stack-explorer.html. Without JavaScript the adherence summary stays.
   Why JavaScript: the detail panel follows the selected component. */
(function () {
  "use strict";
  const { esc, slug } = KB;
  // The board's rows, in the Blueprint's data flow: sources → acquisition → management, then the services.
  const LAYOUT = [["flow", [["Data Sources", 1], ["Data Acquisition", 1], ["Data Management", 2]]],
    ["services", [["Analysis", 2], ["Visualisations", 1], ["Decision-Making", 1]]],
    ["conn", [["Connectivity", 3]]]];

  function render(el, D) {
    const pilot = D.pilot[el.dataset.pilot];
    if (!pilot) return;
    const adh = c => pilot.adh[c];
    const level = c => (adh(c) ? adh(c)[0] : 0);
    const icon = c => (adh(c) && adh(c)[3] ? KB.FAILED_ICON : KB.LEVEL_ICON[level(c)]);
    const uses = D.resources.filter(r => (r.p || []).includes(pilot.id));
    const usedIds = new Set(uses.map(r => r.id));
    const conforms = new Set(uses.flatMap(r => r.ct || []));
    const explorer = bb => KB.site(`blueprint/explorer/?bb=${encodeURIComponent(bb.slice(3))}&pilot=${encodeURIComponent(pilot.id)}`);
    let selected = (D.components.find(c => level(c.id) > 0) || D.comp["comp:data-exchange-component"] || D.components[0]).id;

    const counts = [0, 1, 2, 3].map(n => D.components.filter(c => level(c.id) === n).length);
    const failed = D.components.filter(c => adh(c.id) && adh(c.id)[3]).length;
    el.innerHTML = `<div class="kb-board-wrap">
      <div class="kb-summary"><p><strong>${D.components.length - counts[0]}</strong> of ${D.components.length} components covered</p>
        <ul class="kb-legend">${[3, 2, 1, 0].map(n => `<li>${KB.LEVEL_ICON[n]}<b>${counts[n]}</b> ${esc(D.levels[n].toLowerCase())}</li>`).join("")}
        ${failed ? `<li>${KB.FAILED_ICON}<b>${failed}</b> with a failed test</li>` : ""}</ul></div>
      ${uses.length ? "" : `<p class="kb-note">${esc(pilot.t)} lists no resources it uses yet, so no component counts as covered. Pilots list them under <code>uses</code> in their <code>pilot.yaml</code>.</p>`}
      <details class="kb-board-more"${counts[0] < D.components.length ? " open" : ""}><summary>The Blueprint's ${D.components.length} components, and what ${esc(pilot.t)} could use for each</summary>
      <div class="kb-board-grid"><div>
        <p class="kb-caption">Data comes in from the sources, is acquired and managed, then feeds analysis, visualisations and decision-making. Connectivity components link this LDT to others. Select a component for details.</p>
        <div class="kb-board">${LAYOUT.map(([row, regions]) => `<div class="kb-row kb-row--${row}">${regions.map(([h, cols]) => {
          const comps = D.components.filter(c => c.hlc === h);
          return `<div class="kb-region" style="--kb-c:var(--kb-hlc-${slug(h)})"><div class="kb-region__head"><h4>${esc(h)}</h4>
            <span>${comps.filter(c => level(c.id)).length} of ${comps.length}</span></div>
            <div class="kb-tiles kb-tiles--${cols}">${comps.map(c => {
              const a = adh(c.id);
              return `<button type="button" class="kb-tile${level(c.id) ? "" : " kb-tile--missing"}" data-comp="${c.id}" aria-label="${esc(D.label(c.id))}: ${esc(D.levels[level(c.id)])}">
                <span class="kb-tile__top"><span class="kb-tile__name">${esc(D.label(c.id))}</span>${icon(c.id)}</span>
                <span class="kb-tile__what">${a && a[1].length ? a[1].map(x => esc(D.label(x))).join(", ") : "Not covered"}</span></button>`;
            }).join("")}</div></div>`;
        }).join("")}</div>`).join("")}</div>
        <section class="kb-coverage"><h4>Building blocks covered</h4>
          <p class="kb-caption">A technical building block counts as covered when at least one of its components is. Select one to follow it in the Blueprint explorer.</p>
          <div class="kb-levels">${["Base", "Core", "Surface"].map(t => {
            const bbs = D.bbs.filter(b => b.tiers.includes(t));
            const rows = bbs.map(b => {
              const comps = D.components.filter(c => c.bbs.includes(b.id)), on = comps.filter(c => level(c.id));
              return `<a class="kb-bbrow" href="${esc(explorer(b.id))}">${KB.LEVEL_ICON[on.length ? (on.length === comps.length ? 3 : 1) : 0]}
                <span>${esc(D.label(b.id))}</span><span class="kb-n">${on.length} of ${comps.length}</span></a>`;
            });
            return `<div><h5>${t}<span>${bbs.filter(b => D.components.some(c => c.bbs.includes(b.id) && level(c.id))).length} of ${bbs.length}</span></h5>${rows.join("")}</div>`;
          }).join("")}</div></section>
      </div><aside class="kb-rail" aria-live="polite"></aside></div></details>
      <p><a href="${esc(KB.site(pilot.adhu))}">Adherence per component, as a table</a> · <a href="${esc(KB.site("blueprint/explorer/?pilot=" + encodeURIComponent(pilot.id)))}">Blueprint explorer</a></p>
    </div>`;

    function rail() {
      const c = D.comp[selected], a = adh(selected);
      el.querySelectorAll(".kb-tile").forEach(t => t.setAttribute("aria-pressed", t.dataset.comp === selected));
      const running = a && a[1].length ? `<ul class="kb-list">${a[1].map(x => `<li>${D.link(x)}${D.res[x] && D.res[x].ty ? `<small>${esc(D.label(D.res[x].ty[0]))}</small>` : ""}</li>`).join("")}</ul>`
        : `<p class="kb-empty">Nothing listed for this component.</p>`;
      const recs = c.rec.length ? `<ul class="kb-list">${c.rec.map(s => `<li class="kb-checkrow">${usedIds.has(s) || conforms.has(s) ? KB.LEVEL_ICON[3] : KB.LEVEL_ICON[0]}${D.link(s)}</li>`).join("")}</ul>`
        : `<p class="kb-empty">The Blueprint recommends no specification for this component.</p>${c.none ? `<p class="kb-note">${esc(c.none)}</p>` : ""}`;
      const results = a && a[2].length ? `<div><h5>Latest results</h5><p>${D.links(a[2])}</p></div>` : "";
      const listed = new Set(c.bp.map(x => x[4]).filter(x => x && x !== "-"));
      const examples = c.bp.length ? `<ul class="kb-list">${c.bp.map(([name, url, , , rec]) => rec && rec !== "-"
          ? `<li class="kb-checkrow">${usedIds.has(rec) ? KB.LEVEL_ICON[3] : KB.LEVEL_ICON[0]}${D.link(rec)}</li>`
          : `<li class="kb-checkrow">${KB.LEVEL_ICON[0]}<a href="${esc(url)}" target="_blank" rel="noopener">${esc(name)}</a><small>${rec === "-" ? "removed from the KB" : "not in the KB yet"}</small></li>`).join("")}</ul>`
        : '<p class="kb-empty">The Blueprint lists no example tool for this component.</p>';
      const options = D.resources.filter(r => !usedIds.has(r.id) && !listed.has(r.id) && r.ro === "role:tool" && ((r.c || []).includes(selected) || (r.ct || []).some(s => c.rec.includes(s))))
        .sort((x, y) => (y.ct || []).filter(s => c.rec.includes(s)).length - (x.ct || []).filter(s => c.rec.includes(s)).length || x.t.localeCompare(y.t));
      const tests = D.resources.filter(r => (r.sb || []).some(s => c.rec.includes(s)));
      el.querySelector(".kb-rail").innerHTML = `
        <p class="kb-eyebrow"><span class="kb-swatch" style="--kb-c:var(--kb-hlc-${slug(c.hlc)})"></span>${esc(c.hlc)} · component</p>
        <h4 class="kb-rail__title">${D.link(c.id)}</h4><p class="kb-caption">${esc(c.def)}</p>
        <p>${KB.levelBadge(D, a)}</p>
        <div><h5>${esc(pilot.t)} uses</h5>${running}</div>
        <div><h5>Blueprint recommends</h5>${recs}</div>
        <div><h5>Blueprint's example tools</h5>${examples}</div>${results}
        <div><h5>Building blocks</h5><p class="kb-chips">${c.bbs.map(b => `<a class="kb-chip" href="${esc(explorer(b))}">${esc(D.label(b))}</a>`).join("") || '<span class="kb-empty">None listed.</span>'}</p></div>
        <div><h5>Other tools in the Knowledge Base</h5>${options.length ? `<ul class="kb-list">${options.slice(0, 5).map(r => `<li>${D.link(r.id)}<small>${esc(D.label((r.ty || [""])[0]))}</small></li>`).join("")}</ul>${options.length > 5 ? `<p class="kb-caption">and ${options.length - 5} more on the <a href="${esc(D.href(c.id))}">component's page</a></p>` : ""}` : '<p class="kb-empty">No other tool in the Knowledge Base for this component yet.</p>'}</div>
        <div><h5>Test with</h5>${tests.length ? `<ul class="kb-list">${tests.map(r => `<li>${D.link(r.id)}${r.run ? ` · <a href="${esc(r.lp)}" target="_blank" rel="noopener">Run online</a>` : ""}</li>`).join("")}</ul>` : '<p class="kb-empty">No test in the Knowledge Base for these specifications.</p>'}</div>`;
    }

    el.addEventListener("click", e => {
      const t = e.target.closest("button[data-comp]");
      if (t) { selected = t.dataset.comp; rail(); }
    });
    rail();
  }

  KB.mount(".kb-stack", render);
})();
