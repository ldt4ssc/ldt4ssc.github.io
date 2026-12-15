"""Aggregate pilot data from the journey CSV and each pilot's GitHub/GitLab repo.

Run:
    python scripts/aggregate_pilots.py

Optional env vars:
    GITHUB_TOKEN  — Bearer token for GitHub API / raw content requests (avoids rate-limits)
    GITLAB_TOKEN  — Bearer token for GitLab API requests (only needed for private repos)

Besides the pilot pages' data and the feeds, it harvests each pilot into Knowledge Base
records under kb/harvested/ (pilot, use cases, assets, manual test results, new partner
organisations), from the first of: the pilot.yaml in its registered repository, read at the
head commit of the default branch; its profile in kb/pilot-profiles/; the registry's columns.
It writes kb/harvested/REPORT.md, which `kb.py build` completes with the SHACL findings.
"""

import csv
import io
import json
import os
import re
import sys
import urllib.parse
import urllib.request
import datetime as _dt
from datetime import datetime, timezone
from pathlib import Path

import yaml
from feedgen.feed import FeedGenerator
from jsonschema import Draft202012Validator

sys.path.insert(0, str(Path(__file__).parent / "kb"))
import harvest  # noqa: E402  (scripts/kb/harvest.py)
import kbpages  # noqa: E402  (scripts/kb/kbpages.py: the pilot pages)


class _DateEncoder(json.JSONEncoder):
    """Serialise date/datetime values that PyYAML auto-creates from YAML date scalars."""
    def default(self, obj):
        if isinstance(obj, (_dt.datetime, _dt.date)):
            return obj.isoformat()
        return super().default(obj)

# ---------------------------------------------------------------------------
# Schema validation (re-used from validate_updates.py logic)
# ---------------------------------------------------------------------------

_schema_cache: dict[int, dict] = {}


def _load_schema(version: int, token: str) -> dict:
    if version not in _schema_cache:
        url = f"https://knowledgehub.ldt4ssc.eu/assets/update-v{version}.schema.json"
        _schema_cache[version] = json.loads(_get(url, token=token, timeout=10))
    return _schema_cache[version]


def _normalise_for_schema(value):
    """Convert YAML date/datetime objects to ISO strings before validation."""
    if isinstance(value, (_dt.datetime, _dt.date)):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: _normalise_for_schema(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_normalise_for_schema(v) for v in value]
    return value


def _validate_fm(fm: dict, token: str) -> list[str]:
    version = fm.get("schema_version")
    if version is None:
        return ["missing schema_version"]
    try:
        schema = _load_schema(version, token)
    except Exception as exc:
        return [f"could not fetch schema v{version}: {exc}"]
    normalised = _normalise_for_schema(fm)
    return [err.message for err in Draft202012Validator(schema).iter_errors(normalised)]


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

PILOTS_CSV_URL = (
    "https://docs.google.com/spreadsheets/d/e/"
    "2PACX-1vT9r0KcIhKLggTKbkD4HJM5zmCXYoVlTIhhriJw9RvlHdAGdZW7Sf6tq0w6wq9UBbVbNSnhMHn5Uf7e"
    "/pub?gid=0&single=true&output=csv"
)
HUB_BASE_URL = "https://knowledgehub.ldt4ssc.eu"
REPO_ROOT = Path(__file__).parent.parent
PILOTS_DIR = REPO_ROOT / "docs" / "journey" / "pilots"
FEEDS_DIR = REPO_ROOT / "docs" / "feeds"

UPDATE_FILENAME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}-[a-z0-9-]+\.md$")
REPO_URL_RE = re.compile(r"^https?://([^/]+)/(.+?)(?:\.git)?/?$")

# ---------------------------------------------------------------------------
# HTTP helpers
# ---------------------------------------------------------------------------

def _get(url: str, token: str = "", timeout: int = 15) -> bytes:
    req = urllib.request.Request(url)
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    req.add_header("User-Agent", "ldt4ssc-aggregator/1.0")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def parse_repo_url(repo_url: str, provider_hint: str = "") -> tuple[str, str, str] | None:
    """Return (provider, host, project_path) or None if unrecognized.

    provider is "github" or "gitlab". project_path is "owner/repo" for
    GitHub (including GitHub Enterprise Server) or the full namespace
    path for GitLab (may include nested groups). host is used to build
    the API base, so self-hosted instances of either platform work the
    same way as github.com/gitlab.com.

    provider_hint (the pilot's `provider` CSV column) takes precedence
    when set, since a self-hosted GitHub Enterprise repo URL and a
    self-hosted GitLab repo URL are syntactically indistinguishable —
    both look like https://{host}/{owner-or-namespace}/{repo}. With no
    hint, falls back to the original heuristic (github.com -> github,
    everything else -> gitlab), so pilots without the column keep
    working unchanged.
    """
    m = REPO_URL_RE.match(repo_url)
    if not m:
        return None
    host, project_path = m.group(1), m.group(2)

    hint = provider_hint.strip().lower()
    if hint == "github":
        return ("github", host, project_path)
    if hint == "gitlab":
        return ("gitlab", host, project_path)

    if host == "github.com":
        return ("github", host, project_path)
    return ("gitlab", host, project_path)


