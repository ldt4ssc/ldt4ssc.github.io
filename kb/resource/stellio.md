---
id: res:stellio
type: adms:Asset
dcterms:title: Stellio
dcterms:description: >-
  An open-source NGSI-LD context broker for entities, relationships and subscriptions, with temporal and geospatial
  queries on PostgreSQL (TimescaleDB, PostGIS). It offers optional Keycloak integration with ODRL-based access control.
dcterms:type: eira:DataExchangeApplicationComponent
dcterms:publisher: [agent:egm]
dcat:landingPage: https://stellio.readthedocs.io/en/latest/
dcterms:audience: [aud:technical]
dcat:theme: [rtype:platform, ws:ws1, ws:ws2, bb:data-exchange, mim:mim0, mim:mim1, mim:mim2]
dcterms:conformsTo: [res:ngsi-ld]
dcterms:requires: [res:postgresql, res:timescaledb, res:apache-kafka]
doap:repository: https://github.com/stellio-hub/stellio-context-broker
---
