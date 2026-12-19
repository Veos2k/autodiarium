# Intern åtkomst och sekretess hos en enskild skolhuvudman – juridisk kontroll

Skriven: 2026-11 (nattarbete v3). Gäller Exempelskolan (enskild huvudman, juridisk person, > 450 elever → inte "mindre huvudman", se `docs/lagkallor/README.md` p. 2).
Metod: varje påstående prövat mot lagtext (lokala filer i `docs/lagkallor/` = konsoliderad text från data.riksdagen.se, hämtad 2026-09-23) och mot förarbeten, JO, IMY och Socialstyrelsen/Skolverket (hämtade i dag). Citat är ordagranna. Där bara en sekundärkälla finns står det.

Förkortningar: OSL = offentlighets- och sekretesslagen (2009:400). SL = skollagen (2010:800). TF = tryckfrihetsförordningen. PDL = patientdatalagen (2008:355). PSL = patientsäkerhetslagen (2010:659). HSL = hälso- och sjukvårdslagen (2017:30). SoL = socialtjänstlagen (2025:400). EMI/EPI = elevhälsans medicinska/psykologiska insats. "Vägledningen" = Socialstyrelsen och Skolverket, *Vägledning för elevhälsan*, 3:e uppl. 2016 (art.nr 2016-11-4), PDF: https://www.uppdragpsykiskhalsa.se/stockholmslan/wp-content/uploads/2019/04/vagledning_for_elevhalsan.pdf. "Kunskapsguiden" = samma vägledning i webbform: https://kunskapsguiden.se/omraden-och-teman/barn-och-unga/vagledning-for-elevhalsa/dokumentation-journalforing-och-sekretess/sekretess-och-tystnadsplikt/

> **Viktigast först.** Före 2027-01-01 gäller OSL inte alls hos Exempelskolan. Då finns bara personlig tystnadsplikt (SL 29 kap. 14 §, PSL 6 kap. 12 §) och dataskyddsreglerna. Från 2027-01-01 är huvudmannen (hela den juridiska personen) "myndighet" i OSL:s mening. Men handlingar som kom in eller upprättades före 2027-01-01 omfattas inte av 2 kap. 3 a § OSL (övergångsbest. 2026:714 p. 2). Diariet måste alltså veta vilken regim varje handling hör till.
> **Största korrigeringen:** Psykologens journal är inte en egen verksamhetsgren enligt OSL, men PDL 4 kap. 1–3 §§ (inre sekretess, behörighet, loggkontroll) gäller för den del av psykologens arbete som är hälso- och sjukvård. Där finns alltså en LAGSTADGAD inre spärr mot lärare, oberoende av OSL.

---

## 1. Sekretessgräns bara mellan självständiga verksamhetsgrenar; bara EMI är självständig; psykologen?

