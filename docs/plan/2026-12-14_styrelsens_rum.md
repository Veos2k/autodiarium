# Styrelsens rum: styrdokument som styrelsen arbetar med och skriver under i Autodiarium

Plan 2026-12-14. Skriven av agenten på skolservern (mgmt) och byggd på grenen `styrelsens-rum` från v2026.12.14.2.

## Beslut av användaren 2026-12-14 (Villjam)
- **B1:** Styrelsen har två konton med rollen HUVUDMAN: ordföranden och en ledamot. Ledamoten ger redundans och
  ansvarar för regelefterlevnaden. Båda kan ladda upp, redigera och kommentera styrdokumenten.
- **B2:** Ett dokument redigeras genom **utcheckning och incheckning**, med ett lås som har en tidsgräns. Två personer
  kan aldrig skriva i samma dokument samtidigt.
- **B3:** Knappen **"Be om att få dokumentet"** skickar ett mejl till den som har låst dokumentet och ber om att låset släpps.
- **B4:** Registratorn (ADMIN) gör samma saker som ordföranden med styrdokumenten. Systemadministratören (SYSADMIN)
  gör samma saker och kan dessutom **tvinga fram ett frisläppt lås**.
- **B5:** Användaren godkände förslagen i S5–S10 (2026-12-14):
  - underskrift i appen, kopplad till sammanträdet
  - listan "Att besluta" på styrelsens Idag
  - en tillsynsöversikt för styrelsen
  - personuppgiftsincidenter för styrelsen
  - protokoll
  - årsrapport
  - mejlpåminnelser
- **B6:** Varje funktion byggs och testas för sig. Nästa funktion påbörjas först när den förra är godkänd både i testerna
  och visuellt (skärmbilder).

## Förslag, inte beslutat (juristen i styrelsen bör titta på dem)
- **F1: underskrift i appen.** Det är en enkel elektronisk underskrift. Varje ledamot har eget konto med inloggning i två steg.
  - Underskriften kopplas till sammanträdets datum och paragraf.
  - Beslut per capsulam ingår inte.
- **F2: antal underskrifter.** Inställningen `styrdok_underskrifter` är 1 eller 2, standard 2. Den bestämmer hur många
  av styrelsens konton som måste skriva under innan dokumentet registreras.
- **F3: låsets tid.** Ett lås gäller i 30 minuter och förlängs medan redigeringssidan är öppen (puls var 60:e sekund).
  - Det gäller som längst 8 timmar.
  - Ett lås som har löpt ut är fritt.
  - "Be om att få dokumentet" kan skickas en gång per kvart och person.
- **F4: osparad text vid tvingad frisläppning.** Den som förlorar låset kan inte spara. Texten finns kvar i webbläsaren
  så att den kan kopieras, och servern sparar ingen osparad text.

## Rättigheter
| Vad | HUVUDMAN | ADMIN | SYSADMIN | BESLUTSFATTARE | REVISOR |
|---|---|---|---|---|---|
| Se styrdokumenten, utkasten, versionerna och kommentarerna | ✓ | ✓ | ✓ | som i dag | gällande, som i dag |
| Checka ut, redigera, ladda upp en ny version, checka in | ✓ | ✓ | ✓ | bara `REKTORNS`, som i dag | – |
| Kommentera | ✓ | ✓ | ✓ | – | – |
| Be om att få dokumentet | ✓ | ✓ | ✓ | – | – |
| Tvinga fram frisläppt lås | – | – | ✓ | – | – |
| Markera "Klar för beslut" och öppna igen | ✓ | ✓ | ✓ | – | – |
| Skriva under i appen | ✓ | – | – | – | – |
| Registrera ett dokument som är underskrivet på papper eller med BankID (som i dag) | ✓ | ✓ | ✓ | som i dag | – |

## Funktioner, i byggordning (var och en: väg + formulär + test + skärmbild)
- **S0: miljö.**
  - Grenen är grön från början (hela sviten).
  - Ett skärmbildsverktyg loggar in som varje roll i en lokal demo.
- **S1: styrelsens konton.**
  - En andra HUVUDMAN i demon.
  - Fältet `uppdrag` på användaren ("Ordförande", "Ledamot, ansvarig för regelefterlevnad"), satt av SYSADMIN under Användare och visat vid underskrifter.
  - Styrelsen når styrdokumentsidorna (HUVUDMAN_VAGAR).
- **S2: versioner, utcheckning och incheckning.**
  - Varje incheckning med ändringar ger en ny version: nummer, vem, när och en rad om vad som ändrades.
  - Låset har tidsgräns och puls, och knappen "Släpp utan att spara".
  - Versionslistan visar varje version och skillnaden mot den förra.
  - Låset syns för alla ("Utcheckat av X till kl. 14.30").
