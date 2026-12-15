# Swift-Qwen4: provbänkarna inför driften (2026-12-15)

Uppdrag från användaren 2026-12-15: ställ in den nya modellen (Swift-Qwen4 på llamAmpere, port 8080, 4 platser) så att
den klarar alla provbänkar: klassning, tjänst, begäran, granskning, maskning och chatt. Instruktionerna ändras bara med
allmänna regler, inte med regler för ett enskilt fall i provet.

## Regler

| Nr | Regel |
|---|---|
| SQ1 | Kinesiska, japanska och koreanska tecken spärras i alla frågor till modellen, också bildfrågan (ask_vision). Spärren är en lista med token-id i en fil per modell: `DIARIUM_LLM_SPARRA_TOKEN`. Filen görs med `tools/sparra_token.py`. Listan skickas som `logit_bias` i listform; i ordboksform tar den 5–7 s per fråga. Skäl: modellen skrev ibland kinesiska ord mitt i en svensk text. Listan täcker alla CJK-token i ordlistan (65932) och de 623 bytestoken som börjar ett sådant tecken; kontrollerat 2026-12-15. Test: `tests/test_llm_sparrade.py`, `tests/test_llm_sparrade_vision.py`. |
| SQ2 | Begäran: steget som väljer handlingar tänker (BV11 i `2026-12-02_begaran_ai_soker_i_varv.md`). Det ersätter BV10 för det steget. `DIARIUM_BEGARAN_VAL_TANKE=0` stänger av. Test: `tests/test_begaran_val.py`. |
| SQ3 | Chatten tänker på låg nivå som förut. Medel provades och blev inte bättre (fler påhittade hänvisningar). |
| SQ4 | Chatten nämner en paragraf bara om den stod i ett verktygssvar eller i instruktionen; annars bara kapitlet. Hela svaret på svenska. |
| SQ5 | Klassningen fick allmänna regler: skolskjuts mot utflykt, våld och hot mellan elever (3.3), skyddade personuppgifter (3.3), elevrådets protokoll. |
| SQ6 | Maskning: MN9–MN11 i `2026-12-02_maskning_noggrann.md`. |
| SQ7 | Facit i provbänkarna rättades där facit var fel (gamla handlingsnummer, en IHP-text som säger något annat). Tjänstfallen pekar nu på handlingar med nycklar som slås upp när provet körs. |

## Resultat (kopia av demons databas, låg tankenivå där inget annat står)

| Bänk | Resultat |
|---|---|
| Klassning (`tools/ai_prov`) | 120/120, alla fem fält (körning `/tmp/aiprov_v8`, 2026-12-15 kväll). |
| Tjänst (`tools/tjanst_prov`) | 26/26 |
| Begäran (`tools/begaran_prov`) | 8/8 |
| Maskning (`tools/maskning_prov`, 29 handlingar) | Inget elevnamn går att läsa (`/tmp/mp_v6`). 9 och 34 (socialtjänstens handläggare) maskas inte längre (J2, MN12). Några handlingar maskas mer än det behövs (49, 59, 60). |
| Granskning | Inga fel på tomma svar. Handling 35 (allergi) får inte 21:1 OSL om hälsa; det är en svaghet. |
| Chatt (10 frågor, `/tmp/natt/chatt_v7.jsonl`) | Inga CJK-tecken. Q4 (tillbudsrapport: sju år, rätt typ) och Q6 (adress: 23:2 st 3 + 21:3, utomståendes ställning) är nu rätt. Enstaka språkfel kan förekomma. |

## Juridiska svar (2026-12-15, efter forskning; inte juridisk rådgivning)

### J1 Klassning, fall 89: kränkande behandling, inte tillbud

En lärare som höjer rösten och kallar eleverna lata kan göra sig skyldig till kränkande behandling enligt 6 kap. 3 §
skollagen ("ett uppträdande som utan att vara diskriminering ... kränker ett barns eller en elevs värdighet"). Det
gäller också när personal gör det: 6 kap. 10 § tredje stycket säger att personal som får kännedom om att en elev anser
sig ha blivit utsatt för kränkande behandling av någon i personalen ska informera rektorn, och rektorn ska anmäla till
huvudmannen. Skolverket nämner uttryckligen "nedsättande ord" som exempel och att kränkande behandling kan utföras av
personal. Det är inte ett tillbud: tillbud är en oönskad händelse som kunnat leda till ohälsa eller olycksfall
(AFS 2001:1, ändr. 2008:15). Därför: larm krankning och process 3.3 Elevhälsa (kränkande behandling hör alltid till
3.3). Facit för fall 89 är rättat till process 3.3 och larm krankning; 3.2, 3.4 och 3.1 godtas fortfarande som
alternativ. Klassningsprompten har en allmän regel om nedsättande ord från personal.
Källor: skollagen 6 kap. 3 och 10 §§ (docs/lagkallor/skollag.txt); Skolverket,
https://www.skolverket.se/styrning-och-ansvar/regler-och-ansvar/ansvar-i-skolfragor/krankande-behandling-och-diskriminering

### J2 Maskning: en annan myndighets tjänsteperson är inte en privatperson

