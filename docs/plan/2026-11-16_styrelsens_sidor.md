# Styrelsens sidor: Idag, Sök och Statistik, och två sorters klagomål (2026-11-16)

Användaren 2026-11-16 (efter första versionen av styrelsens statistik, cb77e38):
- Statistiken ska bara ha siffror som är relevanta för styrelsen. Styrelsen möts oftast en gång i månaden: siffrorna ska
  gå att jämföra per månad, år och vecka. Det viktigaste först. Delarna ska gå att fälla ihop och ha grafik.
- "Lagens steg i tid" ska heta något begripligt. "Väntar på styrelsen" behövs inte i statistiken. "Att göra" hör inte
  hemma i statistiken utan på en egen sida i menyn.
- En sida Idag för styrelsen, med Att göra, Anmälningar och larm och Klagomål. En sida Sök för det styrelsen får se.
- Klagomål som är relevanta för styrelsen ska synas och skickas till styrelsen. Andra ska inte det, och de två sorterna ska
  ha olika namn.

Valen nedan är seniorens (beslut: den här planen), inte användarens, utom det som står ovan.

## Två sorters klagomål (lagen)

Skollagen 4 kap. 8 §: huvudmannen ska ta emot och utreda klagomål mot utbildningen, bekräfta dem, utreda skyndsamt och
återkoppla, och ha skriftliga rutiner för det. 4 kap. 7 §: kommer en brist fram genom ett klagomål ska huvudmannen se till
att den åtgärdas. Lagen säger inte att styrelsen själv ska hantera varje klagomål: huvudmannens rutin får låta rektorn
hantera klagomål nära verksamheten (delegation). Styrelsen behöver se de klagomål där huvudmannen själv måste agera, och
en sammanställning av resten för att följa upp verksamheten.

| # | Regel |
|---|---|
| K7 | Två ärendetyper. **Klagomål till huvudmannen** (`KLAGOMAL`, som förut): styrelsens process, notis och mejl till styrelsen. **Klagomål till skolan** (`KLAGOMAL_SKOLA`, ny): rektorn hanterar det enligt huvudmannens rutin. Det skickas inte till styrelsen och syns inte på styrelsens sidor, utom som antal i statistiken. |
| K8 | Till huvudmannen när: klaganden vänder sig till huvudmannen eller styrelsen, klagomålet gäller rektorn eller ledningen, klaganden inte är nöjd med skolans svar, eller det gäller en allvarlig brist (till exempel elevers trygghet, särskilt stöd eller kränkningar som skolan inte har hanterat). Annars till skolan: till exempel maten, schemat, lokalerna, parkeringen, var eleverna ställer skorna, eller en enskild lärares undervisning första gången. Registratorn väljer typ; texten står vid valet. |
| K9 | Ett klagomål till skolan får rektorn som ansvarig och två uppgifter: bekräfta till den som klagade (2 arbetsdagar) och utreda och svara (10 arbetsdagar). |
| K10 | Lyft till huvudmannen: rektorn eller registratorn byter typen till Klagomål till huvudmannen (Ändra rubrik, typ och process). Då startar styrelsens process. Ett klagomål till huvudmannen som har börjat byter inte typ (som förut). |
| K10b | Granskningen 2026-11-18: när ett klagomål till skolan byter typ tas rektorns öppna uppgifter från K9 bort (en rad i loggen var; gjorda uppgifter står kvar). Lyfts det till huvudmannen är rektorn inte längre ansvarig. Byter ett klagomål till huvudmannen till en annan typ räknas styrelsens notis som läst; byts det tillbaka får styrelsen en ny notis. En annan typ än klagomål har inget område. |
| K12 | Granskningen 2026-11-18: ett klagomål till skolan avslutas inte medan det har uppgifter som inte är gjorda (409, som för elevärenden). I rektorns Väntar på dig står klagomålet en gång, som nästa uppgift. |
| K11 | Båda typerna har ett område (`arende.omrade`): Undervisning och bedömning, Bemötande, Trygghet och studiero, Stöd och elevhälsa, Måltider, Lokaler och miljö, Schema och organisation, Annat. Statistiken räknar per område. |

