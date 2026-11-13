# Sex beslut från UX-svepet (2026-11-13)

Användaren 2026-11-13: "research, think, decide and plan then implement each point 1-6 … test each new feature
visually … before marking them done". Seniorn har alltså fått i uppdrag att besluta. Besluten nedan är seniorns
(beslut: den här planen, på uppdrag av användaren 2026-11-13), med lagstöd ur `docs/lagkallor/`.
Bakgrund: `docs/plan/2026-11-13_ux_svep.md`, avsnittet Förslag, och juniorens rapport `/tmp/natt/v3/jr_visuell.md`.

## S1 Rektorn och planen mot kränkande behandling
**Läget:** planen är 315 dagar sen. Den fastställs av "Rektorn, på uppdrag av huvudmannen" (`styrdokument.DOKUMENT`),
men bara registratorn får öppna sidan där den skrivs. Rektorn får 403, och sidan för planen säger "Fråga rektorn".
**Lag:** 6 kap. 8 § skollagen: huvudmannen ska se till att en plan upprättas varje år. Uppgiften delegeras i praktiken
till rektorn, och diariet säger redan det.
**Beslut:**
- S1a Rektorn (BESLUTSFATTARE) får arbeta med de styrdokument som rektorn fastställer, det vill säga planen mot
  kränkande behandling. Samma sida och samma steg som registratorn: skriv utkastet, ladda ner PDF:en, registrera den
  underskrivna planen. Andra styrdokument är som förut: bara registratorn.
- S1b Rektorns Idag har en punkt när planen saknas, är sen eller ska ses över inom 30 dagar.
- S1c Sidan för planen säger "Skriv planen" med en länk till rektorn själv, i stället för "Fråga rektorn".

## S2 Namn i diarieutdraget för allmänheten
**Läget:** "Diarieutdrag för allmänheten (CSV)" visar namnet på den som har begärt registerutdrag enligt GDPR, när
handlingen inte är sekretessmarkerad.
**Lag:** 21 kap. 7 § OSL: sekretess gäller för en personuppgift om det kan antas att den efter ett utlämnande behandlas
i strid med dataskyddsförordningen. Utdraget är en färdig elektronisk lista. En begäran om registerutdrag gäller
personens egna uppgifter, och att någon har begärt dem är en uppgift om personen.
**Beslut:** S2 I diarieutdraget visas avsändare och mottagare i ett ärende om begäran enligt GDPR som "[sekretess]".
Samma sak i Öppet diarium, om det visar avsändaren. Registratorn kan alltid pröva en enskild begäran om att få ut
uppgiften (då lämnas den ut handling för handling, inte som lista).

## S3 Klagomål och ärenden i steg
**Läget:** formulären för senare steg är öppna, och "Godkänn och avsluta ärendet" går att klicka innan styrelsen har
beslutat. Rektorn hittar sina frågor i ett hopfällt kort bland tolv andra.
**Lag:** 4 kap. 8 § skollagen: huvudmannen ska ta emot och utreda klagomål. Utan beslut är klagomålet inte utrett.
**Beslut:**
- S3a Ett klagomål kan avslutas först när styrelsen har beslutat. Servern säger nej (409) annars, och knappen visas inte.
- S3b Klagomålets steg visas som i elevärendet: det steg som är nu är öppet och har huvudknappen. Senare steg är stängda
  med texten "Efter steg N". Andra knappar är sekundära.
- S3c Rektorn (när nästa steg är rektorns yttrande) ser frågorna först och öppna.
- S3d Ett vanligt ärende: "Godkänn och avsluta ärendet" är sekundär tills ärendet har handlingar; ett tomt
  "Rättelseförslag" visas inte.

## S4 Elevhälsan och huvudmannen på en sida som inte är deras
**Läget:** de skickas tyst till sin startsida. Revisorn får en sida som förklarar.
**Beslut:** S4 Startsidan (`/`) skickar dem som förut till sin startsida. Andra sidor ger samma förklaring som för
revisorn: "Den här sidan är inte för din roll", vad rollen arbetar med, och en länk till startsidan.

## S5 Mindre beslut
- S5a **Steget Skicka, ett verb.** Knappen heter "Skicka svaret" när diariet mejlar, och "Spara och avsluta" när
  personen själv skickar. Klar-läget säger "Svaret skickades med e-post …" eller "Svaret sparades … Skicka det själv."
  i stället för "expedierades".
