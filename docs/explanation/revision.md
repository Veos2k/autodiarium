# Revision i diariet

Denna sida samlar de lagkrav och riktlinjer som styr hur revision och granskning
ska ske i en offentlig diarietjänst. Sida är en underlag för implementering
av granskningssida (stickprov) och åtkomstkontroll för revisorsrollen.

## Offentlighetsprincipen och fristående skolor

Offentlighetsprincipen gäller enskilda huvudmän inom skolväsendet från **1 januari 2027**
(OSL 2 kap. 3 a §, SFS 2026:714). Under 2027 och 2028 gäller skollagen 29 kap. 15–16 f §§ för alla
enskilda huvudmän; från 2029 gäller TF, registreringen i OSL 5 kap. och arkivlagen fullt för en
huvudman med fler än 450 barn och elever. Lagtexten finns i `docs/lagkallor/`.

(Genomgången 2026-11-04: förut stod här att lagen bara var föreslagen.)

## OSL 5 kap. – Registrering av allmänna handlingar

En myndighet ska registrera allmänna handlingar och det ska framgå:
- när uppgifter har tillförts en allmän handling
- om och när uppgifter har ändrats eller gallrats

Registrering ska ske så snart som möjligt, vanligtvis inom 24 timmar
efter det att en handling kommit in.

Källor:
- [OSL 5 kap. på riksdagen.se](https://www.riksdagen.se/sv/dokument-och-lagar/dokument/svensk-forfattningssamling/offentlighets-och-sekretesslag-2009400_sfs-2009-400/)
- [Regionarkivet Stockholm: Registrera och diarieföra](https://www.regionarkivet.regionstockholm.se/for-regionens-medarbetare/vagledning-arkiv--och-informationshantering/arendehantering/registrera-och-diariefora.html)

## Tryckfrihetsförordningen 2 kap. – Skyndsamhet

JO har flera gånger uttalat att ett besked i utlämnandefråga normalt bör
lämnas samma dag som begäran gjorts. Handläggningstider på två–sex veckor
har kritiserats av JO.

Källor:
- [JO-beslut 2023](https://www.jo.se/app/uploads/resolve_pdfs/1623762_9993-2023.pdf)
- [JO-beslut 2021](https://www.jo.se/app/uploads/resolve_pdfs/1280451_9586-2020.pdf)

## Riksarkivet – Diarieföring och gallring

Riksarkivet har föreskriftsserie RA-FS med föreskrifter för gallring,
bevarande och arkivbildning. En informationshanteringsplan anger vilka
handlingar som uppstår i varje processteg och hur de ska hanteras.

Källa: [Riksarkivet: Värdering och gallring](https://riksarkivet.se/arkivera-och-forvalta/informationsvardering-och-gallring)

## Revisor i aktiebolag (ABL 9 kap.)

Revisor har rätt till upplysningar och ska följa god revisionssed.
God revisionssed ställer krav på planering, bemanning, genomförande,
rapportering och dokumentation av revisionsuppdraget.

Källor:
- [FAR: RevR 9](https://www.faronline.se/dokument/far/revr/revr0009/)
- [Revisorsinspektionen: Revisorns ansvar](https://www.revisorsinspektionen.se/publikationer/vanliga-fragor-och-svar/ansvar-och-uppgifter/)

## Sekretess mot revisor/DSO

*(osäkert – kontrollera med jurist)*

OSL 10 kap. innehåller regler om sekretess. DSO (dataskyddsombud) har
tystnadsplikt enligt GDPR och patientdatalagen (vid vårdverksamhet).
Revisor kan få tillgång till uppgifter som annars är sekretessbelagda
i vissa fall, men detta är ett komplext område som kräver juridisk
prövning per fall.

## IMY – Loggning och åtkomstkontroll

IMY kräver behörighetsstyrning baserad på behov ("least privilege").
Personer med behörighet ska ha åtagit sig konfidentialitet. Loggning
ska kunna visa vem som åtkom vilka uppgifter och när.

GDPR art. 5.1 f (integritet och konfidentialitet), art. 32 (säkerhet),
art. 38-39 (dataskyddsombud) ställer krav på dokumentation och kontroll.

Källa: [IMY: Behörighetsstyrning](https://www.imy.se/verksamhet/dataskydd/det-har-galler-enligt-gdpr/informationssakerhet/behorighetsstyrning/)

## Konkreta granskningskontroller

Baserat på ovanstående källor kan följande kontroller göras vid stickprov:

1. **Registrerad utan dröjsmål** – inkom -> registrerad inom 24h (OSL 5 kap, Regionarkivet). Krav från 2029 för en större huvudman; under 2027–2028 räcker att handlingarna hålls ordnade (29 kap. 16 e § skollagen), men kontrollen är ändå ett bra mått
2. **Rätt process enligt IHP** – handlingen är placerad i rätt process enligt informationshanteringsplanen (Riksarkivet)
3. **Rimlig sekretessmarkering** – sekretessmarkering finns och är motiverad (OSL)
4. **Beskrivningen röjer inget sekretessbelagt** – beskrivning i diariet innehåller inte sekretessbelagda uppgifter
5. **Visning i Öppet diarium stämmer** – handlingens status i det öppna diariet stämmer med internt (TF 2 kap)
6. **Maskningen täcker det som ska döljas** – maskade versioner döljer rätt uppgifter
7. **Gallring enligt IHP** – gallrade handlingar följer informationshanteringsplanen (Riksarkivet RA-FS)
8. **Tidsmål** – begäranden behandlas med skyndsamhet (TF 2 kap, JO-praxis)
9. **Behörighet efter behov** – åtkomstkontroll fungerar, loggning finns (IMY, GDPR art. 5.1 f)
