# UX-genomgång av alla roller, natten till 2026-11-02

Underlag: demon på https://alien.1-up.se efter commit `0339ec1` (anmälan i två spår). Jag loggade in som varje roll
och gick igenom sidorna på dator (1280 px) och mobil (390 px). Jag tog skärmbilder, mätte laddtider och sidbredd,
och letade efter fält utan etikett och små klickytor. Jag gjorde också ett helt flöde live: en anmälan med riktig
e-post, länken, personvalet, AI-stödets fråga och svaret.

Bilderna finns i `/tmp/natt/v3/ux2/` (`ROLL_dator_sida.png`, `ROLL_mobil_sida.png`) och mätvärdena i
`/tmp/natt/v3/ux2/ux.json`.

## Det jag redan har rättat (fel, inte smakfrågor)

| Var | Felet | Rättelse |
|---|---|---|
| Idag på mobil (registratorn, rektorn) | Kalendariets rader skrev över varandra: datumbrickan låg i den smala kolumnen för kryssrutor. | Datumet står under rubriken. Samma rättelse för Att anmäla till huvudmannen. |
| Idag och handlingens sida på mobil | Långa filnamn (`imap-<...@mx.google.com>.eml`) gjorde sidan 543 px bred på en 390 px skärm. | Långa ord bryts. |
| Nya taggar att godkänna på mobil | Tabellen klipptes. | Raderna staplas, varje värde med sin rubrik. |
| Rektorns Väntar på dig och elevhälsans chatt | En enstaka kränkning som anmälaren hanterar själv stod som "Ingen ansvarar för det än". | Den räknas inte där. Den syns under Anmälaren hanterar själv på /eht. |
| AI-stödets frågor i en enstaka kränkning | Live: anmälaren svarade "Det var Felix Fält i 1A", och AI-stödet frågade samma sak igen. Det läste bara anmälan, inte svaret. Felix blev inte heller deltagare. | AI-stödet läser svaren (`anmalan_data.svar`). Det får också veta att det inte ska fråga om det som redan är besvarat. Ett namn i svaret kopplas till registret. |
| Kvittot på anmälarens svar | Det stod "elevhälsan hör av sig", fast ingen i elevhälsan läser en enstaka kränkning. | Nu står det att AI-stödet läser svaret och hör av sig om något saknas. |
| Klassknapparna i /anmal | Ordningen var 1A–9A, FA, Förskola. | Ordningen är nu förskola, F, 1–9 (samma som på /eht). |
| Mallen för planen mot kränkande behandling | Ett namn som slutar med punkt ("ek. för.") gav två punkter. | "Huvudman:" står på egen rad. Planen som redan är fastställd i demon har kvar de två punkterna. |

## Behöver ditt beslut (viktigast först)

1. **Sekretess på elevhälsans egna handlingar.** Flera handlingar i elevärenden har ingen sekretessmarkering, fast de
   är utredningar om en elev:
   - 48 "Beslut om åtgärder".
   - 66 "Dokumentation".
   - 67 "Utredning" (se `ADMIN_dator_handlingar_67.png`).
   - 64 och 69 "Anmälan".

   66, 67 och 48 är dessutom godkända automatiskt (beslutet 2026-10-28). AI-stödet satte "Ingen sekretess" på ärende
   17, troligen för att ärendet saknade en elev.

   *Förslag:* varje handling i ett elevärende får minst OSL 23:2 st. 2 som grund. AI-stödet får lägga till, men bara
   en människa får ta bort. Det följer regeln att AI:n aldrig tar bort en sekretessmarkering.
2. **Diariet registrerar sina egna mejl.** Jag testade med diarium@exempelskolan.se som anmälare. Då hämtade diariet
   tre av sina egna utskick (bekräftelsen, kvittot och frågan) och registrerade dem som inkomna handlingar 70–72.
   Ingen slinga uppstod, men risken finns.

   *Förslag:* hoppa över mejl vars avsändare är diariets egen adress. Ett alternativ är att märka dem "Utskick från
   diariet" utan att registrera dem.

   Handlingarna 70–72 och ärendena 2026-0018/0019 är mina testdata. Säg till om jag ska ta bort dem, eller återställ
   demon.
3. **Kompletteringen saknar process.** Handling 73 "Komplettering av anmälan" har `process_kod` tom och allmän status
   ALLMAN. De andra handlingarna i samma ärende har 3.3 och FORE_2027.

   *Förslag:* kompletteringen ärver ärendets process, sekretess och status, precis som anmälan.
4. **Det öppna diariet är avstängt i demon.** `/oppet` ger 404, och revisorns granskning säger "Det öppna diariet är
   avstängt". Är det med flit? Annars går det inte att visa allmänhetens vy i demon.

## Förslag per roll

