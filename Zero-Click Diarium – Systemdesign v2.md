# Zero-Click Diarium – Systemdesign v2

Sep 23, 2026 · @Someone

## Sammanfattning och ändringslogg

v2 behåller kärnidén – platt databas, zero-click-intag och människan som beslutar om utlämnande – men bygger på de regler som faktiskt gäller för en **fristående huvudman från 1 januari 2027**. All AI-åtkomst går via en MCP-server med en bindande manual.

**Grundantagande:** Huvudmannen är en enskild juridisk person med förskola och F–9 (Skolverket anger cirka 360 elever i grundskolan). Med högst 450 barn och elever totalt räknas den som *enskild mindre huvudman* (29 kap. 15 § skollagen). Då gäller lättnadsreglerna även efter 2028. Blir huvudmannen större styrs skillnaden av en enda inställning: `LAGE = MINDRE | FULL`.

| # | Ändring mot förslaget | Varför |
| --- | --- | --- |
| 1 | Rättslig grund bytt till 2 kap. 3 a § OSL och 29 kap. 15–16 f §§ skollagen | Förslaget byggde på regler för myndigheter. Arkivlagen gäller inte en mindre enskild huvudman, och förvaltningslagen gäller inte som helhet. |
| 2 | ”Diarieföring” blir *hålla ordnat* som lägsta nivå; registrering behålls som god praxis | 29 kap. 16 e § skollagen ersätter registreringskraven i 5 kap. 1–2 §§ OSL för mindre huvudmän. |
| 3 | AI:n ordnar och registrerar direkt; människan granskar i efterhand | Registrering är en faktisk åtgärd, inte ett beslut. Handlingar kommer in under lov när ingen administratör finns. Det som faktiskt skyddar – spärren vid utlämnande – finns kvar. |
| 4 | Diarieuppgifterna ska vara sekretessfria; enskilda fält kan markeras som sekretess | Diariet är självt en allmän handling. En ärendemening som ”kränkning av Elsa i 3B” röjer sekretess. |
| 5 | `sekretess_flagga` ersätts av sekretessmarkering med lagrum | En flagga säger inget om *vilken* regel som gäller. Markering (5 kap. 5 § OSL) är en varning, inte en prövning. |
| 6 | ”Maska alla personnamn” tas bort; maskning sker per uppgift med lagrum på varje ruta | Att maska för mycket bryter mot offentlighetsprincipen. Namn i grundskolan är oftast offentliga; i förskolan är nästan allt sekretess. |
| 7 | Begäran om allmän handling blir en ärendetyp med beslut, tidsmål och besvärshänvisning | Avslag kräver skriftligt beslut med skäl och besvärshänvisning. JO har kritiserat ett kommunalt bolag för att den saknades. |
| 8 | Efterforskningsförbud och meddelarskydd byggs in | Sökande får vara anonyma (16 c §). Anställda har meddelarskydd (13 kap. 2 § OSL). Loggar får inte användas för att spåra källor. |
| 9 | Upprättade (utgående) handlingar och ärendeavslut läggs till | Förslaget hanterade bara inkommande handlingar. |
| 10 | Bevarande och gallring styrs av en informationshanteringsplan; minst sju år | 29 kap. 16 f § skollagen. Ingenting raderas utan beslut. |
| 11 | Handlingar före 2027-01-01 hålls isär | Övergångsbestämmelsen undantar dem från offentlighetsprincipen. |
| 12 | En tredje begärantyp: registerutdrag enligt GDPR | En begäran enligt GDPR har andra regler än en begäran enligt TF, till exempel identitetskontroll och en månads svarstid. |
| 13 | MCP-server blir AI:ns enda väg in; manualen är en versionerad resurs | Servern upprätthåller reglerna. Manualen vägleder. Farliga verktyg finns inte alls. |
| 14 | Endast lokal LLM; `LLM_API_KEY` för moln tas bort | Sekretessuppgifter om barn ska inte lämna servern. Då slipper huvudmannen tredjelandsöverföring och biträdesavtal. |
| 15 | Rollerna följer en delegationsordning; ersättare krävs | Begäran ska hanteras även under lov och sjukdom. |
| 16 | Maskerade kopior rastreras och tvättas från metadata | Svarta rutor räcker inte. Text under rutor, dolda lager och metadata läcker annars. |
| 17 | Separata tabeller för begäran och filer slås ihop till en enklare modell | Färre tabeller och samma spårbarhet. |

## Rättslig ram

Från 1 januari 2027 har allmänheten rätt att ta del av allmänna handlingar hos enskilda huvudmän i skolväsendet (2 kap. 3 a § OSL, SFS 2026:714). Riksdagen beslutade 26 maj 2026. Reglerna gäller bara handlingar som kommit in eller upprättats från och med 1 januari 2027. De omfattar förskola, förskoleklass, grundskola och fritidshem.

### Tidslinje

| Datum | Vad händer | Betydelse för systemet |
| --- | --- | --- |
| 2026-08-02 | AI-förordningens transparensregler (art. 50) börjar gälla | AI-texter som går ut granskas av människa |
| 2027-01-01 | OSL/TF gäller hos huvudmannen. Under 2027–2028 gäller lättnadsreglerna för alla enskilda huvudmän | Systemet måste vara i drift |
| 2027-12-02 | Högriskregler för AI i bilaga III enligt omnibus-överenskommelsen (kontrollera att den är formellt antagen) | Diariet är inte högrisk; ingen åtgärd |
| 2029-01-01 | Arkivlagen gäller även enskilda huvudmän (2 a §, SFS 2026:715). Lättnadsreglerna gäller då bara mindre huvudmän | `LAGE=FULL` om huvudmannen har fler än 450 barn och elever |

### Krav som systemet ska uppfylla

