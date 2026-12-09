# Fem beslut 2026-12-09: semesterläge, handböcker, avgiftsförordningen, Fråga AI i rolltabellen, DPIA

Status: genomfört 2026-12-09 (se tabellen). Alla punkter är beslut av användaren 2026-12-09.

## Beslut
1. **Semesterläge för någon annan** ställer bara systemadministratören in, både i API:t och i gränssnittet.
2. **Handböckerna** skrivs på enkel svenska. Engelska ord bara där det saknas ett vanligt svenskt ord.
3. **Förordning (2026:1760)** om avgifter hos enskilda huvudmän läggs i `docs/lagkallor/` och bevakas av lagkontrollen.
4. **Fråga AI** finns också i Personalingången, med begränsningar (redan granskat). Rolltabellen i
   `docs/reference/roles.md` ska visa det som systemet faktiskt erbjuder.
5. **"Saknas" för konsekvensbedömningen** var otydligt. Kortet i Kalendariet säger nu vad som gäller i varje läge
   (ingen registrerad, väntar på underskrift, dags att se över). Mallen är en fullständig konsekvensbedömning.
   Översynen följer artikel 35.11 (när risken ändras); den årliga påminnelsen är skolans rutin, inte ett krav i lagen.

## Läge
| Punkt | Ändring | Test |
|---|---|---|
| 1 | `api.py`: `require_sysadmin` på `/api/anvandare/franvaro` och `/api/anvandare/{id}/franvaro`; http-api.md | `test_bara_systemadmin_staller_in_semesterlage_at_nagon_annan` |
| 2 | `content/handbok/*.md` omskrivna (junior, granskad av senior) | handbokstesterna, `test_content.py` |
| 3 | `docs/lagkallor/avgiftsforordning-skola.txt`, `lagkallor.KALLOR["avgift_skola"]` | `test_avgiftsforordningen_for_skolor_finns_och_bevakas` |
| 4 | roles.md: raden om Fråga AI och tabellen "Fråga AI i varje ingång" | `test_docs.py` |
| 5 | `kalendarium.html` (kortet), `kalendarium.OVERSYN_DPIA`, `content/dokument/konsekvensbedomning.md`, kontrollista | `test_dpia_kortet_sager_vad_som_saknas_och_oversynen_foljer_artikel_35_11` |

## Kvar
- Dataskyddsombudet bekräftar de rättsliga frågorna i avsnitt 6 i konsekvensbedömningen (artikel 10-uppgifter,
  sökförbudet i 3 kap. 3 § dataskyddslagen, AI-förordningen).
- Demon: utkastet till konsekvensbedömningen väntar på styrelsens underskrift. Först när den underskrivna versionen är
  registrerad gäller den och den årliga påminnelsen börjar.
