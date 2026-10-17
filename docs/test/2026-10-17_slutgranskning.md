# Slutgranskning före driftsättning, 2026-10-17

Granskningen gjordes natten 16–17 oktober 2026 på commit `d76bed9`, den som körs i demon.
Den gäller hela Autodiarium: säkerhet, arbetsflöden, länkar, utseende, tillgänglighet och kod.

Granskarna arbetade så här:

- Externa granskare (DeepSeek, longcat och beam genom opencode) och en lokal granskare (Strata) arbetade var för sig.
- Varje granskare hade en egen testserver med påhittad demodata och en kopia av koden som bara gick att läsa.
- Ingen granskare rörde demon, riktiga data, Strata eller Hindsight.
- AI-stödet var avstängt på testservrarna.

Jag har själv kontrollerat alla fynd av graden HÖG och MEDEL mot koden eller en testserver.
Fynd som inte höll är listade under "Avvisade fynd".
Granskarnas egna rapporter finns i `/tmp/audit/<område>/report.md`. Mina anteckningar finns i `/tmp/audit/triage.md`.

## Sammanfattning

**Inga kritiska fel hittades.** Det finns tre allvarliga fel (HÖG): en hemlighet kan hamna i loggen, statistiken räknar fel, och processer som ska bevaras för alltid kan få ett gallringsdatum. Behörigheterna håller. Två oberoende granskningar gjorde tillsammans omkring 4 400 anrop med alla roller:

- Ingen roll kom åt något den inte får.
- Ingen användare kom åt någon annans data.
- Revisorn kunde inte ändra något.
- CSRF-skyddet fungerar.
- Ingen SQL-injektion och ingen XSS hittades.
- Kedjan för begäran håller tätt: maskat innehåll läcker inte, och avslagna delar går inte att hämta.

Det som behöver åtgärdas är främst:

1. **En hemlighet kan hamna i loggen.** Mejllösenordet kan skrivas i klartext i granskningsloggen via den allmänna inställnings-API:n, och revisorn kan exportera loggen.
2. **Statistiken räknar fel och ser trasig ut.** Sista dagen i perioden saknas alltid. Diagramtexten syns inte i mörka teman. Systemadminen kommer inte åt sidan.
3. **Fel inmatning ger serverfel (500) på flera ställen** i stället för ett begripligt felmeddelande.
4. **Kontroller saknas i några arbetsflöden.** "Godkänn markerade" godkänner vad som helst. Ett datum kan sättas i framtiden. En omprövning som startats före domen går inte att avsluta efter domen.
5. **Datum 29 februari** gör att en handling bevaras för evigt, och ett beslut den dagen kraschar.

| Allvar | Antal (verifierade eller troliga) |
|---|---|
| Kritisk | 0 |
| Hög | 3 |
| Medel | 29 |
| Låg | 30+ |
| Info | 10+ |

## Åtgärda före driftsättning

Ordningen är förslag på prioritet.

1. **H1** Spärra `smtp_pass` (och andra hemliga nycklar) i `PUT /api/installningar`, och maska hemliga värden i `logg()`.
2. **H3** Rätta `berakna_bevaras_till` så att "bevaras för alltid" aldrig får ett datum. Räkna om `bevaras_till` för berörda handlingar.
3. **H2** Rätta statistikens slutdatum (`<= till + " 23:59:59"` jämförs som text med `T`-tidsstämplar).
3. **M1** Sätt `DIARIUM_HTTPS=1` i demons miljöfil (gäller demon på alien.1-up.se). Se också till att produktionen har den och aldrig har `DIARIUM_DEMO=1`.
4. **M2–M4** Rätta statistiksidan: diagramtexten (`fill="currentColor"`), behörigheten för systemadminen och CSS för nyckeltalskorten.
5. **M5** Låt `/api/granska` bara godkänna handlingar som finns, inte är gallrade och väntar på granskning.
6. **M6–M8** Rätta 29 februari, framtida datum vid ändring och omprövning efter dom.
7. Rätta alla 500-fel vid fel inmatning (M9–M13 och L-listan). Varje rättning är en eller två rader.
8. Stäng `/docs`, `/redoc` och `/openapi.json` för den som inte är inloggad.

## Verifierade fynd

### HÖG