- **S3: "Be om att få dokumentet" och tvingad frisläppning.**
  - Mejl till låsinnehavaren.
  - SYSADMIN kan tvinga fram frisläppning med ett skäl. Det loggas, och den förra innehavaren får ett mejl.
- **S4: ladda upp en ny version** (docx, odt, pdf, md eller txt).
  - Texten hämtas ur filen (`intake.filtext`) och blir en ny version. Originalfilen sparas med versionen.
  - Uppladdningen kräver lås.
- **S5: kommentarer.**
  - En tråd per dokument, med koppling till en version.
  - Kommentarer kan markeras som klara.
  - Kommentarer kräver inget lås.
- **S6: "Klar för beslut" och underskrift i appen.**
  - "Klar för beslut" fryser versionen, och PDF:en får sin kontrollkod (`styrdokument.pdf`).
  - Varje HUVUDMAN skriver under med sammanträdets datum och paragraf, och bekräftar i en ruta.
  - När F2 är uppnått:
    - PDF:en får en underskriftssida (namn, uppdrag, tid, sammanträde, § och SHA-256 av beslutsversionen) och signeras med serverns Ed25519-nyckel (samma som säkerhetskopiorna).
    - Den registreras med det befintliga flödet och blir gällande.
  - Om versionen ändras eller öppnas igen faller underskrifterna.
- **S7: "Att besluta" på styrelsens Idag, och mejlpåminnelser.**
  - Listan visar:
    - dokument som väntar på min underskrift
    - dokument som är klara för beslut
    - dokument som ska ses över (`OVERSYN_DAGAR`) eller saknas för 2027
    - delegation som löper ut
    - klagomål som väntar på styrelsen
    - nya kommentarer
  - Nya sorter i `epostnotis.SORTER`.
- **S8: tillsynsöversikt och personuppgiftsincidenter för styrelsen.**
  - En skrivskyddad styrelseversion av revisorns "Regelefterlevnad och tillsyn".
  - Incidentlistan utan namn: 72-timmarsklockan och om IMY har fått en anmälan.
- **S9: protokoll.**
  - Det underskrivna protokollet laddas upp som en handling i ärendet "Styrelseprotokoll <år>" (IHP 1.1).
  - Protokollets paragrafer kopplas till styrdokumentens beslut.
- **S10: årsrapport.** En PDF för ett år med statistik, tillsyn, styrdokumentens läge och antalet incidenter. Bara antal, inga namn.
- **S11: dokumentation och hjälp.**
  - Referensdokumenten: `roles.md`, `http-api.md`, `data-model.md`, `configuration.md` och `code-map.md`.
  - Handböckerna (huvudman, registrator, systemadmin).
  - Sidkartan i "Fråga AI" och rundturen.
  - Hela sviten grön, och en sista visuell genomgång för varje roll.

## Förslag från bygget (förslag, inte beslutat)
- **F5: texten på dokumentets sida.** Dokumentets sida visar texten som läsbar text. Redigeraren finns bara på
  redigeringssidan, för den som har checkat ut dokumentet. "Gör dokumentet för underskrift" görs av den aktuella texten
  och går inte medan någon annan har dokumentet utcheckat (409).
- **F6: vad som räknas som en ändring.** Tomma rader och indrag räknas inte: redigeraren skriver om dem utan att texten
  ändras. Version 1 jämförs med texten den utgick från (mallen, utkastet eller det gällande dokumentet).
- **F7: "Be om att få dokumentet" utan e-post.** Har den som har låset ingen e-postadress, eller är e-posten inte
  inställd, sparas begäran ändå. Den syns på redigeringssidan (pulsen) och på dokumentets sida, och kvittot säger att
  inget mejl skickades. Svaret är 409 inom 15 minuter från samma persons förra begäran.
- **F8: tvingad frisläppning.** Skälet (högst 300 tecken) står i loggen och i mejlet till den som hade låset.
- **F9: uppladdad version.** Den som laddar upp har kvar låset efteråt. Word, LibreOffice och PDF ger ett stycke per
  rad; rubriker och listor i Word följer inte med som Markdown. En skannad fil utan text nekas (400).
- **F10: kommentarer.** Bara styrelsen, registratorn och systemadministratören ser och skriver dem (rektorn inte, inte
  heller i planen mot kränkande behandling). En kommentar kopplas till den senaste versionen när den skrivs. "Klar" kan
  inte ångras.

- **F11: "Klar för beslut".** Knappen ersätter "Gör dokumentet för underskrift" för styrelsen, registratorn och
  systemadministratören när styrelsen beslutar dokumentet. Rektorns plan och personuppgiftsbiträdesavtalet (som
  leverantören också skriver under) skrivs under på papper eller med BankID, som förut. "Öppna igen" tar bort utkastet.
  En incheckning eller uppladdning som ändrar texten tar också bort det, och underskrifterna faller.
