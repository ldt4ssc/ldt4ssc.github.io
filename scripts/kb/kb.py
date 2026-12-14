"""The LDT4SSC Knowledge Base tool: build, check and navigate the graph, offline.

    python scripts/kb/kb.py build                    read, check links, validate, derive, write the graph
    python scripts/kb/kb.py check [--all]            links and validation only (pull requests); --all: warnings too
    python scripts/kb/kb.py check-links [--internal] [--external]
    python scripts/kb/kb.py check-duplicates
    python scripts/kb/kb.py check-stale
    python scripts/kb/kb.py show <id>                fields, text, links out and links in
    python scripts/kb/kb.py search <text>
    python scripts/kb/kb.py used-by <id>
    python scripts/kb/kb.py query <sparql or file> [--name N]

Only check-links --external and check-stale use the network. See AGENTS.md.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import re
import shutil
import subprocess
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import harvest  # noqa: E402
import kblib  # noqa: E402
from kblib import DOCS, HUB, KB, MODEL, ROOT, CLASS_LABELS, compact, expand  # noqa: E402

OUT = DOCS / "kb"
INDEX_MD = KB / "INDEX.md"
# The DCAT-AP 3.0.1 constraints. Its ranges.ttl is kept beside them but not used: pySHACL rejects it
# (property shapes it lists are not well-formed on their own), so value classes are not checked here.
DCAT_AP_SHAPES = [MODEL / "external" / "dcat-ap-3.0.1" / "dcat-ap-SHACL.ttl"]
CC_BY_SA = "http://publications.europa.eu/resource/authority/licence/CC_BYSA_4_0"
CLASS_ORDER = ["adms:Asset", "foaf:Organization", "ldt4ssc:Pilot", "ldt4ssc:UseCase", "ldt4ssc:Demonstrator",
               "ldt4ssc:OpenCall", "ldt4ssc:GlossaryTerm", "earl:Assertion", "ldt4ssc:HubPage", "ldt4ssc:PilotUpdate"]


def say(*parts):
    print(*parts, flush=True)


# ---------------------------------------------------------------------------
# Steps 1-3: read, check links, validate
# ---------------------------------------------------------------------------

def check(kb: kblib.KnowledgeBase):
    """Returns (link findings, SHACL findings, records graph). Each finding knows its record."""
    links = kblib.check_links(kb)
    graph = kblib.records_graph(kb)
    data = graph + kb.vocab
    shacl = kblib.validate(data)
    for f in shacl:
        r = kb.by_id.get(f["focus"])
        f["harvested"] = bool(r and r.harvested)
        f["file"] = r.rel if r else ""
        f["pilot"] = kb.pilot_of(r) if r is not None and r.harvested else None
    return links, shacl, graph


def print_findings(links, shacl, all_warnings: bool) -> tuple[int, int]:
    """Print what blocks a build and, with all_warnings, the warnings grouped by message.
    Returns (curated problems, harvested problems)."""
    curated_links = [l for l in links if not l["harvested"]]
    harvested_links = [l for l in links if l["harvested"]]
    curated_v = [f for f in shacl if f["severity"] == "Violation" and not f["harvested"]]
    harvested_v = [f for f in shacl if f["severity"] == "Violation" and f["harvested"]]
    for title, items in (("Broken links in curated records", curated_links),
                         ("Violations in curated records", curated_v)):
        if items:
            say(f"\n{title} ({len(items)}): these fail the build")
            for i in items:
                say(f"  {i['file']}: {i.get('value') or ''} {i['message']}".rstrip()
                    if "kind" in i else f"  {i['file']} ({i['focus']}): {i['message']} {i['value']}".rstrip())
    if harvested_links or harvested_v:
        say(f"\nHarvested records: {len(harvested_v)} violations, {len(harvested_links)} broken links "
            "(reported in kb/harvested/REPORT.md; they do not fail the build)")
        for i in harvested_links:
            say(f"  {i['file']}: {i['value']} {i['message']}")
        for i in harvested_v:
            say(f"  {i['file']} ({i['focus']}): {i['message']} {i['value']}".rstrip())
    warnings = [f for f in shacl if f["severity"] != "Violation"]
    groups = defaultdict(list)
    for f in warnings:
        groups[(f["message"], f["harvested"])].append(f["focus"])
    say(f"\nWarnings: {len(warnings)}, grouped by message")
    for (message, harvested), focus in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        where = "harvested" if harvested else "curated"
        say(f"  {len(focus):4}  {message}  [{where}]")
        if all_warnings:
            for x in sorted(focus):
                say(f"          {x}")
    return len(curated_links) + len(curated_v), len(harvested_links) + len(harvested_v)


# ---------------------------------------------------------------------------
# Step 5: write the graph, the catalogue and the index
# ---------------------------------------------------------------------------

def add_derived(graph, kb: kblib.KnowledgeBase, derived: kblib.Derived) -> None:
    from rdflib import URIRef
    from rdflib.namespace import DCAT, DCTERMS

    def iri(x):
        return URIRef(x[1:-1]) if x.startswith("<") else URIRef(expand(x))

    for target, users in derived.used_by.items():
        for u in users:
            graph.add((iri(target), DCTERMS.isRequiredBy, iri(u)))
    for rid, comps in derived.resource_components.items():
        for c in comps:
            graph.add((iri(rid), DCAT.theme, iri(c)))
    for src, targets in derived.mentions.items():
        for t in targets:
            graph.add((iri(src), DCTERMS.references, iri(t)))
            graph.add((iri(t), DCTERMS.isReferencedBy, iri(src)))


def git_dates(paths: list[Path]) -> dict[Path, str]:
    """The date of the last commit of each file (one git call); files not committed get today's date."""
    today = dt.date.today().isoformat()
    out = {}
    try:
        log = subprocess.run(["git", "log", "--format=@%cs", "--name-only", "--", "kb/resource", "kb/harvested/resource"],
                             cwd=ROOT, capture_output=True, text=True, timeout=30).stdout
        date = None
        for line in log.splitlines():
            if line.startswith("@"):
                date = line[1:]
            elif line.strip():
                p = (ROOT / line.strip()).resolve()
                out.setdefault(p, date)
    except Exception:
        pass
    return {p: out.get(p.resolve(), today) for p in paths}