**H1 – Mejllösenordet kan skrivas i klartext i granskningsloggen**
- Var: `api.py` `installningar_put` (`PUT /api/installningar`), `db.logg`, `GET /api/logg/export`.
- Vad: Den vanliga e-postsidan döljer lösenordet rätt. Men den allmänna inställnings-API:n tar emot `smtp_pass` och skriver värdet som `efter` i `audit_logg`. Revisorn kan exportera hela loggen och då läsa lösenordet. Loggen är hashkedjad, så raden går inte att ta bort i efterhand utan att kedjan bryts.
- Reproducera (sysadmin, testserver): `PUT /api/installningar {"smtp_pass":"HEMLIGT-test-123"}` ger 200. Sedan ger `SELECT tabell, efter FROM audit_logg WHERE efter LIKE '%HEMLIGT%'` raden `('installning','HEMLIGT-test-123')`.
- Åtgärd: Neka `smtp_pass` i `installningar_put` (som `mcp_token`), eller skicka den genom e-posthanteraren som maskar. Lägg dessutom en maskning av kända hemliga nycklar i `logg()`.

**H2 – Statistiken tappar alla handlingar från sista dagen i perioden**
- Var: `statistik.py` (12 frågor med `<= till + " 23:59:59"`).
- Vad: Tidsstämplarna sparas som `2026-10-15T08:31:00+02:00`. Gränsen har mellanslag där tidsstämpeln har `T`. Som text är `T` större än mellanslag, så hela slutdagen faller bort. Eftersom `till` som standard är i dag saknas allt som registrerats i dag i alla nyckeltal och diagram.
- Reproducera: `handlingar_per_period(c,'2027-02-01','2027-02-22')` ger 13, och med `'2027-02-23'` blir det 14.
- Åtgärd: Jämför datumdelen (`substr(...,1,10) <= ?` med `till`) eller använd `< dagen efter`.

**H3 – En process med "bevaras för alltid" får ändå ett gallringsdatum efter 7 år**
- Var: `service.py:1292` (`ar = p["bevarandetid_ar"] or 7`), anropas från `ihp._berakna_om` när en plan fastställs.
- Vad: En tom bevarandetid sparas som `NULL`. IHP-sidan, plantexten och `data-model.md` säger att det betyder att handlingarna bevaras för alltid. Men `berakna_bevaras_till` gör `NULL` (och `0`) till 7 år och skriver ett datum i `bevaras_till`. `gallra` stoppar bara när `bevaras_till IS NULL`, så handlingar som rektorn har märkt "bevaras för alltid" går att gallra efter sju år. I läget `MINDRE` gäller det alla skolor.
- Åtgärd: Låt `NULL` betyda att `None` returneras (bevaras för alltid) innan regeln om minst 7 år tillämpas. Testa att en fastställd plan inte ger datum åt processer som ska bevaras.

### MEDEL

**M1 – Demon körs utan `DIARIUM_HTTPS=1`.** Kakorna får inte `Secure`, och svaren saknar HSTS. Koden är rätt, och inställningen är dokumenterad och påslagen i `deploy/diarium.env.example`. Det som saknas är raden i `~/.config/autodiarium/demo-web.env`.

**M2 – Diagramtexten är svart i alla 17 mörka teman.** `diagram.py` sätter ingen färg på `<text>`, och ingen CSS gör det heller. Rubrik, skalsteg och perioder syns nästan inte. Kontrollerat med skärmbild (regnbåge) och i koden. Åtgärd: `fill="currentColor"` och `.diagram { color: var(--text) }`.

**M3 – Systemadminen kommer inte åt Statistik.** `auth._med_roll` byter rollen `SYSADMIN` till `ADMIN`, men `ui.py:1035`, `ui.py:1114` och menyn i `base.html:38` jämför med `"SYSADMIN"`. Resultatet är 403 och ingen menylänk. Testet loggar bara in som ADMIN, så felet syns inte där. Åtgärd: kontrollera `user["sysadmin"]`. (Hittat av tre granskare.)

**M4 – Nyckeltalskorten på Statistik saknar CSS.** `.kpi-rad`, `.kpi-tal` och `.kpi-etikett` finns inte i `app.css`, så korten blir löptext: "0 Klara inom tidsmål 0 av 3 begäranden". Varje diagramrubrik står dessutom två gånger, en gång som kortrubrik och en gång i SVG:n.

