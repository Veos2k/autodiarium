# Kodgranskning 2026-12-16: samtidighet och små fynd

Granskningen av repot vid commit 834f367 gav sex fynd. Alla är rättade här. Rapporten med de sex fynden och
reproduceringarna finns i konversationen för sessionen; de nya testerna är det som kontrollerar rättelserna.

| Nr | Regel | Test |
|---|---|---|
| KR1 | `store.Store.write` skriver till en egen temporär fil per skrivning (samma bytes får samma sha). Två samtidiga skrivningar av samma fil krockar inte längre. | `tests/test_store_samtidighet.py` |
| KR2 | `porten.skicka_lank_om_tillaten` kontrollerar timgränsen och lägger in länken i en låst transaktion (`BEGIN IMMEDIATE`). Samtidiga anrop kan inte ge fler än 3 länkar per adress och timme. `ForManga` ger 429 i `/lamna-in/porten`. | `tests/test_porten_tak_samtidighet.py`, `tests/test_porten.py` |
| KR3 | `backup.starta_jobb` kontrollerar och lägger in jobbet i en låst transaktion. Samtidiga anrop ger bara ett väntande jobb av samma typ. | `tests/test_backup_jobb_samtidighet.py` |
| KR4 | Elevärendetyperna har en källa: `service.ELEVARENDE_TYPER` och `service.elevarende_ids_sql()`. `soklista.elev_sql()` och `bladdra._inte_elevarende()` bygger sina SQL därifrån; `bladdra._dolda_rubrik_typer()` räknar upp de dolda rubriktyperna från service-konstanterna. | `tests/test_elevtyper_en_kalla.py` |
| KR5 | Datumjämförelser som gäller svensk tid använder `service.stockholm_now()` i stället för `date.today()`: `chatt_installningar.bekrafta_installning`, `eht_chatt.vantar_pa_mig`, `statistik_rapport.till_pptx` och sökfrihetens snabbval i `ui.py`. | `tests/test_tid_stockholm.py` |
| KR6 | `statistik.handlangningstid` räknar p90 som nearest-rank: `dagar[ceil(0.9*n)-1]` i stället för `dagar[int(0.9*n)]` (som gav största värdet vid tio fall). | `tests/test_statistik_p90.py` |

## Läget

| Steg | Status |
|---|---|
| Fynden 1–6 | Rättade 2026-12-16 |
| Tester | 7 nya tester; hela sviten 1864 grön |
| Drift | efter commit, enligt checklistan |
