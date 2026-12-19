# Analys av hela webbtjänsten, natten till 2026-11-03

Underlag: koden efter rundan med statistik och utdrag (2026-11-02), demon med demodata, mätningar av svarstider per
roll, och det jag såg när jag byggde exporten. Den här analysen kompletterar
[UX-genomgången av alla roller](2026-11-02_ux_genomgang_alla_roller.md). Den tar inte upp samma saker igen.

Förslagen står i ordning, det viktigaste först. Varje förslag säger vad, varför och ungefär hur stort det är
(S = timmar, M = en dag, L = flera dagar).

## Läget i korthet

- Kod: 41 000 rader Python i `src/diarium`, 86 mallar, 2 400 rader JS och 2 600 rader CSS.
  Det finns 197 testfiler och fler än 1 560 tester.
- Svarstider med demodata: alla sidor under 170 ms. Långsammast är `/sakerhetskopia` (160 ms, räknar storleken på
  alla filer i kopiorna), `/installningar` (140 ms) och `/begaran` (110 ms).
- Säkerhetshuvuden finns (CSP, X-Frame-Options, nosniff, Referrer-Policy). CSRF-skydd finns. Inloggning har två steg.
- Det som saknas för att gå i drift: inloggning med Google, SS12000 (elevregistret) och riktiga
  e-postuppgifter. De väntar på uppgifter från skolan.

## 1. Dataskydd och sekretess (viktigast)

1. **Sekretessmarkering på elevärendenas handlingar i efterhand (S).** När jag gjorde utdraget såg jag att
   handlingarna i elevärendena i demon saknar `sekretess_lagrum` (till exempel 2026-0009-00046 till 00060). Beslutet
   från 2026-11-02 är att OSL 23 kap. 2 § andra stycket gäller som standard. Nya handlingar får det, men äldre har det
   inte. Utdraget skyddar dem ändå (elevärenden är alltid sekretess när det maskas). Diariet, söklistan och
   utlämningen litar däremot på markeringen. Förslag: en migrering som sätter lagrummet på alla handlingar i
   elevärenden som saknar det, och loggar det som SYSTEM.
2. **Få ärenden i statistiken (S–M).** `/eht/statistik` varnar när urvalet har färre än 5 ärenden. Varningen följer
   nu med i filen när man laddar ner. Siffrorna visas ändå. Förslag: visa "färre än 5" i stället för små tal (1–4) när
   urvalet är snävt. Gör det på sidan och i filen, för klass och kön. Rektorn behöver ibland de exakta talen, så det
   kan vara ett val som bara EHT ser.
3. **Maskning finns inte i demon (S).** Demon har inga maskningar alls. Därför går det inte att visa hur en maskad
   handling ser ut i utlämningen eller i det maskade utdraget. Förslag: lägg till en godkänd maskning i seeden.
4. **Utdrag utan maskning (S).** (Gjort 2026-11-22.) Utdrag utan maskning kräver nu en anledning
   (`sakerhetskopia_rutter.py`, `X-Fel-Falt: anledning`), som sparas i loggen och syns för revisorn i loggexporten.
   Test: `tests/test_utdrag.py::test_utdrag_utan_maskning_kraver_anledning_och_syns_for_revisor`.

## 2. Export, import och arkiv

1. **Fråga Exempelkommun vilket format de vill ha (inget att bygga ännu).** Jag kunde inte se vilket e-arkiv eller
   diariesystem kommunen har. Utdraget (Excel, CSV och JSON) går att läsa in i de flesta system. Arkivpaketet följer
   Riksarkivets FGS, som e-arkiven tar emot. Skicka en fråga till kommunarkivet (kommunarkivet@exempelkommun.se). Fråga om
   FGS-version, om de vill ha PDF/A och hur de vill få paketet. Ett provpaket med en period kan följa med.
2. **Ladda upp en export på sidan (M).** I dag måste en export ligga i exportmappen på servern för att den ska gå att
   läsa in. Om man kan ladda upp den på sidan blir en flytt till en ny server lättare. Den ska ha samma kontroll
   (kontrollsummor och loggkedja) och en kopia först.
3. **Stora utdrag (M).** (Gjort 2026-11-22.) `utdrag.skapa` strömmar nu originalfilerna direkt från filförrådet till
   zip-filen i 1 MB-block med löpande SHA-256 (`_stromma_fil`), så minnesåtgången förblir låg även vid stora utdrag.
   Test: `tests/test_utdrag.py::test_utdrag_strommar_filer_till_zip`.
4. **Utdrag i schemat (S).** Ett maskat utdrag en gång per termin kan göras av schemat, som kopian.

## 3. Prestanda

