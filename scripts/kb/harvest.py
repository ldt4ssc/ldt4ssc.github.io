"""Map a pilot's data (pilot.yaml version 1 or 2, a profile, or the registry row) into Knowledge
Base records under kb/harvested/, and write the harvest report.

Called by scripts/aggregate_pilots.py, which does the fetching. Nothing here touches the network.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from jsonschema import Draft202012Validator
from rdflib import Graph
from rdflib.namespace import SKOS

import kblib
from kblib import HARVESTED, KB, MODEL, ROOT, norm_name, slugify, write_record

PROFILES = KB / "pilot-profiles"
HUB_REPO = os.environ.get("HUB_REPOSITORY", "ldt4ssc/ldt4ssc.github.io")
REPORT_JSON = HARVESTED / "harvest.json"
REPORT_MD = HARVESTED / "REPORT.md"

ASSET_TYPES = {
    "code": "eira:DigitalSolutionApplicationComponent",
    "service": "eira:DigitalSolutionApplicationService",
    "dataset": "eira:DatasetDataObject",
    "data-model": "eira:DataModelDataObject",
    "ml-model": "eira:ArtificialIntelligenceApplicationComponent",
    "document": "eira:Non-bindingInstrumentRequirement",
}
OUTCOMES = {"passed": "earl:passed", "failed": "earl:failed", "cant-tell": "earl:cantTell",
            "inapplicable": "earl:inapplicable"}
PLACE_PREFIXES = ("municipality of ", "city of ")


@dataclass
class Source:
    kind: str                     # repository | profile | registry
    address: str                  # dcterms:source
    commit: str = ""
    data: dict | None = None      # the validated pilot.yaml or profile
    problems: list[str] = field(default_factory=list)


def profile_address(path: Path) -> str:
    return f"https://github.com/{HUB_REPO}/blob/main/{path.relative_to(ROOT).as_posix()}"


_validator = None


def parse_and_validate(text: str) -> tuple[dict | None, list[str]]:
    """Load YAML with dates kept as strings, and validate it against pilot-v2.schema.json."""
    global _validator
    if _validator is None:
        schema = json.loads((MODEL / "pilot-v2.schema.json").read_text(encoding="utf-8"))
        _validator = Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)
    try:
        data = kblib.load_yaml(text)
    except Exception as exc:
        return None, [f"not valid YAML: {exc}"]
    if not isinstance(data, dict):
        return None, ["not a YAML mapping"]
    errors = sorted(_validator.iter_errors(data), key=lambda e: list(map(str, e.path)))
    return data, [f"{'/'.join(map(str, e.path)) or '(root)'}: {e.message}" for e in errors]


# ---------------------------------------------------------------------------
# What the Knowledge Base already holds
# ---------------------------------------------------------------------------

class Index:
    """Curated ids and names the harvest matches against."""

    def __init__(self):
        self.resources: dict[str, str] = {}          # id → title
        for p in sorted((KB / "resource").glob("*.md")):
            fm, _ = kblib.read_md(p)
            self.resources[fm.get("id", "")] = fm.get("dcterms:title", "")
        self.agents: dict[str, list[str]] = {}       # normalised name → organisation ids
        self.agent_files: dict[str, Path] = {}
        for p in sorted((KB / "agent").glob("*.md")):
            fm, _ = kblib.read_md(p)
            oid = fm.get("id", "")
            self.agent_files[oid] = p
            names = [fm.get("foaf:name", "")] + list(fm.get("skos:altLabel") or [])
            for n in names:
                key = norm_name(str(n))
                if key and oid not in self.agents.setdefault(key, []):
                    self.agents[key].append(oid)
        g = Graph().parse(MODEL / "vocab" / "place.ttl")
        self.places = {norm_name(str(label)): kblib.compact(str(s)) for s, label in g.subject_objects(SKOS.prefLabel)}
        self.harvested_agents: dict[str, dict] = {}  # normalised name → {id, name, homepage}

    def place(self, city: str) -> str | None:
        key = norm_name(city)
        if key in self.places:
            return self.places[key]
        for prefix in PLACE_PREFIXES:
            if city.lower().startswith(prefix) and norm_name(city[len(prefix):]) in self.places:
                return self.places[norm_name(city[len(prefix):])]
        return None

    def agent(self, name: str, website: str = "") -> tuple[str, bool]:
        """(organisation id, whether it is new). Matches foaf:name or skos:altLabel, ignoring
        case, accents and punctuation; a name shared by several organisations does not match."""
        key = norm_name(name)
        hits = self.agents.get(key, [])
        if len(hits) == 1:
            return hits[0], False
        if key in self.harvested_agents:
            return self.harvested_agents[key]["id"], True
        slug = slugify(name, 60) or "organisation"
        taken = {i.split(":", 1)[1] for i in self.agent_files} | {
            a["id"].split(":", 1)[1] for a in self.harvested_agents.values()}
        base, n = slug, 2
        while slug in taken:
            slug, n = f"{base}-{n}", n + 1
        self.harvested_agents[key] = {"id": f"agent:{slug}", "name": name.strip(), "homepage": website}
        return f"agent:{slug}", True


# ---------------------------------------------------------------------------
# One pilot
# ---------------------------------------------------------------------------

def _lead(consortium: list[dict]) -> dict | None:
    for pattern in (r"\blead\b", r"coordinat"):
        for member in consortium:
            if re.search(pattern, member.get("role", ""), re.I):
                return member
    return None


def _rel_from_harvested(curie: str, index: Index) -> str:
    """A relative link from a file in kb/harvested/<folder>/ to a record's file."""
    prefix, _, slug = curie.partition(":")
    if prefix == "agent":
        if curie in index.agent_files:
            return f"../../agent/{slug}.md"
        return f"../agent/{slug}.md"
    if prefix == "res":
        if curie in index.resources:
            return f"../../resource/{slug}.md"
        return f"../resource/{slug}.md"
    raise ValueError(curie)


