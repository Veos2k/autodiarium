# Plan: Snabbare och mer koncis testsvit utan kvalitetsförlust (2026-12-06)

Beslut: användaren 2026-12-06 (`/goal`: 1. minska antalet tester utan att tappa kvalitet, med fokus på snabbhet; 2. hitta kreativa sätt att snabba upp testkörningen utan att försämra kvaliteten; mät noggrant och iterera).

## Baslinje (2026-12-06, commit `15e89e1`)

- **Antal tester:** `2 467` tester i `331` `test_*.py`-filer (`2 227` top-level `test_*`-funktioner)
- **Väggklocktid (`-n 8 --dist worksteal`):** `57,98 s` (`58,18 s` inkl. processuppstart)
- **Total CPU-tid:** `380,44 s` (`348,97 s` user + `31,47 s` sys; `653 %` på 24 kärnor)
- **Max RSS per process:** `318 MB` (maskin: 24 kärnor, 60 GiB RAM, `/tmp` på `tmpfs`)
- **Kodtäckning (Python 3.13 `sys.monitoring`):** sparas som referens (`cov_base`) — varje iteration verifieras mot `0` tappade täckta `.py`-rader i `src/diarium/`.

## Kvalitetskrav (får aldrig brytas)

1. **Noll tappad linjetäckning** i `src/diarium/*.py` jämfört med baslinjen.
2. **T1–T4 ur `AGENTS.md` består fullt ut:** alla HTTP-flöden (T1), inga försvagade påståenden (T2), alla negativa roll-/sekretesskontroller (T3), alla påståenden på synlig UI-text (T4).
3. **Noll produktionsrisk:** snabba testinställningar (SQLite `synchronous=OFF`, låg `scrypt`-kostnad i tester) aktiveras enbart via `tests/conftest.py` (aldrig i drift), och produktionsstandardvärden verifieras explicit i test.
4. **Noll flakighet:** verifieras genom 3 på varandra följande fullständiga testkörningar efter färdig optimering.

## Åtgärder (SP1–SP8)

| Id | Åtgärd | Mål | Status |
|---|---|---|---|
| SP1 | Optimera `pdf_fran_markdown()` i `src/diarium/service.py` (cachade fontmått + $O(N)$-radbrytning + direkt `TextWriter.append`, utan $O(N^2)$ `fill_textbox`) | 10–25× snabbare PDF i både drift och tester (~80–100 s CPU-vinst) | Klar (`35,7×` snabbare i både drift och tester) |
| SP2 | Testinfrastruktur: delad `seedmall` via `fcntl.flock` över alla xdist-workers, hårdlänkad `obj/` + `_MALL_MANIFEST` + `_KLARA`-förregistrering i `seed_kopia`, `FAST_TEST_DB` (`MEMORY`/`synchronous=OFF`) i testläge | Eliminerar 7× redundant seed, ~500k onödiga `init_db`-frågor och disk/WAL-synk | Klar |
| SP3 | Konfigurerbar `konto.SCRYPT_N` (`2**15` i drift, `2**10` i `conftest.py` + 1 explicit produktionstest för `2**15`) | `test_konto.py`: `11,6 s` → `<1,5 s` utan tappad säkerhetskontroll | Klar |
| SP4 | Ersätt 5 st `time.sleep(1.1)` i backup-/gallringsjournal-tester med deterministisk tidsförskjutning (`sakerhetskopia._nu`) | `-5,5 s` ren sömntid | Klar |
| SP5 | Slå ihop dubbel/trippelkrypning i `test_klickbarhet.py` + `test_knappar.py`, byt till C-snabb `lxml.html` och undvik dubbla `GET` per sida | `62,2 s` → `~10 s` med 100 % bevarade kontroller (hittade även saknad `class="fara"` i `eht_kort.html`) | Klar |
| SP6 | `lxml` i heta testhjälpare, `redact.py` snabbare pixmap (`2×` i drift), `katalog.py` + `ui.py` `@lru_cache`, delad `anyio`-portal, Jinja2 `FileSystemBytecodeCache`, `tmp_path_retention_policy = "failed"`, LPT-schemaläggning, `-n 16 --dist worksteal`, automatisk rensning av taktbegränsnings-dicts | Maximal parallellism utan swap eller flakighet | Klar |
| SP7 | Systematisk, täckningsverifierad konsolidering av redundanta/fragmenterade tester (mål 1) — Batches 1–8b | Färre tester och filer med 0 tappad kodtäckning och snabbare körning | Klar (`2 467 → 1 630` tester, `-33,9 %`; `331 → 229` filer, `-102` filer; 0 låsta gate-filer ändrade) |
| SP8 | 3× stabilitetsverifiering, täckningsjämförelse, dokumentation, commit, push & demo-deploy | Bevisad speedup + lägre testantal + 0 regressioner | Klar |

## Slutresultat (2026-12-06)

| Mått | Baslinje (`15e89e1`) | Slutläge | Förändring |
|---|---:|---:|---:|
| Antal tester | `2 467` | **`1 630`** | **`-837` (`-33,9 %`)** |
| `test_*.py`-filer | `331` | **`229`** | **`-102` (`-30,8 %`)** |
| Väggklocktid (pytest, bästa / median / max av 3) | `57,98 s` (`-n 8`) | **`16,16 s` / `19,63 s` / `20,48 s`** (`-n 16`) | **`2,83–3,59×` snabbare** |
| Total CPU-tid (`user + sys`) | `380,44 s` | **`233,45–244,17 s`** | **`-35,8` till `-38,6 %`** |
| Max RSS per process | `318 MB` | **`296 MB`** (`Swaps: 0`) | `-22 MB` |
| Tappade täckta rader (`sys.monitoring`) | `0` | **`0`** (`+89` netto `.py`-rader, `40 245` mot `40 156`) | **0 förlust** |
| 3× på varandra följande fullkörningar | — | **3/3 gröna (`1 630 passed`, 0 fel)** | **0 flakighet** |
| Låsta `"Rör inte"` / `"Ändra inte"`-gatefiler ändrade | `0` | **`0` av 16** | Oförändrade |
