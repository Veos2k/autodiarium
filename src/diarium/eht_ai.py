"""AI-stödet fyller i elevärendenas formulär (användaren 2026-10-21: AI:n gör så mycket som går, människan granskar
och trycker OK). Förslaget sparas som utkast på uppgiften (arende_uppgift.data: utkast, utkast_av = "AI"); inget
skickas och ingen uppgift blir gjord förrän en människa klickar på knappen.

Underlaget är det som står i ärendet: rubrik, typ, deltagarna, texten i ärendets handlingar (anmälan, mejl,
anteckningar) och det som redan fyllts i på tidigare uppgifter. AI-stödet är den lokala modellen (agent.ask_llm):
inget lämnar servern.
"""
import json
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

from . import eht_mallar as M

VANTA = 240  # sekunder: ett formulär med samtal och frågor är en lång text för den lokala modellen

SYSTEM = ("Du hjälper elevhälsoteamet på en svensk skola att dokumentera ett elevärende enligt skollagen 6 kap. "
          "(kränkande behandling), 4 kap. 8 § (klagomål) eller 7 kap. 19 a § (frånvaro). Du fyller i ett formulär "
          "utifrån det som står i ärendet. Hitta aldrig på fakta: det som inte står i underlaget lämnar du tomt, "
          "utom fältet 'fragor' där du skriver förslag på frågor. Skriv sakligt, kort och på korrekt svenska. "
          "Svara bara med JSON enligt schemat.")


def _schema(mall):
    props = {}
    for f in M.MALLAR[mall]["falt"]:
        if f["typ"] == "val":
            props[f["namn"]] = {"type": "string", "enum": ["", *f["val"]]}
        elif f["typ"] == "flerval":
            props[f["namn"]] = {"type": "array", "items": {"type": "string", "enum": list(f["val"])}}
        elif f["typ"] == "deltagare":
            props[f["namn"]] = {"type": "array", "items": {"type": "string"}}
        elif f["typ"] == "rader":
            under = {}
            for u in f["falt"]:
                under[u["namn"]] = ({"type": "string", "enum": ["", *u["val"]]} if u["typ"] == "val" else {"type": "string"})
            props[f["namn"]] = {"type": "array", "maxItems": f["antal"],
                                "items": {"type": "object", "properties": under, "required": list(under)}}
        else:
            props[f["namn"]] = {"type": "string"}
    return {"type": "object", "properties": props, "required": list(props)}


def underlag(conn, arende_id, uppgift_id):
    """Texten som AI-stödet läser: ärendet, deltagarna (id och namn), handlingarnas text och tidigare formulär."""
    a = conn.execute("SELECT arende_nr, rubrik, typ, oppnad_at FROM arende WHERE id = ?", (arende_id,)).fetchone()
    rader = [f"Ärende {a['arende_nr']}: {a['rubrik']} (typ {a['typ']}, öppnat {str(a['oppnad_at'])[:10]})", ""]
    delt = conn.execute("SELECT d.id, d.roll, d.namn, d.enhet, p.klass FROM arende_deltagare d "
                        "LEFT JOIN person p ON p.id = d.person_id WHERE d.arende_id = ? ORDER BY d.id", (arende_id,)).fetchall()
    if delt:
        rader.append("Deltagare (id: roll, namn, klass):")
        rader += [f"- {d['id']}: {d['roll']}, {d['namn']}, {d['klass'] or d['enhet'] or ''}" for d in delt]
        rader.append("")
    for h in conn.execute("SELECT h.id, h.beskrivning, h.riktning, COALESCE(h.inkom_at, h.upprattad_at) AS datum, "
                          "(SELECT GROUP_CONCAT(f.extraherad_text, ' ') FROM fil f WHERE f.handling_id = h.id AND f.roll = 'ORIGINAL') AS text "
                          "FROM handling h WHERE h.arende_id = ? AND h.makulerad_at IS NULL ORDER BY datum", (arende_id,)):
        rader += [f"## Handling {h['id']} ({h['riktning']}, {str(h['datum'])[:10]}): {h['beskrivning']}",
                  (h["text"] or "")[:4000], ""]
    for u in conn.execute("SELECT mall, data FROM arende_uppgift WHERE arende_id = ? AND id != ? AND data IS NOT NULL",
                          (arende_id, uppgift_id)):
        d = json.loads(u["data"]).get("varden")
        if d:
            rader += [f"## Ifyllt formulär {u['mall']}", json.dumps(d, ensure_ascii=False)[:3000], ""]
    return "\n".join(rader)[:20000]


