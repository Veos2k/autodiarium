# Plan: Synk av Fråga AI, handböcker, guider, rundtur och dokumentation

**Datum:** 2026-12-09
**Beslut:** Användarens begäran 2026-12-09 — komplett genomgång så att Fråga AI (alla tre chattytor), handböcker, externa guider, onboarding, rundtur, sidhjälp, AI-uppdrag och referensdokumentation stämmer fullt ut med det nuvarande systemet (`v2026.12.08`).

## Mål och principer

1. **Enhetlig sanning:** Inga motstridiga eller föråldrade fakta mellan koden, Fråga AI och hjälptexterna.
2. **Samma säkerhets- och laggränser:** Fråga AI fattar aldrig beslut om utlämnande/maskning/avslag, utför aldrig gallring och ändrar aldrig hemligheter. Alla skrivande chattverktyg använder befintliga POST-rutter med Ja/Nej-bekräftelse och personens egna rättigheter.
3. **Fullständig åtkomstloggning (`AL1–AL4`):** Även Fråga AI:s `las_sida` och EHT-chattens `las_elevarende` loggar `READ` via `db.logg_las()` utan personnamn.
4. **Minsta rena ändring:** Återanvänd befintliga API-rutter, kataloger och hjälpfunktioner — inga onödiga nya rutter eller abstraktioner.

## Regler & åtgärder

### Del A — Fråga AI (`chatt.py`, `chatt_installningar.py`, `eht_chatt.py`, `porten_chatt.py`, `porten.py`, `content/chatt*.md`)

| ID | Område | Åtgärd |
|---|---|---|
| FA1 | Buggfixar & motsägelser | Lägg till `"anteckning"` i `porten_chatt.VALS` och `"lathund"` i `porten._SIDA_VAL`; uppdatera `porten.py` startsida/`_system()`/`tjanst` (Tjänsteanteckning, Min sida, kameraskanning). Fixa `REVISOR`-promptens motsägelse i `chatt.py` (behåll `REVISOR_STANGT` för chattverktyg), `sida_hinder` (`/sakerhetskopia` SYSADMIN, `/installningar/*`), `vantar_pa_mig()` (`EJ_ALLMAN`), fallback-rubrik (`Minne och arbetsgräns`), `/ihp` i `SIDOR`, `/granskning` i `_SIDKARTA`, docstring i `eht_chatt.py`. |
| FA2 | Sidkarta & sidor | Komplettera `chatt.SIDOR`, `chatt_installningar._SIDKARTA` + `sida_layout()` (även detaljsidor `/handlingar/{id}`, `/arenden/{id}`, `/begaran/{id}`, `/beslut/{id}`, `/tjanst/{id}` m.fl.), `granssnitt_karta()` (lås-, i- och ?-knappar, enhetlig AI-aktivitet) och `eht_chatt._EHT_SIDOR` (`/eht/statistik`, `/tjanst`, `/plan-mot-krankande-behandling`, `/styrdokument`, `/hjalp`). |
| FA3 | `READ`-loggning & rikare kontext | Logga `READ` via `db.logg_las()` i `chatt.las_sida()` och `eht_chatt.las_elevarende()`. Lägg till `sidans_sammanhang()` för `/beslut/{id}` samt sammanfattningar för `/gallring`, `/kalendarium`, `/inlamningar`, `/tjanst`. Berika `handling_text()`, `/begaran/{id}`, `/arenden/{id}`, `vantar_pa_mig()` (heltal), EHT `las_elevarende()`/`vantar_pa_mig()` samt kontext på `/eht/personer/{id}` och `/eht/arenden/{id}/uppgifter/{uid}`. |
| FA4 | Nya & utökade Ja/Nej-verktyg | Utöka `andra_handling` (`upprattad_av`), `skapa_arende` (`typ`), `registrera_begaran` (`kanal` + `kalla_handling_id`), EHT `lagg_till_uppgift` (`person_id` + `instruktion`). Lägg till säkra Ja/Nej-verktyg mot befintliga POST-rutter: `gallringsstopp`, `begransa_behandling`, `skapa_uppgift`, `tilldela_arende`, `gdpr_forlang`, `kalendarium_atgard` (diariet); `hjalp_sok`, `skapa_elevarende`, `be_om_komplettering`, `tilldela_arende` (EHT); `styrdokument_mapp` (SYSADMIN i `chatt_installningar.py`). Uppdatera `VERKTYG_TEXT`, `content/chatt.md` och `content/chatt_eht.md`. |

### Del B — Handböcker, guider, onboarding, rundtur, sidhjälp, AI-uppdrag & docs

