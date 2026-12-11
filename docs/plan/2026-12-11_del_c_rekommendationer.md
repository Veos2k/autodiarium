# Del C: de sista rekommendationerna från säkerhetsgranskningen pass 03

Beslut av användaren 2026-12-11: "do as you recommended on the other items, then commit and tag for release". Alla
punkter görs med alternativ (a) i rapporten. Ordning: 95, 17, 30, 11/12, 10/34/39.

Gemensam regel för 10, 34 och 39: **en människa godkänner varje kopia som AI-stödet har tvättat eller svärtat, innan
någon annan ser den.** AI-stödets lista över namn kan vara tom eller fel.

## Status

| Punkt | Vad | Status |
|---|---|---|
| 95 | Utlämningslänkar sparas som sha256 | Klar |
| 17 | Datum från ett vidarebefordrat mejl | Klar |
| 30 | Kö till AI-stödet för sidor utan inloggning | Klar |
| 11/12 | Delegationsbeslut som gäller från en senare dag | Klar |
| 10 | Öppna diariet: registratorn godkänner den svärtade kopian | Klar |
| 34 | Anonyma elevärenden: en person godkänner kopian | Klar |
| 39 | Klagomål: registratorn godkänner den tvättade texten | Klar |

## 95. Utlämningslänkar

- `utlamning_lank.token` är sha256 av länkens kod. En migrering byter äldre rader.
- Länken visas en gång, när den görs: knappen **Visa svaret med länken** (`POST /api/begaran/{id}/ny-lank`, `visa=svar`).
  Den förra länken slutar då gälla.
- Brevet med länken skrivs ut med `POST /api/begaran/{id}/brev.pdf`. `GET` ger 409 när brevet behöver länken.
- Begränsning: ett klick till för registratorn.

## 17. Datum från ett vidarebefordrat mejl

- Datumet i det vidarebefordrade mejlet gäller bara när avsändaren är en aktiv användare i diariet.
  Annars `datum_osaker = 1`. Regeln "samma domän som mottagaren" är borttagen (ändrar D2 i
  `2026-11-15_huvudmannens_ansvar.md`).
- Begränsning: ett mejl som inte är vidarebefordrat, och en .eml som läggs in för hand, får datumet i mejlets Date.

## 30. Kö till AI-stödet

- Sidorna utan inloggning (`api.OPPNA_SIDOR`) delar AI-stödet två åt gången per process: en fråga körs, en väntar.
  En tredje får 429 "AI-stödet är upptaget" (`agent.oppen_plats`, `AiUpptagen`). Personalen och bakgrundsjobben
  står aldrig i kön.
- Begränsning: gäller per process. Testet över HTTP anropar inte modellen.

## 11/12. Delegationsbeslut från en senare dag

- Ett beslut som registreras före `galler_fran` får status `VANTAR`. Det gamla beslutet och `far_besluta` gäller tills
  dess. `diarium-watch` sätter beslutet i kraft samma dag (`delegation.aktivera_vantande`, ungefär var 30:e sekund).
  Loggen visar SYSTEM.
- Ett nyare registrerat beslut ersätter ett väntande (`UPPHORD`).
- Begränsning: den som slutar eller byter roll innan beslutet börjar gälla får ingen rätt den dagen.
- Demons beslut gäller från 2026-12-01 (dagen det skrevs under).

## 10. Öppna diariet

- `/oppet/filer/…` visar en fil först när registratorn har läst de svärtade kopiorna på
  `/handlingar/{id}/oppet-kopia` och godkänt dem. Godkännandet är bundet till `bladdra.publik_summa`: filerna och det
  som svärtas (avsändare, mottagare, upprättad av). Ändras något, gäller det inte längre.
- Revisorns förhandsvisning och registratorns sida använder kopian utan godkännande (`svart_kopia`).
- Står något kvar i texten som pekar ut någon, använder registratorn maskning eller sekretess. Det finns ingen ruta för
  att ta bort ord här.
- Begränsning: handlingar som redan visades i portalen visar inga filer förrän de är godkända. Raden på Idag gör en
  kontroll per handling.

## 34. Anonyma elevärenden

- Huvudmannen och revisorn ser kopian först när en person har godkänt den (`arende.anonym_godkand_at`). Den som
  ansvarade för ärendet godkänner. Var ingen aktiv användare ansvarig, gör rektorn det.
- Sidan `/eht/arenden/{id}/anonym-kopia` visar kopian som huvudmannen ser den. Där kan man ta bort fler ord. Då är
  kopian inte godkänd, och den ska läsas igen.
- En ny anonymisering tar bort godkännandet.

## 39. Klagomål

- Styrelsen ser den tvättade texten först när registratorn har godkänt den (nyckeln `"g"` i `klagomal.anonym`), på
  ärendets sida (`#klagomal-tvatt`). Att ta bort ord gäller alla delar; delar som ändras ska godkännas igen.
- Underlaget görs när texten är godkänd, om rektorns yttrande redan finns.
- Raden på Idag gäller också avslutade klagomål.

## Kvar att göra (förslag, inte beslutat)

- `huvudman_ansvar.anonymisera` (styrelsens egna ärenden) har inget godkännande än.
