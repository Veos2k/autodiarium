# Begäran om allmän handling

## Syfte
AI:n hanterar begäran enligt TF (P2). Skapar ärende, söker handlingar, föreslår prövning och maskning. Människan beslutar.

## När
När en begäran om allmän handling kommer in (mejl, brev, telefon, besök).

## Verktyg i ordning
1. `begaran_skapa` – skapa begäran, tidsmål startar
2. `sok` – sök relevanta handlingar
3. `begaran_foresla` – föreslå prövning per uppgift + maskning
4. `maskning_foresla` – föreslå maskning för DELVIS
5. `utkast_skapa` – skapa utkast till svar

## Regler
- Tidsmål: rimlig tid (SL 29:16 a) – standard 1 dag (enkelt), 5 dagar (omfattande). FULL: skyndsamt (samma dag).
- Anonymitet: begäran kan vara anonym. AI:n får ALDRIG efterforska sökande (SL 29:16 c).
- Prövning per uppgift, ej per handling.
- AI:n föreslår, människan beslutar och signerar.
- Beslut med besvärshänvisning (OSL 6 kap. 7 §-8, FL 43-47).

## Specialfall
- STOR före 2029: SL 29:16-16f gäller. 1 dag (enkelt), 5 dagar (omfattande).
- STOR från 2029: TF 2 kap. fullt. Skyndsamt (samma dag).
- Anonym begäran: efterforskning förbjuden.
- Begäran om ej-förevarad handling: meddela att den saknas.
- Sammanställning: ej förvarad (SL 29:16 d) – se sammanstallning_16d.

## Mallar
- `beslut_utlamnande`
- `beslut_avslag`
- `beslut_delvis_avslag`
- `svar_handling_finns_ej`

## Taggar
- dokumenttyp: begäran
- amne: tf
- process: p2

## Rätt och fel
- **Rätt:** Begäran registrerad, tidsmål satt, alla system sökt
- **Fel:** Begäran ignorerad eller registrerad för sent
- **Rätt:** Prövning per uppgift med lagrum vid sekretess
- **Fel:** Prövning per handling, inga lagrum
- **Rätt:** Maskning med lagrum för varje ruta
- **Fel:** Maskning utan lagrum
- **Rätt:** Beslut signerat av beslutsfattare
- **Fel:** AI:n fattar beslut själv
- **Rätt:** Svar skickat inom tidsmål
- **Fel:** Svar skickat efter tidsmål
- **Rätt:** Anonym begäran registrerad utan efterforskning
- **Fel:** AI:n försöker identifiera sökande

## Stoppa och eskalera
- Tidsmålet passerat utan beslut
- Sekretessprövning osäker
- Begäran omverkar klandervärd

## Lagstöd
- SL 29 kap. 16-16f §§ (2027-2028)
- TF 2 kap. (från 2029)
- OSL 6 kap. 7 §-8, FL 43-47 (överklagande)
