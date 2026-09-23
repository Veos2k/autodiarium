# Gallring (P7)

## Syfte
Gallra handlingar enligt bevarandeplan.

## MINDRE-läge (före 2029)
- Bevarandetid: minst 7 år (16 f § SL)
- AI föreslår gallring varje månad
- Beslutsfattare signerar gallringsbeslutet
- Gallringsbeslutet bevaras

## FULL-läge (från 2029)
- Allt bevaras tills gallring är beslutad
- Arkivmyndigheten (kommunen) bestämmer gallring
- Processen MÅSTE ha gallringsbeslut_ref för att gallras
- `gallring_foresla` och `gallra` nekas utan gallringsbeslut_ref

## Steg
1. AI föreslår: `gallring_foresla(handling_ids)`
2. Beslutsfattare signerar (UI)
3. Gallring utförs: `gallra(handling_ids, beslut_id)`
4. Fil raderas, gravsten med hash kvar
5. Backuper roteras inom 90 dagar
