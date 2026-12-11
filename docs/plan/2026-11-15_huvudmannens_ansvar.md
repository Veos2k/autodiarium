# Huvudmannens ansvar i autodiarium (2026-11-15)

Uppdrag (användaren 2026-11-14, nattjobbet): styrelsen (rollen HUVUDMAN) ska kunna fullgöra alla sina skyldigheter enligt
lagen i autodiarium, med sin inloggning: göra, besluta, kontrollera och följa upp, med ett fullständigt spår i diariet.
Förut fick styrelsen bara notiser, och texten "Behöver du veta mer nu för att fullgöra huvudmannens ansvar: kontakta
rektorn."

Underlag: utredningen /tmp/natt/v3/huvudman_research.md (lagtexterna i docs/lagkallor/). Regler om anonymitet:
docs/plan/2026-11-12_huvudmannen_anonymt.md (H1–H9) gäller oförändrade.

## Vad lagen kräver av huvudmannen

| Lagrum | Skyldighet | Hur styrelsen gör det i autodiarium |
|---|---|---|
| Skollagen 6 kap. 10 § | Få veta om kränkningar (rektorn anmäler) | Finns: anmälan, mejl med länk, Jag har läst |
| Skollagen 6 kap. 10 a § | Skyndsamt utreda och vidta skäliga åtgärder (huvudmannens egen skyldighet, som rektorn gör) | HA1–HA4: begära redovisning, läsa svaret, bedöma, följa upp |
| Skollagen 4 kap. 7 § | Se till att brister åtgärdas | HA3 (Brist i verksamheten), HA6 (klagomål) |
| Skollagen 4 kap. 8 § | Klagomål: ta emot, utreda, återkoppla | Finns; HA6 gör beslutet och beskedet till handlingar |
| Skollagen 7 kap. 19 a § | Få veta om frånvaroutredningar | Finns; HA1–HA4 gäller också dem |
| Skollagen 7 kap. 22 § | Underrätta hemkommunen | HA8 (inte byggt än) |
| Skollagen 4 kap. 3–6 §§ | Systematiskt kvalitetsarbete, dokumenterat | HA9 (inte byggt än) |
| GDPR art. 5.2, 24, 33 | Den personuppgiftsansvarige ska veta om incidenter | HA7 (inte byggt än) |
| TF 2 kap. 10 §, OSL 5 kap. 1 § | Styrelsens beslut är allmänna handlingar och ska registreras | Varje begäran och bedömning blir en upprättad handling i ärendet |

## Regler

- **R1** Varje sak styrelsen gör blir (1) en rad i `huvudman_steg`, (2) en upprättad handling i samma ärende (sekretessen
  följer ärendet: `sekretess_golv`), (3) en rad i loggen utan namn och utan fritext, (4) en notis och ett mejl med bara
  en länk till den som ska göra något.
- **R2** Styrelsen ser aldrig namn (H1). Rektorns svar tvättas i två steg innan styrelsen ser det (H5), med en
  kontrollsumma som i klagomålen. Tills dess: "Texten kontrolleras innan den visas."
- **R3** Skriver styrelsen ett alias (Elev 17) blir det personens namn för rektorn och i handlingen (H9). Styrelsens egen
  sida visar texten som styrelsen skrev den.
- **R4** En begäran blir en uppgift för rektorn (mallen SVAR_HUVUDMAN) med ett datum. Den står i rektorns Väntar på dig,
  och ärendet går inte att avsluta förrän rektorn har svarat (R5 i docs/plan/2026-10-21_elevarende.md).
- **R5** Bara rollen HUVUDMAN begär och bedömer i elevärenden. Rektorn, elevhälsan, registratorn och revisorn får 403.
- **R6** Styrelsens bedömning kan skrivas också efter att ärendet är avslutat. Handlingen läggs då i det avslutade ärendet.
  Ändrat i genomgången 2026-11-15 (H10, förslag, inte beslutat av användaren): är bedömningen Räcker inte eller Brist,
  öppnas ärendet igen och rektorn får uppgiften Svara huvudmannen med datumet (datumet krävs då). Förut fick rektorn bara
  en notis och kunde inte göra något i det avslutade ärendet. Bedömningen Räcker ändrar inget.