def catalogue(kb: kblib.KnowledgeBase, derived: kblib.Derived):
    """DCAT-AP 3 export following ADMS-AP: the catalogue, each resource, and the Knowledge Base itself."""
    from rdflib import Graph, Literal, URIRef
    from rdflib.namespace import DCAT, DCTERMS, FOAF, RDF, SKOS, XSD

    ADMS = kblib.prefixes()["adms"]
    g = Graph()
    kblib.bind_prefixes(g)
    cat = URIRef(f"{HUB}/kb/catalogue")
    publisher = URIRef(expand("agent:ldt4ssc"))
    licence = URIRef(CC_BY_SA)
    g.add((licence, RDF.type, DCTERMS.LicenseDocument))

    def en(text):
        return Literal(text, lang="en")

    g.add((cat, RDF.type, DCAT.Catalog))
    g.add((cat, DCTERMS.title, en("LDT4SSC Knowledge Base")))
    g.add((cat, DCTERMS.description, en(
        "The resources of the LDT4SSC Knowledge Base: standards, tools, services, data, methodologies and tests "
        "for Local Digital Twins, as curated by the LDT4SSC project and harvested from its pilots.")))
    g.add((cat, DCTERMS.publisher, publisher))
    g.add((cat, DCTERMS.license, licence))
    g.add((cat, FOAF.homepage, URIRef(HUB + "/")))
    g.add((URIRef(HUB + "/"), RDF.type, FOAF.Document))

    agents = {publisher}
    resources = [r for r in kb.records if r.type == "adms:Asset"]
    dates = git_dates([r.path for r in resources])
    view_of = {compact(str(s)): o for s, o in kb.vocab.subject_objects(DCTERMS.isPartOf)}
    for r in resources:
        s = URIRef(r.iri)
        g.add((cat, DCAT.dataset, s))
        g.add((s, RDF.type, URIRef(ADMS + "Asset")))
        g.add((s, RDF.type, DCAT.Dataset))
        g.add((s, DCTERMS.title, en(r.title)))
        if r.fields.get("dcterms:description"):
            g.add((s, DCTERMS.description, en(str(r.fields["dcterms:description"]).strip())))
        # DCAT-AP allows one publisher per dataset: the export keeps the first; the record keeps them all.
        for p in r.values("dcterms:publisher")[:1]:
            g.add((s, DCTERMS.publisher, URIRef(expand(p))))
            agents.add(URIRef(expand(p)))
        if r.fields.get("dcat:landingPage"):
            page = URIRef(r.fields["dcat:landingPage"])
            g.add((s, DCAT.landingPage, page))
            g.add((page, RDF.type, FOAF.Document))
        rtype = r.fields.get("dcterms:type")
        if rtype:
            g.add((s, DCTERMS.type, URIRef(expand(rtype))))
            g.add((URIRef(expand(rtype)), RDF.type, SKOS.Concept))
            g.add((URIRef(expand(rtype)), SKOS.prefLabel, en(kb.label(rtype))))
            view = view_of.get(rtype)
            if view is not None:
                g.add((s, URIRef(ADMS + "interoperabilityLevel"), view))
        for theme in r.values("dcat:theme"):
            if theme.startswith("bb:"):
                g.add((s, DCAT.keyword, en(kb.label(theme))))
        g.add((s, DCTERMS.modified, Literal(dates[r.path], datatype=XSD.date)))

    for a in agents:
        g.add((a, RDF.type, FOAF.Agent))
        g.add((a, RDF.type, FOAF.Organization))
        g.add((a, FOAF.name, en(kb.label(compact(str(a))))))

    ds = URIRef(f"{HUB}/kb/")
    g.add((cat, DCAT.dataset, ds))
    g.add((ds, RDF.type, DCAT.Dataset))
    g.add((ds, DCTERMS.title, en("LDT4SSC Knowledge Base graph")))
    g.add((ds, DCTERMS.description, en(
        "The whole LDT4SSC Knowledge Base as one RDF graph: resources, organisations, pilots, use cases, "
        "demonstrators, test results, glossary terms, Hub pages and pilot updates, with the links derived from them.")))
    g.add((ds, DCTERMS.publisher, publisher))
    g.add((ds, DCAT.landingPage, URIRef(HUB + "/")))
    g.add((ds, DCTERMS.modified, Literal(dt.date.today().isoformat(), datatype=XSD.date)))
    for name, media, ftype in (("kb.ttl", "text/turtle", "RDF_TURTLE"),
                               ("kb.jsonld", "application/ld+json", "JSON_LD"),
                               ("catalogue.ttl", "text/turtle", "RDF_TURTLE")):
        dist = URIRef(f"{HUB}/kb/{name}#distribution")
        url = URIRef(f"{HUB}/kb/{name}")
        g.add((ds, DCAT.distribution, dist))
        g.add((dist, RDF.type, DCAT.Distribution))
        g.add((dist, DCTERMS.title, en(name)))
        g.add((dist, DCAT.accessURL, url))
        g.add((dist, DCAT.downloadURL, url))
        g.add((dist, DCTERMS.license, licence))
        mt = URIRef(f"https://www.iana.org/assignments/media-types/{media}")
        g.add((dist, DCAT.mediaType, mt))
        g.add((mt, RDF.type, DCTERMS.MediaType))
        fmt = URIRef(f"http://publications.europa.eu/resource/authority/file-type/{ftype}")
        g.add((dist, DCTERMS["format"], fmt))
        g.add((fmt, RDF.type, DCTERMS.MediaTypeOrExtent))
    return g


