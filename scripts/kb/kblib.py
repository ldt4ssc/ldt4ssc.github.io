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
            out.append(Record(id=f"<{HUB}/{site_url(rel)}>", type="foaf:Document",
                              fields={"title": fm.get("title") or first_heading(body) or rel},
                              text=body, path=path, kind="document"))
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
