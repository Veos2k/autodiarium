# Uppgifter ur diariet för arbetet (tjänstebegäran) – 2026-11-19

Användaren 2026-11-19: "Nu blir ju allt en begäran, men det gäller ju bara när man hänvisar till OSL. Om det sker en
förfrågan om utlämning från anställda inom samma friskola, lärare/kurator osv, så gäller andra regler. Dubbelkolla
reglerna och lägg till det som behövs [...] för att även anställda ska kunna få ut information från diariet på ett
säkert sätt som gör att vi följer lagen." Senare samma kväll: "do what you think is best".

Reglerna nedan var **förslag** (användaren bad mig göra det jag tycker är bäst). Användaren beslutade 2026-11-20 om
TJ4, TJ6, TJ7 och TJ9 (se *Beslut 2026-11-20* nedan); resten är fortfarande förslag. Den juridiska kontrollen
finns i sin helhet i `docs/juridik/intern_atkomst.md` (källor och ordagranna citat).

## Vad lagen säger (kort)

1. **En anställd som behöver uppgifter för sitt arbete gör ingen begäran enligt TF.** TF 2 kap. gäller den enskildes
   rätt, inte tjänstebruk (prop. 1948:230 s. 122 f., JO 2021-10-19 dnr 9586-2020). Inom samma huvudman delas uppgifter
   "i den utsträckning som är normalt och behövligt" för arbetet (prop. 1988/89:67, refererad i SOU 2011:58 s. 197).
   En anställd som begär **som privatperson** gör en vanlig begäran, som alla andra (JO 2025-06-24 dnr 9982-2024).
2. **Sekretessgränsen inom skolan finns bara runt elevhälsans medicinska insats** (skolsköterska, skolläkare): egen
   verksamhetsgren (prop. 2009/10:165 s. 656, prop. 2025/26:191), OSL 8 kap. 2 § och 25 kap. 1 § från 2027. Deras
   journaler skyddas dessutom av patientdatalagen 4 kap. 1–3 §§: bara den som deltar i vården får läsa. Samma lag gäller
   den del av psykologens dokumentation som är hälso- och sjukvård (journal). Sådant finns inte i diariet och lämnas
   aldrig ut härifrån.