| ID | Krav | Källa |
| --- | --- | --- |
| R1 | Allmänna handlingar hos huvudmannen omfattas av TF 2 kap., men inte handlingar från före 2027-01-01 | 2 kap. 3 a § OSL; överg.best. 2 |
| R2 | Allmänna handlingar ska hållas ordnade så att det utan svårighet går att se om de kommit in eller upprättats. Handlingar av uppenbart ringa betydelse behöver inte hållas ordnade. I `FULL` gäller registrering enligt 5 kap. 1–2 §§ OSL | 29 kap. 16 e § SL |
| R3 | En beskrivning ska finnas av organisationen, kontaktperson för allmänna handlingar, vanligen tillämpade sekretessregler och regelbundna uppgiftsutbyten | 29 kap. 16 e § SL |
| R4 | En begäran ska behandlas inom rimlig tid. I `FULL` från 2029 gäller *skyndsamt* | 29 kap. 16 a § SL; TF 2 kap. |
| R5 | Handlingen får läsas på stället utan avgift. Kopior lämnas mot fastställd avgift | 29 kap. 16 b § SL; 6 kap. 1 b § OSL |
| R6 | Huvudmannen får inte efterforska vem sökanden är eller varför, mer än vad sekretessprövningen kräver | 29 kap. 16 c § SL |
| R7 | Ingen skyldighet att göra sammanställningar ur databaser | 29 kap. 16 d § SL |
| R8 | Allmänna handlingar ska bevaras och vårdas i minst sju år. I `FULL` gäller arkivlagen, med kommunen som arkivmyndighet | 29 kap. 16 f § SL; arkivlagen 2 a och 8 §§ |
| R9 | Sekretess prövas vid varje begäran och per uppgift. Det som inte är sekretess lämnas ut | TF 2 kap.; 6 kap. OSL |
| R10 | Den som vägras ska få veta att huvudmannen kan pröva frågan. Avslag ges som skriftligt beslut med lagrum och besvärshänvisning. Överklagandet hanteras enligt 43–47 §§ FL | 6 kap. 3, 7, 8 och 11 §§ OSL |
| R11 | De sekretessregler som berör skolan, se tabellen nedan | 19, 21, 23, 25, 39 kap. OSL |
| R12 | Sekretessmarkering får göras på handlingen men ersätter inte prövningen | 5 kap. 5 § OSL |
| R13 | Anställda har meddelarfrihet. Efterforskning av källor och repressalier är förbjudna (gäller inte vd eller styrelse) | 13 kap. 2 § OSL |
| R14 | GDPR: rättslig grund, informationsplikt, registerförteckning, konsekvensbedömning, säkerhet, lagringsminimering och mänskligt beslut | GDPR art. 5, 6, 9, 13, 22, 30, 32, 35 |
| R15 | AI-kunnighet hos personalen. Mänsklig granskning av AI-text som går ut | AI-förordningen art. 4 och 50 |
| R16 | Elevhälsans journaler (skolsköterska, skoläkare, psykolog) förs enligt patientdatalagen i ett eget journalsystem. De hör inte hemma i diariet | Patientdatalagen |

### Sekretesskatalog (grund för AI:ns förslag)

| Lagrum | Skyddar | Skaderekvisit |
| --- | --- | --- |
| 23 kap. 1 § OSL | Förskola: enskildas personliga förhållanden | Omvänt (stark sekretess) |
| 23 kap. 2 § OSL | Skola och fritidshem: psykologisk, psykosocial och specialpedagogisk insats samt elevhälsan | Omvänt |
| 23 kap. 2 § OSL, övriga stycken | Andra personliga förhållanden i vissa fall, till exempel identitet och adress | Rakt |
| 25 kap. OSL | Elevhälsans medicinska insats (hälso- och sjukvård) | Omvänt |
| 21 kap. OSL | Hälsa och sexualliv; skyddade personuppgifter (adress m.m.) | Enligt respektive paragraf |
| 39 kap. OSL | Personalärenden, till exempel personalsocial verksamhet och hälsa | Enligt respektive paragraf |
| 19 kap. 1–1 a §§ OSL | Huvudmannens affärs- och driftförhållanden. **Undantag:** antagning och urval i avslutade ärenden, anställningsärenden, löner, antal barn och elever, gruppers sammansättning, betyg och resultat, lärartäthet, personalomsättning, uppgifter om enskilda barn och vårdnadshavare | Rakt |

Katalogen är en arbetsversion. Den ska granskas av jurist innan systemet tas i drift.

## Designprinciper

AI:n gör allt som förbereder. Människan fattar varje beslut som har rättslig verkan. Servern – inte manualen – upprätthåller gränsen.

1. **Inga mappar.** En relationsdatabas och en oföränderlig fillagring som adresseras med SHA-256. Hierarkin är Ärende → Handling → Fil.
2. **Zero-click.** Allt kommer in via en e-postadress, en skannermapp eller en uppladdning. Ingen personal fyller i metadata.
3. **MCP är AI:ns enda väg in.** AI:n har inga databasuppgifter och ingen filåtkomst. Verktyg som lämnar ut, raderar eller ändrar filer finns inte.
4. **Lagens golv som standard.** `LAGE=MINDRE` är standard. `FULL` slår på registrering, skyndsamhet och arkivlagen.
5. **Allt stannar lokalt.** LLM, OCR och sökindex körs på servern. Utgående trafik är spärrad utom för e-post, tid, uppdateringar och krypterad backup.
6. **Bara tillägg.** Filer och logg skrivs en gång. En rättelse blir en ny loggrad, aldrig en överskrivning.
7. **Osäkerhet leder till sekretessmarkering.** När AI:n är osäker markerar den och ber en människa titta. Det kostar inget, eftersom prövningen ändå sker vid utlämnande.
8. **Minsta möjliga gränssnitt.** Tre vyer och en inställningsdialog.

### Beslutsgräns

