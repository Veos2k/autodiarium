id: konsekvensbedomning
kategori: dokument
variabler: ["huvudman", "organisationsnummer", "skolenheter", "kommun", "dataskyddsombud", "datum", "ai_modell", "dso_yttrande", "synpunkter", "ort", "underskrift_namn", "underskrift_roll", "version", "faststalld_datum", "faststalld_av", "tidigare_version"]
nar_anvands: Före driftstart. Ses över när risken ändras (artikel 35.11), till exempel vid ny AI-modell, ny funktion, ny molntjänst eller en incident, och enligt rutin en gång per år.
---

# Konsekvensbedömning avseende dataskydd (DPIA) för diariet och AI-stödet

| | |
|---|---|
| Personuppgiftsansvarig | {{huvudman}}, organisationsnummer {{organisationsnummer}} |
| Verksamhet | {{skolenheter}} i {{kommun}} |
| Dataskyddsombud | {{dataskyddsombud}} |
| Bedömningen gjord | {{datum}} |
| AI-modell som bedömningen gäller | {{ai_modell}} |

## 1. Sammanfattning
Diariet behandlar uppgifter om barn, känsliga uppgifter (till exempel om hälsa) och använder ett AI-stöd. Utan åtgärder
är risken för de registrerade hög. Därför görs den här bedömningen (artikel 35.1 dataskyddsförordningen).

Med de åtgärder som finns i diariet, och de åtgärder i avsnitt 8 som skolan själv ska genomföra, bedömer vi att den
risk som återstår inte är hög. Vi behöver därför inte samråda med Integritetsskyddsmyndigheten (IMY) i förväg
(artikel 36.1). Den slutsatsen gäller bara så länge åtgärderna i avsnitt 8 är genomförda.

## 2. Varför en konsekvensbedömning krävs
- Artikel 35.1: en behandling som sannolikt leder till hög risk, särskilt med ny teknik, ska bedömas innan den börjar.
- Behandlingen uppfyller flera av de kriterier som IMY och Europeiska dataskyddsstyrelsen (EDPB) använder (riktlinjerna
  WP 248 rev.01). Två eller fler kriterier betyder normalt att en bedömning krävs:
  - känsliga uppgifter och uppgifter av mycket personlig karaktär (elevhälsa, kränkande behandling, frånvaro);
  - uppgifter om personer i en utsatt ställning (barn och elever);
  - ny teknik (en språkmodell som föreslår beskrivning, sekretess och svar);
  - uppgifter från flera register förs samman (Google Workspace och en fil från InfoMentor).
- Undantaget i artikel 35.10 gäller inte. Lagstiftaren har bedömt skyldigheten att registrera allmänna handlingar,
  men inte skolans val av system eller AI-stöd.

## 3. Beskrivning av behandlingen (artikel 35.7 a)
Registerförteckningen för diariet beskriver varje behandling i detalj. Här är det viktigaste.

| Behandling | Ändamål | Registrerade | Uppgifter | Rättslig grund |
|---|---|---|---|---|
| Diarium och allmänna handlingar | Registrera eller hålla ordnat, sekretesspröva, lämna ut och bevara allmänna handlingar | Elever, vårdnadshavare, personal, sökande, leverantörer, andra | Namn, kontaktuppgifter, innehållet i handlingar, även känsliga uppgifter | Artikel 6.1 c och e: 2 kap. 3 a § OSL och 29 kap. 16–16 f §§ skollagen. Känsliga uppgifter: artikel 9.2 g och 3 kap. 3 § första stycket 1 och tredje stycket dataskyddslagen |
| Begäran om allmän handling och enligt GDPR | Pröva och svara i tid | Sökande (kan vara anonyma) | Kontaktuppgift, vad som begärs, beslut | Artikel 6.1 c |
| Elevärenden | Anmälan och utredning av kränkande behandling, frånvaro och elevhälsa | Elever, vårdnadshavare, personal, den som anmäler | Det som står i anmälan och ärendet, kön (bara statistik), om personen har skyddade personuppgifter (bara ja eller nej) | Artikel 6.1 c och e: 6 kap. 10 § och 7 kap. skollagen, elevhälsan i 2 kap. skollagen. Känsliga uppgifter: artikel 9.2 g och h, 3 kap. 3 och 5 §§ dataskyddslagen |
| Skolregistret | Koppla handlingar och ärenden till rätt person | Elever, personal, vårdnadshavare | Namn, e-post, klass, titel, mentor, telefon till vårdnadshavare | Artikel 6.1 c och e |
| Användare och logg | Inloggning, behörighet, spårbarhet (artikel 5.2) | Personal med konto | Namn, e-post, roll, vad som gjordes och när (loggen har inga namn) | Artikel 6.1 c och f |
| AI-stöd | Föreslå beskrivning, klassning, sekretess och svar; sortera anmälningar; svara på frågor i chatten | Alla ovan | Det som står i handlingen eller frågan | Samma som för behandlingen som AI-stödet hjälper till med |
| Säkerhetskopior | Kunna återställa efter ett haveri | Alla ovan | Hela diariet | Artikel 6.1 c och artikel 32 |