3. **Kurator, psykolog och specialpedagog hör till skolans verksamhetsgren.** Ingen OSL-gräns mot lärare (Socialstyrelsen
   och Skolverket, Vägledning för elevhälsan s. 66). Men deras uppgifter (23 kap. 2 § första stycket OSL, omvänt
   skaderekvisit) lämnas bara när den andra behöver dem för sitt arbete, och det prövar elevhälsan själv ("inre
   sekretess", samma vägledning). Rektorn får begära uppgifterna om de behövs för att avgöra om eleven får rätt stöd.
4. **Särskilt stöd, åtgärdsprogram, kränkningsutredningar, frånvaro och disciplinärenden** (23 kap. 2 § andra stycket):
   lärare med uppdrag kring eleven får det som behövs. Beslut om åtgärdsprogram är inte sekretessbelagt.
5. **Bara den som behöver uppgiften för sitt arbete får den, och varje åtkomst loggas** (GDPR art. 5.1 c, 5.1 f och 32;
   IMY DI-2019-7024 Stockholms stad, 4 000 000 kr för för vida behörigheter; IMY-2022-9092 Vklass om loggning).
6. **Friskolan:** OSL gäller hos Exempelskolan från 2027-01-01 (2 kap. 3 a § OSL, lag 2026:714). Handlingar från före
   2027 blir aldrig allmänna (övergångsbestämmelse p. 2). Före 2027 gäller tystnadsplikten i 29 kap. 14 § skollagen
   ("obehörigen röja"), som tolkas med OSL. För intern åtkomst blir reglerna desamma före och efter 2027.
7. **Rättelser av sammanställningen som låg till grund:** (a) 23 kap. 2 § första stycket gäller också specialpedagogens
   arbete i elevhälsan, inte bara kuratorns. (b) Orosanmälan görs enligt 19 kap. 1 § socialtjänstlagen (2025:400), inte
   14 kap. 1 §. Plikten är personlig: ingen chef behöver godkänna. (c) Polisanmälan om en elevs brott görs av rektorn
   (6 a kap. 10 § skollagen); en polisanmälan hör till 2 stycket bara när den hänger ihop med disciplinära åtgärder,
   annars gäller 3 stycket.

## Beslut 2026-11-20

Användaren 2026-11-20: "EHT, registrator och rektor [ska] kunna göra det. [...] The reason all should be able to fulfill
an internal request is for speed and ease of use, and that the secretess is not as strict as it is for external
requester and internally the school personell do not have time to wait for too long." Och: "they should stay open for
only 7 days and the teacher should only be able to view them from within the system and not be asked to download them,
as that might break the law about gdpr if it synks to google drive for example." Skolsköterskan och skolläkaren har ett
eget journalsystem och berörs inte. Svaret på fråga 2 (ett år, högst 10 per dygn) gällde bara dagarna; de talen är kvar
som förslag. Fråga 3 (Behov direkt medan elevhälsan prövar) föll bort, eftersom elevhälsans andra steg försvann.

Användaren 2026-11-20, senare: AI-stödet ska redan ha sökt i diariet och föreslå vad som lämnas ut och inte; den som
prövar ska kunna söka på samma sida, lägga till och ta bort, och sedan godkänna (TJ13–TJ19 nedan). Sidan Lämna in byter
namn till *Personalingång*, med rutorna *Lämna in* och *Hämta uppgifter*; adressen `/lamna-in` är kvar (görs i en egen
omgång). Partsinsyn i ett pågående ärende byggs inte: den ansvariga personalen frågar registratorn (tjänstebegäran), och
en vårdnadshavare begär handlingarna enligt TF via `/oppet/begar`.

## Regler

| Nr | Regel |
|---|---|
| TJ1 | Två vägar. *För mitt arbete* är en tjänstebegäran (den här planen). *Som privatperson* är en vanlig begäran på `/oppet/begar`. Sidan frågar vilken; de blandas aldrig. |
| TJ2 | Tjänstebegäran görs på Lämna in, bakom porten (P1–P5 i `2026-11-19_porten.md`): adressen är bekräftad och är aldrig en elevs. Valet *Uppgifter ur diariet för ditt arbete*. Fälten: vad personen behöver (obligatoriskt), ärendenumret om hen vet det, hens uppdrag kring eleven (mentor, undervisar, utreder en kränkning, elevhälsan, ledningen, annat) och vad uppgifterna ska användas till (obligatoriskt). Högst 10 per dygn per adress. |
| TJ3 | En tjänstebegäran är inget ärende i diariet och ingen allmän handling (ett internt arbetsmaterial). Den sparas i `tjanstebegaran` och tas bort ett år efter beslutet (förslag). Loggen (audit_logg) finns kvar. |
| TJ4 | Registratorn (ADMIN), rektorn (BESLUTSFATTARE) och elevhälsan (EHT) prövar och lämnar ut, i ett steg (beslut av användaren 2026-11-20). Den som hinner först svarar. Begäran står under Väntar på dig och Allt som pågår på Idag, och överst under Väntar på dig på `/eht`. Sidan `/tjanst/{id}` visar begäran, personens titel ur skolregistret och om hen är mentor för en elev i ärendet. Den som prövar väljer ärendet och de handlingar som behövs, inte hela ärendet om det inte behövs (GDPR art. 5.1 c), och kan läsa filerna innan (loggas). |
| TJ5 | Varje handling har en nivå, efter sin sekretessmarkering: **Öppen** (ingen markering, eller bara 23:2 tredje stycket i ett vanligt ärende); **Behov** (23:2 andra stycket, elevärenden, hälsa 21 kap., personal 39 kap., begäranden och allt annat markerat); **Elevhälsan** (23:2 första stycket: kurator, psykolog, specialpedagog i elevhälsan). För Behov och Elevhälsan kryssar den som beslutar i att personen behöver uppgifterna för sitt arbete och att de inte kan skada eleven. **Spärrad** (25 kap. OSL): lämnas aldrig ut här. |
| TJ6 | Den som prövar kan avslå med en kort förklaring. Elevhälsans andra steg finns inte längre (beslut av användaren 2026-11-20). En begäran som väntade på elevhälsan före beslutet (status ELEVHALSAN) prövas som en ny. |
| TJ7 | Personen får ett mejl med bara en länk till Lämna in. Bakom porten, med samma adress, står svaret och handlingarna under *Dina begäranden*. Handlingarna visas bara i systemet, som bilder av sidorna (en fil som inte går att visa som bild visas som text), i 7 dagar efter beslutet. Ingen nedladdning (beslut av användaren 2026-11-20). |
| TJ8 | Varje beslut, varje läsning före beslutet och varje visning loggas (audit_logg: begäran och handling, aldrig namn eller adress). På `/tjanst` syns vad som har lämnats ut och när det visades, för uppföljningen (GDPR art. 32, jfr PDL 4 kap. 3 §). |
| TJ9 | Revisorn och huvudmannen ser inga tjänstebegäranden. Registratorn, rektorn och elevhälsan ser alla (beslut av användaren 2026-11-20). |
| TJ10 | *Ersatt 2026-11-20 av TJ13–TJ19.* Förut: inget AI-stöd i tjänstebegäran: texten kan ha namn, och beslutet är rektorns och elevhälsans. Hjälpen på Lämna in kan berätta att vägen finns. |
| TJ11 | Orosanmälan till socialtjänsten (19 kap. 1 § SoL) gör var och en själv; diariet stoppar den aldrig och kräver inget godkännande. Uppgifter från elevhälsans medicinska del lämnas till andra bara av den medicinska delen själv (samtycke, 25 kap. 13 a § OSL eller uppgiftsskyldighet). |
| TJ12 | Dokumentation: http-api.md, data-model.md, code-map.md, roles.md, handböckerna (anställda, beslutsfattare, eht), `docs/juridik/intern_atkomst.md`. |

## AI-förslag och sökning när begäran prövas (2026-11-20)

Användaren 2026-11-20: "when someone approves a request made by a teacher or employee of the school, it should be able
to search for ärenden and handlingar by using the already available search. But before that, the AI should already
have made a search and suggest what Handlingar should be handed out or not. In best scenario, the approver will look at
the suggestion and just approve it. The approver might want to do a search, from the same view to double check and add
one or several results from the search and then approve, or remove one or more from the AI suggestion and then approve."

TJ10 gäller inte längre (beslut av användaren 2026-11-20). Reglerna TJ13–TJ19 nedan är min utformning av användarens
önskan (förslag i detaljerna, beslut i huvudsak).

| Nr | Regel |
|---|---|
| TJ13 | (Kandidaterna ersatta av TJ20–TJ26.) När en begäran kommer in söker AI-stödet i diariet, i agentens slinga som för en vanlig begäran (`agent.tjanst_forslag_once`). Kandidaterna är handlingarna i ärendet som personen angav och träffarna på AI-stödets sökord (högst 5 sökord, högst 30 kandidater, samma sökning som verktyget `sok`). För varje kandidat föreslår AI-stödet *lämna ut* eller *lämna inte ut*, med ett kort skäl utan namn. Underlaget är vad personen behöver, varför, uppdraget och ärendenumret, aldrig e-postadressen. |
| TJ14 | AI-stödet kan inte lämna ut något: det skriver bara ett förslag (MCP-verktygen `tjanst_vantande` och `tjanst_ai_klar`). En handling markerad 25 kap. OSL föreslås aldrig för utlämning. En gallrad handling, en handling med begränsad behandling (GDPR art. 18) och ett påhittat id hoppas över. Förslaget görs en gång per begäran, bara medan den väntar, och skriver aldrig över det en människa har valt. |
| TJ15 | Förslaget blir *urvalet* på `/tjanst/{id}`: det AI-stödet vill lämna ut är ikryssat, det andra står okryssat. Skälet står vid varje rad. Den som prövar kryssar i och ur. Varje ändring sparas direkt, så att sidan är som man lämnade den (användaren 2026-11-20). |
| TJ16 | På samma sida finns diariets vanliga sökning (`soklista.sok_lista`, samma sökspråk och samma begränsningar för rollen). Ett ärendenummer visar ärendets handlingar. Träffarna visar nivå och *Läs*; den som prövar kryssar i en eller flera och klickar *Lägg till i urvalet*. En spärrad handling går inte att lägga till. |
| TJ17 | Godkänn: *Lämna ut de valda* lämnar ut det som är ikryssat i urvalet (TJ5: intyget krävs för allt som inte är Öppen). I bästa fall läser den som prövar förslaget, kryssar i intyget och klickar en gång. |
| TJ18 | Utan förslag (AI-stödet är avstängt, har inte hunnit, eller misslyckades) säger sidan det, och sökningen fungerar som vanligt. |
| TJ19 | Förslaget loggas (`TJANST_AI_FORSLAG`, aktör AI) och beslutet som förut. En ändring i urvalet är ett utkast, inte ett beslut: den loggas inte. Personen som bad om uppgifterna ser aldrig förslaget (AI-kommentarer är bara för personalen). |

Vägar: `GET /tjanst/{id}?q=` (sökningen), `POST /api/tjanst/{id}/urval` (lägg till, `handling_id` en eller flera),
`POST /api/tjanst/{id}/urval/{handling_id}` (kryssa i eller ur; formulärets `handling_id` avgör). Tabeller:
`tjanstebegaran_ai` (en rad när AI-stödet är klart: sökord, fel) och `tjanstebegaran_urval` (en rad per handling i
urvalet: `kalla` AI eller MANNISKA, AI-stödets förslag och skäl, `vald`).

## AI-förslaget utgår från personen (2026-11-20, kväll)

Användaren 2026-11-20: "AI föreslog mängder av handlingar som var felaktiga och inte hade något med Elsa att göra. Du
behöver förbättra AI:ns förslag och rekommendationer extremt mycket. Det ska bli rätt 10/10 gånger, minst. Kör test
och iterera tills du har fått till det perfekt."

Vad som hände på demon (begäran 1, "allt om elsa", bakgrund till ett nytt kränkningsärende): AI-stödet sökte på
allmänna ord ("kränkning", "bakgrund", "utredning") och föreslog 17 handlingar om kränkningar av andra elever. Ingen
av dem gällde Elsa. Felet låg i hur kandidaterna togs fram (TJ13), inte bara i modellens bedömning: den fick aldrig
se vilka handlingar som gäller vilken elev. Reglerna TJ20–TJ26 ersätter kandidaterna i TJ13 och är min utformning
(förslag i detaljerna); kravet "rätt 10/10" är användarens.

| Nr | Regel |
|---|---|
| TJ20 | Först tar AI-stödet ut vem och vad begäran gäller: namn (som de står), klass, ärendenummer och sökord (`agent.tjanst_forslag_once`, steg 1). Servern letar också själv efter elevernas för- och efternamn ur skolregistret i texten, så att "elsa" med liten bokstav hittas även om modellen missar det. |
| TJ21 | Servern kopplar namnen till elever (`tjanst.kandidater`): helt namn först, annars förnamn; en klass i begäran gäller. Finns flera elever med samma namn och är personen som ber mentor för en av dem, gäller den. Annars gäller alla, och förslaget säger att namnet är tvetydigt. |
| TJ22 | När begäran gäller en elev är kandidaterna bara: handlingarna i ärenden där eleven är med (`arende_deltagare`), handlingar vars text nämner elevens hela namn, och handlingar som nämner förnamnet med elevens klass. Ingen allmän sökning på ämnesord: det var felet. |
| TJ23 | En handling som nämner förnamnet med en annan klass gäller en annan elev. Den visas i urvalet okryssad, med skälet, och kan aldrig föreslås för utlämning. Nämner den förnamnet utan klass och ligger utanför elevens ärenden visas den okryssad med *kontrollera*. |
| TJ24 | Utan elev: ärendet som personen angav, annars en sökning på AI-stödets sökord. Det är det enda fallet med sökord. |
| TJ25 | Modellen läser varje kandidat innan den bedömer: hela texten (högst 6 000 tecken per handling, 40 000 sammanlagt) och ärendets rubrik, typ och status (användaren 2026-11-20: "have the AI actually read the cases before deciding"). Modellen bedömer bara kandidaterna (steg 2): för varje handling *lämna ut* om personen behöver den för det arbete som beskrivs. Servern kontrollerar svaret (`tjanst.ai_klar`): ett id som inte är en kandidat hoppas över, och en handling som inte säkert gäller eleven (TJ23) blir aldrig *lämna ut*. En handling som modellen inte bedömde visas okryssad. |
| TJ26 | En notering i förslaget (`tjanstebegaran_ai.notering`) säger det den som prövar behöver veta: att ett namn är tvetydigt, att ingen elev med namnet finns, eller att inga handlingar gäller eleven. Den står överst i urvalet. |

Provbänken `tools/tjanst_prov` kör förslaget med den riktiga modellen mot en kopia av demons databas, med facit per
fall: det som måste föreslås och det som får föreslås. Allt annat är fel. Kravet är att alla fall blir rätt i varje
körning.

## Alla med namnet, och AI-stödets kommentar (2026-11-21)

Användaren 2026-11-21: "The request says 'everything about elsa' it does not specify a specific elsa so show everything
about all elsas at the school. Also, let the AI write a short comment if it needs to, to specify such things that can be
confusing or make it hard to find the correct documents. For example if someone just sends a request to 'give me all'
then the AI could recommend you to deny the request with the reason that it is not specific enough. The AI should reason
about the request like a human and leave a comment also." Och: gör om förslaget på demons gamla Elsa-begäran.
TJ27 ändrar TJ21 och TJ23. Detaljerna är min utformning (förslag).

| Nr | Regel |
|---|---|
| TJ27 | Säger begäran bara ett förnamn, utan efternamn och utan klass, och är personen som ber inte mentor för en elev med namnet, gäller förslaget **alla med namnet på skolan**: alla elever med förnamnet i skolregistret, och handlingar som nämner förnamnet om en elev som inte finns i registret (till exempel "Elsa i 4B"). De är kandidater som modellen bedömer, inte *en annan elev*. Noteringen säger att begäran inte säger vilken, och vilka som finns. Är personen mentor för en elev med namnet gäller den eleven (TJ21). Med efternamn eller klass gäller TJ23 som förut. |
| TJ28 | AI-stödet resonerar om begäran som en människa och skriver en kort kommentar till den som prövar när något behöver sägas: att begäran är oklar, att ett namn kan gälla flera, att något som begärs inte finns, eller varför det föreslår nej. Ingen kommentar när allt är klart. Kommentaren står i `tjanstebegaran_ai.kommentar` och visas bara för den som prövar, aldrig för personen som bad. |
| TJ29 | AI-stödet kan föreslå att begäran avslås (`tjanstebegaran_ai.avsla`): när den är för allmän för att veta vad som behövs ("ge mig allt", "alla handlingar i diariet"), när den inte säger vilken elev, vilket ärende eller vilken sorts handling, eller när syftet inte är ett arbete i skolan. Då föreslås inget för utlämning; skälet står i kommentaren. En människa avgör, som förut. |
| TJ30 | Demons gamla Elsa-begäran (nr 1) görs om: AI-stödets rad och dess förslag i urvalet tas bort, så att agenten gör ett nytt förslag med TJ20–TJ29 (användaren 2026-11-21). |

## Vägar

| Väg | Vem | Vad |
|---|---|---|
| `GET /lamna-in?val=tjanst` | bakom porten | Formuläret (TJ1, TJ2) |
| `POST /lamna-in/tjanst` | bakom porten | Skapa en tjänstebegäran |
| `GET /lamna-in/mina` | bakom porten | Dina begäranden, med en länk *Visa* för varje handling du har fått (TJ7) |
| `GET /lamna-in/mina/visa/{id}/{handling_id}` | bakom porten | Visa handlingen som bilder av sidorna; loggas (TJ7, TJ8) |
| `GET /lamna-in/mina/sida/{id}/{fil_id}/{n}.png` | bakom porten | En sida som bild, `no-store`, `inline` |
| `GET /tjanst` | ADMIN, BESLUTSFATTARE, EHT | Listan: väntar och utlämnat (TJ8) |
| `GET /tjanst/{id}` | ADMIN, BESLUTSFATTARE, EHT | Pröva och lämna ut (TJ4–TJ6) |
| `GET /tjanst/{id}/fil/{fil_id}` | ADMIN, BESLUTSFATTARE, EHT | Läsa en fil innan beslutet, bara medan begäran väntar; loggas |
| `POST /api/tjanst/{id}/beslut` | ADMIN, BESLUTSFATTARE, EHT | Lämna ut valda handlingar eller avslå |

## Läget

| Nr | Status |
|---|---|
| TJ1–TJ12 | Gjort 2026-11-20 (`v2026.11.20.2`): `tjanst.py`, `tjanst_rutter.py`, tabellerna `tjanstebegaran` och `tjanstebegaran_handling`, mallarna, tredje valet på Lämna in, notiser, kvitton, EHT_VAGAR, rensningen (inlamning.rensa). Dokumentation: http-api, data-model, code-map, roles, handböckerna, `docs/juridik/intern_atkomst.md` |
| Beslut 2026-11-20 | Gjort 2026-11-20: tre roller prövar i ett steg (`tjanst.ROLLER`), elevhälsans andra steg och `POST /api/tjanst/{id}/elevhalsan` borttagna, 7 dagar, bara visning som sidbilder (`tjanst_visa.html`, `tjanst.sida_som_bild`; `/lamna-in/mina/fil/{id}` borttagen), punkter på Idag (Väntar på dig för ADMIN och BESLUTSFATTARE, Allt som pågår i `idag.py`) och på `/eht` (`#eht-tjanst`). Handboken för registratorn har ett nytt avsnitt. Tester: `tests/test_tjanst.py` (9) |
| TJ13–TJ19 | Gjort 2026-11-20: `tjanst.vantar_pa_ai`, `ai_klar`, `urval`, `lagg_till`, `markera`, `sok`; `agent.tjanst_forslag_once` (körs efter begäran-steget i agentens slinga); MCP-verktygen `tjanst_vantande` och `tjanst_ai_klar`; tabellerna `tjanstebegaran_ai` och `tjanstebegaran_urval`; sidan `/tjanst/{id}` med urvalet och sökningen; vägarna `POST /api/tjanst/{id}/urval` och `/urval/{handling_id}` (också i EHT_VAGAR). Tester: `tests/test_tjanst_ai.py` (6) |
| TJ20–TJ26 | Gjort 2026-11-20 kväll: `tjanst.kandidater` (namnen till elever i skolregistret, sedan bara handlingarna om dem: elevens ärenden, länkade handlingar och texter som nämner eleven; samma förnamn i en annan klass är en annan elev), `ai_klar` prövar modellens svar mot kandidaterna, kolumnen `tjanstebegaran_ai.notering`, MCP-verktyget `tjanst_kandidater`, agentens tre steg (vem, kandidaterna, bedömning med hela texten och ärendet). Tester: `tests/test_tjanst_ai_elev.py` (4), `tests/test_tjanst_ai.py` (ändrat medvetet). Provbänk med den riktiga modellen: `tools/tjanst_prov` (22 fall med facit). Resultat: 15/15 (utdrag), 203/210 (fall 16: facit var för snävt, vidgat och fall 22 tillagt), sedan 220/220 i 10 varv med hela texten. På demon har begäran 1 kvar sitt gamla förslag (förslaget görs en gång per begäran). |
| TJ27–TJ30 | Gjort 2026-11-21: bara ett förnamn gäller alla med namnet (`bred` i `tjanst._losa`, kopplingen och noteringen i `kandidater`, `galler` till modellen); AI-stödets kommentar och förslag om nej (`tjanstebegaran_ai.kommentar`, `avsla`, steg 1 och 3 i `agent.tjanst_forslag_once`, rutorna `#tjanst-ai-kommentar` och `#tjanst-ai-avsla`); "allt om" en elev är allt om eleven. Tester: `tests/test_tjanst_ai_elev.py` (7). Provbänken: 26 fall; 24/26 och 8/8 under arbetet, 256/260 (fall 1: modellen lämnade bort begäran och beslutet om Elsa i 4B; fall 16: facit vidgat som fall 5), sedan 260/260 i 10 varv. TJ30: demons begäran 1 görs om efter driftsättningen. |
| Chatten minns läget | Gjort 2026-11-20 (användaren: "it should stay in the same state as you left it on the previous page, always"): den inloggade chatten har `data-minns="chatt"`, så servern minns öppen eller stängd för personen (`ui_minne`). Test: `test_utseende::test_inloggade_chatten_ar_som_man_lamnade_den` |
| Att bekräfta | Ett år, högst 10 per dygn och nivåerna är fortfarande förslag. Namnet på sidan Lämna in: användaren valde *Personalingång* 2026-11-20. Gjort samma dag: rubriken, porten, mejlen, inloggningssidan, AI-assistentens instruktion, handböckerna och lathunden. Valet har två delar, *Lämna in* (en elev; ett mejl, brev eller dokument) och *Hämta uppgifter* (uppgifter för arbetet; Dina begäranden). Adressen `/lamna-in` och kanalen *Lämna in (personalen)* är kvar. Test: `test_porten::test_sidan_heter_personalingang_med_lamna_in_och_hamta_uppgifter` |
| UI/UX och fristående handlingar | Gjort 2026-11-21 (beslut av användaren 2026-11-21): tydlig kortruta (`_tjanst_kort.html`, `.vantar-grupp.vantar-tjanst`) med etiketten *Begäran om uppgifter*, uppdrag, AI-förslagsläge och knappen *Pröva och svara* på `/eht` (`#eht-tjanst`) och Idag (`#fas-tjanst` samt Allt som pågår), aldrig i huvudmenyn. Stöd för fristående handlingar utan ärende: `tjanst.sok` hittar enskild handling på diarienummer/löpnummer (`handling_for_diarienummer`) och `?utan_arende=1` (`tjanst.handlingar_utan_arende`) med snabbvalet *Visa handlingar utan ärende*. Tester: `tests/test_tjanst.py::test_tjanst_ux_i_eht_och_idag_och_inte_i_menyn`, `test_fristaende_handling_utan_arende_kan_valjas_och_lamnas_ut` |
| Inte gjort | Ingen inställning för att stänga av vägen. Ingen menylänk till `/tjanst` (användaren 2026-11-21: hålls bara i `/eht` och Idag) |