def _github_api_base(host: str) -> str:
    if host == "github.com":
        return "https://api.github.com"
    return f"https://{host}/api/v3"


def _gitlab_get_raw(host: str, project_path: str, file_path: str, token: str, ref: str = "main") -> bytes:
    proj = urllib.parse.quote(project_path, safe="")
    path = urllib.parse.quote(file_path, safe="")
    url = f"https://{host}/api/v4/projects/{proj}/repository/files/{path}/raw?ref={ref}"
    return _get(url, token=token, timeout=15)


def _gitlab_list_tree(host: str, project_path: str, dir_path: str, token: str, ref: str = "main") -> list:
    proj = urllib.parse.quote(project_path, safe="")
    params = {"ref": ref, "per_page": "100"}
    if dir_path:
        params["path"] = dir_path
    url = f"https://{host}/api/v4/projects/{proj}/repository/tree?{urllib.parse.urlencode(params)}"
    return json.loads(_get(url, token=token, timeout=15))


# ---------------------------------------------------------------------------
# CSV parsing
# ---------------------------------------------------------------------------

def _is_truthy(val: str) -> bool:
    return val.strip().strip("﻿\xa0").lower() in {"yes", "y", "true", "1"}


def _split_list(val: str) -> list[str]:
    parts = re.split(r"[;,]", val)
    return [p.strip() for p in parts if p.strip()]


def _parse_date(val: str) -> str:
    """Accept DD/MM/YYYY or YYYY-MM-DD; return YYYY-MM-DD or ''."""
    val = val.strip()
    if not val:
        return ""
    m = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})$", val)
    if m:
        return f"{m.group(3)}-{m.group(2).zfill(2)}-{m.group(1).zfill(2)}"
    if re.match(r"^\d{4}-\d{2}-\d{2}$", val):
        return val
    return val  # return as-is if format unknown


def _short_name_from_url(pilot_page_url: str, name: str) -> str:
    if pilot_page_url:
        parts = [p for p in pilot_page_url.rstrip("/").split("/") if p]
        if parts:
            return parts[-1].lower()
    slug = re.sub(r"[^a-z0-9-]", "", name.lower().replace(" ", "-"))
    return slug or "unknown"


def map_csv_row(row: dict) -> dict | None:
    if not _is_truthy(row.get("KH?", "")):
        return None

    pilot_lead = row.get("Pilot Lead", "").strip()
    third_party = _split_list(row.get("Third-party partners", ""))
    pilot_page_url = row.get("pilot_page_url", "").strip()
    name = row.get("Name", "").strip()

    cohort_raw = row.get("Cohort", "").strip()
    digits = re.sub(r"\D", "", cohort_raw)
    round_key = f"round{digits}" if digits else "round1"

    consortium = []
    if pilot_lead:
        consortium.append({"country_code": "", "name": pilot_lead, "role": "Pilot lead"})
    for tp in third_party:
        consortium.append({"country_code": "", "name": tp, "role": "Partner"})

    locations = [
        {"city": city, "country": "", "country_code": ""}
        for city in _split_list(row.get("Municipalities", ""))
    ]

    return {
        "composition": row.get("Composition", "").strip(),
        "consortium": consortium,
        "contact": {"email": "", "name": pilot_lead, "organisation": ""},
        "description": row.get("Description", "").strip(),
        "external_page_url": row.get("Page URL", "").strip(),
        "focus_areas": _split_list(row.get("Use-Cases", "")),
        "locations": locations,
        "name": name,
        "pilot_id": row.get("Pilot ID", "").strip(),
        "pilot_page_url": pilot_page_url,
        "provider": row.get("provider", "").strip().lower(),
        "repository_url": row.get("repository_url", "").strip(),
        "github_usernames": [u.lstrip("@").lower() for u in _split_list(row.get("github_usernames", ""))],
        "round": round_key,
        "short_name": _short_name_from_url(pilot_page_url, name),
        "start_date": _parse_date(row.get("Start Date", "")),
        "status": row.get("Status", "").strip(),
        "work_strand": row.get("Work Strand", "").strip(),
    }


