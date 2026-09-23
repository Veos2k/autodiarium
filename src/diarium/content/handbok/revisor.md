# Handbok för revisor och dataskyddsombud

Den här handboken är för dig som har rollen REVISOR. Du granskar att systemet används rätt och att personuppgifter behandlas lagligt. Du kan läsa loggen men inte ändra något.

## Vad loggen innehåller
Varje händelse i systemet loggas: vem eller vad som gjorde något (människa, AI-stödet eller systemet), vad som ändrades, före och efter, och när. Det gäller också varje anrop som AI-stödet gör till systemet.

Loggen går inte att ändra eller radera. Varje rad innehåller en kontrollsumma (hash) som bygger på föregående rad. Om någon ändrar en gammal rad går kedjan sönder, och det syns vid verifiering.

## Exportera loggen
Hämta loggen som CSV via `GET /api/logg/export`. Öppna den i ett kalkylprogram. Spara exporten på ett säkert ställe: loggen innehåller personuppgifter och kan innehålla uppgifter som omfattas av sekretess.

## Verifiera kedjan
Verifiera via `GET /api/logg/verifiera` eller kommandot `diarium-verifiera`. Svaret visar antal rader och om kedjan är hel.
- **Hel kedja:** inget har ändrats i efterhand.
- **Bruten kedja:** skriv ned radnumret, kontakta systemadministratören och styrelsen samma dag. Behandla det som en möjlig säkerhetsincident.

Verifiera minst en gång i månaden och alltid efter återläsning av säkerhetskopia.

## Förbud att spåra källor
Du får aldrig använda loggen för att ta reda på vem som har lämnat uppgifter till media eller vem som har begärt ut handlingar. Huvudmannen får inte efterforska meddelare (13 kap. 2 § OSL) och inte heller den som begär en handling, mer än vad som behövs för sekretessprövningen (29 kap. 16 c § skollagen). Det gäller också dig. Om någon ber dig om en sådan sökning: säg nej och dokumentera frågan.

## Kontroller enligt dataskyddsförordningen
Gå igenom detta minst en gång per termin:
- [ ] **Registerförteckningen** (artikel 30) stämmer med hur systemet faktiskt används.
- [ ] **Konsekvensbedömningen** (artikel 35) är uppdaterad efter byte av AI-modell eller nya funktioner.
- [ ] **GDPR-begäran** har besvarats inom en månad, eller förlängts med skäl (artikel 12.3).
- [ ] **Behörigheter:** bara de som behöver en roll har den. Avslutade anställningar har tagits bort.
- [ ] **Personuppgiftsincidenter** har bedömts och vid behov anmälts till IMY inom 72 timmar (artikel 33).
- [ ] **Gallring** har skett enligt beslut, och ingenting har gallrats utan beslut.
- [ ] **AI-stödet** har inte fattat beslut eller lämnat ut något. Sök i loggen efter händelser där aktören är AI.
- [ ] **Personuppgiftsbiträden** för drift och säkerhetskopior har giltiga avtal.

## Offentlighet och dataskydd
Allmänna handlingar får inte raderas bara för att någon begär radering enligt dataskyddsförordningen. Rätten till radering gäller inte när vi måste bevara uppgiften enligt lag (artikel 17.3 b). Kontrollera att sådana avslag har motiverats rätt i mallen `gdpr_radering_avslag`.

## Rapportera
Skriv en kort rapport efter varje granskning: vad du kontrollerade, vad du hittade och vad som behöver åtgärdas. Rapporten diarieförs.
