# Vem markerar ett klagomål som klart, och sökgränsen på anmälan (2026-11-21)

Användaren 2026-11-21, efter granskningen av PR #5–#10:
- "1. yes": revisorns stickprov ska inte ta med makulerade handlingar (byggt i PR #5).
- "2. yes": sökningen i skolregistret när man anmäler ska räknas per person, inte per dator.
- "5.": ska ett klagomål, eller en sorts klagomål, hanteras av rektorn enligt reglerna, är rektorn den enda som kan
  markera det som åtgärdat. Klagomål till styrelsen markeras som klara av styrelsen (huvudmannen).

Det ersätter "Alla tre får föra in den" i K2 (`2026-11-15_huvudmannens_ansvar.md`) och B4 (`2026-11-11_granskning_sondag_till_onsdag.md`)
för rektorns återrapport. Valen om hur det byggs är seniorens (beslut: den här planen).

## Klagomål

Reglerna i systemet (K7–K9 i `2026-11-16_styrelsens_sidor.md`, skollagen 4 kap. 7 och 8 §§): ett klagomål till skolan
hanterar rektorn enligt huvudmannens rutin. I ett klagomål till huvudmannen är det rektorn som åtgärdar en brist och
återrapporterar, och styrelsen som bedömer och avslutar.

| # | Regel |
|---|---|
| KR1 | **Klagomål till skolan** (`KLAGOMAL_SKOLA`): rektorns två uppgifter (bekräfta, utreda och svara; `SKOLA_BEKRAFTA`, `SKOLA_SVARA`) markeras som gjorda bara av rektorn (BESLUTSFATTARE). Registratorn och elevhälsan får 403 och ser ingen knapp *Markera som gjord*. Ärendet avslutas först när uppgifterna är gjorda (K12), så det är rektorn som säger att klagomålet är åtgärdat |
| KR2 | **Klagomål till huvudmannen**: rektorns återrapport (steget *Åtgärda och återrapportera*, `atgardad`) görs av rektorn (BESLUTSFATTARE), eller av registratorn som för in den åt rektorn, till exempel när den kom på papper (användaren 2026-11-21, andra beskedet). Styrelsen får 403 och ser inget formulär |
| KR3 | **Klagomål till huvudmannen avslutas av styrelsen.** Det sista steget är *Avsluta klagomålet* (styrelsens). Det står i tidslinjen och i styrelsens Att göra när inget hindrar (beslut, besked, och en brist åtgärdad och bedömd). Styrelsen avslutar på klagomålets sida (`POST /api/klagomal/{id}/steg`, `steg=avsluta`). Registratorn får föra in det åt styrelsen, som styrelsens andra steg (B4, HB2: styrelsen beslutar ofta på ett sammanträde). Rektorn och elevhälsan får 403, också på `/api/arenden/{id}/avsluta`, och ser ingen knapp |

## Revisorns stickprov

| # | Regel |
|---|---|
| KR4 | Makulerade handlingar är inte med i revisorns stickprov (`/granskning`, `/granskning/export`). Det står i revisorns handbok |

## Sökningen i skolregistret när man anmäler

| # | Regel |
|---|---|
| KR5 | `/anmal/bekrafta/{token}/personer`: högst 60 sökningar i timmen per person, räknat på den verifierade e-postadressen i länken, inte på datorns adress. Delar all personal en adress utåt räknas var och en för sig. Fler ger 429. En länk som inte gäller ger 404 som förut |

Test: `tests/test_klagomal_kr.py` (röda före ändringen), via HTTP med de roller som inte får.

## Läget

- 2026-11-21 kväll: planen skriven.
- 2026-11-21 kväll: KR1–KR5 byggda. `tests/test_klagomal_kr.py` (5 test, röda före), fem äldre test ändrade medvetet
  (registratorn och rektorn gjorde steg som nu är någon annans). full222: 2153 gröna. Förslag, inte beslutat: att
  registratorn får avsluta åt styrelsen (som B4/HB2).
- 2026-11-21 kväll: användaren: registratorn får skriva rektorns återrapport. KR2 ändrad; styrelsen får fortfarande 403.
