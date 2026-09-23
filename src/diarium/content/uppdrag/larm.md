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
- Delgivning: notifiera jurist
- Flertalet larm om samma elev: samla i samlingsärende
- Larm utan åtgärd inom 24h: eskalera

## Mallar
- `notis_larm_hot`
- `notis_larm_vald`
- `notis_larm_krankning`
- `notis_larm_oro`

## Taggar
- larm: hot
- larm: vald
- larm: krankning
- larm: oro

## Rätt och fel
- **Rätt:** Notifiera rektor med tagg larm:hot, beskrivning utan detaljer
- **Fel:** Skriv "elev hotar lärare" i beskrivning
- **Rätt:** Tagga med larm:krankning + 6 kap. 10 § SL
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