**Det som inte sparas:** personnummer, journaler från skolsköterska eller psykolog, sorten av skyddade personuppgifter
eller adressen, lösenord och koder i klartext.

**Var uppgifterna finns:** på skolans egen server. AI-modellen körs på skolans egen dator. Inga uppgifter skickas till en
AI-tjänst på internet. Uppgifter lämnar skolan bara på dessa sätt:
- **Säkerhetskopia i molnet** (om det är valt): krypterad innan den lämnar huset, med en nyckel som bara skolan har.
- **E-post** via skolans e-posttjänst: mejl från diariet innehåller bara antal och länkar, aldrig namn eller detaljer.
- **Utlämnande:** efter en människas sekretessprövning, maskerat där lagen kräver det.
- **Det öppna diariet på internet** (av från början): bara handlingar som en människa har granskat.
- **Webbsökning** (om den är på): söker bara efter skolans egna uppgifter, till exempel öppettider.

**Lagringstid:** enligt informationshanteringsplanen, och aldrig gallring tidigare än sju år (29 kap. 16 f § skollagen).
Säkerhetskopior tas bort efter det antal dagar som är valt (standard 90). Samtal med AI-assistenten om inlämnade filer
tas bort 90 dagar efter att de är klara. Inloggningar gäller högst tolv timmar.

## 4. Nödvändighet och proportionalitet (artikel 35.7 b)
- **Ändamålet är bestämt i lag.** Från 2027 ska huvudmannen registrera eller hålla ordnat sina allmänna handlingar,
  pröva sekretess och lämna ut handlingar (2 kap. 3 a § OSL, 29 kap. 16–16 f §§ skollagen). Skolan ska utreda
  kränkande behandling och frånvaro. Det går inte att göra utan personuppgifter.
- **Uppgiftsminimering (artikel 5.1 c).** Inga personnummer. Skyddade personuppgifter bara som ja eller nej. Kön bara
  för statistik. Diariets beskrivning skrivs utan namn. Loggen har inga namn.
- **AI-stödet är proportionerligt.** Det sparar tid i en uppgift med stor mängd handlingar och korta tidsfrister. Det
  körs lokalt, fattar inga beslut och kan inte lämna ut något. Artikel 22 är inte tillämplig, eftersom ingen
  person blir föremål för ett beslut som bara grundar sig på automatiserad behandling.
- **Mindre ingripande alternativ.** Ett diarium utan AI-stöd är möjligt, men ger större risk att en sekretessbelagd
  uppgift missas när många handlingar kommer in. Ett AI-stöd hos en molntjänst skulle innebära att uppgifter lämnar
  skolan. Vi har valt den lokala modellen för att den är minst ingripande.
- **De registrerades rättigheter.** Diariet har stöd för begäran om registerutdrag, rättelse, radering, begränsning och
  förlängning (artiklarna 12 och 15–18), med frister. Rätten till radering gäller inte allmänna handlingar som skolan
  måste bevara (artikel 17.3 b).
- **Information (artiklarna 13 och 14).** Den som lämnar in något, och de registrerade i skolregistret, ska få veta
  hur uppgifterna behandlas. Se avsnitt 8.
- **Personuppgiftsbiträden (artikel 28).** Tjänster för e-post, molnkopia och skolregistret (till exempel Google)
  kräver ett biträdesavtal. Diariet påminner om avtalet saknas.

## 5. Risker för de registrerade (artikel 35.7 c)
Sannolikhet och konsekvens bedöms som låg, medel eller hög. "Före" är utan skyddsåtgärder. "Efter" är med de åtgärder
som finns i diariet och i avsnitt 8.

