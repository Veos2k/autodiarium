# Upprättade handlingar och avslut

## Syfte
Hantera upprättade handlingar (P6) och ärendeavslut.

## När
- Vid upprättad handling (svar, beslut, utkast som skickats)
- När ärende ska avslutas

## Verktyg i ordning
1. AI:n registrerar upprättad handling (BCC till arkiv@ eller uppladdning)
2. Admin avslutar ärende via UI

## Regler
- Upprättad handling: registreras direkt, kopplas till ärende
- Ärendeavslut: bara en människa avslutar och återöppnar ärenden, aldrig AI:n
- Avsluta ärende när begäran är hanterad

## Specialfall
- Upprättad handling utan ärende: skapa ärende
- Ärende med öppna underärenden: avsluta först underärenden
- Avslutat ärende återöppnas: Admin godkänner
- Upprättad handling med sekretess: markera korrekt
- Många avslutade ärenden återöppnas: granska varför
- Upprättad handling i fel ärende: flytta via rättelseprocess

## Mallar
- Inga mallar behövs.

## Taggar
Använd bara godkända taggar och ange slug, till exempel `tagg_satt(handling_id, ["begaran-om-allman-handling"])`.
- `beslut`
- `via-e-post`
- `endast-for-kannedom`

## Rätt och fel
- **Rätt:** Upprättad handling registrerad och kopplad till ärende
- **Fel:** Upprättad handling inte registrerad
- **Rätt:** Ärende avslutat när begäran hanterad
- **Fel:** Ärende ligger öppet i onödan
- **Rätt:** Admin återöppnar avslutat ärende vid behov
- **Fel:** AI:n återöppnar själv
- **Rätt:** Upprättad handling med sekretessmarkering
- **Fel:** Upprättad handling utan sekretessmarkering
- **Rätt:** Ärende med öppna underärenden: avsluta underärenden först
- **Fel:** Avsluta ärende med öppna underärenden
- **Rätt:** Avslutat ärende kan återöppnas
- **Fel:** Avslutat ärende kan inte återöppnas

## Stoppa och eskalera
- Många avslutade ärenden återöppnas
- Ärende med öppna underärenden ska avslutas

## Lagstöd
- SL 29 kap. 16 a § (rimlig tid)
- Design: P6
