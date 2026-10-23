# SS12000: vårdnadshavare från elevregistret (design, 2026-10-23)

Status: **design, inget byggt** (utom flaggan för skyddade personuppgifter, 2026-10-23). Inga uppgifter för att logga in mot ett SS12000-API finns än, så inget kan provas mot
en riktig leverantör. Det här dokumentet beskriver hur det ska byggas när uppgifterna finns.

## Varför
Vårdnadshavare finns inte i Google Workspace. I dag kommer de på två sätt (se `infomentor.py`, `db.py` tabellerna
`person` och `person_vardnadshavare`):
- `INFOMENTOR`: registratorn laddar upp InfoMentors klasslista (CSV eller Excel). Länkarna byggs om vid varje import.
- `MANUELL`: läggs till för hand på Elevkortet. Rörs aldrig av en import.

Filen blir inaktuell så fort någon flyttar eller byter vårdnadshavare, och någon måste komma ihåg att ladda upp den.
SS12000 är den svenska standarden för att hämta elever, personal, grupper och **ansvarsförhållanden** från ett
elevregister (planen för EHT, `2026-10-21_eht.md`: "SS12000 är nästa steg").

## Vad SS12000 ger
SS 12000:2020 (korr 1:2022; 2024 års utgåva ändrade inte API:et). Uppgifterna nedan är hämtade ur leverantörernas
dokumentation (bland annat Meitners SS12000-API och Sambruks EGIL-profil) och **ska kontrolleras mot den leverantör
skolan har** innan något byggs.

- `GET /persons/{id}` och `GET /persons` (med sidor): `givenName`, `familyName`, `emails`, `phoneNumbers`,
  `addresses`, `civicNo`, `securityMarking` och `responsibles`.
- `responsibles`: elevens "vårdnadshavare eller motsvarande relationer så som familjehemsförälder". Varje post har
  `relationType` och `person` (en referens). Värdena för `relationType` är enligt EGIL-profilen
  **Vårdnadshavare** och **Annan ansvarig vuxen**.
- `expand=responsibleFor` på vårdnadshavaren ger åt andra hållet: vilka barn personen ansvarar för.
- `securityMarking`: **Ingen**, **Sekretessmarkering** eller **Skyddad folkbokföring** (från folkbokföringen).
- `meta.modified` på varje objekt, och `GET /deletedEntities` för det som har tagits bort: det räcker för att bara hämta
  det som har ändrats.
- Inloggning: OAuth 2.0 (klientuppgifter) eller ömsesidig TLS enligt Skolfederationen. Det beror på leverantören.

## Så här byggs det
En ny modul `ss12000.py`, byggd som `skolregister.py` (Google): hämta allt först, skriv sedan i **en** transaktion, och
logga bara antal, aldrig namn.

1. **Inställningar** (Inställningar → Skolregister, bara SYSADMIN): API-adress, token-adress, klient-id och
   klienthemlighet. Klienthemligheten läggs i `db.HEMLIGA_INSTALLNINGAR`, så att den aldrig hamnar i loggen.
   Knappen "Hämta nu" och tiden för senaste hämtningen, som för Google.
2. **Hämtning**: alla elever på skolenheten med `responsibles`, och de personer som `responsibles` pekar på.
   Hämtningen körs varje natt (schematråden i `api._starta_schema`) och med knappen. Steg 2 kan bara hämta det som har
   ändrats (`meta.modified`, `deletedEntities`). Den första versionen hämtar allt: skolan har några hundra elever.
3. **Koppla eleven**: eleven finns redan i registret från Google. Kopplingen görs på e-postadressen (`emails` eller
   `eduPersonPrincipalNames` mot `person.epost`). Om det inte går görs den på för- och efternamn plus klass, och bara
   om exakt en person passar, som i EHT-planen. Annars kopplas ingen, och Inställningar visar antalet elever som inte
   gick att koppla. Inga namn visas där.
4. **Spara vårdnadshavaren**: `person` med `typ = 'VARDNADSHAVARE'`, `kalla = 'SS12000'`, `extern_id` = SS12000-id.
   Bara namn, e-post och telefon sparas (telefon: användaren 2026-10-23). **Personnummer och adress sparas inte.** Det följer beslutet att diariet
   inte hanterar personnummer, och det minskar skadan om databasen läcker.
