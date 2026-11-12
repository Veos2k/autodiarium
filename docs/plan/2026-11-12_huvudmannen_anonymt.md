# Huvudmannen ser allt anonymt, men känner igen samma person i flera ärenden

Beställning (användaren 2026-11-12, i sessionen): "make sure anything the board/styrelse/huvudman (same entity) sees is
anonymized, but that it is still able to see cases associated to each person. This is to be able to recognize when the
same person is involved in different cases over time."

Den här filen är planen och arbetsläget. Den uppdateras efter varje steg, så att en annan agent kan ta över.
Läs **Ta över** först. Planen är skriven av seniorn (stark modell) på användarens beställning.

## Ta över

- Föregående arbete: `docs/plan/2026-11-11_granskning_sondag_till_onsdag.md` (klart och driftsatt, HEAD `06a2f7c`).
- Det här kravet ändrar två saker som fanns: (1) klagomålets sida för huvudmannen visade fritext och filer i klartext
  (byggt 2026-11-10 och 2026-11-11), (2) beslutet 2026-10-25 att det inte ska gå att se vilka ärenden en elev finns i.
  Det andra gäller kvar för revisorn. För huvudmannen gäller nu regel H2 och H3.
- Varje steg: test som går rött först, via HTTP (AGENTS.md T1), med riktiga namn i ärendet och en kontroll att de
  inte står på någon av huvudmannens sidor (T3, T4).
- **Läget 2026-11-12: allt i planen är byggt, testat och driftsatt.** Nästa lediga nummer: `/tmp/natt/v3/commit132.txt` och `/tmp/natt/v3/full132.log`.
- 2026-11-12, efter S4: demon är nollställd (användarens ord i dag). Den gamla demon ligger kvar i
  `/tmp/diarium-demo-2026-11-12`. Tre klagomål är skapade genom sidorna, med personer ur registret: 2026-0016 (hela kedjan,
  brist konstaterad, åtgärdat), 2026-0017 (väntar på rektorns yttrande), 2026-0018 (nytt, inte kvitterat). Idrottsläraren
  finns i tre kränkningsärenden och i 2026-0018, så samma alias syns i fyra ärenden.
- Fel som demon visade: en äldre tvätt skrev över en nyare. Varje ändring startar en tvätt, och AI-stödet är långsamt, så
  en tvätt som började före en ny fråga blev klar sist och sparade sin kopia utan frågan. Nu sparar `klagomal.anonymisera`
  bara det som stämmer med texten när den skriver, och behåller det som redan är sparat och stämmer (`BEGIN IMMEDIATE`).
  Test `test_en_aldre_tvatt_skriver_inte_over_en_nyare`. Hjälptexten vid "Hur nås klaganden?" sa "Syns för styrelsen";
  rättad.
- Fler fel som demon visade (samma dag): AI-stödet tog bort skolenhetens namn, och en handling utan beskrivning stod som
  "Texten kontrolleras innan den visas." i underlaget. Nu står huvudmannens namn och enheter (Inställningar) kvar
  (`eht_anonym.huvudmannens_namn`): de pekar inte ut någon person, och styrelsen behöver veta vilken enhet klagomålet
  gäller. En handling utan beskrivning heter "Handling" och väntar inte. Underlaget går inte att skapa om väntetexten
  står någonstans i det. Test `test_huvudmannens_enhet_star_kvar_och_handling_utan_beskrivning_vantar_inte`.
- Demon nollställd en gång till efter rättningarna (bf431da, full133: 1694 passed), så att underlaget i det avslutade
  klagomålet är byggt av den rättade koden. Den förra demon ligger i `/tmp/diarium-demo-2026-11-12b`. Klagomålen är nu
  2026-0015 (avslutat, brist), 2026-0016 (väntar på rektorns yttrande) och 2026-0017 (nytt). Kontroll som Hugo Huvudman:
  29 sidor utan namn, underlaget utan namn och utan väntetext, enheten står kvar. Nästa lediga nummer:
  `/tmp/natt/v3/commit134.txt` och `/tmp/natt/v3/full134.log`.

## Varför

Huvudmannen ansvarar för verksamheten och ska följa upp kränkningar, frånvaro och klagomål (skollagen 4 kap. 7–8 §§,
6 kap. 10 §, 7 kap. 19 a §). För det behövs vad som hände, hur skolan hanterade det, och om samma person återkommer.
Det behövs inte vem personen är. Uppgifterna omfattas av sekretess (OSL 23 kap. 2 §), och färre ska se namn än i dag.

