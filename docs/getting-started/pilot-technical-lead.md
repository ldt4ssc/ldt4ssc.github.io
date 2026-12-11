---
id: page:journey-pilot-technical-lead
type: ldt4ssc:HubPage
dcterms:title: "Getting started: pilot technical lead"
dcterms:description: What the Hub offers the person who designs, builds and integrates a pilot's Local Digital Twin, and where to start.
dcterms:audience: [aud:pilot-technical-lead]
dcterms:isPartOf: page:getting-started
dcat:resource:
- res:mims-plus
- res:eu-ldt-marketplace
- res:ngsi-ld
- res:orion-ld
- res:fiware-data-space-connector
- res:smart-data-models
- res:ngsi-ld-information-model
- res:rml-io
- res:shacl
- res:dsp
- res:edc-connector
- res:odrl
- res:dcp
- res:vc-data-model
- res:interoperability-test-bed
- res:itb-json-validator
- res:itb-shacl-validator
- res:ngsi-ld-test-suite
- res:dataspace-tck
---

# Getting started: pilot technical lead

**Who:** The person in a pilot who designs, builds and integrates its Local Digital Twin.

## What you need

- To know what the pilot must deliver technically, and by when: obligations, MIMs, sharing code and models
- To design the architecture against the Blueprint: which components the use case needs
- To choose standards and tools for each component, and to see what other pilots chose
- To model and map local data to shared data models
- For WS1, to connect to other LDTs and data spaces with trust and usage policies
- To test conformance and show adherence to the Blueprint
- To share progress and ask peers

## Your journey

1. **Know your commitments.**
    - [Pilot obligations](../guidance_content/obligations.md), and your work strand's page ([WS1](../guidance_content/ws1.md), [WS2](../guidance_content/ws2.md) or [WS3](../guidance_content/ws3.md)).
    - Start with: [MIMs Plus](res:mims-plus), [EU LDT Marketplace](res:eu-ldt-marketplace).

2. **Map your use case to the Blueprint.**
    - The [Blueprint explorer](../blueprint/explorer/index.md): which components your use case needs.
    - The [Blueprint](https://spec.knows.idlab.ugent.be/ldt-interoperability-blueprint/v1/) itself.

3. **Choose standards and tools for each component.**
    - The [technical library](../resources_content/tech_resources.md#technical-resource-library), [by component](../tags/component/index.md).
    - [Used by pilot](../tags/pilot/index.md), to see what others use.
    - Start with: [NGSI-LD API (ETSI GS CIM 009)](res:ngsi-ld), [Orion-LD](res:orion-ld), [FIWARE Data Space Connector](res:fiware-data-space-connector).

4. **Model and map your data.**
    - Start with: [Smart Data Models](res:smart-data-models), [NGSI-LD Information Model (ETSI GS CIM 006)](res:ngsi-ld-information-model), [RML.io](res:rml-io), [Shapes Constraint Language (SHACL)](res:shacl).

5. **Connect and share across organisations (WS1).**
    - Start with: [Eclipse Dataspace Protocol](res:dsp), [Eclipse Dataspace Components (EDC) Connector](res:edc-connector), [Open Digital Rights Language (ODRL)](res:odrl), [DCP](res:dcp), [Verifiable Credentials Data Model 2.0](res:vc-data-model).

6. **Test and show your adherence.**
    - Your pilot page's Blueprint adherence: open your pilot from the [Pilot Journey](../journey/index.md#pilots), or see [all pilots](../blueprint/explorer/index.md#blueprint-adherence-of-the-pilots).
    - How to declare test targets: `conformance` and `test_results` in your `pilot.yaml` ([example](https://github.com/ldt4ssc/ldt4ssc.github.io/blob/main/kb/model/examples/pilot.yaml)).
    - Start with: [Interoperability Test Bed](res:interoperability-test-bed), [JSON validator (ITB)](res:itb-json-validator), [SHACL validator (ITB)](res:itb-shacl-validator), [NGSI-LD Test Suite](res:ngsi-ld-test-suite), [Eclipse Dataspace TCK](res:dataspace-tck).

7. **Share what you learn.**
    - [Posting updates and contributing](../guidance_content/contributing.md).
    - List the resources you use on your pilot record: `uses` in your `pilot.yaml` ([example](https://github.com/ldt4ssc/ldt4ssc.github.io/blob/main/kb/model/examples/pilot.yaml)).
    - Ask in [Peer exchange](https://github.com/ldt4ssc/ldt4ssc.github.io/discussions/categories/peer-exchange).

[:octicons-arrow-left-24: All journeys](index.md)
