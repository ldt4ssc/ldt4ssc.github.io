# External shapes

Downloaded once, used offline by `scripts/kb/kb.py build` to validate the catalogue export
(`docs/kb/catalogue.ttl`). Not edited here: replace the folder to move to a new version.

| Folder | What | Version | Source |
|---|---|---|---|
| `dcat-ap-3.0.1/` | DCAT-AP SHACL shapes: `dcat-ap-SHACL.ttl` (the profile's constraints) and `ranges.ttl` (the classes of property values) | DCAT-AP 3.0.1, SEMICeu/DCAT-AP at commit `729eddfc176d0afee5850ade6528f96f72579412` (2025-07-10) | <https://github.com/SEMICeu/DCAT-AP/tree/729eddfc176d0afee5850ade6528f96f72579412/releases/3.0.1/shacl> |

Downloaded on 2026-12-11.

`ranges.ttl` is not used by the build: pySHACL 0.40 rejects it (the property shapes it lists are not
well-formed on their own, alone or with `dcat-ap-SHACL.ttl`), so the classes of values are not checked offline.
The ITB DCAT-AP validator checks them.