**M5 – "Godkänn markerade" godkänner vilka id som helst.** `service.granska` gör ett rent `UPDATE ... WHERE id = ?` per id. Gallrade handlingar, handlingar utan AI-förslag och id som inte finns blir "granskade", och svaret räknar de skickade id:na. Kryssrutorna visas bara i mallen. Åtgärd: lägg villkoren (`gallrad_at IS NULL`, `granskad_av IS NULL`, finns) i SQL och räkna `rowcount`.

**M6 – 29 februari.** `service.berakna_bevaras_till` gör `dt.replace(year=dt.year + ar)`. För en handling daterad 29/2 blir det `ValueError`, och felet fångas och ger `None`, alltså "bevaras för evigt". `beslut_fatta` (`service.py:3278`) gör samma sak utan `try`, så ett beslut 29/2 kraschar. Åtgärd: en gemensam hjälpfunktion som lägger på år på ett säkert sätt, som `service.py:934` redan gör.

**M7 – Ändring av en handling tillåter datum i framtiden.** `/skapa` nekar framtida datum (`api._skapa_datum`), men `handling_andra` gör det inte.

**M8 – En omprövning som startats före domen går inte att avsluta efter domen.** När domen är registrerad ger `POST /api/begaran/{id}/beslut` 409 "Begäran är inte öppen", och det enda som går är att avbryta. Sidan visar ändå både omprövningskortet och domformuläret. (Reproducerat av den lokala granskaren. Felmeddelandet finns i `api.py:1903`.)

**M9 – `/sok` med djupt nästlade parenteser ger 500** (`RecursionError` i `soklista.parse`). Reproducerat: 1000 nivåer ger 500. Åtgärd: begränsa djupet.

**M10 – `/statistik?fran=INTE-ETT-DATUM` ger 500.** Gäller också export. Reproducerat som beslutsfattare. Åtgärd: validera och ge 400 eller standardvärden.

**M11 – Ett IMAP-mejl som inte går att läsa in hoppas över för alltid.** `watch._imap_hamta` flyttar fram `senaste` även när `ingest` kastar ett fel. Felet skrivs bara ut. Åtgärd: flytta inte fram, eller spara uid:t och skapa ett larm.

**M12 – Provmejl ger 500 när användaren saknar e-postadress** (`api.py:583-584`, `None` i `"@" not in till`). Dokumentationen säger 400.

**M13 – Första sparningen av en ny handling loggar en ändring av datum som ingen gjort.** Formuläret har inga sekunder, så tidsstämpeln kortas till hela minuter och `datum_osaker` nollställs.

**M14 – Två som ändrar samma handling samtidigt skriver över varandra** utan varning (ingen versionskontroll).

**M15 – Inloggningskoder för API-konton sparas som osaltad SHA-256** (minst 8 tecken). Om databasen läcker kan svaga koder knäckas. Lösenord använder redan scrypt. Åtgärd: skapa koden på servern som en lång slumpkod, eller använd scrypt.

**M16 – Instruktioner i inkommande mejl kan påverka AI:ns förslag** (promptinjektion). En människa beslutar alltid, och uppräknade värden kontrolleras på servern (`rensa_larm`). Föreslagen åtgärd: märk upp mejltexten tydligt som data i prompten.

**M17 – Ingen storleksgräns för inkommande mejl och bilagor.** Zip-skyddet räknar bara vissa sökvägar. (Läst i koden, inte testat live för att undvika överlast.)

**M18 – Mejllösenordet ligger i klartext i databasen och därmed i säkerhetskopior och okrypterade exporter.** Det är ett tidigare beslut. Rekommendation: ta bort `smtp_pass` ur exporter, eller kräv kryptering.

**M19 – `/docs`, `/redoc` och `/openapi.json` går att öppna utan inloggning** och visar alla API-vägar. Åtgärd: `docs_url=None` (och så vidare) i produktion, eller kräv inloggning.

**M20 – På Idag sorteras "Att granska" bara på `inkom_at`.** Upprättade handlingar hamnar alltid sist.

**M22 – Stegnumren på Idag har för låg kontrast (WCAG 1.4.3).** `.fas-nr` har hårdkodad vit text på pastellfärgen (`app.css:1364`, `1367` och `1552`) och `var(--surface)` på den blandade bakgrunden (`1424`). Uppmätt 1,8–3,0:1, men 4,5:1 krävs. Felet finns i alla tre testade teman. Åtgärd: välj textfärgen per tema, eller använd fasfärgen bara som kant.

