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
- Registerutdrag: art. 15. Beslut om registerutdrag hos en enskild huvudman kan **inte** överklagas (7 kap. 2 § dataskyddslagen gäller bara myndigheter) — använd `besvarshanvisning_gdpr` som hänvisar till IMY (art. 77) och allmän domstol (art. 79).
- Begäran om radering (`GDPR_RADERING`): art. 17.3 b (allmänna handlingar som måste bevaras enligt skollagen/arkivlagen raderas inte; använd 1-klicks standardsvar `gdpr_radering_avslag`).
- AI:n föreslår, människan beslutar

## Specialfall
- Osäker identitet: eskalera
- Avslag radering: eget ärende `GDPR_RADERING`, art. 17.3 b (`gdpr_radering_avslag`)
- Förlängning: upp till 2 månader vid komplexitet (art. 12.3)
- Barns data: extra försiktig
- Många personuppgifter: granska
- Besvärshänvisning vid registerutdrag: ingen domstol att överklaga till, utan IMY (art. 77) och allmän domstol (art. 79)

## Mallar
Sök först med `mall_sok`, hämta med `mall_hamta`. Skriv ny text bara om ingen mall passar och markera den `ny_text: true`.
- `gdpr_kvittens`
- `gdpr_identitetskontroll`
- `gdpr_registerutdrag`
- `beslut_gdpr_registerutdrag`
- `besvarshanvisning_gdpr`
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
- **Fel:** Ingen identitetskontroll
- **Rätt:** Svar inom 1 månad
- **Fel:** Svar efter 1 månad
- **Rätt:** Registerutdrag enligt art. 15 med `besvarshanvisning_gdpr` (IMY / allmän domstol)
- **Fel:** Ej komplett registerutdrag eller hänvisning till kammarrätten
- **Rätt:** Avslag radering enligt art. 17.3 b (`gdpr_radering_avslag`)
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