Ärligt om ordet: det här är **pseudonymisering**, inte anonymisering i dataskyddsförordningens mening. Samma person har
samma alias, och skolan kan koppla aliaset till personen. Uppgifterna är alltså fortfarande personuppgifter. I en liten
skola kan sammanhanget ibland räcka för att förstå vem det gäller. Det går inte att bygga bort.

## Regler

| # | Regel |
|---|---|
| H1 | Rollen HUVUDMAN ser aldrig ett namn, en kontaktuppgift, en klass eller en fritext som inte är tvättad. Det gäller varje sida och varje fil som rollen når (`auth.HUVUDMAN_VAGAR`). Hellre ingen text än en text med namn: en text som inte är kontrollerad än visas inte |
| H2 | Varje person i skolregistret (`person`) har ett **alias** för huvudmannen: *Elev 17*, *Personal 4*, *Vårdnadshavare 9*. Numret sätts första gången personen syns för huvudmannen och ändras aldrig (tabellen `huvudman_alias`). Samma alias på alla huvudmannens sidor |
| H3 | Huvudmannen kan öppna ett alias och se ärendena där personen finns: sort, ärendenummer, datum, läge och personens del (utsatt, utsatte någon, såg det). Sidan **Personer** listar alias som finns i flera ärenden först |
| H4 | En deltagare som inte är kopplad till skolregistret har ingen säker identitet. Den får en bokstav som bara gäller i det ärendet (*Elev A*), som i dag, och finns inte på sidan Personer. Två personer med samma namn ska aldrig slås ihop |
| H5 | Fritext tvättas i två steg, som de anonymiserade elevärendena (`eht_anonym.py`): koden byter deltagarnas namn mot alias, andra namn i registret mot `[namn]`, och tar bort klasser, e-post, telefon och personnummer. Sedan listar AI-stödet det som fortfarande kan peka ut någon, och koden tar bort det. AI-stödet skriver aldrig om texten. Svarar AI-stödet inte visas texten inte |
| H6 | Klagomål: huvudmannen ser stegen, datumen, alias för de inblandade, tvättad text (rubrik, vad det gäller, frågor, svar, händelser, motivering, handlingarnas beskrivningar) och underlaget. Aldrig hur klaganden nås. Huvudmannen öppnar inga filer utom underlaget, och underlaget byggs av den tvättade texten |
| H7 | Undantag, medvetna: namnen på styrelsens egna ledamöter i jävsanteckningen (styrelsen skriver dem själv), och namnet på den som bereder ärendet (en användare i sin roll). De är inte personer i ärendet |
| H8 | Revisorn ser de anonymiserade elevärendena som förut, med bokstäver per ärende. Revisorn får inget alias och ingen sida Personer (beslutet 2026-10-25 gäller kvar där) |
| H9 | Inget av det här ändrar vad rektorn, elevhälsan och registratorn ser. Alias visas inte för dem och sparas inte i ärendet |

## Steg

| Steg | Vad | Väg, sida, test | Läge |
|---|---|---|---|
| S1 | Alias (H2, H4): tabellen `huvudman_alias`, funktionerna i `eht_anonym.py`. Sidorna **Personer** `GET /huvudman/personer` och `GET /huvudman/personer/{alias}` (H3). Kolumnen Personer på Anmälningar och larm och på Elevärenden | `tests/test_huvudman_alias.py` | **Klar** (commit129). Riktade tester gröna |
| S2 | Det anonymiserade elevärendet visar alias i stället för bokstäver för huvudmannen (H2). Kopian i `arende.anonym` ändras inte: bytet görs när sidan visas, så revisorn ser bokstäverna som förut (H8) | samma testfil | **Klar** (commit129). Riktade tester gröna |
| S3 | Klagomålet (H5, H6, H7): tvättad kopia per klagomål (`klagomal.anonym`, `anonym_nyckel`), gjord i bakgrunden efter varje ändring och av agentens slinga. Huvudmannens sida visar bara kopian. Kontaktuppgiften visas inte. Filvägen släpper bara igenom ett underlag som är byggt av kopian | `tests/test_klagomal_anonymt.py`; ändrar `tests/test_klagomal_atkomst.py` (huvudmannen läser inte längre bilagor) | **Klar** (commit130). Riktade tester gröna |
| S4 | `docs/reference/` (http-api, data-model, roles, code-map), hela sviten, driftsättning, kontroll på demon som Hugo Huvudman | – | **Klar.** full131: 1691 passed. Driftsatt (45fc127) och kontrollerat på demon |

