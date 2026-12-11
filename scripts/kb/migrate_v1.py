"""Migrate the curated Knowledge Base v1 data into v2 records (run once).

Reads kb/_import/ and writes:
- kb/resource/<slug>.md, kb/agent/<slug>.md, kb/glossary/<slug>.md,
  kb/open-call/<slug>.md, kb/demonstrator/<slug>.md and kb/REMOVED.csv;
- the record front matter of the Hub pages that present resources (docs/);
- kb/_import/migration-log.json: what the migration report needs.

Re-runnable: each run deletes and rewrites what the previous run wrote. It writes
nothing about pilots: the aggregator harvests them.

    pip install openpyxl          # only this script needs it
    python scripts/kb/migrate_v1.py
"""

from __future__ import annotations

import csv
import io
import json
import re
import sys
import urllib.request
from pathlib import Path

import openpyxl

sys.path.insert(0, str(Path(__file__).parent))
import kblib  # noqa: E402
from kblib import DOCS, KB, ROOT, dump_front_matter, norm_name, read_md, split_front_matter, write_record  # noqa: E402

IMPORT = KB / "_import"
LOG: dict[str, list] = {
    "removed": [], "no_main_link": [], "unmatched_publishers": [], "layer_building_block": [],
    "dropped_ids": [], "written_description": [], "origin_unmatched": [], "origin_skipped": [],
    "origin_fetch": [], "demonstrator": [], "unmatched_labels": [], "counts": [],
}

# The one description the brief asks us to write: neutral, from the title and the main link.
WRITTEN_DESCRIPTIONS = {
    "res:ai-act-single-information-platform": (
        "The European Commission's online platform on the AI Act, with its service desk and tools "
        "to help organisations understand and apply the regulation."
    ),
}

LINK_WORDS = {
    "foaf:page": "Documentation",
    "dcat:accessURL": "Specification",
    "dcat:downloadURL": "Download",
    "dcat:accessService": "Online service",
    "doap:repository": "Source code",
}
MAIN_LINK_ORDER = ["dcat:accessURL", "foaf:page", "dcat:accessService", "doap:repository"]
LIBRARY_CSV_RE = re.compile(r'GOOGLE_SHEETS_CSV_URL\s*=\s*"([^"]+)"')


# ---------------------------------------------------------------------------
# Reading the sources
# ---------------------------------------------------------------------------

def sheet_rows(path: Path, sheet: str, skip: int) -> list[tuple]:
    ws = openpyxl.load_workbook(path, read_only=True, data_only=True)[sheet]
    return [r for r in list(ws.iter_rows(values_only=True))[skip:] if any(c not in (None, "") for c in r)]


def cell(v) -> str:
    return "" if v is None else str(v).strip()


