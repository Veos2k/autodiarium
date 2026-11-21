id: delegationsordning
kategori: dokument
variabler: ["beslutsfattare_namn", "delegationsbeslut_ref", "ersattare_namn", "registrator_namn", "dataskyddsombud", "ort", "datum", "underskrift_namn", "underskrift_roll", "version", "faststalld_datum", "faststalld_av", "tidigare_version"]
nar_anvands: Bilaga till styrelsebeslutet. Uppdateras när roller eller personer ändras.
---

# Delegationsordning för allmänna handlingar

## Syfte
Visar vem som får besluta i varje ärendetyp, och vem som ersätter.

## Lagstöd
Se styrelsebeslut om delegationsordning. Lagrum per ärendetyp i tabellen.

## Delegationer
| Ärendetyp | Delegat | Ersättare | Lagstöd |
|---|---|---|---|
| Utlämnande utan sekretess | Registrator | Beslutsfattare | 2 kap. TF |
| Utlämnande med maskning (delvis avslag) | Beslutsfattare | Ersättande beslutsfattare | 6 kap. 7 § OSL |
| Avslag på begäran om allmän handling | Beslutsfattare | Ersättande beslutsfattare | 6 kap. 7 § OSL |
| Avgift för kopior | Registrator | Beslutsfattare | 6 kap. 1 b § OSL |
| Prövning av att överklagande kommit in i tid | Beslutsfattare | Ersättande beslutsfattare | 45 § förvaltningslagen |
| Gallring | Beslutsfattare | Styrelsens ordförande | 29 kap. 16 f § skollagen / arkivlagen |
| Godkännande av rättelse i diariet | Registrator | Systemadministratör (rollen Systemadmin i Autodiarium) | – |
| Fastställande av beskrivning (16 e §) | Styrelsen | – | 29 kap. 16 e § skollagen |
| Fastställande av informationshanteringsplan | Styrelsen | – | 29 kap. 16 e–16 f §§ skollagen, från 2029 arkivlagen 6 § |
| Fastställande av AI-manualens version | Beslutsfattare | Styrelsen | – |
| Svar på GDPR-begäran | Registrator / Beslutsfattare (i samråd med dataskyddsombudet) | Ersättande beslutsfattare | artikel 12 och 15 dataskyddsförordningen |
| Anmälan av personuppgiftsincident till IMY | Beslutsfattare (i samråd med dataskyddsombudet) | Styrelsens ordförande | artikel 33 dataskyddsförordningen |

## Namngivna delegater
- Beslutsfattare: {{beslutsfattare_namn}}, delegationsbeslut {{delegationsbeslut_ref}}
- Ersättande beslutsfattare: {{ersattare_namn}}
- Registrator: {{registrator_namn}}
- Dataskyddsombud: {{dataskyddsombud}}

## Regler
- Delegaten får alltid lämna över ett ärende till styrelsen om det är principiellt viktigt.
- Den som är jävig får inte besluta. Då beslutar ersättaren.
- Beslut som fattas med delegation anmäls till styrelsen.
- AI-stödet har ingen delegation.

## Underskrifter
{{ort}} den {{datum}}

______________________
{{underskrift_namn}}, {{underskrift_roll}}

## Version
Version {{version}}, fastställd {{faststalld_datum}} av {{faststalld_av}}. Ersätter version {{tidigare_version}}.