- **R9** (G46, beslut: docs/plan/2026-12-05_genomgang_fel.md) En uppföljning per ärende: larmet och anmälan i samma
  ärende delar begäran, rektorns svar och bedömningen (`huvudman_steg` läses per ärende). Räcker gör uppföljningen klar
  för båda. En begäran går alltid, också i ett avslutat ärende och efter Räcker. Ärendet öppnas inte: rektorn svarar i
  uppgiften Svara huvudman i det avslutade ärendet (`eht.I_AVSLUTAT`, `service.uppgift_klar`), och uppföljningen pågår
  igen tills styrelsen har bedömt svaret. Styrelsens Idag har listan Väntar på rektorns svar (ärendet och datumet, inga
  namn).

## Val som nattjobbet gjorde (omdöme, inte beslutat av användaren)

- **(a) Får ett anmält ärende avslutas före styrelsens bedömning?** Ja (R6). Skolan ska inte vänta på ett
  styrelsemöte för att avsluta en utredning som är klar. Styrelsen får i stället en rad i Att göra: "Ärendet är avslutat:
  skriv din bedömning". En begäran som rektorn inte har svarat på stoppar däremot avslutet (R4). Vill användaren att
  bedömningen ska krävas före avslutet är det en rad i `api.arende_avsluta_endpoint`.
- **(b)** Registratorn får fortfarande göra styrelsens steg i klagomål (beslut B4, 2026-11-11). De nya vägarna i
  elevärenden är bara för HUVUDMAN.
- **(c)** Lagen säger "skyndsamt", inget antal dagar. Förslaget i formuläret är 10 arbetsdagar; styrelsen väljer datum.
- **(d)** H1 gäller: styrelsen ser inga namn. Behöver styrelsen veta mer, frågar den med en begäran (spårbart), i
  stället för att ringa rektorn.

## Delar

| # | Del | Väg och formulär | Test | Läge |
|---|---|---|---|---|
| HA1 | Styrelsen begär en redovisning av rektorn, med ett datum | `POST /api/huvudman/{rid}/begaran` (text, senast), formuläret på `/huvudman/{rid}` | tests/test_huvudman_ansvar.py | Byggt 2026-11-15 |
| HA2 | Rektorn svarar i uppgiften Svara huvudmannen; styrelsen läser svaret tvättat | `/eht/arenden/{id}/uppgifter/{uid}` (mall SVAR_HUVUDMAN) | tests/test_huvudman_ansvar.py | Byggt 2026-11-15 (tvätten: när styrelsen öppnar sidan och i agentens slinga) |
| HA3 | Styrelsens bedömning: räcker, räcker inte, brist i verksamheten | `POST /api/huvudman/{rid}/bedomning` (bedomning, text, senast, beslutsform, protokoll) | tests/test_huvudman_ansvar.py | Byggt 2026-11-15 |
| HA4 | Att göra för styrelsen på `/huvudman` | `#att-gora` | tests/test_huvudman_ansvar.py | Byggt 2026-11-15 |
| HA5 | Texten "kontakta rektorn" bort; handboken | huvudman.html, huvudman_anmalan.html, huvudman_person.html, handbok/huvudman.md | tests/test_huvudman_ansvar.py | Byggt 2026-11-15 |
| HA6 | Klagomål: styrelsens beslut och beskedet blir handlingar; styrelsen bekräftar att en brist är åtgärdad; notiser till styrelsen | klagomal.py, `steg=atgard_bedomd` | tests/test_huvudman_ansvar.py | Byggt 2026-11-15: beslutet blir en handling vid beskedet; nytt steg Bedöma att bristen är åtgärdad (styrelsen) före avslutet; notis och mejl med länk vid nytt klagomål, inkommet yttrande och återrapporterad åtgärd. Ett separat dokument Besked till klaganden görs inte: beskedet är beslutet som skickas; skickas ett eget brev läggs det in som fil |
| HA7 | Personuppgiftsincident: styrelsen får notis och mejl med länk, ser 72-timmarsgränsen och IMY-steget (inte rubriken) | `/huvudman#incidenter`, Att göra | tests/test_huvudman_ansvar.py | Byggt 2026-11-15 (bara läsa: styrelsen begär inget i en incident än) |
| HA8 | Frånvaro: underrätta hemkommunen (7 kap. 22 §) | `UNDERRATTA_HEMKOMMUN` i `UPPGIFTSMALLAR["FRANVARO"]` och `eht_mallar.MALLAR`, statusrad `#hemkommun-status` på `/huvudman/{rid}` (utan namn/kommun) | tests/test_ha8_hemkommun.py | Byggt 2026-11-30 (skolpliktiga elever; hoppas över för förskola; rektorns steg, ej blockerande) |
| HA9 | Statistik utan klasser, och årlig uppföljning och analys (4 kap. 3–6 §§) | | | Inte byggt |
| HA10 | Styrelsen fastställer styrdokument i appen | | | Inte byggt (kräver beslut: ersätter ett loggat klick underskriften?) |

