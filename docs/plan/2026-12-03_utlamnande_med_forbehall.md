# Utlämnande med förbehåll (10 kap. 14 § OSL) — 2026-12-03

Beslut av användaren 2026-12-03: skolan ska kunna besluta om utlämnande med förbehåll enligt 10 kap. 14 § OSL utan att
störa eller skräpa ned beslutsvyn för de 99 % av ärendena där förbehåll inte används. Hårda lag- och säkerhetsspärrar ska
hindra felanvändning eller risk för enskilda, med en valfri AI-kontroll av förbehållstexten.

Mall: `src/diarium/content/mallar/beslut_utlamnande_forbehall.md` (redan införd i `4b58796`).
Ingen databasmigrering behövs: förbehållet lagras som tillägg i `beslut.omfattning` JSON (`forbehall`, `forbehall_bekraftad`,
`sekretess_utlamnas: true`) på befintlig beslutstyp `UTLAMNANDE` eller `DELVIS_AVSLAG`.

## Regler (F1–F8)

- **F1 Delegation krävs.** Bara användare med `kan_besluta` får besluta om eller AI-kontrollera förbehåll (`403` annars).
- **F2 Aldrig vid helt avslag.** Förbehåll på `typ == "AVSLAG"` nekas (`400`, `X-Fel-Falt: forbehall`).
- **F3 Namngiven mottagare krävs.** En anonym eller icke namngiven sökande kan inte bindas av ett förbehåll (`400`,
  `X-Fel-Falt: forbehall`). På `/beslut/{id}` visas en tydlig varning och rutan är spärrad när namn saknas.
- **F4 Lagstöd, tre kontrollrutor och inga elevnamn.** Förbehåll kräver:
  - giltigt lagrum i `katalog.LAGRUM` (`400`, `X-Fel-Falt: forbehall_lagrum`),
  - konkret förbehållstext (10–2 000 tecken, `400`, `X-Fel-Falt: forbehall`),
  - skolans överväganden (`motivering`, `400`, `X-Fel-Falt: motivering`),
  - tre uttryckliga bekräftelser (`forbehall_inte_maska`, `forbehall_undanrojer`, `forbehall_legitimation`),
  - inget fullständigt elevnamn i förbehållstexten (`elevnamn_i_text(..., bara_hela=True)` → `400`), eftersom `beslut.pdf` är
    en allmän handling.
- **F5 Beslutsmall och maskning i kombination.** När förbehåll anges används alltid `beslut_utlamnande_forbehall.md` (med
  10 kap. 14 §, 13 kap. 5 §, 14 kap. 2 § OSL, 20 kap. 3 § BrB och besvärshänvisning till kammarrätten). Kombineras förbehåll
  med maskning (`DELVIS_AVSLAG`) skrivs även raden `Lämnas inte ut (maskerat): ...` under `## Beslut`.
- **F6 Säker leverans och påminnelse i svaret.** `sekretess_utlamnas` tvingas till `True` och `leverans.kanslig_utlamning`
  flaggar alltid förbehåll → e-post, vanligt brev och `/hamta`-länkar spärras hårt; endast `REKOMMENDERAT`, `HAMTAS`
  (legitimationskontroll) eller `PA_STALLET` (legitimationskontroll) tillåts. Svarsutkastet (`utlamning.svar_utkast`)
  påminner om förbehållet och tystnadsplikten (20 kap. 3 § BrB).
- **F7 Portalisolering.** `bladdra.publika_maskade` hoppar över beslut som har `sekretess_utlamnas` eller `forbehall`.
- **F8 Överklagande och omprövning.** Ett beslut med förbehåll kan alltid överklagas till kammarrätten enligt 6 kap. 7 § OSL,
  även när `typ == "UTLAMNANDE"` utan maskning (`overklagande.beslut_att_overklaga`), och räknas inte som ett helt
  utlämnande (`overklagande.ar_helt_utlamnande` → `False`). Vid omprövning får skolan aldrig lägga till ett nytt förbehåll
  (`400`), bara ta bort ett befintligt (vilket räknas som att lämna ut mer). Omaskade original i förbehållsbeslut följer
  aldrig med i `paket_till_kammarratten.pdf` (`overklagande.urval_handlingar`).

