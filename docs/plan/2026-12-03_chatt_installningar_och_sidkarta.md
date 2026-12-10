# Rollstyrda inställningsverktyg och exakt sidkarta i Fråga AI — 2026-12-03

Beslut av användaren 2026-12-03:
1. Användaren ska kunna be `Fråga AI` läsa och ändra alla inställningar som den inloggade rollen själv har behörighet till
   (t.ex. eget tema som *Jul*, e-postnotiser, semesterläge för alla behöriga roller; skol- och kansliinställningar för
   registrator/`ADMIN`; systemtema, AI-namn, varumärkesnamn och övningsläge för `SYSADMIN`).
2. `Fråga AI` ska veta exakt hur de faktiska sidorna, menyerna och ikonerna ser ut (bl.a. tre horisontella reglage/sliders
   för Inställningar — aldrig ett påhittat kugghjul — samt namnet/initialerna längst upp till höger för Mitt konto) så att
   den kan guida användaren korrekt utan att gissa.

## Regler (CI1–CI5)

- **CI1 Rollstyrd läsning (`las_installningar` i `chatt_installningar.py`).**
  - Tillgängligt för alla roller med chatt (`SYSADMIN`, `ADMIN`, `BESLUTSFATTARE`, `REVISOR`, `EHT`).
  - Returnerar alltid användarens egna `mitt_konto`-inställningar + tillgängliga teman (de 6 standardtemana i väljaren samt
    alla 46 teman i `teman.json`, inkl. `jul`, `vinter`, `pask`, `halloween`, `midsommar`).
  - Returnerar dessutom skol-/kansliinställningar enbart för `ADMIN`/`SYSADMIN`, och systeminställningar (`system_tema`,
    `ai_namn`, `varumarke_namn`, `ovningslage`) enbart för `SYSADMIN`.
  - Läcker aldrig `db.HEMLIGA_INSTALLNINGAR` (lösenord, API-nycklar, MCP-tokens) och aldrig andra användares kontodata.
- **CI2 Rollstyrda ändringar via Ja/Nej-bekräftelse (`andra_installning`).**
  - Går alltid genom `bekrafta()` med **Ja / Nej**-knappar i chatten och skickar till befintliga behörighetskontrollerade
    `POST`-vägar (`/api/konto/*`, `/api/installningar/*`, `/api/lagwiki/intervall`). Inget sparas utan användarens Ja.
  - Samma rollspärrar som webbsidorna: `BESLUTSFATTARE`/`REVISOR`/`EHT` kan inte ändra skol- eller systeminställningar;
    `ADMIN` (ej `SYSADMIN`) kan inte ändra `system_tema`/`ai_namn`/`varumarke_namn`/`ovningslage` (och får ett hjälpsamt
    besked med hänvisning till eget tema när hen t.ex. frågar om jultema); `visa_som_av` kan aldrig ändra något.
  - Hemligheter (lösenord, nycklar) och destruktiva åtgärder (`ovningslage/nollstall`, kontoradering, återställning)
    ändras aldrig i chatten utan hänvisas till rätt sida.
- **CI3 Exakt gränssnitts- och sidkarta (`granssnitt_karta`, `sida_layout`).**
  - Toppnavigering och faktiska ikoner från `base.html` och `_ikoner.html` (lagbok med §, frågetecken ?, tre horisontella
    reglage/sliders för Inställningar, dörr med pil ut för Logga ut, namnet med initialer längst upp till höger för Mitt
    konto) samt aktuell sidas faktiska sektioner och hopfällda delar injiceras i chattens kontext per roll.
  - `las_sida` (`ADMIN`/`BESLUTSFATTARE`) returnerar nu sidans verkliga struktur och sektioner (även för `/mitt-konto`,
    `/installningar`, `/`, `/skapa`, `/sok`, `/bladdra`, `/statistik`, `/sakerhetskopia`), medan `REVISOR` fortsatt är
    spärrad från `las_sida`.
- **CI4 Uppdaterad systemprompt och handbok (`chatt.md`, `chatt_eht.md`, `handbok/admin_drift.md`).**
  - Instruerar AI:n att alltid slå upp `las_installningar` och använda den verkliga gränssnittskartan i stället för att gissa.
- **CI5 Bevarade säkerhetstester (`test_chatt.py`, `test_eht_chatt.py`, `code-map.md`).**
  - `las_installningar` och `andra_installning` dokumenteras i tillåtna chattverktyg, medan `REVISOR` fortsatt saknar `las_sida`
    och `EHT` fortsatt saknar diarieverktyg och ordet "Diariet".

## Tester (röda först)

`tests/test_chatt_installningar.py`:
- Rollmatris för `las_installningar` (`REVISOR`, `EHT`, `BESLUTSFATTARE`, `ADMIN`, `SYSADMIN`), noll hemligheter läckta,
  alla 46 teman inkl. `jul` synliga.
- Fullt HTTP-flöde (T1+T4): Rita (`ADMIN`) ber `Fråga AI` byta till jultema -> `form.chatt-bekrafta` till `/api/konto/tema`
  med `tema=jul` -> klick på Ja uppdaterar `anvandare.tema = 'jul'` och `/tema.css` ger Jul-temat.
- Rita (`ADMIN`) kan ändra skolinställning (t.ex. `mal_utan_sekretess_dagar`, `fyra_ogon`, `portal`), men nekas `SYSADMIN`-
  inställningar (`system_tema`, `ai_namn`, `ovningslage`) med tydligt besked.
- `SYSADMIN` kan ändra `system_tema` (`/api/installningar/tema`), `ai_namn`, `ovningslage`.
- `BESLUTSFATTARE` och `REVISOR` nekas skol- och systeminställningar; `REVISOR` nekas e-postnotiser; `EHT` kan byta sitt
  eget tema i EHT-chatten men nekas skolinställningar.
- Hemligheter (`smtp_pass`, `google_nyckel`, `mcp_token`) och destruktiva åtgärder nekas alltid.
- Gränssnittskartan stämmer med faktiska element i `base.html` och `_ikoner.html` (sliders, inte kugghjul; Mitt konto uppe
  till höger) och `las_sida` returnerar riktiga sektioner för `/installningar` och `/mitt-konto`.

## Läget

| Steg | Status |
|---|---|
| Plan & Hindsight-initiativ | klar (`kp-e09f40f7e02a40aa924ceb6db82d357f`) |
| Röda tester (`tests/test_chatt_installningar.py`) | klar (14 tester, röda först → 14/14 gröna) |
| `chatt_installningar.py`, `chatt.py`, `eht_chatt.py`, prompts, handbok, `code-map.md` | klar |
| Firefox-kontroll med live Strata LLM & full testsvit | klar (live jultema + sliders-guide i Firefox, 2 335/2 335 gröna) |
| Commit, push, deploy och live-kontroll | klar (`c2f765c`, verifierad på `https://alien.1-up.se`) |

Tillägg (beslut av användaren 2026-12-09): systemadministratören ska kunna gå in för alla. Alla inställningar som inte är
personliga ska därför finnas för `SYSADMIN`, på sidorna och i Fråga AI. Kontroll 2026-12-09: sidorna under
`/installningar` visar redan samma formulär för `SYSADMIN` som för `ADMIN` (de andra rollerna har inga egna
rollinställningar). Testet `test_sysadmin_ser_alla_rollinstallningar_pa_sidorna` håller det så. Om skolan har ett
dataskyddsombud är ingen inställning: styrelsens beslut `beslut_dataskyddsombud` styr
(`docs/plan/2026-12-09_konsekvensbedomningar.md`).