| Del | Dom | Källa | Citat |
|---|---|---|---|
| a) Gräns inom myndighet bara mellan självständiga verksamhetsgrenar | **STÄMMER** | OSL 8 kap. 2 § (`docs/lagkallor/osl.txt`) | "Vad som föreskrivs om sekretess mot andra myndigheter i 1 § […] gäller också mellan olika verksamhetsgrenar inom en myndighet när de är att betrakta som självständiga i förhållande till varandra." |
| b) Inom skolan är EMI en självständig verksamhetsgren | **STÄMMER** | Prop. 2009/10:165 s. 656 (författningskommentar till SL 2 kap. 25 §), https://www.regeringen.se/contentassets/c507a849c3fa4173b7d03df20bad2b59/… (del 2) | "Den del av elevhälsan som motsvarar dagens skolhälsovård ska även fortsättningsvis anses utgöra en självständig verksamhetsgren i förhållande till den övriga elevhälsan och den särskilda elevstödjande verksamheten i övrigt" |
| | | Prop. 2025/26:191 (avsnitt om sekretessgränsen), https://www.riksdagen.se/sv/dokument-och-lagar/dokument/proposition/offentlighetsprincipen-med-lattnadsregler-for_hd03191/html/ | "Elevhälsans medicinska del utgör en självständig verksamhetsgren i förhållande till den övriga elevhälsan och skolan i övrigt. För den medicinska delen av elevhälsan gäller […] hälso- och sjukvårdssekretess enligt 25 kap. 1 § OSL och för övriga delar av elevhälsan och skolan i övrigt gäller sekretess enligt 23 kap. 2 §." |
| c) ENDAST EMI är självständig | **STÄMMER** (för skolans del) | Vägledningen s. 66; Kunskapsguiden | "Till skillnad från den medicinska insatsen av elevhälsan anses skolpsykologens, kuratorns och specialpedagogens verksamhet inte tillhöra en självständig verksamhetsgren i förhållande till skolans verksamhet i övrigt, vilket innebär att det inte finns någon sekretess mellan dem och annan skolpersonal." (fotnot: prop. 2009/10:165 s. 615; SOU 2011:58 s. 189 ff.) |
| d) Är EPI hälso- och sjukvård? | **DELVIS – beror på insatsens karaktär** | Vägledningen s. 26 | "Insatser av en legitimerad skolläkare, skolsköterska och skolpsykolog som riktar sig till enskilda elever är i regel hälso- och sjukvård. […] Om skolpsykologen gör en individuell utredning av elevens psykiska hälsa i en patient- och behandlarrelation är verksamheten hälso- och sjukvård. […] Om utredningen och insatserna istället är av mer generell karaktär och främst är knutna till den pedagogiska miljön är det emellertid inte hälso- och sjukvård." |
| e) Gör HSL-karaktären EPI till självständig gren? | **NEJ** | SOU 2011:58 s. 191 och 196–198 (https://data.riksdagen.se/dokument/GZB358) | "Den gällande regleringen utgår från att psykologverksamheten i skolan ingår i skolans elevvårdande verksamhet och således inte utgör en självständig verksamhetsgren utanför skolhälsovården." Bedömning: "ingen ändring bör göras av sekretessregleringen för psykologer i skolan." |
| f) Var regleras psykologens sekretess? | **OSL 23 kap. 2 § 1 st., inte 25 kap. 1 §** | Vägledningen s. 65; Kunskapsguiden | "Hälso- och sjukvårdssekretessen för elevhälsans medicinska insats gäller i regel inte för uppgifter som lämnas till skolpsykologen. För uppgifter om elevers personliga förhållanden gäller då istället sekretess enligt 23 kap. 2 § första stycket offentlighets- och sekretesslagen. Sekretessen är stark och motsvarar den som gäller inom hälso- och sjukvården." OBS: SOU 2011:58 s. 197 kallar ordningen "från lagteknisk synpunkt inte självklart", eftersom 25 kap. 1 § inte undantar psykologen. Psykologiska test: 17 kap. 4 § OSL (Vägledningen s. 65). |
| g) Gäller PDL 4 kap. 1 § för skolsköterska/skolläkare/psykolog? | **STÄMMER** (för psykologen: bara den del som är hälso- och sjukvård) | PDL 4 kap. 1–3 §§ (https://data.riksdagen.se/dokument/sfs-2008-355.text); SOU 2011:58 s. 198 | PDL 4:1: "Den som arbetar hos en vårdgivare får ta del av dokumenterade uppgifter om en patient endast om han eller hon deltar i vården av patienten eller av annat skäl behöver uppgifterna för sitt arbete inom hälso- och sjukvården." Vägledningen s. 59: "legitimerade skolläkare, skolsköterskor och skolpsykologer är skyldiga att föra" patientjournal (3 kap. 3 § PDL). SOU 2011:58 citerar 4:1 i just psykolog-sammanhanget och påpekar att "Obehöriga personer kan vara […] vårdgivarens egen personal". PDL gäller alla vårdgivare oavsett huvudmannaskap (prop. 2007/08:126, sammanfattning). |

**Slutsats 1:** STÄMMER DELVIS. OSL-gränsen finns bara runt EMI. Men PDL ger en egen, lagstadgad inre sekretess för alla patientjournaler – EMI:s och den del av psykologens dokumentation som är hälso- och sjukvård. En lärare arbetar inte "inom hälso- och sjukvården" och får därför aldrig själv åtkomst till journalen. Psykologen får (efter menprövning enligt 23:2 1 st.) berätta det läraren behöver.

---

## 2. Kurator och speciallärare/specialpedagog hör till skolans verksamhetsgren

| Dom | Källa | Citat |
|---|---|---|
| **STÄMMER** | Kunskapsguiden (Socialstyrelsen/Skolverket) | "Psykologens, kuratorns och specialpedagogens verksamhet inom elevhälsan anses inte vara självständig i förhållande till skolans verksamhet i övrigt. Det innebär att det inte finns någon sekretess mellan dem och övrig skolpersonal. Men det är inte fritt att lämna ut uppgifter, och möjligheten att utbyta sekretessbelagda uppgifter om elever inom skolan behöver utnyttjas med omdöme. Denna begränsning brukar kallas den inre sekretessen." |
| | Vägledningen s. 66 | "Skolpsykologen, kuratorn och specialpedagogen kan alltså lämna ut sekretessbelagd information till annan skolpersonal om den personen behöver uppgiften för att kunna fullgöra sina arbetsuppgifter, men måste normalt inte göra det. Rektorn kan begära att få ta del av uppgifterna om de behövs för att kunna avgöra om eleven får rätt stöd." (fotnot: prop. 1988/89:67 s. 11) |

Notera: "ingen sekretessgräns" betyder inte "fri åtkomst". Se punkt 4.

---

## 3. Kurator 23:2 1 st. (omvänt skaderekvisit), övrigt elevstöd 2 st. (rakt); specialpedagogens elevhälsoarbete vs. åtgärdsprogram

| Del | Dom | Källa | Citat |
|---|---|---|---|
| a) Kuratorns psykosociala arbete: 1 st., omvänt | **STÄMMER** | OSL 23 kap. 2 § 1 st. (`docs/lagkallor/utdrag/osl-23-kap.md`) | "Sekretess gäller […] för uppgift om en enskilds personliga förhållanden i sådan elevhälsa som avser psykologisk, psykosocial eller specialpedagogisk insats, om det inte står klart att uppgiften kan röjas utan att den enskilde eller någon närstående till denne lider men." |
| b) Övrigt elevstödjande arbete: 2 st., rakt | **STÄMMER** | OSL 23 kap. 2 § 2 st. | "Sekretess gäller […] dels i särskild elevstödjande verksamhet i övrigt för uppgift om en enskilds personliga förhållanden, dels för uppgift som hänför sig till ärende om tillrättaförande av en elev eller om skiljande av en elev från vidare studier. Sekretessen gäller dock endast om det kan antas att den enskilde eller någon närstående till denne lider men om uppgiften röjs. Sekretessen gäller inte beslut i ärende." |
| | | Prop. 2009/10:165 s. 948 (förf.kommentar 23:2) | "Med ”särskild elevstödjande verksamhet” avses sådant särskilt stöd till enskilda elever som går utöver det stöd som varje elev ska få inom ramen för den gemensamma undervisningen och sociala samvaron i skolan." |
| c) Specialpedagog i elevhälsan → 1 st. | **STÄMMER** | Prop. 2009/10:165 s. 948 | "Den enda ändringen i sak är att uppgifter i sådan elevhälsa som avser specialpedagogisk insats faller inom bestämmelsens tillämpningsområde. […] den strängare sekretessen med omvänt skaderekvisit [kommer] att gälla för såväl sådan elevhälsa som avser specialpedagogiska insatser som sådan elevhälsa som avser psykologiska och psykosociala insatser." |
| d) Åtgärdsprogram/särskilt stöd (SL 3 kap.) → 2 st.; beslutet offentligt | **STÄMMER** | OSL 23:2 2 st. sista meningen; Kunskapsguiden | "För vissa uppgifter gäller ingen sekretess alls, till exempel för beslut i vissa typer av ärenden. […] till exempel ett beslut om åtgärdsprogram." Åtgärdsprogram beslutas av rektorn (SL 3 kap. 9 § 2 st.). |
| e) Kommunens remissvar i JO 6466-2015 | (stöd, men inte JO:s egna ord) | JO 2017-11-23 dnr 6466-2015, s. 2, https://www.jo.se/app/uploads/resolve_pdfs/915196_6466-2015.pdf | Nämndens remissvar: "Med särskilt elevstödjande verksamhet i övrigt avses stödverksamhet som bedrivs av andra än psykologer, kuratorer eller specialpedagoger." |
| f) Övrig skolverksamhet: 3 st. | (komplettering) | OSL 23:2 3 st. | Sekretess för "en enskilds identitet, adress och andra liknande uppgifter" bara "om det av särskild anledning kan antas" men. |