## Vägar, UI och loggning

- Befintlig väg utökad: `POST /api/begaran/{id}/beslut` (formulärfält `med_forbehall`, `forbehall`, `forbehall_lagrum`,
  `forbehall_inte_maska`, `forbehall_undanrojer`, `forbehall_legitimation`).
- Ny väg: `POST /api/begaran/{id}/forbehall-kontroll` (`ADMIN`/`BESLUTSFATTARE` med `kan_besluta`). Deterministiska
  kontroller + valfri rådgivande LLM-granskning via `formulera.forbehall_kontroll`. Sparar inget i databasen.
  Registrerad i `guide.KLART_API` (med `kvitto(None)`) och `docs/reference/http-api.md`.
- UI på `/beslut/{id}`: dold helt för handläggare utan delegation och på offentliga ärenden utan sekretessmarkering.
  För beslutsfattare på sekretessprövade ärenden: en hopfälld `<details class="forbehall-val">` (`Lämna ut med förbehåll
  (10 kap. 14 § OSL – ovanligt)`) med varningstext, anonym-spärr, 3 klickbara startfraser (inga namn), AI-kontrollknapp
  kopplad till Fråga AI samt 3 kontrollrutor.
- Bricka `Med förbehåll` vid beslutet på `/begaran/{id}` och `/arenden/{id}`.
- Auditlogg (`DECIDE`, `beslut`): `{"typ": ..., "forbehall": true, "lagrum": [...]}` — inga personnamn.

## Tester (röda först)

`tests/test_forbehall.py`: fullt HTTP-flöde (T1) för både `UTLAMNANDE` + förbehåll och `DELVIS_AVSLAG` + maskning +
förbehåll, alla negativa spärrar F1–F4 (T3), säker leverans & länkspärr (F6), portalspärr `/oppet` (F7), överklagbarhet
och omprövning (F8), AI-kontrollvägen (behörighet, deterministiska varningar, mockad LLM), UI-synlighet & brickor (T4).

## Läget

| Steg | Status |
|---|---|
| Plan & Hindsight-initiativ | klar (`kp-1eed69e965d4483da2f28de12caeef23`) |
| Röda tester (`tests/test_forbehall.py`) | klar: 8 tester, alla röda före ändringen |
| Backend, spärrar F1–F8 och AI-kontroll | klar (`service.py`, `api.py`, `formulera.py`, `leverans.py`, `bladdra.py`, `overklagande.py`, `utlamning.py`, `guide.py`, `http-api.md`) |
| UI, CSS, JS och brickor | klar (`beslutsvy.py`, `ui.py`, `beslut.html`, `begaran.html`, `arende.html`, `app.js`, `app.css`) |
| Visuell Firefox-kontroll & full testsvit | klar: 5/5 Firefox-vyer kontrollerade (hopfälld 25 px, anonym-spärr, startfras + auto-byte från EPOST till HAMTAS, live AI-kontroll via Fråga AI, beslut + brickan Med förbehåll), 2 317 gröna tester |
| Commit, push, deploy och live-kontroll | klar: `5fe0a16` pushad och deployad på demo, fyra tjänster aktiva, `/halsa` ok. Live på `alien.1-up.se`: dold på offentliga `/beslut/1` och `/beslut/4`, hopfälld för Bo på `/beslut/5`, dold för Rita (`ADMIN`), `forbehall-kontroll` 200 för Bo (live LLM) och 403 för Rita. |
| Fel i `TILL_MOTTAGAREN` (2026-12-07) | Klar: "begäran är inte från vårdnadshavaren" i AI:ns motivering räknades som utlämnande till vårdnadshavaren och stoppade e-post. Nu räknas inte den snäva formen "inte (är/kommer) från … vårdnadshavare" / "ingen vårdnadshavare" (`leverans.till_mottagaren`). "Gäller inte mot vårdnadshavaren" räknas som förut. Tester i `tests/test_namn_lag.py` (L2) |
