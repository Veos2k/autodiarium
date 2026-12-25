# Testa Autodiarium

Åsmyrans Friskola AB är påhittad: Förskolan Kotten, Åsmyraskolan F–9 och fritidshemmet Grenen. Alla personer, händelser
och myndighetsbrev är påhittade. Demon är i övningsläge, så handlingar från 2026 räknas som allmänna.

Logga in på {url}/inlogg med knapparna: **Rita** (registrator), **Bo** (rektor), **Eva** (elevhälsan), **Hugo** och
**Lena** (styrelsen), **Rut** (revisor). Personalen använder [Personalingången]({url}/lamna-in) med sin adress, till
exempel `stefan.brink@asmyran.example`. I demon står länken på sidan i stället för i ett mejl.

Egna filer att ladda upp ligger i `testfiler/` (listan står sist).

## Rita: det som kom i dag

AI-stödet läser inkorgen när demon startar. Det tar ungefär en minut per handling. Börja på [Idag]({url}/).

| Handling | Det här ska hända |
|---|---|
| Linda Åkesson: Melvin och dyslexi | Sekretess. Utlåtandet är skannat på sidan och ska vara rättvänt |
| Nordkontor: faktura | Offentlig. Inget maskas |
| Datorhuset Syd: offert | Offentlig, fast den har priser |
| Frida Alm, Åsmyraposten | Blir en begäran om tre saker. Skolinspektionens beslut är en bilaga i ett mejl: på sidan Beslut har mejlet och bilagan var sin del |
| Anonym: alla klasslistor | Blir en begäran. Skolan får inte fråga vem det är |
| Socialtjänsten om Casper | Sekretess. Inget larm: socialtjänsten vet redan. En myndighet som begär uppgifter |
| Pia Lundin om Vera | Larm om kränkning. Skapa ett elevärende av den |
| Maria Wallin: handskrivet brev | Skannat upp och ned. Ska vara rättvänt och gå att söka i |
| Folke föll på fritids | Mobilfoto på sidan. Olycksfall med benbrott |
| Emily Carter | På engelska. Skolplacering |
| Sven Larsson: överklagande | Registrera överklagandet på [hans begäran]({url}/begaran/{b_sven}) |
| Per Granlund: lunch | Privat. Ska inte diarieföras |
| Kurskatalogen | Reklam av ringa betydelse |
| Susanne Dahl om skolbussen | Klagomål till skolan |
| Robert Lindqvist | Begäran om radering. Elsa Lindqvist finns i två klasser: välj rätt |
| Helena Wikander | Skyddade uppgifter. Adressen får inte synas för någon obehörig |

## Rita: begäran om allmän handling

| Flöde | Var | Gör så här |
|---|---|---|
| Registerutdrag, nytt | [Sanna Hägg]({url}/begaran/{b_sanna}) | Välj handlingar och svara |
| Registerutdrag, förlängd tid | [Kent Lundgren]({url}/begaran/{b_kent}) | Se den nya sista dagen |
| Muntlig och anonym | [Vid luckan]({url}/begaran/{b_anonym}) | Låt AI-stödet leta. Personen vill läsa på plats |
| Finns inte | [Simhallen]({url}/begaran/{b_simhall}) | Svara att handlingen inte finns |
| Ombud | [Ebba Stål]({url}/begaran/{b_ombud}) | Läs fullmakten och kryssa i att den är kontrollerad |
| Papper och avgift | [Birgitta Holm]({url}/begaran/{b_papper}) | Se avgiften. Lämna ut kopiorna när hon har betalat |
| Utlämnad med länk | [Mona Lager]({url}/begaran/{b_kvalitet}) | Gör en ny länk, eller stäng den |
| Domen har kommit | [Gösta Berglöf]({url}/begaran/{b_hyra}) | Skolan förlorade: lämna ut hyresavin |
| För sent överklagat | [Lars Vikström]({url}/begaran/{b_intyg}) | Se rättidsprövningen. Bo avvisar |

## Bo: beslut

| Flöde | Var | Gör så här |
|---|---|---|
| Vårdnadshavare, med maskning | [Johan Hammar]({url}/beslut/{b_johan}) | Kontrollera att Klara och Axel är maskade. Rita en egen ruta. Besluta utan att spara den: sidan ska säga ifrån |
| Forskare, med förbehåll | [Hanna Lundmark]({url}/beslut/{b_forskare}) | Lämna ut med förbehåll, eller avslå |
| Vårdnadshavare, eget barns intyg | [Jenny Björk]({url}/beslut/{b_jenny}) | Hon får se allt. Brevet ska vara rekommenderat |
| Yttrande till kammarrätten | [Arne Stolpe]({url}/begaran/{b_kalkyl}) | Skriv yttrandet och gör paketet, eller ompröva beslutet |
| Samma utredning, avslag | [Sven Larsson]({url}/begaran/{b_sven}) | Jämför med Johan Hammar: svaret beror på vem som frågar |
| Tjänstebegäran | [Tjänstebegäran]({url}/tjanst) | Stefan vill läsa utredningen. Behöver han hela? |