def stada(mall, svar, deltagar_id):
    """Håll förslaget inom formuläret: okända fält bort, val utanför listan bort, deltagare bara ärendets."""
    ut = M.tomma_varden(mall)
    if not isinstance(svar, dict):
        return ut
    for f in M.MALLAR[mall]["falt"]:
        v = svar.get(f["namn"])
        if f["typ"] == "val":
            ut[f["namn"]] = v if v in f["val"] else ""
        elif f["typ"] == "flerval":
            ut[f["namn"]] = [x for x in (v or []) if x in f["val"]] if isinstance(v, list) else []
        elif f["typ"] == "deltagare":
            ut[f["namn"]] = [str(x) for x in (v or []) if str(x) in deltagar_id] if isinstance(v, list) else []
        elif f["typ"] == "rader":
            rader = []
            for r in (v if isinstance(v, list) else [])[:f["antal"]]:
                if not isinstance(r, dict):
                    continue
                rad = {}
                for u in f["falt"]:
                    x = str(r.get(u["namn"]) or "").strip()
                    if u["typ"] == "val" and x not in u["val"]:
                        x = ""
                    if u["typ"] == "datum":
                        try:
                            datetime.strptime(x, "%Y-%m-%d")
                        except ValueError:
                            x = ""
                    rad[u["namn"]] = x[:4000]
                if any(rad.values()):
                    rader.append(rad)
            ut[f["namn"]] = rader
        elif f["typ"] == "datum":
            x = str(v or "").strip()
            try:
                datetime.strptime(x, "%Y-%m-%d")
                ut[f["namn"]] = x
            except ValueError:
                ut[f["namn"]] = ""
        else:
            ut[f["namn"]] = str(v or "").strip()[:8000]
    return ut


async def fyll_uppgift(uppgift_id, llm=None, conn=None):
    """Låt AI-stödet fylla i formuläret för en öppen uppgift. True om ett utkast sparades."""
    import asyncio
    from .db import connect, logg, db_sokvag
    egen = conn is None
    conn = conn or connect(db_sokvag())
    try:
        u = conn.execute("SELECT * FROM arende_uppgift WHERE id = ?", (uppgift_id,)).fetchone()
        if not u or not u["mall"] or u["mall"] not in M.MALLAR or u["klar_at"]:
            return False
        mall = u["mall"]
        text = underlag(conn, u["arende_id"], uppgift_id)
        deltagar_id = {str(r[0]) for r in conn.execute("SELECT id FROM arende_deltagare WHERE arende_id = ?", (u["arende_id"],))}
        falt = "\n".join(f"- {f['namn']}: {f['etikett']}" + (" (val ur listan)" if f["typ"] in ("val", "flerval") else "")
                         + (" (deltagarnas id)" if f["typ"] == "deltagare" else "") for f in M.MALLAR[mall]["falt"])
        idag = datetime.now(ZoneInfo("Europe/Stockholm")).strftime("%Y-%m-%d")
        prompt = (f"Formulär: {M.MALLAR[mall]['titel']}. I dag är {idag}. Datum skrivs ÅÅÅÅ-MM-DD.\n"
                  f"Fälten:\n{falt}\n\nUnderlaget (ärendet):\n{text}")
        if llm is None:
            from .agent import ask_llm
            llm = lambda p, s, sc: ask_llm(p, s, sc, tank=False)  # noqa: E731
        try:
            svar = await asyncio.wait_for(llm(prompt, SYSTEM, _schema(mall)), VANTA)
        except Exception as e:  # noqa: BLE001 – AI-stödet är ett stöd: utan svar fyller människan i
            print(f"eht_ai: inget förslag för uppgift {uppgift_id}: {type(e).__name__}: {e}", file=sys.stderr)
            return False
        if isinstance(svar, str):
            try:
                svar = json.loads(svar)
            except ValueError:
                return False
        utkast = stada(mall, svar, deltagar_id)
        data = json.loads(u["data"]) if u["data"] else {}
        if data.get("utkast_av") == "ANVANDARE":
            return False  # en människa har redan sparat ett eget utkast: det skrivs aldrig över
        data.update({"utkast": utkast, "utkast_av": "AI", "utkast_at": datetime.now(ZoneInfo("Europe/Stockholm")).isoformat(timespec="seconds")})
        with conn:
            conn.execute("UPDATE arende_uppgift SET data = ? WHERE id = ?", (json.dumps(data, ensure_ascii=False), uppgift_id))
            logg(conn, "AI", "UPDATE", "arende_uppgift", uppgift_id, efter=json.dumps({"utkast": "i ärendet"}),
                 kanal="eht_ai")
        return True
    finally:
        if egen:
            conn.close()


async def fyll_alla(llm=None, max_antal=20):
    """Natten (agent.py): fyll i utkast för öppna uppgifter med formulär som saknar utkast. Returnerar antalet."""
    from .db import connect, db_sokvag
    conn = connect(db_sokvag())
    try:
        ids = [r[0] for r in conn.execute(
            "SELECT u.id FROM arende_uppgift u JOIN arende a ON a.id = u.arende_id WHERE u.klar_at IS NULL AND u.mall IS NOT NULL "
            "AND a.status = 'OPPEN' AND (u.data IS NULL OR json_extract(u.data, '$.utkast') IS NULL) ORDER BY u.tidsmal_at LIMIT ?",
            (max_antal,))]
    finally:
        conn.close()
    n = 0
    for uid in ids:
        n += bool(await fyll_uppgift(uid, llm))
    return n
