"""Provbänk för AI-stödets förslag på en tjänstebegäran (TJ20–TJ26): kör provfallen med den riktiga modellen.

Körs från repots rot (behöver modellen på LOCAL_LLM_URL och demons databas, inte en del av testsviten):
    .venv/bin/python tools/tjanst_prov/kor.py [antal varv] [fallnummer ...]
Varje varv börjar från en ny kopia av demons databas. Resultat: /tmp/tjprov/res.jsonl (ett fall per rad, med
kandidater, modellens frågor och svar) och en sammanfattning på skärmen. Kravet (användaren 2026-11-20): rätt i
varje fall, i varje varv.
"""
import asyncio, json, os, shutil, sqlite3, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from fall import FALL

UT = Path(os.environ.get("TJPROV_UT", "/tmp/tjprov"))
DEMO = os.environ.get("TJPROV_DB", "/tmp/diarium-demo/d.db")


def ny_databas():
    """En kopia av demons databas, utan tjänstebegäranden, med provfallen som nya begäranden."""
    UT.mkdir(exist_ok=True)
    bas = UT / "bas.db"
    if not bas.exists():
        src = sqlite3.connect(f"file:{DEMO}?mode=ro", uri=True)
        dst = sqlite3.connect(bas)
        src.backup(dst)
        src.close(), dst.close()
    db = UT / "kor.db"
    for p in UT.glob("kor.db*"):
        p.unlink()
    shutil.copy(bas, db)
    os.environ["DIARIUM_DB"] = str(db)
    from diarium.db import connect
    conn = connect(str(db))
    with conn:
        for t in ("tjanstebegaran_urval", "tjanstebegaran_ai", "tjanstebegaran_handling", "tjanstebegaran"):
            conn.execute(f"DELETE FROM {t}")
        ids = {}
        for f in FALL:
            ids[f["nr"]] = conn.execute(
                "INSERT INTO tjanstebegaran (epost, uppdrag, vad, varfor, arende_nr, status, skapad_at) "
                "VALUES (?, ?, ?, ?, ?, 'NY', '2026-11-20T20:00:00+01:00')",
                (f["epost"], f["uppdrag"], f["vad"], f["varfor"], f["arende_nr"])).lastrowid
    return conn, ids


def handling_id(conn, nyckel):
    """Id för en handling i facit (fall.H). Stoppar om nyckeln inte pekar ut exakt en handling i den här databasen."""
    beskrivning, rubrik, ord = nyckel
    rader = conn.execute(
        "SELECT h.id FROM handling h LEFT JOIN arende a ON a.id = h.arende_id LEFT JOIN fts_handling f ON f.rowid = h.id "
        "WHERE h.makulerad_at IS NULL AND h.beskrivning = ? AND (? IS NULL OR a.rubrik = ?) "
        "AND (? IS NULL OR f.extraherad_text LIKE '%' || ? || '%')", (beskrivning, rubrik, rubrik, ord, ord)).fetchall()
    if len(rader) != 1:
        raise SystemExit(f"Facit {nyckel} pekar ut {len(rader)} handlingar i {DEMO}, inte en. Rätta fall.py.")
    return rader[0][0]


async def kor(varv, valda):
    from diarium import agent, mcp_server
    mcp_server._check_rate = lambda: None
    conn, ids = ny_databas()
    facit = {f["nr"]: ({handling_id(conn, n) for n in f["maste"]}, {handling_id(conn, n) for n in f["far"]}) for f in FALL}
    with conn:
        conn.execute("UPDATE tjanstebegaran SET status = 'KLAR' WHERE id NOT IN (%s)" % ",".join(
            str(ids[n]) for n in valda))
    samtal = []

    async def call_tool(namn, args):
        fn = mcp_server.mcp._tool_manager._tools[namn].fn
        return json.loads(json.dumps(fn(**args), default=str))

    async def llm(prompt, system_prompt=None, schema=None):
        t0 = time.time()
        svar = await agent.ask_llm(prompt, system_prompt, schema)
        samtal.append({"prompt": prompt, "svar": svar, "s": round(time.time() - t0, 1)})
        return svar

    t0 = time.time()
    while conn.execute("SELECT 1 FROM tjanstebegaran WHERE status = 'NY' AND id NOT IN "
                       "(SELECT tjanstebegaran_id FROM tjanstebegaran_ai)").fetchone():
        await agent.tjanst_forslag_once(call_tool, llm)
    res = []
    for f in FALL:
        if f["nr"] not in valda:
            continue
        tid = ids[f["nr"]]
        rader = conn.execute("SELECT handling_id, ai_lamna, ai_skal FROM tjanstebegaran_urval WHERE "
                             "tjanstebegaran_id = ?", (tid,)).fetchall()
        ai = conn.execute("SELECT notering, fel, kommentar, avsla FROM tjanstebegaran_ai WHERE tjanstebegaran_id = ?",
                          (tid,)).fetchone()
        foreslagna = {r[0] for r in rader if r[1]}
        maste, far = facit[f["nr"]]
        ratt = maste <= foreslagna <= (maste | far) and not (ai and ai[1])
        if f.get("avsla") is not None:
            ratt = ratt and bool(ai and ai[3]) == f["avsla"]
        res.append({"varv": varv, "nr": f["nr"], "ratt": ratt, "foreslagna": sorted(foreslagna),
                    "saknas": sorted(maste - foreslagna), "fel": sorted(foreslagna - maste - far),
                    "urval": [list(r) for r in rader], "notering": ai[0] if ai else None, "ai_fel": ai[1] if ai else None,
                    "kommentar": ai[2] if ai else None, "avsla": bool(ai and ai[3])})
    with open(UT / "res.jsonl", "a") as ut:
        for r in res:
            ut.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(UT / "samtal.jsonl", "a") as ut:
        for s in samtal:
            ut.write(json.dumps({"varv": varv, **s}, ensure_ascii=False, default=str) + "\n")
    conn.close()
    return res, time.time() - t0


def main():
    varv = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    valda = {int(x) for x in sys.argv[2:]} or {f["nr"] for f in FALL}
    os.environ.setdefault("DIARIUM_AI_NIVA", "low")  # som demon
    alla = []
    for v in range(1, varv + 1):
        res, s = asyncio.run(kor(v, valda))
        alla += res
        print(f"varv {v}: {sum(r['ratt'] for r in res)}/{len(res)} rätt på {s:.0f} s", flush=True)
        for r in res:
            if not r["ratt"]:
                print(f"  fall {r['nr']}: föreslog {r['foreslagna']}, saknas {r['saknas']}, fel {r['fel']}, "
                      f"nej {r['avsla']}, fel i AI {r['ai_fel']}, kommentar {r['kommentar']}", flush=True)
    print(f"TOTALT {sum(r['ratt'] for r in alla)}/{len(alla)} rätt")


if __name__ == "__main__":
    main()
