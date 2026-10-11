# PLAN_JUNIOR.md — Sök + Bläddra merge (phase A) and Statistik page (phase B)

Author: senior (2026-10-11). Reader: junior. Read this whole file once before you start.

## 0. Rules for you (junior) — always
- Reasoning style: use the **pythonic-reasoning** skill (pseudocode + telegraphic English) for all your own
  planning. File: `/home/villjam/.prime/agent/prompts/pythonic-reasoning.md`.
- Coding style: use the **ponytail** skill (full). File: `/home/villjam/.prime/agent/skills/ponytail/SKILL.md`.
  Reuse code that exists (`bladdra.py`, `soklista.py`, `_sokfilter.html`, `_bladdra_rader.html`, `hjalp` macro).
  No new abstraction layers. No JS chart library. Only ONE new dependency in the whole plan (phase B, `python-pptx`).
- Read before you write: `docs/reference/ui-conventions.md`, `docs/reference/code-map.md`, `tests/test_ui_flows.py`
  (do NOT edit that file), `tests/test_docs.py` (every new route must be in `docs/reference/http-api.md`).
- UI text is Swedish, short sentences, plain words (the project rule). Comments in code: Swedish, like the rest.
- WCAG 2.1 AA: tables have `<caption>`, charts have `role="img"` + `<title>` + a data table next to them.
- Run tests: `uv run pytest -q` (about 4–5 min, must be all green before every commit).
- Commit per step with a Swedish message. Then `git push`. Restart demo: `systemctl --user restart autodiarium-demo-web`.
- If you are stuck > 3 tries on the same error: stop, write what you tried, and report to the parent.
- Do not touch: `/oppet` (public portal) behaviour, `tests/test_ui_flows.py`, Hindsight, llama-server, systemd files.

---------------------------------------------------------------------------------------------------------------------
## PHASE A — one menu item "Sök", Bläddra's overview + tree inside it

Goal (user decision 2026-10-11, all of 1–5):
1. Logged-in menu: only **Sök**. Remove the **Bläddra** link (`templates/base.html` line ~36). `/oppet` link stays.
2. Empty Sök page (no `q`, no filter) = Bläddra start: process cards + "Senast i diariet" (+ the tag chips).
   Not the long "Alla handlingar (N)" table any more.
3. One search engine: Sök's (`soklista.sok_lista`). Click on a process card == Sök's process filter.
   Above the result: year chips (2025, 2026 …) for the chosen process → filter by year.
4. View switch **Lista | Träd** above the result (both tabs Handlingar). `vy=lista` (default) = today's table.
   `vy=trad` = Bläddra's tree (process → år → ärende → handlingar) built from the SAME filtered rows.
5. `/oppet` (public) unchanged: keeps `bladdra.trad()` and `bladdra.html` with `publik=True`.
   `/bladdra` (logged in) → `303` redirect to `/sok?vy=trad&<same query params>` (process, ar, tagg, q).

```python
# --- ui.py: sok_page ---------------------------------------------------------------
p = _sok_params(request)                       # exists
vy = "trad" if qp.get("vy") == "trad" else "lista"
ar = qp.get("ar", "")                          # new: year filter "2026"
start = not p["q"] and not filter_aktiva and not ar and visa != "arenden"
if start:
    oversikt = bladdra.trad(conn, publik=False)        # processer, senaste, taggar, totalt  (reuse!)
    # template: render process cards + senaste (move that markup from bladdra.html into a new
    # partial templates/_oversikt.html; include it from BOTH bladdra.html (publik) and sok.html)
elif ar:
    # year filter: reuse existing date filter params of _sok_params if they exist (check names: från/till?)
    # else add: WHERE strftime('%Y', COALESCE(h.inkom_at, h.upprattad_at)) = ?   (same expr as bladdra._datum_sql)
if p["process"]:
    ar_val = bladdra.trad(conn, publik=False, process=p["process"]).ar    # [{ar, antal}]  -> year chips
if vy == "trad":
    rows = sok_lista(...all hits, not paged, cap MAX_VISA...)   # same filter as list
    tree = grupp(rows)   # new small fn in bladdra.py:
                         # {process: {ar: {arende_or_None: [rows]}}}, sorted: process kod, ar desc, arende nr
# links: process card href = /sok?process=<kod>   ; year chip href = current url + ar=<år> (toggle off on 2nd click)
#        switch: Lista -> vy removed ; Träd -> vy=trad ; keep all other params
```