**Gränsen specialpedagog:** Det avgörande är var uppgiften finns (i elevhälsans specialpedagogiska insats eller i skolans arbete med särskilt stöd), inte yrkestiteln. Ingen källa drar gränsen för en specialpedagog som gör en utredning enligt SL 3 kap. 7 § åt rektorn. Se "Osäkert".

---

## 4. "Inre behovsprövning" för kuratorns uppgifter mot lärare – lagstöd?

| Grund | Dom | Källa | Citat |
|---|---|---|---|
| Förarbeten: utbyte bara "normalt och behövligt" | **Finns – i förarbeten, inte i lagtext** | SOU 2011:58 s. 197 (refererar prop. 1988/89:67 s. 8 ff. och prop. 1981/82:186 s. 38) | "Att någon sekretessgräns inte finns mellan olika verksamhetsgrenar inom en myndighet innebär inte att uppgifter som är sekretessbelagda kan utbytas fritt inom myndigheten. Uppgiftsutbytet begränsas på det sättet att uppgifter bara kan utbytas mellan befattningshavare hos en myndighet i den utsträckning som är normalt och behövligt för ett ärendes handläggning eller verksamhetens bedrivande i övrigt." |
| JO | **Finns (sekundärt citerad)** | Vägledningen s. 66 fotnot 266: JO 1983/84 s. 262 | "möjligheten att utbyta sekretessbelagda uppgifter om elever inom skolan ska självklart utnyttjas med omdöme" (Vägledningens text med hänvisning till JO; själva JO-beslutet har jag inte läst). |
| GDPR art. 5.1 c, 5.1 f, 29, 32 | **Finns – bindande lag, krav på systemet** | `docs/lagkallor/gdpr.txt` | Art. 5.1 c: "adekvata, relevanta och inte för omfattande i förhållande till de ändamål för vilka de behandlas". Art. 5.1 f: "skydd mot obehörig eller otillåten behandling". Art. 32.2: "obehörigt röjande av eller obehörig åtkomst". Art. 29: personer under den ansvariges överinseende får "endast behandla dessa på instruktion". |
| IMY-praxis för skola | **Finns** | IMY (Datainspektionen) 2020-11-23 DI-2019-7024, Utbildningsnämnden Stockholm, https://www.imy.se/globalassets/dokument/beslut/beslut-tillsyn-stockholms-stad.pdf | Överträdelse av art. 32.1 genom "en behörighetstilldelning som har varit mer omfattande än vad som är nödvändigt mot bakgrund av vad respektive rollinnehavare behöver för att utföra sitt arbete". Föreläggande: "begränsa behörighetstilldelningar […] till enbart de personer som har ett behov av att behandla personuppgifter för att utföra sina arbetsuppgifter." Sanktionsavgift 4 000 000 kr. |
| PDL 4 kap. 1–2 §§ | **Finns – men bara för hälso- och sjukvård** | PDL | 4:2: behörighet "ska begränsas till vad som behövs för att den enskilde ska kunna fullgöra sina arbetsuppgifter inom hälso- och sjukvården." |
| SL 29 kap. 14 § | **Ingen egen inre regel** | Prop. 2025/26:191 (refererar prop. 2017/18:183 s. 64) | "Frågan om ett utlämnande utgör ett obehörigt röjande måste tolkas mot bakgrund av vad som gäller enligt OSL." |
| OSL 4 kap. 1 § | **Indirekt** | OSL 4:1 2 st. p. 3 | Myndigheten ska "särskilt se till […] att rätten att ta del av allmänna handlingar enligt tryckfrihetsförordningen säkerställs samtidigt som sekretesskyddet upprätthålls". Gäller organisationen av handlingar, inte intern åtkomst uttryckligen. |
| Dataintrång | **Finns (straffrätt)** | SOU 2011:58 s. 198 | "Att obehörigen skaffa sig tillgång till uppgifter kan beivras straffrättsligt som dataintrång enligt 4 kap. 9 § brottsbalken." (sagt om PDL-uppgifter; brottsbalken 4:9 c gäller generellt – paragrafen ej kontrollerad i lokal lagtext). |