### Anmälaren (personal utan konto, /anmal)
- Flytta "Vad är det?" (de sex valen) direkt under texten. Då kommer personvalet efter, i steg 2. Valet styr allt
  annat, så det bör komma tidigt. Idag kommer personvalet före valet.
- Gör "En enstaka kränkning som jag hanterar själv" tydligare med en rad under om vad det betyder: "Du följer upp
  själv. Rektorn får inte veta."
- Rutan om 112 tar mycket plats på mobil ovanför formuläret. Den kan bli en rad med en länk "Akut? Ring 112".
- Efter Skicka står bara "Öppna länken i mejlet". Lägg till en knapp "Skicka länken igen", som räknas mot gränsen på
  fem per timme.
- Visa på kvittosidan vad som händer i spår 1: en tidslinje med "AI-stödet läser", "Du får frågor", "Du följer upp
  (datum)" och "Avslutas".

### Registratorn (ADMIN)
- Idag är mycket lång: 4 300 px på dator och 7 000 px på mobil. Väntar på dig nämner "Rättelser att godkänna" och
  "Nya taggar", men de står allra sist, efter Allt som pågår och Sedan sist. *Förslag:* lägg korten i samma ordning
  som stegen, och dölj "Sedan sist" när det är tomt.
- Tabellen Att granska har 21 rader direkt på Idag. *Förslag:* visa de 5 äldsta, och "Visa alla 21".
- Nya taggar har en fylld Godkänn-knapp på varje rad. Den kan bli sekundär, med en fylld "Godkänn alla" överst.
- Handlingar utan beskrivning visar filnamnet (`imap-<...>.eml`). Visa i stället "Mejl från X, ämne Y" tills AI-stödet
  har läst den.
- Registratorn får 403 på `/statistik`. Om det är med flit, ta bort länkar dit för den rollen. Annars, öppna sidan.

### Rektorn (BESLUTSFATTARE)
- Elevärenden står som en lista utan färg under de fyra stegen i Väntar på dig. Ge dem ett eget litet kort,
  "Elevärenden", med antal och de försenade först.
- På /eht/statistik: lägg till en rad för enstaka kränkningar som anmälaren hanterade själv. Visa hur många det var,
  hur många som avslutades av sig själva och hur många som gick vidare till elevhälsan. Det är rektorns underlag för
  det systematiska arbetet och planen.
- Rektorn ser inte en enstaka kränkning alls nu, vilket är rätt enligt beslutet. Överväg en veckosammanfattning i
  siffror (inga namn).

### Elevhälsan (EHT)
- "Anmälaren hanterar själv" ligger i kortet Väntar på dig, men det väntar inte på elevhälsan. Flytta det till ett
  eget hopfällt kort under Öppna elevärenden, med antal i rubriken.
- I tabellen Öppna elevärenden bryts rubriken på tre rader, medan Elev-kolumnen är bred. Ge rubriken mer plats, eller
  korta "Anmälan om kränkande behandling" till "Kränkning".
- På ärendets sida (spår 1) står notisen "Anmälaren hanterar kränkningen själv" i varningsfärg. Den är information,
  inte en varning. Ge den neutral färg, och flytta "Ta över ärendet" in i samma ruta.
- Filer och anteckningar: anmälan står med Från "Skolan", fast den kom från anmälaren. Kompletteringen står med Från
  "Kom in utifrån". Samma källa bör ha samma ord.
- /eht/personer/{id} tog 2,5 s att ladda. Det var den långsammaste sidan för EHT.

### Huvudmannen
- Sidorna är enkla och tydliga.
- *Förslag:* en översikt per läsår, med antal anmälningar, larm och läget (avslutade och pågående). Huvudmannen
  ska följa upp, och nu måste den räkna själv.

### Revisorn
- Granskningen blir 30 000 px på dator och 41 000 px på mobil, med 25 handlingar och 7 kontroller var.
- *Förslag:* en handling i taget, med "3 av 25" och Nästa. Lägg till en knapp "Allt OK för den här" som sätter alla
  sju till OK.

### Systemadministratören
- Inställningarna är väl ordnade i grupper. Inga fel hittades.
- På mobil har Idag samma breddfel som registratorns. Det är rättat.

### Alla roller, mobil
- Den svävande AI-figuren nere till höger täcker text på mobil (datum och brickor i listor). Gör den mindre på smala
  skärmar, eller låt den gå att flytta eller dölja.
- Många länkar och kryssrutor är mindre än 24×24 px. Det gäller särskilt på /sok (cirka 250) och i revisorns
  granskning. Det är under WCAG 2.5.8. Störst nytta ger större radioknappar och kryssrutor i tabellerna.

## Mätvärden i korthet
- Alla sidor laddade under 1,2 s utom tre: `/eht/personer/7` (2,5 s), rektorns `/statistik` (2,4 s) och första
  `/granskning` (3,3 s).
