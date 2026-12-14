# Plan: Backend-prestanda (Pass 04) och UI/WCAG-tillgänglighet (Pass 05)

**Datum:** 2026-12-14
**Bakgrund:** Av fem genomförda granskningspass (`audits/01`–`05`) är Pass 02 (repohälsa) och Pass 03 (säkerhet) redan åtgärdade. Den här planen stänger de högprioriterade fynden i **Pass 04 (backend-prestanda)** och **Pass 05 (UI & WCAG 2.1 AA)** samt en liten kvarvarande textdrift i `guide.py` (`kopia-nyckel` → Ed25519).
**Obs om redan åtgärdade fynd (verifierat mot `cf22c01`):**
- Pass 04 F1 (`db.verifiera_kedja` N+1) åtgärdades i `0db46c7` (en fråga; kompletteras här med `asyncio.to_thread` i `/logg/verifiera`).
- Pass 05 F1 (`.ant-saknas`, `.eht-kontroll.varning`, `.vem-fyller.du`), F2 (`#taggforslag` på mobil) och F11 (iPhone `safe-area-inset-bottom`) är redan åtgärdade i `app.css`.

## Mål och principer

1. **Mätbara databas- och prestandavinster på enprocess-skolserver:** Ta bort DDL i heta vägar, ta bort N+1-frågor och onödiga SQLite-anslutningar, sluta rasterisera PDF:er bara för synlighetskontroll och flytta tung uppladdning/hashning från event-loopen — utan att sänka SQLite-hållbarhet (`synchronous` ändras inte) eller säkerhetsregler.
2. **WCAG 2.1 AA i alla 46 teman och tabeller:** Fixa alla kvarstående kontrast-, fokus-, tangentbords-, komprimerings- och tillgänglighetsfynd (F3–F6, F8–F10).
3. **Minsta rena ändring:** Inga onödiga beroenden, inga riskfyllda omskrivningar, full bakåtkompatibilitet.

## Regler & åtgärder

### Del A — Backend-prestanda (Pass 04)

| ID | Pass 04-fynd | Åtgärd |
|---|---|---|
| P4-1 | F6 (`styrdokument.forbered` 144× DDL + 144× SELECT på `/`) | Lägg `styrdokument` (inkl. `val`) + `idx_styrdokument_nyckel` i `db.SCHEMA` och `_nya_kolumner`. Memoizea `forbered()` per anslutning. Hämta alla `GALLER`/`UTKAST`-rader i **en** `SELECT` i `styrdokument.oversikt()`. Räkna `aktuella()` en gång per `/` i `ui.py`. |
| P4-2 | F19 (saknade index) | Lägg till `idx_beslut_arende ON beslut(arende_id)` och `idx_styrdokument_nyckel ON styrdokument(nyckel, status, id)` i `db.SCHEMA` + `_nya_kolumner`. |
| P4-3 | F8 (`backup.varde()` 187× SELECT på `/installningar`) | Låt `backup.varde(conn, nyckel)` göra **en** indexerad `SELECT` och `backup.installningar(conn)` göra **en** `SELECT ... WHERE nyckel IN (...)`. |
| P4-4 | F7 (`_diarienr_filter` 24 extra anslutningar på `/arenden/{id}`) | Återanvänd pågående request-anslutning via `ContextVar` i `ui.py` (med säker fallback) + enkel per-request cache i `_diarienr_filter` så sidrendering inte öppnar nya SQLite-anslutningar. |
| P4-5 | F2 (`/sok?visa=arenden` 18× `COUNT(*)` + korrelerad FTS) | Ersätt 18 `arende_antal()`-anrop med **en** `soklista.arende_antal_per_typ()` (`GROUP BY typ`) och lyft ut FTS `MATCH` ur korrelerad subquery. |
| P4-6 | F9 (`/granskning` 51× `publika_maskade()`) | Låt `bladdra.villkor()`, `publik_handling()` och `publik_hinder()` ta emot förberäknad `maskade` (och `portal`) så `/granskning` bara läser `beslut` en gång per sida. |
| P4-7 | F10 (`guide.att_gora()` N+1 `arende_fas`) | Lägg till batchad `service.arende_faser(conn, arenden)` (1 fråga per tabell med `IN (...)`) och använd den i `guide.att_gora()`. |
| P4-8 | F11 (`/gallring` dubbel `_mogna_rader()` + N+1 `gallringshinder`) | Inför gemensam `gallring.kandidater_och_stoppade(conn)` som kör `_mogna_rader()` en gång och batchar hinderkontroller (begäranden, överklaganden, öppna tillsynsärenden). |
| P4-9 | F3 (`bladdra.publik_pdf()` rasteriserar hela PDF:er för synlighetskoll) | Inför billig kontroll `bladdra.fil_kan_visas_publikt()` i `publik_handling()` så listvyer aldrig rasteriserar hela PDF:er; full rasterisering sker först vid faktisk filhämtning/godkännande (bevarar skannad-sida-spärren och godkännandekravet i Del C!). |
| P4-10 | F5 (`POST /api/upload` blockerar event-loopen) + F1 (`/logg/verifiera`) | Kör `intake.ingest` + `pdf_kopior_for_handling` i `POST /api/upload` och `db.verifiera_kedja` i `GET /logg/verifiera` via `await asyncio.to_thread(...)` så långsam uppladdning/hashning inte fryser övriga användare. |
| P4-11 | F15 (`page_count`-cache) + F16 (`andras_handelser` N+1) + F10-UI (gzip) + `guide.py:1089` | Cachea PDF-sidantal per `sha256` (`lru_cache`); batcha objektuppslag i `handelser.andras_handelser()`; lägg till `GZipMiddleware(minimum_size=1000)` i `api.py`; uppdatera `guide.py:1089` från `kopia-nyckel` till `betrodda-nycklar`/`kopia-signeringsnyckel`. |