**Slutsats 4:** STÄMMER – men med rätt grund. OSL ger ingen sekretessgräns mellan kurator och lärare. Begränsningen till "normalt och behövligt" står i förarbetena. För ett IT-system är den bindande grunden GDPR art. 5.1 c/f och 32 (IMY DI-2019-7024: behörighet efter arbetsuppgift). För journaler: PDL 4 kap. Det är alltså mer än god sed, men det är inte "sekretess" i OSL:s mening.

---

## 5. Kränkningsutredningar (SL 6 kap. 10–10 a §§) och åtgärdsprogram: 23:2 2 st.; ingen spärr mot utredande/undervisande lärare

| Dom | Källa | Citat |
|---|---|---|
| **STÄMMER** (2 st. "normalt"; ingen OSL-gräns inom skolans gren) | SOU 2011:58 (sammanfattning), https://data.riksdagen.se/dokument/GZB358 | "Bestämmelser om anmälnings- och utredningsskyldighet finns också vid frånvaro och disciplinära och andra särskilda åtgärder och i kränkningsärenden. Uppgifter i sådan dokumentation omfattas normalt av sekretessregleringen som gäller i den särskilda elevstödjande verksamheten i övrigt alternativt i ärenden om tillrättaförande eller skiljande av en elev från vidare studier." |
| | SL 6 kap. 10 a § (`docs/lagkallor/utdrag/skollag-6-kap.md`) | Huvudmannen "är skyldig att skyndsamt utreda omständigheterna kring de uppgivna kränkningarna". |

Begränsning: "ingen spärr" gäller OSL. Läraren får det som är "normalt och behövligt" för sitt uppdrag (punkt 4). Om utredningen innehåller uppgifter som kom från kurator/psykolog, gäller 1 st. för dem där de finns i elevhälsan. Om de kommer från EMI krävs 25:13 a § eller samtycke.

---

## 6. Orosanmälan till socialtjänsten

| Del | Dom | Källa | Citat |
|---|---|---|---|
| a) Rätt paragraf från 2026 | **19 kap. 1 § SoL (2025:400)** – inte 14 kap. 1 § | SoL 2025:400 (https://data.riksdagen.se/dokument/sfs-2025-400.text); SL 29 kap. 13 § 2 st. (lokal) | 19:1: "är skyldiga att genast anmäla till socialnämnden om de i sin verksamhet får kännedom om eller misstänker att ett barn far illa: […] 4. myndigheter och de som är verksamma inom verksamheter enligt skollagen (2010:800)". SL 29:13: "Bestämmelser om skyldigheten […] finns i 19 kap. 1 § socialtjänstlagen (2025:400)." Uppgiftsskyldighet vid utredning: 20 kap. 6 § SoL ("skyldiga att lämna socialnämnden alla uppgifter som kan vara av betydelse för utredningen"). |
| b) Sekretess bryts | **STÄMMER** | OSL 10 kap. 28 § | "Sekretess hindrar inte att en uppgift lämnas till en annan myndighet, om uppgiftsskyldighet följer av lag eller förordning." |
| c) Plikten är personlig | **STÄMMER** | Kunskapsguiden "Anmäla oro för barn" | "Det gäller hela personalen" … "Du har ett personligt ansvar att anmäla, och du kan inte vara anonym." |
| d) Anmälan diarieförs hos skolan | **INTE BELAGT som krav före 2027** | – | Före 2027: ingen registreringsplikt (OSL 5 kap. gäller inte). 2027–2028: SL 29 kap. 16–16 e §§ i stället för OSL 5 kap. 1–2 §§ (övergångsbest. 2026:714 p. 3). Från 2029 (inte mindre huvudman): OSL 5 kap. 1–2 §§. En expedierad anmälan blir upprättad (TF 2 kap. 10 §). |
| e) Vilken sekretess för skolans kopia | **INTE BELAGT** | – | Jag hittade ingen källa som anger stycket. Rimlig läsning: 1 st. om anmälan görs i elevhälsan (kurator/psykolog); 2 st. om den hör till särskilt elevstöd; annars bara 3 st. Socialtjänstens sekretess (26 kap.) gäller bara "inom socialtjänsten"; skolans kopia skyddas bara av skolans egna bestämmelser. |
| f) Lärares tjänstebehov | **Förarbetsprincipen i punkt 4** | – | Ingen särskild källa för orosanmälan. Kunskapsguiden avråder från att informera vårdnadshavare vid misstanke om brott i hemmet – talar för snäv krets. |