- S5b **Nytt lösenord på Mitt konto.** Regeln från 2026-10-12 gäller: lösenordet är sex slumpade ord och visas en gång.
  Personen skriver sitt nuvarande lösenord och får ett nytt. Andra inloggningar avslutas, den här fortsätter. Loggas.
- S5c **Handbok för elevhälsan och huvudmannen.** En handbok per roll, och Hjälp i deras meny. De ser bara sin egen.
- S5d **Sök i sammansatta ord.** Ett sökord som är del av ett längre ord hittar det längre ordet ("protokoll" →
  "styrelseprotokoll"), och ett sammansatt sökord hittar sina delar när det självt inte finns ("styrelseprotokoll" →
  "styrelse" och "protokoll"). Ordlistan i sökindexet (fts5vocab), inget nytt paket.
- S5e **Systemadministratörens Idag.** Egna punkter: e-posten, säkerhetskopian, konton som inte är aktiverade, AI-stödet.
  Inte registratorns lista.
- S5f **Revisorns stickprov, en handling i taget.** Listan visar raderna; granskningen görs på en handling åt gången med
  Föregående/Nästa.

## S6 Anmälan i demon
**Läget:** demon har ingen e-postserver, så /anmal kan inte skickas (mejlet med länken går inte iväg).
**Beslut:** S6 I demoläget (`DIARIUM_DEMO=1`) och utan e-postserver visas länken på sidan i stället, med texten att den
annars kommer med e-post. I drift ändras inget.

## Läget
Användarens skärmbilder 2026-11-13 (/arenden/16#klagomal-fragor): "Spara svaret" stod bredvid textrutan och "Yttrandet
har kommit in" var en mindre knapp. Rättat i S3: svaret, textrutan och knapparna står under varandra; stegens knappar
har vanlig storlek; knappen heter "Rektorn har lämnat yttrandet" hos registratorn och "Yttrandet är klart" hos rektorn.

| # | Status | Test | Visuellt |
|---|---|---|---|
| S1 | gjort | test_sex_beslut.py (s1 x2) | – (enkel sida, samma mall som registratorns) |
| S2 | gjort | test_sex_beslut.py (s2) | – (CSV) |
| S3 | gjort: S3a–S3d | test_sex_beslut.py (s3); test_klagomal_roller "Ändrat medvetet" | ja, /arenden/16 som registratorn och rektorn (2026-11-13) |
| S4 | gjort | test_sex_beslut.py (s4); fem tester "Ändrat medvetet" (303 → 403) | ja, texten kontrollerad |
| S3 tilltal | gjort: rektorn ser "Ditt svar", "Styrelsen har ställt frågorna till dig" och i steglistan "Ditt yttrande till styrelsen – du" (användaren 2026-11-13) | test_sex_beslut.py | ja |
| S5a | gjort: "Skicka svaret" / "Spara och avsluta"; "Svaret skickades" i stället för "expedierad" | test_sex_beslut.py; test_utlamning, test_ux_svep "Ändrat medvetet" | ja (Beslut-kortet) |
| S5b | gjort: Mitt konto, Lösenord, sex slumpade ord en gång, andra inloggningar avslutas. Svaret har X-Ingen-Omladdning: förut laddade app.js om sidan och lösenordet försvann (hittat i den visuella kontrollen) | test_sex_beslut.py | ja |
| S5c | gjort: handbok/eht.md och handbok/huvudman.md, Hjälp i menyn leder till den egna; Tillbaka leder till startsidan | test_sex_beslut.py; test_eht "Ändrat medvetet" | ja |
| S5d | gjort: soklista.utoka, fts_handling_ord (fts5vocab); en fråga för delarna | test_sex_beslut.py; test_sok_fragor grön | – (sök) |
| S5e | gjort: guide.system_punkter; Idag visar blocket Systemet för systemadministratören | test_sex_beslut.py (s5e x2) | ja, som systemadministratören |
| S5f | gjort: listan och en handling i taget, Föregående/Nästa, Spara går till nästa; perioden försvinner inte längre efter Spara | test_sex_beslut.py | ja, som revisorn |
| S6 | gjort: eht_utkast.skapa(mejla=False) bara när DIARIUM_DEMO=1 och ingen e-postserver | test_sex_beslut.py (drift 503, demo länk) | ja, /anmal i förhandsvisningen |
