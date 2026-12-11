# AI-stödets begäran väntar på registratorn när automatiskt godkännande är av (plan, 2026-12-11)

Bakgrund: säkerhetsgranskningen pass 03, punkt 84. AI-stödet skapade en begäran om allmän handling (TF) eller ett
registerutdrag (GDPR) direkt av en handlings text, oavsett inställningen Godkänna automatiskt. Allt annat som AI-stödet
föreslår för en handling väntar på en människa när inställningen är av (service.auto_godkann_pa). Användaren
2026-12-11: AI-stödets arbete ska ligga som förslag tills en människa godkänner det, och inställningen styr det.
Därför följer begäran samma inställning.

Förslag, inte beslutat av användaren i detalj: knapparna och texterna nedan.

## Regler

| # | Regel | Test |
|---|---|---|
| B1 | Godkänna automatiskt är av (standard): AI-stödet skapar ingen begäran. Det sparar sitt förslag på handlingen (`handling.ai_begaran` = `TF` eller `GDPR`), och registratorn får en notis. | `test_b1_av_ger_ett_forslag_och_ingen_begaran` |
| B2 | En handling med förslaget godkänns inte med Godkänn markerade och inte automatiskt (`godkann_hinder` ger `begaran`). Idag visar "begäran? öppna och bestäm". | `test_b1_av_ger_ett_forslag_och_ingen_begaran` |
| B3 | Handlingssidan visar förslaget med två knappar: Ja, starta begäran och Nej, det är ingen begäran. Ja gör det som AI-stödet gjorde förut: kanal och mottagningstid tas från handlingen, så tiden att svara räknas från när den kom in. `POST /api/handlingar/{id}/begaran-forslag` (`svar=ja` eller `nej`), registratorn och beslutsfattaren. Loggas. | `test_b3_ja_startar_begaran_fran_handlingens_tid`, `test_b3_nej_tar_bort_forslaget` |
| B4 | Godkänna automatiskt är på: AI-stödet skapar begäran direkt, som förut. | `test_b4_pa_skapar_begaran_direkt` |
| B5 | En begäran som skapas från handlingen på annat sätt (fliken Starta begäran) tar bort förslaget. | `test_b3_ja_startar_begaran_fran_handlingens_tid` |

Samma kontroll som förut innan förslaget sparas: ett andra anrop till modellen, och citatet måste finnas ordagrant i
handlingens text (agent.bekrafta_begaran).

## Det som inte ändras

- Punkt 38 (en fil från Personalingången): AI-stödet registrerar filen som en handling, som ett mejl. Handlingen väntar
  sedan på registratorns godkännande när inställningen är av. Ingen ändring behövs.
- Punkt 42 (larm om kränkning gör ett elevärende): avsiktligt, skollagen 6 kap. 10 § kräver snabb åtgärd. Användaren
  2026-12-11: behåll.
- Formulär som elevhälsan sparar i ett elevärende godkänns automatiskt (användaren 2026-10-28).

## Rättat samtidigt

Felregistrerat ärende (docs/plan/2026-12-10_skannade_sidor_och_felregistrerat_arende.md): texten sa att registratorn
inte ser ett elevärende. Det stämmer inte. Registratorn ser elevärendets nummer, rubrik och handlingar, och kan pröva
och maska dem vid en begäran, men arbetar inte i ärendet (E4/E8 i docs/plan/2026-10-21_eht.md). Registratorn kommer
nu till det nya ärendet efter flytten, och det gamla ärendet länkar dit.

## Läge

Klart 2026-12-11.
