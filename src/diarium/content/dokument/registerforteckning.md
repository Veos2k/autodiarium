id: registerforteckning
kategori: dokument
variabler: ["huvudman", "kontaktperson_dso", "ai_modell", "ort", "datum", "underskrift_namn", "underskrift_roll", "version", "faststalld_datum", "faststalld_av", "tidigare_version"]
nar_anvands: Utkast till den del av registerförteckningen som gäller diariet och AI-stödet.
---

# Registerförteckning för diariet (utkast, artikel 30)

> Mall. Granskas av jurist innan den används första gången.

## Syfte
Dokumenterar behandlingen av personuppgifter i diariet.

## Lagstöd
- Artikel 30 dataskyddsförordningen.

## Behandling: diarium och allmänna handlingar
- **Personuppgiftsansvarig:** {{huvudman}}. Dataskyddsombud: {{kontaktperson_dso}}.
- **Ändamål:** registrera eller ordna, sekretesspröva, lämna ut och bevara allmänna handlingar.
- **Rättslig grund:** rättslig förpliktelse och uppgift av allmänt intresse (artikel 6.1 c och e).
- **Registrerade:** barn, elever, vårdnadshavare, personal, sökande, leverantörer och andra.
- **Uppgifter:** namn, kontaktuppgifter och innehåll i handlingar, inklusive känsliga uppgifter.
- **Mottagare:** behöriga anställda; allmänheten efter sekretessprövning; myndigheter enligt lag; personuppgiftsbiträden.
- **Överföring till tredje land:** ingen i diariet självt. För säkerhetskopiorna, se nedan.
- **Lagringstid:** enligt informationshanteringsplanen.
- **Säkerhet:** personlig inloggning, roller, bekräftelse vid beslut, loggning med hashkedja, krypterade säkerhetskopior.

## Behandling: säkerhetskopior
- **Ändamål:** kunna återställa diariet efter ett haveri. Kopiorna används inte för något annat och är inte allmänna handlingar.
- **Var:** en kopia på en annan disk i huset (okrypterad, bara systemadministratören når den) och, om det är valt, en krypterad kopia hos en molntjänst.
- **Personuppgiftsbiträde:** molntjänsten (till exempel Google, med Google Workspace och Googles villkor för personuppgiftsbiträden). Aldrig ett privat konto.
- **Överföring till tredje land:** kopian hos molntjänsten kan nås från ett land utanför EU/EES. Skyddet är kryptering innan kopian lämnar huset, med en nyckel som bara huvudmannen har (EDPB:s rekommendationer 01/2020, användningsfall 1).
- **Lagringstid:** kopior tas bort efter det antal dagar som är valt på sidan Säkerhetskopia (standard 90 dagar), både i huset och hos molntjänsten.
- **Loggning:** varje kopia, uppladdning, provläsning, export, nedladdning och återställning loggas.

## Behandling: AI-stöd
- **Ändamål:** föreslå beskrivning, klassning, taggar, sekretess och svar, och skicka larm.
- **Var:** lokal modell på egen server; inga uppgifter lämnar huvudmannen.
- **Modell och version:** {{ai_modell}}.
- **Mänsklig kontroll:** alla förslag granskas; AI-stödet fattar inga beslut.

## Underskrifter
{{ort}} den {{datum}}

______________________
{{underskrift_namn}}, {{underskrift_roll}}

## Version
Version {{version}}, fastställd {{faststalld_datum}} av {{faststalld_av}}. Ersätter version {{tidigare_version}}.
