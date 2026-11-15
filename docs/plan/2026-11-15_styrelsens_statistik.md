# Statistik för styrelsen (2026-11-15 natt)

Användaren 2026-11-15: "add a statistics page to the board login with all statistics that is relevant for the board.
make it fantastic!" Valen nedan är seniorens (beslut: den här planen), inte användarens, utom sidan själv.

## Vad styrelsen behöver veta (lagen)

Styrelsen är huvudman. Den ska kunna följa upp och styra, inte handlägga ärendena:
- **Kränkande behandling** (skollagen 6 kap. 10 §): rektorn anmäler till huvudmannen, som ser till att det utreds och
  åtgärdas. Huvudmannen utreder själv när personal kränker en elev (6 kap. 10 a §).
- **Frånvaro** (7 kap. 19 a §): rektorn anmäler upprepad eller långvarig frånvaro som utreds.
- **Klagomål** (4 kap. 7–8 §§): huvudmannen tar emot, utreder och återkopplar, och ser till att en brist åtgärdas.
- **Allmänna handlingar** (TF 2 kap., OSL 6 kap.): begäran handläggs skyndsamt. Ett avslag kan överklagas.
- **Personuppgifter** (GDPR art. 5.2, 24, 33): huvudmannen är personuppgiftsansvarig. En incident anmäls till IMY inom
  72 timmar. En begäran om registerutdrag besvaras inom en månad (art. 12.3).

Statistiken svarar på: Vad väntar på styrelsen? Hur många anmälningar och klagomål kommer in, jämfört med förra året?
Gör skolan och styrelsen det lagen kräver i tid? Vad blev utfallet?

## Regler

| # | Regel |
|---|---|
| ST1 | Sidan `/huvudman/statistik` ("Statistik för styrelsen") för samma roller som `/huvudman` (`huvudman_ansvar.STYRELSEN`). Rektorn, elevhälsan och revisorn får 403. Styrelsen har valet Statistik i menyn. |
| ST2 | Urval som elevhälsans statistik: Visa per (vecka, månad, kvartal, läsår, år), Från och Till, och snabbval (det här läsåret, förra läsåret, det här året, förra året, senaste 12 månaderna). Utan urval: det här läsåret. Ett felaktigt datum ger standardperioden, inte ett fel. Jämförelsen är samma period ett år tidigare. |
| ST3 | Överst en sammanfattning i vanliga meningar, byggd av siffrorna med fasta texter (ingen AI): det som kom in, jämfört med året innan, vad som inte blev gjort i tid, och vad som väntar på styrelsen. |
| ST4 | Nyckeltal: väntar på styrelsen nu, anmälningar om kränkande behandling, klagomål och lagens steg i tid. Med jämförelsen med året innan. |
| ST5 | Delarna, det viktigaste först: (1) Att göra för styrelsen just nu, per sort, med länk. (2) Anmälningar till huvudmannen: per sort och över tiden, styrelsens uppföljning (begärda redovisningar i tid, bedömningar Räcker, Räcker inte och Brist, dagar till bedömningen). (3) Kränkande behandling i skolan: lagens steg i tid, var och hur, dagar till avslutat, elever som finns i fler än ett ärende (bara antalet). (4) Klagomål: över tiden, hur de kom in, dagar till kvitto och till beslut, beslutens utfall, rektorns yttranden och återrapporter i tid, öppna nu. (5) Allmänna handlingar och personuppgifter: begäran per sort, beslut i tid, utfall, överklaganden, personuppgiftsincidenter och IMY inom 72 timmar. (6) Diariet: registrerade handlingar och det som väntar på granskning. |
| ST6 | Bara antal, andelar och dagar. Inga namn, inga rubriker, ingen fritext, inga alias. Ingen fördelning per klass, kön eller årskurs: styrelsen behöver bilden av verksamheten, och ett litet tal i en klass kan peka ut ett barn (OSL 23 kap. 2 §). |
| ST7 | Ladda ner allt som sidan visar: PowerPoint (till styrelsemötet), PDF, Excel, CSV och JSON, med `statistik_rapport` (samma siffror som sidan). `/huvudman/statistik/export?format=…`; okänt format ger 400. |
| ST8 | Handboken för styrelsen har avsnittet "Statistik för styrelsen". |

## Delar

| Del | Fil |
|---|---|
| Måtten | `src/diarium/huvudman_statistik.py` (`berakna`, `sammanfattning`, `rapport`) |
| Sidan och filen | `src/diarium/eht.py` (rutterna före `/huvudman/{rid}`), `templates/huvudman_statistik.html`, menyn i `base.html`, `auth.HUVUDMAN_VAGAR` |
| Test | `tests/test_huvudman_statistik.py` (röda före ändringen), via HTTP: ett klagomål som registratorn tar emot och kvitterar syns i siffrorna |

## Läget

- 2026-11-15 natt: planen skriven.
- 2026-11-15 natt: ST1–ST8 byggda. `huvudman_statistik.py`, rutterna i `eht.py`, `huvudman_statistik.html`, menyvalet Statistik, länk från /huvudman för registratorn, handboken. Test: `tests/test_huvudman_statistik.py` (17, röda före ändringen). Prövat på en kopia av demons databas (:8201): dator och telefon (390 px, inget klipps), PDF och PowerPoint.
- 2026-11-15 natt: committat cb77e38 (full188: 1943 passed), driftsatt på demon. Live: styrelsen ser sidan med alla delar, PowerPoint går att ladda ner, rektorn får 403.