## Styrelsens meny

| # | Regel |
|---|---|
| M8 | Styrelsens meny: **Idag**, **Sök**, **Personer**, **Elevärenden**, **Statistik**. |
| M9 | **Idag** (`/huvudman`) har först Att göra, sedan Anmälningar och larm, sedan Klagomål (bara Klagomål till huvudmannen, K7), sedan personuppgiftsincidenterna. `/klagomal` finns kvar (länkar i mejl), med samma lista. |
| M10 | **Sök** (`/huvudman/sok`): fritext, sort (anmälan om kränkning, frånvaro, larm, klagomål till huvudmannen, elevärende), år och läge (öppna, avslutade). Bara det styrelsen redan får se, med samma tvättade text och alias som på sidorna. Inga handlingar, inga namn. Samma roller som Idag. |

## Statistiken

| # | Regel |
|---|---|
| ST9 | Perioden är en månad (standard: den här månaden), en vecka eller ett år. Varje siffra jämförs med föregående period och samma period året innan. En period som pågår jämförs fram till samma dag. |
| ST10 | Bara det som styrelsen ansvarar för, det viktigaste först: kränkande behandling, klagomål (till huvudmannen och till skolan per område), frånvaro och larm, styrelsens uppföljning, personuppgiftsincidenter, begäran om allmänna handlingar och överklaganden. Diariets siffror och Att göra står inte i statistiken. |
| ST11 | "Lagens steg i tid" heter **Klart inom tidsfristen**. Tabellerna säger Klart i tid, Klart för sent, Försenat och Pågår. |
| ST12 | Varje del går att fälla ihop (`details`), med siffran och jämförelsen i raden. Varje del har ett diagram över de senaste 12 perioderna jämfört med året innan. Nyckeltalen har ett litet diagram. |

## Andra omgången (användaren 2026-11-16, efter a2b39a0)

Användaren: siffrorna i rutorna under diagrammen står inte i linje ("wrongly aligned"). Styrelsen möts mitt i månaden och
inte alltid samma datum: det ska gå att välja ett eget datumintervall. Styrelsens sidor är tråkiga: de ska se bättre ut och
ha färg på alla sidorna ("think like an ad").

| # | Regel |
|---|---|
| ST13 | Rutorna med fakta (under diagrammen): talet överst och i linje i alla rutor, texten under. |
| ST14 | **Egna datum**: Visa per har ett fjärde val, Egna datum, med Från och Till (till exempel från förra styrelsemötet till i dag). Jämförelsen är lika många dagar närmast före och samma datum året innan. Diagrammen visar de 12 senaste perioderna med samma längd. Pilarna flyttar intervallet lika många dagar. Till efter i dag blir i dag; Från efter Till byter plats. Längst fem år. Exporten heter `styrelsen-statistik-<från>_<till>`. |
| SU1 | Styrelsens sidor har en egen topp: en färgad yta med sidans namn, en kort rad om vad sidan är till för och de viktigaste talen som färgade rutor som leder till rätt del (Idag, Sök och Statistik). Personer och Elevärenden har samma topp, också med tal (rättat efter granskningen 2026-11-18: koden och testet visar tal). Ett tal utan något att leda till (en tom lista) är en ruta utan länk. |
| SU2 | **Ämnesfärger** (regel F7 i `2026-11-14_utseende.md`): på styrelsens sidor har varje ämne en egen färg, samma på alla sidorna: kränkande behandling rosa, klagomål blågrönt, frånvaro och larm orange, styrelsens uppföljning indigo, personuppgiftsincidenter plommon, allmänna handlingar och registerutdrag himmelsblått. Färgen står på delens ikon, kanten, talet, diagrammet och etiketten i Sök. Alltid med text (F5). Statusfärgerna (F4) används som förut. |
| SU3 | Statistiken: nyckeltalen som stora färgade kort i ämnets färg, diagrammen i ämnets färg (året innan i en ljusare ton). |
| SU4 | Idag: Att göra som kort i ämnets färg; delarna med ämnets färg. Sök: sökrutan i toppen, etiketten för sort i ämnets färg. |

