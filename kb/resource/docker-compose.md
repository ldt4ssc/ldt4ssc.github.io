---
id: res:docker-compose
type: adms:Asset
dcterms:title: Docker Compose
dcterms:description: >-
  A tool that defines and runs a multi-container application from one YAML file, following the open Compose Specification.
  A pilot can describe its whole stack, for instance context broker, database, identity provider and dashboard,
  in one file that another city starts with a single command. Podman can run the same files.
dcterms:type: eira:ContainersManagerTechnologyService
dcterms:publisher: [agent:docker]
dcat:landingPage: https://docs.docker.com/compose/
dcterms:audience: [aud:technical]
dcat:theme: [rtype:platform, ws:ws1, bb:technical]
dcterms:requires: [res:docker]
doap:repository: https://github.com/docker/compose
---

- Specification (Compose Specification): <https://compose-spec.io/>
