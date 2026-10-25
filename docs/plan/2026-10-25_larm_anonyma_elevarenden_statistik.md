# Larm vid registreringen, anonyma elevärenden för huvudman och revisor, statistiksidan (2026-10-25)

Användarens önskemål 2026-10-25 (efter natten H1–H10, [förra planen](2026-10-24_natt_huvudman_larm.md)).

## Lagen (kontrollerad 2026-10-25)

Skollagen 6 kap. 10 § i lydelse från 1 augusti 2026 (prop. 2025/26:196, Skolverket): personalen informerar rektorn om
*allvarlig eller upprepad* kränkning mellan elever, och om *all* kränkning från någon i personalen. En rektor som får
sådan information anmäler den till huvudmannen. Användaren: rektorn och huvudmannen får notiser bara när lagen kräver
det, och alltid när Larm har markerats vid registreringen.

## Punkter

- [ ] K1 Larm flyttas till registreringen: en kryssruta Larm (med skäl) i Nytt elevärende. Rutan Larma på
  elevärendet och vägen `POST /api/eht/arenden/{id}/larm` tas bort. Ett larm ger rektorn notisen (märkt Larm) och
  huvudmannen ett larm (notis och mejl med bara länk). Elevärendet visar en symbol i rutan Anmälan till huvudmannen.
- [ ] K2 Notiser bara när lagen kräver det: `arende.allvar` (Vad gäller det?) sätts vid registreringen, av
  AI-stödets sortering av /anmal och av steget Dokumentera. Rektorns notis och steget Anmäl till huvudmannen bara om
  allvarlig, upprepad, av personal, eller larm. Användarens svar 7: en kränkning från ett larmat mejl ger rektorn notisen.
- [ ] K3 Elevlistan i elevhälsan: "Ingen elev än" blir ett streck i samma stil som elevernas namn.
- [ ] K4 Anonyma elevärenden: när ett elevärende avslutas anonymiseras det (koden byter namn mot Elev A, Personal A;
  AI-stödet hittar fler namn, koden byter ut dem; utan AI-svar väntar anonymiseringen). Huvudmannen och revisorn
  ser då hela ärendet anonymiserat (`/elevarenden/{id}`). Innan dess: en egen lista med bara ärendenummer, rubrik
  (utan klass och namn) och datum. Revisorn hittar inte elevärenden eller deras handlingar i Sök, Bläddra eller
  CSV, och kommer inte åt ärendet, handlingarna eller filerna direkt.
- [ ] K5 Statistiksidan: veckor heter v. 42 (inte W42); x-axelns texter flyter inte ihop; bättre utseende.
  Kontrolleras visuellt.
- [ ] K6 Skadegörelseärendena tas bort ur demodatan (svar 5).

## Frågor

(fylls i)

## Logg

