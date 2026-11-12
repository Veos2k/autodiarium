# Kalendariet länkar till det som ska göras; begäran tydligare (2026-11-12, eftermiddag)

Användaren 2026-11-12, efter 432166d. Sju punkter. Bygger på `2026-11-12_begaran_i_niva.md` (N1–N6) och
`2026-11-12_kalendarium_och_begaran.md` (K1–K6).

## Regler

- **L1 Kalendariet länkar till det som ska göras.** På Idag och på sidan Kalendarium är varje rad i "Vad som ska göras"
  en länk: till dokumentet om det finns, annars till sidan där det görs (där mallen finns). Saknas flera styrdokument
  länkar varje namn i listan till sitt dokuments sida. En roll som inte får öppna sidan ser texten utan länk
  (`kalendarium.for_roll`, också på Idag).
- **L2 Faktaraden är ordnad.** Kom in, Klart senast och Ansvarig står i tre lika rutor: en liten etikett överst och
  värdet under. Knappen Jag tar den och brickan med tiden står under värdet. Förläng tiden (GDPR) står under rutorna.
- **L3 AI-stödet säger vad det sökte på.** Vid en begäran om registerutdrag söker AI-stödet alltid på avsändarens
  e-postadress, och på namnet när det står i brevet. Rutan AI-stödet visar alltid sökorden. Fanns inga sökord säger
  rutan varför.
- **L4 Ovanliga vägar som vanliga kort.** "Ändra registreringen" (eller "Tillbaka till Samla handlingar") och "Det här
  är ingen begäran" är hopfällda kort med rubrik och en rad om vad de gör, som de andra hopfällda korten på sidan.
- **L5 Uppgifter om den som begär** är ett hopfällt kort av samma slag: rubrik, och vem och hur i en rad under.
- **L6 Beslutsfattaren ser en begäran när det är dags för hen** (beslut av användaren 2026-11-12). I Väntar på dig ser
  den som får besluta (men inte är registrator) en begäran bara när den är flyttad till hen, eller när den är klar för
  prövning: sökningen intygad, eller svaret sparat när inga handlingar finns. En ny begäran som ingen ansvarar för
  står bara hos registratorn. "Allt som pågår" är fortfarande en översikt över allt.
- **L7 Det man troligen gör står ut.** När AI-stödet har sökt och listan är tom är "Inga handlingar finns" (eller "Inga
  personuppgifter finns") en fylld knapp i stegets färg.

## Tester (röda först)

`tests/test_kalendarium_lankar.py` (L1), `tests/test_begaran_vy_l.py` (L2, L4, L5, L7, REVISOR 403),
`tests/test_idag_beslutsfattare_begaran.py` (L6, över HTTP), `tests/test_begaran_gdpr_sokord.py` (L3, agenten).

## Läget

| Steg | Status |
|---|---|
| Plan | klar |
| Röda tester | klar: 4 nya filer, 10 tester, röda före ändringen |
| Kod | klar: `kalendarium.py`, `ui.py` (`_kalender_snart` filtrerar per roll), `guide.py` (L6), `agent.py` (L3), `idag.html`, `kalendarium.html`, `begaran.html`, `app.css`, handböckerna `admin.md` och `beslutsfattare.md` |
| Ändrat test | `test_inga_spara_stannar.py::test_nyskapad_begaran_utan_handlingar_syns_for_den_som_far_besluta`: vänt, märkt Ändrat medvetet (L6) |
| Fokuserade tester | gröna: 452 i filerna för begäran, Idag och kalendariet |
| Fullständig körning | full137: 1725 gröna |
| Deploy och kontroll live | klar: 33b9362 deployad, fyra tjänster aktiva, /halsa ok. Live: Ritas kalendarium har 12 länkar, sidan Kalendarium 10 länkade namn; Bo har inga länkar till Inställningar, bara till dokumenten (/handlingar/43, /handlingar/44); Bo har ingen begäran i Väntar på dig; begäran 1 har tre faktarutor och fyra hopfällda kort; revisorn får 403. |

## Öppet (inte gjort här)

- Begäran 2026-0002 på demon: Bo (ende som får besluta) sparade svaret Inga personuppgifter själv. Regeln säger att en
  annan som får besluta kontrollerar och skickar. Då finns ingen som har den i Väntar på dig. Så var det också före
  33b9362. Förslag, inte beslutat: när ingen annan får besluta ska registratorn få punkten "kontrollera och skicka".
- Begäran 2026-0002 har kvar tomma AI-sökord: reservsökningen på e-postadressen gäller nya sökningar.