En tjänsteperson på en annan myndighet (till exempel en socialsekreterare) som skriver i sitt arbete är inte en
"enskild" som 23 kap. 2 § OSL skyddar. Namn och tjänstekontaktuppgifter är offentliga som utgångspunkt: kammarrätten
har slagit fast att namn och kontaktuppgifter till chefer och andra tjänstemän på socialtjänsten inte skyddas av
sekretessen för uppgifter om enskildas personliga förhållanden, och att namn på offentliganställda bara i undantagsfall
ska hemlighållas. Regeln om att personalens namn inte maskas (användaren 2026-12-02) gäller därför också tjänstepersoner
på en annan myndighet, med tjänste-e-post och tjänstetelefon. En privat adress eller privat telefon är inte en
tjänsteuppgift och maskas som förut. Pröva 21 kap. 3 § om det finns en hotbild.
Källor: Allmän handling 2019-08-04 (Kammarrätten i Göteborg, mål nr 2416-19),
https://allmanhandling.se/2019/08/04/tjanstemans-kontaktuppgifter-inte-hemliga/ ; Allmän handling 2021-04-10,
https://allmanhandling.se/2021/04/10/namn-pa-handlaggare-var-offentligt/
Genomfört: MN12 i `2026-12-02_maskning_noggrann.md`; `agent._utan_personal`; `tests/test_maskning_myndighet.py`.

### J3 Chatten: en elevs adress och en förälder som inte är vårdnadshavare

En elevs adress skyddas i skolan av 23 kap. 2 § tredje stycket OSL (identitet, adress och liknande uppgifter), inte
bara av 21 kap. 3 §. Det är ett rakt skaderekvisit med kravet "särskild anledning": utgångspunkten är att adressen är
offentlig, och sekretess gäller bara om det av särskild anledning kan antas att eleven eller någon närstående lider men.
Skolverket säger uttryckligen att en förälder som inte är vårdnadshavare har i sekretesshänseende samma ställning som en
utomstående. Han har alltså ingen särskild rätt till adressen; om adressen inte är sekretessbelagd får den lämnas ut
till honom som till vem som helst som begär den. Pröva också 21 kap. 3 § (hot eller våld).
Genomfört: FAQ i `/wiki/osl-23`, korshänvisning i `/wiki/osl-21`, en rad i chattprompten (`chatt.md`).
Källor: Skolverket,
https://www.skolverket.se/styrning-och-ansvar/regler-och-ansvar/offentlighetsprincipen-for-enskilda-huvudman-inom-skolvasendet/sekretess
(Skyddade adresser, klasslistor med mera; förälder som inte är vårdnadshavare); OSL 23 kap. 2 § tredje stycket och
21 kap. 3 §.

## Inställningar för modellen och motorn (kontrollerat 2026-12-15)

- Modellkortet rekommenderar temperature 1,0, top_p 0,95 och top_k 20. Modellservern har dem som standard (top_p 0,95,
  top_k 20, min_p 0,05). autodiarium skickar temperature 0 per fråga (0,2 för DPIA) så att samma handling får samma svar;
  det är avsiktligt och alla provbänkar är körda så.
- Temperaturen är inte orsaken till de kinesiska tecknen. Qwen4 skriver dem också vid girig avkodning
  (temperature 0), i 4–10 % av svaren oberoende av temperatur, och en sänkt temperatur halverar bara antalet
  (14→6 av 48 i en mätning). Spärren mot alla CJK-token (SQ1) är garantin.
  Källor: QwenLM/Qwen4 issue 15 och Hugging Face-discussion 45.
- llamAmpere kör det modellkortet anger för ett 24 GB-kort: -m + --ple + --mmproj, SJ-KVaRN 4-bit KV, flash attention,
  MTP-drafter och dynamisk ubatch. Enda avvikelsen är 4 platser med 262 144 token i stället för 500 224, eftersom hela
  poolen inte fick plats på kortet (`tuning.env`). Alla experter och KV ligger på GPU:n.
- mb-MTP (llamAmperes standard) mot `--no-spec-mb-mtp` (exakt sampling), mätt 2026-12-15:
  • Samma `/completion`-anrop sex gånger (9417 token in, 256 ut): avkodning 203,9 mot 202,7 token/s (lika);
    hela väggen 4,57 s mot 5,10 s (mb-MTP omkring 10 % snabbare, mest förbearbetning).
  • Klassningsprovet (12 fall i följd): 48,3 s med mb-MTP mot 48,9 och 50,7 s exakt; serverns egen tid
    (print_timing) 214 mot 211 token/s. Lika.
  • Fel: hela 120-fallskörningen gav 120/120 med exakt och 119/120 med mb-MTP; felet var #98, och #98 gav 9.9
    i stället för 2.1 i 4 av 5 riktade körningar, i bägge inställningarna. Det var en otydlig regel, inte
    inställningen. Regeln om automatiska IT-plattformsmeddelanden (2.1) rättade den; efter det 120/120 med
    standardinställningen (`/tmp/aiprov_v10`).
  Beslut: `--no-spec-mb-mtp` är borttagen igen. Standard (mb-MTP) är lika rätt och något snabbare.
- Skolan ska inte klassas om av misstag: klassningsreglerna har nu också riktning för privat mejl mellan kollegor
  (upprättat), `skyddad_identitet` bara vid skyddade personuppgifter, enkät från annan myndighet till 9.9 (inte
  undervisning) och kursplaner till 3.1.

## Läget

| Steg | Status |
|---|---|
| Provbänkar | Klara 2026-12-15 |
| Tester | `tests/test_llm_sparrade.py`, `tests/test_begaran_val.py`, `tests/test_maskning_helt_namn.py` |
| Drift | `DIARIUM_LLM_SPARRA_TOKEN` i demons miljöfil |
| Tester (mer) | `tests/test_llm_sparrade_vision.py`, `tests/test_maskning_myndighet.py` |
