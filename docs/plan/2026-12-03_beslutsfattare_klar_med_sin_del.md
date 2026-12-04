# Beslutsfattaren klar med sin del (2026-12-03)

**Beslut av användaren 2026-12-03:**
När `BESLUTSFATTARE` (rektorn, t.ex. Bo Beslutsfattare) har gjort sin del av en process som dök upp på **Idag** — till exempel anmält till huvudman, underrättat elevens hemkommun vid frånvaro, fattat beslut om åtgärdsprogram, svarat huvudman eller fattat beslut i en begäran — ska användaren **inte** skjutas rakt in i nästa steg som tillhör **EHT** eller **registratorn**. Det ska tydligt framgå att användaren är klar med sin del (och klar med det som begärdes på Idag), vem som tar hand om resten, och hur man går tillbaka till **Idag** — samtidigt som beslutsfattaren fortfarande får utföra stegen själv om hen vill.

Bygger vidare på `docs/plan/2026-11-12_rektorn_bara_nar_det_behovs.md`.

## Regler

- **BK1 — Elevärende (`/eht/arenden/{id}`): tydligt besked när beslutsfattarens del är klar**
  - När `BESLUTSFATTARE` öppnar ett öppet elevärende som någon annan äger (`tilldelad_id != user.id`) och hen inte har några öppna egna uppgifter kvar:
    - Har hen gjort minst en uppgift i ärendet (eller skickat anmälan till huvudman / kommit via `?klart=din-del` eller `?klart=huvudman`): visa en tydlig grön ruta överst (`#din-del-klar`) som berättar att **din del är klar**, att uppgiften är borta från *Väntar på dig* på Idag, hur mycket som ev. är kvar på Idag, att elevhälsan (med ansvarigs namn om satt) sköter övriga steg (men att du ändå kan öppna dem om du vill) samt huvudknappen **Tillbaka till Idag** (`/`).
    - Har hen inte haft några uppgifter i ärendet men öppnar ett ärende med kvarvarande steg hos elevhälsan: visa en lugn informationsruta (`#din-del-klar`) om att inget väntar på hen här, samt sekundär länk till Idag.
    - Markera **aldrig** elevhälsans steg med `eht-nasta` / brickan `Nästa` för beslutsfattaren, och ge elevhälsans öppna steg sekundära knappar (`.sekundar`) så de fortfarande går att använda om beslutsfattaren vill, utan att knuffa hen in i dem.
  - Har beslutsfattaren fortfarande egna öppna uppgifter i ärendet (t.ex. gjort `ANMAL_HUVUDMAN_FRANVARO` men har `UNDERRATTA_HEMKOMMUN` kvar): markera hens **egen** första redo uppgift som `Nästa` (inte elevhälsans) och visa en tydlig ruta (`#din-del-kvar`) med direktlänk till nästa egna uppgift.
  - Tillbakalänken för `BESLUTSFATTARE` använder smart `tillbaka("/", "Till Idag")` i stället för låst `/eht`.

- **BK2 — Elevärende: landa överst på "Din del är klar" efter rektorns steg**
  - `POST /api/eht/arenden/{id}/uppgifter/{uid}` och `POST /api/eht/arenden/{id}/huvudman`:
    - När `BESLUTSFATTARE` (inte ärendets ägare) blir klar med sin sista öppna uppgift i ärendet: `HX-Redirect` till `/eht/arenden/{id}?klart=din-del` respektive `?klart=huvudman` (överst på `#din-del-klar`, inte nedscrollat till `#uppgifter`).
    - När `BESLUTSFATTARE` fortfarande har en öppen egen uppgift kvar i samma ärende: `HX-Redirect` till `/eht/arenden/{id}?klart=steg-kvar`.
    - För `EHT` eller när beslutsfattaren själv äger ärendet: oförändrat `/eht/arenden/{id}#uppgifter`.

