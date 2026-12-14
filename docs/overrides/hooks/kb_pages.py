"""MkDocs hook: the Knowledge Base on the Hub.

1. Pages, generated at build time (File.generated), never written to docs/:
   - a page for every record at id/<kind>/<name>/, with index.ttl and index.jsonld beside it,
     and tags for its facets; a pilot's id redirects to its Journey page;
   - a page per list at id/<list>/, with each value as a heading, and a page per Blueprint component;
   - the Glossary, the Blueprint explorer, an adherence page per pilot, the facet listings (tags/),
     the removed records, the ontology (ns/), the Knowledge Base index (id/) and llms.txt;
   - assets/kb/hub.json, the data that docs/js/kb_*.js draw the catalogue, the explorer and the
     pilots' technical stack from.
2. Markers in Hub pages, replaced by generated Markdown: <!-- kb:catalogue audience=technical -->,
   <!-- kb:pilots -->, <!-- kb:updates --> and, on pilot pages, <!-- kb:adherence pilot:x -->.
   A pilot update's page gets its type, date, pilot and authors, and its comments (the update's Discussion).
3. Links: a tree processor resolves ids as link targets ([PostGIS](res:postgis)) and records' relative
   links to record files, and links mentions of records and glossary terms by name; a term shows its definition on hover.
   An external link to a record's address, or named after a record, leads to the record's page instead
   (kblib.Linker.resolve_external); a link followed by { .kb-external } stays as written.
   It uses kblib's matching code, as kb.py build does for the graph's dcterms:references.

Settings in mkdocs.yml, under extra.kb: link_first_only, terms_first_only.
"""

from __future__ import annotations

import json
import logging
import sys
import time
import xml.etree.ElementTree as etree
from pathlib import Path

from mkdocs.plugins import event_priority
from mkdocs.structure.files import File

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts" / "kb"))

import kblib  # noqa: E402
import kbpages  # noqa: E402

log = logging.getLogger("mkdocs.hooks.kb_pages")
STATE: dict = {}


class HubLinks(kblib.MentionTreeprocessor):
    """Links on every page: ids and record files as link targets, and mentions by name."""

    def __init__(self, md, site: kbpages.Site, settings: dict):
        super().__init__(md, site.linker, make_link=self._make_link, on_explicit=self._explicit,
                         first_only=settings.get("link_first_only", True),
                         terms_first_only=settings.get("terms_first_only", True), on_external=self._external_link)
        self.site = site
        self.here = ""

    def run(self, root):
        self.here = self.md.treeprocessors["relpath"].file.src_uri   # the page being rendered
        subject, source = STATE["subjects"].get(self.here, (None, None))
        self.reset(subject, source)
        return super().run(root)

    def _term_tip(self, a, rid: str | None, text: str = ""):
        """A glossary term: a dotted underline, and its name and definition as a tooltip (Material's
        content.tooltips). Records get no hover at all: a card on every link got in the way of reading."""
        if not rid or not rid.startswith("term:") or rid not in self.site.kb.by_id:
            return
        term = self.site.kb.by_id[rid]
        definition = kbpages.one_line(term.fields.get("skos:definition") or "", 280)
        tip = f"{term.title}: {definition}" if definition else (term.title if term.title != text.strip() else "")
        if tip:
            a.set("title", tip)

    def _make_link(self, parent, rid: str, text: str):
        a = etree.Element("a", {"href": kbpages.rel(self.here, self.site.page_of(rid))})
        if rid.startswith("term:"):
            a.set("class", "kb-term")
            self._term_tip(a, rid, text)
        a.text = text
        return a

    def _external_link(self, parent, a, rid: str, own_address: bool):
        """An external link about a record leads to the record's page. If it went
        elsewhere than the record's own address (a manual, an article), a small arrow keeps that link."""
        target = self.site.page_of(rid)
        if target is None:
            return
        original = a.get("href", "")
        a.set("href", kbpages.rel(self.here, target))
        self._term_tip(a, rid, "".join(a.itertext()))
        for k in ("target", "rel"):
            a.attrib.pop(k, None)
        if own_address:
            return
        ext = etree.Element("a", {"href": original, "class": "kb-ext", "title": f"Original link: {original}",
                                  "aria-label": "Original link (external)"})
        ext.text = "\u2197"
        ext.tail, a.tail = a.tail, None
        parent.insert(list(parent).index(a) + 1, ext)

    def _explicit(self, a, rid):
        hit = self.site.resolve(a.get("href", ""), self.source)
        if not hit:
            return
        target, rid = hit
        href = a.get("href", "")
        a.set("href", kbpages.rel(self.here, target))
        self._term_tip(a, rid, "".join(a.itertext()))
        if not (a.text or len(a)):   # [](res:postgis): the record's title
            a.text = self.site.label(rid or href.split("#", 1)[0])


