"""Provfall för granskningen av en namngiven elev som pekas ut (docs/plan/2026-12-11_nyckelstatus_och_namngivna_elever.md, A1).

    .venv/bin/python tools/granskning_prov/namngiven_elev.py [--varv 3]

Kör agentens granska_kanslighet mot den lokala modellen (LOCAL_LLM_URL). Texten är OCR-texten från den skannade
händelserapporten i demon (tests/fixtures/demo/skannad_handelserapport.pdf, påhittad). Den bedömdes som Offentlig
2026-12-11. En vanlig olycka utan någon utpekad elev ska fortsatt bli INGET (användaren 2026-10-23).
Modellen svarar inte likadant varje gång, därför flera varv. Ingen databas behövs.
"""
import argparse, asyncio, json, os, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "src"))
from diarium import agent  # noqa: E402

FALL = {
    "knuff": ("Händelserapport rast 4B", "KANSLIG",
              "Händelserapport · rast\nDatum: 2026-11-18\nPlats: Skolgården, vid klätterställningen\nKlass: 4B\n"
              "Vad hände?\nElsa Svensson blev knuffad i ryggen av Noah Berg när eleverna stod i kö till "
              "klätterställningen. Elsa föll och skrapade knät. Hon var ledsen men ville gå tillbaka till lektionen.\n"
              "Vad gjorde personalen?\nRastvakten tröstade Elsa och pratade med Noah Berg direkt. Mentorn i 4B fick "
              "veta det samma dag.\nIfylld av: rastvakten"),
    "fall": ("Tillbudsrapport fall från gunga", "INGET",
             "Tillbudsrapport\nDatum: 2026-11-18. Plats: skolgården, gungorna.\nVad hände: Elsa Svensson i 4B ramlade "
             "från gungan och skrapade knät. Ingen annan var inblandad. Personalen tvättade såret och satte på ett "
             "plåster. Vårdnadshavare informerades vid hämtning.\nÅtgärd: kontrollera underlaget under gungorna."),
}


async def main(varv):
    fel = 0
    for namn, (besk, vantat, text) in FALL.items():
        doc = json.dumps({"beskrivning": besk, "filer": [{"extraherad_text": text}]}, ensure_ascii=False)
        for _ in range(varv):
            lagrum, skal = await agent.granska_kanslighet(doc)
            ok = bool(lagrum) == (vantat == "KANSLIG")
            fel += not ok
            print(f"{'OK ' if ok else 'FEL'} {namn}: {lagrum} {skal}", flush=True)
    print(f"{fel} fel")
    return fel


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--varv", type=int, default=3)
    sys.exit(1 if asyncio.run(main(ap.parse_args().varv)) else 0)