5. **Länken**: `person_vardnadshavare` med `kalla = 'SS12000'`. En ny kolumn `relation` (`VARDNADSHAVARE` eller
   `ANNAN_ANSVARIG`) läggs till i `db._nya_kolumner`. SS12000-länkarna byggs om vid varje hämtning. `MANUELL`
   rörs aldrig. När SS12000 är påslaget ersätter det `INFOMENTOR`: importen av filen döljs, och de gamla
   INFOMENTOR-länkarna tas bort vid första lyckade hämtningen.
6. **Borttagna**: en vårdnadshavare som inte längre finns i SS12000 blir inaktiv (`aktiv = 0`), som i Google och
   InfoMentor. Raden finns kvar eftersom den hör till ärendenas historik. Deltagare som redan finns i ett ärende
   ändras inte.

## Skyddade personuppgifter
`securityMarking` är den enda uppgiften i SS12000 som påverkar sekretessen direkt (OSL 21:3 och 21:3 a).

**Beslut av användaren 2026-10-23** (byggt redan, utan SS12000: `person.skydd`, se `docs/reference/roles.md`):

- En tyst flagga på personen, `person.skydd`: bara ja eller nej. Varken sorten (sekretessmarkering eller skyddad
  folkbokföring), skälet eller adressen sparas. Hämtningen sätter flaggan när `securityMarking` inte är `Ingen`, för
  eleven och för vårdnadshavaren. Elevhälsan och rektorn kan också sätta den för hand på Elevkortet.
- Har vårdnadshavaren skydd sparas inte heller hens telefon och e-post från SS12000.
- Skyddad identitet (fingerade personuppgifter) märks fortfarande aldrig ut (beslut 2026-10-21): personen har redan
  nya uppgifter, och en markering skulle peka ut hen.
- Vad flaggan gör av sig själv: varning med lagrummen på begäran och beslut, bara den som har delegation beslutar om
  utlämnandet, handlingen syns inte i det öppna diariet utan ett beslut, inga vårdnadshavare föreslås automatiskt,
  och AI-stödet får bara veta att skydd finns.
- Vem ser flaggan: registratorn när en begäran eller ett beslut gäller personen, rektorn, elevhälsan (Autodiarium blir
  deras journalsystem, och kuratorn har inget annat system) och systemadministratören (ser allt, för att kunna hjälpa
  andra). Aldrig revisorn eller chatten.
- Hämtningen tar aldrig bort en flagga som en människa har satt. Försvinner markeringen i SS12000, visas det för
  rektorn, som tar bort flaggan själv.

## Dataskydd
- Rättslig grund: skolans uppgift enligt skollagen (allmänt intresse och rättslig förpliktelse). Huvudmannen ska
  bekräfta det i sin registerförteckning.
- Bara det som behövs: namn, e-post, telefon och relation. Inga adresser och inga personnummer.
- Personuppgiftsbiträdesavtal: leverantören av SS12000-API:et är redan skolans biträde för elevregistret. Diariet
  hämtar bara läsbart.
- Gallring: vårdnadshavare som är inaktiva och inte är deltagare i något ärende tas bort efter samma tid som eleven.
  I dag finns ingen gallring av `person`. Det är ett eget steg, för både Google och InfoMentor.

## Tester (när det byggs)
- `tests/test_ss12000.py` med `httpx.MockTransport`, som Google-testerna i `test_skolregister.py`. Ingen riktig
  leverantör anropas.
- Hämtningen är allt eller inget: ett fel på sidan 2 ändrar ingenting.
- `MANUELL` rörs inte. `INFOMENTOR` ersätts. En borttagen vårdnadshavare blir inaktiv.
- Inget personnummer och ingen adress sparas: kontrollera alla kolumner efter en hämtning med `civicNo` och
  `addresses` i svaret.
- Klienthemligheten syns aldrig i loggen eller på sidan (T1 över HTTP, och T3: bara SYSADMIN når inställningarna).
- Elever som inte går att koppla visas som ett antal, utan namn.

