# Komplett informationshanteringsplan (KlaSSa) och korrekt klassning av handlingstyp

**Datum:** 2026-12-06  
**Beslut:** beslut av användaren 2026-12-06 (9 KlaSSa-processer + komplett handlingstypslista med 7-årig uppsamlingsrad per process + genomförande av alla fyra delar K1–K4).

## Bakgrund och problem

Vid registrering av ett omhändertagande av föremål (`Handling 2026-0021-00108`) uppstod fyra samverkande fel:
1. `src/diarium/foremal.py` hårdkodade `process_kod = '3.1'`, lämnade `handlingstyp = NULL` och `bevaras_till = NULL`, och satte `allman_status = 'ALLMAN'` så att bakgrundsklassaren aldrig körde.
2. `src/diarium/content/ihp_handlingstyper.json` (46 typer i 6 processer) saknade centrala skoldomäner (disciplinära åtgärder/omhändertagande 5 kap., kränkande behandling 6 kap., klagomål 4 kap. 8 §, begäran om allmän handling, GDPR, tillsyn, tillbud i skola/fritidshem, ledighet, skolskjuts, rekrytering, MBL, upphandling, lokaler/brandskydd/IT) samt uppsamlingsrader med ändlig bevarandetid.
3. `ihp.tid()` returnerar `None` (*Bevaras för alltid*) när `handlingstyp` är tom i en process som innehåller minst en `Bevaras`-rad (vilket gällde alla 6 processer). Samtidigt sa `agent.py` till AI-klassaren att lämna `handlingstyp` tom om ingen exakt rad matchade.
4. Fråga AI (`chatt.py`) fick aldrig se processernas IHP-handlingstyper, kunde inte ändra `handlingstyp` via `andra_handling`, och förväxlade taggfacetten `dokumenttyp` (t.ex. taggen `rapport`) med IHP:ns handlingstyp och bevarandetid.

## Lagstöd (ur `docs/lagkallor/`)

- **29 kap. 16 e § skollagen** (`docs/lagkallor/skollag.txt`): Beskrivning av organisation/verksamhet, upplysningsansvarig, vanliga sekretessregler, regelbundet uppgiftsutbyte. Allmänna handlingar hålls ordnade under 2027–2028 (och från 2029 för mindre huvudmän). *"Allmänna handlingar som uppenbart är av ringa betydelse för verksamheten behöver dock inte hållas ordnade."*
- **29 kap. 16 f § skollagen** (`docs/lagkallor/skollag.txt`): *"ska bevara och vårda allmänna handlingar så att rätten att ta del av dem kan tillgodoses i minst sju år. Handlingarna får dock gallras tidigare i samma utsträckning som är föreskrivet för motsvarande kommunal verksamhet i den kommun där huvudmannens verksamhet bedrivs."*
- **2 a, 3 och 10 §§ arkivlagen** (`docs/lagkallor/arkivlag.txt`): Från 2029 gäller kommunala arkivregler för större huvudmän under kommunens arkivmyndighet. Huvudregeln är bevarande (3 §); gallring (10 §) kräver uttryckligt stöd i antagen informationshanteringsplan/gallringsbeslut.
- **Praxis (SKR KlaSSa & SKR/Riksarkivet *Bevara eller gallra*):** Kärnarkiv (~15–25 % av typerna) bevaras; löpande drift- och rutinhandlingar (~75–85 % av volymen) gallras efter ändlig tid. I standardmallen sätts `7 år` som lagligt golv med anmärkning om kortare SKR-praxis när kommunens gallringsbeslut angetts.

## Regler och delar som genomförs

