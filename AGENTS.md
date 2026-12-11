# AGENTS.md: working with the LDT4SSC Knowledge Hub

This repository is the source of the LDT4SSC Knowledge Hub (https://knowledgehub.ldt4ssc.eu). It is also its Knowledge Base: a linked graph of resources, organisations, pilots, use cases, demonstrators, test results, glossary terms and Hub pages, kept as Markdown files.

This file tells an agent or LLM how to find things, follow links and query the graph. People should read `README.md` and `kb/README.md`.

## Build the graph locally

```bash
pip install -r scripts/requirements.txt
python scripts/kb/kb.py build      # validates every record, then writes docs/kb/kb.ttl, kb.jsonld and the JSON indexes
```

The build is offline: everything it reads is in the repository. That includes the last harvest of the pilots' repositories, in `kb/harvested/`, refreshed every 6 hours.

## Find and follow records

Every record is a Markdown file:
- **YAML front matter:** the fields. Keys are standard terms, such as `dcterms:title`.
- **Text:** below the front matter.

Values like `res:postgis` are ids. An id's prefix tells you the folder:

| Prefix | Entity | File |
|---|---|---|
| `res:` | Resource | `kb/resource/<slug>.md`; a pilot's asset in `kb/harvested/resource/` |
| `agent:` | Organisation | `kb/agent/<slug>.md`, or `kb/harvested/agent/` |
| `pilot:` | Pilot | `kb/harvested/pilot/<slug>.md` |
| `usecase:` | Use case | `kb/use-case/<slug>.md`, or `kb/harvested/use-case/` |
| `demo:` | Demonstrator | `kb/demonstrator/<slug>.md` |
| `call:` | Open call | `kb/open-call/<slug>.md` |
| `term:` | Glossary term | `kb/glossary/<slug>.md` |
| `result:` | Test result | `kb/harvested/test-result/<pilot>--<slug>.md` |
| `update:` | Pilot update | `docs/journey/pilots/<round>/<pilot>/updates/<slug>.md` |
| `page:` | Hub page | the page under `docs/` whose front matter has that id |
| `ws:` `bb:` `comp:` `mim:` `aud:` `stage:` `utype:` `place:` | List values | `kb/model/vocab/*.ttl` |
| `eira:` `theme:` `earl:` | External list values | `kb/model/vocab/resource-type.ttl`, `data-theme.ttl`, `test-outcome.ttl`, `test-mode.ttl` |

**Links in the text** are relative links to other record files, so you can follow them directly.

**On the web:**
- An id expands to `https://knowledgehub.ldt4ssc.eu/id/<folder>/<slug>/`, for example `res:postgis` becomes `https://knowledgehub.ldt4ssc.eu/id/resource/postgis/`.
- Each such page has `index.ttl` and `index.jsonld` beside it.
- The whole graph is at `https://knowledgehub.ldt4ssc.eu/kb/kb.ttl` and `.jsonld`.
- A site guide is at `https://knowledgehub.ldt4ssc.eu/llms.txt`.

## Ask the graph

```bash
python scripts/kb/kb.py show res:postgis                       # fields, text, links out and links in (who uses it)
python scripts/kb/kb.py search "flood risk"                    # titles, descriptions and texts
python scripts/kb/kb.py used-by res:geotiff                    # pilots, demonstrators, use cases and resources that use it
python scripts/kb/kb.py query kb/model/queries.rq --name 1     # a stored SPARQL query
python scripts/kb/kb.py query "SELECT ?p WHERE { ?p a <https://knowledgehub.ldt4ssc.eu/ns#Pilot> }"
python scripts/kb/kb.py check-links --internal                 # ids, relative links, ambiguous names
mkdocs serve                                                   # the whole Hub locally, record pages included
```

Without the tool:
- `kb/INDEX.md` lists every record with its id, class, title and file. It is refreshed with each harvest.
- `grep -rl "res:postgis" kb docs/journey` finds every record that mentions an id.

What the fields mean, and which relations to follow:
- **Uses** (`dcterms:requires`): what a pilot, demonstrator, use case or resource uses. The reverse ("used by") is computed, never written.
- **Mentions** (`dcterms:references`): records a page or record mentions, computed from its text. Ask for the reverse to find where something is mentioned.
- **Part of** (`dcterms:isPartOf`), **About** (`dcterms:subject`), **Implements** (`dcterms:conformsTo`), **Partners** (`dcterms:contributor`), **Publisher** (`dcterms:publisher`).
- **Source** (`dcterms:source`): where a harvested record came from, down to the commit.
- The full list is in `kb/README.md` and `kb/model/shapes.ttl`.

## Changing things

- **Follow `kb/GOVERNANCE.md`.** Copy a file from `kb/model/examples/`, and run `python scripts/kb/kb.py build` before opening a pull request.
- **Never edit `kb/harvested/` or other generated files:**
  - `docs/kb/`;
  - `docs/journey/*.json` and `docs/journey/pilots/*/`;
  - `docs/feeds/`;
  - `kb/INDEX.md`.

  Record pages (`/id/…`), the glossary, the catalogue and the explorer are generated at build time by `docs/overrides/hooks/kb_pages.py`. They are not files in `docs/`.

  Harvested data changes in the pilot's own repository (`pilot.yaml`).
- **Only use fields that are in `kb/model/shapes.ttl`.** Anything else goes in the record's text.
- **Linking:**
  - In a Hub page, link a record with its id as the target: `[PostGIS](res:postgis)`. In a record's text, use a relative link to its file.
  - Plain mentions of a record's name, and of glossary terms, are linked automatically at build time, and recorded as mentions (`dcterms:references`). Don't add those links by hand.
- **Ids never change.** A removed record is listed in `kb/REMOVED.csv`.