| Nr | Risk | Konsekvens för den registrerade | Före | Åtgärder | Efter |
|---|---|---|---|---|---|
| 1 | AI-stödet missar en sekretessbelagd uppgift och den lämnas ut | Allvarlig skada, till exempel en elevs hälsa eller hemförhållanden blir kända | Hög | En människa prövar alltid före utlämnande; AI-stödet kan inte lämna ut; maskning och avslag bekräftas i ett extra steg; bara den med delegation beslutar | Låg |
| 2 | Diariets beskrivning avslöjar en känslig uppgift (diarieregistret är som regel offentligt) | Uppgiften blir känd för vem som helst | Medel | Beskrivningar utan namn; AI-förslaget granskas av en människa; rättelse görs med en ny uppgift och loggas | Låg |
| 3 | Någon i personalen ser uppgifter som den inte behöver | Intrång i den personliga integriteten | Medel | Roller; registratorn ser inte deltagarna i elevärenden; revisor och huvudman läser bara avslutade ärenden med utbytta namn; varje visning loggas | Låg |
| 4 | Intrång utifrån, eller en server eller säkerhetskopia stjäls | Stora mängder uppgifter om barn röjs | Hög | Personlig inloggning med en andra faktor; koder lagras som hash; sessioner upphör; strikt säkerhetspolicy i webbläsaren; tjänsterna körs med begränsade rättigheter; molnkopian är krypterad. Kryptering av serverns disk och kopian i huset, se avsnitt 8 | Medel tills avsnitt 8 är genomfört, sedan låg |
| 5 | Uppgifter i ett elevärende når fel person, till exempel via e-post | Allvarlig skada för eleven | Medel | Bara elevhälsan och rektorn ser elevärendena; mejl innehåller bara en länk; inloggning krävs | Låg |
| 6 | Var en elev med skyddade personuppgifter bor eller går röjs | Fara för liv och hälsa | Medel | Markering på elevkortet; varning på varje sida om personen; adressen sparas aldrig; bara den med delegation beslutar om utlämnande | Låg |
| 7 | AI-stödets förslag är fel och påverkar hur en anmälan hanteras | En elev får inte rätt hjälp i tid | Medel | Alla förslag granskas; AI-stödet fattar inga beslut; tidsfristerna syns på Idag. Inställningen att godkänna AI-förslag automatiskt ska vara av, se avsnitt 8 | Låg |
| 8 | Uppgifter förs över till ett land utanför EU/EES | Svårare att utöva sina rättigheter | Medel | AI-modellen körs lokalt; molnkopian krypteras innan den lämnar huset (EDPB:s rekommendationer 01/2020, användningsfall 1); biträdesavtal krävs | Låg |
| 9 | Loggar används för att ta reda på vem som har begärt en handling eller lämnat en uppgift | Brott mot efterforskningsförbudet och meddelarskyddet | Låg | Den som begär kan vara anonym; loggraderna har inga namn; revisorn kontrollerar; förbud i rutinen för begäran | Låg |
| 10 | Uppgifter sparas för länge eller gallras fel | Onödigt intrång, eller förlust av en handling som skulle bevaras | Medel | Gallring kräver styrelsens beslut och en person med delegation; inget gallras före sju år; gallringsstopp vid pågående begäran, överklagande och tillsyn; gallringen förs i en journal | Låg |
| 11 | En elev, vårdnadshavare eller anställd chattar med AI-assistenten utan att förstå det | Personen lämnar mer än den vill, eller litar för mycket på svaret | Medel | Assistentens meddelanden är märkta "(AI)"; den vet bara frågorna, aldrig ärendet; namn visas som [namn]; länken gäller i 14 dagar; begränsat antal frågor | Låg |
| 12 | En personuppgiftsincident upptäcks inte, eller anmäls för sent | Den registrerade kan inte skydda sig | Medel | Loggen har en hashkedja som visar ändringar i efterhand; incidenten registreras som ett ärende med en frist på 72 timmar (artikel 33) | Låg |
| 13 | En ny AI-modell beter sig annorlunda | Fler fel i förslagen | Medel | Modellens namn skrivs i loggen vid varje AI-åtgärd; nya modeller provas före byte; bedömningen ses över, se avsnitt 9 | Låg |
| 14 | Det öppna diariet visar personuppgifter på internet | Uppgifterna sprids och kan inte tas tillbaka | Hög | Av från början; bara granskade allmänna handlingar; uppgifter som omfattas av sekretess maskas; registratorn läser och godkänner varje fil innan den visas; avsändare och mottagare visas inte i listan; handlingar om en begäran visas aldrig | Medel när det är på. Slås på bara efter ett särskilt beslut, se avsnitt 8 |