**M23 – 14 av 25 sidor måste rullas i sidled vid 320 px bredd (WCAG 1.4.10).** Överflödet är 17–74 px, på bland annat Idag, Skapa, Handling, Begäran, Inställningar och inloggningssidorna. Huvudorsaken är `.tvakol { minmax(20rem, 1fr) }` (`app.css:217`). Fasta bredder på `.badge`, `.knapp` och `table.avgift-exempel` bidrar också. Åtgärd: `minmax(min(20rem, 100%), 1fr)` och tillåt radbrytning.

**M24 – Ett beslut kraschar när en godkänd maskning saknar sidnummer** (`service.py:3209`, `sida+1` med `None`). Maskningar som föreslås via MCP med koordinater kan ha `sida = NULL`. Raden `3148` skyddar redan mot det med `m["sida"] or 0`.

**M25 – 29 februari kraschar också utskick och rättelse** (`utlamning.skicka` och `skicka_rattelse`). Samma orsak som M6.

**M26 – Återställning av en säkerhetskopia kan lämna diariet halvt återställt.** Steg 4 (`backup.py:800-806`) skriver över den levande databasen. Steg 5 (`809-857`) körs i en egen transaktion. Om steg 5 misslyckas, till exempel på grund av en sessionsrad med en främmande nyckel till en användare som inte finns i kopian, rullas bara steg 5 tillbaka. Jobbet visar då FEL, men diariet är redan ersatt. Åtgärd: gör steg 4 och 5 i en tillfällig fil och byt sedan, eller hoppa över rader som bryter mot främmande nycklar.

**M27 – `DIARIUM_BACKUP_DAGAR=0` eller `--dagar 0` raderar säkerhetskopian som just gjordes, och kopiorna på annan plats.** Bara webbformuläret begränsar värdet till 7–3650 (`backup.py:64-66`). Ett värde som inte är ett tal kraschar dessutom appen vid start (`sakerhetskopia.py:38`). Åtgärd: samma `validera()` för miljövariabeln och flaggan.

**M28 – E-ARK-paketet kan peka på filer som saknas, och `kontrollera_sip` säger ändå OK** (`earkiv.py:312-323`, `434-453`, `100-143`). Åtgärd: ta inte med appendix för saknade objekt, och låt kontrollen gå igenom sökvägarna i ERMS.

**M29 – Kontrollen av dubletter på Message-ID vid inläsning är "kontrollera, sedan infoga" utan unikt index** (`intake.ingest`). IMAP-bevakaren och en samtidig uppladdning kan registrera samma mejl två gånger. Åtgärd: lägg ett unikt index på `kalla_ref`.

**M21 – Hjälpchattens exempellänk `/hjalp/handbok/registrator` ger 404.** AI:n uppmanas att kopiera den. Rätt sida är `/hjalp/handbok/admin`.

Två fynd från granskarna har jag satt som MEDEL/LÅG eftersom de bara rör text eller utseende: ett långt ord flödar ut ur kortet på "Så arbetar vi", och `allman_status` byts tyst till "Från före 2027" utan kvitto (regeln är avsiktlig, det är bara meddelandet som saknas).

### LÅG (i korthet)

Säkerhet och inloggning:
- Sidan "glömt lösenord" avslöjar om en adress finns: bara okända adresser räknas mot spärren.
- Engångskoder och länkar förbrukas utan villkoret `AND forbrukad_at IS NULL`. Två samtidiga anrop kan i teorin lyckas båda.
- `/glomt` och `/inlogg/demo` är undantagna från CSRF.
- Lösenord trimmas från mellanslag.
- Ett inaktivt konto kan återställas.
- `/inlogg/kod/ny` gör den gamla koden ogiltig innan det nya mejlet har skickats.
- En lyckad inloggning nollställer aldrig spärrräknaren.
- Validering sker före behörighet på `/api/anvandare/{id}/kod` och `/roll` (400 i stället för 403).
- MCP: en gemensam nyckel för alla anropare. Hastighetsbegränsningen är global och används inte i alla verktyg.
- `LOCAL_LLM_URL` har ingen lista över tillåtna adresser.
- Avsändarens `Date` och `Message-ID` litas på vid uppladdning av `.eml`.

