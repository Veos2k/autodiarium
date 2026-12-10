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


## Skola utan dataskyddsombud (beslut av användaren 2026-12-09)

Användaren bad om ett läge för en skola som inte har något dataskyddsombud. Skyldigheten att göra
konsekvensbedömningar gäller ändå (artikel 35 gäller den personuppgiftsansvarige). Det enda som faller bort är
dataskyddsombudets råd (artikel 35.2, "om ett sådant har utsetts").

Läget är ingen inställning (ändrat av användaren samma dag; en ja/nej-inställning byggdes först och togs bort).
Styrelsen beslutar det i styrdokumentet `beslut_dataskyddsombud` (mallen `dokument/beslut_dataskyddsombud`, bedömning
enligt artikel 37.1 a–c). Det skrivs under och registreras som de andra styrdokumenten och är öppet på `/styrdokument`.
Det krävs bara vid behov (`VID_BEHOV`).

- Beslutet har två val (användaren 2026-12-10): **Skolan behöver inget dataskyddsombud** (`INGET_DSO`) eller
  **Skolan har ett dataskyddsombud** (`DSO`). Mallen markerar valen med `<!-- val KOD: etikett -->` … `<!-- /val -->`
  (`styrdokument.valen`); sidan visar valet som två knappar (`#sd-val`, `?val=KOD`) och texten följer valet. Valet
  sparas i `styrdokument.val` och krävs, även för ett beslut som registreras färdigt (400, `X-Fel-Falt: val`). Ett nytt
  beslut med `DSO` ersätter ett beslut med `INGET_DSO` och stänger av läget: det är så beslutet upphävs. Ett beslut
  från före valet (`val` tomt) betyder `INGET_DSO`, det enda som mallen då kunde säga.
- Gäller ett beslut med `INGET_DSO` (`styrdokument.inget_dataskyddsombud`): `{{dataskyddsombud}}` blir "Inget. Styrelsen har bedömt att
  skolan inte behöver ett dataskyddsombud (artikel 37)." och `{{dso_yttrande}}` blir "Skolan har inget dataskyddsombud."
- Finns inget gällande beslut: skolan har ett dataskyddsombud, som förut.
- Svaren till de registrerade: `{{kontaktperson_dso}}` bär själva rollen ("vårt dataskyddsombud: …" eller
  "oss: <skolans e-post>"), så mallarna stämmer i båda fallen.
- Inställningar → Huvudman visar läget (`#dso-lage`) med länk till beslutet. Fråga AI visar det, men kan inte ändra det.
- Styrdokument vars text ger dataskyddsombudet en uppgift (incidentrutinen, policyn, delegationsordningen …) visar en
  varning tills texten är ändrad. Texten skrivs inte om automatiskt: styrelsen bestämmer vem som gör uppgiften.

| Del | Status |
|---|---|
| Beslutet som styrdokument, läget, dokument, svar, varning | Klart 2026-12-09 (`test_skolan_utan_dataskyddsombud`) |
| Två val i beslutet; ett nytt beslut med dataskyddsombud stänger av läget | Klart 2026-12-10 (`test_styrelsens_val_i_beslutet_om_dataskyddsombud_styr_laget`) |

Andra styrdokument med ett liknande val: inga i dag (genomgånget 2026-12-10). Beslutet om avgifter jämförs redan med
inställningarna (`avgifter_i_beslutet`). Markeringarna i mallen fungerar för fler dokument om det behövs.