### K1 — 9 KlaSSa-anpassade processer och komplett handlingstypslista
Behåll dagens koder (`3.1`–`3.5`, `9.9`) bakåtkompatibla och lägg till tre rena KlaSSa-processer utlyfta ur `9.9`:
- **`1.1` Ledning och styrning** (`REGISTRERAS`, 7 år): styrelseprotokoll/beslut, underlag till styrelsen, styrdokument/policyer, delegationsordning/beslut, systematiskt kvalitetsarbete (årsrapporter + löpande underlag), tillsyn (Skolinspektionen m.fl.), arkivbeskrivning/IHP/gallringsjournal, kallelser/föredragningslistor, mötesanteckningar, uppsamlingsrad (`7 år`).
- **`1.2` Offentlighet och dataskydd** (`REGISTRERAS`, 7 år): begäran om allmän handling – bifall/rutinutlämnande (`7 år`), avslag/maskningsbeslut & överklaganden (`Bevaras`), registerutdrag & GDPR-begäran (`7 år`), personuppgiftsincidenter – allvarliga/IMY (`Bevaras`) resp. mindre/interna (`7 år`), registerförteckning art. 30 (`Bevaras`), PUB-avtal (`10 år`), uppsamlingsrad (`7 år`).
- **`2.1` Lokaler och service** (`ORDNAS`, 7 år): ritningar/ombyggnader av bestående värde (`Bevaras`), hyres-/fastighetsavtal (`10 år`), brandskydd/SBA & skyddsronder (`7 år`), felanmälningar/underhåll (`7 år`), IT-system/behörigheter/drift (`7 år`), skolskjuts & skolmåltider (`7 år`), uppsamlingsrad (`7 år`).
- **`3.1` Undervisning** (`REGISTRERAS`, 7 år): befintliga 8 typer + ledighetsansökningar (`7 år`), modersmål/studiehandledning/prao (`7 år`), uppsamlingsrad (`7 år`).
- **`3.2` Trygghet och elevmiljö** (`REGISTRERAS`, 7 år; uppdaterat namn från *Växande och lärande*): befintliga 9 typer (inkl. *Tillbudsrapport i förskola* för bakåtkompatibilitet) + *Omhändertagande av föremål och enklare ordningsåtgärder (5 kap. skollagen)* (`7 år`), *Grövre disciplinära åtgärder (skriftlig varning, omplacering, avstängning, 5 kap. skollagen)* (`Bevaras`), *Klagomål mot utbildningen – allvarliga eller principiella (4 kap. 8 §)* (`Bevaras`), *Klagomål och synpunkter – rutinmässiga (4 kap. 8 §)* (`7 år`), *Tillbuds- och olycksfallsrapporter i skola och fritidshem – enklare* (`7 år`), *Allvarliga olycksfall och tillbud (anmälan till Arbetsmiljöverket)* (`Bevaras`), *Beslut om plats i fritidshem* (`10 år`), uppsamlingsrad (`7 år`).
- **`3.3` Elevhälsa** (`REGISTRERAS`, 10 år): befintliga journal-/åtgärds-/orosanmälnings-/EHT-typer + explicit *Kränkande behandling och trakasserier – anmälan, utredning och åtgärder (6 kap. skollagen)* (`Bevaras`), *Övriga löpande elevhälsohandlingar utan journalvärde* (`10 år`). Behåll *Olycksfalls- och incidentrapporter* eller förtydliga mot `3.2`; byt *Övrig elevhälsa* från `Bevaras` till `10 år` (eller ersätt med tydlig administrativ 10-årsrad så icke-journalhandlingar kan gallras).
- **`3.4` Personal** (`REGISTRERAS`, 7 år): befintliga 7 typer (med fortsatt tom schablonsekretess på offentliga HR-handlingar enligt `test_juridik_och_mallar.py`) + *Rekrytering och ansökningar* (`7 år`), *MBL-protokoll och kollektivavtal* (`Bevaras`), *Arbetsskador och allvarliga tillbud för personal (Arbetsmiljöverket)* (`Bevaras`), *APT, samverkan och löpande arbetsmiljöarbete* (`7 år`), uppsamlingsrad (`7 år`).
- **`3.5` Ekonomi** (`REGISTRERAS`, 10 år): befintliga 6 typer + *Budget, bokslut och årsredovisning* (`Bevaras`), *Upphandling, anbud och leverantörsavtal* (`10 år`), uppsamlingsrad (`7 år`).
- **`9.9` Övrigt** (`ORDNAS`, 7 år): enbart äkta övrigt och ringa betydelse (korrespondens av varaktig betydelse `Bevaras`, fotografier/film av betydelse `Bevaras`, korrespondens av tillfällig betydelse `7 år`/`RINGA`, handlingar av ringa betydelse `7 år`/`RINGA`, uppsamlingsrad `7 år`).