def map_pilot(registry: dict, source: Source, index: Index) -> tuple[list[tuple[Path, dict, str]], dict]:
    """Records for one pilot, and its part of the harvest report.

    registry: the pilot as the registry row gives it (aggregate_pilots.map_csv_row).
    source.data: its validated pilot.yaml or profile, or None for the registry's own columns."""
    short = registry["short_name"]
    pid = f"pilot:{short}"
    data = source.data or {}
    report = {
        "pilot": pid, "name": data.get("name") or registry["name"], "source": source.kind,
        "address": source.address, "commit": source.commit, "validation_errors": list(source.problems),
        "unknown_places": [], "new_organisations": [], "unknown_ids": [], "to_triage": [], "notes": [],
    }
    records: list[tuple[Path, dict, str]] = []

    def known_res(rid: str, where: str) -> bool:
        if rid in index.resources:
            return True
        report["unknown_ids"].append({"id": rid, "where": where})
        return False

    name = data.get("name") or registry["name"]
    description = data.get("description") or registry.get("description", "")
    locations = data.get("locations") or registry.get("locations", [])
    consortium = data.get("consortium") or registry.get("consortium", [])

    ws = registry.get("work_strand", "").strip().upper()
    if data.get("work_strand") and data["work_strand"] != ws:
        report["notes"].append(f"pilot.yaml says work strand {data['work_strand']}; the registry says {ws or 'nothing'}.")
    cohort = re.sub(r"\D", "", registry.get("round", ""))

    places = []
    for loc in locations:
        place = index.place(loc.get("city", ""))
        if place:
            places.append(place) if place not in places else None
        else:
            report["unknown_places"].append(loc.get("city", ""))

    contributors, lead_id = [], None
    lead = _lead(consortium)
    for member in consortium:
        oid, new = index.agent(member["name"], member.get("website", ""))
        if oid not in contributors:
            contributors.append(oid)
        if new and member["name"] not in report["new_organisations"]:
            report["new_organisations"].append(member["name"])
        if member is lead:
            lead_id = oid

    # Use cases: version 2 use_cases, else version 1 focus_areas (or the registry's).
    use_cases = data.get("use_cases")
    if use_cases is None:
        use_cases = [{"title": t} for t in (data.get("focus_areas") or registry.get("focus_areas") or [])]
    subjects = []
    for uc in use_cases:
        title = uc["title"].strip()
        title = title[:1].upper() + title[1:]
        uid = f"usecase:{short}-{slugify(title)}"
        if uid in subjects:
            continue
        subjects.append(uid)
        fields = {"id": uid, "type": "ldt4ssc:UseCase", "dcterms:title": title,
                  "dcterms:description": uc.get("description", ""),
                  "dcat:theme": [f"theme:{t}" for t in uc.get("data_themes") or []],
                  "dcterms:source": source.address}
        records.append((HARVESTED / "use-case" / f"{uid.split(':', 1)[1]}.md", fields, ""))

    # Uses: ids go to dcterms:requires and the text; names and links go to the report.
    requires, uses_lines = [], []
    for use in data.get("uses") or []:
        if "resource" in use:
            rid = use["resource"]
            if not known_res(rid, "uses"):
                continue
            if rid not in requires:
                requires.append(rid)
            note = f": {use['for'].strip()}" if use.get("for") else ""
            uses_lines.append(f"- [{index.resources[rid]}]({_rel_from_harvested(rid, index)}){note}")
        else:
            report["to_triage"].append({"name": use["name"], "url": use["url"], "for": use.get("for", "")})

    # Assets: resources that are part of the pilot.
    asset_lines = []
    for asset in data.get("assets") or []:
        aid = f"res:{short}-{slugify(asset['title'], 60)}"
        implements = [r for r in asset.get("implements") or [] if known_res(r, f"assets › {asset['title']}")]
        fields = {
            "id": aid, "type": "adms:Asset",
            "dcterms:title": asset["title"], "dcterms:description": asset["description"],
            "dcterms:type": ASSET_TYPES[asset["kind"]],
            "dcterms:publisher": [lead_id] if lead_id else [],
            "dcat:landingPage": asset["url"],
            "dcterms:audience": ["aud:non-technical" if asset["kind"] == "document" else "aud:technical"],
            "dcat:theme": [f"ws:{ws.lower()}"] if ws else [],
            "dcterms:isPartOf": pid,
            "dcterms:conformsTo": implements,
            "doap:repository": asset.get("repository", ""),
            "dcterms:source": source.address,
        }
        records.append((HARVESTED / "resource" / f"{aid.split(':', 1)[1]}.md", fields, ""))
        asset_lines.append(f"- [{asset['title']}](../resource/{aid.split(':', 1)[1]}.md)")

    # Manual test results (W3C EARL).
    for res in data.get("test_results") or []:
        std, test = res["standard"], res["test"]
        if not (known_res(std, "test_results › standard") and known_res(test, "test_results › test")):
            continue
        slug = f"{std.split(':', 1)[1]}-{res['date']}"
        fields = {
            "id": f"result:{short}/{slug}", "type": "earl:Assertion",
            "earl:subject": pid, "earl:test": std, "earl:assertedBy": test, "earl:mode": "earl:manual",
            "dcterms:source": source.address,
            "earl:result": {"earl:outcome": OUTCOMES[res["outcome"]], "dcterms:date": res["date"]},
        }
        records.append((HARVESTED / "test-result" / f"{short}--{slug}.md", fields, f"Report: <{res['report']}>"))

    for target in data.get("conformance") or []:
        known_res(target["standard"], "conformance › standard")
        known_res(target["test"], "conformance › test")

    # The pilot record. Key facts go in its text.
    facts = []
    if lead:
        facts.append(f"- **Pilot lead:** [{lead['name']}]({_rel_from_harvested(lead_id, index)})")
    start = data.get("start_date") or registry.get("start_date")
    if start:
        facts.append(f"- **Start date:** {start}")
    if data.get("end_date"):
        facts.append(f"- **End date:** {data['end_date']}")
    for link in data.get("external_links") or []:
        facts.append(f"- **Link:** [{link['label']}]({link['url']})")
    text = "\n".join(facts)
    if uses_lines:
        text += "\n\n## Resources we use\n\n" + "\n".join(uses_lines)
    if asset_lines:
        text += "\n\n## Assets\n\n" + "\n".join(asset_lines)

    hub = {"github_usernames": registry.get("github_usernames", []), "provider": registry.get("provider", "")}
    if data.get("conformance"):
        hub["conformance"] = data["conformance"]
    fields = {
        "id": pid, "type": "ldt4ssc:Pilot",
        "dcterms:title": name, "dcterms:description": description.strip(),
        "dcterms:isPartOf": f"call:open-call-{cohort}" if cohort else "",
        "dcat:theme": [f"ws:{ws.lower()}"] if ws else [],
        "ldt4ssc:stage": f"stage:{registry['status'].strip().lower()}" if registry.get("status") else "",
        "dcterms:spatial": places,
        "dcterms:contributor": contributors,
        "dcterms:subject": subjects,
        "dcterms:requires": requires,
        "doap:repository": registry.get("repository_url", ""),
        "dcterms:source": source.address,
        "hub": hub,
    }
    records.append((HARVESTED / "pilot" / f"{short}.md", fields, text))
    return records, report