---

## 7. Polisanmälan från skolan: "skolans allmänna verksamhet, 23:2 2 st."

| Del | Dom | Källa | Citat |
|---|---|---|---|
| a) Rektorns plikt | (komplettering) | SL 6 a kap. 10 § (lokal `skollag.txt`, lag 2025:730) | "Om det kan misstänkas att ett brott har begåtts av någon som är elev ska rektorn anmäla brottet till Polismyndigheten om inte övervägande skäl talar emot det." |
| b) Sekretessbrytande | **Belagt** | OSL 10 kap. 24 § | "Sekretess som följer av andra sekretessbestämmelser än dem som anges i 19-23 §§ […] hindrar inte att en uppgift av betydelse för utredningen av ett begånget brott lämnas till […] Polismyndigheten […] om fängelse ingår i straffskalan för brottet." (23 kap. 2 § står inte i 19–23 §§.) |
| c) "Allmän verksamhet = 2 st." | **STÄMMER DELVIS** | OSL 23:2 | 2 st. täcker bara särskilt elevstöd och ärenden om "tillrättaförande" eller "skiljande". Skolans allmänna verksamhet faller under 3 st. (bara identitet/adress, "av särskild anledning"). Polisanmälan om elevs brott hänger ofta ihop med disciplinära åtgärder (SL 5 kap.) → 2 st. Annars 3 st. |

---

## 8. BUP/habilitering och SIP: kurativa kontakter 1 st., pedagogiska åtgärder i SIP 2 st.

| Del | Dom | Källa | Citat |
|---|---|---|---|
| a) SIP-lagrum | (komplettering) | SoL 2025:400 10 kap. 8–9 §§; HSL 16 kap. 4 § (https://data.riksdagen.se/dokument/sfs-2017-30.text) | SoL 10:8: "Om en enskild har behov av insatser både från socialtjänsten och från hälso- och sjukvården, ska kommunen tillsammans med regionen upprätta en individuell plan. […] och om den enskilde samtycker". Skolan är inte part; den hamnar under "3. vilka åtgärder som ska vidtas av någon annan än kommunen eller regionen". |
| b) Kuratorns kontakter → 1 st. | **STÄMMER** | OSL 23:2 1 st. | Uppgiften finns "i sådan elevhälsa som avser […] psykosocial […] insats". |
| c) Skolsköterskans/läkarens kontakt med BUP | **25 kap. 1 §, inte 23:2** | Vägledningen s. 76 (remiss via EMI följer med journalen) | "Ur patientsäkerhetssynpunkt är det en fördel om remittering sker av skolläkare eller skolsköterska eftersom remissvaren då följer med eleven i dennes journal för den medicinska insatsen." |
| d) Pedagogiska åtgärder i SIP → 2 st. | **STÄMMER** | OSL 23:2 2 st.; prop. 2009/10:165 s. 948 | Särskilt stöd "som går utöver det stöd som varje elev ska få". |
| e) Uppgifter ut till BUP | (komplettering) | OSL 10 kap. 27 §; prop. 2025/26:191 | Generalklausulen gäller för 23 kap. men "inte på hälso- och sjukvårdssekretessen". Huvudvägen är samtycke (12 kap. 2 § OSL enligt prop. 2025/26:191). Före 2027 hos Exempelskolan: tystnadsplikt "obehörigen" + samtycke. |

---

## 9. FRISKOLA: före och efter 2027-01-01