## Ändringar efter användarens svar 2026-11-15
Användaren svarade 2026-11-15 på valen (a)–(d) och på förslaget om personalens namn. HA8–HA10 väntar: "hold on doing the
Not built yet part until we have sorted out the current tasks and designs".

| # | Beslut av användaren 2026-11-15 | Ändring |
|---|---|---|
| HB1 | (a) "it should only apply to those cases": styrelsens bedömning bara där lagen kräver den | Påminnelsen Bedöma i Att göra gäller bara anmälan om kränkning (skollagen 6 kap. 10 a §: huvudmannen ska själv utreda). Frånvaro (7 kap. 19 a §) och larm: bara Läs. Styrelsen kan ändå begära en redovisning och skriva en bedömning i varje anmälan |
| HB2 | (b) "yes": samma regel för klagomål och elevärenden. Helst som en uppgift i Idag, så att ingen behöver lägga in handlingar för hand | Styrelsen beslutar. Styrelsen själv, registratorn (ADMIN) och systemadministratören får föra in styrelsens steg i båda sorterna; rektorn aldrig. Det som förs in blir en upprättad handling av sig självt, med "Införd av" när det inte är styrelsen. Registratorn ser styrelsens Att göra som en rad i Idag och för in beslutet i samma formulär |
| HB3 | (4) "yes, good idea … keep the name showing to the staff and not for pupils" (styrelsens ledamöter är föräldrar i skolan) | Knappen Visa namnet i en anmälan om kränkning där någon i personalen är med i ärendet. Styrelsen skriver varför. Bara personalens namn visas, aldrig elevers eller vårdnadshavares. Varje gång loggas, utan namnet i loggraden |

Regler:
- R7 Elevernas och vårdnadshavarnas namn visas aldrig för rollen HUVUDMAN, inte heller med Visa namnet.
- R8 Rektorn (BESLUTSFATTARE) gör aldrig styrelsens steg, varken i klagomål eller i elevärenden.

## Genomgångens öppna punkter (2026-11-15 kväll)
Användaren bad 2026-11-15 att de öppna punkterna från genomgången avgörs med bästa omdöme, enkelt och enligt lagen. Valen
nedan är seniorens (beslut: den här planen), inte användarens.

| # | Problem | Ändring |
|---|---|---|
| K1 (C8) | Styrelsen beslutar utan att ha läst rektorns yttrande: en uppladdad fil går inte att öppna för styrelsen | Yttrandet har en text (`klagomal.yttrande_text`). Rektorn skriver den i kortet "Ditt yttrande", registratorn när yttrandet kom på papper. Styrelsen skriver den inte (R8, 403). Steget kräver texten eller minst ett besvarat svar. Texten tvättas som klagomålets andra texter (H5) och står i underlaget och för styrelsen. Underlaget säger inte längre "Nästa steg: Ta fram underlag" om sig självt |
| K2 (C9) | Återrapporten är bara en knapp, och styrelsen kan inte säga att åtgärden inte räcker | Återrapporten har en text (`atgard_text`, krävs, tvättas). Alla tre får föra in den, som förut (B4). *Ändrat 2026-11-21: rektorn och registratorn, inte styrelsen, se KR2 i `2026-11-21_klagomal_vem_markerar.md`.* Styrelsen väljer Räcker eller Räcker inte (som HA3). Räcker inte kräver en text (`atgard_kommentar`): rektorn får steget tillbaka med texten och gör en ny återrapport |
| K3 (C9) | Beslutet Brist har inget datum för återrapporten | `atgard_senast` krävs när styrelsen konstaterar en brist (som HA3). Datumet står i rektorns Väntar på dig och i beslutet |
| K4 (C10) | Beslutshandlingen säger bara "Registrerat av" registratorn | Beslutet har beslutsform (sammanträde eller delegation, `huvudman_ansvar.BESLUTSFORM`) och protokoll, som HA3. Handlingen säger vad klagomålet gäller, huvudmannens namn, beslutsformen, datumet för återrapporten och "Införd av" bara när någon annan än styrelsen förde in beslutet (HB2, `beslut_av`) |
| K5 (B5) | I diarieutdraget står klagandens namn bredvid "Klagomål – kränkande behandling – årskurs 7" | Avsändare och mottagare i klagomål döljs i utdraget som i elevärenden, med OSL 23:2 st.3. Beslutsfattaren kan pröva att de visas (L1, `visa_parter`) |
| K6 (C13, B14) | Styrelsens meny klipptes på 390 px. Tabellen Handlingar i begäran klipptes på mobil. Listan Klagomål visade inte att ett ärende är avslutat | Menyraden rullar i sidled som förut (menyvalen delas aldrig på två rader), men kanten tonar ut så att man ser att den fortsätter. Tabellen staplas som H12. Listan säger "Avslutat" |