**Krav på migrering och bakåtkompatibilitet:**
- `db.init_db` lägger in `1.1`, `1.2`, `2.1` med `INSERT OR IGNORE` och uppdaterar `3.2`:s namn bara om det fortfarande är standardnamnet `Växande och lärande`.
- `taggar.json` kompletteras med process-taggar för `1.1`, `1.2`, `2.1` (befintliga slugs behålls).
- `ihp.typer(conn, kod)` faller tillbaka på `_typer_mall().get(kod, [])` om en nyskapad standardprocess (`1.1`, `1.2`, `2.1`) inte fanns när en äldre `GALLER`-plan signerades, utan att ändra en signerad plans egna typer för befintliga processer.
- `ihp._komplettera(plan)` lägger till saknade standardprocesser i utkast och läsvyer, sorterat på `kod`.

### K2 — Inbyggda flöden sätter rätt process, handlingstyp och `bevaras_till`
- `foremal.py`: `process_kod = "3.2"`, `handlingstyp = "Omhändertagande av föremål och enklare ordningsåtgärder (5 kap. skollagen)"`, `bevaras_till = berakna_bevaras_till(...)` (7 år) för både rapport-PDF och bilagor. `arende.process_kod` lämnas `None` så ärendet ärver handlingarnas 7-åriga gallringstid.
- `delegation.py`: `process_kod = "1.1"`, `handlingstyp = "Delegationsordning och delegationsbeslut"` (`Bevaras`).
- `styrdokument.py`: `ihp`/`arkivbeskrivning`/`arkivforteckning` → `1.1` + *Arkivbeskrivningar, arkivförteckningar och informationshanteringsplan* (`Bevaras`); `personuppgiftsbitradesavtal` → `1.2` + *Personuppgiftsbiträdesavtal (PUB) och dataskyddsavtal* (`10 år`); övriga styrdokument → `1.1` + *Styrdokument, policyer, reglementen och arbetsordningar* (`Bevaras`).
- `overklagande.py`: överklaganden, yttranden och domar → `1.2` + *Avslag, maskningsbeslut och överklaganden (begäran om allmän handling)* (`Bevaras`). `_upprattad` tar valfria `process_kod` och `handlingstyp`.
- `klagomal.py`: *Underlag till styrelsen* → `1.1` + *Underlag och rapporter till styrelsen* (`Bevaras`); *Styrelsens beslut i klagomål* → `1.1` + *Protokoll och beslut (styrelse, utskott, arbetsgrupper)* (`Bevaras`).
- `leverans.py`: fullmakt/bilagor i begäran → `1.2` + *Begäran om allmän handling – bifall och rutinutlämnande* (`7 år`) med beräknat `bevaras_till`.
- `service.py` (`begaran_besluta`): `process_kod = "1.2"` med `handlingstyp` satt efter utfall:
  - GDPR → *Registerutdrag och begäranden enligt GDPR* (`7 år`)
  - Avslag/delvis avslag/förbehåll → *Avslag, maskningsbeslut och överklaganden (begäran om allmän handling)* (`Bevaras`)
  - Fullt bifall / finns ej → *Begäran om allmän handling – bifall och rutinutlämnande* (`7 år`)

### K3 — Skarpare AI-klassning
- `katalog.PROCESS_REGLER` och `content/uppdrag/klassning.md` uppdateras för `1.1`, `1.2`, `2.1`, `3.2` (disciplinära åtgärder 5 kap. och klagomål 4:8) samt `3.3` (kränkande behandling 6 kap.).
- `agent.py` (systemprompten) förtydligar att AI:n ska välja processens *"Övriga löpande …"* (7 år / 10 år) för vanliga rutinhandlingar som saknar en specialiserad typ, och bara lämna `handlingstyp = ""` vid genuin osäkerhet om varaktigt arkivvärde.

