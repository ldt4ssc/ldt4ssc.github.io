"""The Knowledge Base's pages, as Markdown, generated at build time.

Used by the MkDocs hook (docs/overrides/hooks/kb_pages.py), which serves every page below without
writing a file, and by the aggregator, which writes each pilot's Journey page (write_pilot_pages).

Pages link to records the way Hub pages do, with the id as the link target: [PostGIS](res:postgis),
or [](res:postgis) for the record's title. The hook's link processor (kblib.MentionTreeprocessor)
turns those into links to the records' pages, and links mentions by name.
Generated blocks (fields, "used by", catalogues) sit in <div class="kb-meta">: names are not linked
there, so a page and the graph (kb.py build) always agree on what a text mentions.
"""

from __future__ import annotations

import csv
import json
import posixpath
import re
from collections import defaultdict
from pathlib import Path

import yaml

import kblib
from kblib import DOCS, HUB, ID_BASE, KB, MODEL, ROOT, Record, compact, expand, is_curie

REPO = "https://github.com/ldt4ssc/ldt4ssc.github.io"
BLUEPRINT = "https://spec.knows.idlab.ugent.be/ldt-interoperability-blueprint/v1/"
GRAPH = f"{HUB}/kb/"

# The Blueprint's high-level components, in its order (kb/_import/ldt-stack-explorer.html).
HIGH_LEVEL = ["Data Sources", "Data Acquisition", "Data Management", "Analysis", "Visualisations",
              "Decision-Making", "Connectivity"]
# Why some components recommend no standard (same source, Blueprint main@493f569).
NO_STANDARD = {
    "comp:rulebook-publication": "The Blueprint knows no standard yet for describing a rulebook.",
    "comp:trust-services": "The rulebook these services check against has no standard description yet.",
    "comp:ai-model-catalogue": "The Blueprint knows no standard yet for describing AI models.",
    "comp:trust-anchors-and-trust-service-providers-publication":
        "Publishing trust anchors and trust service providers is not standardised.",
    "comp:raw-data-sources": "How sources feed the ETL is use-case dependent, so the Blueprint recommends nothing here.",
}
# A pilot update's page: journey/pilots/<round>/<pilot>/updates/<slug>.md
UPDATE_PAGE_RE = re.compile(r"^journey/pilots/([^/]+)/([^/]+)/updates/([^/]+)\.md$")
# The stages in the order of the LDT4SSC methodology.
STAGE_ORDER = ["stage:explore", "stage:validate", "stage:define", "stage:implement"]

ROLES = [("role:methodology", "Methodologies and frameworks"), ("role:standard", "Standards and specifications"),
         ("role:tool", "Tools, services and data"), ("role:test", "Tests and assessments")]
LEVELS = {0: ("Not covered", ":material-circle-outline:"), 1: ("Covered", ":material-circle-half-full:"),
          2: ("Aligned", ":material-check-circle-outline:"), 3: ("Tested", ":material-check-decagram:")}

# Facets: Material tags on record pages; each facet has a listing page at tags/<facet>/.
FACETS = {
    "type": ("Type (EIRA)", "Resources by EIRA type"),
    "role": ("Role", "Resources by role"),
    "building-block": ("Building block", "Records by building block"),
    "component": ("Component", "Resources by Blueprint component"),
    "work-strand": ("Work strand", "Records by work strand"),
    "mim": ("MIM", "Records by MIM"),
    "audience": ("Audience", "Records by audience"),
    "pilot": ("Used by pilot", "Resources by the pilots that use them"),
    "class": ("Class", "Records by class"),
}
CATALOGUE_FACETS = ["type", "role", "building-block", "component", "work-strand", "mim", "pilot"]

# Field labels where the shapes give none, or give several (dcat:theme, by the value's list).
THEME_LABELS = {"rtype": "Kind", "ws": "Work strand", "bb": "Building block", "comp": "Blueprint component", "mim": "MIM",
                "theme": "Data theme"}
FIELD_ORDER = ["dcterms:type", "dcterms:publisher", "dcat:landingPage", "doap:repository", "foaf:homepage",
               "skos:altLabel", "dcterms:conformsTo", "dcterms:requires", "dcterms:isPartOf", "dcterms:subject",
               "dcat:theme", "dcterms:audience", "ldt4ssc:stage", "dcterms:spatial", "dcterms:contributor",
               "earl:subject", "earl:test", "earl:assertedBy", "earl:mode", "earl:result", "dcat:resource",
               "rdfs:seeAlso", "dcterms:source"]
NOT_FIELDS = {"id", "type", "hub", "dcterms:title", "foaf:name", "skos:prefLabel", "dcterms:description",
              "skos:definition", "dcterms:references"}
FALLBACK_LABELS = {"dcterms:type": "Type (EIRA)", "dcterms:source": "Source", "earl:result": "Result"}
# Who points at a record, through which field: the heading of that section on its page.
INBOUND = [("dcterms:requires", "Used by"), ("dcterms:conformsTo", "Implemented by"),
           ("dcterms:subject@test", "Tests that check it"), ("dcterms:isPartOf", "Has parts"),
           ("dcterms:publisher", "Publisher of"), ("dcterms:contributor", "Partner in"),
           ("dcterms:subject", "Subject of"), ("earl:test", "Test results"), ("earl:assertedBy", "Results of this test"),
           ("dcat:resource", "Presented on"), ("rdfs:seeAlso", "See also from")]
CLASS_ORDER = ["ldt4ssc:Pilot", "ldt4ssc:Demonstrator", "ldt4ssc:UseCase", "adms:Asset", "foaf:Organization",
               "ldt4ssc:OpenCall", "ldt4ssc:HubPage", "ldt4ssc:PilotUpdate", "earl:Assertion",
               "ldt4ssc:GlossaryTerm", "foaf:Document"]


def esc(text) -> str:
    """Text safe inside a Markdown link label or a table cell."""
    return re.sub(r"([\[\]|*_`<>])", r"\\\1", str(text)).replace("\n", " ")


def front_matter(fields: dict, comment: str = "") -> str:
    out = yaml.safe_dump({k: v for k, v in fields.items() if v not in (None, "", [])},
                         allow_unicode=True, sort_keys=False, width=1000)
    return "---\n" + comment + out + "---\n\n"


def rel(here: str, target: str) -> str:
    """A link from the page `here` to the file `target`, both relative to docs/."""
    path, _, anchor = target.partition("#")
    out = posixpath.relpath(path, posixpath.dirname(here) or ".")
    return out + ("#" + anchor if anchor else "")


def source_md(source) -> str:
    """A record's source for a page. The pilot registry is a published Google Sheet: name it, never link it."""
    s = str(source or "")
    if "docs.google.com" in s:
        return "the pilot registry"
    m = re.fullmatch(r"(.+?)\s*\((https?://[^\s)]+)\)", s.strip())
    if m:   # "Blueprint v1, Section 2 (https://…)": the name, linked
        return f"[{esc(m.group(1))}]({m.group(2)})"
    if not s.startswith(("http://", "https://")):
        return esc(s)
    if "pilot-profiles" in s:
        return f"[the pilot's profile]({s})"
    m = re.search(r"/blob/([0-9a-f]{7,40})/(.*)$", s)
    if m:
        return f"[`{m.group(2).rsplit('/', 1)[-1]}` at {m.group(1)[:7]}]({s})"
    return f"<{s}>"