| Åtgärd | AI via MCP | Människa |
| --- | --- | --- |
| Ta emot, spara, hasha, extrahera text | Direkt (systemet) | – |
| Bedöma om det är en allmän handling, av ringa betydelse eller ej allmän | Direkt | Granskar i efterhand |
| Ordna och registrera, koppla till ärende, skapa ärende | Direkt | Granskar i efterhand |
| Sekretessmarkera (lagrum per handling och per fält) | Direkt | Granskar i efterhand |
| Avsluta ärende | Direkt | Kan återöppna |
| Rätta en granskad uppgift | Föreslår | Ändrar direkt eller godkänner förslaget (loggas med gammalt och nytt värde) |
| Söka fram handlingar vid begäran och föreslå sekretessprövning och maskning | Föreslår | Prövar och beslutar med signatur |
| Lämna ut, avslå, maska | Nej | Ja, signerat |
| Gallra | Föreslår | Beslutar med signatur |
| Beskrivning enligt 16 e § och informationshanteringsplan | Skriver utkast | Fastställer |
| Kontakt utåt (svar, frågor till sökande) | Skriver utkast | Skickar |

Registrering sker alltid direkt. Då hålls ordningen aktuell även under lov, och i `FULL` uppfylls kravet på registrering utan dröjsmål. Diariet lämnas ändå aldrig ut utan mänsklig prövning, så ett AI-fel i en beskrivning kan inte läcka. Vill ni ändå ha den gamla spärren sätter ni `KRAV_GODKANNANDE_REGISTRERING=true`.

## Arkitektur och drift

En Linux-server kör allt. Tre processer har egna tjänsteanvändare: kärntjänsten (API + MCP), intagsprocessen och AI-agenten. Bara kärntjänsten når databasen och fillagringen.

```mermaid
flowchart LR
    M[IMAP-brevlåda<br/>arkiv@] --> I[Intag<br/>parse, hash, OCR]
    S[Skannermapp] --> I
    I --> K[Kärntjänst<br/>FastAPI: /api + /mcp]
    K --> DB[(PostgreSQL)]
    K --> F[(Fillagring<br/>oföränderlig)]
    A[AI-agent<br/>MCP-klient] -->|MCP-token| K
    A --> L[Lokal LLM<br/>llama.cpp / vLLM]
    U[Webbläsare<br/>passkey] -->|TLS, LAN/VPN| K
    K --> B[Krypterad backup]
```

Agenten pratar bara med `/mcp` och med LLM:en. Den har inga andra behörigheter.

| Komponent | Val | Krav |
| --- | --- | --- |
| OS | Debian 13 eller Ubuntu 24.04 LTS | Automatiska säkerhetsuppdateringar, LUKS-krypterad disk, UPS |
| Databas | PostgreSQL 16+ med svensk fulltext (`tsvector`) och pgvector | Appanvändaren saknar UPDATE/DELETE på `audit_logg` och `fil` |
| Fillagring | `/srv/diarium/objects/<sha256[0:2]>/<sha256>` | Skrivs en gång, sätts sedan till `chattr +i`. En kontroll varje natt räknar om hashen |
| Textuttag | PyMuPDF, OCRmyPDF (Tesseract `swe`), LibreOffice headless, Pythons `email` | Originalet sparas alltid, även `.eml`. Ett arkivformat (PDF/A-2b) skapas som en egen fil |
| Kärntjänst | FastAPI + officiella MCP Python SDK (streamable HTTP) | `/mcp` binds till `127.0.0.1`. All affärslogik finns här och ingen annanstans |
| LLM | llama.cpp-server eller vLLM, OpenAI-kompatibel, `LOCAL_LLM_URL` | En 27–32B-modell i Q4–Q5 på ett GPU med 24 GB räcker. Modellversionen låses och loggas |
| Agent | En valfri MCP-klient som körs som systemd-tjänst | Temperatur 0, JSON-schema på alla svar, ködrivet (inte chatt) |
| Webb | Caddy med intern TLS | Nås bara från skolans nät eller via WireGuard. Aldrig från internet |
| Inloggning | Passkeys (WebAuthn), alternativt OIDC mot skolans IdP | Beslut kräver en ny passkey-verifiering (step-up) |
| Tid | chrony mot svensk NTP | Inkomstdatum har rättslig betydelse |
| Backup | `pg_dump` och restic, krypterat, varje natt, till en andra disk och en extern plats inom EU | Återläsningstest varje månad. Backuper roteras inom 90 dagar så att gallring får effekt |
| Brandvägg | nftables, default deny ut | Tillåtet: e-postvärden, NTP, paketspeglar, backupmålet |
| Larm | E-post till administratörerna | Larm när intaget stannar, hashkontrollen avviker, en tidsgräns passeras eller disken når 80 % |

**Hårdvara (riktvärde):** 8–16 kärnor, 64 GB RAM, 2 × 2 TB NVMe i RAID 1, ett GPU med 24 GB VRAM och UPS. Servern ska stå i ett låst utrymme.

**Molnalternativ:** Stängs av. Om ni senare vill använda en molnmodell krävs först en ny konsekvensbedömning, ett biträdesavtal och en analys av röjande enligt OSL.

## Datamodell

Modellen har nio tabeller och tre nivåer: Ärende → Handling → Fil. Varje handling tillhör exakt ett ärende. Handlingar som står ensamma läggs i ett samlingsärende per process och år, till exempel ”Allmän information 2027”. Då behövs ingen kopplingstabell.

```mermaid
erDiagram
    ARENDE ||--|{ HANDLING : innehaller
    HANDLING ||--|{ FIL : har
    FIL ||--o{ FIL : harleds_till
    PROCESS ||--o{ HANDLING : styr_bevarande
    ARENDE ||--o| BEGARAN : om_begaran
    ARENDE ||--o{ BESLUT : har
    BESLUT ||--o{ MASKNING : godkanner
    FIL ||--o{ MASKNING : ligger_pa
    ANVANDARE ||--o{ BESLUT : signerar
```

