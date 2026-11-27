# External botanical databases / Codex integration

Recorded 2026-11-27. Integration specification, not a working connector.

| Source | URL | Purpose |
|---|---|---|
| BSI Bromeliad Cultivar Register (ICRA) | https://bsi.org/registry/ | Registered cultivar names, breeder, parents, registration and reference photos |
| BCR alternate endpoint | https://registry.bsi.org/ | Returned HTTP 403 during research; do not bypass |
| New Bromeliad Taxon List | https://bromeliad.nl/taxonlist/ | Accepted names, synonyms, natural hybrids |
| Kew POWO | https://powo.science.kew.org/ | Accepted taxa and distributions |
| BSI species database / links | https://www.bromeliad.nl/encyclopedia/Links.htm | Species reference discovery |
| FCBS photo index | https://fcbs.org/picgenus.htm | Reference morphology |
| Bromeliads in Australia | https://www.bromeliad.org.au/pictures/Listall.htm | Species and cultivar photos, descriptions |

## Implementation requirements
- Discover documented API/export and licensing or seek permission before automated retrieval; no API has been confirmed. Respect robots, terms, rate limits and access controls. Fall back to outbound links and manual review.
- Distinguish accepted scientific name, synonym, registered cultivar, unregistered trade label, collection code and intergeneric hybrid. Never infer registration from a seller listing.
- Store stable local ID, external record ID/URL, source, retrieval date, name type, verification status, parentage, breeder, aliases, morphology, dimensions and care when supported. Use null for unknown fields. Preserve original labels when taxonomic names change.
- Store each photograph's source page, original URL, creator, license, permitted reuse, identification confidence and review date. Do not publish or hotlink unknown-rights photos by default; use outbound source links. Obtain reusable photos separately.
- Implement read-only source adapters and staging/review queue before publishing. Deduplicate by source ID and reviewed normalized name; do not overwrite curated records automatically.
- Existing JSON files in this directory are research drafts, not authoritative records. Audit and migrate the heterogeneous schemas before ingestion. Keep original research and version history. Prioritize genera used in vivariums, then expand coverage across family.
- Provide search by Korean name, accepted scientific name, old name, cultivar and collection label; filters for leaf pattern, texture, color, mature dimensions and habitat. Show source/verification badges.
