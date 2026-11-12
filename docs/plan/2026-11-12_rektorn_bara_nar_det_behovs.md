# Rektorn bara när det behövs (2026-11-12, eftermiddag)

Användaren 2026-11-12: rektorn ska bara göra det han måste och bör, till exempel rapportera till huvudmannen och ta emot
klagomål. Så mycket som möjligt ska gå utan honom, men han ska kunna se, kontrollera och delta när någon ber honom.
Användaren godkände punkterna M1–M6 och beslutade att den andra kontrollen tas bort helt (beslut av användaren 2026-11-12).

## Lagen (citerad ur docs/lagkallor/)

- OSL 2 kap. 3 a § (från 2027-01-01): huvudmannen jämställs med en myndighet. Under 2027–2028 gäller 29 kap. 16–16 e §§
  skollagen i stället för bland annat 2 kap. 15–16 §§ TF (övergångsbestämmelse 3 till lag 2026:714).
- OSL 6 kap. 3 §: den anställde som har ansvar för handlingen prövar i första hand om den ska lämnas ut. I tveksamma fall,
  och när den anställde vägrar och personen begär det, prövar huvudmannen. Personen ska få veta det, och att ett
  skriftligt beslut behövs för att kunna överklaga.
- OSL 6 kap. 7 §: ett beslut att inte lämna ut går att överklaga.
- GDPR art. 12: svar inom en månad; ett nej med skälen och rätten att klaga hos IMY.
- Ingen regel kräver att rektorn eller en andra person deltar. Vem som beslutar för huvudmannen avgör styrelsens
  delegationsbeslut. Den andra kontrollen var vårt eget val 2026-10-20, inte ett lagkrav.

## Regler

- **M1 Ingen andra kontroll.** Den som har letat och skrivit svaret "inga handlingar finns" eller "inga personuppgifter
  finns" skickar det själv. Svaret säger att personen kan begära ett skriftligt beslut som går att överklaga (TF) eller
  klaga hos IMY (GDPR).
- **M2 Offentligt lämnar registratorn ut själv.** Rektorn får det inte i sin lista.
- **M3 Rektorn får en begäran i Väntar på dig bara när** den är flyttad till honom, eller när den behöver ett beslut
  som bara den med delegation får fatta (sekretess, maskning, skyddade personuppgifter eller avslag) och ingen som
  ansvarar för den får fatta det. Att sökningen är intygad räcker inte längre.
- **M4 Ett skriftligt beslut på begäran** fattas av den som har delegation: registratorn om styrelsen har gett henne
  det, annars rektorn.
- **M5 Handboken föreslår** att styrelsen delegerar de vanliga besluten (avslag för att handlingen inte finns) till
  registratorn och behåller sekretessprövningen hos rektorn. Styrelsen väljer.
- **M6 Insyn finns kvar.** Rektorn ser allt under Allt som pågår och på varje begäran, kan kommentera, ta över och bli
  ombedd.

- **M7 Med delegation blir svaret ett beslut (beslut av användaren 2026-11-12, alternativ B).** Gäller begäran enligt TF
  när inget finns. Har den som svarar rätt att besluta, blir svaret alltid ett skriftligt beslut om avslag ("handlingen
  finns inte") med skäl och besvärshänvisning (32–33 §§ förvaltningslagen), och det skickas i samma klick (Fatta beslut
  och skicka). Ett vanligt svar utan beslut går inte att skicka då. Har den som svarar inte rätt att besluta, gäller M1:
  svaret säger att personen kan be om huvudmannens prövning och att bara ett skriftligt beslut går att överklaga
  (6 kap. 3 § tredje stycket OSL). GDPR berörs inte: där finns inget beslut om avslag enligt TF; svaret nämner IMY och
  domstol (artikel 12.4).

## Tester (röda först)

`tests/test_rektorn_bara_nar.py`: M1 över HTTP (registratorn sparar och skickar själv, TF och GDPR), M3 (offentlig lista
står inte hos rektorn; lista med sekretess gör det; flyttad till honom gör det), REVISOR får 403.
Äldre tester som prövar den andra kontrollen ändras och märks "Ändrat medvetet (beslut av användaren 2026-11-12, M1)".

## Läget

