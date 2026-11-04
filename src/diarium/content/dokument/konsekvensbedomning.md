id: konsekvensbedomning
kategori: dokument
variabler: ["nodvandighet", "risk1_sannolikhet", "risk2_sannolikhet", "risk3_sannolikhet", "risk4_sannolikhet", "risk5_sannolikhet", "risk6_sannolikhet", "risk7_sannolikhet", "risk8_sannolikhet", "dso_yttrande", "slutsats", "ort", "datum", "underskrift_namn", "underskrift_roll", "version", "faststalld_datum", "faststalld_av", "tidigare_version"]
nar_anvands: Före driftstart och vid byte av AI-modell eller nya funktioner.
---

# Konsekvensbedömning avseende dataskydd (DPIA), stomme

## Syfte
Bedömer risker för de registrerade och vilka åtgärder som minskar dem.

## Lagstöd
- Artikel 35 dataskyddsförordningen.
- [Artikel 4 AI-förordningen](/wiki/ai-forordningen#a4): AI-kunnighet.

## Beskrivning av behandlingen
Se registerförteckningen. Särskilt: stora mängder uppgifter om barn, känsliga uppgifter och automatiserad analys med AI.

## Nödvändighet och proportionalitet
{{nodvandighet}}

## Risker
| Risk | Sannolikhet | Konsekvens | Åtgärd |
|---|---|---|---|
| AI-stödet missar sekretess och uppgift lämnas ut | {{risk1_sannolikhet}} | Hög | Människa prövar alltid före utlämnande; AI får inte lämna ut |
| Beskrivning i diariet avslöjar känslig uppgift | {{risk2_sannolikhet}} | Hög | Beskrivningsmallar, granskning, rättelse |
| Obehörig åtkomst | {{risk3_sannolikhet}} | Hög | Roller, personlig inloggning, loggning |
| Logg används för att spåra sökande eller meddelare | {{risk4_sannolikhet}} | Hög | Förbud i rutin, revisorns kontroll |
| Felaktig gallring | {{risk5_sannolikhet}} | Medel | Beslut krävs; ingen gallring före sju år; från 2029 gallringsbeslut |
| Modellbyte ändrar beteendet | {{risk6_sannolikhet}} | Medel | Ändringskontroll och test före byte |
| Uppgifter i ett elevärende når fel person | {{risk7_sannolikhet}} | Hög | Bara elevhälsan och rektorn ser elevärendena; varje visning loggas; huvudmannen och revisorn läser bara anonymiserade ärenden; mejl innehåller bara en länk |
| Var en elev med skyddade personuppgifter bor eller går röjs | {{risk8_sannolikhet}} | Hög | Markering på elevkortet; varning på varje sida om personen; bara den med delegation beslutar om utlämnande |

## Samråd
Dataskyddsombudets yttrande: {{dso_yttrande}}.

## Bedömning och beslut
{{slutsats}}

## Underskrifter
{{ort}} den {{datum}}

______________________
{{underskrift_namn}}, {{underskrift_roll}}

## Version
Version {{version}}, fastställd {{faststalld_datum}} av {{faststalld_av}}. Ersätter version {{tidigare_version}}.