def write_index(kb: kblib.KnowledgeBase) -> None:
    groups = defaultdict(list)
    for r in kb.records + kb.pages + kb.updates:
        groups[r.type].append(r)
    lines = ["# Knowledge Base index", "",
             "Every record, with its id, class, title and file. Generated by `python scripts/kb/kb.py build` "
             "and committed with each harvest: do not edit.", ""]
    lines.append(" · ".join(f"{CLASS_LABELS.get(t, t)}: {len(groups[t])}" for t in CLASS_ORDER if groups[t]))
    lines.append("")
    for t in CLASS_ORDER + sorted(set(groups) - set(CLASS_ORDER)):
        if not groups[t]:
            continue
        lines += [f"## {CLASS_LABELS.get(t, t)} (`{t}`)", "", "| Id | Title | File |", "|---|---|---|"]
        for r in sorted(groups[t], key=lambda r: r.id):
            rel = Path(r.rel)
            link = rel.relative_to("kb").as_posix() if rel.parts[0] == "kb" else "../" + rel.as_posix()
            title = r.title.replace("|", "\\|")
            lines.append(f"| `{r.id}` | {title} | [{rel.as_posix()}]({link}) |")
        lines.append("")
    INDEX_MD.write_text("\n".join(lines), encoding="utf-8", newline="\n")


def write_outputs(kb, graph, derived) -> list[dict]:
    from rdflib import Graph

    OUT.mkdir(parents=True, exist_ok=True)
    add_derived(graph, kb, derived)
    graph.serialize(OUT / "kb.ttl", format="turtle")
    graph.serialize(OUT / "kb.nt", format="nt", encoding="utf-8")
    graph.serialize(OUT / "kb.jsonld", format="json-ld", context=kblib.context()["@context"], auto_compact=True)
    vocab = Graph()
    vocab += kb.vocab
    kblib.bind_prefixes(vocab)
    vocab.serialize(OUT / "vocab.ttl", format="turtle")
    shutil.copyfile(MODEL / "ldt4ssc.ttl", OUT / "ldt4ssc.ttl")
    shutil.copyfile(MODEL / "shapes.ttl", OUT / "shapes.ttl")
    cat = catalogue(kb, derived)
    cat.serialize(OUT / "catalogue.ttl", format="turtle")
    cat.serialize(OUT / "catalogue.jsonld", format="json-ld", auto_compact=True)
    index = [{"id": r.id, "iri": r.iri, "class": r.type, "title": r.title, "file": r.rel,
              "page": f"{HUB}/{kblib.page_path(r.id)}" if kblib.page_path(r.id) else None}
             for r in kb.records + kb.pages + kb.updates]
    (OUT / "index.json").write_text(json.dumps(index, indent=1, ensure_ascii=False), encoding="utf-8")
    write_index(kb)
    return kblib.validate(cat, DCAT_AP_SHAPES[0])


