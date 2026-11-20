# Uppgifter ur diariet för arbetet (tjänstebegäran) – 2026-11-19

Användaren 2026-11-19: "Nu blir ju allt en begäran, men det gäller ju bara när man hänvisar till OSL. Om det sker en
förfrågan om utlämning från anställda inom samma friskola, lärare/kurator osv, så gäller andra regler. Dubbelkolla
reglerna och lägg till det som behövs [...] för att även anställda ska kunna få ut information från diariet på ett
säkert sätt som gör att vi följer lagen." Senare samma kväll: "do what you think is best".

Reglerna nedan är **förslag, inte beslutat** (användaren bad mig göra det jag tycker är bäst). Den juridiska kontrollen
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
6. **Friskolan:** OSL gäller hos Birkaskolan från 2027-01-01 (2 kap. 3 a § OSL, lag 2026:714). Handlingar från före
   2027 blir aldrig allmänna (övergångsbestämmelse p. 2). Före 2027 gäller tystnadsplikten i 29 kap. 14 § skollagen
   ("obehörigen röja"), som tolkas med OSL. För intern åtkomst blir reglerna desamma före och efter 2027.
7. **Rättelser av sammanställningen som låg till grund:** (a) 23 kap. 2 § första stycket gäller också specialpedagogens
   arbete i elevhälsan, inte bara kuratorns. (b) Orosanmälan görs enligt 19 kap. 1 § socialtjänstlagen (2025:400), inte
   14 kap. 1 §. Plikten är personlig: ingen chef behöver godkänna. (c) Polisanmälan om en elevs brott görs av rektorn
   (6 a kap. 10 § skollagen); en polisanmälan hör till 2 stycket bara när den hänger ihop med disciplinära åtgärder,
   annars gäller 3 stycket.

## Regler

| Nr | Regel |
|---|---|
| TJ1 | Två vägar. *För mitt arbete* är en tjänstebegäran (den här planen). *Som privatperson* är en vanlig begäran på `/oppet/begar`. Sidan frågar vilken; de blandas aldrig. |
| TJ2 | Tjänstebegäran görs på Lämna in, bakom porten (P1–P5 i `2026-11-19_porten.md`): adressen är bekräftad och är aldrig en elevs. Valet *Uppgifter ur diariet för ditt arbete*. Fälten: vad personen behöver (obligatoriskt), ärendenumret om hen vet det, hens uppdrag kring eleven (mentor, undervisar, utreder en kränkning, elevhälsan, ledningen, annat) och vad uppgifterna ska användas till (obligatoriskt). Högst 10 per dygn per adress. |
| TJ3 | En tjänstebegäran är inget ärende i diariet och ingen allmän handling (ett internt arbetsmaterial). Den sparas i `tjanstebegaran` och tas bort ett år efter beslutet (förslag). Loggen (audit_logg) finns kvar. |
| TJ4 | Rektorn (rollen BESLUTSFATTARE) prövar. Punkten står under Väntar på dig. Sidan `/tjanst/{id}` visar begäran, personens titel ur skolregistret och om hen är mentor för en elev i ärendet. Rektorn väljer ärendet och de handlingar som behövs, inte hela ärendet om det inte behövs (GDPR art. 5.1 c). |
| TJ5 | Varje handling har en nivå, efter sin sekretessmarkering: **Öppen** (ingen markering, eller bara 23:2 tredje stycket i ett vanligt ärende); **Behov** (23:2 andra stycket, elevärenden, hälsa 21 kap., personal 39 kap., begäranden och allt annat markerat): rektorn kryssar i att personen behöver uppgifterna för sitt arbete; **Elevhälsan** (23:2 första stycket: kurator, psykolog, specialpedagog i elevhälsan): bara någon i elevhälsan (rollen EHT) får lämna ut, efter att ha prövat behovet och men, eller med samtycke från eleven eller vårdnadshavaren; **Spärrad** (25 kap. 1 §: elevhälsans medicinska insats): lämnas aldrig ut här. Personen får fråga skolsköterskan eller skolläkaren, som prövar själv. |
| TJ6 | Rektorn kan avslå med en kort förklaring. Väljer rektorn handlingar på nivån Elevhälsan går de till elevhälsan, som säger ja eller nej för varje. Resten lämnas ut direkt. |
| TJ7 | Personen får ett mejl med bara en länk till Lämna in. Bakom porten, med samma adress, står svaret och handlingarna under *Dina begäranden*. Handlingarna kan öppnas i 14 dagar efter beslutet (förslag). |
| TJ8 | Varje beslut och varje gång en handling öppnas loggas (audit_logg: begäran och handling, aldrig namn eller adress). Rektorn ser på `/tjanst` vad som har lämnats ut och när det öppnades, för uppföljningen (GDPR art. 32, jfr PDL 4 kap. 3 §). |
| TJ9 | Revisorn och huvudmannen ser inga tjänstebegäranden. Registratorn ser dem inte heller (de gäller elevernas och personalens uppgifter; rektorn prövar). |
| TJ10 | Inget AI-stöd i tjänstebegäran: texten kan ha namn, och beslutet är rektorns och elevhälsans. Hjälpen på Lämna in kan berätta att vägen finns. |
| TJ11 | Orosanmälan till socialtjänsten (19 kap. 1 § SoL) gör var och en själv; diariet stoppar den aldrig och kräver inget godkännande. Uppgifter från elevhälsans medicinska del lämnas till andra bara av den medicinska delen själv (samtycke, 25 kap. 13 a § OSL eller uppgiftsskyldighet). |
| TJ12 | Dokumentation: http-api.md, data-model.md, code-map.md, roles.md, handböckerna (anställda, beslutsfattare, eht), `docs/juridik/intern_atkomst.md`. |