HEADER = "# GENERATED by scripts/aggregate_pilots.py from {what}. Do not edit: change the source.\n"


def write_all(results: list[tuple[list[tuple[Path, dict, str]], dict]], index: Index) -> None:
    """Replace every harvested record (automatic test results excepted), and write the report."""
    for folder in ("pilot", "use-case", "resource", "agent"):
        for p in (HARVESTED / folder).glob("*.md"):
            p.unlink()
    for p in (HARVESTED / "test-result").glob("*.md"):
        if not p.stem.endswith("-auto"):
            p.unlink()
    for records, report in results:
        what = {"repository": "the pilot's pilot.yaml", "profile": "the pilot's profile",
                "registry": "the pilot registry"}[report["source"]]
        for path, fields, text in records:
            write_record(path, fields, text, header=HEADER.format(what=what))
    for agent in index.harvested_agents.values():
        fields = {"id": agent["id"], "type": "foaf:Organization", "foaf:name": agent["name"],
                  "foaf:homepage": agent["homepage"]}
        write_record(HARVESTED / "agent" / f"{agent['id'].split(':', 1)[1]}.md", fields,
                     header=HEADER.format(what="the partner lists of the pilots"))
    reports = [r for _, r in results]
    REPORT_JSON.write_text(json.dumps(reports, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    write_report(reports, None)


# ---------------------------------------------------------------------------
# The report
# ---------------------------------------------------------------------------

def write_report(reports: list[dict], shacl: dict[str, list[dict]] | None) -> None:
    """kb/harvested/REPORT.md. shacl: pilot id → findings from `kb.py build` (None: not run yet)."""
    lines = ["# Harvest report", "",
             "Generated by the aggregator and completed by `kb.py build`. Each pilot's own repository is the",
             "source of truth: fix problems there (or in the profile, or the registry), not in `kb/harvested/`.", ""]
    totals = {k: sum(len(r[k]) for r in reports) for k in
              ("validation_errors", "unknown_places", "new_organisations", "unknown_ids", "to_triage")}
    lines += ["| Pilot | Source | Errors | Unknown places | New partners | Unknown ids | To triage | SHACL |",
              "|---|---|---|---|---|---|---|---|"]
    for r in reports:
        found = (shacl or {}).get(r["pilot"], [])
        sh = "not run" if shacl is None else (
            f"{sum(f['severity'] == 'Violation' for f in found)} violations, "
            f"{sum(f['severity'] == 'Warning' for f in found)} warnings")
        src = r["source"] + (f" `{r['commit'][:7]}`" if r["commit"] else "")
        lines.append(f"| {r['name']} | {src} | {len(r['validation_errors'])} | {len(r['unknown_places'])} | "
                     f"{len(r['new_organisations'])} | {len(r['unknown_ids'])} | {len(r['to_triage'])} | {sh} |")
    lines += ["", f"Totals: {totals['validation_errors']} validation errors, {totals['unknown_places']} unknown places, "
              f"{totals['new_organisations']} new partner organisations, {totals['unknown_ids']} unknown ids, "
              f"{totals['to_triage']} resources to triage.", ""]

    triage = [(r["name"], t) for r in reports for t in r["to_triage"]]
    lines += ["## Resources pilots use that are not in the Knowledge Base", ""]
    lines += [f"- **{name}:** [{t['name']}]({t['url']})" + (f": {t['for']}" if t["for"] else "") for name, t in triage] \
        or ["None."]
    lines.append("")

    for r in reports:
        lines += [f"## {r['name']} (`{r['pilot']}`)", ""]
        src = {"repository": "pilot.yaml in its repository", "profile": "its profile",
               "registry": "the pilot registry's columns"}[r["source"]]
        lines.append(f"- **Source:** {src}: <{r['address']}>" + (f" (commit `{r['commit']}`)" if r["commit"] else ""))
        if r["validation_errors"]:
            lines.append("- **Validation errors** (the file was not used):")
            lines += [f"    - {e}" for e in r["validation_errors"]]
        if r["unknown_places"]:
            lines.append("- **Unknown places** (left out; stewards add them to `kb/model/vocab/place.ttl`): "
                         + ", ".join(r["unknown_places"]))
        if r["new_organisations"]:
            lines.append("- **New partner organisations** (in `kb/harvested/agent/`): " + "; ".join(r["new_organisations"]))
        if r["unknown_ids"]:
            lines.append("- **Unknown ids** (left out): " + ", ".join(f"`{u['id']}` ({u['where']})" for u in r["unknown_ids"]))
        for note in r["notes"]:
            lines.append(f"- **Note:** {note}")
        if shacl is not None:
            found = shacl.get(r["pilot"], [])
            if found:
                lines.append("- **SHACL and links** (from the build):")
                lines += [f"    - {f['severity']}: `{f['focus']}` {f['path']}: {f['message']}" for f in found]
            else:
                lines.append("- **SHACL and links:** no findings.")
        lines.append("")
    REPORT_MD.write_text("\n".join(lines), encoding="utf-8", newline="\n")


def load_reports() -> list[dict]:
    if REPORT_JSON.exists():
        return json.loads(REPORT_JSON.read_text(encoding="utf-8"))
    return []
