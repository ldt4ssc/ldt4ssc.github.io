# The Knowledge Base

The records behind the Knowledge Hub, and the model they follow (v2.0.0, 1 December 2026).

## The rule

A field is in the model only if a Hub filter, a page or a question needs to query it. Anything that is only shown, such as notes for pilots, versions, further links or key facts, goes in the record's text, under its fields.

## Records

Each record is a Markdown file. Its fields are YAML front matter, and its text follows. Field names are the standard terms themselves (`dcterms:title`). Each `id` is also the record's web address: `res:postgis` stands for `https://knowledgehub.ldt4ssc.eu/id/resource/postgis`.

| Entity | Class | Lives in |
|---|---|---|
| Resource | `adms:Asset` | `kb/resource/<id>.md` |
| Organisation | `foaf:Organization` | `kb/agent/<id>.md` |
| Pilot | `ldt4ssc:Pilot` | harvested into `kb/harvested/pilot/<id>.md` (see "Where pilot data comes from") |
| Open call | `ldt4ssc:OpenCall` | `kb/open-call/<id>.md` |
| Use case | `ldt4ssc:UseCase` | harvested from a pilot into `kb/harvested/use-case/<pilot>-<slug>.md`; one shared by several pilots in `kb/use-case/<id>.md` |
| Demonstrator | `ldt4ssc:Demonstrator` | `kb/demonstrator/<id>.md` |
| Hub page | `ldt4ssc:HubPage` | the front matter of the page itself, in `docs/` |
| Pilot update | `ldt4ssc:PilotUpdate` | the pilot's repository or the Pilot updates form (update format v1). The aggregator copies them to `docs/journey/pilots/` |
| Test result | `earl:Assertion` | `kb/harvested/test-result/<pilot>--<slug>.md`, from the pilot's `pilot.yaml` (manual) or the conformance job (automatic) |
| Glossary term | `ldt4ssc:GlossaryTerm` | `kb/glossary/<id>.md` |

`model/examples/` has one record of each, plus an example `pilot.yaml`.

## Where pilot data comes from

**A pilot's own repository is the source of truth for what the pilot says about itself.** Its `pilot.yaml` (version 2, `model/pilot-v2.schema.json`) gives:

- its description, places, partners and contact;
- its use cases;
- the resources it uses;
- its assets;
- the targets the Hub may test, and the results of tests it ran elsewhere.

Its `updates/` folder gives its updates. Version 1 files remain valid.

**The pilot registry sheet holds what the project assigns:**

- open call, work strand and stage;
- repository address;
- registered GitHub accounts;
- whether the pilot is shown on the Hub.

**The harvest:**

- Every 6 hours the aggregator reads both, as it always has, and writes the pilot's records into `kb/harvested/`:
  - pilot;
  - use cases;
  - assets (resources that are part of the pilot);
  - test results;
  - partners not yet in the Knowledge Base.
- Each harvested record carries `dcterms:source`: the file and commit it came from.
- **Nobody edits `kb/harvested/` by hand.**

**A pilot without a repository** has a profile in `kb/pilot-profiles/<pilot>.yaml`, in the same format. KB editors keep it, agreed with the pilot. It is read only until the pilot registers a repository.

**Other records** (resources, organisations, glossary terms, demonstrators, open calls, shared use cases) are written in `kb/` by pull request. `GOVERNANCE.md` says who does what.

## Fields

**Core, for every record:**

- `id`, `type`, `dcterms:title` (organisations use `foaf:name` instead), `dcterms:description`, and the text.
- `dcterms:isPartOf` (part of).
- `dcterms:requires` (uses): the resources a pilot, demonstrator, use case or resource uses.
- `dcterms:subject` (about): a pilot's or demonstrator's use cases, or the standards a test checks.
- `dcat:theme`: work strand (`ws:`), building block (`bb:`), Blueprint component (`comp:`), MIM (`mim:`) and, for use cases, EU data theme (`theme:`).
- `dcterms:audience` (`aud:`): technical or non-technical, or one of the four user archetypes below them.

**Per entity:**

| Entity | Fields |
|---|---|
| Resource | `dcterms:type` (an EIRA 7.0.0 building block), `dcterms:publisher`, `dcat:landingPage`, `dcterms:conformsTo` (implements), `doap:repository` |
| Organisation | `foaf:homepage` |
| Pilot | `ldt4ssc:stage`, `dcterms:spatial` (`place:`), `dcterms:contributor` (partners), `doap:repository` |
| Pilot update | `dcterms:type` (`utype:`), `dcterms:issued`, `dcterms:creator`, `dcat:keyword`, `dcterms:references` |
| Hub page | `dcat:resource` (the records it presents) |
| Demonstrator | `dcat:landingPage` |
| Test result | `earl:subject` (the pilot), `earl:test` (the standard), `earl:assertedBy` (the test used), `earl:mode`, `earl:result` › `earl:outcome` and `dcterms:date` |
| Glossary term | `skos:prefLabel`, `skos:altLabel` (abbreviations), `skos:definition`, `rdfs:seeAlso` |

Two more fields: a resource may list its other names (`skos:altLabel`), so that mentions of them are linked. And every record gets `dcterms:references` (mentions), computed by the build.

