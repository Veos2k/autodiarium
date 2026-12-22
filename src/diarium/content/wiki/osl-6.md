id: osl-6
titel: Utlämnande och överklagande – 6 kap. OSL och förvaltningslagen
grupp: Allmänna handlingar
lagrum: ["OSL 6:1 b", "OSL 6:3", "OSL 6:4", "OSL 6:7", "OSL 6:8", "OSL 6:11", "FL 43", "FL 44", "FL 45", "FL 46", "FL 47"]
kalla_fil: ["docs/lagkallor/utdrag/osl-6-kap.md", "docs/lagkallor/utdrag/fl-overklagande.md", "docs/lagkallor/utdrag/tf-2-kap.md"]
kalla_url: https://data.riksdagen.se/dokument/sfs-2009-400.text
senast_granskad: 
relaterade: ["tf-2-kap", "skollagen-29", "osl-23", "begrepp"]
---

# Utlämnande och överklagande – 6 kap. OSL och förvaltningslagen

> Den här sidan sammanfattar lagen för vårt arbete. Den är inte juridisk rådgivning. Lagtexten gäller alltid.

## Kort sagt
6 kap. OSL säger vem som prövar en begäran, vad som kan överklagas och vart. Förvaltningslagen (FL) säger hur ett överklagande går till. Systemet skriver besvärshänvisningen åt dig.

## 6 kap. 1 b § – avgifter hos enskilda huvudmän {#p1b}
Från 2027-01-01 regleras avgifter för kopior, avskrifter och elektroniskt utlämnande hos enskilda huvudmän av **förordning (2026:1760)** (meddelad med stöd av 6 kap. 1 b § OSL), som hänvisar till 15–17 och 19 §§ avgiftsförordningen (1992:191) samt självkostnad för fysiskt lagringsmedium. Beloppen står i systemets inställningar, aldrig hårdkodade i texter.

## 6 kap. 3 § – vem prövar en begäran {#p3}
Den anställda som ansvarar för handlingen prövar i första hand om den ska lämnas ut. I tveksamma fall ska hen låta huvudmannen pröva frågan, om det kan ske utan onödig fördröjning.

Huvudmannen ska pröva frågan om den anställda säger nej, eller lämnar ut med förbehåll, och sökanden begär det. **Sökanden ska få veta att hen kan begära huvudmannens prövning, och att det krävs ett skriftligt beslut för att kunna överklaga.**

**I systemet:** en registrator får lämna ut handlingar i sin helhet. Allt annat – maskning, delvis avslag och avslag – beslutas av den som har delegation att besluta. Det är oftast beslutsfattaren, men registratorn eller systemadminen kan också ingå i delegationsbeslutet. Beslutet blir ett skriftligt dokument med lagrum och besvärshänvisning.

## 6 kap. 4 § – uppgift ur en handling {#p4}
Vi ska på begäran lämna en uppgift ur en allmän handling, om den inte är sekretessbelagd eller om det skulle hindra arbetet. Det kan till exempel vara en fråga per telefon om ett datum.

## 6 kap. 7 § – vad kan överklagas {#p7}
Sökanden får överklaga ett beslut att inte lämna ut en handling, eller att lämna ut den med förbehåll. Ett beslut att lämna ut en handling kan sökanden inte överklaga.

## 6 kap. 8 § – till kammarrätten {#p8}
Besluten i 7 § överklagas till kammarrätten. Vilken av Sveriges fyra kammarrätter som gäller beror på inom vilken förvaltningsrätts domkrets det beslutande organet (huvudmannen) har sitt säte / verksamheten bedrivs (förordningen (1977:937) om allmänna förvaltningsdomstolars behörighet m.m.), med **Kammarrätten i Stockholm** som standard. Kontrollera och ställ in rätt domstol under Inställningar (Kammarrätt för överklaganden); namnet står i besvärshänvisningarna, i avvisningsbeslutet och i följebrevet.

## 6 kap. 11 § – förvaltningslagen gäller {#p11}
När ett beslut av en huvudman enligt 2 kap. 3 a § överklagas, gäller 43–47 §§ förvaltningslagen. Så här går det till:

- **43 § FL:** överklagandet ska vara skriftligt. Det skickas till oss, inte direkt till domstolen. Det ska stå vilket beslut som överklagas och vilken ändring man vill ha.
- **44 § FL:** överklagandet ska ha kommit in till oss inom tre veckor från den dag sökanden fick del av beslutet. Är sista dagen en lördag, söndag, allmän helgdag, midsommarafton, julafton eller nyårsafton flyttas den till nästa vardag som inte är en sådan dag (lagen (1930:173) om beräkning av lagstadgad tid, 2 §). Aftnarna är inga allmänna helgdagar enligt lagen (1989:253), men lagen om tidsberäkning behandlar dem på samma sätt.
- **45 § FL:** vi prövar om överklagandet kom in i tid. Kom det in för sent, avvisar vi det. Enligt andra stycket avvisar vi inte om (1) förseningen beror på att vår besvärshänvisning var fel eller saknades, eller (2) överklagandet kom in till kammarrätten inom överklagandetiden.
- **46 § FL:** om vi inte avvisar, skickar vi skyndsamt överklagandet och handlingarna i ärendet till kammarrätten. Ändrar vi beslutet efter överklagandet ska vi också skicka det nya beslutet, och överklagandet anses omfatta det nya beslutet (46 § andra stycket).
- **47 § FL:** skickades överklagandet av misstag direkt till kammarrätten i stället för till oss, lämnar kammarrätten över det till oss och anger vilken dag det kom in. Kom det in till domstolen inom treveckorsfristen räknas det som inkommet i tid.

