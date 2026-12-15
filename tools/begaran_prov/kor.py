"""Kör provfallen i fall.py mot den riktiga modellen och en KOPIA av demons databas.

    .venv/bin/python tools/begaran_prov/kor.py --db /tmp/kopia.db --ut res.jsonl [--repo .] [--niva low|none]

--repo väljer vilken kod som körs (till exempel en gammal version i en worktree), så att gamla och nya sättet kan
jämföras på samma fall. Den djupa granskningen (känslighet, lagrum, maskning) hoppas över: bänken mäter sökningen och
valet. Varje fall körs på en egen kopia, och inget skrivs till underlaget.
"""
import argparse
import asyncio
import functools
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time

ap = argparse.ArgumentParser()
ap.add_argument("--db", required=True)
ap.add_argument("--ut", required=True)
ap.add_argument("--repo", default=".")
ap.add_argument("--niva", default="low")
ap.add_argument("--fall", default="")
arg = ap.parse_args()
sys.path.insert(0, os.path.join(os.path.abspath(arg.repo), "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["DIARIUM_AI_NIVA"] = arg.niva
tmp = tempfile.mkdtemp(prefix="begaran_prov_")
os.environ["DIARIUM_STORE"] = os.path.join(tmp, "obj")
from fall import FALL  # noqa: E402

GRANSKNING = {"vem", "passar", "rutor"}


def facit_ids(c, facit):
    ids = set()
    for besk, rubrik in facit:
        for r in c.execute("SELECT h.id FROM handling h LEFT JOIN arende a ON a.id = h.arende_id "
                           "WHERE h.beskrivning = ? AND (? IS NULL OR a.rubrik = ?)", (besk, rubrik, rubrik)):
            ids.add(r[0])
    return ids


def kor_fall(nr, text, facit):
    db = os.path.join(tmp, f"fall{nr}.db")
    src, dst = sqlite3.connect(f"file:{arg.db}?mode=ro", uri=True), sqlite3.connect(db)
    src.backup(dst)
    src.close()
    with dst:
        dst.execute("UPDATE begaran SET ai_forslag_at = COALESCE(ai_forslag_at, '2026-01-01T00:00:00+01:00')")
    dst.close()
    os.environ["DIARIUM_DB"] = db
    from diarium import agent, mcp_server, service
    from diarium.db import connect
    mcp_server._check_rate = lambda: None
    c = connect(db)
    bid, _ = service.begaran_skapa(c, text=text, kanal="TELEFON", typ="TF", aktor=("ANVANDARE", "1"))
    c.commit()
    mal = facit_ids(c, facit)
    anrop, fragor = [], []

    async def call_tool(namn, args):
        anrop.append((namn, args))
        fn = mcp_server.mcp._tool_manager._tools[namn].fn
        return json.loads(json.dumps(fn(**args), default=str))

    async def llm(prompt, system_prompt=None, schema=None, tank=None):
        if GRANSKNING & set((schema or {}).get("properties", {})):
            return {}
        t0 = time.time()
        sv = await agent.ask_llm(prompt, system_prompt, schema, tank)
        fragor.append({"s": round(time.time() - t0, 1), "nycklar": sorted((schema or {}).get("properties", {})),
                       "svar": sv})
        return sv

    t0 = time.time()
    # Som agenten: utan tanke när koden har ASK_LLM_UTAN_TANKE (BV10; inte i äldre versioner).
    fraga = functools.partial(llm, tank=False) if hasattr(agent, "ASK_LLM_UTAN_TANKE") else llm
    # Som agenten: valet tänker när koden har begaran_val_llm (BV11), om inte DIARIUM_BEGARAN_VAL_TANKE=0.
    val = {}
    if hasattr(agent, "begaran_val_llm"):
        val["val_llm"] = functools.partial(llm, tank=agent.begaran_val_llm() is agent.ask_llm)
    asyncio.run(agent.begaran_forslag_once(call_tool, fraga, **val))
    tid = round(time.time() - t0, 1)
    valda = {r[0] for r in c.execute("SELECT handling_id FROM begaran_handling WHERE begaran_id = ?", (bid,))}
    b = c.execute("SELECT ai_sokord, ai_fel FROM begaran WHERE id = ?", (bid,)).fetchone()
    c.close()
    return {"fall": nr, "text": text, "facit": sorted(mal), "valda": sorted(valda), "hittade": len(mal & valda),
            "av": len(mal), "extra": len(valda - mal), "sokord": json.loads(b[0] or "[]"), "fel": b[1],
            "sokningar": sum(1 for n, _ in anrop if n in ("sok", "begaran_sok")),
            "lasta": sum(1 for n, _ in anrop if n == "handling_hamta"), "fragor": fragor, "s": tid}


with open(arg.ut, "a") as ut:
    for nr, (text, facit) in enumerate(FALL, 1):
        if arg.fall and str(nr) not in arg.fall.split(","):
            continue
        r = kor_fall(nr, text, facit)
        r.update({"repo": arg.repo, "niva": arg.niva})
        ut.write(json.dumps(r, ensure_ascii=False) + "\n")
        ut.flush()
        print(f"fall {nr}: {r['hittade']}/{r['av']} rätt, {r['extra']} extra, {r['sokningar']} sökningar, "
              f"{len(r['fragor'])} frågor, {r['s']} s, sökord {r['sokord']}" + (f" FEL {r['fel']}" if r["fel"] else ""),
              flush=True)
shutil.rmtree(tmp, ignore_errors=True)
