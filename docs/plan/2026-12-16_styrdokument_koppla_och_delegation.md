# Plan: Koppla befintlig handling till styrdokument, AI-sök och framtida delegationsdatum

**Datum:** 2026-12-16 (beslut av användaren 2026-12-16)

## Bakgrund
1. När skolan redan har laddat upp beslutade styrdokument (policyer, rutiner m.m.) som vanliga handlingar i diariet under process `1.1`/`1.2` visade *Styrdokument* fortfarande **Saknas**, eftersom översikten bara läser tabellen `styrdokument` (`status = 'GALLER'`) och det saknades ett sätt att koppla en redan registrerad handling utan att ladda upp filen en gång till (dubblett).
2. Ett underskrivet delegationsbeslut med framtida `galler_fran`-datum (status `VANTAR`, t.ex. `2027-01-01`) visades som **Saknas** på *Styrdokument*, eftersom `styrdokument.lage()` bara kontrollerade `delegation.galler()` och `delegation.utkast()`, inte `delegation.vantande()`.

## Regler
- **SK1 — Koppla befintlig handling som gällande styrdokument (`POST /api/styrdokument/{nyckel}/koppla-handling`):**
  - Tillåts för `ADMIN` (och `BESLUTSFATTARE` enbart för `plan_krankande`; nekas med 403 för `HUVUDMAN`, `REVISOR`, `EHT` och 401 för oinloggad).
  - Skapar **ingen** ny handling (inga dubbletter). Sätter `styrdokument.status = 'GALLER'` med `handling_id = <vald>`, markerar tidigare `GALLER` som `ERSATT` och väntande `UTKAST` som `BORTTAGET`.
  - Avvisar gallrade/makulerade handlingar, handlingar utan fil, samt handlingar med sekretessmarkering (`sekretess_lagrum`, förutom valbara dokument) så att sekretessbelagda handlingar aldrig råkar publiceras på `/styrdokument`.
  - Kräver bekräftelse `bekraftar=1` om originalfilen inte är en digitalt signerad PDF (och `val` när dokumentet har flera beslutsval).
  - Loggas i `audit_logg` utan personuppgifter och synkar filservermappen (`kopiera_tyst`).
- **SK2 — AI-sök efter passande befintliga handlingar (`POST /api/styrdokument/{nyckel}/sok-handlingar`):**
  - Samlar tillåtna kandidathandlingar (ej gallrade/makulerade, ej sekretessmarkerade; prioriterar `1.1`/`1.2` och ordträffar i titel/filnamn/extraherad text).
  - Frågar lokala språkmodellen (`styrdokument.SOK_LLM`, standard `ihp._llm` med `tanke_tak=1024`) om de bästa träffarna och kort svensk motivering per handling. Validerar att varje returnerat `handling_id` hör till tillåtna kandidater.
  - Faller tillbaka på deterministisk nyckelordsmatchning om AI-stödet inte svarar.
  - Returnerar HTML-fragment med direktknapp för att koppla vald handling som gällande.
- **SK3 — Framtida delegationsbeslut (`styrdokument.lage`):**
  - När `delegation.vantande(conn)` finns (underskrivet beslut med `galler_fran > idag`) och inget äldre beslut gäller än returnerar `lage(conn, "delegation")` `kod = "GALLER"`, `text = f"Gäller från {galler_fran}"` och `vantar_datum = galler_fran`, så att *Styrdokument*, *Idag* och räkneverken inte visar det som *Saknas*.
  - När ett äldre beslut gäller i dag *och* ett nytt väntar visas även `nytt_galler_fran`. Behörighetskontrollen (`delegation.galler` / `kan_besluta`) förblir oförändrad tills startdagen infaller.

## Status

| Del | Status |
|---|---|
| Plan och röda tester (`tests/test_styrdokument_koppla.py`) | Klar |
| `styrdokument.py` (`koppla_befintlig_handling`, `kandidat_handlingar`, `sok_passande_handlingar`, `lage` för `VANTAR`) | Klar |
| Rutter i `styrdokument_rutter.py`, `KLART_API`, mallar (`styrdokument_sida.html`, `styrdokument.html`), `ui.py` | Klar |
| Referensdokumentation (`http-api.md`) + full testsvit (`1877 passed`) + deploy + tagg `v2026.12.16.9` | Klar |