**I systemet (45 §):** registratorn registrerar överklagandet. Det blir ett nytt ärende som hör ihop med ärendet med beslutet. Diariet räknar sista dag: tre veckor efter dagen då sökanden fick del av beslutet, och nästa arbetsdag om dagen är en helg eller helgdag. Kom överklagandet in för sent, var besvärshänvisningen rätt och kom det inte in till kammarrätten i tid, avvisar den som får besluta det med ett beslut från mallen `beslut_avvisning_overklagande`. Gäller något av de två undantagen kryssar hen i det (**Besvärshänvisningen var fel eller saknades** eller **Överklagandet kom in till kammarrätten inom tre veckor**, med en valfri dag). Då erbjuder Diariet ingen avvisning, servern vägrar avvisa, och sidan säger vilket undantag som gäller (45 § andra stycket FL). Ändringarna loggas. Ett beslut om avvisning kan själv överklagas på samma sätt: till kammarrätten, inom tre veckor från att sökanden fick avvisningen, genom en skrivelse till skolan. Domstolen prövar då bara om överklagandet kom in i tid. Det står i avvisningsbeslutets besvärshänvisning.

**I systemet (46 §):** kom överklagandet in i tid, skriver den som får besluta skolans yttrande (mallen `yttrande_overklagande`) och gör ett paket: följebrev, överklagandet, yttrandet, beslutet och de maskade handlingarna. Original med sekretess läggs aldrig in i PDF:en. Dem skickar skolan separat och på ett säkert sätt, märkta med sekretess, så att kammarrätten kan pröva sekretessen (46 § FL, 2 kap. 19 § TF). Paketet sparas i överklagandets ärende, och ärendet visar Överlämnad till kammarrätten. Skolan skickar paketet skyndsamt. Diariet skickar inget själv. När kammarrätten har dömt registreras domen i samma ärende.

**I systemet (omprövning):** ett beslut att lämna ut kan inte överklagas (6 kap. 7 § OSL), och sökanden kan alltid göra en ny begäran. Därför får skolan alltid ändra beslutet så att mer lämnas ut, aldrig så att mindre lämnas ut. Förvaltningslagens regler om att ändra ett beslut (37–39 §§) gäller troligen inte direkt för en enskild huvudman, eftersom 6 kap. 11 § OSL bara nämner 43–47 §§. Den som får besluta kan välja **Ompröva beslutet** innan paketet görs. Beslutet fattas på sidan Beslut, och Diariet nekar ett beslut som avslår eller maskar något som det första beslutet lämnade ut. Lämnas allt som begärdes ut förfaller överklagandet: status Förföll – skolan lämnade ut, ärendet avslutas och sökanden får ett brev (mallen `svar_overklagande_forfallet`). Hade överklagandet redan skickats visas en påminnelse att underrätta kammarrätten (mallen `underrattelse_kammarratten_omprovning`). Lämnas en del ut går överklagandet vidare, och paketet och följebrevet tar med det nya beslutet. Omprövningen får inte fördröja överlämnandet: det ska ske skyndsamt (46 § FL, 2 kap. 19 § TF).

## Hur systemet hjälper till
- Varje beslut om avslag eller delvis avslag får en besvärshänvisning från mallen `besvarshanvisning`, med huvudmannens namn och adress från inställningarna.
- Beslutet sparas som allmän handling i ärendet.
- Ett överklagande registreras som ett nytt ärende med korshänvisning till ärendet med beslutet. Ärendena visar varandra under Hör ihop med.

## Vanliga frågor
**Sökanden anonym – hur får hen beslutet?**
Sökanden behöver inte säga vem hen är. Vi får fråga efter en kontaktuppgift för att kunna skicka beslutet. Se [Lättnadsreglerna](/wiki/skollagen-29).

**Kan ett beslut om avgift överklagas?**
Att läsa handlingarna på plats kostar aldrig något. Se [Lättnadsreglerna](/wiki/skollagen-29). Anser sökanden att en uttagen avgift är oriktig får hen inom **30 dagar** efter betalningsdagen begära ett **särskilt skriftligt beslut** om avgiften av huvudmannen (mallen `beslut_avgift`, 4 § förordning (2026:1760)). Det beslutet får överklagas till **Skatteverket** – inte till kammarrätten. Överklagandet lämnas in till huvudmannen inom tre veckor (43–47 §§ FL), och Skatteverkets beslut får inte överklagas.

