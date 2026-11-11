# Granskning av ändringarna söndag–onsdag (2026-11-08 till 2026-11-11)

Den här filen är arbetsläget för granskningen. Den uppdateras efter varje steg, så att en annan agent kan ta över
om arbetet bryts. Läs avsnittet **Ta över** först.

Beställning (användaren 2026-11-11): granska alla kodändringar från söndag till i dag. Granskaren är samma agent som
skrev koden, nu på en starkare modell.

## Ta över

- Underlag: `git diff e1f9ed2..4e58443` (13 commits, 36 filer, +2177/−55). `e1f9ed2` är sista commit före söndagen.
- Ordning: läs källkoden rad för rad först, testerna sist. Kontrollera varje fynd mot koden, och pröva det mot en
  **kopia** av demodatabasen (`cp /tmp/diarium-demo/d.db /tmp/granska/t.db`). Rör inte den riktiga demodatabasen.
- Inget är ändrat i koden än. Granskningen kommer först, sedan rättningarna. Varje rättning följer AGENTS.md avsnitt 3
  (test som går rött först).
- Frågorna under **Frågor till användaren** får ingen agent avgöra själv. De rör bevarandetid och vad som får tas bort.
- Nästa lediga nummer: `/tmp/natt/v3/commit120.txt` och `/tmp/natt/v3/full128.log`.

## Läget

| Del | Rader | Läge |
|---|---|---|
| `service.py` (bevarandetid, ta bort ärende) | +120 | Granskad. Fynd F1–F8 |
| `db.py` (tabeller, migreringar) | +51 | Granskad. Inga egna fynd |
| `auth.py` (`HUVUDMAN_VAGAR`) | liten | Granskad. Ser rätt ut, se F9 om vad vägarna släpper in |
| `api.py` | +361 | Granskad. Fynd F9–F11 ska prövas |
| `ui.py`, `guide.py`, `eht.py`, mallar, `app.js`, `app.css` | cirka 400 | Läst. Fynd F12–F15 ska prövas |
| `klagomal.py` | 431 (ny) | **Inte granskad** |
| `_klagomal.html`, `klagomal_lista.html`, `klagomal_sida.html` | cirka 250 | **Inte granskad** |
| `earkiv.py`, `agent.py`, `idag.py`, övriga små ändringar | små | **Inte granskad** |
| Testerna (`test_klagomal.py`, `test_arende_gallring.py` med flera) | – | **Inte granskad** (regel T1–T4) |
| Dokumentationen (`http-api.md`, `data-model.md`, `roles.md`, `admin.md`) | – | **Inte granskad** |
| Rättningar | – | Inte påbörjade |

## Fynd

Allvar: **A** = kan förstöra eller visa uppgifter fel, rätta först. **B** = fel resultat. **C** = städning.
"Prövad" = jag har kört det mot en kopia av demodatabasen eller läst hela kodvägen.