## Svar från användaren 2026-10-23
1. **Källan är InfoMentor.** Skolan har Google Workspace for Education, och Google får elever och klasser
   synkade från InfoMentor. InfoMentor har de fullständiga uppgifterna, också alla vårdnadshavare. Därför hämtas
   vårdnadshavarna från InfoMentor, inte från Google.
2. **Annan ansvarig vuxen** (till exempel familjehemsförälder) **ska föreslås**, se nedan.
3. **Telefonnummer sparas**, och de synkas från InfoMentor.

### Väg in från InfoMentor, i den här ordningen
InfoMentor ägs av IST. Jag har inte kunnat bekräfta att InfoMentor erbjuder SS12000-API:et till en huvudman
(**osäkert**: det finns ingen öppen dokumentation, och tredjepartsprojekt skriver att InfoMentor saknar ett publikt
API). Fråga därför IST/InfoMentor-supporten först.

1. **SS12000-API från InfoMentor (bäst).** Om IST erbjuder det: hämtningen ovan, varje natt. SS12000 har också
   prenumerationer (`/subscriptions`, webhooks): InfoMentor anropar Autodiarium när något ändras. Skolverket använder
   samma mekanism för de digitala nationella proven. Då kommer en flytt eller en ny vårdnadshavare in inom minuter, inte
   nästa natt. Autodiarium tar emot anropet på en egen väg, kontrollerar det och hämtar sedan ändringarna med
   `meta.modified`. Webhooken innehåller aldrig själva uppgifterna.
2. **Schemalagd exportfil (om API saknas).** InfoMentor kan exportera klasslistor med vårdnadshavare (den fil som
   `infomentor.py` redan läser). Om IST kan lägga exporten automatiskt på en plats (SFTP eller en delad mapp), läser
   Autodiarium filen själv, som inlämningsmapparna (`watch.py`, `kallor.py`). Ingen behöver komma ihåg att ladda upp den.
   Samma regler som för SS12000: `MANUELL` rörs aldrig, och personnummer och adress sparas inte.
3. **Uppladdning för hand (finns redan).** Registratorn laddar upp filen under Inställningar → Skolregister.

Frågor till IST/InfoMentor: (a) Erbjuder ni SS12000 API till huvudmannen, och med prenumerationer (webhooks)?
(b) Kommer `securityMarking` och `responsibles` med `relationType` med? (c) Om inte: kan exporten av klasslistor med
vårdnadshavare schemaläggas till SFTP?

### Annan ansvarig vuxen
Skäl att föreslå hen: det är familjehemmet eller boendet som har kontakt med skolan varje dag, och de behöver veta
till exempel om en olycka eller frånvaro. Men en annan ansvarig vuxen är **inte vårdnadshavare**. Hen har inte
vårdnadshavarens rätt till uppgifter om barnet (12 kap. 3 § OSL gäller vårdnadshavaren). Därför:

- Hen sparas med `relation = 'ANNAN_ANSVARIG'` och visas på Elevkortet med den rollen, skild från vårdnadshavarna.
- Hen föreslås som deltagare i elevens ärenden med rollen "Annan ansvarig vuxen", inte "Vårdnadshavare".
- När något ska skickas till hen visar sidan: "Inte vårdnadshavare. Pröva sekretessen som mot en utomstående, eller
  fråga vårdnadshavaren om samtycke." Ett svar enligt GDPR eller ett beslut till vårdnadshavaren skickas aldrig till hen
  automatiskt.
- Har eleven skyddade personuppgifter föreslås ingen, varken vårdnadshavare eller annan ansvarig vuxen.

## Öppna frågor till användaren
Alla fyra är besvarade (se ovan). Kvar: svaret från IST/InfoMentor om API, prenumerationer och schemalagd export.

## Ordning när det byggs
1. Inställningar och hämtning av elever med vårdnadshavare (allt), koppling och länkar, och tester: cirka en dag.
2. Ändringshämtning med `meta.modified` och `deletedEntities`, efter mätning (behövs troligen inte).
3. Gallring av `person` (eget beslut).