def read_csv(name: str) -> list[dict]:
    with open(IMPORT / name, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def match_labels(text: str, labels: dict[str, list[str]]) -> tuple[list[str], list[str]]:
    """Match known labels in a cell that separates them with commas, without splitting labels that
    contain commas themselves. Returns (ids in order, pieces that matched no label)."""
    found, unmatched = [], []
    keys = sorted(labels, key=len, reverse=True)
    s = text.strip()
    while s:
        low = s.lower()
        hit = next((k for k in keys if low.startswith(k) and (len(s) == len(k) or s[len(k)] in ",;")), None)
        if hit:
            for i in labels[hit]:
                if i not in found:
                    found.append(i)
            s = s[len(hit):]
        else:
            piece, _, s = s.partition(",")
            if piece.strip():
                unmatched.append(piece.strip())
        s = s.lstrip(" ,;")
    return found, unmatched


def label_map(rows: list[tuple], id_col: int = 0, label_col: int = 1) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for r in rows:
        if cell(r[id_col]) and cell(r[label_col]):
            out.setdefault(cell(r[label_col]).lower(), []).append(cell(r[id_col]))
    return out


# ---------------------------------------------------------------------------
# Organisations
# ---------------------------------------------------------------------------

def migrate_organisations() -> tuple[dict[str, list[str]], set[str]]:
    """Write kb/agent/. Returns (label → organisation ids, for publishers; all ids)."""
    model = IMPORT / "KB_model_v1.xlsx"
    rows = sheet_rows(model, "Organisations", 1)
    labels: dict[str, list[str]] = {}
    ids = set()
    for r in rows:
        oid, name, homepage, alt = cell(r[0]), cell(r[2]), cell(r[4]), cell(r[6])
        alts = [a.strip() for a in alt.split(";") if a.strip()] if alt else []
        fields = {"id": oid, "type": "foaf:Organization", "foaf:name": name}
        if homepage:
            fields["foaf:homepage"] = homepage
        if alts:
            fields["skos:altLabel"] = alts
        write_record(KB / "agent" / f"{oid.split(':', 1)[1]}.md", fields)
        ids.add(oid)
        for label in [name] + alts:
            labels.setdefault(label.lower(), [])
            if oid not in labels[label.lower()]:
                labels[label.lower()].append(oid)
    for row in read_csv("new_organisations.csv"):
        fields = {"id": row["id"], "type": "foaf:Organization", "foaf:name": row["foaf:name"]}
        if row.get("foaf:homepage"):
            fields["foaf:homepage"] = row["foaf:homepage"]
        write_record(KB / "agent" / f"{row['id'].split(':', 1)[1]}.md", fields)
        ids.add(row["id"])
        labels.setdefault(row["foaf:name"].lower(), []).append(row["id"])
    LOG["counts"].append(["organisations", len(ids)])
    return labels, ids


# ---------------------------------------------------------------------------
# Resources
# ---------------------------------------------------------------------------

COLS = {  # v1 column (row 1 label, without the asterisk) → index, read from the header
    "Id": None, "Title": None, "Description": None, "Resource type": None, "Publisher": None,
    "Main link": None, "User profile": None, "LDT layer": None, "Work strand": None, "MIM": None,
    "Building block": None, "Version": None, "Implements": None, "Depends on": None, "Part of": None,
    "Related to": None, "Note for pilots": None,
}


def read_resource_file(path: Path) -> tuple[list[dict], dict[str, list[tuple]]]:
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    rows = list(wb["Resources"].iter_rows(values_only=True))
    header = [cell(h).rstrip(" *") for h in rows[0]]
    idx = {name: header.index(name) for name in COLS}
    records = []
    for r in rows[2:]:
        if not any(c not in (None, "") for c in r):
            continue
        records.append({name: cell(r[i]) for name, i in idx.items()})
    links: dict[str, list[tuple]] = {}
    for r in list(wb["Links"].iter_rows(values_only=True))[2:]:
        if cell(r[0]) and cell(r[3]):
            links.setdefault(cell(r[0]), []).append((cell(r[1]), cell(r[2]), cell(r[3])))
    return records, links


def ids_in(text: str) -> list[str]:
    return re.findall(r"res:[a-z0-9-]+", text or "")


def link_line(prop: str, title: str, url: str) -> str:
    word = LINK_WORDS.get(prop, "Link")
    return f"- {word} ({title}): <{url}>" if title else f"- {word}: <{url}>"


def migrate_resources(org_labels: dict[str, list[str]], org_ids: set[str]) -> dict[str, dict]:
    model = IMPORT / "KB_model_v1.xlsx"
    ws_labels = label_map(sheet_rows(model, "Work strand", 1))
    mim_labels = label_map(sheet_rows(model, "MIM", 1))
    bb_labels = label_map(sheet_rows(model, "Building block", 1))
    bb_labels.setdefault("intermediaries and operators", ["bb:intermediaries-and-operators"])
    type_map = {r["v1 label"].lower(): [r["EIRA 7.0.0 address"]] for r in read_csv("resource_type_map.csv")}
    overrides = {r["id"]: r["dcterms:type"] for r in read_csv("resource_type_overrides.csv")}
    layer_bb = {r["v1 LDT layer"].lower(): [r["building block"]] for r in read_csv("layer_to_building_block.csv")}
    aud_labels = {"technical": ["aud:technical"], "non-technical": ["aud:non-technical"]}

    tech_wb = openpyxl.load_workbook(IMPORT / "technical_resources_v1.xlsx", read_only=True, data_only=True)
    removed = {cell(r[0]) for r in list(tech_wb["Consolidation log"].iter_rows(values_only=True))[1:]
               if cell(r[5]) == "Removed"}

    merged: dict[str, dict] = {}
    for fname in ("technical_resources_v1.xlsx", "non_technical_resources_v1.xlsx"):
        rows, links = read_resource_file(IMPORT / fname)
        for row in rows:
            rid = row["Id"]
            row["_links"] = links.get(rid, [])
            row["_file"] = fname
            if rid in merged:            # same id in both files: one record
                first = merged[rid]
                first.setdefault("_others", []).append(row)
            else:
                merged[rid] = row

    resources: dict[str, dict] = {}
    for rid, row in merged.items():
        rows = [row] + row.get("_others", [])
        if rid in removed:
            LOG["removed"].append({"id": rid, "title": row["Title"]})
            continue

        links = [l for r in rows for l in r["_links"]]
        main = row["Main link"] or next((r["Main link"] for r in rows if r["Main link"]), "")
        if not main:
            for prop in MAIN_LINK_ORDER:
                hit = next((l for l in links if l[0] == prop), None)
                if hit:
                    main = hit[2]
                    links.remove(hit)
                    break
        if not main:
            LOG["no_main_link"].append({"id": rid, "title": row["Title"]})
            continue

        def union(col, labels):
            out = []
            for r in rows:
                found, bad = match_labels(r[col], labels)
                out += [f for f in found if f not in out]
                for b in bad:
                    LOG["unmatched_labels"].append({"id": rid, "column": col, "value": b})
            return out

        title = re.sub(r"^\(New\)\s*", "", row["Title"])
        description = "\n\n".join(dict.fromkeys(r["Description"] for r in rows if r["Description"]))
        type_cell = row["Resource type"] or next((r["Resource type"] for r in rows if r["Resource type"]), "")
        types, bad = match_labels(type_cell, type_map) if type_cell else ([], [])
        rtype = types[0] if types else overrides.get(rid, "")
        if bad:
            LOG["unmatched_labels"] += [{"id": rid, "column": "Resource type", "value": b} for b in bad]

        publishers = []
        for r in rows:
            found, bad = match_labels(r["Publisher"], org_labels)
            publishers += [p for p in found if p not in publishers]
            for b in bad:
                LOG["unmatched_publishers"].append({"id": rid, "publisher": b})

        themes = union("Work strand", ws_labels) + union("MIM", mim_labels)
        bbs = union("Building block", bb_labels)
        if not bbs:
            bbs = union("LDT layer", layer_bb)
            if bbs:
                LOG["layer_building_block"].append({"id": rid, "layer": row["LDT layer"], "building_block": bbs})
        order = {"ws": 0, "bb": 1, "comp": 2, "mim": 3}
        themes = sorted(dict.fromkeys(themes + bbs), key=lambda t: (order.get(t.split(":")[0], 9), t))

        repo_links = [l for l in links if l[0] == "doap:repository"]
        other_links = [l for l in links if l[0] != "doap:repository"] + repo_links[1:]
        text_parts = [r["Note for pilots"] for r in rows if r["Note for pilots"]]
        if other_links:
            text_parts.append("\n".join(link_line(*l) for l in other_links))
        version = row["Version"]
        if version and version.lower() not in {"n/a", "na", "-", "none"}:
            text_parts.append(f"Reference version: {version.rstrip('.')}.")
        related = [i for r in rows for i in ids_in(r["Related to"])]

        resources[rid] = {
            "fields": {
                "id": rid,
                "type": "adms:Asset",
                "dcterms:title": title,
                "dcterms:description": description,
                "dcterms:type": "eira:" + rtype.rsplit("/", 1)[-1] if rtype else "",
                "dcterms:publisher": publishers,
                "dcat:landingPage": main,
                "dcterms:audience": union("User profile", aud_labels),
                "dcat:theme": themes,
                "dcterms:conformsTo": list(dict.fromkeys(i for r in rows for i in ids_in(r["Implements"]))),
                "dcterms:requires": list(dict.fromkeys(i for r in rows for i in ids_in(r["Depends on"]))),
                "dcterms:isPartOf": next(iter(i for r in rows for i in ids_in(r["Part of"])), ""),
                "doap:repository": repo_links[0][2] if repo_links else "",
            },
            "text": text_parts,
            "related": list(dict.fromkeys(related)),
        }

    apply_new_resources(resources)

    for rid, desc in WRITTEN_DESCRIPTIONS.items():
        if rid in resources and not resources[rid]["fields"]["dcterms:description"]:
            resources[rid]["fields"]["dcterms:description"] = desc
            LOG["written_description"].append({"id": rid, "title": resources[rid]["fields"]["dcterms:title"],
                                                "description": desc})
    return resources


def parse_other_links(text: str) -> list[str]:
    """'Download <url> | Online service (Title) <url>' → text lines."""
    lines = []
    for part in text.split("|"):
        m = re.match(r"\s*(.+?)\s*<(\S+)>\s*$", part)
        if m:
            lines.append(f"- {m.group(1)}: <{m.group(2)}>")
    return lines


def apply_new_resources(resources: dict[str, dict]) -> None:
    def ids(v):
        return v.split() if v else []

    added = updated = 0
    for row in read_csv("new_resources.csv"):
        rid = row["id"]
        lines = parse_other_links(row.get("other links (label <url>), for the text", ""))
        themes = ids(row.get("work strands (dcat:theme)")) + ids(row.get("building blocks (dcat:theme)"))
        if row["action"] == "add":
            added += 1
            resources[rid] = {
                "fields": {
                    "id": rid,
                    "type": "adms:Asset",
                    "dcterms:title": row["dcterms:title"],
                    "dcterms:description": row["dcterms:description"],
                    "dcterms:type": "eira:" + row["dcterms:type"].rsplit("/", 1)[-1] if row["dcterms:type"] else "",
                    "dcterms:publisher": ids(row["dcterms:publisher"]),
                    "dcat:landingPage": row["dcat:landingPage"],
                    "dcterms:audience": ids(row["dcterms:audience"]),
                    "dcat:theme": themes,
                    "dcterms:isPartOf": row["dcterms:isPartOf"],
                    "dcterms:subject": ids(row["dcterms:subject (tests: the standards checked)"]),
                    "dcterms:conformsTo": ids(row["dcterms:conformsTo"]),
                    "dcterms:requires": ids(row["dcterms:requires"]),
                    "doap:repository": row["doap:repository"],
                },
                "text": ["\n".join(lines)] if lines else [],
                "related": [],
            }
        elif row["action"] == "update":
            if rid not in resources:
                LOG["dropped_ids"].append({"id": rid, "field": "new_resources.csv update", "value": "no such record"})
                continue
            updated += 1
            f = resources[rid]["fields"]
            for key in ("dcterms:title", "dcterms:description", "dcat:landingPage", "doap:repository"):
                if row.get(key):
                    f[key] = row[key]
            if row.get("dcterms:publisher"):
                f["dcterms:publisher"] = ids(row["dcterms:publisher"])
            for key, col in (("dcat:theme", None), ("dcterms:subject", "dcterms:subject (tests: the standards checked)"),
                             ("dcterms:conformsTo", "dcterms:conformsTo"), ("dcterms:requires", "dcterms:requires")):
                new = themes if col is None else ids(row.get(col))
                if new:
                    f[key] = list(dict.fromkeys((f.get(key) or []) + new))
            if lines:
                text = resources[rid]["text"]
                present = "\n".join(text)
                new_lines = [l for l in lines if l.rsplit("<", 1)[-1] not in present]
                link_block = next((i for i, part in enumerate(text) if part.startswith("- ")), None)
                if new_lines and link_block is not None:
                    text[link_block] += "\n" + "\n".join(new_lines)
                elif new_lines:
                    note = 1 if text and not text[0].startswith("- ") else 0
                    text.insert(note, "\n".join(new_lines))
    LOG["counts"].append(["resources added from new_resources.csv", added])
    LOG["counts"].append(["resources updated from new_resources.csv", updated])


def write_resources(resources: dict[str, dict], org_ids: set[str]) -> None:
    known = set(resources)
    for rid, res in sorted(resources.items()):
        f = res["fields"]
        # Ids in fields must resolve: keep those that do, list the others.
        for key in ("dcterms:conformsTo", "dcterms:requires", "dcterms:subject"):
            keep = []
            for v in f.get(key) or []:
                (keep.append(v) if v in known else LOG["dropped_ids"].append({"id": rid, "field": key, "value": v}))
            f[key] = keep
        if f.get("dcterms:isPartOf") and f["dcterms:isPartOf"] not in known:
            LOG["dropped_ids"].append({"id": rid, "field": "dcterms:isPartOf", "value": f["dcterms:isPartOf"]})
            f["dcterms:isPartOf"] = ""
        pubs = []
        for p in f.get("dcterms:publisher") or []:
            (pubs.append(p) if p in org_ids else LOG["dropped_ids"].append({"id": rid, "field": "dcterms:publisher", "value": p}))
        f["dcterms:publisher"] = pubs

        text = list(res["text"])
        see_also = []
        for other in res["related"]:
            if other in known and other != rid:
                slug = other.split(":", 1)[1]
                see_also.append(f"[{resources[other]['fields']['dcterms:title']}]({slug}.md)")
            elif other != rid:
                LOG["dropped_ids"].append({"id": rid, "field": "Related to", "value": other})
        if see_also:
            text.append("See also: " + ", ".join(see_also) + ".")
        write_record(KB / "resource" / f"{rid.split(':', 1)[1]}.md", f, "\n\n".join(text))
    LOG["counts"].append(["resources", len(resources)])
    LOG["counts"].append(["resources that are tests (new)",
                          sum(1 for r in resources.values() if r["fields"].get("dcterms:subject"))])


def write_removed() -> None:
    lines = ["id,date,reason,replaced_by"]
    for r in LOG["removed"]:
        lines.append(f"{r['id']},2026-11-30,Removed in the D3.9 consolidation,")
    for r in LOG["no_main_link"]:
        lines.append(f"{r['id']},2026-12-07,No main link: not migrated,")
    (KB / "REMOVED.csv").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


# ---------------------------------------------------------------------------
# Glossary, open calls, demonstrator
# ---------------------------------------------------------------------------

def migrate_glossary(resource_ids: set[str]) -> None:
    n = 0
    for row in read_csv("glossary.csv"):
        fields = {"id": row["id"], "type": "ldt4ssc:GlossaryTerm", "skos:prefLabel": row["skos:prefLabel (term)"]}
        alt = row.get("skos:altLabel (abbreviation)", "").strip()
        if alt:
            fields["skos:altLabel"] = [a.strip() for a in re.split(r"[;|]", alt) if a.strip()]
        if row.get("skos:definition", "").strip():
            fields["skos:definition"] = row["skos:definition"].strip()
        see = [s for s in row.get("rdfs:seeAlso", "").split() if s]
        keep = [s for s in see if not s.startswith("res:") or s in resource_ids]
        for s in set(see) - set(keep):
            LOG["dropped_ids"].append({"id": row["id"], "field": "rdfs:seeAlso", "value": s})
        if keep:
            fields["rdfs:seeAlso"] = keep
        write_record(KB / "glossary" / f"{row['id'].split(':', 1)[1]}.md", fields)
        n += 1
    LOG["counts"].append(["glossary terms", n])


def migrate_open_calls() -> None:
    for n in (1, 2):
        write_record(KB / "open-call" / f"open-call-{n}.md",
                     {"id": f"call:open-call-{n}", "type": "ldt4ssc:OpenCall",
                      "dcterms:title": f"LDT4SSC open call {n}"})
    LOG["counts"].append(["open calls", 2])


def migrate_demonstrator(resource_ids: set[str]) -> None:
    fm, _ = read_md(KB / "model" / "examples" / "demonstrator.md")
    # docs/demo/how-it-works.md: the in-browser demo uses NGSI-LD (Stellio's API shape), OpenStreetMap
    # footprints and Open-Meteo forecasts; the real stack adds Stellio, TimescaleDB, PostGIS and Grafana.
    wanted = ["res:ngsi-ld", "res:stellio", "res:openstreetmap", "res:open-meteo",
              "res:timescaledb", "res:postgis", "res:grafana", "res:echarts"]
    requires = [r for r in wanted if r in resource_ids]
    LOG["demonstrator"] = {"kept": requires, "not records": [r for r in wanted if r not in resource_ids]}
    fm["dcterms:requires"] = requires
    write_record(KB / "demonstrator" / "solar-ldt.md", fm)
    LOG["counts"].append(["demonstrators", 1])


# ---------------------------------------------------------------------------
# Hub pages
# ---------------------------------------------------------------------------

PAGE_KEYS = ("id", "type", "dcterms:title", "dcterms:description", "dcterms:audience", "dcat:resource")


def first_sentence(body: str) -> str:
    for line in body.splitlines():
        s = line.strip()
        if not s or line.startswith((" ", "\t")) or s.startswith(("#", "!!!", "???", "-", "*  ", "|", "<", "---", "![", ">")):
            continue
        s = re.sub(r"\*\*(.+?)\*\*", r"\1", s)
        s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
        m = re.match(r"(.+?[.!?])(\s|$)", s)
        return (m.group(1) if m else s).strip()
    return ""


def set_page_record(path: Path, fields: dict) -> None:
    text = path.read_text(encoding="utf-8")
    fm_text, body = split_front_matter(text)
    fm = kblib.load_yaml(fm_text) if fm_text else {}
    fm = {k: v for k, v in (fm or {}).items() if k not in PAGE_KEYS}
    out = dict(fields)
    out.update(fm)                     # keep the keys MkDocs already uses, after ours
    if not fields.get("dcterms:description"):
        out.pop("dcterms:description", None)
    new = "---\n" + dump_front_matter(out) + "---\n\n" + body.lstrip("\n")
    path.write_text(new, encoding="utf-8", newline="\n")


def nav_titles() -> dict[str, str]:
    out = {}
    for m in re.finditer(r"^\s*-\s+([^:\n]+):\s+(\S+\.md)\s*$", (ROOT / "mkdocs.yml").read_text(encoding="utf-8"), re.M):
        out[m.group(2)] = m.group(1).strip()
    return out


def library_rows() -> list[dict] | None:
    js = (DOCS / "js" / "resources_poc.js").read_text(encoding="utf-8")
    url = LIBRARY_CSV_RE.search(js).group(1)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "ldt4ssc-migration/1.0"})
        data = urllib.request.urlopen(req, timeout=30).read().decode("utf-8")
    except Exception as exc:
        LOG["origin_fetch"].append(f"Could not fetch the live library sheet ({url}): {exc}")
        return None
    LOG["origin_fetch"].append(f"Fetched the live library sheet: {url}")
    return list(csv.DictReader(io.StringIO(data)))