1. **Chatten svarar långsamt (M).** Det står kvar sedan tidigare. Anropen till den lokala modellen har en timeout på
   900 s (`chatt.py`). Förslag: strömma svaret till sidan och visa vad AI-stödet gör ("Söker i diariet ...").
   Sänk också timeouten för enkla frågor.
2. **`/sok` gör en fråga per rad (S).** Detta står också kvar. Det märks inte med demodata (67 ms), men det växer
   med diariet. Förslag: hämta ärendenummer, filer och brickor i en fråga per sida.
3. **`/sakerhetskopia` går igenom alla filer (S).** (Gjort 2026-11-22.) Mappstorlekar för kopior, exporter och
   arkivpaket sparas när jobbet avslutas (`installning.paket_storlekar` + minnescache nycklad på sökväg och mtime) så
   att `os.walk` inte körs vid sidvisning. Test: `tests/test_backup_jobb.py::test_storlek_cachas_utan_ny_os_walk`.

## 4. Kod och underhåll

1. **Tre mycket stora moduler (L, i små steg).** `api.py` (4 800 rader), `service.py` (4 500) och `ui.py` (4 300)
   har många områden blandade. Förslag: dela upp dem efter område, som `eht.py` redan är: begäran, handlingar,
   säkerhetskopia och inställningar. Gör ett område i taget, och låt testerna gå igenom efter varje steg.
2. **Importer inne i funktionerna.** Många vägar importerar inne i funktionen för att undvika cirkelimporter. Det
   döljer beroenden. Det blir lättare att rätta när modulerna är uppdelade.
3. **Statistiken som rapport (gjort nu).** Båda statistiksidorna bygger nu en rapport som både sidan och filen
   använder. (2026-11-21: behåller de tillgänglighetsanpassade HTML-mallarna ovanpå samma delade dataunderlag och
   säkrar likheten med testet `tests/test_statistik_ladda_ner.py::test_statistik_sidor_och_rapport_har_samma_nyckeltal`.)

## 5. Drift

1. **En hälsokontroll (S).** Det finns ingen sida som säger om tjänsten, databasen, jobben och AI-modellen fungerar.
   Förslag: `/halsa` (utan inloggning, bara "ok" eller "fel" per del), för kommunens övervakning.
2. **Påminnelse när provläsningen är för gammal (S).** (Gjort 2026-11-22.) `epostnotis.provlas_larm` mejlar aktiva
   systemadministratörer en gång när `PROVLAS`-jobben misslyckats två gånger i rad; en lyckad provläsning återställer.
   Test: `tests/test_epostnotis.py::test_provlasning_misslyckad_tva_ganger_mejlar_sysadmin`.
3. **Sammanfattning i mejl (M).** (Gjort 2026-11-21.) Frivilligt veckomejl på måndag morgon från kl. 7.30
   (`epostnotis.vecka`, kolumner `epost_vecka`/`epost_vecka_at` på `anvandare`, val under Mitt konto), med bara antal
   och länkar (inga namn eller rubriker). Test: `tests/test_epostnotis.py::test_veckosammanfattning_pa_mandag_utan_namn`.

## 6. För användarna

1. **Statistik över tid i elevhälsan (gjort nu).** Visa per och Från–Till fungerar som i diariet. Snabbval finns
   för det här läsåret, förra läsåret och de senaste 12 månaderna.
2. **Jämförelse med samma period året innan, också i diariets statistik (S).** (Gjort 2026-11-22.) `/statistik`
   och `/statistik/export` visar nu samma jämförelse med samma period ett år tidigare (`fjol`) i nyckeltalen,
   ingresserna och exportformaten. Test: `tests/test_statistik_ladda_ner.py::test_diariets_statistik_jamfor_med_aret_innan`.
3. **Rundturen täcker sidan (S).** Rundturen för EHT ligger över statistiksidan första gången, och man måste stänga
   den för att se siffrorna. Den bör starta på `/eht` och inte på en sida man har gått till själv.

## Det jag gjorde i den här rundan

- Brickan "Senast i dag": orange kant och text utan fyllning, som de andra brickorna (också i mörkt tema).
- Åtgärder: datumrutan står i linje med de andra fälten när rubriken är lång.
- `/eht/statistik`: Visa per (vecka, månad, kvartal, läsår, år), Från och Till, snabbval, jämförelse med samma
  period ett år tidigare. Urvalet på årskurs, klass och kön finns kvar.
- Ladda ner på båda statistiksidorna: allt som sidan visar, i Excel (ett blad per del, med diagrammet), CSV, PDF,
  PowerPoint (en bild per del), JSON, SVG och PNG (alla diagram i en bild).
- Utdrag för en period med eller utan maskning (zip med Excel, CSV, JSON, filerna och kontrollsummor, eller bara
  Excel). Arkivpaketet (FGS) för en period. En hel export går att läsa in på sidan, med en kopia först.