## 6. Rättsliga frågor som dataskyddsombudet ska bekräfta
- **Uppgifter om lagöverträdelser (artikel 10).** En anmälan om kränkande behandling kan beskriva ett brott, till exempel
  misshandel. 3 kap. 8 § dataskyddslagen tillåter sådan behandling av myndigheter, och av andra när den behövs för att
  följa föreskrifter om arkiv. Dataskyddsombudet ska bekräfta stödet för huvudmannens behandling före 2029.
- **Sökningar på känsliga uppgifter.** När känsliga uppgifter behandlas bara med stöd av 3 kap. 3 § dataskyddslagen är
  det förbjudet att söka fram ett urval av personer grundat på känsliga uppgifter (andra stycket). Rutinen ska säga det.
- **AI-förordningen.** Skolan använder AI-stödet. Vår bedömning är att det inte är ett AI-system med hög risk enligt
  bilaga III punkt 3: det används inte för antagning, bedömning av elevers kunskaper, val av utbildningsnivå eller
  övervakning vid prov. Personalen ska ha tillräcklig AI-kunnighet (artikel 4). Den som chattar med assistenten ska
  få veta att det är en AI (artikel 50).

## 7. Samråd (artikel 35.2 och 35.9)
**Dataskyddsombudets råd:** {{dso_yttrande}}

**De registrerades synpunkter:** {{synpunkter}}

Om synpunkter inte har inhämtats ska skälet stå här. För elever och vårdnadshavare är det i regel lämpligt att fråga
till exempel elevrådet eller ett föräldraråd.

## 8. Åtgärder som skolan ska ha genomfört före driftstart (artikel 35.7 d)
1. Biträdesavtal är tecknat med varje tjänst som behandlar uppgifter åt skolan: e-post, molnkopia och skolregistret.
2. Serverns disk och disken med kopian i huset är krypterade.
3. Servern har en hemlig nyckel för inloggningskoderna (`DIARIUM_KOD_NYCKEL`).
4. Inställningen att godkänna AI-förslag automatiskt är av.
5. Det öppna diariet är av, om inte styrelsen har beslutat något annat efter dataskyddsombudets råd.
6. AI-modellen körs på en dator som skolan kontrollerar, i skolans nät. Ska en AI-tjänst utanför skolan användas krävs en
   ny bedömning och ett biträdesavtal först.
7. Personalen som använder diariet har fått utbildning i diariet, sekretess och AI-stödet (artikel 4 AI-förordningen).
8. Informationen till elever, vårdnadshavare och personal om hur personuppgifter behandlas är uppdaterad (artiklarna 13
   och 14).
9. En återställning från säkerhetskopian har provats.
10. Registerförteckningen och informationshanteringsplanen är fastställda.

## 9. Översyn
Bedömningen ska ses över när risken ändras (artikel 35.11). Lagen anger ingen fast tid. Den ska alltid ses över när
något av detta händer:
- en ny AI-modell, eller AI-modellen flyttas till en annan dator;
- en ny funktion eller ett nytt sätt att ta emot handlingar;
- en ny molntjänst eller ett nytt biträde;
- det öppna diariet slås på;
- en personuppgiftsincident;
- nya regler, till exempel när tryckfrihetsförordningen gäller fullt ut för oss från 2029, eller nya råd från IMY.

Utöver det ser styrelsen över bedömningen en gång per år. Det är vår rutin, inte ett krav i lagen. Diariet påminner i
Kalendariet ett år efter att bedömningen registrerades.

## 10. Slutsats
Behandlingen får börja när åtgärderna i avsnitt 8 är genomförda. Den risk som återstår är inte hög. Något förhandssamråd
med IMY behövs inte. Om en risk i avsnitt 5 bedöms som hög efter åtgärder ska skolan samråda med IMY innan behandlingen
börjar (artikel 36.1).

## Underskrifter
{{ort}} den {{datum}}

______________________
{{underskrift_namn}}, {{underskrift_roll}}

## Version
Version {{version}}, fastställd {{faststalld_datum}} av {{faststalld_av}}. Ersätter version {{tidigare_version}}.