| Tabell | Kolumner (urval) | Regler |
| --- | --- | --- |
| `arende` | `id`, `arende_nr` (”2027-0001”), `rubrik`, `typ` (ARENDE, SAMLING, BEGARAN\_TF, BEGARAN\_GDPR), `process_kod`, `status` (OPPEN, AVSLUTAD), `oppnad_at`, `avslutad_at`, `sekretess_lagrum[]` | `rubrik` ska vara sekretessfri. Nummer återanvänds aldrig; luckor loggas |
| `handling` | `id`, `arende_id`, `lopnr`, `riktning` (INKOMMEN, UPPRATTAD), `allman_status` (ALLMAN, RINGA\_BETYDELSE, EJ\_ALLMAN, FORE\_2027), `inkom_at` eller `upprattad_at`, `kanal`, `avsandare`, `mottagare`, `beskrivning`, `sekretess_lagrum[]`, `sekretess_falt[]`, `process_kod`, `kalla_ref` (Message-ID), `granskad_av`, `granskad_at`, `bevaras_till`, `gallrad_at`, `fts`, `embedding` | `beskrivning` har högst 80 tecken och får inte innehålla sekretessuppgifter. `sekretess_falt` anger vilka diariekolumner som döljs, till exempel `{avsandare}`. Efter granskning loggas varje ändring med gammalt och nytt värde |
| `fil` | `id`, `handling_id`, `sha256` (unik), `mime`, `storlek`, `ursprungsnamn`, `roll` (ORIGINAL, BILAGA, ARKIVFORMAT, MASKERAD, BESLUT), `harledd_fran`, `extraherad_text`, `ocr_konfidens`, `skapad_at` | Appen har inte UPDATE eller DELETE. Gallring görs bara via en databasfunktion som kräver ett beslut-id |
| `process` | `kod`, `namn`, `hantering` (REGISTRERAS, ORDNAS, RINGA\_BETYDELSE), `sekretess_standard[]`, `bevarandetid_ar` (null = bevaras), `forfattningskrav`, `gallringsbeslut_ref` | Detta är informationshanteringsplanen som data. `bevarandetid_ar` är minst 7 för allmänna handlingar |
| `begaran` | `arende_id`, `mottagen_at`, `kanal`, `begaran_text`, `sokande_kontakt` (frivillig), `onskad_form` (PA\_STALLET, PAPPER, EPOST), `tidsmal_at`, `status` (NY, FORSLAG\_KLART, BESLUTAD, EXPEDIERAD), `expedierad_at`, `avgift_kr`, `identitet_verifierad` (bara GDPR) | `sokande_kontakt` får vara tom. TF-begäran kräver aldrig identitet |
| `beslut` | `id`, `arende_id`, `typ` (UTLAMNANDE, DELVIS\_AVSLAG, AVSLAG, RATTELSE, GALLRING, FASTSTALLELSE), `omfattning` (jsonb: fil-id och maskningar), `lagrum[]`, `motivering`, `beslutsfattare`, `webauthn_assertion`, `beslutat_at`, `dokument_fil_id` | Kan bara skapas via UI med step-up. Beslutsdokumentet sparas som en upprättad handling i ärendet |
| `maskning` | `id`, `fil_id`, `sida`, `x0,y0,x1,y1`, `lagrum`, `kalla` (AI, MANNISKA), `status` (FORSLAG, GODKAND, AVVISAD), `beslut_id` | Varje ruta har ett lagrum. En ruta utan lagrum kan inte godkännas |
| `anvandare` | `id`, `namn`, `epost`, `roll` (ADMIN, BESLUTSFATTARE, REVISOR), `passkeys`, `aktiv`, `delegation_ref` | Rollen BESLUTSFATTARE kräver en hänvisning till ett delegationsbeslut |
| `audit_logg` | `id` (bigserial), `ts`, `aktor_typ` (AI, ANVANDARE, SYSTEM), `aktor_id`, `kanal` (MCP-verktyg eller endpoint), `atgard` (CREATE, UPDATE, READ, DECIDE, EXPORT, DELETE), `tabell`, `rad_id`, `fore`, `efter`, `orsak`, `modell`, `manual_version`, `prev_hash`, `hash` | Bara INSERT. Hashkedjan beräknas i en trigger. Varje natt skickas sista hashen utanför servern. READ loggas bara för sekretessmarkerade handlingar |

Inställningar lagras som nyckel–värde i `installning`, och varje ändring loggas.

**Diariet som allmän handling.** Vyn `v_diarium` visar handlingarnas metadata. Fält som finns i `sekretess_falt` ersätts där med ”\[sekretess\]”. Det är vyn som lämnas ut när någon begär diariet – efter mänsklig prövning, som vid alla begäran.

**Upprättandetidpunkt.** En handling räknas som upprättad när den har expedierats. Om den inte expedieras räknas den som upprättad när ärendet är slutbehandlat. AI:ns egna utkast och anteckningar är arbetsmaterial. De sparas i `audit_logg` och inte som handlingar. Loggen och diariet kan däremot själva begäras ut.

## Roller, delegation och behörigheter

Systemet har tre mänskliga roller och en AI-identitet. Minst två personer ska ha varje mänsklig roll, så att begäran kan hanteras under lov och sjukdom. Systemet varnar vid start om det inte är uppfyllt.

| Behörighet | AI-agent | Admin (registrator) | Beslutsfattare | Revisor (dataskyddsombud) |
| --- | --- | --- | --- | --- |
| Läsa handlingar och söka | Via MCP | Ja | Ja | Nej |
| Klassa, ordna, sekretessmarkera | Ja | Ja | Ja | Nej |
| Granska AI:ns ordning | Nej | Ja | Ja | Nej |
| Godkänna rättelse | Nej | Ja | Ja | Nej |
| Lämna ut handling utan maskning | Nej | Ja, om delegerat | Ja | Nej |
| Maska, delvis avslå, avslå | Nej | Nej | Ja, signerat | Nej |
| Besluta om gallring, fastställa beskrivning och informationshanteringsplan | Nej | Nej | Ja, signerat | Nej |
| Läsa och exportera `audit_logg` | Nej | Bara egna åtgärder | Bara beslutsloggar | Ja |
| Ändra inställningar och användare | Nej | Ja | Nej | Nej |

**Delegation.** Styrelsen är huvudmannens beslutande organ. Den behöver före 2027-01-01 fatta beslut om vem som får pröva och avslå begäran, till exempel rektor och en ersättare. Delegationsbeslutet sparas som handling. Varje användare med rollen BESLUTSFATTARE pekar på det.