def write_harvest_report(kb, links, shacl) -> bool:
    """Rewrite kb/harvested/REPORT.md with the findings. False when there is no harvest to report on."""
    reports = harvest.load_reports()
    if not reports:
        return False
    by_pilot = defaultdict(list)
    contributors = defaultdict(list)
    for r in kb.records:
        if r.type == "ldt4ssc:Pilot":
            for a in r.values("dcterms:contributor"):
                contributors[a].append(r.id)
    for f in shacl:
        if not f["harvested"]:
            continue
        pilots = [f["pilot"]] if f["pilot"] else contributors.get(f["focus"], [])
        for p in pilots:
            by_pilot[p].append(f)
    for l in links:
        if l["harvested"]:
            for p in ([l["pilot"]] if l["pilot"] else contributors.get(l["id"], [])):
                by_pilot[p].append({"severity": "Broken link", "focus": l["id"], "path": l["value"],
                                    "message": l["message"]})
    ordered = {p: sorted(fs, key=lambda f: (f["focus"], f["path"], f["severity"], f["message"]))
               for p, fs in by_pilot.items()}
    harvest.write_report(reports, ordered)
    return True


def cmd_build(args) -> int:
    t0 = time.time()
    kb = kblib.KnowledgeBase()
    say(f"Read {len(kb.records)} records ({sum(r.harvested for r in kb.records)} harvested), "
        f"{len(kb.pages)} Hub pages, {len(kb.documents)} other pages and {len(kb.updates)} pilot updates.")
    links, shacl, graph = check(kb)
    curated, harvested = print_findings(links, shacl, args.all)
    rewritten = write_harvest_report(kb, links, shacl)
    # The editors' CSV files: listed in the harvest report (and its issue), not failing the build.
    problems = curated_file_problems(kb)
    report = kblib.KB / "harvested" / "REPORT.md"
    if problems and rewritten and report.exists():
        report.write_text(report.read_text(encoding="utf-8").rstrip() + "\n\n## KB editors' files\n\n"
                          "Rows that no longer match the Knowledge Base, after a harvest or an edit. "
                          "Fix them in the file named.\n\n" + "\n".join(f"- {x}" for x in problems) + "\n",
                          encoding="utf-8")
    for x in problems:
        say(f"Editors' files: {x}")
    if curated:
        say(f"\nBuild failed: {curated} problems in curated records.")
        return 1
    linker = kblib.Linker(kb)
    mentions = kblib.compute_mentions(kb, linker)
    derived = kblib.Derived(kb, mentions)
    cat_findings = write_outputs(kb, graph, derived)
    groups = Counter((f["severity"], f["message"]) for f in cat_findings)
    say(f"\nCatalogue (DCAT-AP 3.0.1 shapes): {len(cat_findings)} findings"
        + ("" if not groups else ", reported, not failing the build:"))
    for (sev, msg), n in groups.most_common():
        say(f"  {n:4}  {sev}: {msg}")
    pilots = [r for r in kb.records if r.type == "ldt4ssc:Pilot"]
    say(f"\nMentions: {sum(len(v) for v in mentions.values())} links from {len(mentions)} records and pages; "
        f"{len(linker.ambiguous)} names left unlinked as ambiguous (kb.py check-links --internal lists them).")
    say("Adherence (components at level 0/1/2/3): " + "; ".join(
        f"{p.id.split(':')[1]} " + "/".join(str(sum(1 for a in derived.adherence[p.id].values() if a['level'] == n))
                                            for n in range(4)) for p in pilots))
    say(f"Wrote {OUT.relative_to(ROOT).as_posix()}/ (kb.ttl, kb.jsonld, kb.nt, vocab.ttl, catalogue.ttl, "
        f"catalogue.jsonld, index.json), kb/INDEX.md and kb/harvested/REPORT.md in {time.time() - t0:.1f} s.")
    return 0


