# Nyckelstatus för kopior, AI-bedömningen av namngivna elever, och att hålla isär hemligt och öppet (plan, 2026-12-11)

Bakgrund: frågorna efter den skannade händelserapporten i demons begäran 3 (2026-12-11).

1. En ny demodatabas får en ny nyckel (`kopia-nyckel`). Då vägras alla äldre kopior vid återläsning, men listan över
   kopior visar dem ändå som hela. Samma sak händer en skola som förlorar servern och nyckeln.
2. AI-stödet bedömde rapporten (en namngiven elev knuffade en annan, skrubbsår, personalen pratade med eleven) som
   Offentlig. Det följde våra egna regler: ett tillbud med lätt skada var INGET, och ett tillbud var inte en kränkning.
   När handlingen lades till i en begäran om en kränkningsutredning prövades den inte igen, eftersom nattens prövning
   redan hade körts.
3. En registrator på en skola berättade att de skriver handlingar så att de hemliga delarna är lätta att skilja ut. Det
   gör det snabbare att svara på en begäran.

Användaren 2026-12-11: "implement 1.1 and plan/evaluate 1.2 and 1.3", "i confirm that you can go ahead with the
suggested changes" (del 2), och om del 3: "do what you think is best for our school. remember that ease of use,
simplicity and legal compliance is the design philosophy, and ofc automation. Remember to explain why we are doing it
in this way".

Inte juridisk rådgivning. Tolkningen av OSL nedan är ett förslag som skolan själv ansvarar för.

## Del 1. Visa om en kopia går att kontrollera med serverns nyckel

| # | Regel | Test |
|---|---|---|
| N1 | När en kopia tas sparas ett id för nyckeln i kopians `KONTROLL.json` (`nyckel_id`: de första 16 tecknen av sha256 över en fast text och nyckeln). Id:t avslöjar inte nyckeln. Inga nya filer i kopian. | `test_n1_kopian_far_nyckel_id_som_inte_avslojar_nyckeln` |
| N2 | Listan över kopior på sidan Säkerhetskopia visar för varje kopia i huset: "Signerad här", "Annan nyckel" (vägras vid återläsning), "Inte signerad" (vägras), eller "Signerad" för kopior tagna före N1 (nyckeln prövas när kopian läses in). Det kostar bara att läsa `KONTROLL.json`: inga filer räknas om. | `test_n2_listan_visar_nyckelstatus` |
| N3 | Är den senaste kopian i huset gjord med en annan nyckel eller inte signerad, får systemadministratören en punkt på Idag. Då går den inte att läsa tillbaka här. | `test_n3_idag_varnar_nar_senaste_kopian_har_annan_nyckel` |

Varför bara id:t och inte en full kontroll i listan: en full kontroll läser varje fil i kopian (många GB på en skola).
Idag och listan ska laddas snabbt. Den fulla kontrollen görs ändå vid varje återläsning och vid veckans provläsning.

### Utvärdering av 1.2 (publik nyckel) och 1.3 (lista med betrodda nycklar)

**1.2 Signera med ett nyckelpar (Ed25519) i stället för en hemlig nyckel (HMAC).** Servern behåller den privata
nyckeln. För att kontrollera en kopia räcker den publika nyckeln, och den är inte hemlig.

- Vinst: skolan kan spara den publika nyckeln var som helst (utskriven i pärmen, i ett mejl, i styrelsens
  beslutsunderlag). Försvinner servern går kopiorna ändå att kontrollera på en ny server. I dag måste den hemliga
  nyckeln sparas lika säkert som backupnyckeln, och glömmer någon det finns bara `--godta-osignerad` kvar. Den flaggan
  stänger av skyddet just när det behövs, till exempel efter ett utpressningsvirus.
- Samma skydd i övrigt: den som tar över en igång server kan signera med båda metoderna. Skyddet gäller den som bara
  kan skriva i mappen med kopior.
- Kostnad: `cryptography` blir ett direkt beroende (det finns redan i miljön via `mcp[crypto]`). Ungefär en dags arbete
  med test. Kopior signerade med HMAC behöver kunna kontrolleras under en övergång (högst 90 dagar, så länge kopior
  sparas), och sedan tas HMAC-vägen bort.

