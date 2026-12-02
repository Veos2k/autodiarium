"""Provbänk för maskningen (MN8 i docs/plan/2026-12-02_maskning_noggrann.md).

    .venv/bin/python tools/maskning_prov/kor.py --db /tmp/kopia.db --store /tmp/diarium-demo/obj --ut /tmp/mp [--lagen utan,ny]

Kör agentens foresla_maskning på de sekretessmarkerade handlingarna i en KOPIA av demons databas, utan tanke.
- utan: förslaget sparas direkt (som förut, men med hela ord och namndelar, MN1 och MN3).
- ny: förslaget kontrolleras i varv med bilder (MN5).
Inget sparas: maskning_foresla fångas, maskning_visa körs på riktigt. För varje handling sparas de maskade texterna,
texten som går att läsa efteråt, varven och tiden. Läsbara elevnamn räknas mot listan NAMN.
"""
import argparse, asyncio, json, os, re, sqlite3, sys, tempfile, time

ap = argparse.ArgumentParser()
ap.add_argument("--db", required=True)
ap.add_argument("--store", required=True)
ap.add_argument("--ut", required=True)
ap.add_argument("--lagen", default="utan,ny")
ap.add_argument("--handlingar", default="17,20,27,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61")
arg = ap.parse_args()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "src"))
tmp = tempfile.mkdtemp(prefix="maskning_prov_")
db = os.path.join(tmp, "d.db")
src, dst = sqlite3.connect(f"file:{arg.db}?mode=ro", uri=True), sqlite3.connect(db)
src.backup(dst)
src.close()
dst.close()
os.environ.update({"DIARIUM_DB": db, "DIARIUM_STORE": arg.store})

from diarium import agent, mcp_server, redact  # noqa: E402
from diarium.store import get_store  # noqa: E402

mcp_server._check_rate = lambda: None
VERKTYG = mcp_server.mcp._tool_manager._tools
# Elevernas och vårdnadshavarnas namn i demons handlingar (seed_demo.py). Ett namn som går att läsa efteråt räknas.
NAMN = ["Gustav", "Gran", "Vera", "Vaskadotter", "Rasmus", "Rask", "Wilma", "Wilmas", "Wall", "Selma", "Sjö", "Kevin",
        "Liv", "Elsa", "Leo", "Alva", "Svensson", "Lindqvist", "Jenny", "Karin", "Sara", "Ek"]


def verktyg(namn, args):
    return json.loads(json.dumps(VERKTYG[namn].fn(**args), default=str))


async def en_handling(hid, lage):
    h = verktyg("handling_hamta", {"id": hid})
    markering = h.get("sekretess_lagrum") or []
    if isinstance(markering, str):
        markering = json.loads(markering or "[]")
    lagrum = markering[0]
    sparat, varv = {}, []

    async def call_tool(namn, args):
        if namn == "maskning_foresla":
            sparat.setdefault(args["fil_id"], []).extend(args["rutor"])
            return {}
        return verktyg(namn, args)

    async def kontroll(prompt, system, schema, bilder=None):
        t0 = time.time()
        sv = await agent.ASK_LLM_UTAN_TANKE(prompt, system, schema, bilder=bilder)
        varv.append({"s": round(time.time() - t0, 1), "bilder": len(bilder or []), "svar": sv})
        return sv

    t0 = time.time()
    await agent.foresla_maskning(call_tool, agent.ASK_LLM_UTAN_TANKE, "Kopior av handlingen.", hid, lagrum,
                                 kontroll_llm=kontroll if lage == "ny" else None)
    res = {"id": hid, "lage": lage, "lagrum": lagrum, "s": round(time.time() - t0, 1), "varv": varv, "filer": []}
    for fil_id, rutor in sparat.items():
        sha = sqlite3.connect(db).execute("SELECT sha256 FROM fil WHERE id = ?", (fil_id,)).fetchone()[0]
        vy = redact.visa(get_store().read(sha), [{k: v for k, v in r.items() if k != "lagrum"} for r in rutor])
        kvar = [f"{n}×{k}" for n in NAMN if (k := len(re.findall(rf"(?<![\wåäöÅÄÖ]){n}(?![\wåäöÅÄÖ])", vy["kvar"])))]
        res["filer"].append({"fil_id": fil_id, "maskat": [t["text"] for t in vy["traffar"]], "kvar_namn": kvar,
                             "kvar": vy["kvar"]})
    return res


os.makedirs(arg.ut, exist_ok=True)
for lage in arg.lagen.split(","):
    with open(os.path.join(arg.ut, f"{lage}.jsonl"), "w") as ut:
        for hid in [int(x) for x in arg.handlingar.split(",")]:
            r = asyncio.run(en_handling(hid, lage))
            ut.write(json.dumps(r, ensure_ascii=False) + "\n")
            ut.flush()
            print(lage, hid, r["s"], len(r["varv"]), [f["kvar_namn"] for f in r["filer"]],
                  [f["maskat"] for f in r["filer"]], flush=True)