- **BK3 — Begäran (`/begaran/{id}`): tydligt att beslutsfattaren är klar efter `Fatta beslut`, registratorn skickar**
  - Gäller när `BESLUTSFATTARE` ser en begäran i fas `skicka`, det finns minst en aktiv `ADMIN` (registrator), begäran inte är tilldelad beslutsfattaren (`tilldelad_id != user.id`) och beslutsfattaren inte själv sparat `ingar_av` (`registrator_skickar = True`).
  - `POST /api/begaran/{id}/beslut` omdirigerar till `/begaran/{id}?klart=beslut` (överst på `#din-del-klar`, inte `#nu`).
  - Överst visas `#din-del-klar` (grön ruta): **Beslutet är fattat – du är klar med din del.** Registratorn skickar svaret till personen, begäran är borta från *Väntar på dig* på Idag, + **Tillbaka till Idag** (`/`).
  - `#nasta-bar` döljs för beslutsfattaren i detta läge.
  - I `section#nu` (`data-steg="skicka"`) ligger det valfria utskicksformuläret (`#skicka-svar`, `leverans_form`, `Annat sätt` med `expediera` och `/paket`) i en hopfälld `<details id="skicka-sjalv-val">` (*Vill du skicka svaret själv i stället för registratorn?*), så beslutsfattaren fortfarande får skicka om hen vill utan att knuffas dit.
  - Registratorn (`ADMIN`) och en beslutsfattare som själv äger begäran (eller i en skola utan aktiv registrator) ser fortsatt hela utskickssteget direkt öppet.

- **BK4 — Idag (`guide.att_gora`): ta bort registratorns `4. Skicka` från beslutsfattarens *Väntar på dig***
  - När `b.status == 'BESLUTAD'` och beslutet är fattat av en beslutsfattare:
    - `ADMIN` (registratorn) får alltid punkten under **4. Skicka**.
    - `BESLUTSFATTARE` får punkten under **4. Skicka** bara om begäran är tilldelad hen (`mig`), hen själv sparade `ingar_av`, eller skolan saknar aktiv `ADMIN`. Annars syns begäran under *Allt som pågår* men ligger inte kvar i beslutsfattarens *Väntar på dig*.

- **BK5 — Klagomål till huvudman (`_klagomal.html`): tydligt besked när rektorns yttrande/del är klar**
  - När `BESLUTSFATTARE` har lämnat sitt yttrande (`k.yttrande_at`) och nästa steg inte är rektorns (`not rektor_tur` och `nu_steg != "atgard"`): visa en grön ruta (`#klagomal-din-del-klar`) med besked om att rektorns del är klar och knapp **Tillbaka till Idag** (`/`).

- **BK6 — Otilldelat elevärende efter anmälan till huvudman (`guide.att_gora`, `ui.py`, beslut av användaren 2026-12-04)**
  - När ett elevärende fortfarande saknar ansvarig (`tilldelad_id IS NULL`, t.ex. från Personalingången innan elevhälsan tagit ärendet), skolan har aktiv `EHT`, och `huvudman_anmalan` redan är skickad för ärendet, ska ärendet **försvinna** från `BESLUTSFATTARE`:s *Väntar på dig* på Idag (det står kvar under *Allt som pågår* och i elevhälsans kö på `/eht`).
  - Vid återbesök på `/eht/arenden/{id}` visar `#din-del-klar` fortsatt *"Anmälan till huvudman är skickad."* och rätt antal kvar på Idag.

## Läget

| Steg | Status |
|---|---|
| Plan | klar |
| Röda tester (`tests/test_beslutsfattare_klar_del.py` + uppdaterade förväntningar i `test_att_gora_skicka.py`, `test_flode.py`, `test_inga_spara_stannar.py`) | klara |
| Kod (BK1–BK5) | klar (`eht.py`, `ui.py`, `api.py`, `guide.py`, `eht_arende.html`, `begaran.html`, `_klagomal.html`, `app.css`) |
| Visuell kontroll (Firefox) och full testsvit | klar (Firefox verifierat för frånvaro, begäran och /handlingar; `2347 passed`) |
| Commit, deploy och kontroll live | klar (`f591949`; BK6 tillagd 2026-12-04: `guide.py`, `ui.py`, `test_beslutsfattare_klar_del.py`) |