| Del | Dom | Källa | Citat |
|---|---|---|---|
| a) OSL 2 kap. 3 a § från 2027-01-01 jämställer huvudmannen med myndighet | **STÄMMER** | `utdrag/osl-2-kap.md` (SFS 2026:714) | "Sådana huvudmän ska vid tillämpningen av denna lag jämställas med myndigheter." Gäller handlingar som "hör till den verksamhet som omfattas av godkännandet". |
| b) Gamla handlingar | **Viktig begränsning** | Övergångsbest. 2026:714 p. 2 | "Bestämmelserna i den nya 2 kap. 3 a § tillämpas inte på handlingar som kommit in till eller upprättats hos huvudmannen före ikraftträdandet." Skolverket: "Handlingar som kommit in eller upprättats före den 1 januari 2027 omfattas inte av de nya reglerna om handlingsoffentlighet." |
| c) Före 2027: SL 29 kap. 14 § | **STÄMMER** | SL 29:14 (lydelse till 2026-12-31) | 2 st.: "får inte obehörigen röja vad han eller hon i sådan elevhälsoverksamhet som avser psykologisk, psykosocial eller specialpedagogisk insats eller i särskild elevstödjande verksamhet i övrigt har fått veta om någons personliga förhållanden." OBS: för skola (inte förskola/fritidshem) täcker 2 st. INTE skolans allmänna verksamhet. Övergångsbest. 2026:716 p. 2: äldre lydelse gäller "för förhållanden som är hänförliga till tiden före ikraftträdandet". |
| d) "Obehörigen" tolkas med OSL | **STÄMMER** | Prop. 2025/26:191 (hänvisar till prop. 2017/18:183 s. 64); Kunskapsguiden | "Om en uppgift som omfattas av tystnadsplikt lämnas ut i en situation där ett utlämnande hade varit tillåtet enligt OSL bör utlämnandet inte anses vara ett obehörigt röjande". Kunskapsguiden: "Vid tolkningen av obehörigt röjande brukar ledning sökas i offentlighets- och sekretesslagens bestämmelser." |
| e) EMI i friskola före 2027 | (komplettering) | PSL 6 kap. 12 § (https://data.riksdagen.se/dokument/sfs-2010-659.text) | "Den som tillhör eller har tillhört hälso- och sjukvårdspersonalen inom den enskilda hälso- och sjukvården får inte obehörigen röja vad han eller hon i sin verksamhet har fått veta om en enskilds hälsotillstånd eller andra personliga förhållanden." |
| f) "Myndigheten" = hela huvudmannen eller skolenheten? | **Hela huvudmannen (den juridiska personen)** | OSL 2:3 a (lagtexten säger "huvudmän ska […] jämställas"); Skolverket https://www.skolverket.se/styrning-och-ansvar/en-skola-i-forandring/offentlighetsprincipen-infors-hos-enskilda-huvudman | Skolverket: "Förändringen gäller för huvudmän som är juridiska personer […] och är godkända som huvudmän inom skolväsendet." Ingen källa gör skolenheten till egen myndighet. (Jfr kommun: "Varje kommunal nämnd som bedriver utbildning är en egen myndighet", Vägledningen s. 63.) |
| g) Gäller 8 kap. 2 § inom huvudmannen? | **Från 2027: ja. Före 2027: nej (OSL gäller inte)** | OSL 2:3 a | Följer av att hela OSL gäller. Ingen källa säger att olika skolenheter hos samma huvudman är självständiga verksamhetsgrenar. Prop. 2025/26:191 nämner bara EMI-gränsen. |

---

## 10. Är en anställds åtkomst i tjänsten en "begäran om allmän handling"?

| Del | Dom | Källa | Citat |
|---|---|---|---|
| a) TF 2 kap. reglerar den enskildes rätt, inte tjänstebruk | **STÄMMER** | JO 2021-10-19 dnr 9586-2020, https://www.jo.se/app/uploads/resolve_pdfs/1280451_9586-2020.pdf (hänvisar till prop. 1948:230 s. 122 f. och HFD 2021 ref. 10) | "I propositionen till tryckfrihetsförordningen uttalades att bestämmelserna i 2 kap. TF reglerar den enskildes rätt att från en myndighet få ut allmänna handlingar, och att bestämmelserna inte avser tillhandahållande av allmänna handlingar myndigheter emellan." Och: "det [måste] ha varit uppenbart för Migrationsverket att den gjordes i och för AA:s tjänsteutövning. Begäran borde därför ha handlagts med tillämpning av bestämmelsen om informationsskyldighet mellan myndigheter i 6 kap. 5 § OSL". |
| b) Inom samma myndighet: tjänstebehov | **STÄMMER (förarbeten)** | SOU 2011:58 s. 197 / prop. 1988/89:67 | Uppgifter utbyts "i den utsträckning som är normalt och behövligt för ett ärendes handläggning eller verksamhetens bedrivande i övrigt." |
| c) Anställd som begär som privatperson → vanlig TF-begäran | **STÄMMER** | JO 2025-06-24 dnr 9982-2024 (JO 2025 s. 247), https://www.jo.se/app/uploads/resolve_pdfs/1829563_9982-2024.pdf | "När det är fråga om en allmän handling som ska lämnas ut enligt tryckfrihetsförordningen kan en myndighet således inte enbart hänvisa en sökande som är anställd vid myndigheten till att själv ta fram handlingen genom sin egen åtkomst till myndighetens system." Kommunens (godtagna) utgångspunkt: "Det ska inte spela någon roll för handläggningen av en begäran om allmänna handlingar om den har gjorts av en person som är anställd." |

Jag hittade ingen JO- eller SKR-källa som ordagrant säger "intern åtkomst inom samma myndighet är inte en TF-begäran". Slutsatsen bygger på 9586-2020 (mellan myndigheter, a fortiori inom en myndighet) och förarbetsprincipen i b.

---

## 11. Krav på loggning och kontroll av intern åtkomst