# ---------------------------------------------------------------------------
# YAML overlay
# ---------------------------------------------------------------------------

_SCALAR_FIELDS = {"name", "description", "work_strand", "start_date"}
_ARRAY_FIELDS = {"locations", "focus_areas", "consortium"}
_IDENTITY_FIELDS = {"short_name", "pilot_id", "round", "pilot_page_url", "repository_url", "provider", "github_usernames"}


def apply_yaml_overlay(pilot: dict, yaml_data: dict) -> dict:
    merged = dict(pilot)
    for key, val in yaml_data.items():
        if key in _IDENTITY_FIELDS:
            continue
        if key in _SCALAR_FIELDS or key in _ARRAY_FIELDS or key == "contact":
            merged[key] = val
        else:
            # yaml-only fields (end_date, external_links, …)
            merged[key] = val
    return merged


def _github_get_raw(host: str, owner: str, repo: str, file_path: str, token: str, ref: str = "main") -> bytes:
    """Fetch a single file's raw content from github.com or a GHES instance.

    github.com serves raw content from raw.githubusercontent.com. GitHub
    Enterprise Server has no equivalent raw subdomain, so for any other
    host we go through the contents API and follow its (single-use,
    always-refetched) download_url instead.
    """
    if host == "github.com":
        raw_url = f"https://raw.githubusercontent.com/{owner}/{repo}/{ref}/{file_path}"
        return _get(raw_url, token=token, timeout=15)
    api_url = f"{_github_api_base(host)}/repos/{owner}/{repo}/contents/{file_path}?ref={ref}"
    entry = json.loads(_get(api_url, token=token, timeout=15))
    download_url = entry.get("download_url", "")
    if not download_url:
        raise ValueError(f"no download_url returned for {file_path}")
    return _get(download_url, token=token, timeout=15)


def pin_head_commit(provider: str, host: str, project_path: str, token: str) -> str:
    """The head commit of the repository's default branch."""
    if provider == "github":
        owner, repo = project_path.split("/", 1)
        req = urllib.request.Request(f"{_github_api_base(host)}/repos/{owner}/{repo}/commits/HEAD")
        req.add_header("Accept", "application/vnd.github.sha")
        req.add_header("User-Agent", "ldt4ssc-aggregator/1.0")
        if token:
            req.add_header("Authorization", f"Bearer {token}")
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.read().decode().strip()
    proj = urllib.parse.quote(project_path, safe="")
    project = json.loads(_get(f"https://{host}/api/v4/projects/{proj}", token=token))
    branch = urllib.parse.quote(project["default_branch"], safe="")
    info = json.loads(_get(f"https://{host}/api/v4/projects/{proj}/repository/branches/{branch}", token=token))
    return info["commit"]["id"]


def file_address(provider: str, host: str, project_path: str, sha: str, file_path: str) -> str:
    if provider == "github":
        return f"https://{host}/{project_path}/blob/{sha}/{file_path}"
    return f"https://{host}/{project_path}/-/blob/{sha}/{file_path}"


def choose_source(pilot: dict, github_token: str, gitlab_token: str) -> harvest.Source:
    """Where this pilot's description comes from: its repository's pilot.yaml (pinned to the head
    commit of the default branch), else its profile while it has no repository, else the registry.
    An invalid or unreachable file is not used; the problem goes to the harvest report."""
    problems: list[str] = []
    repo_url = pilot.get("repository_url", "")
    if repo_url:
        parsed = parse_repo_url(repo_url, pilot.get("provider", ""))
        if not parsed:
            problems.append(f"repository address not recognised: {repo_url}")
        else:
            provider, host, project_path = parsed
            token = github_token if provider == "github" else gitlab_token
            try:
                sha = pin_head_commit(provider, host, project_path, token)
                if provider == "github":
                    owner, repo = project_path.split("/", 1)
                    content = _github_get_raw(host, owner, repo, "pilot.yaml", token, ref=sha)
                else:
                    content = _gitlab_get_raw(host, project_path, "pilot.yaml", token, ref=sha)
                source = harvest.Source("repository", file_address(provider, host, project_path, sha, "pilot.yaml"),
                                        commit=sha)
                data, errors = harvest.parse_and_validate(content.decode("utf-8"))
                if not errors:
                    source.data = data
                    return source
                problems += [f"pilot.yaml at {sha[:7]}: {e}" for e in errors]
            except Exception as exc:
                problems.append(f"could not read pilot.yaml from {repo_url}: {exc}")
        print(f"WARN: {pilot['short_name']}: pilot.yaml not used: {'; '.join(problems)[:300]}", file=sys.stderr)
    else:
        profile = harvest.PROFILES / f"{pilot['short_name']}.yaml"
        if profile.exists():
            data, errors = harvest.parse_and_validate(profile.read_text(encoding="utf-8"))
            if not errors:
                return harvest.Source("profile", harvest.profile_address(profile), data=data)
            problems += [f"{profile.relative_to(REPO_ROOT).as_posix()}: {e}" for e in errors]
    return harvest.Source("registry", PILOTS_CSV_URL, problems=problems)


