id: registerforteckning
kategori: dokument
variabler: ["huvudman", "dataskyddsombud", "ai_modell", "ort", "datum", "underskrift_namn", "underskrift_roll", "version", "faststalld_datum", "faststalld_av", "tidigare_version"]
nar_anvands: Utkast till den del av registerförteckningen som gäller diariet och AI-stödet.
---

# Registerförteckning för diariet (utkast, artikel 30)

## Syfte
Dokumenterar behandlingen av personuppgifter i diariet.

## Lagstöd
- Artikel 30 dataskyddsförordningen.

## Behandling: diarium och allmänna handlingar
- **Personuppgiftsansvarig:** {{huvudman}}. Dataskyddsombud: {{dataskyddsombud}}.
- **Ändamål:** registrera eller ordna, sekretesspröva, lämna ut och bevara allmänna handlingar.
- **Rättslig grund:** rättslig förpliktelse och uppgift av allmänt intresse (artikel 6.1 c och e).
- **Registrerade:** barn, elever, vårdnadshavare, personal, sökande, leverantörer och andra.
- **Uppgifter:** namn, kontaktuppgifter och innehåll i handlingar, inklusive känsliga uppgifter.
- **Mottagare:** behöriga anställda; allmänheten efter sekretessprövning; myndigheter enligt lag; personuppgiftsbiträden.
- **Överföring till tredje land:** ingen i diariet självt. För säkerhetskopiorna, se nedan.
- **Lagringstid:** enligt informationshanteringsplanen.
- **Säkerhet:** personlig inloggning (med en kod från e-posten när någon loggar in med lösenord), roller, bekräftelse vid beslut, loggning med hashkedja, krypterade säkerhetskopior. Inga personnummer sparas.

## Behandling: elevärenden och skolregistret
- **Ändamål:** ta emot anmälningar och arbeta med elevärenden om kränkande behandling, elevhälsa och frånvaro, anmäla till huvudmannen, och ta fram statistik över ärendena.
- **Rättslig grund:** rättslig förpliktelse och uppgift av allmänt intresse (artikel 6.1 c och e), med stöd av skollagen (bland annat 6 kap. 10 och 10 a §§, elevhälsan i 2 kap., 3 kap. och 7 kap.). Känsliga uppgifter, till exempel om hälsa, behandlas för att det behövs av hänsyn till ett viktigt allmänt intresse (artikel 9.2 g) och för att ge elevhälsa (artikel 9.2 h), med de skyddsåtgärder som står under Säkerhet.
- **Registrerade:** elever, vårdnadshavare, personal och den som anmäler.
- **Uppgifter:** namn, e-post, klass, titel, mentor, vårdnadshavare och deras telefon, elevens kön (bara för statistiken), om personen har skyddade personuppgifter (bara ja eller nej, aldrig sorten eller adressen), och det som står i anmälan och ärendet. Det kan vara känsliga uppgifter. Journaler från skolsköterskan eller psykologen finns inte i diariet.
- **Varifrån:** Google Workspace (elever, personal och mentorer), en fil från InfoMentor (vårdnadshavare) och personalen.
- **Mottagare:** elevhälsan och rektorn. Huvudmannen får anmälan utan namn. Huvudmannen och revisorn kan läsa ett avslutat ärende först när namnen är utbytta. Registratorn ser ärendets nummer, rubrik och handlingar, men inte deltagarna.
- **Lagringstid:** enligt informationshanteringsplanen. För den som har slutat visas kontaktuppgifterna inte när inget elevärende är öppet. Namn och klass, och kontaktuppgifter, vårdnadshavare, mentor och kön, tas bort när tiden i planen har gått ut, räknat från dagen personen slutade. Den som är med i ett ärende som finns kvar har kvar namn och senaste klass. Klasslistorna för varje läsår bevaras.
- **Säkerhet:** varje visning av ett elevärende eller ett elevkort loggas. Mejl från diariet innehåller bara en länk.

## Behandling: säkerhetskopior
- **Ändamål:** kunna återställa diariet efter ett haveri. Kopiorna används inte för något annat och är inte allmänna handlingar.
- **Var:** en kopia på en annan disk i huset (okrypterad, bara systemadministratören når den) och, om det är valt, en krypterad kopia hos en molntjänst.
- **Personuppgiftsbiträde:** molntjänsten (till exempel Google, med Google Workspace och Googles villkor för personuppgiftsbiträden). Aldrig ett privat konto.
- **Överföring till tredje land:** kopian hos molntjänsten kan nås från ett land utanför EU/EES. Skyddet är kryptering innan kopian lämnar huset, med en nyckel som bara huvudmannen har (EDPB:s rekommendationer 01/2020, användningsfall 1).
- **Lagringstid:** kopior tas bort efter det antal dagar som är valt på sidan Säkerhetskopia (standard 90 dagar), både i huset och hos molntjänsten.
- **Loggning:** varje kopia, uppladdning, provläsning, export, nedladdning och återställning loggas.

## Behandling: AI-stöd
- **Ändamål:** föreslå beskrivning, klassning, taggar, sekretess och svar, och skicka larm. I elevärendena: sortera anmälningar, fylla i formulären med det som redan står i ärendet, och formulera om text.
- **Var:** lokal modell på egen server; inga uppgifter lämnar huvudmannen. Webbsökningen (om den är på) söker bara efter skolans egna uppgifter, till exempel öppettider.
- **Modell och version:** {{ai_modell}}.
- **Mänsklig kontroll:** alla förslag granskas; AI-stödet fattar inga beslut.

## Underskrifter
{{ort}} den {{datum}}

______________________
{{underskrift_namn}}, {{underskrift_roll}}

## Version
Version {{version}}, fastställd {{faststalld_datum}} av {{faststalld_av}}. Ersätter version {{tidigare_version}}.