Which fields each entity requires is in `model/shapes.ttl`. The build stops on a violation of a required field and reports a missing recommended field as a warning. A `hub:` block holds settings for the Hub's scripts, such as a pilot's registered GitHub usernames; it is not part of the Knowledge Base.

## Writing a relation

Write each relation once, on the record it belongs to; the Hub shows the reverse. A pilot lists the resources it uses (`dcterms:requires`), and the resource's card shows "Used by" with those pilots. A resource lists what it implements; the standard's page shows its implementations.

**In fields, link by id** (`res:postgis`). The build fails if an id does not resolve to a record or a list value.

**In the text, link with a relative link to the record's file:** `[PostGIS](../resource/postgis.md)` from a resource, `[PostGIS](../../resource/postgis.md)` from a harvested record. These links work on GitHub, in a local clone and for an LLM reading the files. The build rewrites them to Hub addresses.

**In a Hub page, link with the id as the target:** `[PostGIS](res:postgis)`, or `[](res:postgis)` to show the record's title.

**Mentions by name are linked automatically.** At build time, a plain mention of a record's title or other name (`skos:altLabel`) becomes a link to its page, with a card on hover.
- Every link, explicit or automatic, is recorded in the graph as a mention (`dcterms:references`), and shows on the record's page under "Mentioned in".
- Glossary terms are highlighted the same way: a dotted underline, and their definition on hover.
- Nothing is written back into the files.

**Every id resolves on the Hub:**
- `https://knowledgehub.ldt4ssc.eu/id/resource/postgis/` is the record's page, generated by MkDocs, with its tags;
- `index.ttl` and `index.jsonld` beside it give the record's data;
- the ontology is at `https://knowledgehub.ldt4ssc.eu/ns`, and each list at its own address.

**Removed records** are listed in `REMOVED.csv`, and their id's page points to the replacement.

## Working locally, and for LLMs

Clone the repository, then run `pip install -r scripts/requirements.txt` and `python scripts/kb/kb.py build`. That builds and validates the whole graph offline.

- `kb.py show <id>` prints a record with its links out and in.
- `kb.py search`, `kb.py used-by` and `kb.py query` answer the rest.
- `../AGENTS.md` tells an agent or LLM how to navigate.
- `INDEX.md` lists every record, refreshed with each harvest.

## The Blueprint explorer and adherence

The explorer brings together, for each Blueprint component:

- **Methodologies and frameworks:** how to go about it. These are non-technical resources, and future capacity building modules.
- **Standards and specifications:** what to conform to. The Blueprint's recommendations for the component are listed first.
- **Tools, services and data:** what to build it with. Future assets and services come here too.
- **Tests and assessments:** how to check it. ITB validators, SHACL shapes, JSON Schemas, API checks, test kits and assessments.

How these are linked:

- **A resource's role** follows from its resource type. `vocab/resource-type.ttl` groups the types into four collections (`role:`).
- **A resource's component** comes from three places:
  - an explicit `comp:` tag;
  - its resource type, when that matches a component's `skos:closeMatch`;
  - for a standard, the component's recommendations (`dcterms:conformsTo`).
- **A test** says what it checks with `dcterms:subject`, and the language it is written in with `dcterms:conformsTo`.

**A pilot's adherence** is computed for each component, from the resources it uses or produced and from its test results:

| Level | Meaning |
|---|---|
| 0 | Not covered |
| 1 | Covered: the pilot uses a resource of the component |
| 2 | Aligned: it uses a recommended standard, or a tool that implements one |
| 3 | Tested: its latest result for a recommended standard is passed |

## Lists

They are in `model/vocab/`, one SKOS file per list:

- **Our own:** audience, work strand, building block, Blueprint component, MIM, stage, update type, place.
- **Copied so values can be checked offline:**
  - the EU data themes;
  - the EIRA 7.0.0 building blocks in use, with their roles;
  - the EARL test outcomes and modes.

Any EIRA building block is a valid resource type: add it to `resource-type.ttl` when it is first used. Each value needs a one-sentence definition. Ids never change. A value that records use is marked deprecated, never deleted.

## Files

| File | What it is |
|---|---|
| `model/ldt4ssc.ttl` | Our seven classes and one property (`ldt4ssc:stage`) |
| `model/shapes.ttl` | SHACL: which fields each entity uses, and which values they take |
| `model/context.jsonld` | JSON-LD context for the records' front matter |
| `model/update-context.jsonld` | JSON-LD context for update format v1 |
| `model/vocab/*.ttl` | The lists |
| `model/queries.rq` | Example queries: "used by", pillar, interoperability level, country, the explorer, results |
| `model/pilot-v2.schema.json` | The JSON Schema for a pilot's `pilot.yaml`, version 2 (published at `/assets/pilot-v2.schema.json`) |
| `GOVERNANCE.md` | Who keeps what, how records get in and out, the rhythm, and model changes |
| `pilot-profiles/` | Profiles of pilots that have no repository yet |
| `harvested/` | Generated: what the aggregator harvested from pilots and the conformance job |
| `INDEX.md` | Generated: every record, with its id, class, title and file |
| `REMOVED.csv` | Removed records: id, date, reason, replaced by |