| Del | Dom | Källa | Citat |
|---|---|---|---|
| a) PDL 4 kap. 3 § (vård) | **STÄMMER – uttryckligt krav** | PDL 4:3 | "En vårdgivare ska se till att åtkomst till sådana uppgifter om patienter som förs helt eller delvis automatiserat dokumenteras och kan kontrolleras. Vårdgivare ska göra systematiska och återkommande kontroller av om någon obehörigen kommer åt sådana uppgifter." |
| b) GDPR art. 32 | **STÄMMER DELVIS** – inget ordagrant loggkrav, men IMY tolkar art. 32 så | IMY 2023-08-24 IMY-2022-9092 (Vklass), https://www.imy.se/globalassets/dokument/beslut/2023/beslut-tillsyn-vklass.pdf | "Förmåga att ha kontroll över vad som sker, och vad som har skett, i en verksamhets olika IT-system är grundläggande för att upprätthålla säkerheten". Överträdelse av art. 32.1 eftersom bolaget "inte haft ett adekvat loggnings- och monitoreringssystem på plats". Föreläggande om "förmåga till spårbarhet". |
| | | IMY DI-2019-7024 (Stockholm) | "Eftersom det inte finns någon logguppföljning i modulen Skolpliktsbevakning går det inte att i efterhand uppge det exakta antalet användare som haft faktisk obehörig åtkomst". |

---

## Vad systemet måste göra

Gäller ett diarium där personal utan konto kan be om handlingar för sitt arbete. "MÅSTE" = lagkrav med källa ovan. "BÖR" = förarbeten/praxis/god sed.

**A. Två regimer per handling**
1. MÅSTE spara datum för inkom/upprättad. Handlingar före 2027-01-01 är aldrig allmänna handlingar hos Exempelskolan (2026:714 p. 2). För dem gäller bara SL 29:14 (äldre lydelse), PSL 6:12 och GDPR.
2. MÅSTE för handlingar från 2027-01-01 tillämpa OSL fullt (inkl. 8 kap. 2 §, 23 kap. 2 §, 25 kap.) och TF 2 kap. med lättnadsreglerna i SL 29:16–16 e under 2027–2028.

**B. Tjänstebegäran är inte en TF-begäran**
3. MÅSTE skilja två flöden: (a) "jag behöver detta för mitt arbete" = intern tjänstebegäran; (b) "jag begär som privatperson" = TF-begäran (från 2027). Fråga sökanden vilket. Blanda aldrig.
4. En TF-begäran från en anställd MÅSTE handläggas som alla andra: prövning, utlämnande, skriftligt avslag på begäran. Systemet får inte svara "du har ju själv åtkomst" (JO 9982-2024).
5. En tjänstebegäran BÖR kräva: vilken elev/vilket ärende, sökandens roll till eleven (t.ex. mentor, undervisande lärare, utredare av kränkning) och vad uppgiften ska användas till. Grunden är "normalt och behövligt" (prop. 1988/89:67 via SOU 2011:58) och GDPR art. 5.1 c.
6. MÅSTE låta en ansvarig person pröva tjänstebegäran (rektor eller den som äger uppgiften: kurator för kuratorns anteckningar osv.). Lämna ut den minsta del som räcker (utdrag, inte hela akten) – art. 5.1 c.

**C. Spärrar som följer av lag**
7. EMI (skolsköterska/skolläkare): MÅSTE vara en egen gren. Ingen utanför EMI får läsa EMI-journal (PDL 4:1, OSL 8:2 + 25:1 från 2027; PSL 6:12 före). Uppgift får lämnas ut bara efter EMI:s egen prövning: samtycke, eller 25 kap. 13 a § ("om det krävs […] för att en elev ska få nödvändigt stöd"), eller uppgiftsskyldighet (10:28).
8. Psykologens hälso- och sjukvårdsdokumentation (journal enligt PDL): MÅSTE ha samma åtkomstspärr som EMI-journal (PDL 4:1–3). Psykologens icke-vårdande anteckningar: 23:2 1 st., ingen OSL-gräns, men behovsstyrd åtkomst (art. 32).
9. Kuratorns och elevhälsans specialpedagogiska anteckningar: 23:2 1 st. (omvänt skaderekvisit). Ingen OSL-gräns mot lärare. MÅSTE ändå ha behörighet efter arbetsuppgift (art. 32, IMY DI-2019-7024). Utlämnande till lärare = kuratorns beslut efter menprövning, inte självbetjäning.
10. Särskilt stöd, åtgärdsprogram, kränkningsutredning, disciplinärenden: 23:2 2 st. Lärare med uppdrag kring eleven får del i den mån det är behövligt. Beslut om åtgärdsprogram är inte sekretessbelagt.
11. Orosanmälan: varje anställd MÅSTE kunna göra den själv (personlig plikt, 19:1 SoL). Systemet får inte kräva godkännande från chef för att anmälan ska kunna skickas. Åtkomst till skolans kopia BÖR begränsas till anmälaren, rektor och elevhälsan.
12. Polisanmälan: rektorns plikt (SL 6 a:10). Utlämnande till polis med stöd av OSL 10:24 (fängelse i straffskalan). Inte mot 25 kap.-uppgifter utom 10:21–23.
13. Uppgifter till BUP/habilitering/socialtjänst: BÖR gå via samtycke (eleven/vårdnadshavare), uppgiftsskyldighet (20:6 SoL) eller – bara för 23 kap.-uppgifter – generalklausulen 10:27. Aldrig 10:27 för EMI.