**1.3 En mapp med betrodda publika nycklar bredvid databasen** (`betrodda-nycklar/`). En kopia godtas om den är
signerad med serverns egen nyckel eller med någon nyckel i mappen.

- Vinst: efter ett nyckelbyte, en flytt till ny server eller en ny demo läggs den gamla publika nyckeln i mappen.
  Gamla kopior går då att läsa in utan att skyddet stängs av.
- Krav: nycklar läggs i mappen bara på servern, av den som administrerar den. Aldrig med en knapp på webbsidan: då
  skulle den som tar över ett konto kunna lägga till sin egen nyckel och sedan plantera en kopia.
- Med HMAC skulle 1.3 betyda fler hemliga nycklar att skydda. Därför bara tillsammans med 1.2.

**Rekommendation:** gör 1.2 och 1.3 tillsammans, som en egen ändring, innan någon skola tar systemet i drift med
riktiga kopior. Till dess räcker N1–N3: felet syns på Idag och i listan i stället för först vid en återläsning.
För demon räcker det att tömma mappen för kopior vid en ny demo (`docs/ATERSTALL.md`), som i dag.

### 1.2 och 1.3 gjorda (beslut av användaren 2026-12-12: "do everything you suggest")

| # | Regel | Test |
|---|---|---|
| E1 | Kopior och exporter signeras med Ed25519. Den privata nyckeln är filen `kopia-signeringsnyckel` bredvid databasen (skapas när den behövs, läsbar bara för ägaren, aldrig i en kopia). `SIGNATUR` är `ed25519 <publik nyckel> <signatur>`. En kopia godtas om nyckeln är serverns egen eller finns i mappen `betrodda-nycklar` bredvid databasen, och signaturen stämmer. Den publika nyckeln i filen gör inte kopian betrodd. | `test_e1_*` i `tests/test_betrodda_nycklar.py`, `test_s1`–`test_s5` |
| E2 | Övergång: en kopia med den gamla HMAC-signaturen kontrolleras med `kopia-nyckel` om den filen finns. Saknas den vägras kopian med ett fel som säger vad som går att göra. HMAC-vägen tas bort när inga sådana kopior finns kvar (efter 2027-03-13). | `test_e2_gammal_hmac_kopia_godtas_under_overgangen` |
| E3 | Sidan Säkerhetskopia visar serverns publika nyckel och nycklarna i `betrodda-nycklar`, bara som visning. Ingen knapp eller form lägger till en nyckel. Listan visar "Betrodd nyckel" för en kopia signerad med en betrodd nyckel. | `test_e3_sidan_visar_nycklarna_men_kan_inte_lagga_till` |
| E4 | `diarium-sakerhetskopia --publik-nyckel` skriver ut den publika nyckeln, så att skolan kan spara den när servern sätts upp. | `test_e4_kommandoraden_skriver_ut_publika_nyckeln` |

N1 ändrades: `nyckel_id` i `KONTROLL.json` behövs inte längre, eftersom `SIGNATUR` har den publika nyckeln. Listan och
Idag (N2, N3) läser den i stället. `--godta-osignerad` finns kvar som en sista utväg, men behövs inte längre när servern
går förlorad: den gamla publika nyckeln läggs i `betrodda-nycklar`.

## Del 2. AI-bedömningen när en namngiven elev pekas ut

| # | Regel | Test |
|---|---|---|
| A1 | Granskningens instruktion (`GRANSKNING_SYSTEM` i `agent.py`): en namngiven eller identifierbar elev som enligt handlingen har slagit, knuffat, sparkat, hotat eller kränkt en annan elev, eller som personalen har pratat med eller tillrättavisat för det, är KRANKNING_DISCIPLIN_ELEVSTOD med men VISST, hur liten skadan än är. En elev som ramlar eller skadar sig själv utan att någon annan pekas ut är fortfarande INGET. | Provbänken `tools/granskning_prov/kor.py` med den skannade rapporten (se Resultat) |
| A2 | När en person lägger till en handling i en begäran prövas känsligheten alltid på nytt, också när nattens prövning inte hittade något. Prövningen får begärans text som sammanhang. | `test_a2_tillagd_handling_provas_igen_med_begaran_som_sammanhang` |
| A3 | Samma sak när AI-stödet självt föreslår handlingar till en begäran: de valda handlingarna utan lagrum prövas med begärans text som sammanhang. | `test_a3_ai_valda_handlingar_provas_med_begaran_som_sammanhang` |