- Inga JavaScript-fel, utom 403/404 på sidor som rollen inte har.
- Fält utan etikett: inga riktiga. Datumfälten har ett dolt kalenderfält som redan är `aria-hidden`.

## Fynd 2026-11-16: revisorn och portalen såg det som var dolt i diariet

Användaren: "i notisen om AI-stödets säkerhet vid intaget … nämner AI-stödet Karin Svensson och Elsa, men avsändaren är
sekretessmarkerad … ska revisorn komma åt varje handling och ärende i full, inklusive känsliga GDPR-uppgifter?"

Fynd (handling 2026-00017 på demon): `handling.ai_sakerhet_skal` innehöll AI-stödets motivering ordagrant, med namn.
Sidan `/handlingar/{id}` skrev ut den till alla som får öppna handlingen. Maskeringen för revisorn gällde bara
`avsandare`, `mottagare` och `beskrivning`. Samma läcka fanns i `ai_skal` (ogranskad handling) och i `rattelse.orsak`
(ett rättelseförslags skäl är samma AI-mening).

Användaren 2026-11-16, efter första rättningen: maska inte hela beskrivningen, bara namn på förälder eller elev.
Beskrivningen kontrolleras redan när den skrivs (`service.validate_beskrivning`: personnummer, e-postadress, och ord
ur de dolda fälten). Revisorn **ska** kunna läsa en maskerad version av ett dokument, men aldrig ett omaskerat original
med känsliga uppgifter.

| # | Regel |
|---|---|
| RV1 | AI-stödets bedömning vid intaget syns inte alls för revisorn: rutan "AI-stödets säkerhet vid intaget" med sina skäl visas bara för dem som arbetar i diariet (ADMIN, SYSADMIN, BESLUTSFATTARE). `ai_skal` och ett rättelseförslags skäl (`rattelse.orsak`) visas som [sekretess] (användaren 2026-11-16: "ta bort hela AI-stödets kommentar ur revisorns vy"). |
| RV2 | Av ett sekretessmarkerat dokument får revisorn den **maskerade versionen** (`fil.roll = 'MASKERAD'`, `harledd_fran` till originalet), med skäl och logg som förut. Finns ingen maskerad version lämnas inget ut: 403 med samma svar som `/begaran`. Originalet lämnas aldrig ut. |
| RV3 | Beskrivningen maskas inte som helhet. Den kontrolleras när den skrivs (personnummer, e-postadress, ord ur de dolda fälten). Namn på förälder eller elev som ändå står där hör till det som `validate_beskrivning` och sekretessprövningen ska fånga. |
| RV4 | Revisorn ser diariet och loggen, inte det omaskerade innehållet. Samma regel på alla vägar. |

Lagtexten (kontrollerad 2026-11-16 i `docs/lagkallor/`): ingen av texterna ger revisorn i autodiarium rätt till det
omaskerade originalet. OSL reglerar vad som får lämnas ut till andra, inte vad en intern roll får se; GDPR 5.1 c, 25 och
32 kräver att bara den som behöver uppgiften ser den; skollagens revisor (2 kap. 26–27 §§, fristående skolor) gäller
ekonomin, inte elevuppgifter. Användarens regel 2026-11-16: om ingen lag ger revisorn rätten ska det maskas som för
styrelsen och allmänheten. Senioren har läst lagtexten, inte en jurist; ändras bedömningen ska RV2 tas upp igen.

Granskningen 2026-11-18 hittade fler vägar till innehållet. Nu gäller för revisorn:
- Sök, Bläddra och ärendesökningen träffar inte dolda fält, dokumentets text eller filnamn i en markerad handling, och
  visar inget utdrag ur den (`soklista.SKYDDA_INNEHALL`, satt i `auth.eht_grind`).
- Rättelseförslagen syns inte, varken på handlingens eller ärendets sida. I loggexporten står AI-stödets skäl som
  `[AI-stödets skäl]`.
- RV2 skärps: bara en maskerad version som får visas för vem som helst, samma regel som portalen
  (`bladdra.publika_maskade`: beslut om allmän handling där sekretessen inte lämnades ut). En version maskerad för en
  part (vårdnadshavaren) kan ha kvar elevens uppgifter. Samma skydd när AI-stödet har föreslagit en markering som ingen
  har prövat än (`service.revisor_skyddad`). Filnamnet visas inte.
- `/api/formulera` läser handlingens text bara för ADMIN, BESLUTSFATTARE och SYSADMIN (elevhälsan fick den förut).

Test: `tests/test_sekretess_kontroll.py` och `tests/test_revisor_maskerad.py` (hela vägen genom HTTP: maskning, beslut,
revisorn öppnar filen). Varje prov fäller på koden före rättningen.
