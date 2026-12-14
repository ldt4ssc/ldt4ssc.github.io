/* The Glossary: a filter beside the A–Z bar. Typing keeps the terms whose name, abbreviation or definition
   contains the text, and greys the letters left empty. Without JavaScript the A–Z bar and the full list stay. */
(function () {
  "use strict";
  function run() {
    const az = document.querySelector(".kb-az");
    if (!az || az.querySelector("input")) return;
    const input = document.createElement("input");
    input.type = "search";
    input.placeholder = "Filter terms";
    input.setAttribute("aria-label", "Filter terms");
    az.appendChild(input);
    const letters = [...document.querySelectorAll(".kb-gloss-letter")];
    input.addEventListener("input", () => {
      const q = input.value.trim().toLowerCase();
      letters.forEach(sec => {
        let any = false;
        sec.querySelectorAll(".kb-gloss").forEach(row => {
          const show = !q || row.textContent.toLowerCase().includes(q);
          row.hidden = !show;
          any = any || show;
        });
        sec.hidden = !any;
        const link = az.querySelector(`a[href$="#${sec.querySelector("h2").id}"]`);   // Material makes the links absolute
        if (link) link.setAttribute("aria-disabled", String(!any));
      });
    });
  }
  // Material swaps pages without reloading scripts (instant navigation): run on every page it shows.
  if (window.document$) window.document$.subscribe(run); else document.addEventListener("DOMContentLoaded", run);
})();
