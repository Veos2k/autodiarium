# Genomgång av demon som människa – fel att rätta (2026-12-05)

Fem agenter gick igenom demon som Rita, Bo, Eva, Hugo, Rut och Sam (rapporter: /tmp/genomgang/*.md).
Användaren sov och gav fria händer ("det är upp till dig att fatta alla beslut"); användaren kan rulla tillbaka.
Besluten nedan är därför "beslut: denna plan", inte beslut av användaren.

## Fel och beslut

| ID | Fel | Beslut |
|---|---|---|
| G1 (eva-B1, bo-B1) | Rutan "Kan vara en upprepad kränkning" räknar hela händelsens elever, inte ärendets elev | Räkna bara ärendets egna elever |
| G2 (eva-B2) | "Följ upp" får tidsmål före Utred och Åtgärder | Tidsmålet blir aldrig tidigare än Åtgärdernas tidsmål |
| G3 (eva-B4, bo-B5) | Ingen väg att anmäla till huvudman när utredningen visar att det är allvarligt eller upprepat | Ny knapp i rutan "Anmälan till huvudman" (rektor och ärendets ansvariga): välj allvarlig/upprepad/av personal + kort skäl → steget "Anmäl till huvudman" läggs till som vid registrering (skollagen 6 kap. 10 § andra–fjärde st.) |
| G4 (eva-B5, bo-B8) | Åtgärdens "Ansvarig" ignoreras; allt hamnar hos ärendets ansvariga | Är den valda personen en aktiv användare som får arbeta i ärendet, blir uppgiften hens |
| G5 (eva-B6) | "Redan gjord" med datum sparas som gjord idag | Spara det angivna datumet |
| G6 (eva-B7, bo-B3) | `hx-disabled-elt="find button[type=submit]"` hittar ingen knapp | Rätta väljaren överallt |
| G7 (bo-B6) | Personens roll (Utsatt/Utsatte någon) följer med från ett annat ärende | Rollen gäller per ärende |
| G8 (bo-B12) | Anteckning på elevärende får tiden 12:00 i Sök | Rätt tid |
| G9 (hugo-B2) | Klassnamnsfiltret byter ut bokstäver mitt i ord ("knuf[klass]de") | Bara hela ord |
| G10 (hugo-B1) | "Visa namnet på personalen" visar personal utan att säga vilken del de har i ärendet | Visa personens roll i ärendet; vid kränkning av personal ska den som utsatte kunna anges |
| G11 (bo-B2) | Styrelsens text (skriven med Elev 3 osv.) sparas med riktiga namn i en handling "upprättad av" huvudmannen | Se planen för huvudmannen anonymt; handlingen ska innehålla det huvudmannen faktiskt skrev |
| G12 (bo-B4) | Kvittot efter svar till huvudman säger "Anmälan till huvudman är skickad" | Rätt kvitto för svar |
| G13 (rut-sam-B1) | Revisorns loggexport visar AI:s kommentar, sökord och AI-taggar i klartext | Dölj dem som andra fritextfält (regel: revisorn ser inget AI-arbete) |
| G14 (rut-sam-B2) | Den som begärde syns som mottagare på ett sekretessmarkerat svar | Den dolda avsändaren på begäran blir dold mottagare på svaret |
| G15 (rut-sam-B3) | Granskning: "Registrerad … efter" blandar UTC och lokal tid och räknar 24-timmarsblock | Lokal tid, arbetsdagar |
| G16 (rut-sam-B4) | Granskning: tom bedömning sparas | 400 med kort svensk mening |
| G17 (rut-sam-B5) | Granskningsrapporten har dubbla rader per handling | Senaste bedömningen per handling |
| G18 (rita-B1) | Kvittot efter "Godkänn markerade (8)" talar om en handling | Kvitto i plural med antal |
| G19 (rita-B3) | GDPR-begäran: AI söker innan namn och e-post är ifyllda och säger att de saknas | AI-sökningen använder avsändaren i e-posten, eller körs om när uppgifterna fylls i |
| G20 (rita-B6) | Statistik räknar fel andel klara i tid och saknar utfallet "Inga handlingar fanns" | Rätt räkning, rad för utfallet |
| G21 (bo-B9, rita-B2) | Beslutssidan visar inte att en handling är "Från före 2027 (inte allmän)" | Visa det på begäran och beslutssidan |
| G22 (bo-B10) | Sök, Bläddra och Statistik visar olika antal handlingar | Utred; rätta det som är fel, förklara det som är avsiktligt |
| G23 (bo-B11) | "median 1 dagar" | "1 dag" |
| G24 (bo-B13, rita-B5) | Beslut "i sin helhet" fast handlingen maskades; beslutssidan stoppar inte när AI säger "hör troligen inte till begäran" | Beslutstexten ska följa det som lämnas ut (maskning = delvis avslag med lagrum och överklagandehänvisning); tydlig varning på beslutssidan |
| G25 (bo-B14) | GDPR-begäran (art. 15) får TF-beslut och TF-mall | Registerutdrag ska ha art. 15-information (ändamål, kategorier, mottagare, lagringstid, rättigheter, IMY, källa) |
| G26 (bo-U3) | Beslutssidan säger både att begäran är borta från och står kvar på Väntar på dig | En sann text |
| G27 (bo-V4/V5, eva-V1/V3, hugo-V5/V8, rita-V2) | AI-panelen "Fråga AI" öppnar sig själv och täcker knappar och fält | Panelen öppnas bara av användaren; ett klart AI-jobb syns som en liten markering och ett kvitto. Dubbla meddelanden och "Öppna Öppna" rättas |
| G28 (eva-V2, rut-sam-V5) | Den fasta toppraden är genomskinlig och på mobil cirka 300 px hög | Tät bakgrund; kompakt på mobil |
| G29 (hugo-V2, rut-sam-V3) | Rubriker visar "[klass]" som ser ut som en ifylld mall som gått fel | Läsbar ersättning (till exempel årskurs) för nya rubriker; visning av gamla |
| G30 (bo-V3, rita-V4) | Ankarhopp hamnar under toppraden; fel menyval markeras som aktivt | scroll-margin-top; rätt aktivt menyval |
| G31 (rut-sam-V6) | Granskning på mobil: OK/Avvikelse/Ej relevant ligger utanför skärmen | Valen under varje kontroll på smal skärm |
| G32 (övriga V) | Små text- och layoutfel: plural, "Ejsatt", tom Resultat-ruta, rundturens text och placering, dubbla steg på Idag, siffror som inte stämmer efter verifiering, PDF-tecken i statistikexporten, demodata med "?" i stället för tankstreck | Rätta var för sig |
| G33 (rita-U1) | Att granska: en grön handling som jag kryssade ur är ikryssad igen efter omladdning | Valet består (regel: UI-läget ska bestå) |
| G34 (rita-U2, U19) | Ändrad sekretess: meddelandet nämner knappen "Spara ändringen" som inte finns; två sparknappar förvirrar | Felet visas vid formuläret med rätt knappnamn; ett tydligt flöde |
| G35 (rita-U4) | Nya taggar: "Får taggen" visar samma rubrik tre gånger utan nummer; förslag utan handling når registratorn | Visa diarienummer; förslag som ingen handling får visas inte |
| G36 (rita-U8, U16, eva-U4, rita-U17) | Knappar och texter som säger fel: "Skicka svaret" skickar inget, "Granska och skicka" skickar inget, "Jag har prövat sekretessen själv" godkänner också, "Godkänd automatiskt … ingen människa har granskat" | Ord som säger vad som händer |
| G37 (rita-U9, rita-U10) | Begäran: motsägande text om sökorden i svaret; en andra tom textruta utan etikett i steg 4 | En sann text; bort med den tomma rutan |
| G38 (rita-U15) | Handlingar som diariet själv skapar i ett elevärende hamnar i Att granska som "saknar process" | Diariet sätter processen själv |
| G39 (rita-U13) | Styrelsens att göra visar inte styrdokument som väntar på styrelsens underskrift | Visa dem med länk |
| G40 (rut-sam-U10, U12, U13) | E-post: platshållare ser ut som värden, felet säger inte vad man ska göra; säkerhetskopia: molnkopia ikryssad fast inget är inställt | Tydliga exempel (även Microsoft 365), felet säger nästa steg, rutan av från början |
| G41 (eva-U1) | Deltagarnas roller: "Ingen del" försvinner; frånvaroärende erbjuder "Utsatte någon" | Rätt val per ärendetyp, alltid "Ingen del" |
| G42 (eva-U2) | Väntar på dig visar varje åtgärd två gånger | En rad per uppgift |
| G43 (eva-U3, eva-U6) | Utred: det jag skrev syns inte medan AI-stödet arbetar; AI säger att det fyllt i ett steg jag redan sparat | Mitt arbete syns hela tiden; inget falskt meddelande |
| G44 (eva-U5) | Inget kvitto efter "Jag tar ärendet" och "Spara utkast" | Kort kvitto |
| G45 (hugo-U1, hugo-U8) | "Visa namnet" lämnar formuläret kvar; Att göra säger "läs svaret" fast svaret granskas | Formuläret ersätts av namnet; Att göra säger att svaret kontrolleras |
| G46 (hugo-U2, U3, U4, U6) | Styrelsens uppföljning: dubbla uppföljningar för larm och anmälan i samma ärende, ingen begäran om redovisning på avslutade ärenden eller efter "Räcker", inga öppna frågor på startsidan | En uppföljning per ärende; begäran om redovisning går alltid; "Väntar på rektorns svar" på startsidan |
| G47 (rut-sam-U1, U2, U4, U5) | Revisorn: text om Bläddra som inte finns, "Du ser inte innehållet" stämmer inte helt, nytt stickprov vid varje besök, andra nummerformat | Sanna texter; senaste ofärdiga stickprovet öppnas; samma nummer som i Sök |
| G48 (rita-B4) | Styrelsepaketet: ett styrdokument som skrevs under på papper och skannades blev bara en bild | Paketet har också texten som PDF (`NN_nyckel_text.pdf`), och innehållsförteckningen säger det |
| G49 (bo-V2, rut-sam-V7) | Tomt glapp över rubriken Att anmäla till huvudman på Idag; kopians namn har tiden i UTC men sidan visar svensk tid | CSS för `.rubrik-rad` överst i ett kort; namnet säger "(tiden i namnet är UTC)" |
| G50 (fråga 2 i morgonrapporten) | Beslutet om registerutdrag sa "Så överklagar du … kammarrätten". Skolan är en enskild huvudman och inte en myndighet: bara en myndighets beslut om registerutdrag kan överklagas (7 kap. 2 och 5 §§ dataskyddslagen; 2 kap. 3 a § OSL jämställer bara i OSL; prop. 2025/26:191 ändrar inte dataskyddslagen) | Ny mall `besvarshanvisning_gdpr`: kan inte överklagas, klagomål till IMY (art. 77), talan i allmän domstol (art. 79), som art. 12.4 kräver. Registrera överklagande finns inte för ett registerutdrag; begäransidan säger varför. Beslut av användaren 2026-12-06 |
| G51 (G27 inte godkänd) | Fråga AI öppnades aldrig av sig själv efter G27, men den ersätter informationsrutorna och ska säga till | Öppnas av sig själv när ett jobb startar, byter steg, blir klart eller misslyckas; först efter 2 s utan skrivande eller klick, fälls ihop efter 8 s eller när personen gör något annat; sparas inte som personens val (M2); ett jobb som personen stängde panelen för öppnar den inte igen. G27:s notiser vid fälten tillbaka i panelen. Beslut av användaren 2026-12-06 |
| G52 | Fliken visade skolans logga och "Sida - Skolans namn"; bland många flikar hittar personen inte Autodiarium | Ikonen är alltid Autodiariums och titeln alltid "Autodiarium - Sida" (base.html sätter prefixet). Skolans namn och logga står kvar i sidhuvudet. Beslut av användaren 2026-12-06 |
| G53 | Fråga AI: ingen väg att låta panelen stå öppen; beskrivningen tar plats överst; Personalingången saknade Rensa | Lås-knapp i rubriken (låst = öppen på varje sida, fälls inte ihop; diariet minns valet som en öppen del, Personalingången i fliken). En **i**-knapp i rubriken visar beskrivningen i en liten ruta (popover); **?** finns kvar för Hjälp med den här sidan för inloggade. Rensa samtalet finns i båda chattarna (G54). Beslut av användaren 2026-12-06 |
| G54 | Personalingångens AI var en egen ruta (htmx, ren text, inga verktyg); den inloggade chatten visar svar bättre och kan visa sidor och fråga Ja/Nej | Samma chattfönster och samma skript (`_chatt.html`, strömmat svar, markdown, Ja/Nej) med andra texter och andra rättigheter: POST `/lamna-in/chat` och GET `/lamna-in/chat/steg` (porten_chatt.py). Verktyg: lagwikin, hjälpen för personal, visa en sida i Personalingången, hjälpen eller lagwikin, och fylla i ett fält i formuläret på sidan efter Ja (inget skickas; personen skickar själv). Samma gränser som förut: ser inga ärenden, filer eller vad som står i fälten; namn ur registret blir [namn]; högst antal frågor per timme. Samtalet sparas i fliken (sessionStorage) som i diariet; frågorna räknas på servern som förut. `/lamna-in/fraga` tas bort. Beslut av användaren 2026-12-06 |

## Läget
- 2026-12-05 natt: fyra rättningsagenter i egna worktrees (/tmp/fix/eht, huvudman, revisor, begaran).
- 2026-12-06 07:50: G1–G10, G12–G32 klara och sammanslagna i master (fix-eht, fix-huvudman, fix-revisor,
  fix-begaran, fix-visual). Hela sviten grön (full239 + rättat test_eht_per_elev). G11 inte ändrad (plan 2026-11-15
  R3 gäller; fråga till användaren). Öppet: G7 andra ärendet i samma händelse (datamodell), G4 personal utan konto,
  rut-sam-V4 datum 2027 i demodata. G33–G47 pågår (fix-ux-admin, fix-ux-eht).
- 2026-12-06 08:10: G33–G47 klara och sammanslagna (fix-ux-admin 3a93f47, fix-ux-eht a57e797). Hela sviten grön
  (full241: 2433). Ny regel R9 i plan 2026-11-15 (G46: begäran om redovisning också i avslutade ärenden). Kvar för
  användaren: se morgonrapporten.
- 2026-12-06 08:30: G48 (rita-B4, styrelsepaketet) rättad efter en kontroll av alla B-punkter mot planen. bo-B7
  (AI-stödet citerade 6 kap. 10 § fel en gång) är AI-kvalitet, inte kod: källorna i wiki och handbok är rätt.
- 2026-12-06 08:55: G49 efter en kontroll av alla V-punkter mot rättningarna. Inte ändrat: hugo-V1 (rollen syns bara där
  den är satt i ärendet, data), rita-V5/V6 (demons tre organisationsnamn, inställningar i demon), hugo-V7 (datumformat i
  den automatiska webbläsaren), bo-V5 (panelen minns ditt eget val, M2; den öppnas inte av sig själv efter G27).
- 2026-12-06 09:40: Användaren godkände (beslut av användaren 2026-12-06): G46/R9, G11 (R3 kvar), G39, G40, G16 (minst en av
  sju kontroller), G38. G27 godkändes INTE: AI-panelen öppnades av sig själv med avsikt (den ersatte informationsrutorna)
  och ska säga till när den gör något relevant. Förslag till ändring skickat till användaren, inte byggt än.
  GDPR: användaren bad om lagens svar och att bygga efter det; det blev G50.
- 2026-12-06 10:30: Användaren godkände förslaget för G27 (G51), bad om fliken (G52), låset och ?-knappen (G53) och samma
  chatt i Personalingången (G54). Arbetar i /tmp/fix/panel (gren panel).
- 2026-12-06 11:40: G50–G54 klara, hela sviten grön (full249: 2448) och kontrollerade i webbläsaren på demon, desktop
  och mobil: G51 öppnas efter 2 s och fälls efter 8 s; G52 "Autodiarium - Sida" och Autodiariums ikon på alla sidor;
  G53 låset håller chatten öppen över sidbyten och i-rutan visar beskrivningen; G54 fråga, fältförslag (Ja skriver i
  fältet, inget skickas) och visa sida i Personalingången. Utlagd som v2026.12.06.5 (8f68e3e).
