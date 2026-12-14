"""Shared library of the LDT4SSC Knowledge Base.

Used by scripts/kb/kb.py (build, checks, navigation), scripts/kb/migrate_v1.py,
scripts/aggregate_pilots.py and the MkDocs hook. One place for:

- reading and writing records (Markdown files with YAML front matter);
- ids, prefixes and the addresses they expand to;
- the graph (records + lists) and what is derived from it;
- the matching code that turns ids, relative links and names into links,
  so that the pages and the graph never disagree.

Everything here works offline.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
KB = ROOT / "kb"
MODEL = KB / "model"
VOCAB = MODEL / "vocab"
HARVESTED = KB / "harvested"
DOCS = ROOT / "docs"
HUB = "https://knowledgehub.ldt4ssc.eu"
NS = f"{HUB}/ns#"
ID_BASE = f"{HUB}/id/"

# Where each kind of record lives in kb/ (curated first, then harvested).
RECORD_DIRS = {
    "res": ["resource", "harvested/resource"],
    "agent": ["agent", "harvested/agent"],
    "pilot": ["harvested/pilot"],
    "usecase": ["use-case", "harvested/use-case"],
    "demo": ["demonstrator"],
    "call": ["open-call"],
    "term": ["glossary"],
    "result": ["harvested/test-result"],
}
# The classes of the record kinds, by their compact type.
CLASS_LABELS = {
    "adms:Asset": "Resource",
    "foaf:Organization": "Organisation",
    "ldt4ssc:Pilot": "Pilot",
    "ldt4ssc:UseCase": "Use case",
    "ldt4ssc:Demonstrator": "Demonstrator",
    "ldt4ssc:OpenCall": "Open call",
    "ldt4ssc:GlossaryTerm": "Glossary term",
    "earl:Assertion": "Test result",
    "ldt4ssc:HubPage": "Hub page",
    "ldt4ssc:PilotUpdate": "Pilot update",
}


# ---------------------------------------------------------------------------
# YAML: front matter in, front matter out
# ---------------------------------------------------------------------------

class StrLoader(yaml.SafeLoader):
    """A safe loader that keeps dates (and times) as the strings they were written as."""


StrLoader.yaml_implicit_resolvers = {
    ch: [(tag, rx) for tag, rx in resolvers if tag != "tag:yaml.org,2002:timestamp"]
    for ch, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
}


def load_yaml(text: str):
    return yaml.load(text, Loader=StrLoader)


_FM_RE = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.S)


def split_front_matter(text: str) -> tuple[str | None, str]:
    """Return (front matter text or None, body)."""
    m = _FM_RE.match(text)
    if not m:
        return None, text
    return m.group(1), text[m.end():]


def read_md(path: Path) -> tuple[dict, str]:
    text = path.read_text(encoding="utf-8")
    fm_text, body = split_front_matter(text)
    fm = load_yaml(fm_text) if fm_text else {}
    return (fm if isinstance(fm, dict) else {}), body


class _Dumper(yaml.SafeDumper):
    pass


def _repr_str(dumper, data):
    if "\n" in data:
        return dumper.represent_scalar("tag:yaml.org,2002:str", data, style="|")
    if len(data) > 100 and " " in data:
        return dumper.represent_scalar("tag:yaml.org,2002:str", data, style=">")
    return dumper.represent_scalar("tag:yaml.org,2002:str", data)


def _repr_list(dumper, data):
    """Short lists of short values inline ([ws:ws1, bb:analysis]), longer ones one value per line."""
    flow = (all(isinstance(v, str) and "\n" not in v for v in data)
            and sum(len(v) + 2 for v in data) <= 90)
    return dumper.represent_sequence("tag:yaml.org,2002:seq", data, flow_style=flow)


_Dumper.add_representer(str, _repr_str)
_Dumper.add_representer(list, _repr_list)


def dump_front_matter(fields: dict) -> str:
    """Front matter as the examples write it: id and type first, short id lists inline."""
    ordered = {k: fields[k] for k in ("id", "type") if k in fields}
    ordered.update({k: v for k, v in fields.items() if k not in ordered and v not in (None, "", [], {})})
    out = yaml.dump(ordered, Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=110)
    # PyYAML quotes ids in inline lists ('res:x') although YAML reads them plain: write them as the examples do.
    return re.sub(r"^(\s*\S[^\n]*?: \[.*\])$",
                  lambda m: _SAFE_QUOTED.sub(r"\1", m.group(1)), out, flags=re.M)


_SAFE_QUOTED = re.compile(r"'([A-Za-z][\w.-]*:[\w./-]+)'")


def write_record(path: Path, fields: dict, text: str = "", header: str = "") -> None:
    """Write one record. `header` is an optional YAML comment block (lines starting with #)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    out = "---\n" + header + dump_front_matter(fields) + "---\n"
    text = text.strip()
    if text:
        out += "\n" + text + "\n"
    path.write_text(out, encoding="utf-8", newline="\n")


# ---------------------------------------------------------------------------
# Names and slugs
# ---------------------------------------------------------------------------

def slugify(text: str, maxlen: int = 80) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return text[:maxlen].strip("-")


def norm_name(text: str) -> str:
    """For matching names: case, accents and punctuation ignored, spaces collapsed."""
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return " ".join(text.split())


# ---------------------------------------------------------------------------
# Prefixes and ids
# ---------------------------------------------------------------------------

@lru_cache(maxsize=None)
def context() -> dict:
    return json.loads((MODEL / "context.jsonld").read_text(encoding="utf-8"))


@lru_cache(maxsize=None)
def update_context() -> dict:
    return json.loads((MODEL / "update-context.jsonld").read_text(encoding="utf-8"))


@lru_cache(maxsize=None)
def prefixes() -> dict[str, str]:
    ctx = context()["@context"]
    return {k: v for k, v in ctx.items() if isinstance(v, str) and not k.startswith("@") and v.startswith("http")}


CURIE_RE = re.compile(r"^([a-z][a-z0-9]*):([^\s/][^\s]*)$", re.I)


def is_curie(value) -> bool:
    """True for a compact id with a known prefix (res:postgis), false for web addresses."""
    if not isinstance(value, str):
        return False
    m = CURIE_RE.match(value)
    return bool(m) and m.group(1) in prefixes() and not value.startswith(("http:", "https:"))


def expand(curie: str) -> str:
    m = CURIE_RE.match(curie)
    if m and m.group(1) in prefixes():
        return prefixes()[m.group(1)] + m.group(2)
    return curie


def compact(iri: str) -> str:
    best = None
    for p, ns in prefixes().items():
        if iri.startswith(ns) and (best is None or len(ns) > len(prefixes()[best])):
            best = p
    return f"{best}:{iri[len(prefixes()[best]):]}" if best else iri


def page_path(curie_or_iri: str) -> str | None:
    """The record's page on the Hub, relative to the site root (id/resource/postgis/), or None."""
    iri = expand(curie_or_iri) if is_curie(curie_or_iri) else curie_or_iri
    if iri.startswith(ID_BASE):
        return "id/" + iri[len(ID_BASE):].rstrip("/") + "/"
    return None


# ---------------------------------------------------------------------------
# Records
# ---------------------------------------------------------------------------

@dataclass
class Record:
    id: str                      # compact id: res:postgis
    type: str                    # compact class: adms:Asset
    fields: dict                 # the whole front matter
    text: str                    # the Markdown text below it
    path: Path                   # the file
    kind: str = "record"         # record | page | update
    harvested: bool = False
    extra: dict = field(default_factory=dict)

    @property
    def iri(self) -> str:
        return expand(self.id)

    @property
    def title(self) -> str:
        for k in ("dcterms:title", "foaf:name", "skos:prefLabel", "title"):
            v = self.fields.get(k)
            if isinstance(v, str) and v.strip():
                return v.strip()
        return self.id

    @property
    def rel(self) -> str:
        return self.path.relative_to(ROOT).as_posix()

    def values(self, key: str) -> list:
        v = self.fields.get(key)
        if v is None:
            return []
        return v if isinstance(v, list) else [v]


def record_files() -> list[Path]:
    files = []
    for dirs in RECORD_DIRS.values():
        for d in dirs:
            files += sorted((KB / d).glob("*.md"))
    return files


def load_records() -> list[Record]:
    out = []
    for path in record_files():
        fm, body = read_md(path)
        rid = fm.get("id")
        if not isinstance(rid, str):
            continue
        out.append(Record(id=rid, type=str(fm.get("type", "")), fields=fm, text=body, path=path,
                          kind="record", harvested=HARVESTED in path.parents))
    return out


def docs_pages() -> list[Path]:
    """Every Markdown page of the site, except the pilots' update files (read separately)."""
    pages = []
    for p in sorted(DOCS.rglob("*.md")):
        rel = p.relative_to(DOCS).as_posix()
        if rel.startswith(("overrides/", "kb/")) or "/updates/" in rel or p.name.startswith("_"):
            continue
        pages.append(p)
    return pages


def load_pages() -> list[Record]:
    """Hub pages: those with a record in their front matter, and the others as plain documents."""
    out = []
    for path in docs_pages():
        fm, body = read_md(path)
        rel = path.relative_to(DOCS).as_posix()
        if fm.get("type") == "ldt4ssc:HubPage" and isinstance(fm.get("id"), str):
            out.append(Record(id=fm["id"], type="ldt4ssc:HubPage", fields=fm, text=body, path=path, kind="page"))
        else:
            doc = Record(id=f"<{HUB}/{site_url(rel)}>", type="foaf:Document",
                         fields={"title": fm.get("title") or first_heading(body) or rel},
                         text=body, path=path, kind="document")
            m = re.fullmatch(r"journey/pilots/[^/]+/([^/]+)/index\.md", rel)
            if m:   # a pilot's Journey page is the pilot's own page: it never links to itself
                doc.extra["self"] = f"pilot:{m.group(1)}"
            out.append(doc)
    return out


def site_url(docs_rel: str) -> str:
    """The site path of a page under docs/, with MkDocs' directory URLs."""
    if docs_rel.endswith("index.md"):
        return docs_rel[: -len("index.md")]
    return docs_rel[:-3] + "/"


def first_heading(body: str) -> str | None:
    m = re.search(r"^#\s+(.+?)\s*$", body, re.M)
    return m.group(1).strip() if m else None


def load_updates(pilot_ids: set[str]) -> list[Record]:
    out = []
    for path in sorted((DOCS / "journey" / "pilots").glob("*/*/updates/*.md")):
        pilot = path.parent.parent.name
        if f"pilot:{pilot}" not in pilot_ids:
            continue
        fm, body = read_md(path)
        out.append(Record(id=f"update:{pilot}/{path.stem}", type="ldt4ssc:PilotUpdate", fields=fm, text=body,
                          path=path, kind="update", harvested=True, extra={"pilot": f"pilot:{pilot}"}))
    return out


def record_file_for(curie: str) -> Path | None:
    """The file a record id lives in, if it exists."""
    prefix, _, slug = curie.partition(":")
    for d in RECORD_DIRS.get(prefix, []):
        name = slug.replace("/", "--") + ".md"
        p = KB / d / name
        if p.exists():
            return p
    return None


# ---------------------------------------------------------------------------
# The whole Knowledge Base
# ---------------------------------------------------------------------------

class KnowledgeBase:
    """Records, Hub pages, other site pages (as documents), pilot updates and the lists."""

    def __init__(self):
        from rdflib import Graph

        self.records = load_records()
        all_pages = load_pages()
        self.pages = [p for p in all_pages if p.kind == "page"]
        self.documents = [p for p in all_pages if p.kind == "document"]
        pilot_ids = {r.id for r in self.records if r.type == "ldt4ssc:Pilot"}
        self.updates = load_updates(pilot_ids)
        self.by_id: dict[str, Record] = {}
        for r in self.records + self.pages + self.updates:
            self.by_id.setdefault(r.id, r)
        self.by_file = {r.path.resolve(): r for r in self.records}
        # Data themes of use cases: assigned by the KB editors (kb/use-case-themes.csv), added to the record's own.
        for row in use_case_themes():
            r = self.by_id.get(row["use_case"])
            if r is not None and r.type == "ldt4ssc:UseCase":
                r.fields["dcat:theme"] = list(dict.fromkeys(r.values("dcat:theme") + row["themes"]))
        self.vocab = Graph()
        for p in sorted(VOCAB.glob("*.ttl")):
            self.vocab.parse(p)
        self.vocab_ids = {compact(str(s)) for s in self.vocab.subjects() if not hasattr(s, "n3") or str(s).startswith("http")}
        self._labels = None

    def all_subjects(self) -> list[Record]:
        return self.records + self.pages + self.updates + self.documents

    def resolves(self, curie: str) -> bool:
        return curie in self.by_id or curie in self.vocab_ids

    def label(self, curie_or_iri: str) -> str:
        """A record's title, or a list value's label."""
        cid = compact(curie_or_iri) if curie_or_iri.startswith("http") else curie_or_iri
        if cid in self.by_id:
            return self.by_id[cid].title
        if self._labels is None:
            from rdflib.namespace import SKOS
            self._labels = {compact(str(s)): str(o) for s, o in self.vocab.subject_objects(SKOS.prefLabel)}
        return self._labels.get(cid, cid)

    def pilot_of(self, r: Record) -> str | None:
        """The pilot a harvested record belongs to (organisations: None, they may serve several)."""
        if r.type == "ldt4ssc:Pilot":
            return r.id
        if r.kind == "update":
            return r.extra["pilot"]
        if r.type == "earl:Assertion":
            return r.fields.get("earl:subject")
        if r.type == "adms:Asset" and str(r.fields.get("dcterms:isPartOf", "")).startswith("pilot:"):
            return r.fields["dcterms:isPartOf"]
        for p in self.records:
            if p.type == "ldt4ssc:Pilot" and r.id in p.values("dcterms:subject"):
                return p.id
        return None


# ---------------------------------------------------------------------------
# RDF
# ---------------------------------------------------------------------------

def _plain(v):
    """YAML gives ints and booleans where people wrote text: the model only has text, ids and dates."""
    if isinstance(v, dict):
        return {k: _plain(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_plain(x) for x in v]
    if isinstance(v, (bool, int, float)):
        return str(v)
    return v


def jsonld_node(r: Record) -> dict:
    if r.kind == "document":
        return {"@id": r.id[1:-1], "@type": "http://xmlns.com/foaf/0.1/Document", "dcterms:title": r.title}
    if r.kind == "update":
        node = {k: _plain(v) for k, v in r.fields.items()}
        node["id"] = expand(r.id)
        node["pilot"] = expand(r.extra["pilot"])
        node["@type"] = NS + "PilotUpdate"
        return node
    return {k: _plain(v) for k, v in r.fields.items() if k != "hub"}


def records_graph(kb: KnowledgeBase):
    """The records, Hub pages, other pages (as foaf:Document) and pilot updates, without the lists."""
    from rdflib import Graph

    g = Graph()
    main = [jsonld_node(r) for r in kb.records + kb.pages + kb.documents]
    g.parse(data=json.dumps({"@context": context()["@context"], "@graph": main}), format="json-ld")
    if kb.updates:
        upd = [jsonld_node(r) for r in kb.updates]
        g.parse(data=json.dumps({"@context": update_context()["@context"], "@graph": upd}), format="json-ld")
    # What pilots use, as the KB editors record it (kb/pilot-uses.csv): the pilots' dcterms:requires.
    from rdflib.namespace import DCTERMS
    for row in pilot_uses():
        if row["pilot"] in kb.by_id and row["resource"] in kb.by_id:
            g.add((_iri(row["pilot"]), DCTERMS.requires, _iri(row["resource"])))
    bind_prefixes(g)
    return g


def bind_prefixes(g) -> None:
    for p, ns in prefixes().items():
        g.bind(p, ns, override=True)
    g.bind("sh", "http://www.w3.org/ns/shacl#")


# ---------------------------------------------------------------------------
# Links in fields and texts
# ---------------------------------------------------------------------------

MD_LINK_RE = re.compile(r"(?<!!)\[([^\]]*)\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")


def field_ids(value, path=""):
    """(field path, id) for every compact id in a front matter value."""
    if isinstance(value, dict):
        for k, v in value.items():
            yield from field_ids(v, f"{path}/{k}" if path else k)
    elif isinstance(value, list):
        for v in value:
            yield from field_ids(v, path)
    elif is_curie(value):
        yield path, value


def resolve_relative(src: Path, target: str) -> Path:
    return (src.parent / target.split("#", 1)[0]).resolve()


def check_links(kb: KnowledgeBase) -> list[dict]:
    """Ids in fields, and links in texts: relative links to record files, and ids as link targets."""
    found = []

    def add(r, kind, value, message):
        found.append({"id": r.id, "file": r.rel, "harvested": r.harvested, "kind": kind, "value": value,
                      "message": message, "pilot": kb.pilot_of(r) if r.harvested else None})

    for r in kb.records + kb.pages + kb.updates:
        skip = {"id", "type", "hub"} if r.kind != "update" else {"type", "work_strand", "authors"}
        for key, value in r.fields.items():
            if key in skip:
                continue
            for path, cid in field_ids(value, key):
                if not kb.resolves(cid):
                    add(r, "field", f"{path}: {cid}", "id does not resolve to a record or a list value")
        for m in MD_LINK_RE.finditer(strip_code(r.text)):
            target = m.group(2)
            if is_curie(target):
                if not kb.resolves(target):
                    add(r, "text", target, "link target id does not resolve")
            elif r.kind == "record" and target.split("#", 1)[0].endswith(".md") and not re.match(r"^[a-z]+:", target):
                if resolve_relative(r.path, target) not in kb.by_file:
                    add(r, "text", target, "relative link does not lead to a record file")
    return found


_CODE_RE = re.compile(r"(^```.*?^```|^~~~.*?^~~~|`[^`\n]*`)", re.S | re.M)


def strip_code(text: str) -> str:
    return _CODE_RE.sub(lambda m: " " * len(m.group(0)), text)


# ---------------------------------------------------------------------------
# Validation (SHACL)
# ---------------------------------------------------------------------------

_COMPONENT_TEXT = {
    "MinCountConstraintComponent": "missing",
    "MaxCountConstraintComponent": "more than one value",
    "ClassConstraintComponent": "value is not a record of the expected class",
    "DatatypeConstraintComponent": "value has the wrong datatype",
    "NodeKindConstraintComponent": "value has the wrong kind (id or text)",
    "PatternConstraintComponent": "value does not match the expected pattern",
    "NodeConstraintComponent": "value is not in the expected list",
    "OrConstraintComponent": "value is not in the lists this field takes",
    "QualifiedMinCountConstraintComponent": "no value of the expected list",
    "HasValueConstraintComponent": "value not in the list",
}


def validate(data_graph, shapes_path: Path = MODEL / "shapes.ttl", extra_shapes: list[Path] = ()) -> list[dict]:
    """Validate with pySHACL, no inference. Returns findings: focus, path, severity, message, value."""
    from pyshacl import validate as shacl_validate
    from rdflib import Graph, URIRef
    from rdflib.namespace import RDF, SH

    shapes = Graph().parse(shapes_path)
    for p in extra_shapes:
        shapes.parse(p)
    _, results, _ = shacl_validate(data_graph, shacl_graph=shapes, inference="none", allow_warnings=True,
                                   advanced=True, abort_on_first=False)
    out = []
    for res in results.subjects(RDF.type, SH.ValidationResult):
        focus = results.value(res, SH.focusNode)
        path = results.value(res, SH.resultPath)
        severity = str(results.value(res, SH.resultSeverity)).rsplit("#", 1)[-1]
        source = results.value(res, SH.sourceShape)
        component = str(results.value(res, SH.sourceConstraintComponent)).rsplit("#", 1)[-1]
        value = results.value(res, SH.value)
        shape_msg = shapes.value(source, SH.message) if source is not None else None
        name = shapes.value(source, SH.name) if source is not None else None
        path_text = _path_text(results, path)
        if shape_msg is not None:
            message = str(shape_msg)
        else:
            what = _COMPONENT_TEXT.get(component, component)
            if component == "MinCountConstraintComponent":
                what = "missing (required)" if severity == "Violation" else "missing (recommended)"
            message = f"{name or path_text}: {what}"
        out.append({
            "focus": compact(str(focus)) if isinstance(focus, URIRef) else str(focus),
            "path": path_text, "severity": severity, "message": message,
            "value": compact(str(value)) if value is not None else "",
        })
    return out


def _path_text(g, path) -> str:
    from rdflib import BNode
    from rdflib.collection import Collection
    if path is None:
        return ""
    if isinstance(path, BNode):
        try:
            return "/".join(compact(str(p)) for p in Collection(g, path))
        except Exception:
            return str(path)
    return compact(str(path))


# ---------------------------------------------------------------------------
# The Blueprint's tool tables
# ---------------------------------------------------------------------------

BLUEPRINT_TOOLS = KB / "blueprint-tools.csv"
# The version of the Blueprint the file copies: its living document of 30 September 2026.
BLUEPRINT_TOOLS_SOURCE = ("https://spec.knows.idlab.ugent.be/ldt-interoperability-blueprint/all/"
                          "493f5690ffe73fc7d49e945e4083f3cd5566585f/")
# Section 6.2 of the Blueprint, one table per high-level component: the anchor of each table.
BLUEPRINT_TABLES = {"3": ("6.2.1", "how-to-build-data-acquisition"), "4": ("6.2.2", "how-to-build-data-management"),
                    "5": ("6.2.3", "how-to-build-connectivity"), "6": ("6.2.4", "how-to-build-decision-making"),
                    "7": ("6.2.5", "how-to-build-analysis"), "8": ("6.2.6", "how-to-build-visualisations")}


@lru_cache(maxsize=1)
def blueprint_tools() -> tuple[dict, ...]:
    """The rows of the Blueprint's tool tables (section 6.2), as kb/blueprint-tools.csv copies them: the tool, its
    link, the components the Blueprint says it implements, and the Knowledge Base record for it, if any."""
    import csv
    if not BLUEPRINT_TOOLS.exists():
        return ()
    with open(BLUEPRINT_TOOLS, encoding="utf-8", newline="") as f:
        return tuple({**row, "components": row["components"].split()} for row in csv.DictReader(f))


# ---------------------------------------------------------------------------
# What pilots use
# ---------------------------------------------------------------------------

PILOT_USES = KB / "pilot-uses.csv"
USE_CASE_THEMES = KB / "use-case-themes.csv"


@lru_cache(maxsize=1)
def use_case_themes() -> tuple[dict, ...]:
    """The EU data themes of each use case, as the KB editors assign them (kb/use-case-themes.csv)."""
    import csv
    if not USE_CASE_THEMES.exists():
        return ()
    with open(USE_CASE_THEMES, encoding="utf-8", newline="") as f:
        return tuple({**row, "themes": row["themes"].split()} for row in csv.DictReader(f) if row.get("use_case"))


@lru_cache(maxsize=1)
def pilot_uses() -> tuple[dict, ...]:
    """The resources each pilot uses, as the KB editors record them from the pilots' deliverables
    (kb/pilot-uses.csv): pilot, resource, what for, and the deliverable it comes from."""
    import csv
    if not PILOT_USES.exists():
        return ()
    with open(PILOT_USES, encoding="utf-8", newline="") as f:
        return tuple(row for row in csv.DictReader(f) if row.get("pilot") and row.get("resource"))


# ---------------------------------------------------------------------------
# What is derived
# ---------------------------------------------------------------------------

class Derived:
    """Used by, roles, components, tests of each standard, adherence, and mentions."""

    def __init__(self, kb: KnowledgeBase, mentions: dict[str, set[str]] | None = None):
        from rdflib.namespace import DCTERMS, SKOS

        self.kb = kb
        v = kb.vocab
        resources = [r for r in kb.records if r.type == "adms:Asset"]
        # What pilots use: what the editors record from their deliverables, plus anything a pilot.yaml lists.
        self.pilot_uses: dict[str, list[str]] = {}
        for row in pilot_uses():
            self.pilot_uses.setdefault(row["pilot"], []).append(row["resource"])
        self.used_by: dict[str, list[str]] = {}
        for r in kb.records:
            for target in r.values("dcterms:requires") + self.pilot_uses.get(r.id, []):
                if r.id not in self.used_by.get(target, []):
                    self.used_by.setdefault(target, []).append(r.id)

        # Roles: the collection of resource-type.ttl that holds the resource's type.
        self.role_of_type = {compact(str(m)): compact(str(c)) for c, m in v.subject_objects(SKOS.member)
                             if compact(str(c)).startswith("role:")}
        self.role = {r.id: self.role_of_type.get(str(r.fields.get("dcterms:type", ""))) for r in resources}

        # Components and the building blocks above them.
        self.components = sorted({compact(str(s)) for s in v.subjects(SKOS.inScheme, None)
                                  if compact(str(s)).startswith("comp:")})
        broader = {}
        for s, o in v.subject_objects(SKOS.broader):
            broader.setdefault(compact(str(s)), []).append(compact(str(o)))
        self.broader = broader
        self.comp_bbs = {c: broader.get(c, []) for c in self.components}
        self.comp_close = {c: [compact(str(o)) for o in v.objects(_iri(c), SKOS.closeMatch)] for c in self.components}
        self.recommends = {c: [compact(str(o)) for o in v.objects(_iri(c), DCTERMS.conformsTo)] for c in self.components}

        def ancestors(x):
            seen, todo = set(), [x]
            while todo:
                for b in broader.get(todo.pop(), []):
                    if b not in seen:
                        seen.add(b)
                        todo.append(b)
            return seen

        # The Blueprint's tool tables: which components it lists each record under.
        self.blueprint_listed: dict[str, list[str]] = {}
        for row in blueprint_tools():
            if row["record"]:
                self.blueprint_listed.setdefault(row["record"], []).extend(row["components"])

        self.resource_components: dict[str, list[str]] = {}
        for r in resources:
            themes = r.values("dcat:theme")
            comps = [t for t in themes if t.startswith("comp:")] + self.blueprint_listed.get(r.id, [])
            rtype = r.fields.get("dcterms:type", "")
            for c in self.components:
                if c in comps:
                    continue
                if rtype and rtype in self.comp_close[c]:
                    comps.append(c)
                elif self.role[r.id] == "role:standard" and r.id in self.recommends[c]:
                    comps.append(c)
                elif self.role[r.id] == "role:methodology":
                    bbs = [t for t in themes if t.startswith("bb:")]
                    above = {b for bb in self.comp_bbs[c] for b in {bb} | ancestors(bb)}
                    if any(b in above for b in bbs):
                        comps.append(c)
            self.resource_components[r.id] = sorted(set(comps))

        # Tests: resources in role:test, by the standards they check.
        self.tests_of: dict[str, list[str]] = {}
        for r in resources:
            for std in r.values("dcterms:subject"):
                self.tests_of.setdefault(std, []).append(r.id)

        # Mentions (computed by the caller from the texts) and their reverse.
        self.mentions = mentions or {}
        self.mentioned_in: dict[str, set[str]] = {}
        for src, targets in self.mentions.items():
            for t in targets:
                self.mentioned_in.setdefault(t, set()).add(src)

        self.adherence = {p.id: self._adherence(p) for p in kb.records if p.type == "ldt4ssc:Pilot"}

    def pilot_resources(self, pilot: Record) -> list[str]:
        own = [r.id for r in self.kb.records if r.type == "adms:Asset" and r.fields.get("dcterms:isPartOf") == pilot.id]
        return list(dict.fromkeys(self.pilot_uses.get(pilot.id, []) + pilot.values("dcterms:requires") + own))

    def latest_results(self, pilot_id: str) -> dict[str, Record]:
        """The latest test result per standard for a pilot."""
        latest: dict[str, Record] = {}
        for r in self.kb.records:
            if r.type == "earl:Assertion" and r.fields.get("earl:subject") == pilot_id:
                std = r.fields.get("earl:test")
                date = str((r.fields.get("earl:result") or {}).get("dcterms:date", ""))
                if std not in latest or date > str((latest[std].fields.get("earl:result") or {}).get("dcterms:date", "")):
                    latest[std] = r
        return latest

    def _adherence(self, pilot: Record) -> dict[str, dict]:
        res = self.pilot_resources(pilot)
        latest = self.latest_results(pilot.id)
        out = {}
        for c in self.components:
            counting = [r for r in res if c in self.resource_components.get(r, [])]
            recommended = self.recommends[c]
            aligned = [r for r in res if r in recommended] + [
                r for r in counting if set(self.kb.by_id[r].values("dcterms:conformsTo")) & set(recommended)]
            results = [latest[s] for s in recommended if s in latest]
            outcomes = [str((x.fields.get("earl:result") or {}).get("earl:outcome")) for x in results]
            level = 3 if "earl:passed" in outcomes else 2 if aligned else 1 if counting else 0
            out[c] = {"level": level, "resources": sorted(set(counting) | set(aligned)),
                      "results": [x.id for x in results], "failed": "earl:failed" in outcomes,
                      "recommends": bool(recommended)}
        return out


def _iri(curie: str):
    from rdflib import URIRef
    return URIRef(expand(curie))


# ---------------------------------------------------------------------------
# Mentions: the matching code shared by the build and the MkDocs hook
# ---------------------------------------------------------------------------

AUTOLINK_EXCLUDE = MODEL / "autolink-exclude.txt"
NAME_MIN = 3            # never names shorter than this
CASE_SENSITIVE_UNDER = 6  # names shorter than this, or written in capitals, match case-sensitively
SKIP_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6", "code", "pre", "a", "script", "style", "kbd", "abbr", "svg"}
LINKABLE_KINDS = {"adms:Asset", "foaf:Organization", "ldt4ssc:Pilot", "ldt4ssc:UseCase", "ldt4ssc:Demonstrator",
                  "ldt4ssc:OpenCall", "ldt4ssc:GlossaryTerm"}


def _name_key(name: str) -> str:
    """Names match case-insensitively from CASE_SENSITIVE_UNDER letters on, except names written in capitals
    ("MUNICIPAL", "PERFORM", "INSPIRE"), which name a pilot or an acronym only when written that way."""
    if len(name) < CASE_SENSITIVE_UNDER or (name == name.upper() and any(c.isalpha() for c in name)):
        return name
    return name.lower()


# External links to a record: a link to one of these addresses of a record leads to the record's page.
RECORD_ADDRESS_FIELDS = ("dcat:landingPage", "foaf:homepage", "doap:repository")
# Link texts that say where a link goes rather than what it is about: such a link stays external.
GENERIC_LINK_TEXT = {"github", "gitlab", "website", "web site", "site", "link", "here", "pdf", "documentation",
                     "docs", "repository", "repo", "source", "source code", "code", "homepage", "home page",
                     "more", "read more", "learn more", "download", "user guide", "user manual", "specification"}


def named_after(term: "Record", r: "Record") -> bool:
    """Whether a record is named after a glossary term: one of its names is the term's name or abbreviation,
    or contains it as a word ("SIMPL" in "SIMPL-Open", "LORDIMAS" in "LORDIMAS – Local and …")."""
    keys = [term.title] + [str(n) for n in term.values("skos:altLabel")]
    names = [r.title] + [str(n) for n in r.values("skos:altLabel")]
    return any(n.lower() == k.lower() or re.search(r"(?<![\w-])" + re.escape(k) + r"(?![\w])", n)
               for k in keys if len(k) >= NAME_MIN for n in names)


def url_key(url: str) -> str:
    """An address compared without its scheme, www., query, fragment, trailing slash or case."""
    url = url.strip().split("#", 1)[0].split("?", 1)[0]
    return re.sub(r"^https?://(www\.)?", "", url, flags=re.I).rstrip("/").lower()


def generic_link_text(text: str) -> bool:
    t = text.strip().lower()
    return (not t or t in GENERIC_LINK_TEXT or t.startswith(("download", "http://", "https://", "www."))
            or bool(re.fullmatch(r"[\w.-]+\.[a-z]{2,}(/\S*)?", t)))


class Linker:
    """Finds the records a text mentions: by id as a link target, by a relative link to a record
    file, and by name (a record's title or other names), under the rules of automatic linking."""

    def __init__(self, kb: KnowledgeBase):
        self.kb = kb
        excluded = set()
        if AUTOLINK_EXCLUDE.exists():
            excluded = {l.strip().lower() for l in AUTOLINK_EXCLUDE.read_text(encoding="utf-8").splitlines()
                        if l.strip() and not l.lstrip().startswith("#")}
        owners: dict[str, set[str]] = {}
        spelled: dict[str, str] = {}
        for r in kb.records:
            if r.type not in LINKABLE_KINDS:
                continue
            names = [r.title] + [str(n) for n in r.values("skos:altLabel")]
            for n in names:
                n = n.strip()
                if len(n) < NAME_MIN or n.lower() in excluded:
                    continue
                key = _name_key(n)
                owners.setdefault(key, set()).add(r.id)
                spelled.setdefault(key, n)
        self.owners = owners   # every record with each name, ambiguous ones included (resolve_external)
        # Records by their own addresses, for external links (resolve_external).
        self.by_address: dict[str, set[str]] = {}
        self.addresses: dict[str, set[str]] = {}
        for r in kb.records:
            if r.type in LINKABLE_KINDS and r.type != "ldt4ssc:GlossaryTerm":
                for f in RECORD_ADDRESS_FIELDS:
                    for u in r.values(f):
                        if isinstance(u, str) and u.startswith(("http://", "https://")):
                            self.by_address.setdefault(url_key(u), set()).add(r.id)
                            self.addresses.setdefault(r.id, set()).add(url_key(u))
        self.names = {k: rid for k, v in owners.items() if (rid := self._owner(v))}
        self.ambiguous = {spelled[k]: sorted(v) for k, v in owners.items() if k not in self.names}
        alts = []
        for key in sorted(self.names, key=len, reverse=True):
            text = re.escape(spelled[key])
            alts.append(f"(?i:{text})" if key == key.lower() and key != key.upper() else text)   # any case, or as written
        self.regex = re.compile(r"(?<!\w)(?:" + "|".join(alts) + r")(?!\w)") if alts else None

    def _owner(self, ids: set[str]) -> str | None:
        """The record a name in running text stands for, when several records have it: a product over its
        organisation ("KServe"), and a record over the glossary terms that point to it with rdfs:seeAlso
        ("W3C", "ETSI"). Any other tie leaves the name unlinked."""
        if len(ids) == 1:
            return next(iter(ids))
        records = [x for x in ids if not x.startswith("term:")]
        terms = [x for x in ids if x.startswith("term:")]
        if len(records) > 1:
            assets = [x for x in records if self.kb.by_id[x].type == "adms:Asset"]
            records = assets if len(assets) == 1 else records
        if len(records) == 1 and all(records[0] in self.kb.by_id[t].values("rdfs:seeAlso") for t in terms):
            return records[0]
        return None

    def find_names(self, text: str):
        """(start, end, record id) for each name mentioned in a piece of plain text."""
        if not self.regex or not text:
            return
        for m in self.regex.finditer(text):
            rid = self.names.get(_name_key(m.group(0)))
            if rid:
                yield m.start(), m.end(), rid

    def resolve_external(self, href: str, text: str) -> tuple[str, bool] | None:
        """The record an external link is about, and whether the link goes to the record's own address.
        A link whose whole text is a record's name is about that record, wherever it goes. When the name is a
        glossary term's, the link is about the record named after the term among its rdfs:seeAlso ("SIMPL" →
        SIMPL-Open), or else the term itself. A link to a record's landing page, homepage or repository is about
        that record too, unless its text says where it goes ("GitHub", "Website", "Download …", a URL)."""
        href = href.strip()
        if not re.match(r"^https?://", href, re.I):
            return None
        key = url_key(href)
        name = " ".join(text.split()).strip(" *_()")
        owners = self.owners.get(_name_key(name), set()) if len(name) >= NAME_MIN else set()
        records = [x for x in owners if not x.startswith("term:")]
        terms = [x for x in owners if x.startswith("term:")]
        if len(records) > 1:   # a product and its organisation share the name ("KServe"): the product
            assets = [x for x in records if self.kb.by_id[x].type == "adms:Asset"]
            records = assets if len(assets) == 1 else records
        if len(records) == 1:   # a record's name, even if a glossary term has it too: the record
            return records[0], key in self.addresses.get(records[0], ())
        if not records and len(terms) == 1:
            term = self.kb.by_id[terms[0]]
            named = [x for x in term.values("rdfs:seeAlso") if x in self.kb.by_id and not x.startswith("term:")
                     and named_after(term, self.kb.by_id[x])]
            rid = named[0] if len(named) == 1 else term.id
            return rid, key in self.addresses.get(rid, ())
        if generic_link_text(name):   # by address only: not when the text says where it goes
            return None
        rids = self.by_address.get(key, set())
        if len(rids) > 1:   # an organisation and its product at one address: the product
            assets = {x for x in rids if self.kb.by_id[x].type == "adms:Asset"}
            rids = assets if len(assets) == 1 else rids
        if len(rids) != 1:
            return None
        rid = next(iter(rids))
        # An acronym or a code ("OGC", "ISO/IEC 30186") names an organisation or a standard, not necessarily the
        # record at that address: only when it is the record's, as its name or in brackets ("… (ODRL)").
        if re.fullmatch(r"[A-Z0-9][A-Z0-9 ./:&+-]*", name):
            r = self.kb.by_id[rid]
            names = [r.title] + [str(n) for n in r.values("skos:altLabel")]
            if not any(n == name or f"({name})" in n for n in names):
                return None
        return rid, True

    def resolve_href(self, href: str, source: Path | None) -> str | None:
        """The record an explicit link points to: an id, or (from a record) a relative link to its file."""
        href = href.strip()
        if is_curie(href) and href in self.kb.by_id:
            return href
        if source is not None and href.split("#", 1)[0].endswith(".md") and not re.match(r"^[a-z]+:", href):
            r = self.kb.by_file.get(resolve_relative(source, href))
            return r.id if r else None
        return None


try:
    from markdown.extensions import Extension
    from markdown.treeprocessors import Treeprocessor
except ImportError:  # the build always has Markdown (MkDocs needs it)
    Extension = Treeprocessor = object


META_CLASS = "kb-meta"   # generated blocks (fields, "used by", catalogues): explicit links only, no names


class MentionTreeprocessor(Treeprocessor):
    """Walks the rendered page, never inside headings, code or existing links.

    Explicit links (an id as the target, or a relative link from a record to a record file) are
    mentions. Plain names are mentions too, except inside blocks with the class `kb-meta`, and so are
    external links to a record (Linker.resolve_external), outside those blocks. A link followed by
    `{ .kb-external }` stays as written.

    collect mode (kb.py build): only records what the page mentions, for the graph.
    link mode (the MkDocs hook): also turns mentions of names into links, through
    `make_link(parent, record_id, text)`, the first one per page or all of them, and passes every
    existing link to `on_explicit(element, record_id or None)`, which may rewrite it, and each external
    link to a record to `on_external(parent, element, record_id, own_address)`, after the walk.
    """

    def __init__(self, md, linker: Linker, make_link=None, on_explicit=None, first_only: bool = True,
                 terms_first_only: bool = True, on_external=None):
        super().__init__(md)
        self.linker = linker
        self.make_link = make_link
        self.on_explicit = on_explicit
        self.on_external = on_external
        self._external: list[tuple] = []
        self.first_only = first_only
        self.terms_first_only = terms_first_only
        self.subject: str | None = None      # the page's own record, never linked to itself
        self.source: Path | None = None      # the record file, for relative links
        self.found: set[str] = set()
        self._seen: set[str] = set()

    def reset(self, subject: str | None, source: Path | None) -> None:
        self.subject, self.source = subject, source
        self.found, self._seen, self._external = set(), set(), []

    def run(self, root):
        # In reading order: a record already linked in the text (explicitly or by name) is not linked again,
        # in the page or, with first_only="section", until the next h2. Links in kb-meta blocks (key facts,
        # "used by") do not count, so a description above the facts still links what they list.
        self._walk(root, True)
        external, self._external = self._external, []
        if self.on_external:
            for parent, a, rid, own in external:
                self.on_external(parent, a, rid, own)
        return None

    def _walk(self, el, names: bool):
        if el.tag in SKIP_TAGS:
            return
        names = names and META_CLASS not in (el.get("class") or "").split()
        children = list(el)   # before linking names: the new links need no walk
        if names:
            el.text = self._text(el, el.text, None)
        for child in children:
            if child.tag == "h2":   # a new section: what is linked once per section is linked again
                self._seen = {x for x in self._seen if (self.terms_first_only if x.startswith("term:")
                                                         else self.first_only) != "section"}
            if child.tag == "a":
                rid = self.linker.resolve_href(child.get("href", ""), self.source)
                if rid and rid != self.subject:
                    self.found.add(rid)
                    if names:
                        self._seen.add(rid)
                if self.on_explicit:
                    self.on_explicit(child, rid)
                if not rid and names and "kb-external" not in (child.tail or "").split("}", 1)[0]:
                    hit = self.linker.resolve_external(child.get("href", ""), "".join(child.itertext()))
                    if hit and hit[0] != self.subject:
                        self.found.add(hit[0])
                        self._seen.add(hit[0])
                        self._external.append((el, child) + hit)
            elif child.tag not in SKIP_TAGS:
                self._walk(child, names)
            if names:
                child.tail = self._text(el, child.tail, child)

    def _text(self, parent, text, after):
        if not text:
            return text
        pieces, pos = [], 0
        for start, end, rid in self.linker.find_names(text):
            if rid == self.subject:
                continue
            self.found.add(rid)
            first_only = self.terms_first_only if rid.startswith("term:") else self.first_only
            if self.make_link is None or (first_only and rid in self._seen):
                continue
            self._seen.add(rid)
            pieces.append((text[pos:start], rid, text[start:end]))
            pos = end
        if not pieces:
            return text
        index = list(parent).index(after) + 1 if after is not None else 0
        for i, (before, rid, name) in enumerate(pieces):
            link = self.make_link(parent, rid, name)
            link.tail = pieces[i + 1][0] if i + 1 < len(pieces) else text[pos:]
            parent.insert(index + i, link)
        return pieces[0][0]


class MentionExtension(Extension):
    def __init__(self, processor_factory):
        super().__init__()
        self.factory = processor_factory
        self.processor = None

    def extendMarkdown(self, md):
        self.processor = self.factory(md)
        # After the inline patterns (20) have made the links, before prettify (10) and attr_list (8).
        md.treeprocessors.register(self.processor, "kb_mentions", 15)


# Extensions that only work inside MkDocs (they need its link resolver): left out when rendering offline.
_MKDOCS_ONLY = {"material.extensions.preview"}


def markdown_config() -> tuple[list, dict]:
    """The site's Markdown extensions and their settings, as mkdocs.yml declares them."""
    import contextlib
    import io as _io
    from mkdocs.config import load_config

    with contextlib.redirect_stdout(_io.StringIO()), contextlib.redirect_stderr(_io.StringIO()):
        cfg = load_config(str(ROOT / "mkdocs.yml"))
    exts = [e for e in cfg["markdown_extensions"] if not (isinstance(e, str) and e in _MKDOCS_ONLY)]
    return exts, {k: v for k, v in dict(cfg["mdx_configs"]).items() if k not in _MKDOCS_ONLY}


def mention_source(r: Record) -> str:
    """The Markdown whose links and names count as the record's mentions: a record's description and
    text (its page shows both), or a page's text. The MkDocs hook renders the same text."""
    if r.kind == "record":
        desc = r.fields.get("dcterms:description") or r.fields.get("skos:definition") or ""
        return (str(desc).strip() + "\n\n" + r.text) if desc else r.text
    return r.text


def own_record(r: Record) -> str:
    """The record a page or text is about, which it never links to by name."""
    return r.extra.get("self", r.id)


def compute_mentions(kb: KnowledgeBase, linker: Linker | None = None) -> dict[str, set[str]]:
    """Every record each record, Hub page, update and other page links to, explicitly or by name."""
    import markdown

    linker = linker or Linker(kb)
    exts, configs = markdown_config()
    ext = MentionExtension(lambda md: MentionTreeprocessor(md, linker))
    import contextlib
    import io as _io
    with contextlib.redirect_stdout(_io.StringIO()), contextlib.redirect_stderr(_io.StringIO()):
        md = markdown.Markdown(extensions=exts + [ext], extension_configs=configs)
    out: dict[str, set[str]] = {}
    old = Path.cwd()
    import os
    os.chdir(ROOT)   # pymdownx.snippets reads relative to the project, as under MkDocs
    quiet = contextlib.ExitStack()   # extensions print deprecation notices on first use
    quiet.enter_context(contextlib.redirect_stdout(_io.StringIO()))
    quiet.enter_context(contextlib.redirect_stderr(_io.StringIO()))
    try:
        for r in kb.all_subjects():
            source = mention_source(r)
            if not source.strip():
                continue
            md.reset()
            ext.processor.reset(own_record(r), r.path if r.kind == "record" else None)
            try:
                md.convert(source)
            except Exception:
                continue
            if ext.processor.found:
                out[r.id] = set(ext.processor.found)
    finally:
        quiet.close()
        os.chdir(old)
    return out