## Vägar

| Väg | Vem | Vad |
|---|---|---|
| `GET /lamna-in?val=tjanst` | bakom porten | Formuläret (TJ1, TJ2) |
| `POST /lamna-in/tjanst` | bakom porten | Skapa en tjänstebegäran |
| `GET /lamna-in/mina` | bakom porten | Dina begäranden och de handlingar du har fått (TJ7) |
| `GET /lamna-in/mina/fil/{fil_id}` | bakom porten | Öppna en handling du har fått; loggas (TJ8) |
| `GET /tjanst` | BESLUTSFATTARE, EHT | Listan: väntar och utlämnat (TJ8) |
| `GET /tjanst/{id}` | BESLUTSFATTARE; EHT när den väntar på elevhälsan | Pröva (TJ4–TJ6) |
| `POST /api/tjanst/{id}/beslut` | BESLUTSFATTARE | Lämna ut valda handlingar eller avslå |
| `POST /api/tjanst/{id}/elevhalsan` | EHT | Ja eller nej för handlingar på nivån Elevhälsan |
| `GET /tjanst/{id}/fil/{fil_id}` | BESLUTSFATTARE, EHT | Elevhälsan läser en handling som rektorn har skickat till den, innan den prövar (TJ6). Bara de filerna; loggas |

## Läget

| Nr | Status |
|---|---|
| TJ1–TJ12 | Gjort 2026-11-20: `tjanst.py`, `tjanst_rutter.py`, tabellerna `tjanstebegaran` och `tjanstebegaran_handling`, mallarna `tjanst_lamna.html`, `tjanst.html`, `tjanst_lista.html`, tredje valet på Lämna in, punkter under Väntar på dig (rektorn, elevhälsan), notiser, kvitton, EHT_VAGAR, rensningen (inlamning.rensa). Tester: `tests/test_tjanst.py` (8). Dokumentation: http-api, data-model, code-map, roles, handböckerna (anställda, beslutsfattare, eht), `docs/juridik/intern_atkomst.md` |
| TJ6 (tillägg) | Elevhälsan kan inte öppna vanliga handlingar i diariet. Den läser därför bara de filer som rektorn har skickat till den, på `/tjanst/{id}/fil/{fil_id}`, och varje läsning loggas (`TJANST_LAST`) |
| Att bekräfta | Hela planen är förslag: nivåerna, 14 dagar, ett år, högst 10 per dygn, att registratorn inte ser begärandena, och att elevhälsans BEHOV-handlingar lämnas ut direkt medan den prövar sina egna |
| Inte gjort | Rektorn hittar listan `/tjanst` från en begärans sida, inte från menyn. Handlingar utan ärende går inte att välja (bara via ärendenummer). Ingen inställning för att stänga av vägen |