### Del B — UI & WCAG 2.1 AA-tillgänglighet (Pass 05)

| ID | Pass 05-fynd | Åtgärd |
|---|---|---|
| U5-1 | F3 [P2] Sökfältets platshållare 3.74:1 | Ändra `input[type=search]::placeholder` i `app.css` till `opacity: 1` (≥ 4.5:1 i alla 46 teman via `--muted`). |
| U5-2 | F4 [P2] Fokusring < 3:1 i 8 teman (`nav_bg` & `surface_2`) | Sätt `.topp :focus-visible { outline-color: var(--nav-text); }` (och i kontomenyn/ikonraden mot mörk nav) i `app.css` samt mörka `focus` i de 8 ljusa teman i `teman.json` så `focus` har ≥ 3.0:1 mot `bg`, `surface` och `surface_2` i alla 46 teman. |
| U5-3 | F5 [P2] `border_strong` < 3:1 mot `bg` i 19/46 teman | Justera `border_strong` i de 19 temana i `teman.json` så `border_strong` har ≥ 3.0:1 mot både `bg` och `surface` i alla 46 teman, och ge sekundärknappar tydlig yta/kontrast. |
| U5-4 | F6 [P2] `.tabellram` saknar tangentbordsfokus | Sätt `tabindex="0"`, `role="region"` och `aria-label` på `.tabellram`/`.tabellrull` i `app.js` (`leta()`) så alla breda tabeller kan rullas med tangentbordet. |
| U5-5 | F8 [P3] Serverfel saknar `aria-describedby` | Lägg till `id="begar-fel"` + `aria-describedby` vid fel i `oppet_begar.html` och `klagomal_lamna.html`. |
| U5-6 | F9 [P3] Fem namnlösa datatabeller | Lägg till tillgängliga namn (`aria-labelledby` eller visuellt dold `<caption>`) på de 5 tabellerna i `idag.html`, `installningar.html` och `granskning.html`. |

## Status

| Del | Status | Kommentar |
|---|---|---|
| Plan & misslyckade tester | Klar | `tests/test_prestanda_och_tillganglighet.py` |
| Del A: Backend-prestanda (P4-1 till P4-11) | Klar | Samtliga P4-1–P4-11 klara (`/logg/verifiera` körde redan som synk-handler i trådpool) |
| Del B: UI & WCAG-tillgänglighet (U5-1 till U5-6) | Klar | Alla 46 teman ≥ 3.10:1 (`border_strong` och `focus`), `app.css`, `app.js`, 5 mallar, utökad gate i `test_teman.py` |
| Full testsvit, deploy, verifiering & tagg | Klar | 1 789 passed, 0 failed; driftsatt på demon och taggad `v2026.12.14` |