Varför K5 (lagen, inte beslutat av användaren): ett klagomål till huvudmannen handläggs enligt skollagen 4 kap. 7–8 §§,
inte i den särskilda elevstödjande verksamheten. Därför är det 23 kap. 2 § tredje stycket OSL som gäller för klagandens
identitet: sekretess om det av särskild anledning kan antas att den enskilde eller en närstående lider men. Klaganden är
nästan alltid en vårdnadshavare, och namnet bredvid ärendets sort och årskurs pekar ut ett barn i en tvist med skolan,
ofta om kränkning. Det är en sådan särskild anledning. I ett utdrag med många rader prövas inte varje rad. Därför döljs
uppgiften tills beslutsfattaren har prövat den (OSL 5 kap. 2 § andra stycket: avsändare och beskrivning ska utelämnas när
det behövs för att registret i övrigt ska kunna lämnas ut). Det som döljs står i prövningen och i beslutet, som kan
överklagas (OSL 6:3, L1). Rubriken döljs redan i det öppna diariet (T15). Frånvaroanmälan som ligger i ett vanligt ärende
(typ ARENDE) fångas inte: det är fel sort på ärendet, och registratorn byter sort.

Inte ändrat: Fråga AI-knappen ligger över texten medan man rullar på en telefon (B14). Det är en vanlig flytande knapp,
och sidan har plats under innehållet så att knappen aldrig täcker något längst ned. C12 och C9(3) följer beslut B4
2026-11-11: styrelsen och registratorn får föra in rektorns steg i klagomål, med "Införd av".

## Klagomål som kom direkt till en ledamot (användaren 2026-11-15)

Ett klagomål kommer ibland med e-post direkt till ordföranden eller en annan ledamot. Användaren bestämde 2026-11-15:
ledamoten vidarebefordrar mejlet till diariets adress samma dag. Datumet när originalet kom in står i det
vidarebefordrade mejlets huvud, och det ska bli klagomålets datum. Registratorn ska kunna sätta och ändra datumet för
hand. Handboken för styrelsen ska säga hur man gör. Ingen ny ärendetyp och ingen ruta: varje Klagomål går redan till
styrelsen (`klagomal.oppna`).

Varför datumet räknas från ledamoten (lagen): en handling är inkommen när den har kommit till myndigheten eller till
en behörig befattningshavare (TF 2 kap. 9 §). Ordföranden är behörig att ta emot ett klagomål till huvudmannen. Tiden för
kvittot (skollagen 4 kap. 8 §) ska därför inte börja när mejlet vidarebefordrades.

| # | Regel |
|---|---|
| D1 | Intaget läser originalets datum i ett vidarebefordrat mejl: ett bifogat mejl (`message/rfc822`) eller ett citerat huvud ("Från:"/"From:" och sedan "Skickat:"/"Datum:"/"Sent:"/"Date:"), på svenska eller engelska. Det datumet blir handlingens `inkom_at`. Datumet godtas bara om det är före det vidarebefordrade mejlets datum och högst 365 dagar före |
| D2 | Ett mejl som ser vidarebefordrat ut men där datumet inte går att läsa får `datum_osaker = 1`: registratorn ser "osäkert datum – kontrollera". Detsamma när den som vidarebefordrade inte är en aktiv användare med den adressen: då kan originalet ha kommit till någon utanför skolan. (Ändrat 2026-12-11, beslut av användaren 2026-12-11: samma domän som mottagaren räcker inte längre, eftersom avsändaren skriver både From och To. Se `docs/plan/2026-12-11_del_c_rekommendationer.md`.) Datumet är då originalets, men registratorn kontrollerar det |
| D3 | När en inkommen handling kopplas till ett klagomål (`handling_koppla`), när ett ärende blir ett klagomål (`klagomal.oppna`) och när registratorn ändrar datumet på en handling i klagomålet, sätts klagomålets `inkom_at` till det tidigaste datumet bland ärendets inkomna handlingar (utan sådana står datumet kvar). Kanalen blir E-post om den är tom och handlingen kom med mejl |
| D4 | Registratorn och beslutsfattaren (samma roller som ändrar en handlings datum) sätter klagomålets datum för hand i "Uppgifterna om klagomålet". Ett datum i framtiden ger 400. Styrelsen och revisorn får 403. Ett datum som en människa har satt (`klagomal.inkom_satt_av`) ändras aldrig av D3 |
| D5 | Handboken för styrelsen har avsnittet "Kom ett klagomål direkt till dig?": vidarebefordra samma dag till diariet, skriv inte om texten, radera din kopia när klagomålet syns under Klagomål |

