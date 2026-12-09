# The legal model

From 2027-01-01 the principle of public access (*offentlighetsprincipen*) applies to independent school operators.
This page summarises the rules Autodiarium is built on and where the code follows them. It is not legal advice; the
law texts are in `docs/lagkallor/`, and open legal questions are in `docs/juridik/kontrollista.md`.

## Two sets of rules

| | 2027–2028 | From 2029 |
|---|---|---|
| A *smaller* operator (at most 450 children and pupils, counted across a group; 100 for preschool only) | Skollagen 29 kap. 15–16 f §§ | The same |
| A larger operator | The same as a smaller one (transitional rules to SFS 2026:714 and 2026:716) | The full rules: tryckfrihetsförordningen 2 kap., OSL (registration in 5 kap.) and arkivlagen |

Autodiarium works this out with `service.effektivt_lage`: `MINDRE` before 2029 or when the setting `huvudman_storlek`
is `MINDRE`, otherwise `FULL`. A banner warns from 2028-07-01.

## The rules for 2027–2028 (and for smaller operators after that)

- **Time:** a request is handled within a reasonable time (29 kap. 16 a §). The school's own targets are in working days.
- **On the spot for free, copies for a fee** set by the board (16 b §).
- **No questions** about who asks or why, beyond what the confidentiality assessment needs (16 c §).
- **Compilations** (*sammanställningar*) are not held by the operator (16 d §).
- **A description** of the organisation, the contact, the usual confidentiality rules and regular data exchanges
  (16 e §). Documents are kept in order, so it is easy to see if they came in or were made; registration is not
  required.
- **Keep documents for at least seven years** (16 f §). Earlier disposal only as far as the municipality's own rules
  allow. In 2027–2028 this applies to all independent operators.

Documents that came in or were made before 2027-01-01 are not covered (transitional rule 2 to SFS 2026:714). Autodiarium marks them
`FORE_2027`.

## From 2029 for a larger operator

- A request is handled at once or as soon as possible (TF 2 kap. 15–16 §§).
- Public documents are registered when they come in or are made (OSL 5 kap. 1 §).
- Arkivlagen applies: an archive description, a systematic archive list, and disposal only under the archive
  authority's rules. Autodiarium then refuses a disposal without a reference to such a rule.

## Confidentiality, decisions and disposal holds

Confidentiality is assessed under OSL item by item (with individual legal provisions per masking box where multiple
provisions apply). A refusal, masking, or **release with conditions** (*förbehåll*, OSL 10 kap. 14 § — named recipient,
secure delivery, always appealable) is a written decision by someone in the board's delegation decision (OSL 6 kap.
3 §), with an appeal instruction. For public-document (TF) decisions, the requester can appeal to the administrative
court of appeal (*kammarrätten*) within three weeks (OSL 6 kap. 7–8 §§, 11 §, förvaltningslagen 43–46 §§). Fee
decisions can be appealed to *Skatteverket* (4 § förordning (2026:1760)). By contrast, decisions on GDPR registerutdrag
(art. 15) cannot be appealed at all by an independent operator (7 kap. 2 § dataskyddslagen applies only to
public authorities); individuals are directed to IMY (art. 77) and civil court (art. 79). A decision to release in full
without conditions cannot be appealed. Documents subject to an open request, active appeal, open supervisory case
(`TILLSYN`), GDPR art. 18 restriction, or manual legal hold (*gallringsstopp*) are blocked from disposal. This is a product rule, so that a document is not destroyed while someone can still
ask for it or a court can still review it.

## Student cases

Skollagen 6 kap. 10 § requires staff to tell the principal about serious or repeated kränkande behandling, and always
about kränkning by staff; the principal reports to the operator, which investigates promptly (10 a §). For repeated or
extended absence, skollagen 7 kap. 19 a § requires an investigation and report to the operator, and 7 kap. 22 § requires
notifying the pupil's home municipality (*hemkommun*) for pupils subject to compulsory schooling. Confiscated items not
returned after a lesson are documented under skollagen 5 kap. 22–24 §§. The student case module follows these steps;
see the plan `docs/plan/2026-10-21_eht.md`.