- **F12: underskrift i appen.** Den andra ledamoten måste ange samma sammanträde och paragraf som den första. Datumet
  får inte vara senare än i dag. PDF:en får underskriftssidan som en egen sida sist. Serverns signatur sparas i
  `styrdokument.server_signatur` och visas förkortad på dokumentets sida. Inställningen `styrdok_underskrifter` ändras
  bara av systemadministratören.

- **F13: "delegation som löper ut".** Delegationsbeslutet har inget slutdatum; det gäller tills styrelsen beslutar
  nytt. Under Att besluta står det när det fastställdes för mer än ett år sedan (som styrdokumentens översyn).
- **F14: klagomål i Att besluta.** Klagomålen som väntar på styrelsen står redan under Att göra och Klagomål. Att besluta
  hänvisar dit med en rad i stället för att visa dem en gång till. Styrdokument som styrelsen skriver under i diariet står
  bara under Att besluta (inte också under Att göra). Topprutan har en sjätte ruta, "Att besluta i styrdokumenten".
- **F15: mejlen till styrelsen.** Styrelsens konton får de nya sorterna (underskrift, se över eller saknas, nya
  kommentarer) med samma regler som de andra: på från början, det som redan väntar mejlas inte, bara antal och länk.
  Att vänta på andras underskrifter mejlas inte. Registratorn och rektorn får inte de sorterna.

- **F16: tillsynen för styrelsen.** En egen sida, `/huvudman/tillsyn` ("Regelefterlevnad och tillsyn"), med samma tal
  som revisorns startsida och incidentlistan. Länken står vid incidenterna på styrelsens Idag (menyn har redan fem val).
  Registratorn och systemadministratören ser den också, som styrelsens andra sidor.
- **F17: om IMY fick en anmälan.** När registratorn gör IMY-steget i en personuppgiftsincident väljer hen "Anmäld till
  IMY" eller "Anmäls inte, skälet står i ärendet". Valet sparas i uppgiften. Steg som gjordes före valet visas som "Gjort".

- **F18: protokollen.** Styrelsen, registratorn och systemadministratören laddar upp protokollet på
  `/huvudman/protokoll` (länk från Styrdokument på styrelsens Idag). Handlingen är upprättad och allmän, i process 1.1,
  och väntar på registratorns granskning (sekretess och personuppgifter). Ärendet "Styrelseprotokoll <år>" följer
  sammanträdets år. Ett beslut som skrevs under på papper kopplas för hand till en paragraf.

- **F19: årsrapporten.** Laddas ner från tillsynssidan (`/huvudman/tillsyn`) för i år och de två åren före. Talen
  för anmälningar, klagomål och begäran kommer från styrelsens statistik (`huvudman_statistik`). Styrdokumenten räknas
  som i översikten: ett dokument som bara krävs vid behov räknas inte som saknat.

