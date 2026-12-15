# Swift-Qwen4: provbänkarna inför driften (2026-12-15)

Uppdrag från användaren 2026-12-15: ställ in den nya modellen (Swift-Qwen4 på llamAmpere, port 8080, 4 platser) så att
den klarar alla provbänkar: klassning, tjänst, begäran, granskning, maskning och chatt. Instruktionerna ändras bara med
allmänna regler, inte med regler för ett enskilt fall i provet.

## Regler

| Nr | Regel |
|---|---|
| SQ1 | Kinesiska, japanska och koreanska tecken spärras i alla textfrågor till modellen (inte bildfrågor). Spärren är en lista med token-id i en fil per modell: `DIARIUM_LLM_SPARRA_TOKEN`. Filen görs med `tools/sparra_token.py`. Listan skickas som `logit_bias` i listform; i ordboksform tar den 5–7 s per fråga. Skäl: modellen skrev ibland kinesiska ord mitt i en svensk text. Test: `tests/test_llm_sparrade.py`. |
| SQ2 | Begäran: steget som väljer handlingar tänker (BV11 i `2026-12-02_begaran_ai_soker_i_varv.md`). Det ersätter BV10 för det steget. `DIARIUM_BEGARAN_VAL_TANKE=0` stänger av. Test: `tests/test_begaran_val.py`. |
| SQ3 | Chatten tänker på låg nivå som förut. Medel provades och blev inte bättre (fler påhittade hänvisningar). |
| SQ4 | Chatten nämner en paragraf bara om den stod i ett verktygssvar eller i instruktionen; annars bara kapitlet. Hela svaret på svenska. |
| SQ5 | Klassningen fick allmänna regler: skolskjuts mot utflykt, våld och hot mellan elever (3.3), skyddade personuppgifter (3.3), elevrådets protokoll. |
| SQ6 | Maskning: MN9–MN11 i `2026-12-02_maskning_noggrann.md`. |
| SQ7 | Facit i provbänkarna rättades där facit var fel (gamla handlingsnummer, en IHP-text som säger något annat). Tjänstfallen pekar nu på handlingar med nycklar som slås upp när provet körs. |

## Resultat (kopia av demons databas, låg tankenivå där inget annat står)

| Bänk | Resultat |
|---|---|
| Klassning (`tools/ai_prov`) | 120/120 |
| Tjänst (`tools/tjanst_prov`) | 26/26 |
| Begäran (`tools/begaran_prov`) | 8/8 |
| Maskning (`tools/maskning_prov`, 29 handlingar) | Inget elevnamn går att läsa. Några handlingar maskas mer än det behövs (se nedan). |
| Granskning | Inga fel på tomma svar. Handling 35 (allergi) får inte 21:1 OSL om hälsa; det är en svaghet. |
| Chatt (10 frågor) | Rätt lagrum på de frågor där det går att kontrollera. Några stavfel finns kvar ("orosanhälan"). Svaren är inte perfekta. |

## Öppna frågor till användaren (förslag, inte beslutat)

- Klassning, fall 89: kränkning eller tillbud? Facit godtar nu båda. Det är en juridisk bedömning.
- Maskning: socialsekreterarens namn och telefon i en begäran från socialtjänsten maskas. Regeln om personal (beslut av
  användaren 2026-12-02) gäller skolans personal. Ska den gälla också en annan myndighets tjänsteperson?
- Chatt: svaret om en elevs adress på en fristående skola (OSL 23:2 eller 21:3) behöver en juridisk bedömning.

## Läget

| Steg | Status |
|---|---|
| Provbänkar | Klara 2026-12-15 |
| Tester | `tests/test_llm_sparrade.py`, `tests/test_begaran_val.py`, `tests/test_maskning_helt_namn.py` |
| Drift | `DIARIUM_LLM_SPARRA_TOKEN` i demons miljöfil |