Template notes:
- `sok.html`: if `start` → include `_oversikt.html` under the search form, no table. Keep search form on top
  (one search field only — the big Bläddra field goes away for logged-in users; Sök's field is the one).
- Tree view: reuse the CSS classes from `bladdra.html` (`bladdra`, `bladdra-trad`, `bladdra-lista`, `ar-kort`) and
  `_bladdra_rader.html` for the rows. `<details>` per process/year/ärende (native, no JS). Open the levels that
  have hits when a search/filter is active.
- Bläddra text "Samma uppgifter som i Sök." → delete (now it IS Sök).
- Help texts: grep `content/handbok`, `content/dokument`, `docs/` for "Bläddra" → rewrite to
  "Sök → Träd". Keep "Öppet diarium" texts.
- REVISOR: today has no access to /sok or /bladdra (403). Keep that (decision is the senior's/user's, not yours).

Tests (new file `tests/test_sok_oversikt.py`, use `env`, `logga_in` from test_ui_flows):
```python
assert "Bläddra" not in nav_text(get("/"))                      # menu
s = get("/sok"); assert s.select(".process-kort li") and not s.select("table.traffar")   # start = overview
s = get("/sok?process=3.3"); assert year_chips(s)                                       # chips
assert rows(get("/sok?process=3.3&ar=2027")) == expected_from_db                         # year filter works
t = get("/sok?q=kränkande&vy=trad"); assert same_ids(t, get("/sok?q=kränkande"))          # same engine
r = client.get("/bladdra?process=3.3", follow_redirects=False); assert r.status_code == 303 and "vy=trad" in r.headers["location"]
assert get_anon("/oppet").status_code == 200                                            # public untouched
```
Update `tests/test_bladdra.py` only where it tests the logged-in `/bladdra` page (now a redirect).
Commit: "Sök och Bläddra blir en sida: översikt, årsval och vyn Träd".

---------------------------------------------------------------------------------------------------------------------
## PHASE B — Statistik page (`/statistik`)

Who: roles **REVISOR, BESLUTSFATTARE, SYSADMIN** (user decision). Others → 403. Menu item "Statistik" only for them.
(ADMIN = registrator is NOT in the list. Do not add it. Senior asks the user.)
Only aggregates: never show names, avsändare or beskrivning on this page (Revisor + OSL). Counts < 3 are fine to
show (no person data), but NO drill-down lists of handlingar here.

### B1. Time scales and period
```python
SKALOR = {"vecka": "%G-V%V", "manad": "%Y-%m", "kvartal": q(), "lasar": lasar(), "ar": "%Y"}
# läsår = 1 juli – 30 juni, label "2026/27". kvartal label "2026 K1".
# UI: chips for skala + <input type="date"> från/till (native). Defaults: skala=manad, last 12 months.
# Compare: same length previous period -> show delta ("+12 % mot förra perioden"), arrow ▲▼, colour + text (not colour only).
def bucket(datum_iso, skala) -> str        # pure python, unit tested, Europe/Stockholm dates (use existing stockholm_now helpers)
def serie(rows, skala, fran, till) -> list[(label, value)]   # fill empty buckets with 0 (no gaps in charts)
```
Put all SQL + calculations in ONE new module `src/diarium/statistik.py` (pure functions taking `conn`).
SQL: plain sqlite, GROUP BY in Python after fetching (data is small, < 100k rows). No pandas.

### B2. Key metrics (Swedish labels in UI). Map each to real columns — check `db.py` schema first.
Volume
1. Handlingar per period: inkomna vs upprättade (`handling.riktning`, date = COALESCE(inkom_at, upprattad_at)). Stacked bars.
2. Handlingar per process (IHP `process_kod`), top 8 + "Övrigt". Horizontal bars.
3. Kanal: e-post / skanner / inlämningsmapp / uppladdning (find column or tag `via-*`). Bars.
Begäran om allmän handling (TF 2 kap. — "skyndsamt"; JO: normally same day / a few days)
4. Antal begäranden per period (+ GDPR-begäran separate series if type exists).
5. Handläggningstid: median and 90th percentile, days from `mottagen_at` to beslut/utlämnat. Line.
6. Andel klara inom tidsmålet (`tidsmal_at`) — KPI card with %, trend line. Försenade öppna just nu (count).
7. Utfall: utlämnat allt / med maskning / avslag (`beslut`), per period. Stacked bars. Överklaganden (`overklagande`) count.
Sekretess
8. Andel handlingar med sekretessmarkering (sekretess_lagrum not empty) per period + top lagrum (OSL 23:2, 25:1 …).
Ärenden
9. Öppna vs avslutade ärenden; ålder på öppna ärenden (0–30, 31–90, 91–365, >365 dagar) — the backlog.
Kvalitet / arbetsflöde
10. Tid från intag till granskad (`granskad_at` − intag): median days.
11. AI-stödets säkerhet vid intaget: Grön / Gul / Röd share, and share of AI proposals changed by a person
    (`audit_logg` / `rattelse` — if hard, skip and say so in report).
12. Gallring: gallrade handlingar per period (`gallrad_at`). Makulerade (`makulerad_at`).
Board signals (skollag 6 kap. 10 § — huvudman must be told about kränkande behandling)
13. Anmälningar om kränkande behandling per period (process 3.3 / tag `krankande-behandling`/`larm-krankning`),
    klagomål and Skolinspektionen-ärenden (tag `skolinspektionen`/`tillsyn-och-granskning`). Line, with läsår scale.
Top of page: 4–6 KPI cards (number + delta + one-line meaning). Then sections with one chart + its table each.

### B3. Charts = server-side SVG (no JS lib)
```python
# src/diarium/diagram.py  (~200 lines total, pure functions, return SVG string)
def stapel(serier, labels, titel, staplad=False, liggande=False) -> str
def linje(serier, labels, titel) -> str
def ring(delar, titel) -> str        # donut, max 6 parts; only if it reads better than bars
# Rules: viewBox, width 100%; theme colours via CSS vars (fill="var(--fas-in)" etc. inline style works in inline SVG)
#        BUT exports need real hex colours -> pass palette= dict; page uses CSS vars, export uses hex.
#        Nice-round y-axis ticks (1-2-5 steps), thin grid, labels never overlap (skip every n-th x label),
#        <title> + <desc>, values as <title> on each bar/point (hover tooltip, native).
#        Max 6 colours, colour-blind safe palette (Okabe-Ito). Patterns not needed.
```
Look at existing SVG/CSS style (`static/app.css`, card style `.kort`) so it fits the themes and dark mode.

### B4. Export (buttons per chart + "Hela rapporten")
URL: `/statistik/export?format=<f>&mått=<id|alla>&<same period params>`. Same role check.
```python
FORMAT = {
  "csv":  stdlib csv, ';' separator + UTF-8 BOM (Swedish Excel),            # table data
  "xlsx": xlsxwriter (comes with python-pptx) — one sheet per metric + NATIVE Excel chart,
  "pptx": python-pptx — title slide (huvudman, period) + one slide per metric with NATIVE editable chart
          (pptx.chart.data.CategoryChartData) + small table/notes. For the board meeting.
  "svg":  diagram.py output with hex palette,
  "png":  PyMuPDF (already a dependency): fitz.open(stream=svg_bytes, filetype="svg") -> page.get_pixmap(dpi=200)
  "pdf":  PyMuPDF: each chart SVG -> pdf page (doc.convert_to_pdf()), insert_pdf into one report; table page via
          page.insert_text / fitz.Story (check what works, keep it simple). A4 landscape.
  "json": json.dumps of the numbers (cheap, good for other tools),
}
# + print CSS (@media print) so the browser's own "Skriv ut / Spara som PDF" gives a clean page. Native, free.
# ODS/ODP: skip (LibreOffice opens xlsx/pptx). YAGNI.
```
Add `python-pptx` with `uv add python-pptx`. Check `XlsxWriter` comes with it (`uv tree`); if not, `uv add xlsxwriter`.
Filename: `statistik-<mått>-<från>-<till>.<ext>`. Content-Disposition attachment.

### B5. Tests (`tests/test_statistik.py`)
```python
test_bucket()            # vecka/manad/kvartal/lasar/ar edge dates: 2026-06-30 vs 2026-07-01 läsår, ISO week 53
test_serie_fills_zero()
test_roles()             # REVISOR/BESLUTSFATTARE/SYSADMIN 200, ADMIN 403, anon -> login redirect
test_page_has_kpi_and_charts()   # svg role=img + table caption per section
test_no_person_data()    # page + exports contain no avsändare / beskrivning text from seed
for f in FORMAT: test_export(f)  # status 200, right content-type, file opens:
    # xlsx/pptx: zipfile.is_zipfile + python-pptx Presentation() loads + slide count;  png: starts b"\x89PNG"
    # pdf: fitz.open() page_count >= 1 ; svg: startswith "<svg" ; csv: header row
test_numbers_match_db()  # one metric (handlingar per månad) vs direct SQL count
```
Docs: `docs/reference/http-api.md` (routes), `docs/reference/code-map.md` (statistik.py, diagram.py),
handbok: short "Statistik" section for revisor/beslutsfattare (what each KPI means, one line each).
Commits: B1–B3 "Statistiksida: nyckeltal och diagram", B4 "Statistik: export (CSV, XLSX, PPTX, PDF, PNG, SVG)".


---------------------------------------------------------------------------------------------------------------------
## PHASE C — Revisor: browse, stickprov (sample) review, Öppet-vs-internal check   (user decision 2026-10-11)

Why: today REVISOR only verifies + downloads the audit log and sees NO handlingar (handbok/revisor.md). The user wants
the revisor to (1) verify the log (exists — keep), (2) browse ALL handlingar without knowing what exists (Sök/Träd),
(3) review what is saved, how it is classified, what is on /oppet and what is masked. The role also covers the
dataskyddsombud (DSO). Statistik for ADMIN stays OFF (user: on purpose).

### C0. Research first (websearch skill, Swedish primary sources). Output: `docs/explanation/revision.md`
Find and cite (link + short quote/§). Mark every claim you are unsure of with "(osäkert – kontrollera med jurist)".
```python
sources = [
  "OSL 5 kap. 1–2 §§ registrering av allmänna handlingar (vad som ska registreras, när, vilka uppgifter)",
  "TF 2 kap. – utlämnande, skyndsamhet; JO-praxis om handläggningstid",
  "Offentlighetsprincipen för fristående skolor: gäller den nu? lag + ikraftträdande (verify, do not assume)",
  "Riksarkivet / arkivtillsyn: checklista för diarieföring och gallring (RA-FS), informationshanteringsplan",
  "Revisor i aktiebolag (ABL 9 kap.): rätt till upplysningar; god revisionssed (FAR), ISA 530 stickprov",
  "Sekretess mot egen revisor/DSO: OSL 10 kap. (vilken paragraf bryter sekretessen, om någon?); DSO tystnadsplikt",
  "IMY: loggning och åtkomstkontroll (behörighet efter behov), GDPR art. 5.1 f, 32, 38–39",
]
# Then: list concrete revision checks the sources support -> these become the checklist in C2.
```

### C1. Read access (minimum, need-to-know)
```python
# REVISOR gets: /sok (Lista + Träd + översikt), /arenden/{id}, /handlingar/{id}  -- READ ONLY
# - every form/button that changes something: hidden for REVISOR (grep the existing `!= "REVISOR"` checks, reuse)
# - API: all POST/PUT/DELETE still 403 for REVISOR (add one test that loops over write routes)
# Metadata (nr, datum, process, riktning, taggar, sekretess-lagrum, status, granskad av, gallring) = visible.
# File CONTENT (pdf/text/preview) = "Öppna för granskning": form with required reason (skäl) -> audit_logg row
#   (handling, actor, skäl) -> then show. Reuse audit `logg()` in service.py. Nothing else, no new tables.
# Beskrivning/avsändare hidden in the diary (dolda fält) stay hidden in lists for REVISOR too; shown only after
#   "Öppna för granskning". (Senior's default until the jurist answers C0's sekretess question.)
```

### C2. Granskning (stickprov) page `/granskning` (REVISOR only)
```python
# Input: period (från/till), antal (default 25), optional process. Button "Dra stickprov".
# Sample = random.Random(seed).sample(ids, n); seed stored -> same sample reproducible (show seed on the page).
# Per item: checklist from C0, e.g.
CHECK = ["Registrerad utan dröjsmål (inkom -> registrerad)", "Rätt process enligt IHP", "Rimlig sekretessmarkering",
         "Beskrivningen röjer inget sekretessbelagt", "Visning i Öppet diarium stämmer (se jämförelse)",
         "Maskningen täcker det som ska döljas", "Gallring enligt IHP (om gallrad)"]
# answer per check: OK / Avvikelse (+ kommentar). Save as audit_logg rows (typ GRANSKNING) -> no new table if possible;
#   if you really need one: table granskning(id, seed, fran, till, skapad_av, skapad_at) + granskning_rad(...). Keep tiny.
# Jämförelse per item: two columns side by side: "Internt" vs "Öppet diarium" (reuse bladdra.publik_handling and
#   bladdra.publik_pdf for the public, masked version). Clear text if not public: "Visas inte i Öppet diarium: <skäl>".
# Export: granskningsrapport as PDF + CSV (reuse phase B export helpers). Includes seed, period, log-verify result.
```

### C3. Tests + docs
- REVISOR: GET pages 200, every write route 403, content needs reason and writes audit row, sample reproducible
  with same seed, comparison shows masked version, report exports open.
- Update `content/handbok/revisor.md` ("Ser inga handlingar" is no longer true) + http-api.md.
Commit: "Revisor: läsåtkomst, stickprovsgranskning och jämförelse med Öppet diarium".

## Done = report to parent (short, telegraphic):
- commits (sha + title), test count, what you skipped and why, open questions.