# ---------------------------------------------------------------------------
# Updates fetch
# ---------------------------------------------------------------------------

def _strip_markdown(text: str) -> str:
    # Emphasis first, so a heading typed inside bold ("**### Title**") loses its "#" too.
    text = re.sub(r"[*_`\[\]]", "", text)
    text = re.sub(r"^[ \t]*#+\s*", "", text, flags=re.MULTILINE)
    return text.strip()


def _related(fm: dict) -> dict:
    """The update's related links and event, for the index, so the pilot page can show them."""
    out = {}
    if fm.get("related_assets"):
        out["related_assets"] = list(fm["related_assets"])
    if fm.get("related_event"):
        out["related_event"] = dict(fm["related_event"])
    return out


def _parse_front_matter(content: str) -> tuple[dict, str]:
    """Split YAML front matter from body. Returns (front_matter_dict, body)."""
    if not content.startswith("---"):
        return {}, content
    end = content.find("\n---", 3)
    if end == -1:
        return {}, content
    fm_text = content[3:end].strip()
    body = content[end + 4:].strip()
    return yaml.safe_load(fm_text) or {}, body


def fetch_updates(
    provider: str,
    host: str,
    project_path: str,
    dest_dir: Path,
    pilot: dict,
    token: str,
) -> tuple[list[dict], int, int]:
    """Fetch updates from GitHub or GitLab. Returns (index_entries, ok_count, skipped_count)."""
    try:
        if provider == "github":
            owner, repo = project_path.split("/", 1)
            api_url = f"{_github_api_base(host)}/repos/{owner}/{repo}/contents/updates?ref=main"
            listing = json.loads(_get(api_url, token=token, timeout=15))
        else:
            listing = _gitlab_list_tree(host, project_path, "updates", token)
    except Exception as exc:
        print(f"WARN: could not list updates for {pilot['short_name']}: {exc}", file=sys.stderr)
        return [], 0, 0

    if not isinstance(listing, list):
        return [], 0, 0

    updates_dir = dest_dir / "updates"
    updates_dir.mkdir(exist_ok=True)

    index_entries = []
    ok = 0
    skipped = 0

    for entry in listing:
        filename = entry.get("name", "")
        if not UPDATE_FILENAME_RE.match(filename):
            continue
        if provider == "gitlab" and entry.get("type") != "blob":
            continue
        download_url = entry.get("download_url", "")
        if provider == "github" and not download_url:
            continue
        try:
            if provider == "github":
                raw = _get(download_url, token=token, timeout=15)
            else:
                raw = _gitlab_get_raw(host, project_path, entry.get("path", filename), token)
            text = raw.decode("utf-8")
        except Exception as exc:
            print(f"WARN: could not fetch {filename} for {pilot['short_name']}: {exc}", file=sys.stderr)
            skipped += 1
            continue

        try:
            fm, body = _parse_front_matter(text)
        except Exception as exc:
            print(f"WARN: front-matter parse failed for {filename}: {exc}", file=sys.stderr)
            skipped += 1
            continue

        errors = _validate_fm(fm, token)
        if errors:
            print(
                f"WARN: skipping {filename} for {pilot['short_name']}: "
                f"validation failed: {'; '.join(errors)}",
                file=sys.stderr,
            )
            skipped += 1
            continue

        (updates_dir / filename).write_text(text, encoding="utf-8")

        slug = filename[:-3]  # strip .md
        summary_raw = _strip_markdown(body)
        summary = summary_raw[:200] if summary_raw else ""

        index_entries.append({
            "authors": fm.get("authors", []),
            "date": _dt.date.isoformat(fm["date"]) if isinstance(fm.get("date"), (_dt.date, _dt.datetime)) else str(fm.get("date", slug[:10])),
            "pilot_name": pilot["name"],
            "pilot_page_url": pilot["pilot_page_url"],
            "short_name": pilot["short_name"],
            "slug": slug,
            "summary": summary,
            "tags": fm.get("tags", []),
            "title": fm.get("title", slug),
            "topics": fm.get("topics", []),
            "type": fm.get("type", ""),
            "work_strand": pilot["work_strand"],
            "source": "repository",
            **_related(fm),
        })
        ok += 1

    index_entries.sort(key=lambda x: x["date"], reverse=True)
    return index_entries, ok, skipped


