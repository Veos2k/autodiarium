# Elevhälsan: ett ärende per elev, Utred i rätt ordning, fler sorter i anmälan, statistik med urval (2026-10-24)

Användarens återkoppling 2026-10-24 förmiddag. Status och logg står längst ner. Huvudmodellen gör allt själv.

## Uppgifter

- [x] P1 Ett ärende per elev (sekretess). Varje elev som är inblandad i en händelse har ett eget elevärende. Ärendena
  hör ihop genom samma händelse (`arende.handelse_id`) och länkar till varandra. Gäller alla vägar in: Nytt
  elevärende (flera elever ger flera ärenden direkt), anmälan på webben, larm från AI-stödet, chatten och "Lägg till
  elev" i ett ärende (ger ett nytt kopplat ärende). Ett gammalt ärende med flera elever kan delas upp med en knapp.
- [x] P2 Utred vad som hänt: AI-stödet föreslår frågorna först, utifrån allt som står i ärendet, utan att något annat
  måste fyllas i. När svaren är ifyllda fyller AI-stödet i "Vad har hänt", bedömningen och "Varför bedömer skolan så"
  utifrån svaren och samtalen. Se över sidan ur UI/UX och automatisera så mycket som går. Prova med riktig AI.
- [x] P3 Anmälan på webben: många fler sorter (bland annat skadegörelse, hot och våld, utpressning, oro för alkohol
  eller droger, sexuella övergrepp, nätkränkning, självskada, oro för hemförhållanden) och Övrigt med fri text.
- [x] P4 Statistiken för elevhälsan: urval på årskurs, klass och kön utöver läsår, och de går att kombinera. Kön
  finns inte i registret än: `person.kon` (från Google `gender`, InfoMentor-filen eller för hand på Elevkortet).
- [x] P5 Flimmer på statistiksidan: delar försvinner och kommer tillbaka, diagrammen förstörs när musen passerar.

## Beslut

- Händelse: `arende.handelse_id` är id:t för det första ärendet i händelsen. Ett ärende utan händelse står ensamt.
- Anmälan (handlingen) hör till ett ärende, det första. De andra ärendena i händelsen visar en länk till den.
- Revisor och diariet ser inget nytt.

## Logg

- P3 klar: 20 sorter i tre grupper i /anmal, Något annat med egen text (krävs), Hur? och orosanmälan-rutan syns bara när de
  gäller (CSS :has). ANMAL_ARENDETYP ger ärendets typ. 112, BRIS 116 111 och Självmordslinjen 90101 överst.
- P4 klar: person.kon (Google gender, InfoMentor "Kön", Elevkortet), urval ak/klass/kon i /eht/statistik, varning
  under 5 ärenden, tabell per kön. Demo: _demo_kon.
- P5: inte ett fel i sidan. Grafikkortet har 23,9 av 24 GB upptaget (den lokala AI-modellen 21,6 GB), så Chromium får
  för lite grafikminne och tappar rutor (bara de rutor som ritas om vid hovring syns). Inget JS körs på sidan
  (0 rAF, 0 DOM-ändringar på 4 s). Förslag till användaren: stäng av maskinvaruacceleration i Chromium eller frigör minne.
- P1 klar: service.handelse_arenden, eget_elevarende, _elevens_arende (i deltagare_lagg_till), dela_per_elev;
  POST /api/eht/arenden/{id}/dela; ärendesidan visar Samma händelse; anmälan och larm ger ett ärende per elev.
  Test: tests/test_eht_per_elev.py; två äldre tester ändrade med skäl.
- P1–P4 i 692d5ae (full60: 1443 gröna), driftsatt. Kön satt i demons databas (kon_fix.py): 12 flickor, 11 pojkar, 1 tom.
- P2 klar: felet var att htmx 2 kontrollerar de obligatoriska fälten i hx-include, så knappen gjorde ingenting
  (novalidate på AI-formuläret). Utredningen har nu tre steg: AI föreslår frågor (inget krävs), du skriver svaren,
  "Fyll i utifrån svaren" (steg=svar, eht_mallar.SVAR_FALT) fyller vad, bedömning och motivering. Provat med riktig
  AI (provservern på 8096): steg 1 17 s, steg 2 22 s, texten bygger bara på svaren. Svaren försvinner aldrig vid
  "Föreslå frågorna igen". Test: tests/test_eht_utred_steg.py.