| ID | Område | Åtgärd |
|---|---|---|
| HB1 | Kritiska fakta- och lagfel (P0) | Fixa `externa/personuppgifter.md` (art. 18 stoppar AI/gallring/tjänst, inte offentlighetsprincipen; + G50), `handbok/admin_styrdokument.md` (delegationskrav för gallring), `handbok/beslutsfattare.md` (BK3/BK4 registratorn skickar; ta bort obefintlig datumväljare; + G50; behåll max 14 H2!), `tur.py` (beslutsfattaren skickar inte svaret), `guide.py` (`/installningar` utan taggar; `FLODEN["begaran"]` skiljer TF och GDPR/G50), `onboarding.md` (alla 6 roller, vyer, aldrig känsliga uppgifter via mejl), `uppdrag/osakerhet_och_eskalering.md`, `uppdrag/sammanstallning_16d.md`, `uppdrag/gdpr_begaran.md`, `docs/reference/roles.md` (webb-bekräftelse vs API-kod). |
| HB2 | Handböcker, externa guider, tur & sidhjälp | Synka alla handböcker (`admin*.md`, `snabbguide.md`, `beslutsfattare.md`, `anstallda.md`, `eht.md`, `huvudman.md`, `revisor.md`, `sakerhetskopia.md`, `lathund_lamna_in.md` utan ordet AI), `externa/begara_handlingar.md`, `externa/myndigheter.md`, `dokument/beslut_gallring.md`, `sa_arbetar_vi.html`, `guide.py`, `tur.py`, `ui.py` (`_HJALP_META`) och `uppdrag/` (`gallring.md`, `begaran_tf.md`, `provning_och_maskning.md`, `klassning.md`). |
| HB3 | Referensdocs & juridisk kontrollista | Synka `docs/reference/roles.md`, `docs/reference/code-map.md`, `docs/explanation/privacy.md`, `docs/explanation/security.md`, `docs/explanation/legal-model.md`. Registrera nya paragrafhänvisningar mot `docs/lagkallor/*.txt` i `docs/juridik/kontrollista.md` så `tests/test_content.py` går igenom utan undantag. |

## Status

| Del | Status | Kommentar |
|---|---|---|
| Plan & misslyckade tester | Klar | `tests/test_fraga_ai_och_handbocker_synk.py` (5 acceptanstester, HTTP + T3-rollgränser) |
| Del A: Fråga AI (FA1–FA4) | Klar | Alla tre chattytor (`chatt.py`, `chatt_installningar.py`, `eht_chatt.py`, `porten_chatt.py`, `porten.py`, `content/chatt*.md`) uppdaterade |
| Del B: Handböcker, guider, tur, docs (HB1–HB3) | Klar | Alla handböcker, externa guider, onboarding, lathund, `beslut_gallring.md`, `tur.py`, `guide.py`, `sa_arbetar_vi.html`, `ui.py`, `uppdrag/*.md`, `docs/{reference,explanation}/` och `docs/juridik/kontrollista.md` uppdaterade |
| Full testsvit | Klar | **1 675 passed, 0 failed** (`/tmp/natt/full.log`, 23.6 s). Efter granskningens rättelser: **1 678 passed** |
| Granskning av Del A (senior, 2026-12-09) | Klar | `tilldela_arende` (båda chattarna) tog tyst bort tidsmålet vid "tilldela till X" och ansvarig vid "ändra tidsmålet". Nu behålls det som inte anges; `ansvarig_id` 0 tar bort ansvarig. Test: `test_tilldela_arende_behaller_det_som_inte_namns`. Revisorsprompten sa "aldrig öppna dokumentfiler"; rättad efter `docs/reference/roles.md` (fil med angivet skäl som loggas, maskerad version vid sekretess). Chatten på `/arenden/{id}` fick ett elevärendes uppgifter och avslutsanteckning, som sidan inte visar för registratorn och rektorn (E4); nu utelämnas de. Test: `test_chatt_pa_elevarende_i_diariet_visar_inte_ehts_arbete`. |
| Granskning av Del B (2026-12-09) | Klar | Texterna kontrollerade mot koden och lagtexterna. Rättat: GDPR-beslut hos enskild huvudman kan inte överklagas alls (inte bara "inte till kammarrätten"); uppsamlingstypen har planens bevarandetid (inte alltid 7 år); sidan Gallring visar bara handlingar som hålls kvar när bevarandetiden har gått ut; `#handlingslogg` syns bara för revisorn; eget jäv visar raden som "Dolt (eget jäv anmält)"; ombud kräver kontrollerad fullmakt men inte i sig säker leverans; huvudmannen har skyldigheten mot hemkommunen och steget registrerar bara (7 kap. 22 § skollagen); planen mot kränkande behandling är huvudmannens ansvar (6 kap. 8 §). Kodfel: en BESLUTAD begäran (beslutad, inte skickad) gav inget gallringshinder; nu gör den det. Test: `test_begaran_som_ar_beslutad_men_inte_skickad_haller_kvar_handlingen`. Kvar (förslag, inte beslutat): långa meningar och engelska ord i några handböcker; frånvaro för annan användare via API kräver bara ADMIN; avgiftsförordningen (2026:1760) saknas i `docs/lagkallor/`. |
| Uppföljning: värden i chattens verktyg (2026-12-09) | Klar | `gallringsstopp` erbjöd typen UTREDNING, som diariet inte tar emot, och saknade BEGARAN. `kalendarium_atgard` skickade upprepning som AR/HALVAR/KVARTAL, men kalendariet tar månader (0, 12, 24, 36, 60), så Ja gav fel. Båda listorna byggs nu från diariets egna konstanter. Tester: `test_gallringsstopp_i_chatten_har_samma_typer_som_diariet`, `test_kalendarium_i_chatten_kan_upprepa_handelsen`. Gick igenom övriga Ja/Nej-verktyg mot sina vägar: inga fler fel. Utan test som klickar Ja: `expediera_begaran`, `hantera_tagg`, `sakerhetskopia_*`, `fyll_i_uppgift`, `be_om_komplettering` (fälten stämmer). Prövat med den riktiga modellen på demon: gallringsstopp sätts och hävs med Ja, och kalendariet sparar "varje år" som 12. Modellen föreslog också en tagg "gallringsstopp"; verktyget `hantera_tagg` säger nu att gallringsstopp, sekretess och begränsad behandling inte är taggar. |
| Commit, push, demo-deploy, liveverifiering & tagg | Klar | Commit `9e6a387`, demon uppdaterad och omstartad (`/halsa` ok). Kontrollerat på alien.1-up.se: handböckerna för registrator, beslutsfattare och huvudman samt Så behandlar vi personuppgifter visar de rättade texterna. Tagg `v2026.12.09`. |

