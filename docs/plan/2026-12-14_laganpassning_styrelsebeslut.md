# Plan: Laganpassning avgifter (2026:1760), styrelseanmälan, extern delegation & kommunala gallringsfrister

**Datum:** 2026-12-14  
**Beslut:** Godkänt av användaren 2026-12-14 (generell funktionalitet för alla fristående skolor, utan skolspecifika namn i kodbasen).

## Bakgrund
Vid genomgång mot förordning (2026:1760) om avgifter hos enskilda huvudmän inom skolväsendet, 29 kap. 16 f § skollagen, SKR:s Gallringsråd nr 2 och styrelsers beslutsordning för offentlighetsprincipen identifierades sju konkreta förbättringar i Autodiarium:

| ID | Område | Åtgärd |
|---|---|---|
| **K1** | Avgift vid elektroniskt utlämnande (2 § förordning 2026:1760 & Fm 2026:2) | Vid `onskad_form == "EPOST"` räknas avgift bara på sidor från skannade pappershandlingar (`kanal IN ('SKANNER', 'BREV')`), inte på redan elektroniska filer (som maskeras digitalt och lämnas ut för `0 kr`). Papperskopior (`PAPPER`, `REKOMMENDERAT`, `HAMTAS`) räknar alla sidor; `PA_STALLET` är alltid `0 kr`. |
| **K2** | Anonymiserad förteckning över anmälda delegationsbeslut till styrelsen | Ny sida `GET /huvudman/delegationsbeslut` (med valfritt `?fran=&till=` och utskriftsknapp via `app.js`, i `HUVUDMAN_VAGAR`). Visar nyckeltal (*Offentlighetsprincipen – läget*) samt en anonymiserad tabell över anmälningspliktiga beslut (`DELVIS_AVSLAG`, `AVSLAG`, `UTLAMNANDE` med förbehåll, `AVGIFT` samt överklaganden) med datum, ärendenummer, ärendetyp, beslut/kort innehåll, lagrum och delegat — **aldrig sökandens namn, kontaktuppgifter eller sekretessbelagda uppgifter**. Länkas från `/huvudman`, `/huvudman/statistik` och `/statistik`. |
| **K3** | Särskilt skriftligt beslut om avgift + överklagande till Skatteverket (4 § förordning 2026:1760) | Ny funktion `service.avgiftsbeslut_skapa()` + route `POST /api/begaran/{id}/avgiftsbeslut` (kräver `kan_besluta`, använder befintliga `content/mallar/beslut_avgift.md`, skapar `beslut` med `typ='AVGIFT'` och registrerar PDF som upprättad handling i ärendet). Visas på `/begaran/{id}` när begäran har avgift > 0. `overklagande.py` tillåter överklagande av `AVGIFT`-beslut och sätter då instans till **Skatteverket** i stället för kammarrätten. |
| **K4** | Valfritt betalsätt utöver Swish | Ny inställning `betalsatt_avgift` (fritext, t.ex. faktura/bankgiro/kontant på plats) under `/installningar#avgifter` och `POST /api/installningar/uppgifter`. Används av `service.avgift_rad()` när satt (annars oförändrat Swish-beteende). |
| **K5** | Registrera externt underskrivet delegationsbeslut | Ny funktion `delegation.registrera_fardigt()` + route `POST /api/delegation/fardigt` (kräver `SYSADMIN`/`ADMIN`, stödjer PDF/JPG/PNG/DOCX/ODT) + hopfällbart formulär *"Har styrelsen redan ett underskrivet delegationsbeslut?"* i `/installningar#vem-far-besluta` så styrelsen inte behöver skriva under en andra gång när en delegationsordning redan är beslutad. |
| **K6** | Extra styrdokument-platser för offentlighetspolicy & personalriktlinje | Lägg till `policy_offentlighet` (*Policy för allmänna handlingar, offentlighet och meddelarskydd*) och `riktlinje_personal` (*Riktlinje för personalen om allmänna handlingar*) i `styrdokument.DOKUMENT` med generiska mallar under `content/dokument/`. `REKTORNS` förblir `{"plan_krankande"}` (bevarar S1). |
| **K7** | Kommunala gallringsfrister `< 7 år` i `service.py` + generell SKR-anpassning i `ihp_handlingstyper.json` | Lägg till `ihp.har_kommun_stod(conn, process_kod, typ)` som returnerar `True` endast när gällande IHP anger en frist `< 7 år` med hänvisning till kommunens gallringsbeslut i `stod` (29 kap. 16 f § skollagen). Låt `service.berakna_bevaras_till()` och `service._yngre_an_sju_ar()` respektera detta (utan kommunalt stöd ligger 7-årsspärren helt kvar). Uppdatera generella `Bevaras`-rader i `content/ihp_handlingstyper.json` (`1.1 Föredragningslistor och kallelser` samt `1.2 Personuppgiftsincidenter – mindre och interna loggar`). |

## Status

| Del | Status | Kommentar |
|---|---|---|
| Plan & misslyckade tester | Klart | `tests/test_laganpassning_2026_12_14.py` |
| K1, K3, K4 (avgifter, betalsätt, avgiftsbeslut + Skatteverket) | Klart | `service.py`, `utlamning.py`, `overklagande.py`, `api.py`, `ui.py`, mallar |
| K2, K5, K6, K7 (delegationsförteckning, extern delegation, styrdokument, IHP/gallring) | Klart | `delegation.py`, `delegation_rutter.py`, `eht.py`, `auth.py`, `styrdokument.py`, `ihp.py`, `guide.py`, referensdokumentation |
| Full testsvit, deploy, verifiering & tagg `v2026.12.14.3` | Klart | 1794/1794 tester gröna, driftsatt och verifierad på demo, taggad `v2026.12.14.3` |
