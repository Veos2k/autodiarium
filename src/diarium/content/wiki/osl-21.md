id: osl-21
titel: Hälsa, skyddade adresser och dataskydd – 21 kap. OSL
grupp: Sekretess
lagrum: ["OSL 21:1", "OSL 21:3", "OSL 21:7"]
kalla_fil: ["docs/lagkallor/utdrag/osl-21-kap.md"]
kalla_url: https://data.riksdagen.se/dokument/sfs-2009-400.text
senast_granskad: 
relaterade: ["osl-23", "osl-25", "gdpr", "osl-13"]
---

# Hälsa, skyddade adresser och dataskydd – 21 kap. OSL

> Den här sidan sammanfattar lagen för vårt arbete. Den är inte juridisk rådgivning. Lagtexten gäller alltid. Senast granskad av jurist: ej granskad.

## Kort sagt
21 kap. gäller i hela verksamheten, oavsett vilken del av skolan uppgiften kommer från. Skyddet är svagare än i 23 och 25 kap.: det krävs att det finns risk för skada.

## 21 kap. 1 § – hälsa och sexualliv {#p1}
**Vad lagen säger:** Sekretess gäller för uppgift om en enskilds hälsa eller sexualliv, till exempel sjukdomar, missbruk, sexuell läggning eller sexualbrott, om det *måste antas* att den enskilde eller någon närstående kommer att lida *betydande men* om uppgiften röjs. Sekretessen gäller inte uppgift som tas in i ett beslut.

**Vad det betyder för oss:** Kravet är högt. Det räcker inte att uppgiften är känslig. Det måste finnas en klar risk för betydande skada. Från 2028-01-01 står det "skadligt bruk och beroende" i stället för "missbruk".

## 21 kap. 3 § – adress, telefon och e-post {#p3}
**Vad lagen säger:** Sekretess gäller för en enskilds bostadsadress, telefonnummer, e-postadress och liknande uppgifter, också för anhöriga, om det *av särskild anledning* kan antas att den enskilde eller någon närstående kan utsättas för hot eller våld eller lida annat allvarligt men.

**Vad det betyder för oss:** Det gäller till exempel elever med skyddade personuppgifter, eller en elev som har en hotfull förälder. Det måste finnas en konkret anledning. Larmet `skyddad_identitet` i systemet ska alltid leda till prövning enligt den här paragrafen.

## 21 kap. 7 § – risk för behandling i strid med dataskyddsreglerna {#p7}
**Vad lagen säger:** Sekretess gäller för en personuppgift, om det kan antas att uppgiften efter ett utlämnande kommer att behandlas i strid med dataskyddsförordningen (GDPR) eller dataskyddslagen.

**Vad det betyder för oss:** Vi får inte fråga varför någon vill ha en handling (R6). Men om det finns konkreta tecken på att uppgifterna ska användas på ett otillåtet sätt, kan paragrafen vara tillämplig. Fråga en jurist innan ni använder den. [kontrollera]

## 21 kap. 8 § – meddelarfrihet {#p8}
Tystnadsplikten enligt 21 kap. 1 och 3 §§ går före meddelarfriheten. Tystnadsplikten enligt 7 § gör det inte.

## Hur systemet hjälper till
- Larmen `skyddad_identitet`, `hot` och `vald` gör att en beslutsfattare får en notis direkt.
- Maskningen sker per uppgift, till exempel bara adressen, och resten lämnas ut (R9).
