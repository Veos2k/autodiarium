# Åtkomstloggning (READ), gallringsstopp och lagkravspåminnelser

**Datum:** 2026-12-08  
**Beslut:** beslut av användaren 2026-12-08 (genomför fullständig READ-åtkomstloggning, gallringsstopp för tvist/tillsyn/överklagande samt riktade påminnelser för DPIA, PUB och kommunens arkivmyndighet där det behövs; hoppa över behörighetsstyrning per verksamhet då samtliga enheter har samma ledning och ligger i samma byggnad).

## Lagstöd (kontrollerat i `docs/lagkallor/`)

- **GDPR art. 32.1 b och d** (`docs/lagkallor/utdrag/gdpr.md`) + IMY-praxis (DI-2019-7024 och IMY-2022-9092, sammanställd i `docs/juridik/intern_atkomst.md`): spårbarhet vid läsning av känsliga och elevrelaterade uppgifter. Åtgärdar även glappet mot `docs/explanation/privacy.md` och `src/diarium/content/dokument/konsekvensbedomning.md`.
- **Arkivlagen 10 §** (`docs/lagkallor/utdrag/arkivlagen.md`) + **TF 2 kap.** (`docs/lagkallor/utdrag/tf-2-kap.md`): allmänna handlingar får inte gallras medan de ingår i en pågående begäran, ett överklagande, en pågående tillsyn eller en tvist.
- **GDPR art. 28 och 35** (`docs/lagkallor/gdpr.txt`) + **Arkivlagen 8 §** (`docs/lagkallor/utdrag/arkivlagen.md`): konsekvensbedömning (DPIA), personuppgiftsbiträdesavtal (PUB) när externt biträde används, samt samråd med kommunens arkivmyndighet inför 2029.

---

## Del 1 — Fullständig åtkomstloggning (AL1–AL4)

- **AL1 — Gemensam logghjälp (`db.logg_las`):** Skriver en `READ`-rad i `audit_logg` utan personnamn (`aktor_typ='ANVANDARE'`, `aktor_id=str(user["id"])`, `tabell`, `rad_id`, `kanal`, valfri namn-fri `efter`). Stödjer valfri dedubblering inom ett kort fönster (`dedup_sek=60`) för flersidig förhandsvisning så att en 20-sidig PDF inte skapar 20 identiska rader samma sekund.
- **AL2 — Elevärenden och formulär:** `GET /eht/arenden/{id}` (`ui.py`) loggar `READ` på `arende` (`kanal="EHT"`). `GET /eht/arenden/{id}/uppgifter/{uid}` (`eht.py`) loggar `READ` på `arende_uppgift` (`kanal="EHT"`, `efter={"arende_id": id}`). Endast efter godkänd behörighets- och existenskontroll.
- **AL3 — Förhandsvisning av PDF-sidor:** `GET /filer/{fil_id}/sida/{n}.png` (`ui.py`) loggar `READ` på `fil` (`kanal="forhandsvisning"`, `dedup_sek=60`).
- **AL4 — Handlingar, ärenden och begäranden:** `GET /handlingar/{id}` (`tabell="handling"`, `kanal="WEBB"` — loggas efter byggandet av `handlingslogg` för revisor), `GET /arenden/{id}` (`tabell="arende"`, `kanal="WEBB"`), `GET /begaran/{id}` (`tabell="begaran"`, `kanal="WEBB"`), och `GET /api/arenden/{id}` (`tabell="arende"`, `kanal="API"`). Samtliga efter behörighetskontroll, utan personnamn och med obruten hashkedja.

## Del 2 — Gallringsstopp / Legal Hold (GS1–GS6)

- **GS1 — Datamodell (`db.py` + `docs/reference/data-model.md`):** Nya kolumner på både `handling` och `arende`:
  `gallringsstopp_at TEXT`, `gallringsstopp_av INTEGER`, `gallringsstopp_typ TEXT`, `gallringsstopp_skal TEXT`.
  Godkända typer (`GALLRINGSSTOPP_TYPER`): `TVIST`, `TILLSYN`, `BEGARAN`, `ANNAT`.
- **GS2 — Automatiskt och manuellt gallringshinder (`service.py` + `gallring.py`):**
  En handling kan **aldrig** gallras (varken i `gallring.kandidater()` eller i `service.gallra()`) om något av följande gäller:
  1. Manuellt gallringsstopp på handlingen (`handling.gallringsstopp_at IS NOT NULL`).
  2. Manuellt gallringsstopp på handlingens ärende eller något länkat ärende (`handling_lank`).
  3. Handlingen ingår i en öppen begäran (`begaran_handling` eller `begaran.kalla_handling_id`, `begaran.status = 'NY'`).
  4. Handlingen ingår i ett pågående överklagande (`overklagande` med `status IN ('OVERKLAGAD', 'OVERLAMNAD')`, `omprovning_pagar = 1`, eller ändrande dom där `dom_atgardad_at IS NULL` — via begäran eller direkt i överklagandeärendet).
  5. Handlingen ingår i ett öppet tillsynsärende (`arende.typ = 'TILLSYN'` och `status = 'OPPEN'`, direkt eller via `handling_lank`).
  6. Befintliga hinder (GDPR art. 18 `begransad_at`, `< 7 år`, `bevaras_till` saknas/i framtiden, `FULL`-läge utan `gallringsbeslut_ref`).
  Gallringsstopp döljer **inte** handlingen från sökning, begäranden eller AI-stöd (till skillnad från GDPR art. 18).