def curated_file_problems(kb) -> list[str]:
    """Problems in the KB editors' CSV files: kb/blueprint-tools.csv, kb/use-case-themes.csv, kb/pilot-uses.csv.
    `kb.py check` fails on them; `kb.py build` lists them in the harvest report, since a pilot renaming a use case
    or dropping a record can cause them between two harvests."""
    out = []
    # kb/blueprint-tools.csv: known tables and components; a record that exists or was removed.
    removed = {line.split(",", 1)[0] for line in (kblib.KB / "REMOVED.csv").read_text(encoding="utf-8").splitlines()[1:]}
    components = set(kblib.Derived(kb).components)
    for n, row in enumerate(kblib.blueprint_tools(), start=2):
        problems = [f"unknown table {row['table']}"] if row["table"] not in kblib.BLUEPRINT_TABLES else []
        problems += [f"unknown component {c}" for c in row["components"] if c not in components]
        if not row["components"]:
            problems.append("no component")
        if row["record"] and row["record"] not in kb.by_id and row["record"] not in removed:
            problems.append(f"no record {row['record']}")
        out += [f"kb/blueprint-tools.csv line {n} ({row['tool']}): {x}" for x in problems]
    # kb/use-case-themes.csv: known use cases and data themes.
    data_themes = {kblib.compact(str(x)) for x in kb.vocab.subjects()}
    for n, row in enumerate(kblib.use_case_themes(), start=2):
        r = kb.by_id.get(row["use_case"])
        problems = [] if r is not None and r.type == "ldt4ssc:UseCase" else [
            f"no use case {row['use_case']} (renamed by its pilot? its themes are not shown)"]
        problems += [f"unknown data theme {t}" for t in row["themes"] if not t.startswith("theme:") or t not in data_themes]
        if not row["themes"]:
            problems.append("no data theme")
        out += [f"kb/use-case-themes.csv line {n} ({row['use_case']}): {x}" for x in problems]
    # Use cases without a row: a new or renamed use case has no data theme yet.
    themed = {row["use_case"] for row in kblib.use_case_themes()}
    out += [f"kb/use-case-themes.csv: no row for {r.id} ({r.title}), so it has no data theme"
            for r in kb.records if r.type == "ldt4ssc:UseCase" and r.id not in themed]
    # kb/pilot-uses.csv: known pilots and resources, a source for each row.
    for n, row in enumerate(kblib.pilot_uses(), start=2):
        r = kb.by_id.get(row["pilot"])
        problems = [] if r is not None and r.type == "ldt4ssc:Pilot" else [f"no pilot {row['pilot']}"]
        if row["resource"] not in kb.by_id:
            problems.append(f"no record {row['resource']}")
        if not (row.get("source") or "").strip():
            problems.append("no source")
        out += [f"kb/pilot-uses.csv line {n} ({row['pilot']}, {row['resource']}): {x}" for x in problems]
    return out


def cmd_check(args) -> int:
    kb = kblib.KnowledgeBase()
    links, shacl, _ = check(kb)
    curated, _ = print_findings(links, shacl, args.all)
    problems = curated_file_problems(kb)
    for x in problems:
        say(x)
    curated += len(problems)
    say("\nOK" if not curated else f"\n{curated} problems in curated records.")
    return 1 if curated else 0


# ---------------------------------------------------------------------------
# Manual checks
# ---------------------------------------------------------------------------

def owner(kb, r) -> str:
    """Who fixes a record: the pilot for harvested ones, the editors otherwise."""
    if r is not None and r.harvested:
        p = kb.pilot_of(r)
        return f"pilot {p}" if p else "pilots (harvested)"
    return "KB editors"


def report_rows(rows: list[dict], columns: list[str], args, title: str) -> None:
    """Print, and optionally write a CSV file and a Markdown job summary grouped by owner and record."""
    say(f"{title}: {len(rows)}")
    for row in rows:
        say("  " + " | ".join(str(row.get(c, "")) for c in columns))
    if getattr(args, "csv", None):
        with open(args.csv, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)
    if getattr(args, "summary", None):
        by_owner = defaultdict(list)
        for row in rows:
            by_owner[row.get("owner", "")].append(row)
        lines = [f"## {title}: {len(rows)}", ""]
        for who, items in sorted(by_owner.items()):
            lines += [f"### {who or 'Other'} ({len(items)})", "", "| " + " | ".join(columns) + " |",
                      "|" + "---|" * len(columns)]
            for row in sorted(items, key=lambda r: str(r.get(columns[0], ""))):
                lines.append("| " + " | ".join(str(row.get(c, "")).replace("|", "\\|") for c in columns) + " |")
            lines.append("")
        with open(args.summary, "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")


def cmd_check_links(args) -> int:
    internal = args.internal or not args.external
    kb = kblib.KnowledgeBase()
    status = 0
    if internal:
        rows = [{"record": l["id"], "file": l["file"], "owner": owner(kb, kb.by_id.get(l["id"])),
                 "link": l["value"], "problem": l["message"]} for l in kblib.check_links(kb)]
        report_rows(rows, ["record", "file", "link", "problem", "owner"], args, "Broken internal links")
        linker = kblib.Linker(kb)
        say(f"\nNames left unlinked because several records share them: {len(linker.ambiguous)}")
        for name, ids in sorted(linker.ambiguous.items(), key=lambda kv: kv[0].lower()):
            say(f"  {name}: {', '.join(ids)}")
        say("\nLinks between Hub pages and to anchors are checked by `mkdocs build --strict` (validation: settings).")
        status = 1 if rows else 0
    if args.external:
        status = max(status, external_links(kb, args))
    return status