| Steg | Status |
|---|---|
| Plan | klar |
| Röda tester | klara: tests/test_rektorn_bara_nar.py (3 röda av rätt skäl; sekretessfallet var redan grönt och står kvar som vakt) |
| Kod | klar: guide.att_gora (M1, M3), api._far_skicka och /inga-handlingar med skicka=1, utlamning.skicka, ui, begaran.html, handböckerna (M5). Mallarna sa redan att personen kan få ett beslut (TF) eller klaga hos IMY (GDPR). Äldre tester ändrade och märkta "Ändrat medvetet" |
| Fullständig körning | full138: 2 äldre tester förväntade firögat; ändrade och märkta. full139 grön (1730 passed) |
| Uppföljning | ca72e97: fas Skicka och lagtexterna i mallarna. full140 grön (1730 passed). Driftsatt, kontrollerat live: begäran 2 står i steget Skicka med knappen Skicka svaret, sidhjälpen säger fas skicka. |
| M7 (alternativ B) | kod klar: begaran.html (Fatta beslut och skicka för den som får besluta), /api/begaran/{id}/inga-handlingar (beslut=1 och skicka=1 i ett klick; 409 för svar utan beslut), utlamning.skicka (samma regel), handböckerna. Tester: 3 nya i tests/test_rektorn_bara_nar.py, röda först; test_begaran_samla_ux ändrat medvetet. full141: 1 röd (hx-include); full142 grön (1733 passed). ab31d31 driftsatt, kontrollerat live på begäran 3 (TF, tom lista): Bo ser bara Fatta beslut och skicka, Rita ser Skicka svaret och texten om skriftligt beslut, Bo får 409 för svar utan beslut och inget ändras. Inget skickat i demot. |
| Deploy och kontroll live | 34fa060 driftsatt, fyra tjänster aktiva, /halsa ok. Live: Bo har bara begäran 2 i Väntar på dig (han sparade svaret själv och kan nu skicka det); begäran 1, 3 och 4 står bara hos registratorn. Begäran 2 visar Skicka svaret för båda. REVISOR får 403. Den gamla kommentaren "En annan kontrollerar …" på begäran 2 står kvar som historik. |

## Granskning av beslutet "handlingen finns inte" (användaren 2026-11-12)

| Fel | Rättat |
|---|---|
| Platserna stod två gånger: fältet Var har du letat? lades till efter diariets standardtext | service.begaran_inga_handlingar använder fältet som det står; standardtexten bara när fältet är tomt |
| AI-stödets sökord (en elevs namn och klass) stod i beslutet och i svaret | ui.sokta_system_text(med_sokord=False) i allt som går till personen; sökorden syns bara på begärans sida |
| "i diariet och i de system … : diariet" | Mallen: "där den skulle kunna finnas: …" |
| Skolans överväganden upprepade skälen ("Handlingen finns inte hos oss.") | Egen text: ingen sekretess att pröva |
| Delegationsbeslutet angavs som databasens id "(handling 18)" | delegation.ref_text: diarienumret (också i beslutet om avvisning av överklagande) |

Tester: tests/test_beslut_finns_ej_text.py (4, röda först). Ändrade medvetet: test_beslut_dokument, test_svarsmall_sokt.
ea354f3: full143 grön (1737 passed), driftsatt, fyra tjänster aktiva, /halsa ok. Begäran 3 i demot är redan expedierad med den gamla texten. Begäran 2 har kvar ett sparat fält med "(sökord: anders)" från förut; det ändras om någon sparar svaret igen.
Gamla data: kontroll_notering på begäran i demot kan redan ha sökorden från det gamla förifyllda fältet. Det fattade
beslutet i begäran 3 (demot) har de gamla felen; det ändras inte (ett fattat beslut är en handling).

## Öppet

- Klart 2026-11-12: fasen är Skicka (inte Pröva och besluta) när svaret "inget finns" är sparat men inte skickat
  (service.begaran_fas). Begäransidan, Idag och sidhjälpen följer med.
- Klart 2026-11-12: svarsmallarna säger det lagen kräver. TF (6 kap. 3 § tredje stycket OSL): personen kan be att
  huvudmannen prövar begäran, får då ett skriftligt beslut, och bara det går att överklaga. GDPR (artikel 12.4): klaga
  hos IMY eller be en domstol pröva saken.
- Begäran 2 i demot: svaret är sparat men inte skickat. Den står nu i Väntar på dig hos registratorn och hos den som
  sparade den, och visar Skicka svaret. Den får stå kvar som exempel (förslag, inte beslutat).
- Den gamla kommentaren "En annan kontrollerar …" på begäran 2 står kvar: kommentarer är historik och ändras inte.
- Fråga till användaren: ska svaret "inget finns" alltid vara ett skriftligt beslut med besvärshänvisning när den som
  skickar har delegation? Se svaret i sessionen 2026-11-12 (förslag, inte beslutat).