Varför A1: 23 kap. 2 § andra stycket OSL gäller bland annat "ärende om tillrättaförande av elev". Regeringsrätten har
bedömt en anmälan om mobbning, där eleverna som pekades ut fick samtal, som ett sådant ärende (RÅ 1997 ref. 26, se
elevhalsan.se). Det som är känsligt är att en namngiven elev pekas ut och tillrättavisas, inte skadan. En vanlig olycka
ska fortsatt vara offentlig (användaren 2026-10-23: en stukning efter en halkolycka ska inte markeras).

Varför A2 och A3: samma handling kan vara harmlös ensam men känslig i en begärans sammanhang, till exempel när begäran
gäller en kränkningsutredning. Prövningen kostar en fråga till AI-stödet per handling utan lagrum. Det är litet mot
risken att lämna ut en annan elevs namn. Beslutsfattaren avgör alltid.

## Del 3. Hålla isär hemligt och öppet

Stora organisationer gör det på tre nivåer (källor i svaret till användaren 2026-12-11):

1. Diariets rad: ärendemening och beskrivning utan namn (OSL 5 kap. 2 §). W3D3, Public 360 och flera kommuner har en
   regel om det.
2. Handlingen märks med lagrum (OSL 5 kap. 5 §).
3. Handlingen skrivs i två delar: en öppen huvuddel och en bilaga med namn och känsliga uppgifter (domstolarnas
   partsbilaga, Försvarsmakten, Stockholms stads blankett där sidan till registratorn har "A slog B" i stället för
   namn, Eslöv som lägger hemliga punkter sist i protokollet).

Vad Autodiarium gör, och varför:

- Nivå 1 finns redan: diariets rader för anmälningar från Personalportalen har inga elevnamn (`eht.anmal_skapa`).
- Nivå 3 sker när handlingen lämnas ut, inte när den skrivs. Den som skriver ska inte behöva tänka på sekretess.
  Användaren 2026-10-24: "väldigt få anmäler något om det ser avancerat och svårt ut". Att be personalen skriva
  "elev A" och lägga namnen i en bilaga skulle göra anmälan svårare, och det glöms ändå bort ibland. I stället:
  - personalen väljer eleverna ur registret (finns sedan 2026-11-01), så namnen är kända;
  - AI-stödet prövar varje handling i begärans sammanhang (A2, A3) och föreslår rutor att maska, med den sökandes
    namn som underlag (den sökandes eget barn maskas inte);
  - beslutsfattaren godkänner eller ändrar förslaget.
- Den del som är lätt att automatisera görs ändå i handlingen (D1 nedan): namnen som valdes ur registret står sist,
  som en egen bilaga, som Eslöv och domstolarna gör.
- Nivå 2 (märkning på varje sida) görs inte nu. Diariet visar redan sekretessmarkeringen på handlingen och i
  begäran, och en märkning i PDF:en skulle bli fel när bedömningen ändras.

| # | Regel | Test |
|---|---|---|
| D1 | I PDF:en för en anmälan från Personalportalen står personerna som valdes ur registret sist, under rubriken "Bilaga: berörda personer". Anmälarens egna ord står först. | `test_d1_berorda_personer_star_sist_som_bilaga` |

## Status

| Del | Status |
|---|---|
| N1–N3 | Klart 2026-12-11. |
| 1.2, 1.3 | Klart 2026-12-12 (E1–E4). |
| A1–A3 | Klart 2026-12-11. |
| D1 | Klart 2026-12-11. Gäller nya anmälningar; gamla PDF:er ändras inte. |

## Resultat A1 (lokala modellen, 2026-12-11)

Provfallet finns i `tools/granskning_prov/namngiven_elev.py`.

| Fall | Före A1 | Efter A1 |
|---|---|---|
| Den skannade rapporten (Noah knuffade Elsa), utan begäran | 2 av 3 gav OSL 23:2 st.2, 1 gav inget (som i demon) | 3 av 3 gav OSL 23:2 st.2 |
| Samma, med begäran 3 som sammanhang (A2) | | 3 av 3 gav OSL 23:2 st.2 |
| En elev ramlar från gungan, ingen annan inblandad | | 3 av 3 gav inget (som det ska) |