def migrate_pages(resources: dict[str, dict]) -> None:
    titles = nav_titles()
    pages = {r["Origin in the live library sheet"]: r for r in read_csv("origin_pages.csv")}
    presents: dict[str, list[str]] = {r["Hub page id"]: [] for r in pages.values() if r["Hub page id"]}

    # A title matches as written, or without its abbreviation in brackets, or by that abbreviation:
    # "European Interoperability Reference Architecture (EIRA)".
    by_title: dict[str, list[str]] = {}
    for rid, res in resources.items():
        title = res["fields"]["dcterms:title"]
        m = re.match(r"^(.*?)\s*\(([^)]+)\)\s*$", title)
        keys = {norm_name(title)} | ({norm_name(m.group(1)), norm_name(m.group(2))} if m else set())
        for key in keys:
            by_title.setdefault(key, []).append(rid)

    rows = library_rows()
    for row in rows or []:
        origin = row.get("Origin", "").strip()
        if not origin:
            continue
        name = row.get("Short name", "").strip()
        page = pages.get(origin)
        if not page or not page["Hub page id"]:
            LOG["origin_skipped"].append({"origin": origin, "title": name,
                                          "why": page["page file"] if page else "no page for this Origin"})
            continue
        hits = by_title.get(norm_name(name)) or by_title.get(norm_name(row.get("Long name", "")))
        if hits and len(hits) == 1:
            if hits[0] not in presents[page["Hub page id"]]:
                presents[page["Hub page id"]].append(hits[0])
        else:
            LOG["origin_unmatched"].append({"origin": origin, "title": name, "long_name": row.get("Long name", "")})

    for origin, page in pages.items():
        if not page["Hub page id"]:
            continue
        path = ROOT / page["page file"]
        rel = path.relative_to(DOCS).as_posix()
        _, body = split_front_matter(path.read_text(encoding="utf-8"))
        set_page_record(path, {
            "id": page["Hub page id"], "type": "ldt4ssc:HubPage",
            "dcterms:title": titles.get(rel, origin),
            "dcterms:description": first_sentence(body),
            "dcat:resource": presents[page["Hub page id"]],
        })
    for rel, pid, aud in (("resources_content/tech_resources.md", "page:technical-resources", "aud:technical"),
                          ("resources_content/non_tech_resources.md", "page:non-technical-resources", "aud:non-technical")):
        path = DOCS / rel
        _, body = split_front_matter(path.read_text(encoding="utf-8"))
        set_page_record(path, {"id": pid, "type": "ldt4ssc:HubPage", "dcterms:title": titles.get(rel, rel),
                               "dcterms:description": first_sentence(body), "dcterms:audience": [aud]})
    LOG["counts"].append(["Hub page records", len(presents) + 2])


# ---------------------------------------------------------------------------

def clean(dirs: list[str]) -> None:
    for d in dirs:
        for p in (KB / d).glob("*.md"):
            p.unlink()


def main() -> None:
    clean(["resource", "agent", "glossary", "open-call", "demonstrator"])
    org_labels, org_ids = migrate_organisations()
    resources = migrate_resources(org_labels, org_ids)
    write_resources(resources, org_ids)
    write_removed()
    migrate_glossary(set(resources))
    migrate_open_calls()
    migrate_demonstrator(set(resources))
    migrate_pages(resources)
    (IMPORT / "migration-log.json").write_text(json.dumps(LOG, indent=2, ensure_ascii=False), encoding="utf-8")
    for k, v in LOG["counts"]:
        print(f"{v:5}  {k}")
    for key in ("removed", "no_main_link", "unmatched_publishers", "layer_building_block", "dropped_ids",
                "unmatched_labels", "origin_unmatched", "origin_skipped"):
        print(f"{len(LOG[key]):5}  {key.replace('_', ' ')}")
    print("\n".join(LOG["origin_fetch"]))


if __name__ == "__main__":
    main()
