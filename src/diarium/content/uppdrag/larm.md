# Larm

## Syfte
AI:n detekterar larmkriterier och notifierar rektor direkt. Larmen kräver snabb åtgärd.

## När
Vid klassning (P1) när AI:n identifierar larmkriterier.

## Verktyg i ordning
1. AI:n detekterar automatiskt vid klassning
2. Notifiering skickas till rektor via systemet

## Regler
- Larmkriterier: hot, våld, kränkande behandling (6 kap. 10 § SL), oro för barn, skyddad identitet, tillsyn, delgivning
- Notifiera rektor direkt
- Aldrig larmdetaljer i beskrivning
- Diariet ersätter aldrig skolans egna rutiner

## Specialfall
- Skyddad identitet: hantera extra försiktigt
- Tillsyn: notifiera även diariet
- Delgivning: notifiera beslutsfattaren
- Flertalet larm om samma elev: samla i samlingsärende
- Larm utan åtgärd inom 24h: eskalera

## Mallar
Sök först med `mall_sok`, hämta med `mall_hamta`. Skriv ny text bara om ingen mall passar och markera den `ny_text: true`.
- `notis_krankning`
- `notis_hot`
- `notis_vald`
- `notis_oro`
- `notis_skyddad_identitet`
- `notis_tillsyn`
- `notis_delgivning`

## Taggar
Använd bara godkända taggar och ange slug, till exempel `tagg_satt(handling_id, ["begaran-om-allman-handling"])`.
- `larm-krankning`
- `larm-hot`
- `larm-vald`
- `larm-oro-for-barn`
- `larm-tillsyn`
- `larm-delgivning`
- `larm-personuppgiftsincident`
- `larm-allvarlig-olycka`

## Rätt och fel
- **Rätt:** Notifiera rektor med tagg larm:hot, beskrivning utan detaljer
- **Fel:** Skriv "elev hotar lärare" i beskrivning
- **Rätt:** Tagga med `larm-krankning` + 6 kap. 10 § SL
- **Fel:** Ignorera larmkriterier
- **Rätt:** Eskalera om inget svar inom 24h
- **Fel:** Anta att larmet är hanterat utan bekräftelse
- **Rätt:** Tagga med larm:vald
- **Fel:** Tagga fel larmtyp
- **Rätt:** Tagga med larm:oro
- **Fel:** Missa larmkriterier
- **Rätt:** Notifiera direkt vid larm
- **Fel:** Vänta med notifiering

## Stoppa och eskalera
- Larm utan åtgärd inom 24h
- Upprepade larm om samma elev
- Skyddad identitet inblandad
- Tillsyn eller delgivning

## Lagstöd
- 6 kap. 10 § SL: Kränkande behandling
- Design: Larmkriterier
