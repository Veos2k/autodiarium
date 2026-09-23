# Ärenden och samling

## Syfte
AI:n kopplar handlingar till ärenden och skapar samlingsärenden enligt datamodellen (Ärende → Handling → Fil).

## När
Vid klassning (P1) för varje inkommande eller upprättad handling.

## Verktyg i ordning
1. AI:n analyserar handlingen vid klassning
2. Sök efter befintligt ärende
3. Koppla till befintligt ärende, skapa nytt eller samlingsärende

## Regler
- Datamodell: Ärende → Handling → Fil
- Koppla till befintligt ärende om möjligt
- Skapa nytt ärende om ingen match
- Samlingsärende för relaterade handlingar
- Ärende för begäran: separera begäran från underlagshandlingar

## Specialfall
- Många handlingar om samma ämne: samlingsärende
- Begäran om allmän handling: separat ärende (P2)
- GDPR-begäran: separat ärende (P8)
- Ej allmän handling: ingen ärendekoppling (karantän)
- Osäker ärendekoppling: eskalera till Admin

## Mallar
- Inga mallar behövs.

## Taggar
Använd bara godkända taggar och ange slug, till exempel `tagg_satt(handling_id, ["begaran-om-allman-handling"])`.
Sätt taggar på varje handling i ärendet, inte bara på ärendet.
- facett `dokumenttyp`: hämta med `tagg_lista(facett="dokumenttyp")`
- facett `amne`: hämta med `tagg_lista(facett="amne")`
- facett `verksamhet`: hämta med `tagg_lista(facett="verksamhet")`

## Rätt och fel
- **Rätt:** Koppla begäran till ärende 1234, protokoll till ärende 5678
- **Fel:** Koppla allt till samma ärende
- **Rätt:** Skapa nytt ärende för ny sakfråga
- **Fel:** Ignorera befintligt ärende
- **Rätt:** Samlingsärende för 10 relaterade mejl
- **Fel:** 10 separata ärenden för samma sak
- **Rätt:** Begäran kopplad till separat ärende (P2)
- **Fel:** Begäran kopplad till fel ärende
- **Rätt:** GDPR-begäran kopplad till separat ärende (P8)
- **Fel:** GDPR-begäran kopplad till fel ärende
- **Rätt:** Ej-allmän handling i karantän
- **Fel:** Ej-allmän handling kopplad till ärende

## Stoppa och eskalera
- Osäker ärendekoppling
- Många orelaterade handlingar i samma ärende
- Ärende med över 100 handlingar

## Lagstöd
- SL 29 kap. 16 a § (rimlig tid)
- Design: Datamodell, P1
