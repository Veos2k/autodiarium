id: osl-6
titel: Utlämnande och överklagande – 6 kap. OSL och förvaltningslagen
grupp: Allmänna handlingar
lagrum: ["OSL 6:1 b", "OSL 6:3", "OSL 6:4", "OSL 6:7", "OSL 6:8", "OSL 6:11", "FL 43", "FL 44", "FL 45", "FL 46"]
kalla_fil: ["docs/lagkallor/utdrag/osl-6-kap.md", "docs/lagkallor/utdrag/fl-overklagande.md"]
kalla_url: https://data.riksdagen.se/dokument/sfs-2009-400.text
senast_granskad: 
relaterade: ["tf-2-kap", "skollagen-29", "osl-23", "begrepp"]
---

# Utlämnande och överklagande – 6 kap. OSL och förvaltningslagen

> Den här sidan sammanfattar lagen för vårt arbete. Den är inte juridisk rådgivning. Lagtexten gäller alltid. Senast granskad av jurist: ej granskad.

## Kort sagt
6 kap. OSL säger vem som prövar en begäran, vad som kan överklagas och vart. Förvaltningslagen (FL) säger hur ett överklagande går till. Systemet skriver besvärshänvisningen åt dig.

## 6 kap. 1 b § – avgifter hos enskilda huvudmän {#p1b}
Från 2027-01-01 får regeringen bestämma hur mycket en enskild huvudman får ta betalt för kopior och för elektroniskt utlämnande. Beloppet står i systemets inställningar, aldrig i texter.

## 6 kap. 3 § – vem prövar en begäran {#p3}
Den anställda som ansvarar för handlingen prövar i första hand om den ska lämnas ut. I tveksamma fall ska hen låta huvudmannen pröva frågan, om det kan ske utan onödig fördröjning.

Huvudmannen ska pröva frågan om den anställda säger nej, eller lämnar ut med förbehåll, och sökanden begär det. **Sökanden ska få veta att hen kan begära huvudmannens prövning, och att det krävs ett skriftligt beslut för att kunna överklaga.**

**I systemet:** en registrator får lämna ut handlingar i sin helhet. Allt annat – maskning, delvis avslag och avslag – beslutas av en beslutsfattare med delegation. Beslutet blir ett skriftligt dokument med lagrum och besvärshänvisning.

## 6 kap. 4 § – uppgift ur en handling {#p4}
Vi ska på begäran lämna en uppgift ur en allmän handling, om den inte är sekretessbelagd eller om det skulle hindra arbetet. Det kan till exempel vara en fråga per telefon om ett datum.

## 6 kap. 7 § – vad kan överklagas {#p7}
Sökanden får överklaga ett beslut att inte lämna ut en handling, eller att lämna ut den med förbehåll. Ett beslut att lämna ut en handling kan sökanden inte överklaga.

## 6 kap. 8 § – till kammarrätten {#p8}
Besluten i 7 § överklagas till kammarrätten.

## 6 kap. 11 § – förvaltningslagen gäller {#p11}
När ett beslut av en huvudman enligt 2 kap. 3 a § överklagas, gäller 43–47 §§ förvaltningslagen. Så här går det till:

- **43 § FL:** överklagandet ska vara skriftligt. Det skickas till oss, inte direkt till domstolen. Det ska stå vilket beslut som överklagas och vilken ändring man vill ha.
- **44 § FL:** överklagandet ska ha kommit in till oss inom tre veckor från den dag sökanden fick del av beslutet.
- **45 § FL:** vi prövar om överklagandet kom in i tid. Kom det in för sent, avvisar vi det. Vi avvisar inte om förseningen beror på att vår besvärshänvisning var fel.
- **46 § FL:** om vi inte avvisar, skickar vi skyndsamt överklagandet och handlingarna i ärendet till kammarrätten.

**I systemet (45 §):** registratorn registrerar överklagandet. Det blir ett nytt ärende som hör ihop med ärendet med beslutet. Diariet räknar sista dag: tre veckor efter dagen då sökanden fick del av beslutet, och nästa arbetsdag om dagen är en helg eller helgdag. Kom överklagandet in för sent och var besvärshänvisningen rätt, avvisar den som får besluta det med ett beslut från mallen `beslut_avvisning_overklagande`. Var besvärshänvisningen fel eller saknades kryssar hen i det, och då erbjuder Diariet ingen avvisning. Ett beslut om avvisning kan själv överklagas [kontrollera med jurist].

**I systemet (46 §):** kom överklagandet in i tid, skriver den som får besluta skolans yttrande (mallen `yttrande_overklagande`) och gör ett paket: följebrev, överklagandet, yttrandet, beslutet och de maskade handlingarna. Original med sekretess följer aldrig med. Paketet sparas i överklagandets ärende, och ärendet visar Överlämnad till kammarrätten. Skolan skickar paketet skyndsamt. Diariet skickar inget själv. När kammarrätten har dömt registreras domen i samma ärende.

## Hur systemet hjälper till
- Varje beslut om avslag eller delvis avslag får en besvärshänvisning från mallen `besvarshanvisning`, med huvudmannens namn och adress från inställningarna.
- Beslutet sparas som allmän handling i ärendet.
- Ett överklagande registreras som ett nytt ärende med korshänvisning till ärendet med beslutet. Ärendena visar varandra under Hör ihop med.

## Vanliga frågor
**Sökanden anonym – hur får hen beslutet?**
Sökanden behöver inte säga vem hen är. Vi får fråga efter en kontaktuppgift för att kunna skicka beslutet. Se [Lättnadsreglerna](/wiki/skollagen-29).

**Kan ett beslut om avgift överklagas?**
[kontrollera med jurist]