### K4 — Rättad Fråga AI-chatt
- `chatt.handling_text()` tar med `handlingstyp` och `bevaras_till`.
- `chatt.py` skickar in varje process verkliga IHP-handlingstyper (med bevarandetid) i systemkontexten på en handlingssida.
- `andra_handling` får parametern `handlingstyp` (och `CHATT_FALT` utökas med `"handlingstyp"`), så Fråga AI kan föreslå ändring av både `process_kod` och `handlingstyp` med Ja/Nej-bekräftelse (inkl. omräknat `bevaras_till`).
- `content/chatt.md` får uttrycklig regel: *Taggar (även facett `dokumenttyp` som `rapport`) är bara sökord och styr aldrig `Typ av handling` (`handlingstyp`) eller bevarandetid/gallring — det styrs enbart av handlingstypen i informationshanteringsplanen.*

### K5 — Alla ogranskade handlingar klassas av AI-klassaren (beslut av användaren 2026-12-06)
- **Princip:** Ingen ogranskad handling från e-post, skanning, uppladdning, Personalingången (omhändertagande, klagomål, anmälningar, bilagor, kompletteringar, uppföljningar) eller tjänsteanteckning får smita förbi `inkorg_lista()`. Endast systemgenererade, redan färdiggranskade (`granskad_av IS NOT NULL`) styrdokument och beslut hoppar över AI-klassningen.
- `foremal.py`: lämna `process_kod = NULL`, `handlingstyp = NULL`, `bevaras_till = NULL` på PDF och bilagor (behåll `allman_status = 'ALLMAN'`, `riktning = 'UPPRATTAD'`, `kanal = 'PERSONALPORTAL'`, `upprattad_av`, neutral `beskrivning`, `sekretess_lagrum = '["OSL 23:2 st.2"]'`). Då plockar `inkorg_lista()` upp handlingen och bakgrunds-AI:n klassar process, handlingstyp, taggar, larm och säkerhet på riktigt.
- `klagomal_rutter.py`: ta bort den ogiltiga hårdkodade `process_kod = '1.4'` (som inte finns i IHP/databasen) på `/klagomal/lamna` och `/lamna-in/klagomal` (inkl. bilagor) och lämna `process_kod = NULL` så AI-klassaren klassar klagomålet på riktigt.
- `db.py`: lägg till kolumnen `ai_vantar INTEGER NOT NULL DEFAULT 0` på `handling` (via `SCHEMA` och `_nya_kolumner`), och migrera ev. historiska rader med ogiltig `process_kod = '1.4'` (`process_kod = NULL` om ogranskad, annars `'3.2'`).
- `service.py`:
  - `inkorg_lista(conn)` returnerar ogranskade, ej gallrade/makulerade handlingar där `process_kod IS NULL OR ai_vantar = 1`.
  - `arv_fran_arendet()` (EHT-formulär, bilagor, kompletteringar, uppföljningar, huvudmansuppföljning) och `skapa.anteckning()` med förvald process sätter `ai_vantar = 1` så att de fortfarande får sin ärvda/valda process direkt (G38), men ändå köas till AI-klassaren för `handlingstyp`, taggar, larm, `ai_sakerhet` och (för EHT-formulär) automatiskt godkännande.
  - `klassa()` nollar `ai_vantar = 0` och **skyddar redan satta skyddsgolv**: tar aldrig bort befintliga `sekretess_lagrum` eller `sekretess_falt` (t.ex. `OSL 23:2 st.2` på föremål eller dold `avsandare` på webbklagomål), skriver inte över en garanterat neutral `beskrivning` på `PERSONALPORTAL`/`WEBB`, och sänker inte `allman_status = 'ALLMAN'` på inskickade portal-/webbhandlingar (utöver 2027-regeln).

### K6 — Korrekt AI-kö och jobbstatus i `guide.py` och `ai_narvaro.py`
- `guide.ai_ko()`, `guide.ai_lage()` och `ai_narvaro.jobb_handling()` räknar även `ai_vantar = 1` som steg 1 (väntar på AI-klassning).

### K7 — Ärlig statusrad i gränssnittet och Fråga AI
- `ui.py` (`handling_detail`) och `chatt.py` (`handling_text`) kontrollerar om AI-klassaren faktiskt har klassat handlingen (`audit_logg`: `aktor_typ = 'AI'`, `atgard = 'UPDATE'`, `efter LIKE '%"process"%'`).
- `templates/handling.html` visar *"AI:ns förslag – ingen människa har godkänt än"* **bara** när AI-klassaren faktiskt har klassat handlingen (aldrig på grund av hårdkodad/ärvd `process_kod`). Innan AI-klassningen är klar visas *"Väntar på AI-klassning – inte granskad än"* eller *"Inte granskad än"*.

