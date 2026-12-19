"""Provbänk för AI-stödets klassning: kör provfallen mot den lokala modellen på olika tankenivåer.

Körs från repots rot (behöver modellen på LOCAL_LLM_URL, inte en del av testsviten):
    uv run python tools/ai_prov/kor.py none medium low high
Resultat: /tmp/aiprov/res_<nivå>.jsonl. Poäng: uv run python tools/ai_prov/poang.py
Handlingarna tas emot med samma intag som riktiga mejl (intake.ingest) i en egen databas.
"""
import asyncio, email.message, email.utils, json, os, shutil, sys, time
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from fall import FALL

UT = Path(os.environ.get("AIPROV_UT", "/tmp/aiprov"))
SAMTIDIGA = int(os.environ.get("AIPROV_SAMTIDIGA", "2"))


def eml(f, nar):
    m = email.message.EmailMessage()
    m["From"], m["To"], m["Subject"] = f["fran"], "diarium@exempelskolan.se", f["amne"]
    m["Date"] = email.utils.format_datetime(nar)
    m["Message-ID"] = f"<prov-{f['nr']}@aiprov>"
    m.set_content(f["text"])
    if f["bilaga"]:
        m.add_attachment(f["bilaga"], subtype="plain", filename=f"{f['amne'][:30]}.txt")
    return bytes(m)


def forbered():
    """Tar emot alla provmejl i en ny databas och sparar handlingarna som modellen får se."""
    UT.mkdir(exist_ok=True)
    os.environ["DIARIUM_STORE"] = str(UT / "obj")
    from diarium.db import connect
    from diarium.intake import ingest
    from diarium.service import handling_hamta, tagg_lista
    from diarium.store import get_store
    db = UT / "d.db"
    db.unlink(missing_ok=True)
    conn, store = connect(str(db)), get_store()
    start = datetime(2027, 3, 1, 8, 0).astimezone()
    handlingar = {}
    for f in FALL:
        hid = ingest(conn, store, eml(f, start + timedelta(hours=7 * f["nr"])), "mejl.eml", "application/eml")
        handlingar[f["nr"]] = handling_hamta(conn, hid)
    return handlingar, tagg_lista(conn)


async def kor(niva, handlingar, taggar):
    import httpx
    from diarium import agent
    from diarium.katalog import MANUAL_TEXT, IHP
    os.environ["DIARIUM_AI_NIVA"] = niva
    ihp_text = json.dumps(IHP, ensure_ascii=False, indent=2)
    tagg_text = "\n".join(f"- {t['slug']}: {t['namn']} ({t['facett']})" + (f" – {t['beskrivning']}" if t.get("beskrivning") else "")
                          for t in taggar)
    system = agent.bygg_systemprompt(MANUAL_TEXT, ihp_text, tagg_text)
    schema = agent.klassa_schema(list(IHP), [t["slug"] for t in taggar])

    # Räkna token: varje svar från modellen läses av när ask_llm postar.
    anvant = {}
    orig_post = httpx.AsyncClient.post
    async def post(self, *a, **k):
        r = await orig_post(self, *a, **k)
        try:
            u = r.json().get("usage") or {}
            nyckel = asyncio.current_task().get_name()
            for f in ("prompt_tokens", "completion_tokens"):
                anvant.setdefault(nyckel, {}).setdefault(f, 0)
                anvant[nyckel][f] += u.get(f) or 0
            anvant[nyckel]["anrop"] = anvant[nyckel].get("anrop", 0) + 1
        except Exception:
            pass
        return r
    httpx.AsyncClient.post = post

    fil = UT / f"res_{niva}.jsonl"
    klara = {json.loads(r)["nr"] for r in fil.read_text().splitlines()} if fil.exists() else set()
    sem = asyncio.Semaphore(SAMTIDIGA)

    async def ett(nr):
        async with sem:
            asyncio.current_task().set_name(f"{niva}-{nr}")
            prompt = f"Klassa denna handling:\n{json.dumps(handlingar[nr], ensure_ascii=False, default=str)}"
            t = time.time()
            agent.UTAN_TANKE = False
            try:
                svar, fel = await agent.ask_llm(prompt, system, schema=schema), None
            except Exception as e:
                svar, fel = None, f"{type(e).__name__}: {e}"[:300]
            rad = {"nr": nr, "niva": niva, "sek": round(time.time() - t, 1), "svar": svar, "fel": fel,
                   "utan_tanke": agent.UTAN_TANKE, "token": anvant.get(f"{niva}-{nr}", {})}
            with fil.open("a") as ut:
                ut.write(json.dumps(rad, ensure_ascii=False) + "\n")
            print(niva, nr, rad["sek"], "FEL " + fel if fel else (svar or {}).get("process_kod"), flush=True)

    await asyncio.gather(*(ett(nr) for nr in handlingar if nr not in klara))


if __name__ == "__main__":
    handlingar, taggar = forbered()
    for niva in sys.argv[1:] or ["none", "medium"]:
        asyncio.run(kor(niva, handlingar, taggar))