Test: `tests/test_klagomal_datum.py` (röda före ändringen), via HTTP: ett vidarebefordrat mejl laddas upp, kopplas till ett
klagomål, och datumet syns på ärendesidan.

## Läget

- 2026-11-15 natt: planen skriven. HA1–HA5 byggs först.
- 2026-11-15 natt: HA1–HA7 byggda, tests/test_huvudman_ansvar.py (13 tester, röda före ändringen). Kvar: HA8–HA10.
- 2026-11-15 morgon: committat 524dc0a och 187c216 (full173 och full174: 1866 passed), driftsatt på demon. Prövat hela kedjan på en kopia av demons databas (:8198): begäran, rektorns svar, svaret tvättat (Elev 3 i stället för namnet), bedömningen Räcker. Live: Att göra och formulären syns för huvudmannen, revisorn får 403. Val (a)–(d) väntar på användarens besked.
- 2026-11-15: HB1–HB3 byggda. `huvudman_ansvar.py` (STYRELSEN, BEDOMA_SORTER, till_alias, personal, visa_personal, rutten visa-personal), `eht.py` (rollerna på /huvudman), `huvudman_anmalan.html`, `guide.py` (punkten för registratorn och kvittot), `auth.py`. Test: `tests/test_huvudman_hb.py` (11, röda före ändringen). Ändrat medvetet: `test_andra_roller_far_inte_besluta_for_styrelsen` (ADMIN och SYSADMIN får nu föra in).
- 2026-11-15: registratorns punkt i Väntar på dig säger "Styrelsen har N steg att göra" (inte "beslut": klagomålets steg som att kvittera räknas också), användaren 2026-11-15.
- 2026-11-15 eftermiddag: visuell genomgång av alla nya flöden, roll för roll, på kopior av demons databas (:8201–:8203,
  inget skickat). Rättat (inte committat än): H1 Visa namnet laddade om sidan och tappade svaret; H2 alias-chippen;
  H3 kvittot byttes mot statusrutan; H5 raden "skriv din bedömning" stod kvar och anmälan stod som Inte läst efter en
  bedömning; H6 kvittot säger vad som händer nu; H7 registratorn läser "Styrelsens att göra"; H8 aliasen är text (inte
  en länk som ger 403) för registratorn: sidan Personer är bara styrelsens (plan 2026-11-12, H9); H9 och C2 "Införd av
  registratorn" och "Styrelsens begäran/bedömning" när registratorn förde in; H10 se R6; H11 räknaren på rektorns kort;
  H12 tabellerna på mobil; H4 och C4 tvätten (efternamn, små bokstäver); C1 anmälan om kränkning av personal försvann;
  C3 en begäran åt gången (409); C5 Python-lista i Svara huvudmannen; C7 lagrummet efter sorten; C11 403-texten.
  Test: `tests/test_genomgang_1115.py` (röda före ändringen). Väntar på användaren: C8 (styrelsen kan inte läsa rektorns
  yttrande i klagomål), C9 (återrapport utan innehåll, ingen väg för Räcker inte i klagomål), C10 (beslutshandlingen
  säger inte att styrelsen beslutade). C12 och C9(3) följer beslut B4 2026-11-11 (alla tre får föra in kvittot och
  åtgärden).
- 2026-11-15 kväll: K1–K6 byggda och prövade på en kopia av demon (:8201, inget skickat): yttrandet, beslutet med beslutsform, återrapporten, Räcker inte, mobilen. Test: `tests/test_klagomal_k.py` (röda före ändringen). full181: 1907 passed. Committat och driftsatt.
- 2026-11-15 kväll: D1–D5 byggda. `intake.originalets_datum` (bifogat mejl eller citerat huvud, svenska och engelska), `klagomal.inkom_fran_handlingar` (från `handling_koppla`, `klagomal.oppna` och `handling_andra`), kolumnen `klagomal.inkom_satt_av`, fältet *När kom klagomålet in?* för registratorn och rektorn. Rättat på vägen: ett mejl som var bifogat i ett mejl gick inte att ta emot (intaget fick ett Message, inte byte). Handböckerna för styrelsen och registratorn. Test: `tests/test_klagomal_datum.py` (12, röda före ändringen).