def external_urls(kb) -> dict[str, list[tuple[str, str]]]:
    """Every external link: url → [(record or page, where)]."""
    urls = defaultdict(list)

    def add(url, r, where):
        if re.match(r"^https?://", url) and "knowledgehub.ldt4ssc.eu" not in url:
            urls[url.rstrip(").,;")].append((r.id, where))

    for r in kb.records + kb.pages + kb.updates:
        for key in ("dcat:landingPage", "doap:repository", "foaf:homepage", "dcterms:source"):
            for v in r.values(key):
                add(str(v), r, key)
        for m in re.finditer(r"https?://[^\s<>)\]\"']+", r.text):
            add(m.group(0), r, "text")
    for d in kb.documents:
        for m in re.finditer(r"https?://[^\s<>)\]\"']+", d.text):
            add(m.group(0), d, "page")
    return urls


def external_links(kb, args) -> int:
    import concurrent.futures
    import ssl
    import urllib.error
    import urllib.request

    urls = external_urls(kb)
    ctx = ssl.create_default_context()

    def probe(url):
        for method in ("HEAD", "GET"):
            req = urllib.request.Request(url, method=method, headers={"User-Agent": "ldt4ssc-link-check/1.0"})
            try:
                with urllib.request.urlopen(req, timeout=20, context=ctx) as resp:
                    return "ok", str(resp.status)
            except urllib.error.HTTPError as e:
                if method == "HEAD" and e.code in (403, 405, 501):
                    continue
                if e.code in (401, 403, 429):
                    return "could not verify", str(e.code)
                return "broken", str(e.code)
            except (TimeoutError, urllib.error.URLError) as e:
                reason = getattr(e, "reason", e)
                if isinstance(reason, TimeoutError) or "timed out" in str(reason):
                    return "could not verify", "timeout"
                return "broken", str(reason)[:80]
            except Exception as e:
                return "broken", str(e)[:80]
        return "could not verify", "HEAD and GET refused"

    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
        results = dict(zip(urls, pool.map(probe, urls)))
    rows = []
    for url, (state, detail) in results.items():
        if state == "ok":
            continue
        for rid, where in urls[url]:
            rows.append({"state": state, "record": rid, "where": where, "url": url, "status": detail,
                         "owner": owner(kb, kb.by_id.get(rid))})
    report_rows([r for r in rows if r["state"] == "broken"], ["record", "where", "url", "status", "owner"], args,
                "Broken external links")
    report_rows([r for r in rows if r["state"] != "broken"], ["record", "where", "url", "status", "owner"],
                argparse.Namespace(csv=None, summary=getattr(args, "summary", None)), "Could not verify")
    say(f"\nChecked {len(urls)} addresses.")
    return 0


def cmd_check_duplicates(args) -> int:
    import difflib
    kb = kblib.KnowledgeBase()
    resources = [r for r in kb.records if r.type == "adms:Asset"]
    rows = []
    by_link = defaultdict(list)
    for r in resources:
        if r.fields.get("dcat:landingPage"):
            by_link[str(r.fields["dcat:landingPage"]).rstrip("/").lower()].append(r)
    for link, rs in by_link.items():
        if len(rs) > 1:
            for r in rs:
                rows.append({"check": "same main link", "record": r.id, "detail": link,
                             "with": ", ".join(x.id for x in rs if x is not r), "owner": owner(kb, r)})
    titles = [(kblib.norm_name(r.title), r) for r in resources]
    for i, (a, ra) in enumerate(titles):
        for b, rb in titles[i + 1:]:
            if a == b or (min(len(a), len(b)) > 8 and difflib.SequenceMatcher(None, a, b).ratio() > 0.92):
                rows.append({"check": "near-identical titles", "record": ra.id, "detail": f"{ra.title} / {rb.title}",
                             "with": rb.id, "owner": owner(kb, ra)})
    orgs = [r for r in kb.records if r.type == "foaf:Organization"]
    names = defaultdict(list)
    for o in orgs:
        for n in [o.title] + [str(x) for x in o.values("skos:altLabel")]:
            names[kblib.norm_name(n)].append(o)
    for n, os_ in names.items():
        ids = sorted({o.id for o in os_})
        if len(ids) > 1:
            rows.append({"check": "organisations sharing a name", "record": ids[0], "detail": n,
                         "with": ", ".join(ids[1:]), "owner": owner(kb, kb.by_id[ids[0]])})
    used = {v for r in kb.records for k in ("dcterms:publisher", "dcterms:contributor") for v in r.values(k)}
    for o in orgs:
        if o.id not in used:
            rows.append({"check": "organisation without resources or pilots", "record": o.id, "detail": o.title,
                         "with": "", "owner": owner(kb, o)})
    mentioned = {t for ts in kblib.compute_mentions(kb).values() for t in ts}
    mentioned |= {v for r in kb.records for v in r.values("rdfs:seeAlso")}
    for t in kb.records:
        if t.type == "ldt4ssc:GlossaryTerm" and t.id not in mentioned:
            rows.append({"check": "glossary term never mentioned", "record": t.id, "detail": t.title, "with": "",
                         "owner": owner(kb, t)})
    report_rows(rows, ["check", "record", "detail", "with", "owner"], args, "Possible duplicates and orphans")
    return 0


