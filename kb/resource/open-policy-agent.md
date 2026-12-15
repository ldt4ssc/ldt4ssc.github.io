---
id: res:open-policy-agent
type: adms:Asset
dcterms:title: Open Policy Agent (OPA)
dcterms:description: >-
  Open Policy Agent (OPA) is a general-purpose policy engine that evaluates authorisation decisions at runtime.
  In an LDT it acts as the policy enforcement point: where ODRL expresses what a data producer permits, OPA reads
  the request in context and allows or refuses it. Without an enforcement point, usage policies remain documentation
  rather than control.
dcterms:type: eira:AuthorisationApplicationService
dcterms:publisher: [agent:cncf]
dcat:landingPage: https://www.openpolicyagent.org/
dcterms:audience: [aud:technical]
dcat:theme:
- rtype:platform
- ws:ws1
- ws:ws2
- ws:ws3
- bb:access-and-usage-policies-enforcement
- bb:identity-and-attestation-management
doap:repository: https://github.com/open-policy-agent/opa
---

- Documentation: <https://www.openpolicyagent.org/docs>
