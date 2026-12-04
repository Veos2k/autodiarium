# Klagomål i Personalingången — 2026-12-04

Beslut av användaren 2026-12-04: klagomål ska kunna lämnas i **Personalingången** (`/lamna-in`, bakom Porten). Då vet mottagaren (rektorn eller huvudmannen) alltid **vem** som klagar eftersom personalen är inloggad med sin jobbadress, och den som klagar tänker till en extra gång. Det blir en ren klagomålsingång enbart för skolans personal. Det publika formuläret `/klagomal/lamna` (för vårdnadshavare och allmänhet enligt 4 kap. 8 § skollagen) lämnas oförändrat.

## Juridisk grund

- **4 kap. 7–8 §§ skollagen (`skollag.txt`):** Huvudmannen ska ta emot, bekräfta, skyndsamt utreda och åtgärda klagomål mot utbildningen (med delegation till rektor för `KLAGOMAL_SKOLA` och direkt till styrelsen för `KLAGOMAL`, se `docs/plan/2026-11-16_styrelsens_sidor.md` K8–K12).
- **2 kap. 10–11 §§ TF:** Personal i tjänst som lämnar en skriftlig anmälan/klagomål via Personalingången skapar en upprättad handling (`riktning = 'UPPRATTAD'`, `kanal = 'PERSONALPORTAL'`, `upprattad_av = "<Namn> (<epost>)"`, ingen extern avsändare), precis som övriga anmälningar i Personalingången (beslut 2026-11-23).
- **23 kap. 1–2 §§ OSL (`osl.txt`) & H1–H4:** Rubrik, `handling.beskrivning`, `klagomal.vad` (som huvudmannen läser) och `audit_logg` innehåller aldrig rå fritext eller personnamn (R2, R10, H1). Handlingen landar ogranskad hos registratorn med sekretessförslag (`OSL 23:1` för förskola, annars `OSL 23:2 st.3`).

## Regler (KP1–KP4)

- **KP1 Nytt kort *Klagomål* i Personalingången (`/lamna-in?val=klagomal`), enbart bakom Porten (`lamna_in.html`, `inlamning_rutter.py`).**
  - Under *Registrera uppgifter* (`#li-lamna`) visas kortet **Klagomål** (`#li-val-klagomal`, `href="/lamna-in?val=klagomal"`).
  - Utan Porten-session visar `GET /lamna-in?val=klagomal` Porten-inloggningen med `val=klagomal` så att personalen landar rätt efter länken i mejlet.
  - `POST /lamna-in/klagomal` utan Porten-session svarar alltid `403` och skapar inget ärende.
  - Kräver att `lamna_in` är påslagen (annars `404`).

- **KP2 Identifierad personal (ingen anonymitet) + mottagare + valfria bilagor (`lamna_in_klagomal.html`, `klagomal_rutter.py`).**
  - Överst syns en tydlig notis: *"Du lämnar klagomålet som **\<Namn\>** (\<epost\>). Mottagaren ser vem som har lämnat klagomålet."*
  - Inga fält för namn eller kontakt och inget anonymt val — avsändaren tas alltid ur Porten-sessionen (`s["epost"]` + `eht.anmal_namn(conn, s["epost"])`).
  - Fält: `mottagare` (`SKOLA` eller `HUVUDMAN`, obligatoriskt), `enhet` (frivilligt ur `_tillatna_enheter`), `omrade` (obligatoriskt ur `service.OMRADEN`), `text` (obligatoriskt, 10–4000 tecken), `filer` (frivilligt, högst 5 filer, högst `MAX_FIL` per fil).
  - Valideringsfel: `400` med svensk text och `X-Fel-Falt`. Högst 5 klagomål/timme per verifierad e-postadress (`429`).

- **KP3 Rätt ärende, PDF-handling, huvudmannavy, notis och kvitto (`klagomal.py`, `klagomal_rutter.py`, `service.py`).**
  - `mottagare == "SKOLA"` → `KLAGOMAL_SKOLA` (rektorn blir ansvarig med uppgifterna *Bekräfta* och *Utreda och svara*, K9).
  - `mottagare == "HUVUDMAN"` → `KLAGOMAL` (styrelsens process startar, `klagomal.kanal = "Personalingång"`, `klagomal.vad = OMRADEN[omrade]` utan rå fritext, `klagomal.kontakt = f"{namn} <{epost}>"` synlig hos skolan/registratorn/rektorn, bakgrundstvätt via `klagomal_tvatta`).
  - PDF-handlingen innehåller tydligt *Anmälare (personal): `<Namn>` (`<epost>`)*, mottagare, område, eventuell enhet och beskrivningen ordagrant. Sparas som `UPPRATTAD` med `kanal = 'PERSONALPORTAL'`, `upprattad_av = f"{namn} ({epost})"`, `granskad_av = NULL`, `process_kod = '1.4'`. Eventuella bilagor kopplas till samma ärende med neutral beskrivning (`"Fil bifogad till klagomål"`).
  - Neutral rubrik (`Klagomål – <område>[ – <enhet>]`), noll PII i rubrik/beskrivning/audit-logg.
  - Notis `klagomal_personal` till aktiva `ADMIN` (med svensk text i `service.NOTIS_TEXT`). Kvittosida med ärendenummer (`#klagomal-nr`) + best-effort kvittomejl till `s["epost"]`.

- **KP4 Dokumentation och konventioner.**
  - `KLART_API` i `src/diarium/guide.py` för `POST /lamna-in/klagomal$`.
  - `docs/reference/http-api.md` uppdaterad med `GET /lamna-in?val=klagomal` och `POST /lamna-in/klagomal`.
  - Uppdatera befintliga kortlistetester (`tests/test_personalingang_registrera.py`, `tests/test_en_sida.py`) med medveten kommentar.

## Läget

| Steg | Status |
|---|---|
| Plan och Hindsight-initiativ | klar |
| Tester (`tests/test_klagomal_personalingang.py`) | klar (2 tester + uppdaterade kortlistetester) |
| Implementation (mall, rutter, kanal, notis, guide, docs) | klar (`lamna_in.html`, `lamna_in_klagomal.html`, `inlamning_rutter.py`, `klagomal.py`, `klagomal_rutter.py`, `service.py`, `guide.py`, `http-api.md`) |
| Full testsvit (`pytest`) | klar (`2 362 passed`, `0 failed`) |
| Commit, push, deploy och live-kontroll | klar vid release `v2026.12.04` |