# ---------------------------------------------------------------------------
# Updates posted as GitHub Discussions
# ---------------------------------------------------------------------------
#
# Pilots can post an update by filling in the form of the "Pilot updates"
# Discussions category (.github/DISCUSSION_TEMPLATE/pilot-updates.yml) in this
# repository, instead of writing a file in their own repository. Such a post
# becomes the same update file, in the same place, as one fetched from a
# repository, so the pilot pages and the feed show both alike.
#
# Every update also gets a Discussion: updates from repositories get one
# opened by the aggregator, so replies to any update happen in one place.

HUB_REPO = os.environ.get("HUB_REPOSITORY", "ldt4ssc/ldt4ssc.github.io")
UPDATES_CATEGORY = "pilot-updates"
FORM_LABELS = ["Pilot", "Type of update", "Work strand", "Update", "Authors", "Date",
               "Tags", "Related links", "Event name", "Event location", "Event link"]
MIRROR_MARK = "<!-- ldt4ssc-update: {} -->"
MIRROR_MARK_RE = re.compile(r"<!-- ldt4ssc-update: (\S+) -->")


def _graphql(query: str, variables: dict, token: str) -> dict:
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                 "User-Agent": "ldt4ssc-aggregator/1.0"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        result = json.loads(resp.read())
    if result.get("errors"):
        raise RuntimeError("; ".join(e.get("message", "") for e in result["errors"]))
    return result["data"]


def fetch_discussions(token: str) -> tuple[str, str, list[dict]]:
    """Return (repository id, category id, discussions) for the Pilot updates category."""
    owner, name = HUB_REPO.split("/", 1)
    data = _graphql(
        """query($owner: String!, $name: String!) {
             repository(owner: $owner, name: $name) {
               id
               discussionCategories(first: 50) { nodes { id slug } }
             }
           }""", {"owner": owner, "name": name}, token)
    repo = data["repository"]
    category = next((c for c in repo["discussionCategories"]["nodes"] if c["slug"] == UPDATES_CATEGORY), None)
    if category is None:
        raise RuntimeError(f"no '{UPDATES_CATEGORY}' Discussions category in {HUB_REPO}")
    discussions, cursor = [], None
    while True:
        page = _graphql(
            """query($owner: String!, $name: String!, $category: ID!, $cursor: String) {
                 repository(owner: $owner, name: $name) {
                   discussions(first: 50, after: $cursor, categoryId: $category) {
                     pageInfo { hasNextPage endCursor }
                     nodes { number title url body createdAt author { login } }
                   }
                 }
               }""", {"owner": owner, "name": name, "category": category["id"], "cursor": cursor}, token)
        block = page["repository"]["discussions"]
        discussions += block["nodes"]
        if not block["pageInfo"]["hasNextPage"]:
            break
        cursor = block["pageInfo"]["endCursor"]
    return repo["id"], category["id"], discussions


def parse_form(body: str) -> dict[str, str]:
    """Read the answers of a form-based Discussion: each answer sits under '### <label>'."""
    body = body.replace("\r\n", "\n")
    found = []
    for label in FORM_LABELS:
        matches = list(re.finditer(rf"^###\s+{re.escape(label)}\s*$", body, flags=re.MULTILINE))
        if matches:
            # The update text may contain its own '### ' headings: fields before it are the first
            # match, fields after it the last.
            m = matches[0] if FORM_LABELS.index(label) <= FORM_LABELS.index("Update") else matches[-1]
            found.append((m.start(), m.end(), label))
    found.sort()
    answers = {}
    for i, (_, end, label) in enumerate(found):
        stop = found[i + 1][0] if i + 1 < len(found) else len(body)
        value = body[end:stop].strip()
        answers[label] = "" if value == "_No response_" else value
    return answers