Serverfel och statuskoder:
- `/granskning` (revisorns stickprov) tappar handlingar från slutdatumet. Samma textjämförelse som i H2.
- Kontrollen "AI är upptagen" i IHP jämför lokal tid med en tidsstämpel som har tidszon.
- `backup.starta_jobb` hämtar det nya jobbets id med `SELECT MAX(id)`, vilket kan ge fel id om två jobb startas samtidigt.
- `/granskning?antal=abc` och `antal=-5` ger 500.
- `/sok?sida=` med ett jättetal ger 500 (`OverflowError`).
- `PUT /api/installningar` med trasig JSON ger 500.
- `POST /api/begaran/{id}/beslut` med JSON och `maskning_ids:["abc"]` ger 500.
- `/filer/{id}` för en makulerad handlings fil ger 500 (`FileNotFoundError`).
- `/api/handlingar/{id}/sekretess-status` med ett okänt id ger 500.
- Fel statuskoder för saker som inte finns: 204, 400 eller 403 där det borde vara 404 (sekretessförslag, brev.pdf, inga-handlingar).
- `"Tagg not found"` på engelska i `taggar_godkann`.

Arbetsflöden och innehåll:
- Mejladressen till registratorn (`huvudman_epost`) valideras inte.
- Rörelse och datumformat visar inget "Sparat"-kvitto (sidan laddas bara om).
- Fel felmeddelande för en för kort kod vid nytt programkonto.
- Hjälpguiden listar `/api/maskningar/{id}/godkann` som ett steg för en människa, men webbläsaren får 403 (strikt step-up).
- Det finns ingen länk till `/statistik/export`.
- Fliktiteln på den publika ärendesidan (`oppet_arende.html`) innehåller knappens HTML.
- CSV-exporterna markerar inte makulerade registreringar.
- `/api/sok` med bara mellanslag ger hela diariet.
- Bläddra visar inte oklassade handlingar.
- Idag säger att AI har föreslagit värden även när AI är avstängt.
- Regeln om före 2027 tillämpas inte vid registrering, bara vid första sparningen.
- PDF-kopian klarar inte emoji, och `fi` blir en ligatur i den utdragna texten.
- Dokumentationen nämner två vägar som inte finns: `/skapa/arende-lage` och `/api/skapa/ordna`.
- Dokumentationen säger att sök, handlingar, ärenden, filer och Bläddra bara är för registrator och beslutsfattare, men revisorn får avsiktligt läsa dem.
- Diagrametiketterna escapas inte i `diagram.py`. Etiketterna kommer inte från användare, och CSP stoppar skript, men de bör ändå escapas.

Utseende:
- Rubriken på IHP-sidan bryts mitt i ordet på mobil.
- Med standardavstånd för text (WCAG 1.4.12) klipps en listpunkt på handlingssidan vid 320 px.
- Klickytor: kryssrutor på 18 px och länkar på 19 px klarar WCAG 2.1 men skulle inte klara 2.2 (2.5.8).
- Pilen "›" sitter för tätt mot rubriken i begäran.
- Hjälpkorten i en rad har olika höjd.
- CSP tillåter `style-src 'unsafe-inline'`.

### Info

- Demoinloggning utan lösenord finns bara med `DIARIUM_DEMO=1` och ger annars 404. Det är avsiktligt. Kontrollera vid driftsättning att variabeln inte är satt.
- Inloggningsspärren gäller per adress och ligger i minnet. Den som känner till en adress kan avsiktligt låsa ute den i 15 minuter, och en omstart nollställer spärren.
- Kolumnen `maskning.beslut_id` skrivs och läses aldrig.
- Beroenden anges med `>=` och låses bara av `uv.lock`.

## Avvisade fynd

- **"Utloggningen tar inte bort kakan (SameSite=lax mot strict)."** Fel. Webbläsare skiljer kakor åt på namn, domän och sökväg, inte på SameSite. `Max-Age=0` tar bort kakan.
- **"XSS via `javascript&colon;` i wiki-Markdown (attr_list)."** Fel. Jag renderade själv: `&` blir `&amp;`, så webbläsaren ser texten `javascript&colon;...` och ingen JavaScript-länk. Rent `javascript:` tas bort.
- **"HÖG: demoinloggning utan lösenord."** Avsiktligt och bara med `DIARIUM_DEMO=1`. Flyttat till Info och till kontrollen vid driftsättning.
- **"Revisorn får 401 på `/api/logg/export`."** Fel i den lokala granskarens crawler. Med en levande session blir det 200.
- **Ingen SQL-injektion.** Alla SQL-satser som byggs med f-strängar använder fasta tabell- och kolumnnamn, och värdena skickas som parametrar.
- **Ingen öppen omdirigering.** Alla omdirigeringar går till fasta sökvägar.