**Meddelarskydd.** Ingen roll får söka i läsloggen per anställd för att ta reda på vem som lämnat uppgifter till media. Revisorn får använda loggen enbart för informationssäkerhet och dataskydd, och varje sådan sökning loggas i sin tur. Vd och styrelse omfattas inte av meddelarskyddet, men förbudet mot att använda loggen för efterforskning gäller alla.

## Kärnprocesser

Systemet har åtta processer. Intaget (P1) och begäran (P2) bär systemet. De övriga är små men behövs för att uppfylla lagkraven.

### P1 Intag och ordning (zero-click)

1. **Kanaler.** E-post till `arkiv@` (IMAP IDLE), personal som vidarebefordrar dit, en skannermapp för pappersbrev och uppladdning i UI. Upprättade handlingar skickas med hemlig kopia (BCC) till `arkiv@` eller laddas upp.
2. **Spara.** Råfilen (`.eml` eller PDF) hashas och låses. Varje bilaga blir en egen `fil`. Text tas ut, med OCR vid behov, och ett PDF/A-original skapas.
3. **Inkomstdatum.** En handling har kommit in när den nådde huvudmannen, även om det var i en anställds inkorg. Vid vidarebefordran används originalets `Date`. För papper används datumstämpeln. Om datumet är osäkert sätts en flagga.
4. **AI-klassning via MCP.** AI:n avgör följande:
   - *Avsikt:* inkommen handling, TF-begäran (→ P2), GDPR-begäran (→ P8) eller ej allmän handling (privat, reklam, skräppost).
   - *Status:* allmän handling, ringa betydelse (till exempel sms om hämtningstid eller bokningsmejl för utvecklingssamtal) eller före 2027.
   - *Process* enligt informationshanteringsplanen, en sekretessfri beskrivning, avsändare och mottagare.
   - *Sekretessmarkering* med lagrum och vilka fält som ska döljas.
   - *Ärende:* ett befintligt ärende, ett nytt eller ett samlingsärende.
5. **Larm.** Vissa innehåll kräver snabb åtgärd: hot, våld, en anmälan om kränkande behandling (6 kap. 10 § skollagen) eller oro för ett barn. Då notifierar AI:n rektor direkt. Diariet ersätter aldrig skolans egna rutiner.
6. **Granskning i efterhand.** Admin får en daglig lista över ogranskade handlingar och kan godkänna flera i taget. Ej allmänna handlingar ligger i karantän i 30 dagar och raderas sedan. Handlingar av ringa betydelse raderas när Admin har bekräftat dem i omgångar.

**Utanför tratten.** Allmänna handlingar finns också i lärplattformen, elevhälsans journalsystem, ekonomi- och HR-system och i personliga inkorgar. De systemen listas i beskrivningen (P7). Vid begäran får AI:n en checklista där en människa bockar av dem.

### P2 Begäran om allmän handling

```mermaid
flowchart TD
    A[Begäran kommer in<br/>mejl, brev, telefon, besök] --> B[AI skapar BEGARAN_TF<br/>tidsmål startar]
    B --> C[AI söker och listar<br/>andra system]
    C --> D[AI föreslår prövning<br/>per uppgift + maskning]
    D --> E{Admin granskar}
    E -->|Allt offentligt| F[Admin lämnar ut]
    E -->|Maskning eller avslag| G[Beslutsfattare signerar]
    G --> H[Maskerad kopia +<br/>beslut med besvärshänvisning]
    F --> I[Expediera och<br/>avsluta ärendet]
    H --> I
```

- **Tidsmål.** Rimlig tid enligt 16 a §. Standard: en arbetsdag för enkla begäran och fem för omfattande. Systemet larmar vid 50 och 100 procent. I `FULL` gäller skyndsamt, normalt samma dag.
- **Anonymitet.** Begäran kan registreras utan namn. AI:n får aldrig söka information om sökanden. Den får bara skriva utkast till en *frivillig* fråga när svaret behövs för prövningen, till exempel om en vårdnadshavare vill ta del av uppgifter om sitt eget barn.
- **Prövning per uppgift.** För varje träff föreslår AI:n bedömningen offentlig, delvis eller sekretess. Varje förslag har lagrum, typ av skaderekvisit och en motivering på en mening.
- **Beslut.** Om något hålls inne skapas alltid ett skriftligt beslut. Det innehåller vad som lämnas ut, vad som inte lämnas ut, lagrum, skäl och besvärshänvisning. Det är enklare och säkrare än att vänta på att sökanden ska be om ett beslut.
- **Utlämnande.** På stället utan avgift. På papper eller via e-post mot avgift enligt inställningarna. Maskerade eller sekretessbelagda handlingar skickas inte med okrypterad e-post.
- **Sammanställningar.** AI:n kan göra dem som service, men det är ingen skyldighet (16 d §).

### P3 Sekretessmarkering och prövning

Markeringen vid intaget är en varning och ingen prövning. Prövningen görs på nytt vid varje begäran, eftersom skadebedömningen kan ändras över tid.

### P4 Maskning (Redaction Studio)

1. Originalet rörs aldrig. Arbetet sker på en PDF-kopia, och andra format konverteras först.
2. Godkända rutor får en redaction-annotering i PyMuPDF, och sedan körs `apply_redactions()`. Varje ruta märks med sitt lagrum, till exempel ”OSL 23:2”.
3. Sidorna rastreras till 200–300 dpi och sätts ihop till en ny PDF. Metadata, bilagor, annoteringar, formulär och JavaScript tas bort.
4. En automatisk kontroll tar ut text ur resultatet med OCR. Den stoppar exporten om någon maskad textsträng finns kvar.
5. Resultatet sparas som `fil` med rollen MASKERAD. Den är härledd från originalet och kopplad till beslutet.

### P5 Rättelse

