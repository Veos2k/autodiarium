# Konsekvensbedömningar för skolans alla behandlingar (DPIA-screening)

Status: byggt 2026-12-09 (hela testsviten grön, 1688). Demo: behandlingarna läggs in via sidan.

## Bakgrund
Skolans konsekvensbedömning (GDPR art. 35) täckte bara diariet och AI-stödet. Användaren beskrev skolans övriga
behandlingar 2026-12-09:

- Skolsköterska, psykolog och läkare är upphandlade. Inga journaler finns i skolans lokaler eller system.
- Kurator och specialpedagoger sparar uppgifter om elever i Nextcloud och skriver i Euro-Office (lokalt).
- InfoMentor (skoladministration) och Google Workspace med AI-tjänster (Gemini, NotebookLM) för lärare och elever.
- Exam.net för prov, utan AI-övervakning. Ingen kamerabevakning.
- Den lokala språkmodellen används bara av diariet.

## Beslut
Beslut av användaren 2026-12-09:
1. Diariet får de bedömningar som skolan saknar: en lista över skolans behandlingar, med en bedömning av om var och en
   kräver en konsekvensbedömning.
2. Vanliga behandlingar i en skola finns som förslag. Skolan kan lägga till egna.
3. AI-stödet (den lokala språkmodellen) skriver ett utkast till konsekvensbedömning. Styrelsen granskar och skriver under.
4. Gränssnittet ska vara slimmat.

Förslag, inte beslutat (senior 2026-12-09, dataskyddsombudet bekräftar):
- Bedömningen följer IMY:s förteckning enligt art. 35.4: minst två av nio kriterier betyder som huvudregel att en
  konsekvensbedömning krävs. Sidan varnar när två eller fler kriterier är ikryssade och svaret är "krävs inte", men
  stoppar inte (IMY: "som huvudregel").
- Upphandlad medicinsk och psykologisk elevhälsa: krävs inte för skolan om avtalet säger att företaget är vårdgivare och
  personuppgiftsansvarigt för journalerna. Står skolan som vårdgivare krävs den.
- Konsekvensbedömningarna visas på den öppna sidan när de gäller, som den för diariet.

## Utformning
- Tabell `behandling` (db.SCHEMA): namn, system, beskrivning, kriterier (JSON, 1–9), dpia (1 krävs, 0 krävs inte),
  motivering, AI-utkastet och dess läge, borttagen_at. Raderas aldrig, tas bort med borttagen_at.
- Sidan `/installningar/konsekvensbedomningar` (bara ADMIN): listan, förslagen, formuläret för en ny behandling.
  Diariet självt står först och har den befintliga konsekvensbedömningen `konsekvensbedomning`.
- Varje behandling som kräver en konsekvensbedömning blir styrdokumentet `dpia_<id>` med samma flöde som de andra:
  utkast, PDF, underskrift, registrering, översyn i Kalendariet (texten följer art. 35.11).
- Styrdokumentet `behov_konsekvensbedomning`: bedömningen av alla behandlingar, som styrelsen skriver under.
- AI-utkastet: knappen på dokumentets sida startar ett jobb i bakgrunden (ett i taget). Texten blir förslaget i
  textrutan. Det som AI-stödet inte vet skriver det som `{{komplettera}}`, så att dokumentet inte kan skrivas ut förrän
  en människa har fyllt i det. Läget visas i Fråga AI (`dpia:<id>`).

## Läge
| Del | Ändring | Test |
|---|---|---|
| Tabell och sidan | `dpia.py`, `db.py`, `konsekvensbedomningar.html` | `tests/test_konsekvensbedomningar.py` |
| Styrdokument | `styrdokument.py`: `dpia_<id>` och `behov_konsekvensbedomning` | samma |
| AI-utkast | `dpia.starta_ai`, `ai_narvaro.jobb_dpia` | samma |

## Kvar
- Dataskyddsombudet bekräftar bedömningarna och förslagen ovan.
