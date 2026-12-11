# Getting started: content for the page and the four journeys

This is draft content, agreed in substance by the project on 1 December 2026. Turn it into pages in the Hub's style; don't add needs or steps.

**How each journey works:**
- Each journey is a Hub page record with its archetype as `dcterms:audience`.
- Its `dcat:resource` lists the starting records named in its steps.
- Each step links to a Hub section and to a few starting resources. Link a resource to the library card (`?resource=<slug>`) and a pilot to its page.

**Wording:** use the archetype names as they are below. They come from `kb/model/vocab/audience.ttl`.

---

## Getting started (`docs/getting-started.md`, `page:getting-started`)

**Intro:** The Knowledge Hub serves four kinds of user first. Pick the one closest to you to see what the Hub offers you and where to start.

**Four cards,** each with:
- the archetype's name;
- its one-line description, from `audience.ttl`;
- a link to its journey.

**Footer:**
- If none fits, browse the Resources, the Pilot Journey or the Glossary.
- To ask anything, use Q&A in Discussions.

---

## 1. Pilot technical lead (`page:journey-pilot-technical-lead`, `aud:pilot-technical-lead`)

**Who:** the person in a pilot who designs, builds and integrates its Local Digital Twin.

**What they need:**
- to know what the pilot must deliver technically, and by when: obligations, MIMs, sharing code and models;
- to design the architecture against the Blueprint: which components the use case needs;
- to choose standards and tools for each component, and to see what other pilots chose;
- to model and map local data to shared data models;
- for WS1, to connect to other LDTs and data spaces with trust and usage policies;
- to test conformance and show adherence to the Blueprint;
- to share progress and ask peers.

**Journey:**

1. **Know your commitments.**
   - Pilot obligations, and your work strand's page (WS1, WS2 or WS3).
   - Resources: `res:mims-plus`, `res:eu-ldt-marketplace`.
2. **Map your use case to the Blueprint.**
   - The Blueprint explorer: which components your use case needs.
   - The Blueprint itself.
3. **Choose standards and tools for each component.**
   - The technical library, filtered by component.
   - "Used by pilot", to see what others use.
   - Resources: `res:ngsi-ld`, `res:orion-ld`, `res:fiware-data-space-connector`.
4. **Model and map your data.**
   - Resources: `res:smart-data-models`, `res:ngsi-ld-information-model`, `res:rml-io`, `res:shacl`.
5. **Connect and share across organisations (WS1).**
   - Resources: `res:dsp`, `res:edc-connector`, `res:odrl`, `res:dcp`, `res:vc-data-model`.
6. **Test and show your adherence.**
   - Your pilot page's Blueprint adherence.
   - How to declare test targets.
   - Resources: `res:interoperability-test-bed`, `res:itb-json-validator`, `res:itb-shacl-validator`, `res:ngsi-ld-test-suite`, `res:dataspace-tck`.
7. **Share what you learn.**
   - Posting updates and contributing.
   - List the resources you use on your pilot record.
   - Ask in Peer exchange.

---

## 2. Pilot decision-maker (`page:journey-pilot-decision-maker`, `aud:pilot-decision-maker`)

**Who:** the person who steers a pilot for its city or consortium, and is accountable for its results.

**What they need:**
- to understand the commitments: milestones, pilot deliverables, checkpoints and reporting;
- to steer the pilot through the methodology stages, and know what each stage expects;
- to build the value case and plan what happens after the pilot: business model, funding, procurement;
- to handle governance, legal and ethics: data sharing agreements, GDPR, the AI Act;
- to involve citizens and stakeholders;
- to follow progress, compare with other pilots and communicate results.

**Journey:**

1. **Know the commitments.**
   - Pilot obligations and implementation guidance.
2. **Steer through the methodology.**
   - The methodology page: Explore, Validate, Define, Implement.
   - Resources: `res:isaq`.
3. **Build the value case.**
   - Strategy and Sustainability › Value and funding.
   - Resources: `res:cost-benefit-analysis`, `res:typology-of-local-digital-twins`.
4. **Settle governance and legal matters.**
   - The non-technical library, filtered by the Governance and Legal pillars.
   - Resources: `res:data-cooperation-canvas`, `res:multi-stakeholder-governance-scheme`, `res:triggers-methodology`, `res:ai-act-compliance-checker`.
5. **Involve citizens and stakeholders.**
   - Resources: `res:ladder-of-participation`, `res:decidim`.
6. **Follow progress and share results.**
   - The Pilot Journey and updates feed.
   - Your pilot's adherence summary.
   - Posting updates.

---

## 3. Municipal digital transformation manager (`page:journey-municipal-digital-transformation-manager`, `aud:municipal-digital-transformation-manager`)

**Who:** whoever leads digital transformation in a municipality, in a pilot or not, and decides whether and how to build, buy or join a Local Digital Twin.

**What they need:**
- to understand what an LDT is and what it can do for the city;
- to assess the municipality's digital maturity and interoperability readiness;
- to learn from comparable cities: pilots by use case, country and size;
- to build the business case and find funding;
- to procure interoperable solutions and avoid lock-in;
- to join networks, initiatives and future open calls.

**Journey:**

1. **Discover what an LDT can do.**
   - Use cases and demonstrators.
   - The Glossary.
   - Resources: `res:typology-of-local-digital-twins`, `res:eu-ldt-toolbox`.
2. **Assess where you stand.**
   - Resources: `res:lordimas`, `res:isaq`, `res:mim-meter`.
3. **Learn from the pilots.**
   - The Pilot Journey, filtered by use case and country.
4. **Make the case.**
   - Strategy and Sustainability.
   - Resources: `res:cost-benefit-analysis`, `res:living-in-eu-declaration`.
5. **Procure for interoperability.**
   - Resources: `res:procurement-support-materials`, `res:mims-plus`, `res:eif`.
6. **Join the ecosystem.**
   - Smart Communities Ecosystem pages.
   - Open calls.

---

## 4. SME service provider (`page:journey-sme-service-provider`, `aud:sme-service-provider`)

**Who:** a small or medium-sized company outside the pilots that wants to offer its Local Digital Twin products or services in the ecosystem.

**What they need:**
- to understand the reference architecture, and where its product fits;
- to know which standards to implement so that its product works with any LDT;
- to test conformance and show credible proof of it;
- to describe and publish its offering where cities and pilots look;
- to join data spaces and trust frameworks;
- to find demand and partners: pilots' use cases and needs, and open calls for third-party partners.

**Journey:**

1. **Find your place in the Blueprint.**
   - The Blueprint explorer: the component your product serves.
2. **Implement the recommended standards.**
   - The technical library, filtered by component, with the standards the Blueprint recommends for it.
3. **Test and prove conformance.**
   - The tests listed for each standard in the explorer.
   - Resources: `res:interoperability-test-bed`, `res:itb-dcat-ap-validator`, `res:ogc-team-engine`, `res:dataspace-tck`, `res:openid-conformance-suite`, `res:tmf-ctk`.
4. **Describe and publish your offering.**
   - Resources: `res:eu-ldt-marketplace`, `res:dome-marketplace`, `res:tm-forum-open-apis`, `res:dcat-ap`.
5. **Join data spaces.**
   - Resources: `res:dssc-blueprint`, `res:gaia-x`, `res:dsp`, `res:dcp`.
6. **Meet demand.**
   - The Pilot Journey, by use case.
   - Open calls (third-party partners).
   - Suggest your resource for the Knowledge Base.