def cmd_check_stale(args) -> int:
    import os
    import urllib.parse
    import urllib.request
    kb = kblib.KnowledgeBase()
    token = os.environ.get("GITHUB_TOKEN", "")
    cutoff = (dt.date.today() - dt.timedelta(days=730)).isoformat()
    rows, checked = [], 0
    for r in kb.records:
        repo = str(r.fields.get("doap:repository", ""))
        m = re.match(r"^https://(github\.com|gitlab\.com)/([^/]+/[^/#?]+?)(?:\.git)?/?$", repo)
        if r.type != "adms:Asset" or not m:
            continue
        host, path = m.groups()
        try:
            if host == "github.com":
                req = urllib.request.Request(f"https://api.github.com/repos/{path}",
                                             headers={"User-Agent": "ldt4ssc-stale-check/1.0"})
                if token:
                    req.add_header("Authorization", f"Bearer {token}")
                data = json.loads(urllib.request.urlopen(req, timeout=20).read())
                last = (data.get("pushed_at") or "")[:10]
                archived = data.get("archived")
            else:
                proj = urllib.parse.quote(path, safe="")
                req = urllib.request.Request(f"https://gitlab.com/api/v4/projects/{proj}",
                                             headers={"User-Agent": "ldt4ssc-stale-check/1.0"})
                data = json.loads(urllib.request.urlopen(req, timeout=20).read())
                last = (data.get("last_activity_at") or "")[:10]
                archived = data.get("archived")
            checked += 1
        except Exception as exc:
            rows.append({"record": r.id, "repository": repo, "last commit": "", "problem": f"could not check: {exc}"[:120],
                         "owner": owner(kb, r)})
            continue
        if last and last < cutoff or archived:
            rows.append({"record": r.id, "repository": repo, "last commit": last,
                         "problem": "archived" if archived else "no commit for 24 months", "owner": owner(kb, r)})
    report_rows(rows, ["record", "repository", "last commit", "problem", "owner"], args, "Stale resources")
    say(f"Checked {checked} repositories.")
    return 0


# ---------------------------------------------------------------------------
# Navigation
# ---------------------------------------------------------------------------

def links_in(kb, rid) -> list[tuple[str, str]]:
    out = []
    for r in kb.records + kb.pages + kb.updates:
        for key, value in r.fields.items():
            if key in ("id", "type"):
                continue
            for path, cid in kblib.field_ids(value, key):
                if cid == rid:
                    out.append((r.id, path))
    return out


def built_mentions(rid: str) -> list[str]:
    ttl = OUT / "kb.ttl"
    if not ttl.exists():
        return []
    from rdflib import Graph, URIRef
    from rdflib.namespace import DCTERMS
    g = Graph().parse(ttl)
    return sorted(compact(str(s)) for s in g.subjects(DCTERMS.references, URIRef(expand(rid))))


def cmd_show(args) -> int:
    kb = kblib.KnowledgeBase()
    r = kb.by_id.get(args.id)
    if r is None:
        if args.id in kb.vocab_ids:
            say(f"{args.id} is a list value: {kb.label(args.id)} (kb/model/vocab/)")
            ins = links_in(kb, args.id)
            say(f"\nLinks in ({len(ins)}):")
            for src, path in ins:
                say(f"  {src} ({kb.label(src)}) via {path}")
            return 0
        say(f"No record {args.id}. Try: kb.py search <text>")
        return 1
    say(f"{r.id}  {CLASS_LABELS.get(r.type, r.type)}  {r.title}\nFile: {r.rel}")
    if kblib.page_path(r.id):
        say(f"Page: {HUB}/{kblib.page_path(r.id)}")
    say("\nFields:")
    for key, value in r.fields.items():
        if key not in ("id", "type"):
            say(f"  {key}: {json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value}")
    if r.text.strip():
        say("\nText:\n" + "\n".join("  " + l for l in r.text.strip().splitlines()))
    say("\nLinks out:")
    for key, value in r.fields.items():
        if key in ("id", "type", "hub"):
            continue
        for path, cid in kblib.field_ids(value, key):
            say(f"  {path} → {cid} ({kb.label(cid)})")
    ins = links_in(kb, r.id)
    say(f"\nLinks in ({len(ins)}):")
    for src, path in ins:
        say(f"  {src} ({kb.label(src)}) via {path}")
    mentioned = built_mentions(r.id)
    if mentioned:
        say(f"\nMentioned in ({len(mentioned)}, from the last build):")
        for m in mentioned:
            say(f"  {m}")
    return 0