## Det som är kontrollerat och fungerar

- **Behörighet.** Omkring 3 840 + 545 anrop från den lokala granskaren och 189 vägar från den externa granskaren, med alla roller och anonymt. Inga fel.
- **Säkerhetshuvuden.** CSP (`script-src 'self'`, `frame-ancestors 'none'`), `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy: same-origin` och `no-store`.
- **Kakor.** `token` har HttpOnly och SameSite=Strict. Secure sätts med `DIARIUM_HTTPS=1`.
- **Mejlinnehåll** escapas. Text-, HTML- och SVG-bilagor visas inte som HTML.
- **SMTP** kräver TLS med certifikatkontroll.
- **CSV-export** skyddar mot formelinjektion.
- **Begäran hela vägen.** Portal, tidsmål i arbetsdagar, fyra ögon, delegation, avgift (5 kr per sida, avslag gratis), byte till "hämtas" för sekretessmaterial, beslut som PDF, hämtlänk (3 nedladdningar, sedan 410), maskad PDF rastrerad utan textläcka, avslag ger bara beslutet, överklagande med rättidsprövning (helg flyttas fram), yttrande, paket, dom och obruten hashkedja.
- **Länkar.** 1 043 sidor med alla roller: ingen 5xx, alla sidor har `<title>` och `<h1>`, alla filer laddas och inga döda knappar.
- **AI avstängt.** Sidorna fungerar, och chatten svarar 503.
- **Helgdagar.** `svenska_helgdagar(2027)` stämmer (påskdagen 28/3, midsommarafton 25/6, alla helgons dag 6/11, julafton och nyårsafton).
- **Tillgänglighet.** På alla sidor finns `lang="sv"` och en enda `h1`, och rubriknivåerna hoppar inte. Fält har etiketter, kontroller har namn, bilder har `alt`, landmärken och hopplänk finns, och `:focus-visible` syns på varje tabbstopp. Det finns inga tangentbordsfällor. Alla 24 htmx-kvitton hamnar i `aria-live`, och felfält har `aria-invalid` och `aria-describedby`. `prefers-reduced-motion` respekteras, och 200 % zoom fungerar.

## Täckning per område

| Område | Granskare | Täckning |
|---|---|---|
| Inloggning och sessioner | beam (extern) | Hel. Kapplöpningar och full spärrtid är inte testade live. |
| Behörighet | longcat (extern) och Strata (lokal) | Hel, två gånger. |
| Inmatning | longcat | Hel. |
| Integrationer | longcat | Kod och delvis live. IMAP, MCP och promptinjektion är inte testade live (AI avstängt). |
| Länkar och sidor | Strata (lokal) | Hel, 1 043 sidor. |
| Handlingar | longcat och DeepSeek | Hel. |
| Begäran och överklagande | Strata (lokal) | Hel, från början till slut. |
| Administration | longcat | Hel. Återställning av riktig data och IMAP är inte testade. |
| Utseende | DeepSeek | Skärmbilder av alla huvudsidor i tre teman, på dator och mobil. Inte testat: htmx-lägen, utskrift och 200 % zoom. |
| Webbkod | longcat (extern, delvis) och Strata (lokal) | Felaktig inmatning på API-vägarna och jämförelse med dokumentationen. |
| Kärnkod | DeepSeek | `service`, `statistik`, `ihp`, `backup`, `sakerhetskopia`, `earkiv`, `intake`, `utlamning`. Kontrollerat i koden och med skript mot kopior av databasen. |
| Tillgänglighet | Strata (lokal), headless Chrome | 45 sidor i 3 teman: kontrast, omflöde vid 320 px, 200 % zoom, textavstånd, fokus med tangentbord, aria-live och rubriker. Inte testat: riktig skärmläsare. |

**Begränsning:** De kostnadsfria externa modellerna hade en gräns för antal anrop per konto, och gränsen slog till upprepade gånger under natten. Därför tog den lokala granskaren över flera områden. Alla 12 områden blev ändå granskade. Tillgängligheten granskades lokalt, men inte med en riktig skärmläsare.