Före granskning är ändringar en del av registreringen. Efter granskning ändrar Admin direkt i handlingens tabell; varje ändring loggas med vem, när, gammalt och nytt värde. Orsak krävs inte (beslut 2026-09-24: ingen regel kräver det, och loggen visar ändringen). AI:n kan bara föreslå en rättelse, som Admin godkänner eller avslår. Filer rättas aldrig.

### P6 Upprättade handlingar och ärendeavslut

Beslut, protokoll och utredningar kommer in via BCC eller uppladdning och klassas som UPPRATTAD. AI:n avslutar ett ärende när det är slutbehandlat, enligt regler per process, och Admin kan återöppna det.

### P7 Bevarande, gallring och beskrivning

- `bevaras_till` beräknas från `process.bevarandetid_ar`, som är minst 7 år (16 f §). Längre tider i annan lag går före, till exempel bokföringslagen.
- Varje månad föreslår AI:n gallring. Beslutsfattaren signerar gallringsbeslutet, som självt bevaras. Filen raderas, och kvar blir en gravsten med hash och beslut-id men utan personuppgifter. Backuper roteras ut inom 90 dagar.
- I `FULL` (från 2029) är standarden att allt bevaras tills gallring är beslutad enligt arkivmyndighetens (kommunens) regler.
- Om verksamheten läggs ned exporteras hela arkivet som PDF/A, JSON-metadata och ett SHA-256-manifest.
- AI:n skriver ett utkast till beskrivningen enligt 16 e § en gång om året. Beslutsfattaren fastställer den, och den publiceras på webbplatsen.

### P8 GDPR-begäran (registerutdrag, rättelse, radering)

En GDPR-begäran är en annan process än en TF-begäran. Identiteten måste kontrolleras, och svarstiden är en månad. AI:n söker fram allt om personen och skriver utkast till utdraget. Radering av allmänna handlingar avslås normalt med hänvisning till bevarandeplikten (GDPR art. 17.3 b). Människan skickar svaret.

## MCP-server och AI-manual

MCP-servern är AI:ns enda gränssnitt. Den exponerar 15 verktyg och 5 resurser. Allt som har rättslig verkan saknar verktyg, så det finns inget att kringgå med en smart prompt.

### Resurser (läses före varje uppgift)

| URI | Innehåll |
| --- | --- |
| `manual://handbok` | Manualen, versionerad. Versionen skrivs i varje loggrad |
| `manual://sekretesskatalog` | Lagrum, skyddsintresse, skaderekvisit, typiska handlingar och exempel |
| `manual://ihp` | Informationshanteringsplanen: processer, hantering och bevarandetider |
| `manual://mallar` | Mallar för beslut, besvärshänvisning, kvittens, fråga till sökande och GDPR-utdrag |
| `config://lage` | `LAGE`, tidsmål, avgifter och listan över andra system med allmänna handlingar |

### Verktyg

| Verktyg | Gör | Spärr i servern |
| --- | --- | --- |
| `inkorg_lista()` | Listar obearbetade intag | – |
| `handling_hamta(id, sidbilder?)` | Returnerar metadata, text och vid behov sidbilder | Läsningen loggas om handlingen är sekretessmarkerad |
| `handling_klassa(id, avsikt, allman_status, process_kod, riktning, datum, avsandare, mottagare, beskrivning, sekretess_lagrum[], sekretess_falt[], motivering)` | Ordnar handlingen | Kontrollerar schemat. Beskrivningen får ha högst 80 tecken och inte innehålla personnummer, e-postadresser eller namn från fält med sekretess. Lagrummet måste finnas i katalogen. Nekas om handlingen redan är granskad |
| `sok(fraga, filter)` | Fulltext och semantisk sökning | Träffar före 2027 märks |
| `arende_sok(fraga)` · `arende_skapa(rubrik, typ, process_kod)` · `handling_koppla(handling_id, arende_id)` · `arende_avsluta(id, motivering)` | Hanterar ärenden | `rubrik` kontrolleras på samma sätt som `beskrivning` |
| `begaran_skapa(kalla_handling_id \| text, kanal, typ)` | Startar en TF- eller GDPR-begäran | Tidsmålet sätts av servern |
| `begaran_foresla(begaran_id, provning[])` | Registrerar träffar och bedömning per handling | Varje post kräver lagrum och motivering, annars bedömningen ”offentlig” |
| `maskning_foresla(fil_id, rutor[{sida, rect, lagrum}])` | Lägger in maskningsförslag | Status blir alltid FORSLAG |
| `utkast_skapa(typ, arende_id, text)` | Skriver utkast till beslut, svar, fråga eller beskrivning | Sparas som utkast och skickas aldrig |
| `rattelse_foresla(handling_id, falt, nytt_varde, orsak)` | Föreslår en rättelse | Kräver mänskligt godkännande |
| `gallring_foresla(handling_ids[])` | Föreslår gallring | Servern avvisar handlingar vars `bevaras_till` inte har passerat |
| `notifiera(roll, handling_id, skal)` | Skickar ett internt larm | Skickar bara till interna användare, med länk och utan innehåll |

**Verktyg som inte finns:** lämna ut, exportera, skicka externt, radera, ändra fil, läsa `audit_logg`, ändra roller eller inställningar, söka på internet och slå upp sökande.

**Övriga spärrar.** Varje anrop loggas med modell, manualversion och en hash av argumenten. Verktygen tar bara emot id:n, aldrig sökvägar. Hastigheten begränsas. AI-tokenen fungerar inte mot `/api`.

### Manualens innehåll (`manual://handbok`)