## Status
| Steg | Kod och tester | Visuellt | Commit |
|---|---|---|---|
| S0 | Hela sviten från v2026.12.14.2: 1772 gröna, 16 överhoppade, 1 röd: `test_sakerhet_pass03::test_sakerhetskopians_nyckel_godkanns_bara_en_i_taget` (gpg finns inte på maskinen, felet finns redan från början). Node-testerna kräver `node` på PATH (Playwrights node används). | Skärmbildsverktyget (utanför repot) loggar in som alla sex rollerna i en lokal demo; startsidorna kontrollerade | – (inget i repot) |
| S1 | `test_styrelsens_rum_s1.py` 4 gröna; styrdokument-, huvudman-, docs- och guide-testerna 107 gröna | Styrelsens Idag (1280, 390), översikten och ett dokument som ordföranden (1280, 390), ett dokument som väntar som ledamoten, uppdraget under Användare som systemadministratören | 04b03ff |
| S2 | `test_styrelsens_rum_s2.py` 5 gröna; styrdokument-, huvudman-, docs- och guide-testerna 108 gröna. `test_styrdokument.py` följer redigeraren till redigeringssidan (kommentar i testet) | Dokumentets sida ledig och efter incheckning, redigeringssidan (1280, 390), versionerna (1280, 390), ledamoten ser ordförandens lås, registratorns översikt med låset, "Släpp utan att spara" | bdfe515 |
| S3 | `test_styrelsens_rum_s3.py` 4 gröna. Hela sviten (efter S3–S5): 1789 gröna, 16 överhoppade, 1 röd (gpg, samma som i S0). Fyra äldre tester följer besluten, med kommentar: sju demokonton (B1) i `test_roller_demo.py` och `test_varumarke_och_inloggning.py`, styrelsens länk till dokumentets sida i `test_genomgang_ux_admin.py` | Ledamoten ber om dokumentet (390) och får 409 vid andra försöket, ordföranden ser begäran via pulsen (1280), systemadministratören tvingar fram frisläppning med skäl (1280), ordföranden förlorar låset: texten finns kvar och "Checka in" nekas (1280). Fel hittat och rättat: pulsen laddade om redigeringssidan (`X-Ingen-Omladdning`) | 150dda7 |
| S4 | `test_styrelsens_rum_s4.py` 2 gröna | Uppladdning av en Word-fil på redigeringssidan och texten efteråt (1280), versionslistan med länk till filen, nedladdningen | 150dda7 |
| S5 | `test_styrelsens_rum_s5.py` 2 gröna; fokuserade 58 gröna | Kommentarer som registratorn (1280) och ledamoten (390), "Markera som klar" och "Klara (1)"; rektorn ser inga kommentarer | 150dda7 (S3–S5) |
| S6 | `test_styrelsens_rum_s6.py` 4 gröna. Hela sviten: 1793 gröna, 16 överhoppade, 1 röd (gpg, samma som i S0) | "Klar för beslut" (1280), 0 av 2 och 1 av 2 underskrifter som ordföranden (1280), ledamotens formulär med ifyllt sammanträde och kvittot "Alla har skrivit under" (390), handlingen i diariet, underskriftssidan i PDF:en, inställningen för systemadministratören | de97a2e |
| S7 | `test_styrelsens_rum_s7.py` 3 gröna; fokuserade 116 gröna. Uppdaterade äldre tester med kommentar: topprutorna (`test_styrelsen_utseende.py`), styrdokumentet under Att besluta (`test_genomgang_ux_admin.py`), registratorns mejlsorter (`test_epostnotis.py`) | Ordförandens Idag med topprutan och Att besluta (1280, 390), registratorns Idag för styrelsen, Mitt konto med de nya mejlsorterna; länken "1 ny kommentar" försvinner när dokumentet har öppnats | ccd803b |
| S8 | `test_styrelsens_rum_s8.py` 2 gröna; fokuserade 76 gröna | IMY-knapparna i ärendet (registratorn, 1280), ordförandens Idag med incidenterna (1280, 390), tillsynen (1280, 390). Rättat: 72-timmarscellen gjorde mobilsidan för bred (431 px) | 735311b |
| S9 | `test_styrelsens_rum_s9.py` 2 gröna; fokuserade 33 gröna | Uppladdning och protokollet med § 7 kopplat (1280), protokollsidan som ledamoten (390), dokumentets sida med "Beslutat på sammanträdet … § 7. Protokollet", protokollet i registratorns Att granska och sökning | 5bee61b |
| S10 | `test_styrelsens_rum_s10.py` 2 gröna (också: inga användar- eller personnamn i PDF:en) | Tillsynssidan med årsrapporten (1280, 390), nedladdningen och PDF:en som bild | 4f93d91 |
| S11 | Referensdokumenten (`roles.md`, `http-api.md`, `data-model.md`, `configuration.md`, `code-map.md`), handböckerna (huvudman, registrator: styrdokument, systemadmin: drift), sidkartan i Fråga AI, sidhjälpen och ett steg "Att besluta" i styrelsens rundtur. Hela sviten: 1802 gröna, 16 överhoppade, 1 röd (gpg, samma som i S0). Nya tester i grenen: 30 | Sista genomgången per roll: ordförandens rundtur och handbok, ledamotens Idag och dokument (1280, 390), registratorns översikt och handbok, systemadministratörens dokumentsida, rektorns plan (inga kommentarer, ingen underskrift i appen) och 403 för rutinen, revisorns startsida och 403 för styrdokumenten och tillsynen, elevhälsans 403 | caede1a |
| Granskning | Tre tal stämde inte (granskningen 2026-12-14). (1) Styrdokument: tillsynen räknade dokument som bara krävs vid behov (7 / 17), årsrapporten inte (7 av 15). Nu räknar `styrdokument.rakna` för tillsynen, styrelsens Idag och årsrapporten, och rutan säger vad som inte räknas. (2) Incidentrutan räknade bara öppna incidenter utan IMY-steg; nu "Öppna personuppgiftsincidenter: 2, varav utan IMY-steget: 1", räknat ur samma rader som tabellen (`huvudman_ansvar.incident_rakning`). (3) Årsrapportens incidenter räknas ur samma rader; skärmbilden med 0 kom från en annan demodatabas. Nytt test i `test_styrelsens_rum_s10.py`. Hela sviten: 1803 gröna, 16 överhoppade, 1 röd (gpg) | Tillsynen, styrelsens Idag, revisorns startsida och årsrapporten ur samma databas (1280, 390) | se commit |
