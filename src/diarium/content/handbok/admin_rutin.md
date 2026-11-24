# Handbok för registrator – Kapitel 1: Daglig rutin, intag och granskning

Det här kapitlet beskriver det dagliga arbetet med inkommande och upprättade handlingar, ärenden och sökning. Se även [Snabbguide (Dag 1)](/hjalp/handbok/snabbguide) och [översikten](/hjalp/handbok/admin).

## Så fungerar flödet

Diariet arbetar i fyra tydliga steg som har samma färg och ordning överallt:

1. **Ta emot** – nya handlingar, mejl, inlämnade filer och inkomna begäranden.
2. **Samla handlingar** – ta fram alla handlingar som hör till en begäran.
3. **Pröva och besluta** – bedöm sekretess, maska och fatta beslut (kräver delegation vid maskning eller avslag).
4. **Skicka** – expediera svaret och avsluta ärendet.

Allt som ska göras hamnar på **Idag** (`/`). Tomma steg visas som en kompakt rad så att sidan förblir överskådlig även på mobil.

## Vägarna in i diariet

- **E-post (IMAP):** Mejl till diariets adress registreras automatiskt med bilagor.
- **Inlämningsmappar:** Skannade papper och filer som läggs i övervakade mappar läses in utan dubbletter.
- **Personalingång (`/lamna-in`):** Personal utan konto kan skicka in handlingar och elevhändelser. Osäkra filer hamnar under **Inlämningar från personal** (`/inlamningar`) för registratorns bedömning.
- **Skapa (`/skapa`):** För pappersbrev, tjänsteanteckningar och nya ärenden.

## Granska AI-stödets förslag

Under **Att granska** på **Idag** visar varje ny handling en säkerhetsfärg:

- **Grön:** AI-stödet bedömer att uppgifterna stämmer. Gröna rader utan larm kan markeras och godkännas samlat efter snabb kontroll.
- **Gul:** Kontrollera beskrivning, avsändare, datum och process mot originalfilen.
- **Röd:** Granska extra noga, särskilt sekretessmarkering och eventuella larm.

Kontrollera alltid innan du godkänner:

- **Beskrivning:** Högst 80 tecken, inga namn eller känsliga uppgifter.
- **Avsändare och mottagare:** Kryssa i *Dölj i diariet* om namnet kan röja en elev eller känslig uppgift.
- **Process och typ av handling:** När du väljer *Process* filtreras *Typ av handling* automatiskt till processens handlingstyper och styr bevarandetiden.
- **Allmän handling:** Före 2027-01-01 märks nya handlingar i skarpt läge som *Från före 2027* (i övningsläge och för styrdokument gäller *Allmän*).

## Ärenden och klagomål

På en handlings sida, under **Ärende och åtgärder**, kan du:

- **Lägg i ett ärende** för att koppla handlingen till ett befintligt öppet ärende.
- **Starta nytt ärende** direkt med handlingen utan att gå via Skapa.
- **Det är en begäran** om AI-stödet inte redan startat en begäran.
- **Makulera felregistrering** enbart om samma handling råkat registreras två gånger eller inte hör till skolan (en allmän handling som hör till skolan makuleras aldrig).

Skolan skiljer på två sorters klagomål:

- **Klagomål till skolan:** Gäller den dagliga verksamheten och handläggs av rektorn.
- **Klagomål till huvudman:** Gäller rektor, ledning eller allvarliga brister (4 kap. 7–8 §§ skollagen) och handläggs av styrelsen under *Huvudman*.

## Sök, bläddra och taggar

- **Sök (`/sok`):** Söker i beskrivningar, fulltext (även OCR-lästa skanningar), avsändare, diarienummer och taggar. Stöder `+ord`, `-ord`, `"exakt fras"`, `OCH` och `ELLER`.
- **Bläddra (`/bladdra`):** Visar diariet ordnat efter process, år och ärende.
- **Taggar:** Godkänn bara allmänna, icke personutpekande ord under *Nya taggar att godkänna* på Idag.