Inga nya beroenden, ingen ny JavaScript. Ingen ändring av vad som visas eller vem som ser det.

## Läget

- 2026-11-16: planen skriven.
- 2026-11-16: byggt, inte committat. Statistiken (ST9–ST12): `huvudman_statistik.py` omskriven, mallen ny, exporten
  heter `styrelsen-statistik-<period>`. Klagomål (K7–K11): typen `KLAGOMAL_SKOLA`, kolumnen `arende.omrade`,
  `service.OMRADEN`, rektorns två uppgifter (`SKOLA_BEKRAFTA`, `SKOLA_SVARA`), texten vid valet (`_klagomal_val.html`).
  Meny och sidor (M8–M10): Idag (`/huvudman`, med klagomålen), Sök (`/huvudman/sok`, `huvudman_ansvar.sok`).
  Test: `test_huvudman_statistik.py` (omskrivet), `test_klagomal_skola.py`, `test_huvudman_idag_sok.py`.
  Handböckerna för styrelsen, registratorn och rektorn.
- 2026-11-16: committat a2b39a0 (full189: 1958 passed), driftsatt på demon. Live: styrelsens meny och Idag, Sök med träffar, statistiken med alla delar, PowerPoint går att ladda ner, rektorn får 403 på Sök och Statistik, registratorn ser båda typerna av klagomål och texten vid valet.
- 2026-11-16: andra omgången (ST13, ST14, SU1–SU4) byggd. Egna datum i statistiken, talen i rutorna överst, styrelsens topp och ämnesfärger (F7) på Idag, Sök, Statistik, Personer och Elevärenden. Test: `tests/test_styrelsen_utseende.py`. full190: 1975 passed.
- 2026-11-16: committat 302c140, driftsatt på demon. Live som styrelsen: toppen med talen på alla fem sidorna, egna datum 15 okt–16 nov med jämförelse, PowerPoint heter 2026-10-15_2026-11-16. Rektorn får 403, revisorns Elevärenden utan topp.
- 2026-11-18: granskningen (rev-styrelse1) åtgärdad, inte committad: K10b och K12 byggda (`service.arende_andra`,
  `_klagomal_inte_till_skolan`, loggrad när rektorn blir ansvarig och området i loggraden när ärendet skapas,
  `guide.att_gora`, `/api/arenden/{id}/avsluta`). Test: `tests/test_klagomal_skola_granskning.py`; Sök-testet har data;
  statistiktestet har sina kontroller tillbaka. Kvar: klassnamn ur registret i tvättningen (F5), redan avslutade
  klagomål till skolan med öppna uppgifter i statistiken.
- 2026-11-18: K13 och K14 byggda, inte committade. K13: `eht_anonym.pseudonymer` byter klassnamn ur registret mot
  `[klass]`, och `huvudman_ansvar.alias_till_namn` låter `[klass]` stå kvar. Klagomålens texter tvättas om en gång
  (AI-stödet), och väntar under tiden. K14: `huvudman_statistik._data` (`kls_uppg`). Test: `tests/test_k13_k14.py`.
  Kvar: anonyma kopior av elevärenden som redan är gjorda tvättas inte om.

## Granskningen 2026-11-18: två öppna frågor (användaren 2026-11-18: "do as suggested")

| # | Regel |
|---|---|
| K13 | Klassnamn ur skolregistret (`person.klass`, till exempel "Förskola Ekorren") räknas som uppgifter som kan peka ut en elev. Tvätten av rubriker och texter (`eht_anonym.pseudonymer`) byter dem mot `[klass]`, som andra klassbeteckningar. Det gäller all anonymisering, också elevärendena: strängare, inte svagare. En kopia eller tvätt sparad före K13 skrivs inte om: klassnamnet byts när den visas (`eht_anonym.utan_klassnamn`), utan AI-stödet, så att inget döljs i väntan på en ny tvätt. |
| K14 | "Klart inom tidsfristen" och "Försenat" räknar bara uppgifter i öppna ärenden och gjorda uppgifter. En öppen uppgift i ett ärende som redan är avslutat (före K12 gick det att avsluta så) räknas inte. Inga sparade uppgifter skrivs om. |