- **GS3 — Tjänstelogik (`service.py`):** `gallringsstopp_satt(conn, tabell, objekt_id, typ, skal, aktor_id)` och `gallringsstopp_hav(conn, tabell, objekt_id, aktor_id)` för `handling` och `arende`. Validerar typ och skäl (5–500 tecken, inga personnummer), avvisar gallrade/makulerade handlingar, loggar `UPDATE` i `audit_logg` utan personnamn/fritext (`{"gallringsstopp": True, "typ": typ}`).
- **GS4 — API-rutter (`api.py` + `guide.py` + `docs/reference/http-api.md`):**
  - `POST /api/handlingar/{id}/gallringsstopp` (`require_role(request, "ADMIN", "BESLUTSFATTARE")`)
  - `POST /api/arenden/{id}/gallringsstopp` (`require_role(request, "ADMIN", "BESLUTSFATTARE")`)
  - 400 med `X-Fel-Falt` vid fel inmatning, 404 okänd, 403 fel roll (`REVISOR`, `EHT`, `HUVUDMAN`), `KLART_API`-kvitto.
- **GS5 — Gränssnitt på `/handlingar/{id}` och `/arenden/{id}`:**
  - Tydlig varningsnotis när manuellt eller automatiskt gallringsstopp gäller.
  - Flik **Gallringsstopp** på `/handlingar/{id}` och hopfällbar ruta på `/arenden/{id}` (även avslutade ärenden) för att sätta eller häva gallringsstopp (`hx-post`, ingen inline JS).
- **GS6 — `/gallring` (`gallring.py` + `templates/gallring.html`):**
  - Förklarande text uppdaterad med gallringsstopp, överklaganden och tillsyn.
  - Separat översikt `#stoppade-gallring` som visar handlingar vars bevarandetid har gått ut (och som är >= 7 år) men som hålls kvar av gallringsstopp, pågående begäran, överklagande, tillsyn eller art. 18 — med orsak och länk till handlingen.

## Del 3 — Riktade lagkravspåminnelser (PM1–PM3)

- **PM1 — DPIA (`konsekvensbedomning`):** Redan obligatoriskt 2027-styrdokument i `styrdokument.py`, med i Dag 1 steg 5 och i Kalendarium (`X styrdokument ska finnas` + årlig översyn). Inget duplikat läggs till i systemhändelserna; däremot visas kort statuslänk i Kalendariums efterlevnadskort så länge DPIA saknas.
- **PM2 — PUB-avtal (`personuppgiftsbitradesavtal`):** Fortsätter ligga under *Vid behov* i `styrdokument.py` (bryter inte slimmad vy), men `kalendarium._system()` lägger till en riktad påminnelse (`Teckna personuppgiftsbiträdesavtal (PUB)`) **endast när** `personuppgiftsbitradesavtal` är `SAKNAS` **och** externt biträde är konfigurerat (extern e-post via SMTP/IMAP eller molnkopia via `backup_moln`). Försvinner automatiskt när PUB registrerats som gällande.
- **PM3 — Samråd med kommunens arkivmyndighet inför 2029:**
  - `kalendarium._system()` lägger till en påminnelse (`Samråd med kommunens arkivmyndighet inför 2029`, med konfigurerad kommun ur `huvudman_kommuner`, länk `/kalendarium#arkivmyndighet`) när `idag <= 2029-01-01` och `installning.arkivmyndighet_kontaktad` inte är markerad som klar.
  - Ny rutt `POST /api/kalendarium/arkivmyndighet` (`ADMIN`/`SYSADMIN`, i `delegation_rutter.py` + `KLART_API` + `http-api.md`) och kompakt kort `#arkivmyndighet` på `/kalendarium` där man med ett klick kan markera samrådet som klart (med valfri kort notering, t.ex. *"Svar från Exempelkommun sparat i e-post"*) eller ångra.

## Status

| Del | Status | Notering |
|---|---|---|
| AL1–AL4 — Fullständig READ-åtkomstloggning | Klar | `db.logg_las()` med 60 s dedubblering för förhandsvisning/omladdning, loggar `/eht/arenden/{id}`, `/eht/arenden/{id}/uppgifter/{uid}`, `/filer/{fil_id}/sida/{n}.png`, `/handlingar/{id}`, `/arenden/{id}`, `/begaran/{id}`, `/api/arenden/{id}`. Verifierad med obruten hashkedja |
| GS1–GS6 — Gallringsstopp (manuellt + automatiskt) | Klar | Kolumner på `handling` och `arende`, `service.gallringshinder()`, automatiskt stopp vid öppet `TILLSYN`-ärende, pågående `overklagande` och öppen `begaran`, manuellt stopp via `/api/handlingar/{id}/gallringsstopp` och `/api/arenden/{id}/gallringsstopp`, UI på handling/ärende/gallring (`#stoppade-gallring`) |
| PM1–PM3 — Riktade påminnelser (DPIA, PUB, arkivmyndighet) | Klar | Villkorlig PUB-påminnelse i Kalendarium när extern e-post/molnkopia finns och PUB saknas, samrådspåminnelse med kommunens arkivmyndighet inför 2029 med 1-klicks klarmarkering (`POST /api/kalendarium/arkivmyndighet`) samt statuslänkar på `/kalendarium` |
| Tester & verifiering | Klar | Full testsvit grön (`1 670 passed`), driftsatt och live-verifierad på demon |
