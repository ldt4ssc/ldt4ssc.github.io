---
# A pilot update keeps update format v1 (docs/assets/update-v1.schema.json). Nothing here changes for pilots.
# The build adds its id (update:<pilot>/<file name>) and its pilot (dcterms:isPartOf).
schema_version: 1
type: asset
date: 2026-11-20
title: "Flood risk layers published as WMS"
work_strand: WS2
authors:
  - name: "Jane Doe"
    organisation: "Multiversal IKE"
tags: [flood-risk, wms]
related_assets:
  - res:ogc-web-services          # a Knowledge Base id: links this update to that resource
  - "https://example.org/geoserver/wms"
---

The flood risk map layers are now served as WMS…