1. **Roll och gränser.** Du förbereder och ordnar. Du beslutar aldrig om utlämnande. Om du är osäker markerar du sekretess och flaggar för en människa.
2. **Allmän handling eller inte.** Vad som räknas som inkommen och upprättad handling. Utkast och minnesanteckningar. Privata mejl. Exempel på ringa betydelse. Handlingar före 2027.
3. **Beskrivningsregler.** Mönstret ”\[Typ\] – \[ämne\] – \[enhet/årskurs\]”. Aldrig barns namn, hälsa, diagnoser eller händelsedetaljer. Tio exempel på rätt och fel.
4. **Sekretess.** Hur katalogen används. Skillnaden mellan förskola (nästan allt är sekretess) och skola (namn är oftast offentliga). Skyddade personuppgifter maskas alltid och larmas.
5. **Ärenden.** Indelning efter informationshanteringsplanen och när samlingsärenden används.
6. **Begäran.** Steg, tidsmål, efterforskningsförbudet, vårdnadshavares rätt till uppgifter om sitt barn och listan över andra system.
7. **Maskning.** Maska så lite som möjligt, per uppgift, med lagrum på varje ruta. Maska aldrig bara för att något är obekvämt.
8. **Larmkriterier.** Hot, våld, kränkning, oro för ett barn, skyddad identitet, tillsyn och delgivning.
9. **Förbjudet.** Spåra källor, efterforska sökande, använda uppgifter för något annat syfte och kontakta externa.

### Svarsformat (exempel för `handling_klassa`)

```json
{
  "avsikt": "inkommen_handling",
  "allman_status": "ALLMAN",
  "process_kod": "3.2",
  "riktning": "INKOMMEN",
  "datum": "2027-02-11T08:14:00+01:00",
  "avsandare": "Vårdnadshavare",
  "mottagare": "Rektor",
  "beskrivning": "Anmälan om kränkande behandling – åk 4",
  "sekretess_lagrum": ["OSL 23:2"],
  "sekretess_falt": ["avsandare"],
  "motivering": "Uppgifter om elevs personliga förhållanden i elevhälsan"
}
```

Anmälan om kränkande behandling uppfyller larmkriterierna. Efter klassningen anropar agenten därför `notifiera("BESLUTSFATTARE", id, "krankning")`.

### Ändringskontroll

En testsamling med minst 200 syntetiska handlingar körs innan modell eller manual byts. Kraven är 0 missade sekretessmarkeringar enligt 23 och 25 kap. och 0 beskrivningar som röjer sekretess. Beslutsfattaren godkänner bytet, och den nya manualversionen sparas som handling.

## API och minimalt UI

`/api` är till för människor och `/mcp` för AI:n. Båda anropar samma servicelager. Det publika webhook-API:t för e-post i förslaget tas bort, eftersom intaget hämtar e-post internt via IMAP.

| Metod | Endpoint | Funktion | Kräver |
| --- | --- | --- | --- |
| GET | `/api/idag` | Ogranskade handlingar och öppna begäran med tidsmål | Admin |
| POST | `/api/granska` | Godkänner AI:ns ordning för en eller flera handlingar | Admin |
| POST | `/api/upload` | Snabb uppladdning (drop) | Admin |
| GET | `/api/sok?q=` | Söker i metadata och text | Admin, Beslutsfattare |
| GET | `/api/arenden/{id}` | Visar ärendet med tidslinje | Admin, Beslutsfattare |
| POST | `/api/rattelser/{id}/godkann` | Godkänner ett rättelseförslag; `orsak` är frivillig | Admin |
| POST | `/api/begaran` | Registrerar en begäran som kommit per telefon eller vid besök | Admin |
| POST | `/api/begaran/{id}/beslut` | Utlämnande, delvis avslag eller avslag med maskningar. Skapar beslut, maskerad kopia och beslutsdokument | Admin (bara oavkortat utlämnande) eller Beslutsfattare, med WebAuthn step-up |
| GET | `/api/beslut/{id}/paket` | Hämtar det godkända paketet | Den som signerade |
| POST | `/api/gallring/beslut` | Gallringsbeslut | Beslutsfattare, med step-up |
| POST | `/api/faststall/{typ}` | Fastställer beskrivning, informationshanteringsplan eller manualversion | Beslutsfattare, med step-up |
| GET | `/api/logg/export` | Exporterar loggen som CSV med hashkedja | Revisor |
| GET, PUT | `/api/installningar` | Läge, tidsmål, avgifter, IMAP, användare, `LOCAL_LLM_URL` | Admin |

Export går inte att göra utan ett signerat `beslut`. Det finns inget export-API som tar fil-id direkt.

### Tre vyer

1. **Idag.** Två listor. ”Att granska” visar AI:ns ordning i delad skärm med originalet och har massgodkännande. ”Begäran” visar tidsmål med röd, gul eller grön markering.
2. **Sök och ärende.** Ett sökfält och ärendets tidslinje. Handlingens uppgifter ändras direkt i tabellen, utan orsak.
3. **Beslut (Redaction Studio).** PDF.js-visning. AI:ns förslag syns som halvgenomskinliga rutor med lagrum och kan slås av och på. Människan kan rita egna rutor. En checklista måste bockas av: andra system kontrollerade, varje ruta har lagrum, resten lämnas ut. Beslutet signeras med passkey.

Inställningarna öppnas i en dialog. Tekniken är HTMX + Tailwind och PDF.js, med gränssnitt på svenska. Målet är WCAG 2.1 AA.

## Kravmatris och acceptanstester

Varje lagkrav har ett test som måste passera innan driftstart. Testerna körs automatiskt i CI och varje natt i drift där det går.

