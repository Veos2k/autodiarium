# Utgående texter: granskning 2026-11-12/13

Användaren bad (natten 2026-11-12): granska alla texter som systemet skickar ut, skapa dem genom systemet och läs dem som
den som begär läser dem. Gör de förbättringar som verkar bäst.

## Hur texterna lästes
Ett tillfälligt testskript (inte i repot, `/tmp/natt/v3/test_zz_texter.py`) gick igenom sidorna med det seedade diariet:
utlämnande med e-post, på plats, hämtas, papper och rekommenderat; delvis avslag; avslag; inget finns utan och med
beslut; GDPR inga uppgifter; rättelse. Det sparade beslutet (PDF), utkastet, e-posten, hämtsidan och svaret i diariet i
`/tmp/natt/v3/texter/`. Mallarna för överklagande, yttrande och översändelse lästes i sin helhet.

## Ändringar (regler T1–T11)
| # | Fel | Ändring |
|---|---|---|
| T1 | Beslut att lämna ut allt: "kan inte överklagas" och sedan ändå "Så överklagar du", med `##` mitt i stycket | `beslut_utlamnande_helt.md`: ingen besvärshänvisning |
| T2 | Beslutet: "Sökande: karin.s@example.se" | Namnet om det finns, annars kontakten, annars "anonym" (`service.beslut_fatta`) |
| T3 | Besvärshänvisningen: "Ange vilket beslut du överklagar (ärendenummer)" | Ärendets nummer står i texten |
| T4 | Hämtas (offentligt) fick svaret "läs gratis på plats" | Ny mall `svar_hamta_kopior` |
| T5 | Papper: brevet var bara en länk | Ny mall `svar_papper`: kopiorna i brevet, länken som extra. Adressen överst i `brev.pdf` |
| T6 | "en avgift enligt vår fastställda avgift" | `svar_las_pa_stallet`: "Säg till, så berättar vi vad de kostar." |
| T7 | `svar_hamtas`: "läsa dem här", avgiften oklar | "läsa dem på plats", läsa kostar inget, avgiften gäller kopior |
| T8 | Sidan sa "Diariet skickar inte e-post" också när e-post är inställd | Meningen borta |
| T9 | Inget finns: rubriken stod först i e-posten | Rubriken tas bort ur utkastet, som i de andra svaren |
| T10 | Rättelsen: tom ruta, e-posten utan hälsning och ärende | Ram med hälsning, ärende, kontakt och hakparentes; spärr om hakparentesen står kvar |
| T11 | GDPR mer tid: "Skicka mallen (gdpr_forlangning)" utan att mallen fanns på sidan | Beskedet ifyllt på sidan, med Kopiera och Skicka e-post |
| – | "diariet, både uppgifterna och dokumentens text" i en lista med kommatecken | "diariet (uppgifterna om handlingarna och texten i dem)" |
| – | "Avgift: ingen. Styrelsen har inte fastställt …" | "Avgift: ingen." |

Tester: `tests/test_utgaende_texter.py`. Ändrat medvetet: `test_svarsmall_sokt`, `test_inga_spara_stannar`,
`test_inga_handlingar`.

## Förslag, inte beslutat
- Lagrummet per maskning står som kod i beslutet ("sida 1: OSL 23:2 st.2"). Bättre i ord ("23 kap. 2 § andra stycket
  offentlighets- och sekretesslagen"). Grindfilen `test_beslut_dokument.py` kräver koden, så det är inte ändrat.
- "Begärda handlingar:" i beslutet citerar hela mejlet, med hälsning och namnteckning.
- "med stöd av delegationsbeslut Delegationsordning 2027 p. 1" upprepar ordet.
- Svaret skickas med e-post bara när personen valde e-post. Vid "läsa på plats" och "hämtas" skickar registratorn själv.

## Läget
- 2026-11-13: T1–T11 klara. Fokuserade tester gröna (321), full144: 1746 passed. Committat och deployat.
- 2026-11-14: T12 (användaren 2026-11-14: "keep the names out of the answer"). Sökorden är ofta en elevs namn. En
  notering från före T1–T11 hade "(sökord: anders)", och den följde med in i svaret på begäran 2026-0002.
  `service.utan_sokord()` tar bort "sökord: …" där texten till personen byggs: förslaget i Var har du letat?, svaret
  utan beslut, platserna i beslutet om avslag, `utlamning.skicka` och texten att skicka själv. Handlingen i diariet
  ändras inte. Sökorden står kvar på sidan för den som arbetar med begäran. Sidan sa förut att sökorden "kommer med i
  svaret": nu "står inte i svaret". Test: `tests/test_sokord_inte_i_svaret.py`.
- 2026-11-14: granskning av alla utgående texter och dokument efter namn (till personen, styrelsen, det öppna
  diariet): pågår, rapporter i /tmp/natt/v3/audit_namn_*.md.
