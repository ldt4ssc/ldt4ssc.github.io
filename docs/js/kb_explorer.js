/* The Blueprint explorer (blueprint/explorer/): pick a technical building block and follow it to the components
   that provide it, the specifications the Blueprint recommends for them, the Knowledge Base resources that
   implement those specifications, and the tests that check them. Drawn from assets/kb/hub.json into
   <div class="kb-explorer">, after the layout of kb/_import/ldt-stack-explorer.html.
   Why JavaScript: the four columns follow the chosen building block, specification and pilot; static pages would
   need one page per combination. Without JavaScript the page lists the components. */
(function () {
  "use strict";
  const { esc, slug } = KB;

  function render(el, D) {
    const compsOf = bb => D.components.filter(c => c.bbs.includes(bb));
    const tiers = b => b.tiers.map(t => t[0]).join("·");
    const tech = D.pillars.filter(p => D.bbs.some(b => b.pillar === p && compsOf(b.id).length));
    const params = KB.getParams();
    const first = D.bbs.find(b => b.id === "bb:publication-and-discovery") || D.bbs.find(b => compsOf(b.id).length);
    const state = {
      bb: D.bb["bb:" + params.get("bb")] ? "bb:" + params.get("bb") : first.id,
      spec: params.get("spec") || "",
      pilot: D.pilot[params.get("pilot")] ? params.get("pilot") : "",
    };

    el.innerHTML = `<div class="kb-ex">
      <nav class="kb-ex__list" aria-label="Technical building blocks">${tech.map(p => `<div><h3>${esc(D.label(p))}</h3>${
        D.bbs.filter(b => b.pillar === p && compsOf(b.id).length).map(b =>
          `<button type="button" class="kb-ex__bb" data-bb="${b.id}"><span>${esc(D.label(b.id))}</span><span class="kb-tier">${tiers(b)}</span></button>`).join("")
      }</div>`).join("")}</nav>
      <div class="kb-ex__main"><div class="kb-ex__head"></div><div class="kb-chain"></div></div>
    </div>`;

    const step = (n, title, count, body) => `<section class="kb-step"><div class="kb-step__head"><span class="kb-step__n">${n}</span>` +
      `<h3>${title}</h3><span class="kb-step__count">${count}</span></div>${body}</section>`;
    const empty = text => `<p class="kb-empty">${text}</p>`;

    function draw() {
      const b = D.bb[state.bb], comps = compsOf(b.id), compIds = new Set(comps.map(c => c.id));
      const specs = [...new Set(comps.flatMap(c => c.rec))];
      if (state.spec && !specs.includes(state.spec)) state.spec = "";
      const shown = state.spec ? [state.spec] : specs;
      const pilot = D.pilot[state.pilot];
      const pilotUses = new Set(pilot ? D.resources.filter(r => (r.p || []).includes(pilot.id)).map(r => r.id) : []);

      el.querySelectorAll(".kb-ex__bb").forEach(x => x.setAttribute("aria-pressed", x.dataset.bb === b.id));
      el.querySelector(".kb-ex__head").innerHTML = `
        <p class="kb-eyebrow">${esc(D.label(b.pillar))} pillar${b.tiers.length ? " · " + esc(b.tiers.join(", ")) : ""}</p>
        <h2>${esc(D.label(b.id))}</h2>
        <p class="kb-lede">${esc(b.def)}</p>
        <div class="kb-ex__tools">
          <a href="${esc(KB.site("resources_content/tech_resources/?bb=" + encodeURIComponent(b.id)))}">Resources for this building block</a>
          <label class="kb-select kb-select--inline"><span>Show a pilot's stack</span><select data-pilot>
            <option value="">None</option>${D.pilots.map(p => `<option value="${p.id}"${p.id === state.pilot ? " selected" : ""}>${esc(p.t)}</option>`).join("")}
          </select></label>
        </div>`;

      const compCards = comps.map(c => {
        const a = pilot && pilot.adh[c.id];
        return `<div class="kb-xcard" style="--kb-c:var(--kb-hlc-${slug(c.hlc)})">
          <a class="kb-xcard__t" href="${esc(D.href(c.id))}"><span class="kb-swatch"></span>${esc(D.label(c.id))}</a>
          <span class="kb-xcard__s">${esc(c.hlc)}</span><span class="kb-xcard__s">${esc(c.def)}</span>
          ${pilot ? `<span class="kb-xcard__s">${KB.levelBadge(D, a)}${a && a[1].length ? " " + D.links(a[1]) : ""}</span>` : ""}
        </div>`;
      }).join("");

      const specCards = specs.map(s => {
        const r = D.res[s], forComps = comps.filter(c => c.rec.includes(s));
        return `<button type="button" class="kb-xcard kb-xcard--pick${state.spec && state.spec !== s ? " kb-dim" : ""}" data-spec="${esc(s)}" aria-pressed="${state.spec === s}">
          <span class="kb-xcard__t">${esc(D.label(s))}</span>
          ${r && r.ty ? `<span class="kb-xcard__s">${esc(D.label(r.ty[0]))}</span>` : ""}
          <span class="kb-xcard__s">Recommended for ${forComps.map(c => esc(D.label(c.id))).join(", ")}</span>
          ${pilotUses.has(s) ? `<span class="kb-xcard__s kb-ok">${esc(pilot.t)} uses it</span>` : ""}
        </button>`;
      }).join("");
      const notes = comps.filter(c => !c.rec.length && c.none).map(c => `<p class="kb-note">${esc(D.label(c.id))}: ${esc(c.none)}</p>`).join("");

      const impl = D.resources.filter(r => !specs.includes(r.id) && r.ro !== "role:test" && (r.ct || []).some(s => shown.includes(s)));
      const implCards = impl.map(r => {
        const plays = (r.c || []).filter(c => compIds.has(c));
        return `<div class="kb-xcard"><a class="kb-xcard__t" href="${esc(D.href(r.id))}">${esc(r.t)}</a>
          <span class="kb-xcard__s">${esc(D.label((r.ty || [""])[0]))}</span>
          <span class="kb-xcard__s">Implements ${r.ct.filter(s => shown.includes(s)).map(s => esc(D.label(s))).join(", ")}${plays.length ? "<br>Can act as " + plays.map(c => esc(D.label(c))).join(", ") : ""}</span>
          ${pilotUses.has(r.id) ? `<span class="kb-xcard__s kb-ok">${esc(pilot.t)} uses it</span>` : ""}
        </div>`;
      }).join("");
      const tagged = state.spec ? [] : D.resources.filter(r => r.ro === "role:tool" && !impl.includes(r) && (r.c || []).some(c => compIds.has(c)));
      const taggedCard = tagged.length ? `<div class="kb-xcard"><span class="kb-xcard__t">Also tagged with these components</span>
        <span class="kb-xcard__s">${tagged.slice(0, 12).map(r => D.link(r.id)).join(", ")}${tagged.length > 12 ? ` and <a href="${esc(KB.site("resources_content/tech_resources/?bb=" + encodeURIComponent(b.id)))}">${tagged.length - 12} more</a>` : ""}.
        None declares a recommended specification yet.</span></div>` : "";

      const tests = D.resources.filter(r => (r.sb || []).some(s => shown.includes(s)));
      const testCards = tests.map(r => `<div class="kb-xcard"><a class="kb-xcard__t" href="${esc(D.href(r.id))}">${esc(r.t)}</a>
        <span class="kb-xcard__s">${esc(D.label((r.ty || [""])[0]))}</span>
        <span class="kb-xcard__s">Tests ${r.sb.filter(s => shown.includes(s)).map(s => esc(D.label(s))).join(", ")}</span>
        ${r.run ? `<a class="md-button kb-run" href="${esc(r.lp)}" target="_blank" rel="noopener">Run online</a>` : ""}</div>`).join("");

      el.querySelector(".kb-chain").innerHTML =
        step(1, "Components", comps.length, compCards || empty("No component of the Blueprint provides this building block.")) +
        step(2, "Recommended specifications", specs.length, (specCards || empty("The Blueprint recommends no specification for these components.")) + notes +
          (specs.length > 1 ? `<p class="kb-more-note">${state.spec ? "Showing one specification. Select it again to show all." : "Select a specification to follow only that one."}</p>` : "")) +
        step(3, "In the Knowledge Base", impl.length, (implCards || empty("No Knowledge Base resource declares that it implements these specifications.")) + taggedCard) +
        step(4, "Test with", tests.length, testCards || empty("No test in the Knowledge Base checks these specifications."));

      const p = new URLSearchParams();
      p.set("bb", b.id.slice(3));
      if (state.spec) p.set("spec", state.spec);
      if (state.pilot) p.set("pilot", state.pilot);
      KB.setParams(p);
    }

    el.addEventListener("click", e => {
      const t = e.target.closest("button");
      if (!t) return;
      if (t.dataset.bb) { state.bb = t.dataset.bb; state.spec = ""; draw(); el.scrollIntoView({ behavior: "smooth", block: "start" }); }
      else if (t.dataset.spec) { state.spec = state.spec === t.dataset.spec ? "" : t.dataset.spec; draw(); }
    });
    el.addEventListener("change", e => {
      if (e.target.dataset.pilot !== undefined) { state.pilot = e.target.value; draw(); }
    });
    draw();
  }

  KB.mount(".kb-explorer", render);
})();