### K8 — Ingen motsägelsefull statusrad och direkt omköning av äldre portalhandlingar (beslut av användaren 2026-12-06)
- `db.py`: migrera äldre ogranskade `PERSONALPORTAL`/`WEBB`-handlingar som saknar `handlingstyp` och AI-klassning (`process_kod = NULL, ai_vantar = 1`) så bakgrunds-AI:n klassar dem direkt vid uppstart.
- `service.py` (`sekretess_att_prova`): automatisk sekretessprövning (steg 2) väntar tills steg 1 (`klassa`) har kört på ogranskade handlingar (`granskad_av IS NOT NULL OR (process_kod IS NOT NULL AND ai_vantar = 0)`).
- `templates/handling.html`: byt det tvetydiga *"Inte granskad än"* mot *"Inte godkänd av registrator än"*, och visa *"AI-stödets sekretessbedömning."* i stället för *"AI-stödets säkerhet vid intaget."* om bara sekretessprövningen (inte intagsklassningen) har kört.

### K9 — Stramare `osakerheter` och `GRON` på entydiga standardblanketter från Personalingången (beslut av användaren 2026-12-06, Alternativ 1)
- `agent.py`: strama åt prompten för `osakerheter` (ta bort *"Hellre en osäkerhet för mycket"*) så att modellen lämnar `[]` för tydliga standardblanketter med klar träff i IHP:n och bara flaggar verklig tvetydighet.
- `service.py` (`_standardblankett_med_fast_sekretess`, `ai_sakerhet`, `sekretess_forslag_spara`): en upprättad standardblankett från `PERSONALPORTAL` som har fastställd handlingstyp, neutral beskrivning utan deltagarnamn (`namnvakt`), läsbar text, inga modellosäkerheter och endast det förbestämda standardgolvet (`OSL 23:2 st.2` eller `OSL 23:1`) som bekräftas av sekretessprövningen får **`GRON`** (*"En snabb kontroll räcker"*). Vanliga inkommande handlingar, avvikande/tyngre sekretesslagrum (t.ex. `OSL 25:1`, `OSL 21:1`), osäker prövning och namn i beskrivningen ger fortsatt `GUL`/`ROD`.

## Status

| Del | Status | Notering |
|---|---|---|
| K1 — 9 KlaSSa-processer + `ihp_handlingstyper.json` + migrering | Klar | 9 processer (kommafria namn), 88 handlingstyper inkl. ändlig uppsamlingstyp per process, migrering i `db.py` + `ihp.py` |
| K2 — Inbyggda flöden (`foremal`, `delegation`, `styrdokument`, `overklagande`, `klagomal`, `leverans`, `service`) | Klar | Färdiggranskade beslut/styrdokument sätter `1.1`/`1.2` + typ; ogranskade portaler flyttas till K5 |
| K3 — AI-klassning (`agent.py`, `katalog.py`, `klassning.md`) | Klar | Uppsamlingstyp för rutinhandlingar + uppdaterade processregler (`1.1`, `1.2`, `2.1`, `3.2`, `3.3`) |
| K4 — Fråga AI (`chatt.py`, `chatt.md`) | Klar | Ser IHP-handlingstyper + `handlingstyp`/`bevaras_till`, kan ändra `handlingstyp` via `andra_handling`, tydlig regel att taggar aldrig styr bevarandetid |
| K5–K7 — Alla ogranskade handlingar AI-klassas + fixa `'1.4'` + ärlig UI-status | Klar | Full testsvit grön (`2 458 passed`), committad, pushad och driftsatt på demon |
| K8 — Direkt omköning av äldre portalrader + stegordning + tydlig statusrad | Klar | Full testsvit grön (`2 459 passed`), committad, pushad och driftsatt på demon |
| K9 — Stramare `osakerheter` + `GRON` på entydiga standardblanketter (`PERSONALPORTAL`) | Klar | Full testsvit grön (`2 466 passed`), driftsatt och verifierad mot lokal modell |