def cmd_search(args) -> int:
    kb = kblib.KnowledgeBase()
    q = args.text.lower()
    hits = []
    for r in kb.records + kb.pages + kb.updates:
        names = [r.title] + [str(x) for x in r.values("skos:altLabel")]
        where = ("title" if any(q in n.lower() for n in names) else
                 "description" if q in str(r.fields.get("dcterms:description", "")).lower()
                 or q in str(r.fields.get("skos:definition", "")).lower() else
                 "text" if q in r.text.lower() else None)
        if where:
            hits.append((["title", "description", "text"].index(where), r, where))
    for _, r, where in sorted(hits, key=lambda h: (h[0], h[1].id)):
        say(f"{r.id}  {r.title}  [{where}]  {r.rel}")
    say(f"{len(hits)} found.")
    return 0


def cmd_used_by(args) -> int:
    kb = kblib.KnowledgeBase()
    users = defaultdict(list)
    for r in kb.records:
        if args.id in r.values("dcterms:requires"):
            users[CLASS_LABELS.get(r.type, r.type)].append(r)
    if not users:
        say(f"Nothing uses {args.id}.")
    for cls, rs in sorted(users.items()):
        say(f"{cls} ({len(rs)}):")
        for r in rs:
            say(f"  {r.id}  {r.title}")
    return 0


def stored_query(path: Path, n: int) -> str:
    text = path.read_text(encoding="utf-8")
    header = [l for l in text.split("\n# 1.", 1)[0].splitlines() if l.startswith("PREFIX")]
    blocks = re.split(r"^# (\d+)\. .*$", text, flags=re.M)
    for i in range(1, len(blocks), 2):
        if int(blocks[i]) == n:
            body = "\n".join(l[2:] if l.startswith("# ") else l for l in blocks[i + 1].splitlines())
            return "\n".join(header) + "\n" + body
    raise SystemExit(f"No query {n} in {path}")


def cmd_query(args) -> int:
    from rdflib import Graph
    source = args.query
    p = Path(source)
    if p.exists():
        q = stored_query(p, args.name) if args.name else p.read_text(encoding="utf-8")
    else:
        q = source
    kb = kblib.KnowledgeBase()
    if (OUT / "kb.ttl").exists():
        g = Graph().parse(OUT / "kb.ttl")
        note = "the last build (docs/kb/kb.ttl)"
    else:
        g = kblib.records_graph(kb)
        note = "the records (no build yet: derived links missing)"
    g += kb.vocab
    res = g.query(q)
    vars_ = [str(v) for v in res.vars or []]
    say(f"Over {note} and the lists.\n" + " | ".join(vars_))
    n = 0
    for row in res:
        say(" | ".join(compact(str(x)) if x is not None else "" for x in row))
        n += 1
    say(f"{n} rows.")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="kb.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="read, check, validate, derive and write the graph")
    b.add_argument("--all", action="store_true", help="list every warning")
    c = sub.add_parser("check", help="links and validation only")
    c.add_argument("--all", action="store_true", help="the full report, warnings included")
    for name in ("check-links", "check-duplicates", "check-stale"):
        s = sub.add_parser(name)
        s.add_argument("--csv", help="also write the findings to this CSV file")
        s.add_argument("--summary", help="append a Markdown summary to this file (e.g. $GITHUB_STEP_SUMMARY)")
        if name == "check-links":
            s.add_argument("--internal", action="store_true")
            s.add_argument("--external", action="store_true")
    s = sub.add_parser("show")
    s.add_argument("id")
    s = sub.add_parser("search")
    s.add_argument("text")
    s = sub.add_parser("used-by")
    s.add_argument("id")
    s = sub.add_parser("query")
    s.add_argument("query", help="a SPARQL query, or a file of queries")
    s.add_argument("--name", type=int, help="the number of a query in the file (kb/model/queries.rq)")
    args = ap.parse_args(argv)
    if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)
    return {"build": cmd_build, "check": cmd_check, "check-links": cmd_check_links,
            "check-duplicates": cmd_check_duplicates, "check-stale": cmd_check_stale, "show": cmd_show,
            "search": cmd_search, "used-by": cmd_used_by, "query": cmd_query}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