def one_line(text, limit: int = 300) -> str:
    text = re.sub(r"\s+", " ", re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", str(text or ""))).strip()
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"


class Site:
    """The Knowledge Base, what is derived from it, and where each id's page is."""

    def __init__(self, kb: kblib.KnowledgeBase | None = None, mentions: bool = True):
        from rdflib import URIRef
        from rdflib.namespace import DCTERMS, RDF, RDFS, SKOS

        self.kb = kb = kb or kblib.KnowledgeBase()
        self.linker = kblib.Linker(kb)
        self.mentions = kblib.compute_mentions(kb, self.linker) if mentions else {}
        self.d = kblib.Derived(kb, self.mentions)
        v = self.v = kb.vocab

        # Lists: each value's list (its scheme), label, definition and the pages they appear on.
        self.schemes: dict[str, dict] = {}
        for s in v.subjects(RDF.type, SKOS.ConceptScheme):
            iri = str(s)
            folder = iri[len(ID_BASE):].strip("/") if iri.startswith(ID_BASE) else iri.rstrip("/").rsplit("/", 1)[-1]
            self.schemes[iri] = {"iri": iri, "folder": folder, "title": str(v.value(s, DCTERMS.title) or folder),
                                 "description": str(v.value(s, DCTERMS.description) or v.value(s, RDFS.comment) or ""),
                                 "source": str(v.value(s, DCTERMS.source) or ""), "values": []}
        self.scheme_of: dict[str, dict] = {}
        for c in set(v.subjects(RDF.type, SKOS.Concept)):
            sc = v.value(c, SKOS.inScheme) or v.value(c, SKOS.topConceptOf) or v.value(None, SKOS.hasTopConcept, c)
            if sc is not None and str(sc) in self.schemes:
                cid = compact(str(c))
                self.scheme_of[cid] = self.schemes[str(sc)]
                self.schemes[str(sc)]["values"].append(cid)
        # The four roles are collections of resource types, listed on their own page.
        self.schemes[ID_BASE + "role"] = {"iri": ID_BASE + "role", "folder": "role", "title": "Role",
                                          "description": "The four roles of a resource in the Blueprint explorer. "
                                                         "Each groups resource types.",
                                          "source": "kb/model/vocab/resource-type.ttl", "values": []}
        for rid, _ in ROLES:
            self.scheme_of[rid] = self.schemes[ID_BASE + "role"]
            self.schemes[ID_BASE + "role"]["values"].append(rid)
        self.definition = {compact(str(s)): str(o) for s, o in v.subject_objects(SKOS.definition)}
        self.alt = defaultdict(list)
        for s, o in v.subject_objects(SKOS.altLabel):
            self.alt[compact(str(s))].append(str(o))
        self.scope = {compact(str(s)): str(o) for s, o in v.subject_objects(SKOS.scopeNote)}
        self.narrower = defaultdict(list)
        for child, parents in self.d.broader.items():
            for p in parents:
                self.narrower[p].append(child)
        self.close = defaultdict(list)
        for s, o in v.subject_objects(SKOS.closeMatch):
            self.close[compact(str(s))].append(compact(str(o)))
        self.members = defaultdict(list)
        for c, m in v.subject_objects(SKOS.member):
            self.members[compact(str(c))].append(compact(str(m)))
        self.high_level = {c: self.scope.get(c, "").split(":", 1)[-1].strip() for c in self.d.components}

        # Field labels from the shapes (sh:name), per class.
        self.field_labels = self._shape_labels()

        # Pages that are not record pages: pilots, Hub pages, updates and other site pages.
        self.pilot_page = {}
        for p in sorted(DOCS.glob("journey/pilots/*/*/index.md")):
            pid = f"pilot:{p.parent.name}"
            if pid in kb.by_id:
                self.pilot_page[pid] = p.relative_to(DOCS).as_posix()
        self.doc_path = {r.id: r.path.relative_to(DOCS).as_posix() for r in kb.pages + kb.updates + kb.documents}
        self.doc_title = {r.id: r.title for r in kb.documents}

        # Who points at each id, through which field.
        self.inbound: dict[str, list[tuple[str, str]]] = defaultdict(list)
        for r in kb.records + kb.pages:
            for key, value in r.fields.items():
                if key in ("id", "type", "hub", "dcterms:references"):
                    continue
                for path, cid in kblib.field_ids(value, key):
                    if "/" in path:
                        continue
                    if key == "dcterms:subject" and self.d.role.get(r.id) == "role:test":
                        path = "dcterms:subject@test"
                    self.inbound[cid].append((r.id, path))

        # Removed records.
        self.removed = []
        removed = KB / "REMOVED.csv"
        if removed.exists():
            with removed.open(encoding="utf-8", newline="") as f:
                self.removed = [row for row in csv.DictReader(f) if row.get("id")]

        self.pilots = sorted((r for r in kb.records if r.type == "ldt4ssc:Pilot"), key=lambda r: r.title.lower())
        self.resources = [r for r in kb.records if r.type == "adms:Asset"]

        # The Blueprint's tool tables (section 6.2), by record and by component.
        self.removed_ids = {row["id"] for row in self.removed}
        self.bp_rows: dict[str, list[dict]] = defaultdict(list)
        self.bp_by_comp: dict[str, list[dict]] = defaultdict(list)
        for row in kblib.blueprint_tools():
            if row["record"] in kb.by_id:
                self.bp_rows[row["record"]].append(row)
            for c in row["components"]:
                if not any(x["tool"] == row["tool"] for x in self.bp_by_comp[c]):
                    self.bp_by_comp[c].append(row)

    # -- labels and addresses ------------------------------------------------

    def _shape_labels(self) -> dict[str, dict[str, str]]:
        from rdflib import Graph, URIRef
        from rdflib.namespace import RDF, SH
        g = Graph().parse(MODEL / "shapes.ttl")
        out: dict[str, dict[str, str]] = {}
        for shape in g.subjects(RDF.type, SH.NodeShape):
            target = g.value(shape, SH.targetClass)
            if target is None:
                continue
            labels = out.setdefault(compact(str(target)), {})
            for p in g.objects(shape, SH.property):
                path, name = g.value(p, SH.path), g.value(p, SH.name)
                if isinstance(path, URIRef) and name is not None and str(name) != "Classification":
                    labels.setdefault(compact(str(path)), str(name))
        return out

    def label(self, cid: str) -> str:
        if cid in self.kb.by_id:
            return self.kb.by_id[cid].title
        if cid in self.doc_title:
            return self.doc_title[cid]
        if cid.startswith("role:"):
            return dict(ROLES).get(cid, cid)
        return self.kb.label(cid)

    def class_label(self, cls: str) -> str:
        return kblib.CLASS_LABELS.get(cls, "Page" if cls == "foaf:Document" else cls)

    def page_of(self, cid: str) -> str | None:
        """The page (a file under docs/, generated or not) where an id resolves, with its anchor."""
        if cid in self.pilot_page:
            return self.pilot_page[cid]
        if cid in self.doc_path:
            return self.doc_path[cid]
        if cid in self.kb.by_id:
            return kblib.page_path(cid) + "index.md"
        if cid.startswith("comp:"):
            return f"id/component/{cid[5:]}/index.md"
        scheme = self.scheme_of.get(cid)
        if scheme:
            return f"id/{scheme['folder']}/index.md#{anchor(cid)}"
        return None

    def link(self, cid: str, here: str | None = None, text: str | None = None) -> str:
        """A Markdown link to an id's page (resolved by the link processor), or to a site page."""
        label = esc(text if text is not None else self.label(cid))
        if cid.startswith("<"):   # a site page without a record
            return f"[{label}]({rel(here, self.doc_path[cid])})" if here else label
        if self.page_of(cid) is None:
            return label
        return f"[{label}]({cid})"

    def links(self, ids, here=None) -> str:
        return ", ".join(self.link(x, here) for x in ids)

    def resolve(self, href: str, source: Path | None) -> tuple[str, str | None] | None:
        """For the link processor: the page an explicit link leads to, and the record it names."""
        base, _, frag = href.strip().partition("#")
        rid = self.linker.resolve_href(href, source)
        if rid:
            target = self.page_of(rid)
        elif is_curie(base) and (base in self.scheme_of or base.startswith("comp:")):
            target = self.page_of(base)
        else:
            return None
        if target is None:
            return None
        if frag and "#" not in target:
            target += "#" + frag
        return target, rid

    def tags_of(self, r: Record) -> list[str]:
        def tag(facet, cid):
            return f"{FACETS[facet][0]}: {self.label(cid)}"
        themes = r.values("dcat:theme")
        out = []
        if r.type == "adms:Asset":
            if r.fields.get("dcterms:type"):
                out.append(tag("type", r.fields["dcterms:type"]))
            if self.d.role.get(r.id):
                out.append(tag("role", self.d.role[r.id]))
        else:
            out.append(f"{FACETS['class'][0]}: {self.class_label(r.type)}")
        out += [tag("building-block", t) for t in themes if t.startswith("bb:")]
        out += [tag("component", c) for c in self.d.resource_components.get(r.id, [])]
        out += [tag("work-strand", t) for t in themes if t.startswith("ws:")]
        out += [tag("mim", t) for t in themes if t.startswith("mim:")]
        out += [tag("audience", a) for a in r.values("dcterms:audience")]
        if r.type == "adms:Asset":
            out += [tag("pilot", p.id) for p in self.pilots if r.id in self.d.pilot_resources(p)]
        return list(dict.fromkeys(out))

    # -- record pages ----------------------------------------------------------

    def usecase_page(self, r: Record) -> str:
        """A use case: what it is, the pilot that runs it, and the pilot's other use cases."""
        here = self.page_of(r.id)
        pilots = [s for s, path in self.inbound.get(r.id, []) if path == "dcterms:subject"
                  and s in self.kb.by_id and self.kb.by_id[s].type == "ldt4ssc:Pilot"]
        names = ", ".join(self.kb.by_id[p].title for p in pilots) or "The pilot"
        desc = str(r.fields.get("dcterms:description") or "").strip()
        out = [front_matter({"title": r.title, "description": one_line(desc) or f"A use case of {names}.",
                             "kb_tags": self.tags_of(r), "hide": ["tags"]}),
               f"# {r.title}\n"]
        if pilots:
            out.append('<p class="kb-eyebrow kb-meta" markdown>Use case of ' + ", ".join(self.link(p) for p in pilots) + "</p>\n")
        out.append((desc or f"*{esc(names)} has not described this use case yet.*") + "\n")
        rows = []
        if r.values("dcat:theme"):
            rows.append((":material-tag-multiple-outline: Data themes", self.links(r.values("dcat:theme"))))
        for p in pilots:
            pr = self.kb.by_id[p]
            rows.append((":material-flag-outline: Pilot", self.link(p) + (
                f" · {esc(one_line(pr.fields.get('dcterms:description', ''), 160))}" if pr.fields.get("dcterms:description") else "")))
            if pr.values("dcterms:spatial"):
                rows.append((":material-map-marker-outline: Places", self.links(pr.values("dcterms:spatial"))))
            if pr.fields.get("ldt4ssc:stage"):
                rows.append((":material-stairs: Stage", self.link(pr.fields["ldt4ssc:stage"])))
        if rows:
            out.append('<div class="kb-meta kb-facts" markdown>\n\n' + "\n".join(f"{n}\n:   {v}\n" for n, v in rows) + "\n</div>\n")
        if r.text.strip():
            out.append(r.text.strip() + "\n")
        for p in pilots:
            others = [u for u in self.kb.by_id[p].values("dcterms:subject") if u != r.id and u in self.kb.by_id]
            if others:
                out.append(f"## Other use cases of {esc(self.kb.by_id[p].title)}\n")
                out.append('<div class="kb-meta kb-chiprow" markdown>\n\n' +
                           " ".join(f"[{esc(self.label(u))}]({u}){{ .kb-tag }}" for u in others) + "\n\n</div>\n")
        out.append(self.data_block(r, here))
        return "\n".join(out)

    def record_page(self, r: Record) -> str:
        if r.type == "ldt4ssc:UseCase":
            return self.usecase_page(r)
        here = self.page_of(r.id)
        desc = r.fields.get("dcterms:description") or r.fields.get("skos:definition") or ""
        # The facts below list the same values as the tags; the tags still feed the listings under tags/.
        out = [front_matter({"title": r.title, "description": one_line(desc) or None, "kb_tags": self.tags_of(r),
                             "hide": ["tags"]}),
               f"# {r.title}\n"]
        if r.type == "ldt4ssc:GlossaryTerm" and r.values("skos:altLabel"):
            out.append(f'<div class="kb-meta" markdown>\n\n**Abbreviation:** '
                       f'{", ".join(esc(a) for a in r.values("skos:altLabel"))}\n\n</div>\n')
        if desc:
            out.append(str(desc).strip() + "\n")
        elif r.type == "ldt4ssc:GlossaryTerm":
            out.append("*No definition yet.*\n")
        out.append(self.fields_block(r, here))
        if r.text.strip():
            out.append(r.text.strip() + "\n")
        out.append(self.links_in_block(r.id, here))
        if r.type == "ldt4ssc:GlossaryTerm":
            out.append(f"[All terms in the Glossary]({rel(here, 'glossary/index.md#' + anchor(r.id))})\n")
        out.append(self.data_block(r, here))
        return "\n".join(out)

    def field_rows(self, r: Record) -> list[tuple[str, str]]:
        labels = self.field_labels.get(r.type, {})
        rows = []
        keys = sorted((k for k in r.fields if k not in NOT_FIELDS),
                      key=lambda k: FIELD_ORDER.index(k) if k in FIELD_ORDER else len(FIELD_ORDER))
        for key in keys:
            if r.type == "ldt4ssc:GlossaryTerm" and key == "skos:altLabel":
                continue
            if key == "dcterms:source":   # a harvested record's source is in its data line, below
                if not r.harvested:
                    rows.append((labels.get(key) or "Source", source_md(r.fields[key])))
                continue
            values = r.values(key)
            if key == "dcat:theme":
                by_list = defaultdict(list)
                for t in values:
                    by_list[t.split(":", 1)[0]].append(t)
                for prefix, ids in by_list.items():
                    rows.append((THEME_LABELS.get(prefix, "Classification"), self.links(ids)))
                continue
            if key == "earl:result":
                res = r.fields[key] or {}
                if res.get("earl:outcome"):
                    rows.append(("Outcome", self.link(res["earl:outcome"])))
                if res.get("dcterms:date"):
                    rows.append(("Date", esc(res["dcterms:date"])))
                continue
            label = labels.get(key) or FALLBACK_LABELS.get(key) or key
            if key == "dcterms:type" and any(str(v).startswith("eira:") for v in values):
                label = "Type (EIRA)"   # EIRA terms always say so
            rows.append((label, self.values_md(values)))
            if key == "dcterms:type" and r.type == "adms:Asset":
                if self.d.role.get(r.id):
                    rows.append(("Role", self.link(self.d.role[r.id])))
                if self.d.resource_components.get(r.id):
                    rows.append(("Blueprint components", self.links(self.d.resource_components[r.id])))
                if self.bp_rows.get(r.id):
                    rows.append(("Listed by the Blueprint", self.bp_listing(self.bp_rows[r.id])))
        return rows

    def values_md(self, values) -> str:
        out = []
        for v in values:
            if isinstance(v, str) and is_curie(v) and (v in self.kb.by_id or self.page_of(v)):
                out.append(self.link(v))
            elif isinstance(v, str) and v.startswith(("http://", "https://")):
                out.append(f"<{v}>")
            else:
                out.append(esc(v))
        return ", ".join(out)

    def fields_block(self, r: Record, here: str) -> str:
        rows = self.field_rows(r)
        if not rows:
            return ""
        body = "\n".join(f"{name}\n:   {value}\n" for name, value in rows)
        return f'<div class="kb-meta kb-facts" markdown>\n\n{body}\n</div>\n'

    def links_in_block(self, cid: str, here: str) -> str:
        sections = []
        groups = defaultdict(list)
        for src, path in self.inbound.get(cid, []):
            groups[path].append(src)
        for path, heading in INBOUND:
            if groups.get(path):
                sections.append((heading, groups.pop(path)))
        for path, srcs in sorted(groups.items()):
            sections.append((f"Linked from ({path})", srcs))
        if self.mentions.get(cid):
            sections.append(("Mentions", sorted(self.mentions[cid])))
        if self.d.mentioned_in.get(cid):
            sections.append(("Mentioned in", sorted(self.d.mentioned_in[cid])))
        if not sections:
            return ""
        out = ['<div class="kb-meta" markdown>\n']
        for heading, ids in sections:
            out.append(f"## {heading}\n")
            out.append(self.grouped_list(ids, here))
        out.append("</div>\n")
        return "\n".join(out)

    def grouped_list(self, ids, here: str) -> str:
        """A list of links, grouped by class when there are several."""
        by_class = defaultdict(list)
        for x in dict.fromkeys(ids):
            cls = self.kb.by_id[x].type if x in self.kb.by_id else "foaf:Document"
            by_class[cls].append(x)
        classes = sorted(by_class, key=lambda c: CLASS_ORDER.index(c) if c in CLASS_ORDER else 99)
        lines = []
        for cls in classes:
            items = sorted(by_class[cls], key=lambda x: self.label(x).lower())
            links = ", ".join(self.link(x, here) for x in items)
            lines.append(f"- **{self.class_label(cls)}:** {links}" if len(classes) > 1 else
                         "\n".join(f"- {self.link(x, here)}" for x in items))
        return "\n".join(lines) + "\n"

    def data_block(self, r: Record, here: str) -> str:
        parts = ["[Turtle](index.ttl)", "[JSON-LD](index.jsonld)"]
        if r.harvested and r.fields.get("dcterms:source"):
            parts.append(f"harvested from {source_md(r.fields['dcterms:source'])}")
        else:
            parts.append(f"record file [{r.rel}]({REPO}/blob/main/{r.rel})")
        return '<div class="kb-meta kb-dataline" markdown>\n\n' \
               f':material-database: `{r.id}` · ' + " · ".join(parts) + "\n\n</div>\n"

    # -- the record's data, beside its page ------------------------------------

    def record_graph(self):
        """Records, pages and updates, with their mentions (as kb.py build writes kb.ttl)."""
        from rdflib import URIRef
        from rdflib.namespace import DCTERMS
        g = kblib.records_graph(self.kb)
        for src, targets in self.mentions.items():
            s = URIRef(src[1:-1]) if src.startswith("<") else URIRef(expand(src))
            for t in targets:
                g.add((s, DCTERMS.references, URIRef(expand(t))))
        return g

    def record_turtle(self, g, cid: str) -> str:
        from rdflib import Graph, URIRef
        sub = Graph()
        kblib.bind_prefixes(sub)
        for t in g.cbd(URIRef(expand(cid))):
            sub.add(t)
        return sub.serialize(format="turtle")

    def record_jsonld(self, r: Record) -> str:
        node = {"@context": f"{HUB}/ns/context.jsonld", **kblib.jsonld_node(r)}
        if self.mentions.get(r.id):
            node["dcterms:references"] = sorted(self.mentions[r.id])
        return json.dumps(node, indent=2, ensure_ascii=False) + "\n"

    # -- lists -------------------------------------------------------------------

    def list_order(self, scheme: dict) -> list[str]:
        values = scheme["values"]
        if scheme["folder"] == "stage":
            return [s for s in STAGE_ORDER if s in values] + sorted(set(values) - set(STAGE_ORDER))
        if scheme["folder"] == "role":
            return values
        tops = [x for x in values if not any(b in values for b in self.d.broader.get(x, []))]
        out = []

        def walk(x):
            out.append(x)
            for c in sorted(self.narrower.get(x, []), key=lambda c: self.label(c).lower()):
                if c in values and c not in out:
                    walk(c)
        for t in sorted(tops, key=lambda c: self.label(c).lower()):
            walk(t)
        return out

    def concept_facts(self, cid: str, scheme: dict, shown_under: str | None) -> list[tuple[str, str]]:
        """What a list page says about one value, besides its definition."""
        rows = []
        if self.alt.get(cid):
            rows.append(("Other names", ", ".join(esc(a) for a in self.alt[cid])))
        broader = [b for b in self.d.broader.get(cid, []) if b != shown_under]
        if broader:
            rows.append(("Building blocks" if cid.startswith("comp:") else "Broader", self.links(broader)))
        if self.close.get(cid):
            rows.append(("Closest EIRA", self.links(self.close[cid])))
        if cid.startswith("role:") and self.members.get(cid):
            rows.append(("Resource types", self.links(sorted(self.members[cid], key=lambda c: self.label(c)))))
        if cid.startswith("theme:"):   # a data theme: its use cases, and the pilots they belong to
            ucs = sorted({x for x, _ in self.inbound.get(cid, []) if x in self.kb.by_id
                          and self.kb.by_id[x].type == "ldt4ssc:UseCase"}, key=lambda x: self.label(x).lower())
            if ucs:
                rows.append(("Use cases", self.links(ucs)))
                rows.append(("Pilots", self.links([p.id for p in self.pilots if set(p.values("dcterms:subject")) & set(ucs)])))
        return rows

    def concept_count(self, cid: str) -> int:
        return len(self.inbound.get(cid, [])) + (sum(cid in self.d.resource_components.get(r.id, []) for r in self.resources)
                                                 if cid.startswith("comp:") else 0)

    def concept_md(self, cid: str, scheme: dict, level: int, shown_under: str | None, card: bool) -> str:
        """One value of a list: a card, or (with narrower values) a section holding their cards."""
        facts = self.concept_facts(cid, scheme, shown_under)
        n = self.concept_count(cid)
        foot = [f"`{cid}`"]
        if n and not cid.startswith("theme:"):
            foot.append(f"{n} record{'s' if n != 1 else ''}")
        title = esc(self.label(cid))
        if cid.startswith("comp:"):   # the title leads to the component's page (links in headings are not resolved later)
            title = f"[{title}]({rel('id/' + scheme['folder'] + '/index.md', self.page_of(cid))})"
        body = [f"{'#' * level} {title} {{ #{anchor(cid)} }}\n"]
        if self.definition.get(cid):
            body.append(self.definition[cid] + "\n")
        if facts:
            body.append('<div class="kb-meta kb-facts kb-facts--compact" markdown>\n\n' +
                        "\n".join(f"{k}\n:   {v}\n" for k, v in facts) + "\n</div>\n")
        body.append(f'<p class="kb-meta kb-concept__foot" markdown>{" · ".join(foot)}</p>\n')
        if not card:
            return f'<div class="kb-concept-head" markdown>\n\n' + "\n".join(body) + "\n</div>\n"
        colour = ""
        if cid.startswith("comp:") and self.high_level.get(cid):
            colour = f' style="--kb-c:var(--kb-hlc-{re.sub(r"[^a-z0-9]+", "-", self.high_level[cid].lower()).strip("-")})"'
        return f'<div class="kb-concept"{colour} markdown>\n\n' + "\n".join(body) + "\n</div>\n"

    def list_page(self, scheme: dict) -> str:
        here = f"id/{scheme['folder']}/index.md"
        values = scheme["values"]
        order = self.list_order(scheme)
        out = [front_matter({"title": scheme["title"], "description": one_line(scheme["description"]) or None}),
               f"# {scheme['title']}\n"]
        if scheme["description"]:
            out.append(scheme["description"] + "\n")
        meta = [f"{len(values)} values"]
        if scheme["source"]:
            meta.append(f"Source: {source_md(scheme['source'])}")
        meta.append(f"Address: <{scheme['iri']}>")
        meta.append("[All lists in Turtle](" + GRAPH + "vocab.ttl)")
        out.append('<p class="kb-meta kb-dataline kb-dataline--top" markdown>' + " · ".join(meta) + "</p>\n")

        children = {cid: [c for c in order if c in self.narrower.get(cid, [])] for cid in order}
        tops = [c for c in order if not any(b in values for b in self.d.broader.get(c, []))]
        if scheme["folder"] == "component":   # by the Blueprint's high-level components, as in the explorer
            groups = [(h, [c for c in order if self.high_level.get(c) == h]) for h in HIGH_LEVEL]
            groups.append(("", [c for c in order if self.high_level.get(c) not in HIGH_LEVEL]))
            for h, ids in groups:
                if not ids:
                    continue
                if h:
                    slug = re.sub(r"[^a-z0-9]+", "-", h.lower()).strip("-")
                    out.append(f'## {esc(h)} {{ #{slug} .kb-layer__title style="--kb-c:var(--kb-hlc-{slug})" }}\n')
                out.append('<div class="kb-concepts" markdown>\n')
                out.extend(self.concept_md(c, scheme, 3, None, True) for c in ids)
                out.append("</div>\n")
            return "\n".join(out)

        def render(ids, level, parent):
            leaves = [c for c in ids if not children.get(c)]
            if leaves:   # values without narrower ones: a grid of cards
                out.append('<div class="kb-concepts" markdown>\n')
                out.extend(self.concept_md(c, scheme, min(level, 6), parent, True) for c in leaves)
                out.append("</div>\n")
            for c in ids:   # values with narrower ones: a section, its cards below
                if children.get(c):
                    out.append(self.concept_md(c, scheme, min(level, 6), parent, False))
                    render(children[c], level + 1, c)

        render(tops, 2, None)
        return "\n".join(out)

    # -- components and the explorer -----------------------------------------------

    def component_resources(self, comp: str) -> dict[str, list[str]]:
        by_role = {r: [] for r, _ in ROLES}
        for r in self.resources:
            if comp in self.d.resource_components.get(r.id, []):
                by_role.setdefault(self.d.role.get(r.id) or "role:tool", []).append(r.id)
        # Tests and assessments: also the tests that check the component's standards (dcterms:subject).
        for std in by_role["role:standard"]:
            by_role["role:test"] += [t for t in self.d.tests_of.get(std, []) if t not in by_role["role:test"]]
        rec = self.d.recommends.get(comp, [])
        for role in by_role:
            by_role[role].sort(key=lambda x: (x not in rec, self.label(x).lower()))
        return by_role

    @staticmethod
    def bp_section(table: str) -> str:
        """A link to a table of the Blueprint's section 6.2."""
        section, anchor = kblib.BLUEPRINT_TABLES[table]
        return f"[§{section}]({kblib.BLUEPRINT_TOOLS_SOURCE}#{anchor})"

    def bp_listing(self, rows: list[dict]) -> str:
        """Components a record is listed under, with the tables that list it."""
        comps = list(dict.fromkeys(c for row in rows for c in row["components"]))
        tables = list(dict.fromkeys(row["table"] for row in rows))
        return self.links(comps) + " (" + ", ".join(self.bp_section(t) for t in tables) + ")"

    def bp_tools_md(self, comp: str) -> str:
        """The tools the Blueprint lists for a component: the Knowledge Base record, or the Blueprint's link."""
        rows = self.bp_by_comp.get(comp, [])
        if not rows:
            return ""
        out = []
        for row in rows:
            if row["record"] in self.kb.by_id:
                out.append(self.link(row["record"]))
            else:
                why = "removed from the Knowledge Base" if row["record"] in self.removed_ids else "not in the Knowledge Base yet"
                out.append(f"[{esc(row['tool'])}]({row['url']}) ({why})")
        tables = list(dict.fromkeys(row["table"] for row in rows))
        return ", ".join(out) + " (" + ", ".join(self.bp_section(t) for t in tables) + ")"

    def component_page(self, comp: str) -> str:
        here = f"id/component/{comp[5:]}/index.md"
        title = self.label(comp)
        out = [front_matter({"title": title, "description": one_line(self.definition.get(comp)) or None}),
               f"# {title}\n"]
        if self.definition.get(comp):
            out.append(self.definition[comp] + "\n")
        rec = self.d.recommends.get(comp, [])
        rows = [("High-level component", esc(self.high_level.get(comp, ""))),
                ("Building blocks", self.links(self.d.comp_bbs.get(comp, []))),
                ("Closest EIRA building blocks", self.links(self.d.comp_close.get(comp, [])) or "None"),
                ("Recommended standards", self.links(rec) if rec else
                 "None yet, so pilots can reach adherence level 1 (covered) only. " + NO_STANDARD.get(comp, ""))]
        if self.bp_tools_md(comp):
            rows.append(("Example tools in the Blueprint", self.bp_tools_md(comp)))
        out.append('<div class="kb-meta kb-facts" markdown>\n\n' + "\n".join(f"{n}\n:   {v}\n" for n, v in rows) + "\n</div>\n")
        by_role = self.component_resources(comp)
        tabs = ['<div class="kb-meta" markdown>\n']
        for role, name in ROLES:
            ids = by_role.get(role, [])
            tabs.append(f'=== "{name} ({len(ids)})"\n')
            if not ids:
                tabs.append("    None in the Knowledge Base yet.\n")
                continue
            if role == "role:test":
                tabs.append("    | Test | Method | Checks | |\n    |---|---|---|---|")
                for x in ids:
                    r = self.kb.by_id[x]
                    method = self.links(r.values("dcterms:conformsTo")) or esc(self.label(r.fields.get("dcterms:type", "")))
                    run = ""
                    if r.fields.get("dcterms:type") == "eira:ConformanceTestingApplicationService" and r.fields.get("dcat:landingPage"):
                        run = f"[Run online]({r.fields['dcat:landingPage']}){{ .md-button }}"
                    tabs.append(f"    | {self.link(x)} | {method} | {self.links(r.values('dcterms:subject'))} | {run} |")
            elif role == "role:standard":
                tabs.append("    | Standard | Recommended | Used by |\n    |---|---|---|")
                for x in ids:
                    star = ':material-star: <span class="kb-badge">Recommended</span>' if x in rec else ""
                    tabs.append(f"    | {self.link(x)} | {star} | {self.used_by_pilots(x)} |")
            else:
                tabs.append("    | Resource | Type | Used by |\n    |---|---|---|")
                for x in ids:
                    r = self.kb.by_id[x]
                    tabs.append(f"    | {self.link(x)} | {self.links(r.values('dcterms:type'))} | {self.used_by_pilots(x)} |")
            tabs.append("")
        tabs.append("</div>\n")
        out.append("\n".join(tabs))
        out.append(f"[:octicons-arrow-left-24: Blueprint explorer]({rel(here, 'blueprint/explorer/index.md')}) · "
                   f"[The Blueprint]({BLUEPRINT}) · [All components]({rel(here, 'id/component/index.md')})\n")
        return "\n".join(out)

    def used_by_pilots(self, rid: str) -> str:
        pilots = [p.id for p in self.pilots if rid in self.d.pilot_resources(p)]
        return self.links(pilots)

    def explorer_page(self) -> str:
        here = "blueprint/explorer/index.md"
        out = [front_matter({"title": "Blueprint explorer",
                             "description": "The Knowledge Base mapped onto the LDT4SSC Interoperability Blueprint: "
                                            "for each layer and component, the Blueprint's example tools and "
                                            "specifications, and what the Knowledge Base has.",
                             "hide": ["navigation", "toc"]}),   # the component blocks need the width
               "# Blueprint explorer\n",
               "The Knowledge Base mapped onto the [LDT4SSC Interoperability Blueprint](" + BLUEPRINT + "). For each "
               "layer of the Blueprint's architecture and each of its components, see the example tools the Blueprint "
               "lists in [section 6.2](" + kblib.BLUEPRINT_TOOLS_SOURCE + "#define-implement) and whether the "
               "Knowledge Base has them, the specifications it recommends, and the other resources the Knowledge Base "
               "has for that component. Pick a building block to see the resources aligned with it too, including "
               "those no component holds yet.\n"]
        # docs/js/kb_explorer.js draws the explorer here; without JavaScript, the components by layer.
        out.append('<div class="kb-explorer kb-meta" markdown>\n')
        groups = defaultdict(list)
        for c in self.d.components:
            groups[self.high_level.get(c, "")].append(c)
        for hlc in HIGH_LEVEL + sorted(set(groups) - set(HIGH_LEVEL)):
            comps = sorted(groups.get(hlc, []), key=lambda c: self.label(c).lower())
            if comps:
                out.append(f"### {esc(hlc or 'Other')}\n")
                out.append("\n".join(f"- [{esc(self.label(c))}]({c})" +
                                     (f": {self.bp_tools_md(c)}" if self.bp_tools_md(c) else "") for c in comps) + "\n")
        out.append("</div>\n")
        out.append("## Blueprint adherence of the pilots\n")
        out.append(LEGEND + "\n")
        out.append('<div class="kb-meta" markdown>\n')
        out.append("| Pilot | " + " | ".join(LEVELS[n][0] for n in range(4)) + " |\n|---|---|---|---|---|")
        for p in self.pilots:
            counts = [sum(1 for a in self.d.adherence[p.id].values() if a["level"] == n) for n in range(4)]
            link = f"[{esc(p.title)}]({rel(here, f'blueprint/adherence/{p.id[6:]}/index.md')})"
            out.append(f"| {link} | " + " | ".join(str(n) for n in counts) + " |")
        out.append("\n</div>\n")
        return "\n".join(out)

    # -- adherence -------------------------------------------------------------

    def level_md(self, a: dict) -> str:
        name, icon = LEVELS[a["level"]]
        out = f'<span class="kb-level kb-level-{a["level"]}">{icon} {name}</span>'
        if a["failed"]:
            out += ' <span class="kb-failed">:material-alert: failed</span>'
        if not a["recommends"]:
            out += ' <span class="kb-badge" title="No recommended standard: level 1 at most">max 1</span>'
        return out

    def adherence_rows(self, pilot_id: str, here: str, compact_table: bool = False) -> list[str]:
        rows = []
        adh = self.d.adherence.get(pilot_id, {})
        comps = sorted(adh, key=lambda c: (-adh[c]["level"], HIGH_LEVEL.index(self.high_level[c])
                                           if self.high_level.get(c) in HIGH_LEVEL else 99, self.label(c).lower()))
        for c in comps:
            a = adh[c]
            if compact_table:
                if a["level"]:
                    rows.append(f"| {self.link(c)} | {self.level_md(a)} | {self.links(a['resources'])} |")
                continue
            results = []
            for x in a["results"]:
                res = self.kb.by_id[x]
                outcome = (res.fields.get("earl:result") or {}).get("earl:outcome", "")
                results.append(f"{self.link(x)} ({esc(self.label(outcome))})")
            rows.append(f"| {self.link(c)} | {self.level_md(a)} | {self.links(a['resources'])} | {', '.join(results)} |")
        return rows

    def adherence_page(self, pilot: Record) -> str:
        here = f"blueprint/adherence/{pilot.id[6:]}/index.md"
        out = [front_matter({"title": f"Blueprint adherence: {pilot.title}",
                             "description": f"How {pilot.title} covers each component of the LDT4SSC Interoperability "
                                            f"Blueprint, from the resources it uses and its test results."}),
               f"# Blueprint adherence: {pilot.title}\n", LEGEND + "\n",
               f"Computed at each build from the resources {self.link(pilot.id)} uses or produced and from its latest "
               f"test results. A component whose Blueprint recommends no standard can reach level 1 only (*max 1*).\n",
               '<div class="kb-meta" markdown>\n',
               "| Component | Level | Resources that count | Latest results |\n|---|---|---|---|"]
        out += self.adherence_rows(pilot.id, here)
        out.append("\n</div>\n")
        out.append(f"[:octicons-arrow-left-24: {esc(pilot.title)}]({pilot.id}) · "
                   f"[Blueprint explorer]({rel(here, 'blueprint/explorer/index.md')})\n")
        return "\n".join(out)

    def adherence_summary(self, pilot_id: str, here: str) -> str:
        """The compact table on a pilot's page (marker kb:adherence)."""
        adh = self.d.adherence.get(pilot_id, {})
        counts = [sum(1 for a in adh.values() if a["level"] == n) for n in range(4)]
        link = rel(here, f"blueprint/adherence/{pilot_id[6:]}/index.md")
        # docs/js/kb_stack.js draws the pilot's technical stack over this summary.
        out = [f'<div class="kb-stack kb-meta" data-pilot="{pilot_id}" markdown>\n', LEGEND + "\n",
               f"Components by level: " + ", ".join(f"{LEVELS[n][0].lower()} {counts[n]}" for n in range(4)) + ".\n"]
        rows = self.adherence_rows(pilot_id, here, compact_table=True)
        if rows:
            out.append("| Component | Level | Resources that count |\n|---|---|---|")
            out += rows
            out.append("")
        else:
            out.append("No component is covered yet: the Knowledge Base records no resources the pilot uses.\n")
        out.append(f"[:material-table: Adherence per component]({link})\n\n</div>\n")
        return "\n".join(out)

    # -- the glossary -------------------------------------------------------------

    def glossary_page(self) -> str:
        terms = sorted((r for r in self.kb.records if r.type == "ldt4ssc:GlossaryTerm"), key=lambda r: r.title.lower())
        by_letter = defaultdict(list)
        for t in terms:
            first = kblib.norm_name(t.title)[:1].upper()
            by_letter[first if first.isalpha() else "#"].append(t)
        letters = sorted(by_letter, key=lambda l: (l == "#", l))
        key = lambda l: l.lower() if l != "#" else "other"
        # The letters replace the table of contents, which would list every term; docs/js/kb_glossary.js adds a filter.
        out = [front_matter({"title": "Glossary", "description": "The terms and abbreviations used on the LDT4SSC "
                                                                 "Knowledge Hub, A to Z.", "hide": ["toc"]}),
               "# Glossary\n",
               f"The {len(terms)} terms and abbreviations used on the Knowledge Hub. Across the Hub, the first mention of "
               "a term on a page is underlined: hover it for its definition, or open it for its page.\n",
               '<nav class="kb-meta kb-az" markdown>' +
               "".join(f"[{l}](#letter-{key(l)})" for l in letters) + "</nav>\n"]
        for l in letters:
            out.append(f'<div class="kb-gloss-letter" markdown>\n\n## {l} {{ #letter-{key(l)} }}\n')
            for t in by_letter[l]:
                abbr = ", ".join(esc(a) for a in t.values("skos:altLabel"))
                definition = str(t.fields.get("skos:definition") or "").strip()
                more = [f"[Term page]({t.id})"]
                if t.values("rdfs:seeAlso"):
                    more.append("See also " + self.values_md(t.values("rdfs:seeAlso")))
                out.append(
                    '<div class="kb-gloss" markdown>\n'
                    '<div class="kb-gloss__term" markdown>\n\n'
                    f"### {t.title} {{ #{anchor(t.id)} }}\n\n"
                    + (f'<p class="kb-meta"><abbr class="kb-gloss__abbr">{abbr}</abbr></p>\n\n' if abbr else "")
                    + "</div>\n"
                    '<div class="kb-gloss__def" markdown>\n\n'
                    + (definition if definition else '<p class="kb-gloss__none">No definition yet.</p>') + "\n\n"
                    + f'<p class="kb-meta kb-gloss__more" markdown>{" · ".join(more)}</p>\n\n'
                    "</div>\n</div>\n")
            out.append("</div>\n")
        return "\n".join(out)

    # -- facets, removed records, the ontology, the index --------------------------

    def facet_tags(self) -> dict[str, list[str]]:
        tags = defaultdict(set)
        names = {v[0]: k for k, v in FACETS.items()}
        for r in self.kb.records:
            for t in self.tags_of(r):
                tags[names[t.split(": ", 1)[0]]].add(t)
        return {k: sorted(v, key=str.lower) for k, v in tags.items()}

    def facet_page(self, facet: str, tags: list[str]) -> str:
        name, title = FACETS[facet]
        out = (front_matter({"title": title}) + f"# {title}\n\n"
               f"Every record page carries tags; this page lists the pages under each *{name}* tag. "
               f"[All facets](../index.md)\n\n")
        if not tags:
            why = (" The Knowledge Base editors record what each pilot uses from its deliverables, in "
                   "`kb/pilot-uses.csv`." if facet == "pilot" else "")
            return out + f"No record carries a *{name}* tag yet.{why}\n"
        return out + f"<!-- material/tags {{ include: {json.dumps(tags, ensure_ascii=False)} }} -->\n"

    def facets_index(self, facets: dict[str, list[str]]) -> str:
        out = [front_matter({"title": "Facets"}), "# Facets\n",
               "The record pages of the Knowledge Base carry tags. Each facet lists the pages under each of its tags.\n"]
        for f, (name, title) in FACETS.items():
            out.append(f"- [{title}]({f}/index.md): {len(facets.get(f, []))} tags")
        return "\n".join(out) + "\n"

    def removed_page(self, row: dict) -> str:
        cid = row["id"]
        out = [front_matter({"title": f"{cid} (removed)", "search": {"exclude": True}}),
               f"# {cid}\n",
               f"!!! warning \"Removed on {row.get('date', '')}\"\n    {esc(row.get('reason', ''))}\n"]
        if row.get("replaced_by"):
            out.append(f"Replaced by {self.link(row['replaced_by'])}.\n")
        out.append(f"Removed records are listed in [kb/REMOVED.csv]({REPO}/blob/main/kb/REMOVED.csv). "
                   "Ids never change and are never reused.\n")
        return "\n".join(out)

    def model_fields(self, g, shape) -> list[dict]:
        """A shape's fields, in the order a record is written: required, recommended, then the others."""
        from rdflib import BNode, URIRef
        from rdflib.collection import Collection
        from rdflib.namespace import RDF, RDFS, SH, XSD

        def list_of(node):   # shp:InStage → the Stage list, linked
            label = str(g.value(node, RDFS.label) or "")
            iri = next((o for p in g.objects(node, SH.property) for o in g.objects(p, SH.hasValue)), None)
            name = label.replace("a value of the ", "")
            folder = str(iri).rsplit("/", 1)[-1] if iri is not None else ""
            return f"[{esc(name)}](../id/{folder}/index.md)" if folder in {sc["folder"] for sc in self.schemes.values()} else esc(name)

        rows = []
        for prop in g.objects(shape, SH.property):
            path = g.value(prop, SH.path)
            if not isinstance(path, URIRef):
                continue
            name = str(g.value(prop, SH.name) or compact(str(path)))
            min_c, max_c = g.value(prop, SH.minCount), g.value(prop, SH.maxCount)
            qualified = g.value(prop, SH.qualifiedValueShape)
            if qualified is not None:   # "at least one value from this list", among other values
                min_c = g.value(prop, SH.qualifiedMinCount)
            warn = g.value(prop, SH.severity) == SH.Warning
            need = "required" if min_c and int(min_c) > 0 and not warn else "recommended" if min_c and int(min_c) > 0 else "optional"
            values = []
            cls = g.value(prop, SH["class"])
            if cls is not None:
                c = compact(str(cls))
                values.append(f"[{esc(self.class_label(c))}](#{c.split(':', 1)[1]})" if c in self.model_kinds else f"`{c}`")
            node = g.value(prop, SH.node)
            if node is not None and not isinstance(node, BNode):
                values.append(list_of(node))
            if qualified is not None and not isinstance(qualified, BNode):
                values.append(list_of(qualified))
            alts = g.value(prop, SH["or"])
            if alts is not None:
                values.append(" or ".join(list_of(n) for n in Collection(g, alts)))
            dt = g.value(prop, SH.datatype)
            if dt is not None:
                values.append({XSD.string: "Text", XSD.date: "Date"}.get(dt, f"`{compact(str(dt))}`"))
            if g.value(prop, SH.pattern) is not None and "dr8" in str(g.value(prop, SH.pattern)):
                values.append("An EIRA building block")
            if not values and isinstance(node, BNode):
                values.append("A structured value")
            if not values and g.value(prop, SH.nodeKind) == SH.IRI:
                values.append("A web address")
            rows.append({"name": name, "path": compact(str(path)), "need": need,
                         "many": not (max_c is not None and int(max_c) == 1), "values": "; ".join(values),
                         "desc": str(g.value(prop, SH.description) or "")})
        rank = {"required": 0, "recommended": 1, "optional": 2}
        return sorted(rows, key=lambda r: (rank[r["need"]], r["name"].lower()))

    def ns_page(self) -> str:
        from rdflib import Graph, URIRef
        from rdflib.namespace import OWL, RDF, RDFS, SH, SKOS
        onto = Graph().parse(MODEL / "ldt4ssc.ttl")
        shapes = Graph().parse(MODEL / "shapes.ttl")
        kinds = {compact(str(shapes.value(sh, SH.targetClass))): sh for sh in shapes.subjects(RDF.type, SH.NodeShape)
                 if shapes.value(sh, SH.targetClass) is not None}
        self.model_kinds = set(kinds)
        counts = defaultdict(int)
        for r in self.kb.records + self.kb.pages + self.kb.updates:
            counts[r.type] += 1
        order = [c for c in CLASS_ORDER if c in kinds] + sorted(set(kinds) - set(CLASS_ORDER))

        def definition(c):
            d = onto.value(URIRef(expand(c)), SKOS.definition) if c.startswith("ldt4ssc:") else None
            return str(d) if d else ""

        out = [front_matter({"title": "LDT4SSC ontology", "description": "The kinds of records in the LDT4SSC Knowledge "
                                                                         "Base, their fields, and the ontology's own terms."}),
               "# LDT4SSC ontology\n",
               "What the Knowledge Base holds: the kinds of records, and for each the fields a record has, which are "
               "required, and the values they take. The shapes (`shapes.ttl`) check every record against this; this page "
               "is drawn from them.\n",
               '<p class="kb-meta kb-dataline kb-dataline--top" markdown>[The ontology (Turtle)](index.ttl) · '
               "[The SHACL shapes](shapes.ttl) · [JSON-LD context of the records](context.jsonld) · "
               "[JSON-LD context of pilot updates](update-context.jsonld) · "
               f"[All lists]({GRAPH}vocab.ttl) · [How records use them]({REPO}/blob/main/kb/README.md)</p>\n",
               "## Kinds of records\n",
               '<div class="kb-concepts kb-meta" markdown>\n']
        for c in order:
            sh = kinds[c]
            pattern = str(shapes.value(sh, SH.pattern) or "")
            m = re.search(r"/id/(.+?)/\[", pattern.replace("\\", ""))
            where = f"`/id/{m.group(1)}/…`" if m else ""
            out.append(f'<div class="kb-concept" markdown>\n\n'
                       f'<p class="kb-concept__title" markdown>[{esc(self.class_label(c))}](#{c.split(":", 1)[1]})</p>\n\n'
                       + (esc(definition(c)) + "\n\n" if definition(c) else "")
                       + f'<p class="kb-concept__foot" markdown>`{c}`' + (f" · {where}" if where else "")
                       + (f" · {counts[c]} record{'s' if counts[c] != 1 else ''}" if counts.get(c) else "") + "</p>\n\n</div>\n")
        out.append("</div>\n")

        need_badge = {"required": '<span class="kb-need kb-need--req">Required</span>',
                      "recommended": '<span class="kb-need kb-need--rec">Recommended</span>',
                      "optional": '<span class="kb-need">Optional</span>'}
        for c in order:
            sh = kinds[c]
            local = c.split(":", 1)[1]
            out.append(f"## {self.class_label(c)} {{ #{local} }}\n")
            if definition(c):
                out.append(esc(definition(c)) + "\n")
            parent = onto.value(URIRef(expand(c)), RDFS.subClassOf) if c.startswith("ldt4ssc:") else None
            line = [f"Class `{c}`" + (f", a kind of `{compact(str(parent))}`" if parent is not None else "")]
            if counts.get(c):
                line.append(f"{counts[c]} record{'s' if counts[c] != 1 else ''}")
            out.append('<p class="kb-meta kb-dataline kb-dataline--top" markdown>' + " · ".join(line) + "</p>\n")
            out.append('<div class="kb-meta kb-model" markdown>\n')
            out.append("| Field | | Values | What it holds |\n|---|---|---|---|")
            for f in self.model_fields(shapes, sh):
                many = "one or more" if f["many"] else "one"
                out.append(f"| **{esc(f['name'])}**<br>`{f['path']}` | {need_badge[f['need']]}<br>"
                           f"<small>{many}</small> | {f['values']} | {esc(f['desc'])} |")
            out.append("\n</div>\n")

        props = sorted(onto.subjects(RDF.type, OWL.ObjectProperty), key=str)
        if props:
            out.append("## Properties of the ontology\n")
            out.append("The few terms no standard vocabulary has. Every other field above is a term from Dublin Core, "
                       "DCAT, ADMS, FOAF, SKOS, DOAP or W3C EARL, used as is.\n")
            out.append('<div class="kb-meta kb-model" markdown>\n')
            out.append("| Property | Used on | Definition |\n|---|---|---|")
            for prop in props:
                name = compact(str(prop))
                dom = onto.value(prop, RDFS.domain)
                out.append(f"| `{name}` {{ #{name.split(':', 1)[1]} }} | "
                           f"{self.class_label(compact(str(dom))) if dom is not None else ''} | "
                           f"{esc(onto.value(prop, SKOS.definition) or onto.value(prop, RDFS.comment) or '')} |")
            out.append("\n</div>\n")
        return "\n".join(out)

    def index_page(self, facets: dict[str, list[str]]) -> str:
        here = "id/index.md"
        counts = defaultdict(int)
        for r in self.kb.records + self.kb.pages + self.kb.updates:
            counts[r.type] += 1
        out = [front_matter({"title": "Knowledge Base", "description": "The records of the LDT4SSC Knowledge Base, "
                                                                       "its lists and its data."}),
               "# Knowledge Base\n",
               "Every record of the Knowledge Base has a page at `/id/<kind>/<name>/`, its id's web address, with its "
               "data beside it (`index.ttl`, `index.jsonld`).\n", "## Records\n"]
        for cls in CLASS_ORDER:
            if counts.get(cls):
                tag = f"{FACETS['class'][0]}: {self.class_label(cls)}"
                where = "tags/class/index.md" if any(tag in t for t in facets.get("class", [])) else None
                label = f"[{self.class_label(cls)}]({rel(here, where)})" if where else self.class_label(cls)
                out.append(f"- {label}: {counts[cls]}")
        out.append("\n## Lists\n")
        for s in sorted(self.schemes.values(), key=lambda s: s["title"].lower()):
            out.append(f"- [{esc(s['title'])}]({rel(here, 'id/' + s['folder'] + '/index.md')})")
        out.append("\n## Facets\n")
        out.append(f"[All facets]({rel(here, 'tags/index.md')}), the tag listings behind the resource catalogues.\n")
        out.append("## Data\n")
        out.append(f"- The whole graph: [kb.ttl]({GRAPH}kb.ttl), [kb.jsonld]({GRAPH}kb.jsonld), [kb.nt]({GRAPH}kb.nt)\n"
                   f"- The catalogue (DCAT-AP 3): [catalogue.ttl]({GRAPH}catalogue.ttl)\n"
                   f"- The lists: [vocab.ttl]({GRAPH}vocab.ttl)\n"
                   f"- The ontology and shapes: [ns]({rel(here, 'ns/index.md')})\n"
                   f"- For LLMs and agents: [llms.txt]({HUB}/llms.txt) and [AGENTS.md]({REPO}/blob/main/AGENTS.md)\n")
        return "\n".join(out)

    def llms_txt(self) -> str:
        counts = defaultdict(int)
        for r in self.kb.records:
            counts[self.class_label(r.type)] += 1
        summary = ", ".join(f"{n} {k.lower()}{'s' if n != 1 else ''}"
                            for k, n in sorted(counts.items(), key=lambda x: -x[1]))
        return f"""# LDT4SSC Knowledge Hub

> The Knowledge Hub of LDT4SSC (Local Digital Twins for Smart and Sustainable Communities), an EU project
> funded by the Digital Europe Programme. It guides the project's pilots and any city building a Local
> Digital Twin, and keeps a Knowledge Base: a linked graph of {summary}.

## Main pages

- [Getting started]({HUB}/getting-started/): four user journeys
- [Technical resources]({HUB}/resources_content/tech_resources/) and [non-technical resources]({HUB}/resources_content/non_tech_resources/): the resource catalogues
- [Blueprint explorer]({HUB}/blueprint/explorer/): resources by component of the LDT4SSC Interoperability Blueprint, and each pilot's adherence
- [Pilot Journey]({HUB}/journey/): the pilots, their pages and updates
- [Glossary]({HUB}/glossary/)
- [Knowledge Base]({HUB}/id/): records by class, lists and data

## Records and ids

- Every record has an id such as `res:postgis`, which is also its web address: {HUB}/id/resource/postgis/
- The page at that address shows the record; `index.ttl` and `index.jsonld` beside it give its data.
- Prefixes: res (resource), agent (organisation), pilot, usecase (use case), demo (demonstrator), call (open call), term (glossary term), result (test result), update (pilot update), page (Hub page). Lists: {HUB}/id/<list>/
- Ontology and shapes: {HUB}/ns/

## Data

- [kb.ttl]({GRAPH}kb.ttl), [kb.jsonld]({GRAPH}kb.jsonld), [kb.nt]({GRAPH}kb.nt): the whole graph, with derived links ("used by", mentions)
- [catalogue.ttl]({GRAPH}catalogue.ttl): the resources as a DCAT-AP 3 catalogue
- [vocab.ttl]({GRAPH}vocab.ttl): all lists (SKOS)
- [sitemap.xml]({HUB}/sitemap.xml)

## Optional

- [AGENTS.md]({REPO}/blob/main/AGENTS.md): how an agent navigates the Knowledge Base from a clone, with `kb.py show`, `search`, `used-by` and `query`
- [Source repository]({REPO})
"""

    # -- markers on Hub pages ----------------------------------------------------------

    def catalogue(self, audience: str, here: str) -> str:
        """Marker kb:catalogue: docs/js/kb_catalogue.js draws the cards and filters here, from assets/kb/hub.json.
        Without JavaScript, the facet listings stand in."""
        n = sum(1 for r in self.resources if f"aud:{audience}" in r.values("dcterms:audience"))
        return (f'<div class="kb-catalogue kb-meta" data-audience="{audience}" markdown>\n\n'
                f"{n} resources. Browse them by facet: " +
                " ".join(f"[{FACETS[f][0]}]({rel(here, f'tags/{f}/index.md')}){{ .md-button }}" for f in CATALOGUE_FACETS) +
                f" or by component in the [Blueprint explorer]({rel(here, 'blueprint/explorer/index.md')}).\n\n</div>\n")

    # -- data for the Hub's scripts (catalogue cards, Blueprint explorer, technical stack) ------------------

    def url_of(self, cid: str) -> str | None:
        """An id's page as a path from the site root, for the scripts: id/resource/postgis/."""
        page = self.page_of(cid)
        if page is None:
            return None
        path, _, frag = page.partition("#")
        path = path[:-len("index.md")] if path.endswith("index.md") else path[:-3] + "/"
        return path + ("#" + frag if frag else "")

    def hub_data(self) -> dict:
        """assets/kb/hub.json: what the catalogue, the explorer and the pilots' technical stack need."""
        labels: dict[str, str] = {}

        def ids(values):
            out = [x for x in values if x]
            for x in out:
                labels.setdefault(x, self.label(x))
            return out

        bb_parent = {b: ps for b, ps in self.d.broader.items() if b.startswith("bb:")}
        top = {"bb:technical", "bb:business-and-organisational"}
        pillars = sorted({b for b in self.scheme_of if b.startswith("bb:") and set(bb_parent.get(b, [])) & top},
                         key=lambda b: (bb_parent[b][0] != "bb:technical", self.label(b).lower()))
        bbs = []
        for b in sorted(self.scheme_of, key=lambda b: self.label(b).lower()):
            parents = [p for p in bb_parent.get(b, []) if p in pillars]
            if not b.startswith("bb:") or not parents:
                continue
            tiers = self.scope.get(b, "").split(":", 1)[1] if self.scope.get(b, "").startswith("Blueprint tiers") else ""
            bbs.append({"id": b, "pillar": parents[0], "tiers": [t.strip() for t in tiers.split(",") if t.strip()],
                        "def": self.definition.get(b, ""), "u": self.url_of(b)})
        comps = []
        for c in self.d.components:
            comps.append({"id": c, "u": self.url_of(c), "def": self.definition.get(c, ""),
                          "hlc": self.high_level.get(c, ""), "bbs": ids(self.d.comp_bbs.get(c, [])),
                          "rec": ids(self.d.recommends.get(c, [])), "none": NO_STANDARD.get(c, ""),
                          # The Blueprint's tools: name, link, table, its category, record (or "" / "-" if removed)
                          "bp": [[row["tool"], row["url"], row["table"], row["category"],
                                  row["record"] if row["record"] in self.kb.by_id else
                                  "-" if row["record"] in self.removed_ids else ""]
                                 for row in self.bp_by_comp.get(c, [])]})
        for c in comps:
            ids([x[4] for x in c["bp"] if x[4] not in ("", "-")])
        used = defaultdict(list)
        for p in self.pilots:
            for x in self.d.pilot_resources(p):
                used[x].append(p.id)
        resources = []
        for r in sorted(self.resources, key=lambda r: r.title.lower()):
            themes = r.values("dcat:theme")
            item = {"id": r.id, "t": r.title, "u": self.url_of(r.id),
                    "d": one_line(r.fields.get("dcterms:description", ""), 240),
                    "ty": ids([r.fields.get("dcterms:type", "")]), "ro": self.d.role.get(r.id) or "role:tool",
                    "k": ids([t for t in themes if t.startswith("rtype:")]),
                    "st": ids([s for s in STAGE_ORDER if s in r.values("ldt4ssc:stage")]),
                    "c": self.d.resource_components.get(r.id, []),
                    "bb": ids([t for t in themes if t.startswith("bb:")]),
                    "ws": ids([t for t in themes if t.startswith("ws:")]),
                    "mim": ids([t for t in themes if t.startswith("mim:")]),
                    "au": [a.split(":", 1)[1] for a in r.values("dcterms:audience")],
                    "pub": ids(r.values("dcterms:publisher")), "p": used.get(r.id, []),
                    "ct": ids(r.values("dcterms:conformsTo")), "sb": ids(r.values("dcterms:subject")),
                    "lp": r.fields.get("dcat:landingPage") or "", "repo": r.fields.get("doap:repository") or "",
                    "bl": sorted({row["table"] for row in self.bp_rows.get(r.id, [])})}
            if r.fields.get("dcterms:type") == "eira:ConformanceTestingApplicationService" and item["lp"]:
                item["run"] = True
            resources.append({k: v for k, v in item.items() if v not in ("", [], None)})
        pilots = []
        for p in self.pilots:
            adh = {c: [a["level"], a["resources"], a["results"], a["failed"]]
                   for c, a in self.d.adherence.get(p.id, {}).items() if a["level"] or a["failed"]}
            for a in adh.values():
                ids(a[1] + a[2])
            pilots.append({"id": p.id, "t": p.title, "u": self.url_of(p.id), "adh": adh,
                           "adhu": f"blueprint/adherence/{p.id[6:]}/"})
        # The kinds, in the list's order: each top kind with its narrower kinds.
        from rdflib.namespace import SKOS
        notation = {compact(str(s)): str(o) for s, o in self.v.subject_objects(SKOS.notation)}
        kind_ids = sorted((k for k in self.scheme_of if k.startswith("rtype:")), key=lambda k: notation.get(k, k))
        kinds = [{"id": k, "def": self.definition.get(k, ""), "u": self.url_of(k),
                  "n": [c for c in kind_ids if k in self.d.broader.get(c, [])]}
                 for k in kind_ids if not self.d.broader.get(k)]
        for k in kinds:
            ids([k["id"]] + k["n"])
        ids(pillars + [b["id"] for b in bbs] + self.d.components + [x for x, _ in ROLES] + STAGE_ORDER)
        labels.update({x: name for x, name in ROLES})
        urls = {x: self.url_of(x) for x in labels if self.url_of(x)}
        return {"hlc": HIGH_LEVEL, "levels": [LEVELS[n][0] for n in range(4)], "pillars": pillars, "bbs": bbs,
                "kinds": kinds, "stages": STAGE_ORDER,
                "ntpillars": [p for p in pillars if "bb:business-and-organisational" in bb_parent.get(p, [])],
                "components": comps, "resources": resources, "pilots": pilots, "labels": labels, "urls": urls,
                "blueprint": BLUEPRINT,
                "bpt": {t: [sec, kblib.BLUEPRINT_TOOLS_SOURCE + "#" + a] for t, (sec, a) in kblib.BLUEPRINT_TABLES.items()},
                "bpspecs": kblib.BLUEPRINT_TOOLS_SOURCE + "#standards-protocols",
                "bptools": kblib.BLUEPRINT_TOOLS_SOURCE + "#define-implement"}

    def pilot_directory(self, here: str) -> str:
        by_call = defaultdict(list)
        for p in self.pilots:
            by_call[p.fields.get("dcterms:isPartOf", "")].append(p)
        out = ['<div class="kb-meta" markdown>\n']
        for call in sorted(by_call):
            out.append(f"### {self.label(call) if call else 'Other pilots'}\n")
            out.append('<div class="grid cards" markdown>\n')
            for p in by_call[call]:
                facts = [self.links(p.values("dcat:theme")), self.links(p.values("ldt4ssc:stage"))]
                places = self.links(p.values("dcterms:spatial"))
                out.append(f"-   **{self.link(p.id)}**\n\n    ---\n\n    {' · '.join(f for f in facts if f)}\n\n"
                           f"    {esc(one_line(p.fields.get('dcterms:description', ''), 220))}\n" +
                           (f"\n    :material-map-marker: {places}\n" if places else ""))
            out.append("</div>\n")
        out.append("</div>\n")
        return "\n".join(out)

    def updates_feed(self, here: str) -> str:
        index = DOCS / "journey" / "all_updates_index.json"
        entries = json.loads(index.read_text(encoding="utf-8")) if index.exists() else []
        if not entries:
            return "No updates posted yet.\n"
        # docs/js/kb_updates.js draws the cards, filters and the update modal here; this list is the fallback.
        out = ['<div class="kb-updates kb-meta" data-feed markdown>\n']
        month = None
        for e in entries:
            if str(e.get("date", ""))[:7] != month:
                month = str(e.get("date", ""))[:7]
                out.append(f"### {month}\n")
            uid = f"update:{e.get('short_name')}/{e.get('slug')}"
            title = self.link(uid, here, e.get("title") or e.get("slug")) if uid in self.kb.by_id else esc(e.get("title"))
            authors = ", ".join(a.get("name", "") if isinstance(a, dict) else str(a) for a in e.get("authors") or [])
            pilot = f"pilot:{e.get('short_name')}"
            out.append(f"**{title}**  \n{esc(e.get('date', ''))} · {esc(e.get('type', ''))} · "
                       f"{self.link(pilot) if pilot in self.kb.by_id else esc(e.get('pilot_name', ''))}"
                       + (f" · {esc(authors)}" if authors else "") + "\n")
            if e.get("summary"):
                out.append(f"{esc(one_line(e['summary'], 300))}\n")
        out.append("</div>\n")
        return "\n".join(out)

    def update_entries(self) -> dict:
        """Every update, by (pilot short name, slug), from each pilot's updates_index.json (the aggregator caps
        all_updates_index.json at the latest 200)."""
        if not hasattr(self, "_update_entries"):
            self._update_entries = {}
            for index in sorted(PILOTS_DIR.glob("*/*/updates_index.json")):
                for e in json.loads(index.read_text(encoding="utf-8")) or []:
                    self._update_entries[(e.get("short_name") or index.parent.name, e.get("slug"))] = e
        return self._update_entries

    def update_page(self, markdown: str, meta: dict, here: str) -> str:
        """An update's own page: its type, date, pilot and authors above the text; its comments (the update's
        GitHub Discussion, drawn by docs/js/kb_updates.js with giscus) and the way back below."""
        m = UPDATE_PAGE_RE.match(here)
        if not m:
            return markdown
        short, slug = m.group(2), m.group(3)
        e = self.update_entries().get((short, slug), {})
        kind = str(meta.get("type") or e.get("type") or "")
        pilot = f"pilot:{short}"
        pilot_md = self.link(pilot) if pilot in self.kb.by_id else esc(e.get("pilot_name", short))
        authors = ", ".join((a.get("name", "") + (f" ({a['organisation']})" if a.get("organisation") else ""))
                            if isinstance(a, dict) else str(a) for a in meta.get("authors") or e.get("authors") or [])
        parts = []
        if kind:
            parts.append(f'<span class="update-type-badge update-type-{re.sub(r"[^a-z0-9]+", "-", kind.lower())}">{esc(kind)}</span>')
        parts += [f"<span>{esc(meta.get('date') or e.get('date', ''))}</span>", f"<span markdown>{pilot_md}</span>"]
        if authors:
            parts.append(f"<span>{esc(authors)}</span>")
        out = ['<p class="kb-updmeta kb-meta" markdown>' + " ".join(parts) + "</p>\n", markdown.strip() + "\n"]
        links = self.update_links(meta, e)
        if links:
            out.append(links)
        out.append("---\n")
        if e.get("discussion"):
            url = e.get("discussion_url") or f"https://github.com/ldt4ssc/ldt4ssc.github.io/discussions/{e['discussion']}"
            out.append(f'<div class="kb-comments kb-meta" data-discussion="{int(e["discussion"])}" markdown>\n\n'
                       f"[:octicons-comment-discussion-24: Comment on GitHub Discussions]({url})\n\n</div>\n")
        back = f"journey/pilots/{m.group(1)}/{short}/index.md"
        out.append(f'<p class="kb-meta kb-updback" markdown>[:octicons-arrow-left-24: {esc(e.get("pilot_name") or short)}]({rel(here, back)}) · '
                   f"[All updates]({rel(here, 'journey/feed.md')})</p>\n")
        return "\n".join(out)

    @staticmethod
    def update_links(meta: dict, e: dict) -> str:
        """The update's event and related links (related_event, related_assets in its front matter), under its text."""
        web = lambda url: isinstance(url, str) and re.match(r"https?://\S+$", url)
        event = meta.get("related_event") or e.get("related_event") or {}
        assets = [u for u in meta.get("related_assets") or e.get("related_assets") or [] if web(u)]
        lines = []
        if isinstance(event, dict) and (event.get("name") or web(event.get("url"))):
            name = esc(event.get("name") or event["url"])
            line = f"**Event:** [{name}](<{event['url']}>)" if web(event.get("url")) else f"**Event:** {name}"
            if event.get("location"):
                line += f" · {esc(event['location'])}"
            lines.append(line + "\n")
        if assets:
            lines.append("**Links**\n\n" + "".join(f"- <{u}>\n" for u in assets))
        if not lines:
            return ""
        return '<div class="kb-updlinks" markdown>\n\n' + "\n".join(lines) + "\n</div>\n"

    def expand_markers(self, markdown: str, here: str) -> str:
        def repl(m):
            kind, arg = m.group(1), (m.group(2) or "").strip()
            if kind == "catalogue":
                return self.catalogue(arg.split("=", 1)[-1] or "technical", here)
            if kind == "adherence":
                return self.adherence_summary(arg, here)
            if kind == "pilots":
                return self.pilot_directory(here)
            if kind == "updates":
                return self.updates_feed(here)
            return m.group(0)
        return MARKER_RE.sub(repl, markdown)


MARKER_RE = re.compile(r"^<!--\s*kb:(catalogue|adherence|pilots|updates)\b([^>]*?)-->\s*$", re.M)
LEGEND = ("**Levels:** " + " · ".join(f'<span class="kb-level kb-level-{n}">{LEVELS[n][1]} {n} {LEVELS[n][0]}</span>'
                                      for n in range(4)) +
          ' · <span class="kb-failed">:material-alert: failed</span>: the latest result for a recommended standard failed')


def anchor(cid: str) -> str:
    """The anchor of a list value or a term on its list page: the last part of its address."""
    iri = expand(cid)
    return re.split(r"[/#]", iri.rstrip("/"))[-1] if iri != cid else cid.split(":", 1)[-1]


# ---------------------------------------------------------------------------
# Pilot pages: written by the aggregator (scripts/aggregate_pilots.py)
# ---------------------------------------------------------------------------

PILOTS_DIR = DOCS / "journey" / "pilots"


def pilot_extras(kb: kblib.KnowledgeBase, pid: str) -> dict:
    """use_cases, resources, assets and results, for pilot.json and all_pilots.json."""
    p = kb.by_id[pid]
    def item(cid, *keys):
        r = kb.by_id.get(cid)
        out = {"id": cid, "title": r.title if r else cid}
        for k, name in keys:
            if r and r.fields.get(k):
                out[name] = r.fields[k]
        return out
    assets = [r.id for r in kb.records if r.type == "adms:Asset" and r.fields.get("dcterms:isPartOf") == pid]
    results = [r for r in kb.records if r.type == "earl:Assertion" and r.fields.get("earl:subject") == pid]
    return {
        "use_cases": [item(u, ("dcterms:description", "description")) for u in p.values("dcterms:subject")],
        "resources": [item(x, ("dcat:landingPage", "url")) for x in p.values("dcterms:requires")],
        "assets": [item(x, ("dcat:landingPage", "url"), ("dcterms:type", "type")) for x in assets],
        "results": [{"id": r.id, "standard": r.fields.get("earl:test"), "test": r.fields.get("earl:assertedBy"),
                     "mode": r.fields.get("earl:mode"), **{k.split(":")[1]: v for k, v in
                                                          (r.fields.get("earl:result") or {}).items()}}
                    for r in results],
    }


def _record_links_to_ids(kb: kblib.KnowledgeBase, r: Record) -> str:
    """A harvested record's text, with its relative links to record files written as ids (Hub page style)."""
    def repl(m):
        target = m.group(2)
        if target.split("#", 1)[0].endswith(".md") and not re.match(r"^[a-z]+:", target):
            hit = kb.by_file.get(kblib.resolve_relative(r.path, target))
            if hit:
                return f"[{m.group(1)}]({hit.id})"
        return m.group(0)
    return kblib.MD_LINK_RE.sub(repl, r.text)


KEY_FACT_RE = re.compile(r"^- \*\*(Pilot lead|Start date|End date|Links?):\*\*\s*(.*)$", re.M)


def _vocab_definition(kb: kblib.KnowledgeBase, cid: str) -> str:
    from rdflib.namespace import SKOS
    v = kb.vocab.value(kblib._iri(cid), SKOS.definition)
    return str(v) if v else ""


def pilot_page(kb: kblib.KnowledgeBase, pid: str, pilot: dict, updates: list[dict]) -> str:
    """A pilot's Journey page, from its harvested records, pilot.json (contact) and its updates."""
    p = kb.by_id[pid]
    slug = pid.split(":", 1)[1]
    here = f"journey/pilots/{pilot.get('round', 'round1')}/{slug}/index.md"

    def lk(cid, text=None, attrs=""):
        name = text if text is not None else (kb.by_id[cid].title if cid in kb.by_id else kb.label(cid))
        return f"[{esc(name)}]({cid}){attrs}"

    out = [front_matter({"title": p.title, "description": one_line(p.fields.get("dcterms:description")),
                         "hide": ["toc"]},   # the technical stack board needs the width
                        comment=f"# GENERATED by scripts/aggregate_pilots.py from kb/harvested/pilot/{slug}.md, "
                                "pilot.json and the pilot's updates. Do not edit.\n"),
           f"# {p.title}\n"]

    # Badges: open call, work strand, stage.
    badges = []
    if p.fields.get("dcterms:isPartOf"):
        badges.append(lk(p.fields["dcterms:isPartOf"], attrs="{ .kb-tag }"))
    badges += [lk(w, attrs="{ .kb-tag }") for w in p.values("dcat:theme") if w.startswith("ws:")]
    stage = p.fields.get("ldt4ssc:stage")
    if stage:
        badges.append(lk(stage, attrs="{ .kb-tag .kb-tag--stage }"))
    if badges:
        out.append('<div class="kb-meta kb-chiprow" markdown>\n\n' + " ".join(badges) + "\n\n</div>\n")
    if p.fields.get("dcterms:description"):
        out.append(str(p.fields["dcterms:description"]).strip() + "\n")

    # Key facts: the harvested text's own key facts (lead, dates, links) join the record's fields.
    text = _record_links_to_ids(kb, p)
    found = {}
    for m in KEY_FACT_RE.finditer(text):
        found.setdefault(m.group(1).rstrip("s"), []).append(m.group(2).strip())
    text = KEY_FACT_RE.sub("", text).strip()
    facts = []
    if found.get("Pilot lead"):
        facts.append((":material-account-tie: Pilot lead", ", ".join(found["Pilot lead"])))
    contact = pilot.get("contact") or {}
    if isinstance(contact, dict) and contact.get("name") and \
            kblib.norm_name(contact["name"]) not in {kblib.norm_name(re.sub(r"\[([^]]*)\].*", r"\1", x)) for x in found.get("Pilot lead", [])}:
        who = esc(contact["name"]) + (f" ({esc(contact['organisation'])})" if contact.get("organisation") else "")
        facts.append((":material-account-outline: Contact", who + (f", <{contact['email']}>" if contact.get("email") else "")))
    codes = {kblib.norm_name(loc.get("city", "")): loc.get("country_code", "") for loc in pilot.get("locations") or []
             if isinstance(loc, dict)}
    places = []
    for x in p.values("dcterms:spatial"):
        code = codes.get(kblib.norm_name(kb.by_id[x].title if x in kb.by_id else kb.label(x)), "")
        places.append(lk(x) + (f" ({esc(code)})" if code else ""))
    if places:
        facts.append((":material-map-marker-outline: Places", ", ".join(places)))
    dates = " to ".join(d for d in [", ".join(found.get("Start date", [])), ", ".join(found.get("End date", []))] if d)
    if dates:
        facts.append((":material-calendar-range: Dates", esc(dates) if "to" in dates or not found.get("Start date")
                      else f"from {esc(dates)}"))
    roles = {kblib.norm_name(c.get("name", "")): c.get("role", "") for c in pilot.get("consortium") or []
             if isinstance(c, dict)}
    partners = []
    for a in p.values("dcterms:contributor"):
        names = {kblib.norm_name(n) for n in ([kb.by_id[a].title] + [str(x) for x in kb.by_id[a].values("skos:altLabel")]
                                             if a in kb.by_id else [])}
        role = next((v for k, v in roles.items() if k in names), "")
        partners.append(lk(a) + (f" ({esc(role)})" if role else ""))
    if partners:
        facts.append((":material-handshake-outline: Partners", ", ".join(partners)))
    if found.get("Link"):
        facts.append((":material-link-variant: Links", ", ".join(found["Link"])))
    if p.fields.get("doap:repository"):
        facts.append((":material-source-repository: Repository", f"<{p.fields['doap:repository']}>"))
    if facts:
        out.append('<div class="kb-meta kb-facts" markdown>\n\n' + "\n".join(f"{n}\n:   {v}\n" for n, v in facts) + "\n</div>\n")

    # Stage in the LDT4SSC methodology.
    if stage in STAGE_ORDER:
        at = STAGE_ORDER.index(stage)
        out.append("## Progress\n")
        steps = []
        for i, s in enumerate(STAGE_ORDER):
            cls = "kb-done" if i < at else "kb-current" if i == at else "kb-next"
            steps.append(f"1. {lk(s, attrs='{ .' + cls + ' }')}")
        out.append('<div class="kb-meta kb-stepper" markdown>\n\n' + "\n".join(steps) + "\n\n</div>\n")
        if _vocab_definition(kb, stage):
            out.append(f'<p class="kb-caption kb-meta" markdown>**{esc(kb.label(stage))}:** {esc(_vocab_definition(kb, stage))}</p>\n')

    # Use cases: cards when the pilot describes them, otherwise chips.
    ucs = [u for u in p.values("dcterms:subject") if u in kb.by_id]
    if ucs:
        out.append("## Use cases\n")
        if any(kb.by_id[u].fields.get("dcterms:description") for u in ucs):
            cards = []
            for u in ucs:
                r = kb.by_id[u]
                themes = [t for t in r.values("dcat:theme") if t.startswith("theme:")]
                body = esc(one_line(r.fields.get("dcterms:description", ""), 280)) or "*Not described yet.*"
                cards.append(f"-   **{lk(u)}**\n\n    ---\n\n    {body}\n" +
                             (f"\n    :material-tag-multiple-outline: {', '.join(lk(t) for t in themes)}\n" if themes else ""))
            out.append('<div class="grid cards kb-meta" markdown>\n\n' + "\n".join(cards) + "\n</div>\n")
        else:   # not described yet: each use case with its data themes
            items = []
            for u in ucs:
                themes = [t for t in kb.by_id[u].values("dcat:theme") if t.startswith("theme:")]
                items.append(f"- {lk(u, attrs='{ .kb-tag .kb-tag--usecase }')}" +
                             (f" :material-tag-multiple-outline: {', '.join(lk(t) for t in themes)}" if themes else ""))
            out.append('<div class="kb-meta kb-uclist" markdown>\n\n' + "\n".join(items) + "\n\n</div>\n")

    # What the pilot uses: recorded by the KB editors from its deliverables (kb/pilot-uses.csv). A pilot.yaml that
    # lists uses of its own adds a "## Resources we use" section to the harvested text; its ids join the list.
    rows = [row for row in kblib.pilot_uses() if row["pilot"] == pid]
    if rows:
        text = re.sub(r"(?ms)^## Resources we use\n.*?(?=^## |\Z)", "", text).strip()
        listed = {row["resource"] for row in rows}
        extra = [x for x in p.values("dcterms:requires") if x not in listed]
        out.append("## Resources it uses\n")
        out.append('<div class="kb-meta" markdown>\n\n' + "\n".join(
            f"- {lk(row['resource'])}" + (f": {esc(row['for'].strip())}" if row.get("for", "").strip() else "")
            for row in sorted(rows, key=lambda row: kb.label(row["resource"]).lower())) +
            "".join(f"\n- {lk(x)}" for x in extra) + "\n\n</div>\n")
        sources = ", ".join(dict.fromkeys(row["source"].strip() for row in rows if row.get("source", "").strip()))
        out.append('<p class="kb-caption" markdown>Recorded by the Knowledge Base editors from the pilot' + chr(39) +
                   's deliverables' + (f" (source: {esc(sources)})" if sources else "") + '.</p>\n')
    if text:   # anything else the pilot wrote, and "## Resources we use" if its pilot.yaml lists uses
        out.append(text + "\n")
    assets = sorted((r for r in kb.records if r.type == "adms:Asset" and r.fields.get("dcterms:isPartOf") == pid),
                    key=lambda r: r.title.lower())
    if assets:
        out.append("## Assets\n")
        out.append('<div class="kb-meta" markdown>\n\n' + "\n".join(
            f"- {lk(a.id)}: {esc(one_line(a.fields.get('dcterms:description', ''), 200))}" for a in assets) + "\n\n</div>\n")

    out.append("## Technical stack\n")
    out.append(f"<!-- kb:adherence {pid} -->\n")

    out.append("## Updates\n")
    # docs/js/kb_updates.js draws the cards, the tag filter and the update modal here; these cards are the fallback.
    if (DOCS / "feeds" / f"{slug}.xml").exists():
        out.append(f"[:material-rss: Subscribe via RSS]({rel(here, f'feeds/{slug}.xml')})\n")
    out.append(f'<div class="kb-updates" data-pilot="{slug}" markdown>\n')
    if updates:
        cards = []
        for e in sorted(updates, key=lambda e: str(e.get("date", "")), reverse=True):
            f = f"updates/{e.get('slug')}.md"
            title = esc(e.get("title") or e.get("slug"))
            if (PILOTS_DIR / pilot.get("round", "") / slug / f).exists():
                title = f"[{title}]({f})"
            authors = ", ".join(a.get("name", "") if isinstance(a, dict) else str(a) for a in e.get("authors") or [])
            meta = " · ".join(x for x in [esc(e.get("date", "")), esc(e.get("type", "")), esc(authors)] if x)
            cards.append(f"-   **{title}**\n\n    {meta}\n" +
                         (f"\n    {esc(one_line(e['summary'], 300))}\n" if e.get("summary") else ""))
        out.append('<div class="grid cards kb-meta" markdown>\n\n' + "\n".join(cards) + "\n</div>\n")
    else:
        out.append("No updates posted yet.\n")
    out.append("</div>\n")

    out.append("---\n")
    out.append(f"Source: {source_md(p.fields.get('dcterms:source', ''))}"
               f" · [:octicons-arrow-left-24: Pilot Journey]({rel(here, 'journey/index.md')})\n")
    return "\n".join(out)


def write_pilot_pages(all_pilots_path: Path = DOCS / "journey" / "all_pilots.json") -> int:
    """Rewrite each harvested pilot's Journey page, and add its records to pilot.json and all_pilots.json."""
    kb = kblib.KnowledgeBase()
    pilots = json.loads(all_pilots_path.read_text(encoding="utf-8")) if all_pilots_path.exists() else []
    n = 0
    for pilot in pilots:
        pid = f"pilot:{pilot.get('short_name')}"
        if pid not in kb.by_id:
            continue
        dest = PILOTS_DIR / pilot.get("round", "round1") / pilot["short_name"]
        dest.mkdir(parents=True, exist_ok=True)
        pilot.update(pilot_extras(kb, pid))
        (dest / "pilot.json").write_text(json.dumps(pilot, indent=2, sort_keys=True, ensure_ascii=True),
                                         encoding="utf-8")
        idx = dest / "updates_index.json"
        updates = json.loads(idx.read_text(encoding="utf-8")) if idx.exists() else []
        (dest / "index.md").write_text(pilot_page(kb, pid, pilot, updates), encoding="utf-8", newline="\n")
        n += 1
    all_pilots_path.write_text(json.dumps(pilots, indent=2), encoding="utf-8")
    return n


if __name__ == "__main__":   # rewrite the pilot pages from the last harvest, offline
    print(f"Wrote {write_pilot_pages()} pilot pages.")