## Överlämning till nästa AI-agent

All kod, alla texterna och alla tester är klara i arbetskatalogen (ej committade ännu; baserat på `HEAD = 0cfc587`, `v2026.12.08`). Full testsvit gick grönt (**1 675 passed**).

### Kvar att göra (i ordning)

1. **Snabb diff-genomgång (frivillig men rekommenderad):**
   - `git status --short` och `git diff --stat`.
   - **OBS:** `tmp/` är ospårad lokal skräpmapp — **stagea aldrig `tmp/`**!
   - Kontrollera att inga oavsiktliga ändringar finns bland de 44 ändrade + 2 nya filerna (`docs/plan/2026-12-09_fraga_ai_och_handbocker_synk.md`, `tests/test_fraga_ai_och_handbocker_synk.py`).
2. **Commit & push (svenskt meddelande, enl. `AGENTS.md` avsnitt 3 & 7):**
   - Stagea enbart de avsedda spårade/nya filerna (aldrig `tmp/`).
   - Uppdatera tabellen ovan till `Klar` innan commit (eller i samma commit).
   - `git commit -m "Synka Fråga AI, handböcker, guider, rundtur och dokumentation"`
   - `git push origin master`
3. **Deploy till demo och starta om alla fyra tjänster (`AGENTS.md` avsnitt 7):**
   ```bash
   cd ~/projects/autodiarium-demo && git fetch -q && git checkout -q --detach origin/master
   systemctl --user restart autodiarium-demo-web autodiarium-demo-watch autodiarium-demo-agent autodiarium-demo-mcp
   curl -s https://alien.1-up.se/halsa
   systemctl --user is-active autodiarium-demo-web autodiarium-demo-watch autodiarium-demo-agent autodiarium-demo-mcp
   ```
4. **Live-verifiera på `https://alien.1-up.se`:**
   - Logga in som **ADMIN** (Rita) och verifiera:
     - `/hjalp` → öppna t.ex. `/hjalp/handbok/admin_styrdokument`, `/hjalp/handbok/admin_begaran`, `/hjalp/handbok/beslutsfattare`, `/hjalp/externa/personuppgifter`, `/sa-arbetar-vi`.
     - `/api/sidhjalp?sida=/gallring`, `/api/sidhjalp?sida=/kalendarium`, `/api/sidhjalp?sida=/installningar`.
     - Fråga AI på `/gallring`, `/kalendarium` och en `/handlingar/{id}` (kolla att svar och Ja/Nej-verktyg fungerar).
   - Logga in som **BESLUTSFATTARE** (Bo) och verifiera Fråga AI på `/beslut/{id}` och `/api/tur`.
   - Logga in som **EHT** (Eva) och verifiera Fråga AI + `/eht/statistik`.
   - Kontrollera **Personalingång** (`/lamna-in?val=anteckning`) att Fråga AI kan öppna den.
   - Kör `diarium-verifiera` på demo-databasen (`/tmp/diarium-demo/d.db`) så hashkedjan är hel.
5. **Tagga ny release (bara efter godkänd liveverifiering):**
   ```bash
   git tag -a v2026.12.09 -m "Synk av Fråga AI (alla chattytor), handböcker, guider, rundtur och dokumentation"
   git push origin v2026.12.09
   ```

### Kända kvarstående småsaker utanför den här planens scope (från `v2026.12.08`, att ev. ta upp med användaren separat)
- `#gallringsstopp-panel` i `src/diarium/templates/arende.html:474` visas bara när `not elev` (döljs på elevärenden — avsiktligt eller värt att kolla).
- `gallring_redo` i `_revisor_tillsyn` (`src/diarium/ui.py:1181-1185`) filtrerar ännu inte bort `gallringsstopp_at IS NOT NULL` i sin SQL-räknare.

### Hindsight-initiativ
- Page ID: `kp-9d79827c3cf047ebbdd57e2040673a46` (*Fråga AI and handbooks/guides full sync sweep*).
