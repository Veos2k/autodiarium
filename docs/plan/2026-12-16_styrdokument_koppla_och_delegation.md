# Plan: Koppla befintlig handling till styrdokument, AI-sök och framtida delegationsdatum

**Datum:** 2026-12-16 (beslut av användaren 2026-12-16)

## Bakgrund
1. När skolan redan har laddat upp beslutade styrdokument (policyer, rutiner m.m.) som vanliga handlingar i diariet under process `1.1`/`1.2` visade *Styrdokument* fortfarande **Saknas**, eftersom översikten bara läser tabellen `styrdokument` (`status = 'GALLER'`) och det saknades ett sätt att koppla en redan registrerad handling utan att ladda upp filen en gång till (dubblett).
2. Ett underskrivet delegationsbeslut med framtida `galler_fran`-datum (status `VANTAR`, t.ex. `2027-01-01`) visades som **Saknas** på *Styrdokument*, eftersom `styrdokument.lage()` bara kontrollerade `delegation.galler()` och `delegation.utkast()`, inte `delegation.vantande()`.

## Regler
- **SK1 — Koppla befintlig handling som gällande styrdokument (`POST /api/styrdokument/{nyckel}/koppla-handling`):**
  - Tillåts för `ADMIN` (och `BESLUTSFATTARE` enbart för `plan_krankande`; nekas med 403 för `HUVUDMAN`, `REVISOR`, `EHT` och 401 för oinloggad).
  - Skapar **ingen** ny handling (inga dubbletter). Sätter `styrdokument.status = 'GALLER'` med `handling_id = <vald>`, markerar tidigare `GALLER` som `ERSATT` och väntande `UTKAST` som `BORTTAGET`.
  - Avvisar gallrade/makulerade handlingar, handlingar utan fil, handlingar med sekretessmarkering (både `sekretess_lagrum` och `sekretess_falt`, förutom valbara dokument), elevhandlingar (process `3.x`, även för `plan_krankande`), icke-allmänna handlingar (`allman_status` inte `ALLMAN`) och ogranskade handlingar (`granskad_av` saknas). Samma gemensamma kontroll (`styrdokument._handling_ogiltig_orsak`) används av kandidatlistan, kopplingen, AI-sökets kandidater, beslutskandidater/-val, egen IHP och den öppna listan så att sekretessbelagda eller elevrelaterade handlingar aldrig råkar publiceras på `/styrdokument`. Kopplingen uppgraderar aldrig `allman_status` eller `granskad_av` i efterhand.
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
- **SK4 — Fastställande via signerat protokoll eller ärende (`beslut_ref`, `beslut_paragraf`):**
  - Styrelsen skriver i praktiken sällan under varje policy separat utan antar flera styrdokument samtidigt i ett signerat styrelseprotokoll.
  - `styrdokument` får kolumnerna `beslut_handling_id`, `beslut_arende_id` och `beslut_paragraf`.
  - På `/installningar/styrdokument/{nyckel}` (i *Koppla befintlig handling*, *AI-sök* och *Har ni redan ett underskrivet dokument?*) kan man i stället för att kryssa i *"Dokumentet är underskrivet"* välja ett signerat protokoll/beslut (`beslut_ref = h:<id>` eller `a:<id>`) + valfri paragraf (`§ 7`).
  - Valet uppfyller underskriftskravet utan separat kryssruta, sätter `signering = 'PROTOKOLL'`, länkas automatiskt i `styrelse_protokoll_beslut` om handlingen är ett registrerat styrelseprotokoll, visas klickbart under *Läget* och *Styrdokument*-översikten, och senast använda protokoll förväljs på nästa styrdokument.
  - Elevärenden och sekretessmarkerade handlingar nekas som `beslut_ref` (400).
- **SK5 — Dag 1-checklistan på Idag (`ui._dag1_checklista`):**
  - Steg 3 (*Användare och beslutsrätt*) räknar även ett underskrivet delegationsbeslut med framtida `galler_fran`-datum (`delegation.vantande(conn)`) som klart.
  - Steg 2 (*E-post och Personalingång*) räknar e-post som klar när antingen SMTP (`epost.installd()`) eller IMAP (`epost.imap_konto()`) är inställt (inlämningsmappar krävs inte).
  - Ofullständiga steg visar tydligt *exakt vad som saknas* (t.ex. *"Saknas: skolans e-postdomän för Personalingången."*).
- **SK6 — Egen redan fastställd IHP (`POST /api/ihp/aktivera-egen`):**
  - När *Vi har en egen plan och behåller den* (`egen_plan = 1`) är vald på `/installningar/ihp` ska skolan INTE tvingas genom AI-granskning och ny styrelseunderskrift.
  - Att spara utkast med `egen_plan = 1` startar inte automatiskt ett `GRANSKA`-jobb (frivillig AI-granskning ligger i stället ihopfälld som val).
  - Under *Nästa steg* kan registratorn direkt koppla den uppladdade IHP-handlingen + signerat styrelseprotokoll/ärende (`beslut_ref` + valfri `beslut_paragraf`, eller `bekraftar=1`) och klicka **Aktivera planen nu**, vilket aktiverar bevarandetiderna (`ihp.aktivera`), markerar `styrdokument.nyckel = 'ihp'` som `GALLER` (med protokollänk) och bockar av Dag 1 steg 4 direkt.

## Status

| Del | Status |
|---|---|
| Plan och röda tester (`tests/test_styrdokument_koppla.py`) | Klar |
| `styrdokument.py` (`koppla_befintlig_handling`, `kandidat_handlingar`, `sok_passande_handlingar`, `lage` för `VANTAR`) | Klar |
| Rutter i `styrdokument_rutter.py`, `KLART_API`, mallar (`styrdokument_sida.html`, `styrdokument.html`), `ui.py` | Klar |
| Referensdokumentation (`http-api.md`) + full testsvit (`1877 passed`) + deploy + tagg `v2026.12.16.9` | Klar |
| SK4: Fastställande via protokoll/ärende (`beslut_ref`, `beslut_paragraf`, `1878 passed`) + `v2026.12.16.10` | Klar |
| SK5 + SK6: Dag 1 (framtida delegation + tydliga saknas-texter) och direktaktivering av egen IHP (`1879 passed`) + `v2026.12.16.12` | Klar |
