# En sida för att lämna in, samtal med AI-assistenten och mejlnotiser (2026-11-19)

Från användaren 2026-11-19 (efter `2026-11-19_lamna_in.md`). Användaren sa: "lets redo it to be just one submit page",
mejlnotiser när något viktigt kommer upp i ens lista, val av vilka händelser som mejlas, mejl från AI:n ska vara märkta
och "signerade", sysadmin namnger AI:n ("Alba (AI)"), och all kommunikation med AI:n går via chatten så att bara ett
mejl behöver skickas. Inga nämnanden av AI för den som lämnar in. Svaren på fyra frågor 2026-11-19: (1) valet först
ja, (2) "Lämna in" på `/lamna-in` och `/anmal` leder dit ja, (3) AI-mejlen märks, (4) bara personal (skolans e-post) ja.
Användaren: "just do this without waiting for any decisions for me". Det som står "förslag, inte beslutat" nedan har
jag valt själv.

## Regler

| Nr | Regel |
|---|---|
| E1 | En sida, `/lamna-in`, rubrik "Lämna in". Den börjar med ett val som personen gör, inte AI:n: **Något har hänt en elev** (`?val=elev`, anmälans steg) eller **Ett mejl, brev eller dokument som ska sparas** (`?val=fil`, filernas steg). `/anmal` leder till `/lamna-in?val=elev`; länkar i mejl som redan är skickade fungerar. Är bara en väg påslagen (`eht_anmalan`, `lamna_in`) visas den direkt; är ingen påslagen ger sidan 404. |
| E2 | Elevvägen tar också emot filer (skärmbilder, mejl som PDF), högst 10. De sparas med utkastet och blir inkomna handlingar i elevens ärende, länkade till händelsens andra ärenden, med ärendets sekretess (som en komplettering). |
| E3 | Ingen text som den som lämnar in ser nämner AI: sidan, bekräftelsen, tacket, kvittona, uppföljningen. Undantaget är assistentens egna meddelanden och mejl (E5, E6), som är märkta med "(AI)". |
| E4 | Skyddsnät i filvägen: AI:n bedömer också om filen gäller en viss elevs hälsa, en kränkning eller oro för en elev (`elev`). En sådan fil registreras aldrig automatiskt; registratorn bestämmer, och assistenten frågar personen i samtalet om det ska anmälas på elevvägen. Ingen fil flyttas åt andra hållet. |
| E5 | Samtal i stället för frågeformulär: när assistenten behöver veta mer (anmälan: något saknas; fil: osäker, oläslig eller kanske en elev) skickar den **ett** mejl med en länk till samtalet (`/samtal/{kod}`). Resten sker på sidan, i chattens utseende. Personen kan svara, fråga mer och få hjälp (assistenten känner lathunden). När assistenten har det den behöver, eller personen klickar **Jag är klar**, sparas samtalet: för en anmälan som kompletteringen i ärendet (som förut), för en fil läggs det personen skrev till beskrivningen och filen bedöms igen. Länken gäller i 14 dagar och tills samtalet är klart (inte bara en gång, eftersom ett samtal har flera svar). Diariet sparar bara kodens hash. Namn ur skolans register byts mot [namn] i assistentens meddelanden. Högst 20 meddelanden per timme och dator, och högst 12 svar från personen per samtal. |
| E6 | Assistentens namn: systemadministratören skriver ett namn under Inställningar → AI-assistentens namn. Det visas som "Alba (AI)"; utan namn "AI-assistenten". Namnet används i avsändaren och underskriften i assistentens mejl, i samtalet och på knappen Fråga AI ("Fråga Alba (AI)"). Namnet får bara ha bokstäver, mellanslag och bindestreck (högst 30 tecken). |
| E7 | Mejlnotiser: ett mejl när något nytt kommer upp under Väntar på dig. Kontrolleras varje minut (förut var femte), så att det kommer fort. **Förslag, inte beslutat:** på för alla som inte själva har valt (`anvandare.epost_valt`); inga sparade val skrivs om. Första gången räknas det som redan väntar som sett, så att ingen får ett mejl om gamla saker. Under Mitt konto: på eller av, och vilka sorter: nya handlingar och inlämnade filer, begäran om handlingar, ärenden och uppgifter, elevärenden, överklaganden, systemet. Bara sorterna som rollen kan få visas. Påminnelsen om det försenade följer samma val. Mejlen säger bara hur många och vilket steg, inga namn eller rubriker (som förut). |
| E8 | Mejl som assistenten skickar (notiser, påminnelser, inbjudan till samtal) har avsändaren "Alba (AI) via Autodiarium" och slutar med "Hälsningar / Alba (AI-assistent i Autodiarium)". Mejl som en människa skickar (beslut, avslag med skäl) och fasta kvitton och bekräftelselänkar märks inte. |
| E9 | Kvitto alltid: den som lämnar in filer får ett kvitto när filerna har kommit in (fast text, ingen AI), som anmälan redan har. |

## Läget

| Del | Status |
|---|---|
| E1 en sida | Klar (inlamning_rutter, eht ANMAL_SIDA; test_en_sida) |
| E2 filer i elevvägen | Klar (anmal_fil, eht.anmal_filer; test_en_sida) |
| E3 inga AI-texter | Klar (lamna_in, anmal_klar, komplettera_klar, kvittot; test_en_sida, test_lamna_in) |
| E4 skyddsnät | Klar (inlamning.ai_elev; test_samtal) |
| E5 samtal | Klar (samtal.py, samtal.html, /samtal/{kod}, /komplettera/{kod}; test_samtal) |
| E6 namn | Klar (assistent.py, ai_namn; test_assistent) |
| E7 notiser | Klar (epostnotis, epost_valt, epost_sorter, Mitt konto; test_epostnotis) |
| E8 märkta mejl | Klar (assistent.avsandare/signera; test_epostnotis, test_samtal) |
| E9 kvitto | Klar (inlamning.kvitto; test_lamna_in) |

Hela sviten full206: 2061 gröna. Visuell kontroll med den riktiga AI:n (förhandsvisning av demons databas): valet, elevvägen med
filer, samtalet om en anmälan och om en fil, registratorns sida och Mitt konto. Rättat efter kontrollen: filernas avsändare
(namnet, som anmälan), inget kvitto mitt i ett samtal, assistentens sista ord syns när den avslutar samtalet, assistenten
vet när en fil kan gälla en elev, och namnet på AI-assistenten sparas utan knapp (som allt under Inställningar).