def _tidy_text(text: str) -> str:
    """Unwrap a heading typed inside bold or italics ("**### Title**"), which Markdown shows with its "#"."""
    return re.sub(r"^[ \t]*(\*\*|__|\*|_)(#{1,6})[ \t]+(.+?)[ \t]*\1[ \t]*$", r"\2 \3", text, flags=re.MULTILINE)


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def discussion_to_update(d: dict, pilots_by_name: dict[str, dict], token: str) -> tuple[dict | None, dict, str, str]:
    """Turn a Discussion into (pilot, front matter, text, problem). problem is '' when publishable."""
    form = parse_form(d.get("body") or "")
    pilot = pilots_by_name.get(form.get("Pilot", "").strip().lower())
    if pilot is None:
        return None, {}, "", f"pilot '{form.get('Pilot', '')}' not found"
    author = ((d.get("author") or {}).get("login") or "").lower()
    if author not in pilot.get("github_usernames", []):
        return pilot, {}, "", f"author '{author}' is not registered for {pilot['name']} (github_usernames column)"

    date = form.get("Date", "")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        date = d["createdAt"][:10]
    authors = []
    for line in form.get("Authors", "").splitlines():
        name, _, organisation = line.strip().partition(",")
        if name.strip():
            authors.append({"name": name.strip(), "organisation": organisation.strip() or pilot["name"]})
    ws = re.match(r"(WS\d)", form.get("Work strand", ""))
    fm = {
        "schema_version": 1,
        "type": form.get("Type of update", "").strip().lower(),
        "date": date,
        "title": d["title"].strip(),
        "work_strand": ws.group(1) if ws else "",
        "authors": authors,
    }
    tags = sorted({_slug(t) for t in form.get("Tags", "").split(",") if _slug(t)})
    if tags:
        fm["tags"] = tags
    links = sorted({m.group(0) for m in re.finditer(r"https?://[^\s)>\]]+", form.get("Related links", ""))})
    if links:
        fm["related_assets"] = links
    event = {k: form.get(label, "").strip() for k, label in
             (("name", "Event name"), ("location", "Event location"), ("url", "Event link"))}
    event = {k: v for k, v in event.items() if v}
    if event:
        fm["related_event"] = event

    errors = _validate_fm(fm, token)
    if errors:
        return pilot, fm, "", "validation failed: " + "; ".join(errors)
    return pilot, fm, _tidy_text(form.get("Update", "").strip()), ""


def _index_entry(pilot: dict, fm: dict, slug: str, text: str) -> dict:
    summary = _strip_markdown(text)[:200]
    return {
        "authors": fm.get("authors", []),
        "date": str(fm["date"]),
        "pilot_name": pilot["name"],
        "pilot_page_url": pilot["pilot_page_url"],
        "short_name": pilot["short_name"],
        "slug": slug,
        "summary": summary,
        "tags": fm.get("tags", []),
        "title": fm.get("title", slug),
        "topics": [],
        "type": fm.get("type", ""),
        "work_strand": pilot["work_strand"],
        **_related(fm),
    }


def add_discussion_updates(discussions: list[dict], pilots: list[dict], entries: dict[str, list[dict]],
                           token: str) -> tuple[int, int]:
    """Write each publishable Discussion as an update file. Returns (published, held back)."""
    pilots_by_name = {p["name"].lower(): p for p in pilots}
    published = held = 0
    for d in discussions:
        if MIRROR_MARK_RE.search(d.get("body") or ""):
            continue                                  # opened by the aggregator for a repository update
        pilot, fm, text, problem = discussion_to_update(d, pilots_by_name, token)
        if problem:
            print(f"HELD: discussion #{d['number']} ({d['url']}): {problem}", file=sys.stderr)
            held += 1
            continue
        dest = PILOTS_DIR / pilot["round"] / pilot["short_name"] / "updates"
        dest.mkdir(parents=True, exist_ok=True)
        slug = f"{fm['date']}-{_slug(fm['title'])[:60].strip('-') or 'update-' + str(d['number'])}"
        if any(e["slug"] == slug for e in entries.get(pilot["short_name"], [])):
            slug = f"{slug}-{d['number']}"
        front = yaml.safe_dump(fm, sort_keys=False, allow_unicode=True)
        (dest / f"{slug}.md").write_text(f"---\n{front}---\n\n{text}\n", encoding="utf-8")
        entry = _index_entry(pilot, fm, slug, text)
        entry.update({"source": "discussion", "discussion": d["number"], "discussion_url": d["url"]})
        entries.setdefault(pilot["short_name"], []).append(entry)
        published += 1
    return published, held


