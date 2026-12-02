"""Provbänk för tanken i den djupa granskningen (känslighet, lagrum, maskning) i en begäran.

    .venv/bin/python tools/granskning_prov/kor.py --db /tmp/kopia.db --ut /tmp/gp [--nivaer off,low512,low,medium,xhigh]

Kör agentens egna funktioner (granska_kanslighet, kontrollera_lagrum, foresla_maskning) på samma handlingar en gång
per tankenivå och sparar svaren, tiden och antalet token. Underlaget är en KOPIA av demons databas; maskningen sparas
inte (verktyget fångas). Nivåerna: off (ingen tanke), low512 (low med tanken klippt vid 512 token), low, medium, xhigh.
"""
import argparse, asyncio, json, os, sqlite3, sys, tempfile, time

ap = argparse.ArgumentParser()
ap.add_argument("--db", required=True)
ap.add_argument("--ut", required=True)
ap.add_argument("--nivaer", default="off,low512,low,medium,xhigh")
ap.add_argument("--handlingar", default="")
arg = ap.parse_args()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "src"))
tmp = tempfile.mkdtemp(prefix="granskning_prov_")
db = os.path.join(tmp, "d.db")
src, dst = sqlite3.connect(f"file:{arg.db}?mode=ro", uri=True), sqlite3.connect(db)
src.backup(dst)
src.close()
dst.close()
os.environ["DIARIUM_DB"] = db

import httpx  # noqa: E402
from diarium import agent, mcp_server  # noqa: E402

mcp_server._check_rate = lambda: None
VERKTYG = mcp_server.mcp._tool_manager._tools
KATALOG = mcp_server.manual_sekretesskatalog()
TOKEN = []
_post = httpx.AsyncClient.post


async def _post_rakna(self, *a, **k):
    r = await _post(self, *a, **k)
    try:
        TOKEN.append(r.json().get("usage", {}).get("completion_tokens", 0))
    except Exception:
        pass
    return r

httpx.AsyncClient.post = _post_rakna


def hamta(hid):
    return json.loads(json.dumps(VERKTYG["handling_hamta"].fn(id=hid), default=str))


def satt_niva(niva):
    agent.TANKE_TAK = 512 if niva == "low512" else 4096
    os.environ["DIARIUM_AI_NIVA"] = {"off": "none", "low512": "low"}.get(niva, niva)


async def steg(namn, f):
    TOKEN.clear()
    t0 = time.time()
    sv = await f()
    return sv, {"steg": namn, "s": round(time.time() - t0, 1), "token": sum(TOKEN), "fragor": len(TOKEN)}


async def en_handling(hid):
    h = hamta(hid)
    text = json.dumps(h, ensure_ascii=False, default=str)
    markering = h.get("sekretess_lagrum") or []
    if isinstance(markering, str):
        markering = json.loads(markering or "[]")
    tider = []
    (funna, skal), t = await steg("granska", lambda: agent.granska_kanslighet(text, agent.ask_llm))
    tider.append(t)
    lagrum = (markering or funna or [None])[0]
    res = {"id": hid, "beskrivning": h.get("beskrivning"), "markering": markering, "funna": funna, "skal": skal}
    if lagrum:
        (nytt, osaker, skal2), t = await steg("lagrum", lambda: agent.kontrollera_lagrum(KATALOG, text, lagrum, "", agent.ask_llm))
        tider.append(t)
        rutor = []

        async def call_tool(namn, args):
            if namn == "maskning_foresla":
                rutor.extend(r["text"] for r in args["rutor"])
                return {}
            return hamta(args["id"])
        _, t = await steg("maskning", lambda: agent.foresla_maskning(call_tool, agent.ask_llm, "Kopior av handlingen.", hid, lagrum))
        tider.append(t)
        res.update({"lagrum_in": lagrum, "lagrum_ut": nytt, "osaker": osaker, "rutor": rutor})
    res["tider"] = tider
    return res


VALDA = [int(x) for x in arg.handlingar.split(",")] if arg.handlingar else (
    [17, 20, 27, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61]
    + [2, 3, 4, 5, 8, 9, 11, 16, 22, 24, 26, 28, 29, 30, 32, 33])
os.makedirs(arg.ut, exist_ok=True)
for niva in arg.nivaer.split(","):
    satt_niva(niva)
    with open(os.path.join(arg.ut, f"{niva}.jsonl"), "w") as ut:
        for hid in VALDA:
            r = asyncio.run(en_handling(hid))
            r["niva"] = niva
            ut.write(json.dumps(r, ensure_ascii=False) + "\n")
            ut.flush()
            print(niva, hid, r["funna"], r.get("lagrum_ut"), len(r.get("rutor", [])), sum(t["s"] for t in r["tider"]), flush=True)
