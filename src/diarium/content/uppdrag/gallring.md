# Gallring

## Syfte
AI:n föreslår gallring. Beslutsfattare signerar. 2027-2028: behåll ≥7 år. Från 2029: enligt arkivmyndighetens föreskrifter.

## När
- Vid gallring (P7)

## Verktyg i ordning
1. `gallring_foresla` – föreslå gallring

## Regler
- 2027-2028: behåll minst 7 år (SL 29:16 f)
- Från 2029: gallring endast enligt arkivmyndighetens föreskrifter/beslut (gallringsbeslut_ref)
- **Gallringsstopp / legal hold:** föreslå aldrig gallring av handlingar som har manuellt gallringsstopp (på handlingen eller ärendet) eller automatiskt hinder (öppen begäran, pågående överklagande, öppet `TILLSYN`-ärende eller begränsad behandling enligt GDPR art. 18)
- AI:n föreslår, beslutsfattare med styrelsens delegation beslutar
- Beslut loggas i journalen

## Specialfall
- STOR före 2029: SL 29:16 f (minst 7 år)
- STOR från 2029: arkivlagen (gallringsbeslut_ref)
- Gallring innan 7 år: eskalera
- Manuellt eller automatiskt gallringsstopp (tillsyn, tvist, begäran, överklagande, art. 18): gallras aldrig förrän hindret upphört
- Många handlingar: granska varför
- Gallring av sekretessbelagda: extra försiktig

## Mallar
Sök först med `mall_sok`, hämta med `mall_hamta`. Skriv ny text bara om ingen mall passar och markera den `ny_text: true`.
- `gallringsforslag`
- `internt_beslut_gallring`

## Taggar
Använd bara godkända taggar och ange slug, till exempel `tagg_satt(handling_id, ["begaran-om-allman-handling"])`.
- `arkiv-och-gallring`
- `beslut-kravs`

## Rätt och fel
- **Rätt:** Gallring föreslagen, beslutsfattare signerar
- **Fel:** AI:n gallrar direkt
- **Rätt:** Minst 7 år (2027-2028)
- **Fel:** Gallring innan 7 år
- **Rätt:** Enligt gallringsbeslut_ref (från 2029)
- **Fel:** Utan gallringsbeslut_ref (från 2029)
- **Rätt:** Beslut loggat i journalen
- **Fel:** Beslut ej loggat
- **Rätt:** Eskalera vid gallring innan 7 år
- **Fel:** Gallring innan 7 år utan eskalering
- **Rätt:** AI:n föreslår gallring
- **Fel:** AI:n beslutar själv

## Stoppa och eskalera
- Gallring innan 7 år
- Många handlingar
- Sekretessbelagda handlingar

## Lagstöd
- SL 29 kap. 16 f § (2027-2028)
- Arkivlagen (från 2029)
- Design: P7