def open_discussions_for_repository_updates(entries: dict[str, list[dict]], discussions: list[dict],
                                            repo_id: str, category_id: str, token: str) -> int:
    """Give every repository update a Discussion, so replies happen in one place. Returns how many were opened."""
    existing = {}
    for d in discussions:
        m = MIRROR_MARK_RE.search(d.get("body") or "")
        if m:
            existing[m.group(1)] = d
    opened = 0
    for short_name, items in entries.items():
        for e in items:
            if e.get("source") != "repository":
                continue
            key = f"{short_name}/{e['slug']}"
            d = existing.get(key)
            if d is None:
                link = f"{HUB_BASE_URL}/{e['pilot_page_url'].lstrip('/')}#update={e['slug']}"
                body = (f"{MIRROR_MARK.format(key)}\n**{e['pilot_name']}** posted this update in their repository. "
                        f"[Read it on the Knowledge Hub]({link}).\n\n> {e['summary']}\n\nReply here to comment on it.")
                try:
                    created = _graphql(
                        """mutation($repo: ID!, $category: ID!, $title: String!, $body: String!) {
                             createDiscussion(input: {repositoryId: $repo, categoryId: $category,
                                                      title: $title, body: $body}) {
                               discussion { number url }
                             }
                           }""", {"repo": repo_id, "category": category_id, "title": e["title"], "body": body}, token)
                except Exception as exc:
                    print(f"WARN: could not open a discussion for {key}: {exc}", file=sys.stderr)
                    continue
                d = created["createDiscussion"]["discussion"]
                opened += 1
            e["discussion"], e["discussion_url"] = d["number"], d["url"]
    return opened


def remove_withdrawn_discussion_updates(pilot_dir: Path, current: list[dict]) -> None:
    """Delete update files that came from a Discussion that no longer exists or is no longer publishable."""
    index_path = pilot_dir / "updates_index.json"
    if not index_path.exists():
        return
    keep = {e["slug"] for e in current}
    for old in json.loads(index_path.read_text(encoding="utf-8")):
        if old.get("source") == "discussion" and old["slug"] not in keep:
            (pilot_dir / "updates" / f"{old['slug']}.md").unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# RSS generation
# ---------------------------------------------------------------------------

def _make_feed(title: str, link: str, description: str) -> FeedGenerator:
    fg = FeedGenerator()
    fg.id(link)
    fg.title(title)
    fg.link(href=link, rel="alternate")
    fg.description(description or title)
    fg.language("en")
    return fg


def _add_entry(fg: FeedGenerator, entry: dict) -> None:
    fe = fg.add_entry()
    pilot_page = entry["pilot_page_url"].lstrip("/")
    url = f"{HUB_BASE_URL}/{pilot_page}#update={entry['slug']}"
    fe.id(url)
    fe.title(entry["title"] or entry["slug"])
    fe.link(href=url)
    if entry.get("summary"):
        fe.description(entry["summary"])
    date_str = entry.get("date", "")
    if date_str:
        try:
            dt = datetime.fromisoformat(date_str).replace(tzinfo=timezone.utc)
            fe.pubDate(dt)
        except ValueError:
            pass