**D. Logg och kontroll**
14. MÅSTE logga varje läsning och varje utlämnande av elevuppgifter: vem, när, vilken handling, vilket syfte/vilken grund (art. 32 enligt IMY Vklass/DI-2019-7024).
15. MÅSTE för journaldelarna (EMI, psykolog-HSL) göra "systematiska och återkommande kontroller" av loggarna (PDL 4:3). BÖR göra samma stickprov för elevhälsans övriga anteckningar.
16. Loggen själv innehåller personuppgifter: åtkomst till loggen bara för den som följer upp.

**E. Roller**
17. Rektor får begära kuratorns/psykologens uppgifter "om de behövs för att kunna avgöra om eleven får rätt stöd" (Vägledningen s. 66) – men inte EMI-journal.
18. Revisor/huvudman (styrelse): ingen tillgång till elevhälsans innehåll utan behov; anonymiserat räcker normalt (art. 5.1 c).

---

## Osäkert (inte belagt)

1. **Vilket stycke i 23:2 gäller skolans kopia av en orosanmälan?** Ingen källa hittad. Beror sannolikt på var anmälan uppkom (elevhälsa → 1 st.; elevstöd → 2 st.; annars 3 st.).
2. **Specialpedagogens utredning enligt SL 3 kap. 7 §**: om den är "elevhälsa som avser specialpedagogisk insats" (1 st.) eller "särskild elevstödjande verksamhet i övrigt" (2 st.). Förarbetena säger bara att elevhälsans specialpedagogiska insats ligger i 1 st.
3. **Rättslig status för utbyte utöver "normalt och behövligt"** inom samma gren: förarbetena drar gränsen, men jag har ingen dom eller JO som säger att ett sådant utbyte är ett brott mot OSL (brottsligt röjande). Grunden som säkert binder systemet är GDPR art. 5 och 32.
4. **JO 1983/84 s. 262** har jag inte läst i original; citerat via Vägledningen. Samma för prop. 1988/89:67 och 1981/82:186 (citerade via SOU 2011:58) och prop. 2017/18:183 s. 64 (via prop. 2025/26:191).
5. **EMI hos enskild huvudman efter 2027:** OSL 25:1 blir tillämplig via 2:3 a, men PSL 6:12 säger fortfarande "För det allmännas verksamhet gäller offentlighets- och sekretesslagen" och har inte ändrats för enskilda skolhuvudmän (prop. 2025/26:191 nämner inte PSL). Om båda gäller parallellt är inte utrett. Praktiskt utfall är ungefär detsamma.
6. **Om olika skolenheter hos samma huvudman kan vara självständiga verksamhetsgrenar.** Ingen källa säger det; ingen säger motsatsen uttryckligen för enskilda huvudmän.
7. **Psykologens dubbla regim** (23:2 1 st. för sekretess men PDL för journal) kallas själv "inte självklar" av SOU 2011:58 s. 197; utredningen föreslog att PDL kunde behöva ändras. Ingen ändring hittad.
8. **Diarieföringsplikt för orosanmälan** före 2029 hos stor enskild huvudman: följer av SL 29:16–16 e under 2027–2028; jag har inte läst dessa paragrafer ordagrant i denna kontroll (finns i `docs/lagkallor/utdrag/skollag-29-15-16f.md`).
9. **Ingen SKR-källa** hittades för punkt 10.
10. **Hindsight/lokalt material** användes inte som källa; allt ovan är kontrollerat mot lagtext eller hämtade dokument.


---

## Tillägg 2026-11-20: tre roller lämnar ut, och bara visning

Användaren beslutade 2026-11-20 att registratorn, rektorn och elevhälsan alla ska kunna lämna ut, i ett steg, för att
det ska gå snabbt (se planen `docs/plan/2026-11-19_tjanstebehov.md`, *Beslut 2026-11-20*).

- **Laglig grund:** det finns ingen OSL-gräns mellan kurator, psykolog, specialpedagog och övrig skolpersonal (punkt 2
  ovan). Att en annan roll än elevhälsan lämnar ut en handling som redan finns i diariet strider därför inte mot en
  sekretessgräns. Uppgifter på nivån Elevhälsan har omvänt skaderekvisit (23 kap. 2 § första stycket OSL): den som
  lämnar ut ska kunna säga att personen behöver dem och att det står klart att eleven inte lider men. Därför kryssar den
  som beslutar i det, och beslutet loggas.
- **Risk att känna till:** Vägledningen för elevhälsan (s. 66) beskriver att det är skolpsykologen, kuratorn och
  specialpedagogen som "kan [...] lämna ut" och "måste normalt inte göra det". Att registratorn lämnar ut sådana uppgifter
  är alltså inte vad vägledningen beskriver som det vanliga. Handboken säger därför: fråga elevhälsan om du är osäker.
- **Patientjournaler** (PDL 4 kap.) finns inte i diariet. Skolsköterskan och skolläkaren har ett eget journalsystem
  (användaren 2026-11-20). En handling markerad 25 kap. OSL lämnas aldrig ut den här vägen.
- **Bara visning i 7 dagar:** att handlingen bara visas som bilder i systemet, utan nedladdning, minskar risken att
  uppgifterna sprids till en molntjänst eller en privat enhet (GDPR art. 5.1 f och 32). Det hindrar inte en skärmbild;
  därför står det på sidan att uppgifterna bara får användas för arbetet.
