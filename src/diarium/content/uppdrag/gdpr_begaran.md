# GDPR-begäran (P8)

## Syfte
Hantera begäran enligt GDPR (registerutdrag, rättelse, radering).

## Trigger
Handling klassad som gdpr_begaran.

## Skillnad mot TF-begäran
- Identitet MÅSTE verifieras
- Svarstid: 1 månad
- Radering av allmänna handlingar avslås normalt (GDPR art. 17.3 b)
- Begäran är en annan process än TF-begäran

## Steg
1. Skapa begäran: `begaran_skapa(kalla_handling_id=id, text=..., kanal="MEJL", typ="GDPR")`
2. Kontrollera identitet (fråga sökande om behövs)
3. Sök alla uppgifter om personen: `sok(fraga="namn")`
4. Skapa utkast till registerutdrag: `utkast_skapa(typ="gdpr_utdrag", arende_id=aid, text=...)`
5. Människa granskar och skickar

## Avslag radering
- Använd mall: "avslag_radering"
- Lagrum: GDPR art. 17.3 b
- Motivering: bevarandeplikt (minst 7 år, ofta längre)

## Viktigt
- GDPR-begäran har andra regler än TF-begäran
- Sökande kan vara anonym – efterforska inte
- Vårdnadshavare har rätt till uppgifter om sitt eget barn
- Avslag kräver skriftligt beslut med lagrum och besvärshänvisning
- Maska per uppgift, inte per dokument