def generate_rss(all_pilots: list[dict], all_updates: list[dict]) -> None:
    FEEDS_DIR.mkdir(parents=True, exist_ok=True)

    updates_by_pilot: dict[str, list[dict]] = {}
    for u in all_updates:
        updates_by_pilot.setdefault(u["short_name"], []).append(u)

    for pilot in all_pilots:
        sn = pilot["short_name"]
        pilot_link = f"{HUB_BASE_URL}/{pilot['pilot_page_url'].lstrip('/')}"
        fg = _make_feed(
            title=f"{pilot['name']} — LDT4SSC Updates",
            link=pilot_link,
            description=pilot.get("description", ""),
        )
        for entry in updates_by_pilot.get(sn, []):
            _add_entry(fg, entry)
        fg.rss_file(str(FEEDS_DIR / f"{sn}.xml"), pretty=True)

    # Aggregated feed (newest 100)
    fg_all = _make_feed(
        title="LDT4SSC Pilot Updates",
        link=f"{HUB_BASE_URL}/journey/feed/",
        description="All updates from LDT4SSC pilots",
    )
    for entry in all_updates[:100]:
        _add_entry(fg_all, entry)
    fg_all.rss_file(str(FEEDS_DIR / "all.xml"), pretty=True)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    github_token = os.environ.get("GITHUB_TOKEN", "")
    gitlab_token = os.environ.get("GITLAB_TOKEN", "")

    print("Fetching pilots CSV…")
    try:
        csv_bytes = _get(PILOTS_CSV_URL, timeout=30)
    except Exception as exc:
        sys.exit(f"ERROR: could not fetch pilots CSV: {exc}")

    rows = list(csv.DictReader(io.StringIO(csv_bytes.decode("utf-8"))))
    if rows:
        kh_col = next((k for k in rows[0] if k.strip() == "KH?"), None)
        if kh_col and kh_col != "KH?":
            print(f"  WARNING: 'KH?' column found as {repr(kh_col)}, normalising")
            for r in rows:
                r["KH?"] = r.pop(kh_col)
        elif not kh_col:
            print(f"  WARNING: no 'KH?' column found. Available columns: {list(rows[0].keys())}")
    kept_rows = [r for r in rows if _is_truthy(r.get("KH?", ""))]
    print(f"  {len(rows)} rows total, {len(kept_rows)} with KH?=yes")

    all_pilots: list[dict] = []
    all_updates: list[dict] = []
    entries: dict[str, list[dict]] = {}
    pilots_ok = 0
    pilots_skipped_yaml = 0
    updates_ok = 0
    updates_skipped = 0

    kb_index = harvest.Index()
    harvested: list = []

    for row in kept_rows:
        pilot = map_csv_row(row)
        if pilot is None:
            continue

        registry = dict(pilot)
        source = choose_source(pilot, github_token, gitlab_token)
        if source.data:
            pilot = apply_yaml_overlay(pilot, source.data)
        else:
            pilots_skipped_yaml += bool(source.problems)
        try:
            harvested.append(harvest.map_pilot(registry, source, kb_index))
        except Exception as exc:
            print(f"WARN: could not harvest {pilot['short_name']} into the Knowledge Base: {exc}", file=sys.stderr)

        dest = PILOTS_DIR / pilot["round"] / pilot["short_name"]
        dest.mkdir(parents=True, exist_ok=True)

        (dest / "pilot.json").write_text(
            json.dumps(pilot, indent=2, sort_keys=True, cls=_DateEncoder), encoding="utf-8"
        )
        all_pilots.append(pilot)
        pilots_ok += 1

        repo_url = pilot.get("repository_url", "")
        if repo_url:
            parsed = parse_repo_url(repo_url, pilot.get("provider", ""))
            if parsed:
                provider, host, project_path = parsed
                token = github_token if provider == "github" else gitlab_token
                idx, ok, skipped = fetch_updates(provider, host, project_path, dest, pilot, token)
                entries[pilot["short_name"]] = idx
                updates_ok += ok
                updates_skipped += skipped

    if github_token:
        try:
            repo_id, category_id, discussions = fetch_discussions(github_token)
            published, held = add_discussion_updates(discussions, all_pilots, entries, github_token)
            opened = open_discussions_for_repository_updates(entries, discussions, repo_id, category_id, github_token)
            print(f"Discussions: {published} updates published, {held} held back, {opened} discussions opened")
        except Exception as exc:
            print(f"WARN: could not read the Pilot updates discussions: {exc}", file=sys.stderr)
    else:
        print("WARN: no GITHUB_TOKEN, skipping the Pilot updates discussions", file=sys.stderr)

    for pilot in all_pilots:
        idx = sorted(entries.get(pilot["short_name"], []), key=lambda x: x["date"], reverse=True)
        dest = PILOTS_DIR / pilot["round"] / pilot["short_name"]
        remove_withdrawn_discussion_updates(dest, idx)
        (dest / "updates_index.json").write_text(json.dumps(idx, indent=2, cls=_DateEncoder), encoding="utf-8")
        all_updates.extend(idx)

    all_updates.sort(key=lambda x: x["date"], reverse=True)

    journey_dir = PILOTS_DIR.parent
    (journey_dir / "all_pilots.json").write_text(
        json.dumps(all_pilots, indent=2, cls=_DateEncoder), encoding="utf-8"
    )
    (journey_dir / "all_updates_index.json").write_text(
        json.dumps(all_updates[:200], indent=2, cls=_DateEncoder), encoding="utf-8"
    )

    generate_rss(all_pilots, all_updates)

    harvest.write_all(harvested, kb_index)
    records = sum(len(r) for r, _ in harvested)
    print(f"Knowledge Base: {records} records harvested from {len(harvested)} pilots "
          f"({len(kb_index.harvested_agents)} new partner organisations); see kb/harvested/REPORT.md")

    # Each pilot's Journey page, written whole from its harvested records and updates; pilot.json and
    # all_pilots.json gain its use cases, resources, assets and results.
    print(f"Pilot pages: {kbpages.write_pilot_pages()} written")

    print(
        f"{pilots_ok} pilots ok, {pilots_skipped_yaml} with a pilot.yaml or profile not used, "
        f"{updates_ok} updates ok, {updates_skipped} updates skipped"
    )


if __name__ == "__main__":
    main()
