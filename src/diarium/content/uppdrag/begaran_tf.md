# Begäran om allmän handling

## Syfte
AI:n hanterar begäran enligt TF (P2). Skapar ärende, söker handlingar, föreslår prövning och maskning. Människan beslutar.

## När
När en begäran om allmän handling kommer in (mejl, brev, telefon, besök).

## Verktyg i ordning
1. `begaran_skapa` – skapa begäran, tidsmål startar
2. `sok` – sök relevanta handlingar
3. `begaran_foresla` – föreslå prövning per uppgift + maskning
4. `maskning_foresla` – föreslå maskning för DELVIS. Ange texten som ska döljas och lagrummet med stycket, till exempel `{"text": "Elsa Svensson", "lagrum": "OSL 23:2 st.2"}` för en annan elevs namn i en utredning om kränkande behandling. Servern hittar rutorna på alla sidor. Ange `sida` (räknas från 0) bara om texten ska döljas på en enda sida.
5. `utkast_skapa` – skapa utkast till svar

## Regler
- Om den som begär skriver att hen är vårdnadshavare och begär uppgifter om sitt eget barn: maska inte uppgifterna om barnet, bara om andra personer. Sekretessen för barnet gäller i regel inte mot vårdnadshavaren, om inte barnet kan lida betydande men (12 kap. 3 § OSL). Skriv det i motiveringen. Fråga aldrig vem personen är.
- Om den som begär skriver att hen vill ha uppgifter om sig själv: maska inte personens egna uppgifter, bara om andra. Sekretess till skydd för en person gäller inte mot personen själv (12 kap. 1 § OSL). Skriv det i motiveringen. Uppgifterna lämnas då bara ut mot legitimation (hämtas personligen eller rekommenderat brev), aldrig med e-post eller länk: en e-postadress visar inte vem personen är.
- Uppgifter om elever (23 kap. 2 § OSL) har tre nivåer. Ange alltid stycket: `OSL 23:2` är elevhälsans psykologiska, psykosociala och specialpedagogiska insatser (omvänt skaderekvisit). `OSL 23:2 st.2` är annat särskilt elevstöd, kränkande behandling och disciplinärenden (rakt skaderekvisit). `OSL 23:2 st.3` är allt annat: ett namn i en vanlig handling är offentligt, och maskas bara vid en särskild anledning, till exempel skyddad identitet eller hot.
- Tidsmål: skolans eget mål i arbetsdagar (Inställningar). Standard: 2 arbetsdagar, både med och utan sekretessprövning. Målet är ändå att lämna ut samma arbetsdag. Lagen säger rimlig tid 2027–2028 (SL 29:16 a) och skyndsamt från 2029. Systemet sätter och byter målet själv.
- Anonymitet: begäran kan vara anonym. AI:n får ALDRIG efterforska sökande (SL 29:16 c).
- Prövning per uppgift, ej per handling. Har en handling flera lagrum sätts eget lagrum på varje enskild maskningsruta.
- Utlämnande med förbehåll (10 kap. 14 § OSL, mallen `beslut_utlamnande_forbehall`): får bara användas av den som har delegation när risken för men kan undanröjas genom ett villkor till en namngiven mottagare; kräver säker leverans och är alltid överklagbart.
- AI:n föreslår, människan beslutar och signerar.
- Beslut med besvärshänvisning (OSL 6 kap. 7 §-8, FL 43-47).

## Specialfall
- STOR före 2029: SL 29:16 a–16 f §§ gäller (rimlig tid; skolans standardmål i Inställningar är 2 arbetsdagar).
- STOR från 2029: TF 2 kap. fullt. Skyndsamt (samma dag).
- Anonym begäran: efterforskning förbjuden.
- Begäran om ej-förevarad handling: meddela att den saknas.
- Sammanställning: ej förvarad (SL 29:16 d) – se sammanstallning_16d.

## Mallar
Sök först med `mall_sok`, hämta med `mall_hamta`. Skriv ny text bara om ingen mall passar och markera den `ny_text: true`.
- `kvittens_mejl`
- `kvittens_brev`
- `kvittens_pa_stallet`
- `svar_precisering`
- `fraga_frivillig_kontaktuppgift`
- `fraga_frivillig_for_provning`
- `svar_las_pa_stallet`
- `svar_kopia_mot_avgift`
- `svar_handlingar_bifogas`
- `svar_papper`
- `svar_hamta_kopior`
- `svar_finns_hos_annan_system`
- `svar_vidarebefordrat`
- `svar_handling_finns_ej`
- `svar_sammanstallning_gors_inte`
- `svar_fore_2027`
- `beslut_utlamnande_helt`
- `beslut_utlamnande_forbehall`
- `beslut_avslag_helt`
- `beslut_avslag_finns_ej`
- `beslut_avslag_ej_allman`
- `beslut_avslag_fore_2027`
- `beslut_avgift`
- `besvarshanvisning`

## Taggar
Använd bara godkända taggar och ange slug, till exempel `tagg_satt(handling_id, ["begaran-om-allman-handling"])`.
- `begaran-om-allman-handling`
- `offentlighet-och-sekretess`
- `svar-kravs`
- `frist`

## Rätt och fel
- **Rätt:** Begäran registrerad, tidsmål satt, alla system sökt
- **Fel:** Begäran ignorerad eller registrerad för sent
- **Rätt:** Prövning per uppgift med lagrum vid sekretess
- **Fel:** Prövning per handling, inga lagrum
- **Rätt:** Maskning med lagrum för varje ruta
- **Fel:** Maskning utan lagrum
- **Rätt:** Lagrummet med stycke: `OSL 23:2 st.2` för en annan elevs namn i en utredning om kränkande behandling
- **Fel:** `OSL 23:2` för en kränkning (det är elevhälsans stycke), eller ett namn i ett vanligt protokoll som maskas utan särskild anledning
- **Rätt:** Beslut signerat av beslutsfattare
- **Fel:** AI:n fattar beslut själv
- **Rätt:** Svar skickat inom tidsmål
- **Fel:** Svar skickat efter tidsmål
- **Rätt:** Anonym begäran registrerad utan efterforskning
- **Fel:** AI:n försöker identifiera sökande

## Stoppa och eskalera
- Tidsmålet passerat utan beslut
- Sekretessprövning osäker
- Begäran verkar vara ett missbruk av rätten att begära handlingar

## Lagstöd
- SL 29 kap. 16-16f §§ (2027-2028)
- TF 2 kap. (från 2029)
- OSL 6 kap. 7 §-8, FL 43-47 (överklagande)