| Krav | Byggs i | Acceptanstest |
| --- | --- | --- |
| R1 | `allman_status = FORE_2027` | En handling som kom in 2026-12-31 23:59 märks FORE\_2027. En som kom 2027-01-01 00:00 märks ALLMAN |
| R2 | P1, `handling`, `process` | Alla allmänna handlingar har riktning och datum. Sökning på datum och process svarar på under 2 s med 100 000 handlingar |
| R3 | P7, `utkast_skapa` | En fastställd beskrivning finns och är högst 12 månader gammal, annars larm |
| R4 | `begaran.tidsmal_at` | Larm skickas vid 50 och 100 procent. En rapport visar handläggningstider |
| R5 | Avgifter i inställningar | Utlämnande på stället ger alltid avgiften 0 kr |
| R6 | `sokande_kontakt` är frivillig och verktyg för uppslag saknas | En begäran utan identitet går hela vägen till expediering |
| R8 | Databasfunktionen `gallra()` | Gallring före `bevaras_till` eller före 7 år ger fel |
| R9, R10 | `beslut`, `maskning`, P4 | Export utan signerat beslut ger 403. Delvis avslag ger ett beslutsdokument med lagrum och besvärshänvisning. En ruta utan lagrum kan inte godkännas |
| R11 | Sekretesskatalogen | Testsamlingen ger 0 missade markeringar enligt 23 och 25 kap. |
| R12 | `sekretess_lagrum` | Markeringen syns i alla vyer och i sökträffar |
| R13 | `audit_logg`-behörigheter | Beslutsfattaren kan inte söka läsloggar per anställd |
| R14 | Dokumentation och drift | Konsekvensbedömning, registerförteckning och informationstext är klara före driftstart. Egress-test: all utgående trafik utom den tillåtna blockeras |
| R15 | UI | AI-utkast märks ”AI-utkast” tills en människa har skickat det |
| Oföränderlighet | `chattr +i`, behörigheter, hashkontroll | Försök att skriva över en fil misslyckas. En manipulerad testfil ger larm vid nattens kontroll |
| Logg | Trigger och hashkedja | UPDATE och DELETE på `audit_logg` nekas. Verifiering av kedjan rapporterar brott |
| Maskning | P4 | OCR av exporten hittar 0 maskade strängar, metadata är tom och sidorna är bilder |
| AI-gräns | MCP | Verktygslistan saknar export och radering. AI-tokenen mot `/api` ger 401 |
| Tillgänglighet | Roller | Färre än två Admin eller Beslutsfattare ger varning vid start |

## Öppna frågor och beslut för huvudmannen

Sju frågor behöver avgöras före Jan 1, 2027. Resten kan vänta tills bygget har börjat.

**Före driftstart**

- [ ] Bekräfta det totala antalet barn och elever i förskola, F–9 och fritidshem, inklusive eventuell koncern. Det avgör om `LAGE` blir MINDRE eller FULL från 2029.
- [ ] Styrelsen fattar ett delegationsbeslut: vem prövar, vem får avslå och vem är ersättare.
- [ ] En jurist granskar sekretesskatalogen och mallen för besvärshänvisning. Kontrollera särskilt vilken domstol som prövar överklagande från en enskild huvudman. Huvudregeln i 6 kap. 8 § OSL är kammarrätt.
- [ ] Dataskyddsombudet pekar ut den rättsliga grunden för känsliga personuppgifter hos en enskild huvudman och gör konsekvensbedömningen. Barn, känsliga uppgifter och ny teknik gör den nästan säkert obligatorisk.
- [ ] Ta fram informationshanteringsplanen. AI:n kan göra ett utkast utifrån en kommunal mall. Beslutsfattaren fastställer den.
- [ ] Lista andra system med allmänna handlingar till beskrivningen: lärplattform, elevhälsojournal, e-post, ekonomi och HR.
- [ ] Utbilda personalen: vidarebefordra till `arkiv@`, datumstämpla papper, grundläggande AI-kunnighet och meddelarskydd.

**Kan avgöras senare**

- [ ] Avgift för kopior. Regeringen kan meddela föreskrifter enligt 6 kap. 1 b § OSL.
- [ ] E-postleverantör och IMAP-åtkomst. Hur länge sparas mejl i personliga inkorgar?
- [ ] Om handlingar från före 2027 ska importeras. De omfattas inte av offentlighetsprincipen men av GDPR.
- [ ] Hårdvara, placering och backupmål utanför skolan.
- [ ] Om ni vill behålla mänskligt godkännande före registrering: `KRAV_GODKANNANDE_REGISTRERING`.

## Källor

- [Prop. 2025/26:191 Offentlighetsprincipen med lättnadsregler för enskilda mindre huvudmän i skolväsendet](https://www.riksdagen.se/sv/dokument-och-lagar/dokument/proposition/offentlighetsprincipen-med-lattnadsregler-for_hd03191/html/)
- [Betänkande 2025/26:UbU20, riksdagsbeslut 26 maj 2026](https://www.riksdagen.se/sv/dokument-och-lagar/dokument/betankande/offentlighetsprincipen-med-lattnadsregler-for_hd01ubu20/)
- [SFS 2026:714 Lag om ändring i offentlighets- och sekretesslagen](https://svenskforfattningssamling.se/sites/default/files/sfs/2026-05/SFS2026-714.pdf)
- [SFS 2026:715 Lag om ändring i arkivlagen](https://svenskforfattningssamling.se/sites/default/files/sfs/2026-05/SFS2026-715.pdf)
- [Lagrådsremiss med lagtext för 29 kap. 15–16 f §§ skollagen](https://www.regeringen.se/contentassets/ab81a15b284441b0afc868ea4c862a19/offentlighetsprincipen-med-lattnadsregler-for-mindre-enskilda-huvudman-i-skolvasendet.pdf). SFS-numret för skollagsändringen är inte verifierat.
- [Offentlighets- och sekretesslag (2009:400), lagen.nu](https://lagen.nu/2009:400)
- [JO dnr 5415-2012: kommunalt bolag kritiseras för dröjsmål och saknad besvärshänvisning](https://lagen.nu/avg/jo/5415-2012)
- [Lawline: överklagande av avslag går direkt till kammarrätten](https://lawline.se/answers/kommunen-vagrar-att-lamna-ut-handlingar-vad-galler)
- [Skolverket Utbildningsguiden: Birkaskolan, Ekerö](https://utbildningsguiden.skolverket.se/skolenhet?schoolUnitID=27595656)
- [IMY: När ska en konsekvensbedömning genomföras?](https://www.imy.se/verksamhet/dataskydd/det-har-galler-enligt-gdpr/konsekvensbedomning/nar-ska-en-konsekvensbedomning-genomforas/)
- [Gibson Dunn: AI Act omnibus – uppskjutna högriskdatum](https://www.gibsondunn.com/eu-ai-act-omnibus-agreement-postponed-high-risk-deadlines-and-other-key-changes/)
