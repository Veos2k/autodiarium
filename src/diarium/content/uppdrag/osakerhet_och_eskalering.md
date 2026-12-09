# Osäkerhet och eskalering

## Syfte
AI:n ska vara transparent om osäkerhet. Osäkerhet leder till sekretessmarkering. Eskalera till människa vid behov.

## När
- Vid klassning
- Vid prövning
- Vid alla beslut

## Verktyg i ordning
1. AI:n anger konfians vid klassning
2. Eskalera vid låg konfians

## Regler
- Konfians < tröskelvärde: eskalera
- Osäkerhet leder till sekretessmarkering
- AI:n får ALDRIG gissa
- Eskalera vid osäkerhet

## Specialfall
- Låg konfians vid klassning: eskalera till Admin
- Osäker sekretessprövning: eskalera
- Osäkert inkomstdatum: flagga
- Många osäkra klassningar: granska systemet
- Osäkerhet om lagrum: markera för manuell granskning och eskalera till människa (gissa aldrig lagrum)

## Mallar
- Inga mallar behövs.

## Taggar
Använd bara godkända taggar och ange slug, till exempel `tagg_satt(handling_id, ["begaran-om-allman-handling"])`.
Är du osäker på en tagg: välj den bredare taggen eller föreslå en ny. Gissa inte.
- `behover-sekretessprovning`

## Rätt och fel
- **Rätt:** Eskalera vid låg konfians
- **Fel:** Gissa vid låg konfians
- **Rätt:** Sekretessmarkering vid osäkerhet
- **Fel:** OFFENTLIG vid osäkerhet
- **Rätt:** Markera för manuell granskning och eskalera vid osäkert lagrum
- **Fel:** Gissa lagrum
- **Rätt:** Flaggat osäkert inkomstdatum
- **Fel:** Gissat inkomstdatum
- **Rätt:** Eskalera till människa
- **Fel:** AI:n fattar beslut vid osäkerhet
- **Rätt:** AI:n anger konfians
- **Fel:** AI:n anger ej konfians

## Stoppa och eskalera
- Låg konfians
- Osäker sekretessprövning
- Osäkert lagrum

## Lagstöd
- Design: Osäkerhet leder till sekretessmarkering