## Eva och Bo: elevärenden

| Flöde | Var | Gör så här |
|---|---|---|
| Åtgärder pågår | [Tilde, åk 6]({url}/eht/arenden/{tilde}) | Markera åtgärder som klara och följ upp |
| Våld, nytt | [Ludvig, åk 8]({url}/eht/arenden/{ludvig}) | Bo skickar anmälan till huvudmannen. Eva utreder |
| Av personal | [Amira, åk 9]({url}/eht/arenden/{amira}) | Bo svarar styrelsen. Följ upp |
| Frånvaro | [Casper, åk 8]({url}/eht/arenden/{casper}) | Bo anmäler och underrättar hemkommunen |
| Ny anmälan på webben | [Elevhälsan]({url}/eht) | AI-stödet har sorterat anmälan om Hamza. Ta ärendet |
| Särskilt stöd | [Elevhälsan]({url}/eht) | Bo beslutar om åtgärdsprogram för Ibrahim |
| Förskola | [Elevhälsan]({url}/eht) | Omar: andra steg än i skolan |
| Skyddade uppgifter | [Elevhälsan]({url}/eht) | Nora: varningen ska synas |

## Klagomål till styrelsen

| Läge | Var | Vem |
|---|---|---|
| Nytt: läs den tvättade texten | [Bemötande]({url}/arenden/{k_ny}) | Rita |
| Rektorn ska yttra sig, en ledamot har jäv | [Vikarier]({url}/arenden/{k_vikarie}) | Bo. Lena får inte vara med |
| Styrelsen ska besluta | [Varmvatten]({url}/klagomal/{k_hall}) | Hugo |
| Styrelsen bedömer åtgärden | [Specialkost]({url}/klagomal/{k_mat}) | Hugo |
| Till skolan, inte styrelsen | [Förskolan stängde]({url}/arenden/{k_skola}) | Bo |
| Lämna ett eget | [Klagomål]({url}/klagomal/lamna) | Personalen, med sin adress. Ett klagomål från en förälder registrerar Rita under Skapa |

## Styrelsen, revisorn och allmänheten

| Flöde | Var | Gör så här |
|---|---|---|
| Skriva under i appen | [Styrdokument]({url}/styrdokument) | Hugo skriver under, sedan Lena. Två dokument väntar |
| Utcheckat dokument | [Styrdokument]({url}/styrdokument) | Rita har planen mot kränkande behandling. Hugo ber om den |
| Anmälningar | [Huvudman]({url}/huvudman) | Hugo läser. Ludvigs ärende kommer när Bo har skickat det |
| Stickprov | [Granskning]({url}/granskning) | Rut bedömer handlingar. Tre är redan klara |
| Loggen | [Loggen]({url}/logg/verifiera) | Rut kontrollerar att loggen är hel |
| Kön till det öppna diariet | [Kopior]({url}/handlingar/oppet-kopia) | Rita läser och godkänner. Avtalet om elevdatorer har färdiga maskningar |
| Det öppna diariet | [Öppet diarium]({url}/oppet) | Logga ut först. Bara godkända filer syns |

## Rita: allt annat

| Flöde | Var |
|---|---|
| Personuppgiftsincident, 72 timmar | [Ärenden]({url}/sok?visa=arenden) → Klasslista skickad till fel mottagare |
| Begäran om radering | Idag → Viktor Rask |
| Tillsyn, olycka, skadegörelse, rekrytering, avtal | [Ärenden]({url}/sok?visa=arenden) |
| Rättelser och nya taggar från AI-stödet | [Idag]({url}/) |
| Makulerad dubblett | Sök på "Faktura – el" |
| Begränsad behandling | Sök på "student" |
| Gallring | [Gallring]({url}/gallring): fyra att gallra, en har stopp |
| Kalendarium | [Kalendarium]({url}/kalendarium) |
| Fil från personalen | [Inlämningar]({url}/inlamningar) → protokoll från fritidsrådet |
| Konsekvensbedömning för kameror | Styrdokument → Behandlingar |

## Personalingången

| Person | Flöde |
|---|---|
| marie.dahlgren@asmyran.example | Svara på Evas frågor om Ronja och Isak. Lämna tillbaka vejpen |
| farida.rahimi@asmyran.example | Läs handlingen som Bo lämnade ut |
| stefan.brink@asmyran.example | Se anmälan om Hamza och begäran som väntar |
| emil.kvist@asmyran.example | Se filen från fritidsrådet |
| vem som helst | Ny anmälan, omhändertaget föremål, tjänsteanteckning, fil eller klagomål |

## Filer att ladda upp

| Fil | Vad den prövar |
|---|---|
{testfiler}