## Inte med nu

- Maskade kopior av klagomålets handlingar för huvudmannen. I dag: huvudmannen läser underlaget, och ber rektorn eller
  registratorn om mer. Maskningsverktyget för utlämnande finns och kan återanvändas senare.
- Alias för personer som inte finns i skolregistret (H4).

## Logg

- 2026-11-12: Planen skriven efter genomgång av vad huvudmannen ser i dag: `/huvudman` (inga namn, ingen fritext),
  `/elevarenden` (anonymiserade kopior med bokstäver per ärende), `/klagomal` (fritext, kontaktuppgift och filer i
  klartext: bryter mot kravet).
- 2026-11-12: S1 och S2 klara. Tabellen `huvudman_alias` fylls av utlösare när en person läggs i ett ärende (ingen skrivning när huvudmannen tittar), och av en migrering för dem som redan fanns. Funktionerna ligger sist i `eht_anonym.py` (`arende_alias`, `personer`, `person_arenden`, `med_alias`). Nya sidor `/huvudman/personer` och `/huvudman/personer/{alias}`, makrot `_alias.html`, kolumnen Personer på Anmälningar och larm och på Elevärenden. Det anonymiserade elevärendet visar alias för huvudmannen genom ett byte när sidan visas; kopian är oförändrad och revisorn ser bokstäverna. Testfil `tests/test_huvudman_alias.py` (4 tester). Nästa: S3, klagomålet.
- 2026-11-12: S3: testerna är skrivna (`tests/test_klagomal_anonymt.py`, 5 tester, röda). Utformning: den tvättade kopian sparas per text i `klagomal.anonym` som `{nyckel: {h: kontrollsumma av originalet och namnkartan, t: tvättad text}}`, så att bara en ändrad text väntar på ny kontroll. Kontrollen körs i bakgrunden efter varje ändring i klagomålet, när huvudmannen öppnar en sida med text som väntar, och av agentens slinga. Huvudmannen ändrar inte skolans text (bara beredare och sina egna steg). En deltagare i ett diarieärende kopplas till registret när namnet finns exakt en gång (annars får klagomålets personer inget alias).
- 2026-11-12: S3 klart. `klagomal.py`: `_kallor`, `tvattad`, `anonymisera`, `vantande_anonym`, `_for_huvudmannen`; `vy` och `for_huvudman` ger rollen HUVUDMAN den tvättade texten och alias. Tvätten körs i bakgrunden efter varje ändring (också när ärendet skapas, rubriken ändras eller en deltagare läggs till), när huvudmannen öppnar en sida där något väntar, och i agentens slinga. Huvudmannen får 403 på skolans fält i `/falt`. Underlaget byggs alltid av den tvättade texten (409 medan något väntar), och `fil_i_klagomalet` släpper bara igenom ett sådant underlag. En deltagare i ett diarieärende kopplas till registret när namnet finns exakt en gång (`api._person_i_registret`). Testfil `tests/test_klagomal_anonymt.py` (5 tester); de tre äldre klagomålsfilerna har fått `conftest.klagomal_ai`, och ett test i `test_klagomal_atkomst.py` är omskrivet med anteckning (T2). Nästa: S4.
- 2026-11-12: S4 klart. Hela sviten full131: 1691 passed (full130 förstördes: jag startade två körningar samtidigt, regel T5, och stoppade båda). Driftsatt på demon. Kontroll som Hugo Huvudman via HTTP: 28 sidor (Anmälningar och larm, Personer, sex alias, alla klagomål, sex anmälningar, de anonymiserade elevärendena) genomsökta efter 66 namn och namndelar ur ärendena: inga träffar utom användaren själv i listan över beredare (regel H7). AI-stödet (den riktiga modellen) tvättade alla sex klagomål. Revisorn: bokstäver, inga alias, 403 på Personer. Registratorn ser originalet. Iakttagelser: AI-stödet tog bort skolenhetens namn i ett klagomål (hellre för mycket än för lite). Klagomålen i demon har inga deltagare, så de visar inga alias förrän någon läggs till. Underlag från före 2026-11-12 går inte att öppna för huvudmannen; ett nytt måste skapas. **Planen är genomförd.**
