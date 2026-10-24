# Natten 2026-10-24/25: huvudmannen, larm, rektorns steg, rader, skadegörelse ut ur EHT

Från användaren 2026-10-24 kväll (implementera under natten; frågor lyfts i morgon bitti).

## Bedömning (lagen)

- Skollagen 6 kap. 10 §: personal anmäler till rektorn, rektorn anmäler till huvudmannen, huvudmannen utreder
  skyndsamt (i praktiken delegerat till rektorn). Lagen säger inte vad anmälan ska innehålla. Skolverkets allmänna
  råd: huvudmannen ska ha rutiner för hur anmälan görs och vad den innehåller, så att huvudmannen kan fullgöra sitt
  ansvar och följa upp (systematiskt kvalitetsarbete, 4 kap.).
- Det huvudmannen behöver för sitt ansvar: att en kränkning har anmälts, vid vilken skola, när, att utredningen har
  börjat, och sedan att den är klar och vilka åtgärder som gjordes. Namn behövs inte för det, och mejl är inte säkert
  (OSL 23 kap. 2 § / skollagen 29 kap. 14 §). Därför: mejlet har bara att en anmälan har kommit och en länk.
- Länken kräver inloggning. Huvudmannen får en egen roll (HUVUDMAN) som bara ser anmälningarna till huvudmannen:
  skolan, ärendenummer, datum, sort och allvar, rektorns sammanfattning, var utredningen står, och när den är
  avslutad. Inte deltagarna, handlingarna eller formulären. Behöver huvudmannen mer, frågar hen rektorn (eller får
  ett annat konto). Detta är dataminimering och räcker för huvudmannens skyldighet.

## Uppgifter

- [x] H1 Skadegörelse ut ur elevhälsan: SKADEGORELSE blir en vanlig ärendetyp i diariet (inte ELEVARENDE_TYPER), utan
  EHT-mallar och utan sort i /anmal. Befintliga ärenden står kvar som diariets ärenden.
- [x] H2 Rader (åtgärder, frågor, samtal): varje rad har Ta bort; "Lägg till samtal/fråga/åtgärd" lägger till en rad,
  så många som behövs (tak 30). JS klonar en template.
- [x] H3 AI-stödets självkontroll visas aldrig (inget "rättade 2 saker" i elevärendet, uppgiften eller anmälan).
  Kontrollen görs som förut.
- [x] H4 Utökad utredning i ett gjort steg utan frågor: syns inte. Med frågor: utfälld, som de skrevs.
- [x] H5 Rektorns länkar: uppgifter i elevärenden i Idag/Väntar på dig leder till /eht/arenden/{id}/uppgifter/{uid}
  (förut /arenden/{id}#uppgifter-lista, där rektorn inte kunde göra något). Elevärenden leder till /eht/arenden/{id}.
- [x] H6 Rektorns steg Anmäl till huvudmannen: en enkel sida: länken till ärendet, vad huvudmannen får veta (inga
  namn), en knapp Skicka till huvudmannen. Fälten (ifyllda av AI-stödet) står ihopfällda och är frivilliga.
  Huvudmannen får mejl "Anmälan om kränkande behandling" + länk till /huvudman/{id}. Utan adress: sägs ärligt.
- [x] H7 Idag för rektorn: "N kränkningar att anmäla till huvudmannen", som Att granska.
- [x] H8 Inställningar: Huvudmannens e-post för anmälningar syns för systemadmin och registratorn under Elevhälsan
  (finns som eht_huvudman_epost). Rollen HUVUDMAN går att välja när en användare skapas; finns ett aktivt
  huvudmanskonto med e-post, går mejlet dit också.
- [x] H9 Rollen HUVUDMAN: auth.huvudman_grind (bara /huvudman, /mitt-konto, inloggning), sidan /huvudman (listan) och
  /huvudman/{id} (anmälan). Negativa tester.
- [x] H10 Larm: elevhälsan eller rektorn kan larma om ett allvarligt elevärende (knapp, kort skäl ur en lista).
  Rektorn och huvudmannen får notis + mejl utan innehåll ("Elevhälsan larmar om ett allvarligt ärende" + länk).
  Ärendet visar Larm; huvudmannen ser larmade ärenden i sin lista.

## Frågor till i morgon

1. Vad anmälan till huvudmannen innehåller. Lagen säger inget (6 kap. 10 §; Skolverket och elevhalsan.se: huvudmannen
   bestämmer i sin rutin). Jag valde: när det hände, vad det gäller (allvar), om utredningen har börjat, skolans steg
   och om ärendet är avslutat. Inga namn, ingen fritext. Vill huvudmannen ha mer (till exempel klass eller en kort
   beskrivning utan namn)?
2. Huvudmannen loggar in med rollen HUVUDMAN och ser bara det. Räcker det, eller ska huvudmannen kunna läsa hela
   elevärendet (då med namn; inre sekretess)?
3. Skolverket skriver nu att personalen informerar rektorn om kränkning från personal, eller om allvarlig eller
   upprepad kränkning mellan elever. Diariet meddelar rektorn vid varje kränkning. Ska det bara gälla de två?
4. Larmets skäl (listan eht.LARM_SKAL): stämmer de? Ska ett larm också mejla elevhälsan?
5. Befintliga skadegörelseärenden (demon har 2026-0016) är nu vanliga ärenden i diariet och syns för registratorn.
   Ska de flyttas eller avslutas?
6. Om AI-stödets kontroll inte kunde göras står det fortfarande "Läs extra noga". Det som kontrollen rättade syns inte.
   OK?
7. (Från i går) Ska en kränkning som skapas från ett larmat mejl också ge rektorn notisen?

## Logg
- Natten: H1–H10 gjorda. Ny tabell huvudman_anmalan, roll HUVUDMAN (auth.HUVUDMAN_VAGAR), /huvudman, rektorns klick
  (POST /api/eht/arenden/{id}/huvudman), larm (POST .../larm), Idag: Elevärenden och Att anmäla till huvudmannen,
  inställningen Anmälningar till huvudmannen, rader med Lägg till/Ta bort (eht_mallar.RADER_MAX), självkontrollen
  syns inte, skadegörelse ut ur elevhälsan. Demodatan har Hugo Huvudman. Tester: tests/test_eht_huvudman.py.