def on_config(config):
    start = time.time()
    site = STATE["site"] = kbpages.Site()
    settings = (config.extra or {}).get("kb") or {}
    config.markdown_extensions.append(kblib.MentionExtension(lambda md: HubLinks(md, site, settings)))

    # Every id resolves: pilots, Hub pages and updates live elsewhere, list values are anchors.
    redirects = config.plugins.get("redirects")
    maps = redirects.config["redirect_maps"] if redirects else {}
    for pid, page in site.pilot_page.items():
        maps[f"id/pilot/{pid.split(':', 1)[1]}.md"] = page
    for r in site.kb.pages + site.kb.updates:
        maps[kblib.page_path(r.id).rstrip("/") + ".md"] = site.doc_path[r.id]
    for cid, scheme in site.scheme_of.items():
        if kblib.expand(cid).startswith(kblib.ID_BASE) and not cid.startswith("comp:"):
            maps[f"id/{scheme['folder']}/{kbpages.anchor(cid)}.md"] = f"id/{scheme['folder']}/index.md#{kbpages.anchor(cid)}"
    STATE["config_time"] = time.time() - start
    return config


@event_priority(100)   # before the redirects plugin reads the pages
def on_files(files, config):
    start = time.time()
    site: kbpages.Site = STATE["site"]
    kb = site.kb
    gen: dict[str, str] = {}
    subjects: dict[str, tuple] = {}
    graph = site.record_graph()

    for r in kb.records:
        here = site.page_of(r.id)
        base = here.rsplit("/", 1)[0] + "/"
        if r.type != "ldt4ssc:Pilot":
            gen[here] = site.record_page(r)
            subjects[here] = (r.id, r.path)
        gen[base + "index.ttl"] = site.record_turtle(graph, r.id)
        gen[base + "index.jsonld"] = site.record_jsonld(r)
    for r in kb.pages + kb.updates + kb.documents:
        subjects[site.doc_path[r.id]] = (kblib.own_record(r), None)
    for row in site.removed:
        here = (kblib.page_path(row["id"]) or "") + "index.md"
        if row["id"] not in kb.by_id and here not in gen:
            gen[here] = site.removed_page(row)

    for scheme in site.schemes.values():
        gen[f"id/{scheme['folder']}/index.md"] = site.list_page(scheme)
    for comp in site.d.components:
        gen[f"id/component/{comp[5:]}/index.md"] = site.component_page(comp)
    facets = site.facet_tags()
    for facet in kbpages.FACETS:
        gen[f"tags/{facet}/index.md"] = site.facet_page(facet, facets.get(facet, []))
    gen["tags/index.md"] = site.facets_index(facets)
    gen["id/index.md"] = site.index_page(facets)
    gen["glossary/index.md"] = site.glossary_page()
    gen["blueprint/explorer/index.md"] = site.explorer_page()
    for p in site.pilots:
        gen[f"blueprint/adherence/{p.id[6:]}/index.md"] = site.adherence_page(p)
    gen["ns/index.md"] = site.ns_page()
    for name, src in [("index.ttl", "ldt4ssc.ttl"), ("shapes.ttl", "shapes.ttl"),
                      ("context.jsonld", "context.jsonld"), ("update-context.jsonld", "update-context.jsonld")]:
        gen[f"ns/{name}"] = (kblib.MODEL / src).read_text(encoding="utf-8")
    gen["llms.txt"] = site.llms_txt()
    gen["assets/kb/hub.json"] = json.dumps(site.hub_data(), ensure_ascii=False, separators=(",", ":"))

    for path, content in gen.items():
        if files.get_file_from_path(path):
            log.warning("kb_pages: %s exists in docs/ and is generated too; the generated page wins", path)
            files.remove(files.get_file_from_path(path))
        files.append(File.generated(config, path, content=content))
    STATE["subjects"] = subjects
    log.info("kb_pages: %d generated files from %d records in %.1f s (graph and mentions %.1f s)",
             len(gen), len(kb.records), time.time() - start, STATE.get("config_time", 0))
    return files


def on_page_markdown(markdown, page, config, files):
    if "<!-- kb:" in markdown:
        return STATE["site"].expand_markers(markdown, page.file.src_uri)
    if kbpages.UPDATE_PAGE_RE.match(page.file.src_uri):   # a pilot update: header, comments, way back
        return STATE["site"].update_page(markdown, page.meta, page.file.src_uri)
    return markdown