| # | Allvar | Var | Fel | Prövad |
|---|---|---|---|---|
| F1 | A | `service.arende_ta_bort`, `POST /api/arenden/{id}/ta-bort` | Ett elevärende (KRANKNING, ELEVHALSA, FRANVARO) går att ta bort helt, med deltagare, elevnamn och ifyllda uppgifter. Det är dokumentation som skollagen kräver. Spärrarna gäller bara begäran, anmälan till huvudmannen och klagomål med beslut | Ja: 2026-0009 (KRANKNING, avslutat, 2 deltagare, 4 uppgifter) togs bort i kopian |
| F2 | A | samma | Ärendenumret återanvänds. När det nyaste ärendet tas bort får nästa ärende samma nummer. Loggen i demon visar det: 2026-0030 skapades (id 30), togs bort, och gavs till id 31. PLAN.md säger "never reused" | Ja, i demons logg |
| F3 | B | samma | `arende_lank` (`from_id`, `till_id`) finns inte i spärrlistan. Ett länkat ärende ger ett databasfel (500) i stället för ett svar. `handelse_arende` i listan är ingen tabell | Läst, inte körd |
| F4 | B | `service.arende_gallringstid` | Kontrollen "bevaras för alltid" körs bara i en gren. Ett ärende där alla handlingar bevaras för alltid får 7 år. En handling utan process (inget datum) räknas inte som bevarad, fast den aldrig gallras | Läst |
| F5 | B | `service.arende_bevaras_till_uppdatera` | Har ett eget `with conn:` inne i anroparens transaktion. Den yttre ändringen kan sparas innan loggraden är skriven | Läst |
| F6 | B | `service.arende_gallringstid`, commit 563a358 | En begäran får bevarandetid från de handlingar som begärs ut. De hör till andra ärenden. 2026-0029 visar "för alltid". `earkiv.py` räknar inte på samma sätt | Ja, i demon |
| F7 | B | elevärenden | Ärenden med process 3.3 (10 år, eller för alltid) visar nu 7 år, eftersom processen på ärendet inte längre räknas. I demon: 3 ARENDE, 1 ELEVHALSA, 1 PERSONAL. Granskningen 2026-10-21 (K4) rättade just detta | Ja, i demon. Se fråga 1 |
| F8 | C | `service.arende_andra` | Rester efter att processen togs bort: `process_kod = None` och kod som aldrig körs | Läst |
| F9 | A? | `POST /api/arenden/{id}/bilaga`, `/koppla-handling` | Rollerna HUVUDMAN och SYSADMIN får lägga handlingar i **vilket ärende som helst**, inte bara i klagomål. `koppla-handling` tar ett id: pröva om huvudmannen kan dra in en handling som den inte får se, och sedan läsa den på klagomålssidan | **Ska prövas** |
| F10 | B | `koppla-handling` | Sökningen på diarienummer tar bara de fem sista siffrorna och väljer den nyaste. Fel handling när numret finns i flera år. Makulerade handlingar utesluts inte, och inte gallrade när man anger id | **Ska prövas** |
| F11 | C | `koppla-handling` | Texten "Ärendet är avslutad." ska vara "avslutat". Felsvaren i `bilaga` saknar `X-Fel-Falt` | Läst |
| F12 | B | `ui.py`, ärendesidan | `klagomal.oppna()` körs när sidan **visas** (GET). Då skriver också en revisor som bara tittar. Pröva vem loggraden får som aktör | **Ska prövas** |
| F13 | B | `arende.html` | Rutan "Ta bort ärendet" ligger inne i ett villkor för ADMIN och BESLUTSFATTARE, men kräver ADMIN eller SYSADMIN. Pröva vilka som ser knappen, och om elevärenden visar den | **Ska prövas** |
| F14 | B | `handling.html`, `api.handling_spara` | En handling som både saknar process och har ett AI-larm har två knappar som skickar var sitt fält. Pröva om det då går att godkänna alls | **Ska prövas** |
| F15 | B | `guide.ai_ko`, Idag | Kön räknar alla handlingar utan process. Är AI-stödet avstängt med flit visas en varning för alltid. Pröva mot inställningen | **Ska prövas** |
| F16 | B | `tests/test_arende_gallring.py` | En kontroll är försvagad till `kalla == "minsta" or ...`. Den döljer F4 (regel T2) | Läst |

## Frågor till användaren (inte beslutade)

1. **Elevärenden och 7 år.** Du bestämde 2026-11-10 att ärendets tid kommer från handlingarna. Före det hade
   elevärenden en egen längre tid genom processen (10 år för elevhälsa). Förslag, inte beslutat: handlingarna styr,
   men ett elevärende får aldrig kortare tid än sin typ kräver.
2. **Vad får tas bort?** Förslag, inte beslutat: bara ärenden utan egen dokumentation går att ta bort (inga deltagare,
   inga ifyllda uppgifter, inget resultat, ingen anmälan). Elevärenden avslutas eller makuleras i stället.
3. **Numret efter ett borttaget ärende.** Förslag, inte beslutat: numret används aldrig igen. En rad står kvar som
   säger att ärendet är borttaget, när och av vilken roll.

## Logg

- 2026-11-11: Modellnivå kontrollerad (STRONG). Underlaget avgränsat. `service.py`, `db.py`, `auth.py` granskade:
  F1–F8, F16. F1, F2, F6, F7 prövade mot kopian `/tmp/granska/t.db`.
- 2026-11-11: `api.py`, `ui.py`, `guide.py`, `eht.py`, mallarna utom klagomålets, `app.js`, `app.css` lästa: F9–F15
  noterade, inte prövade än. Den här filen skapad.
