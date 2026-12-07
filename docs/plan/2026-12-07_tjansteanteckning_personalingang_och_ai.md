# Tjänsteanteckning i Personalingången och AI-styrt tvåstegsformulär (2026-12-07)

Beslut av användaren 2026-12-07:
1. Lägg till **Tjänsteanteckning** direkt i Personalingången (`/lamna-in?val=anteckning`), så att lärare och annan personal efter t.ex. ett telefonsamtal med vårdnadshavare kan dokumentera sakliga uppgifter direkt i Autodiarium utan att lämna utkast i e-post eller Google Drive.
2. **Omdesigna formuläret för Tjänsteanteckning överallt** (`/skapa`, `/arenden/{id}`, `/eht/arenden/{id}`, `/eht/inbjuden/{id}` och `/lamna-in?val=anteckning`): visa enbart fältet **Anteckning** från start. När användaren skickar in anteckningen använder AI-stödet texten för att föreslå en saklig omformulering, fylla i övriga fält som framgår av texten, och tydligt visa alla obligatoriska fält som saknar underlag med en notis om att de behöver fyllas i.

## Regler (TA1–TA7)

| Nr | Regel |
|---|---|
| **TA1** | **Personalingång (`/lamna-in?val=anteckning`):** Sjunde kortet under *Registrera uppgifter* på `/lamna-in` (`#li-val-anteckning`, ikon `anteckning`, rubrik `Tjänsteanteckning`). Kräver verifierad session bakom Porten (`val=anteckning` följer med Porten-länken; 403/Porten utan session). Följer E3: AI-knappen ligger i `[data-anmal-granska-del]`, övrig fast text nämner inte AI. |
| **TA2** | **Gemensamt tvåstegsformulär på alla fyra platser (`_tjansteanteckning_form.html`):** Steg 1 visar enbart `Anteckning` (`textarea[name="text"]`) och knappen `Fortsätt — kontrollera och fyll i med AI` (`type="button"`, `data-ant-steg1-knapp`). Övriga fält (`typ`, `rubrik`, `datum`, `med_vem`, samt ev. `process_kod` på `/skapa` och `/arenden/{id}`, eller frivilligt `arende_id` i Personalingång när personalen har egna öppna ärenden) ligger dolda i `[data-ant-steg2]` tills Steg 1 körts. |
| **TA3** | **Lokal AI-analys (`formulera.anteckning_utkast`):** Deterministiska kontroller (datumtolkning inkl. "i dag"/"igår"/ISO/svenska datum, typ-nyckelord, hälsouppgiftsvarning, personnummer-/namnskydd för rubriken) + lokalt LLM-anrop. Returnerar `text` (saklig omformulering, tomt om redan bra), `typ` (`TELEFON`\|`MOTE`\|`BESOK`\|`ANNAT`\|`""`), `rubrik` (neutral ≤ 80 tecken utan namn/personnummer eller `""`), `datum` (`YYYY-MM-DD` ≤ idag eller `""`), `med_vem`, `process_kod`, `saknade` (lista av obligatoriska fält bland `typ`, `rubrik`, `datum` som saknade underlag), `kommentar`, `varningar`, `ai_svarade`, `ai_fel`. Sparar aldrig något i databasen. |
| **TA4** | **Steg 2 — AI-formulering, ifyllda fält och tydlig markering av saknade obligatoriska fält:** Visar (a) föreslagen ny formulering med knapp `Använd förslaget` (och `Återställ min text` efteråt), (b) ifyllda fält med diskret markering `Ifyllt av AI — kontrollera`, (c) samlad varningsruta överst + fältspecifik markering (`.ant-saknas`, `aria-invalid="true"`, text *"Saknas — behöver fyllas i."*) för varje obligatoriskt fält i `saknade` (`typ`, `rubrik`, `datum`), samt snabbknapp `I dag` vid `datum` och `Uppdatera med AI` vid ändring. Om AI inte svarar öppnas Steg 2 ändå med deterministiska värden och saknade fält tydligt markerade. |
| **TA5** | **API-rutter och bakåtkompatibilitet:** `POST /api/skapa/anteckning/forslag` (roller `ADMIN`, `BESLUTSFATTARE`, `EHT`, tillagd i `EHT_VAGAR`; 403 för `REVISOR`/`HUVUDMAN`/`SYSADMIN`; 400 med `X-Fel-Falt: text` vid < 5 tecken). `POST /lamna-in/anteckning/forslag` (bakom Porten; 403 utan session; 400 vid < 5 tecken; 429 efter 30/h). `POST /lamna-in/anteckning` (bakom Porten; stöder både steg 1 utan JS och steg 2 spara; 403 utan session; 400 med `X-Fel-Falt`; 429 efter 10/h). `POST /api/skapa/anteckning` och `POST /api/eht/arenden/{id}/anteckning` förblir 100 % bakåtkompatibla. |
| **TA6** | **Registrering från Personalingång (`anteckning_portal.py`):** Skapar `UPPRATTAD` PDF-handling med `kanal='PERSONALPORTAL'`, `upprattad_av=f"{namn} ({epost})"`, `allman_status='ALLMAN'`, `process_kod=NULL`, `granskad_av=NULL`, `ai_vantar=1` (K5: bakgrunds-AI klassar process, handlingstyp, taggar och ev. sekretess `OSL 21:1`/`OSL 23:2`), ger `ADMIN` notis (`anteckning_personal`), loggar utan personnamn/e-post i `audit_logg`, skickar kvittomejl (om `epost.installd()`), och visar kvittosida med diarienummer. Valfritt `arende_id` (endast egna pågående ärenden från `personal_uppgift.mina_uppgifter`) kopplar handlingen dit så att den syns som egen öppen handling på `/lamna-in/mina` (PU10). |
| **TA7** | **Lathund, handbok och referensdokumentation:** Uppdatera `lathund_lamna_in.md` (ring upp vårdnadshavare och dokumentera viktiga samtal som tjänsteanteckning direkt i Personalingång), `handbok/anstallda.md`, `porten.py` (`_SIDA_VAL["anteckning"]`), `guide.py` (`KLART_API`), `docs/reference/http-api.md`, `docs/reference/code-map.md` och `tests/conftest.py` (`_TAKT_DICTS`). |

## Status

| Del | Status |
|---|---|
| TA1–TA7 plan | Klar |
| Tester (`tests/test_tjansteanteckning.py`, `tests/test_personalingang_registrera.py`) | Klar |
| Implementation (`formulera.py`, `anteckning_portal.py`, `api.py`, `auth.py`, `inlamning_rutter.py`, `service.py`, `guide.py`, `porten.py`, `personal_uppgift.py`, templates, `app.js`, `app.css`) | Klar |
| Dokumentation, lathund & handbok | Klar |
| Full svit, visuell Playwright-kontroll, deploy & tagg | Klar |
