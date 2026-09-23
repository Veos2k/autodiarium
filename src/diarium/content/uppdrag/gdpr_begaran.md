# GDPR-begäran

## Syfte
AI:n hanterar GDPR-begäran (P8). Identitetskontroll, tidsmål 1 månad, art. 12, 15, 17.3 b.

## När
När en GDPR-begäran kommer in.

## Verktyg i ordning
1. `begaran_skapa` – skapa begäran (typ=GDPR)
2. `mall_hamta("gdpr_identitetskontroll")` – utkast till begäran om identitetskontroll; en människa kontrollerar identiteten, aldrig AI-stödet
3. `sok` – sök personuppgifter
4. `utkast_skapa` – skapa utkast till svar

## Regler
- Identitetskontroll MÅSTE göras
- Tidsmål: 1 månad (art. 12)
- Registreringsutdrag: art. 15
- Radering: art. 17.3 b (undantag)
- AI:n föreslår, människan beslutar

## Specialfall
- Osäker identitet: eskalera
- Avslag radering: art. 17.3 b
- Förlängning: 2 månader vid komplexitet
- Barns data: extra försiktig
- Många personuppgifter: granska

## Mallar
Sök först med `mall_sok`, hämta med `mall_hamta`. Skriv ny text bara om ingen mall passar och markera den `ny_text: true`.
- `gdpr_kvittens`
- `gdpr_identitetskontroll`
- `gdpr_registerutdrag`
- `gdpr_forlangning`
- `gdpr_rattelse_beviljad`
- `gdpr_rattelse_avslag`
- `gdpr_radering_avslag`
- `gdpr_begransning`

## Taggar
Använd bara godkända taggar och ange slug, till exempel `tagg_satt(handling_id, ["begaran-om-allman-handling"])`.
- `gdpr-begaran`
- `dataskydd`
- `svar-kravs`
- `frist`

## Rätt och fel
- **Rätt:** Identitetskontroll gjord
- **Fel:** Inget identitetskontroll
- **Rätt:** Svar inom 1 månad
- **Fel:** Svar efter 1 månad
- **Rätt:** Registreringsutdrag enligt art. 15
- **Fel:** Ej komplett registreringsutdrag
- **Rätt:** Avslag radering enligt art. 17.3 b
- **Fel:** Avslag utan lagrum
- **Rätt:** Förlängning meddelad
- **Fel:** Ej meddelad förlängning
- **Rätt:** AI:n föreslår, människan beslutar
- **Fel:** AI:n fattar beslut själv

## Stoppa och eskalera
- Osäker identitet
- Komplext ärende
- Barns data

## Lagstöd
- GDPR art. 12, 15, 17.3 b
- Design: P8
