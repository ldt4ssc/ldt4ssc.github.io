---
id: res:debezium
type: adms:Asset
dcterms:title: Debezium
dcterms:description: >-
  Debezium is a change data capture (CDC) platform that streams row-level changes from databases into event streams
  in real time. It enables existing operational databases to be connected to the LDT without intrusive modifications,
  allowing updates in source systems to be reflected continuously in ingestion pipelines.
dcterms:type: eira:DataExtractionTransformationAndLoadingApplicationComponent
dcterms:publisher: [agent:debezium]
dcat:landingPage: https://debezium.io/
dcterms:audience: [aud:technical]
dcat:theme: [rtype:connector, ws:ws1, ws:ws2, ws:ws3, bb:data-acquisition]
dcterms:requires: [res:kafka-connect]
doap:repository: https://github.com/debezium/debezium
---

- Documentation: <https://debezium.io/documentation/reference/3.4/>

Reference version: v3.4.
