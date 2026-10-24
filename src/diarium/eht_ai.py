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
          "(kränkande behandling), 4 kap. 8 § (klagomål), 7 kap. 19 a § (frånvaro) eller 5 kap. 9–10 §§ (skadegörelse och "
          "andra allvarligare förseelser). Du fyller i ett formulär "
          "utifrån det som står i ärendet. Hitta aldrig på fakta: det som inte står i underlaget lämnar du tomt, "
          "utom fältet 'fragor' där du skriver förslag på frågor. Skriv sakligt, kort och på korrekt svenska. "
          "Svara bara med JSON enligt schemat.")


def _schema(mall, falt=None):
    """JSON-schemat för de fält som AI-stödet får fylla i (eht_mallar.AI_FALT, eller `falt`)."""
    props = {}
    for f in (M.ai_falt(mall) if falt is None else falt):
        if f["typ"] == "val":
            props[f["namn"]] = {"type": "string", "enum": ["", *f["val"]]}
        elif f["typ"] == "flerval":
            props[f["namn"]] = {"type": "array", "items": {"type": "string", "enum": list(f["val"])}}
        elif f["typ"] == "deltagare":
            props[f["namn"]] = {"type": "array", "items": {"type": "string"}}
        elif f["typ"] == "rader":
            under = {}
            for u in f["falt"]:
                if u.get("ai") is False:
                    continue  # till exempel svaret på en fråga: det skriver bara människan
                under[u["namn"]] = ({"type": "string", "enum": ["", *u["val"]]} if u["typ"] == "val" else {"type": "string"})
            # Frågorna: modellen skriver ofta en rad per elev; de slås ihop efteråt (sla_ihop_fragor), så fler får plats.
            props[f["namn"]] = {"type": "array", "maxItems": f["antal"] * (2 if f["namn"] == "fragor" else 1),
                                **({"minItems": 6} if f["namn"] == "fragor" else {}),
                                "items": {"type": "object", "properties": under, "required": list(under)}}
        else:
            props[f["namn"]] = {"type": "string"}
    return {"type": "object", "properties": props, "required": list(props)}


# Frågorna i en utredning (användaren 2026-10-23): "Hela poängen är att hjälpa de inblandade, inte att det ska låta bra
# eller enbart följa lagen." Frågorna bygger på ett relationsinriktat (restorativt) samtal och lirkar fram orsaken.
FRAGOR_RAD = (
    "Om fältet fragor: skriv en fråga för varje punkt nedan (7 frågor), i den ordningen, med vem frågan ställs till i "
    "'till' (namn eller roll ur ärendet: den utsatta eleven, den andra eleven, vårdnadshavare, personal som såg det). "
    "En fråga till flera står bara en gång, med alla i 'till', till exempel \"Lina och Max, var för sig\". Lämna "
    "'svar' tomt. Frågorna ska hjälpa de inblandade att förstå varandra och hitta en lösning de själva kan stå bakom, "
    "inte låta bra eller bara följa lagen.\n"
    "1. Vad som hände, med var och ens egna ord (berätta …).\n"
    "2. Vad som hände precis innan, och vad som ledde fram till det.\n"
    "3. Hur det brukar vara mellan eleverna, och om något har förändrats (i gruppen, i skolan, hemma).\n"
    "4. Vad var och en tänkte och kände då, och hur det känns nu.\n"
    "5. Vem som har påverkats och hur, också andra än de som var med.\n"
    "6. Vad var och en behöver för att det ska bli bra igen.\n"
    "7. Vad var och en själv kan göra, och vad skolan kan göra, så att det inte händer igen.\n"
    "Öppna frågor (vad, hur, berätta), en sak per fråga, enkla ord som en elev förstår. Inga ledande frågor och inga "
    "skuldfrågor som \"varför gjorde du så?\". Använd det som står i ärendet så att frågorna blir konkreta.\n")


def sla_ihop_fragor(rader):
    """Samma fråga till flera blir en rad ("Gustav och Hanna, var för sig"). Den lokala modellen upprepade annars varje
    fråga för varje elev och fyllde raderna med hälften så många frågor (prov 2026-10-23)."""
    ut, plats = [], {}
    for r in rader:
        nyckel = " ".join(str(r.get("fraga") or "").lower().split()).rstrip("?.!")
        if not nyckel:
            continue
        if nyckel in plats:
            rad = ut[plats[nyckel]]
            vem = [v for v in rad.pop("_vem") + [r.get("till") or ""] if v]
            rad["_vem"] = list(dict.fromkeys(vem))
        else:
            plats[nyckel] = len(ut)
            ut.append({**r, "_vem": [r.get("till")] if r.get("till") else []})
    for rad in ut:
        vem = rad.pop("_vem")
        rad["till"] = (", ".join(vem[:-1]) + " och " + vem[-1] + ", var för sig") if len(vem) > 1 else (vem[0] if vem else "")
    return ut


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
            for r in (v if isinstance(v, list) else [])[:f["antal"] * (2 if f["namn"] == "fragor" else 1)]:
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


def _tom(v):
    return v in (None, "", [], {})


SVAR_RAD = (
    "Det här är steg 2 i utredningen. Underlaget är svaren på frågorna och det som sades i samtalen, som en människa "
    "har skrivit i formuläret, och det som står i ärendet. Skriv bara det som står där: vem som sa vad, och vad som "
    "stämmer överens och vad som inte gör det. Hitta aldrig på något. Skriv om eleverna med namn, sakligt och utan "
    "värdeord. Om fälten:\n"
    "- vad: vad som har hänt enligt utredningen, i den ordning det hände, med vad var och en berättar.\n"
    "- bedomning: välj det svar i listan som underlaget stöder. Räcker underlaget inte, välj \"Det går inte att "
    "avgöra\". Trakasserier (diskrimineringslagen) bara om det finns ett samband med en diskrimineringsgrund.\n"
    "- motivering: varför skolan bedömer så, med rubrikerna \"Det som talar för:\", \"Det som talar emot:\" och "
    "\"Skolans slutsats:\", och bara med det som står i underlaget.\n")


def rubriker_pa_egen_rad(text):
    """Modellen skriver ofta rubrikerna i motiveringen i löptexten: varje rubrik börjar en ny rad med en tom rad före."""
    import re
    text = re.sub(r"\s*(Det som talar för:|Det som talar emot:|Skolans slutsats:)\s*", r"\n\n\1\n", text).strip()
    return re.sub(r"\n{3,}", "\n\n", text)


async def fyll_uppgift(uppgift_id, llm=None, conn=None, ifyllt=None, steg=None):
    """Låt AI-stödet fylla i formuläret för en öppen uppgift. True om ett utkast sparades.

    AI-stödet fyller bara i fälten i eht_mallar.AI_FALT, och bara de som är tomma. `ifyllt` är det som människan har
    skrivit i formuläret när hen klickade på knappen: det står kvar och är en del av underlaget (användaren
    2026-10-23: det man skrivit i "Hur ser det ut nu?" skrevs över och användes inte). Natten (ifyllt None) skriver
    aldrig över ett utkast som en människa har sparat."""
    import asyncio
    from .db import connect, logg, db_sokvag
    egen = conn is None
    conn = conn or connect(db_sokvag())
    try:
        u = conn.execute("SELECT * FROM arende_uppgift WHERE id = ?", (uppgift_id,)).fetchone()
        if not u or not u["mall"] or u["mall"] not in M.MALLAR or u["klar_at"]:
            return False
        mall = u["mall"]
        ai = M.svar_falt(mall) if steg == "svar" else M.ai_falt(mall)
        if not ai:
            return False  # här skriver människan själv: AI-stödet har inget underlag att fylla i från
        if steg == "svar" and not M.har_svar(ifyllt or {}):
            return False  # steg 2 bygger bara på svaren och samtalen: utan dem finns inget underlag
        text = underlag(conn, u["arende_id"], uppgift_id)
        deltagar_id = {str(r[0]) for r in conn.execute("SELECT id FROM arende_deltagare WHERE arende_id = ?", (u["arende_id"],))}
        falt = "\n".join(f"- {f['namn']}: {f['etikett']}" + (" (val ur listan)" if f["typ"] in ("val", "flerval") else "")
                         + (" (deltagarnas id)" if f["typ"] == "deltagare" else "") for f in ai)
        idag = datetime.now(ZoneInfo("Europe/Stockholm")).strftime("%Y-%m-%d")
        bas = {**M.tomma_varden(mall), **{k: v for k, v in (ifyllt or {}).items() if not _tom(v)}}
        redan = {f["etikett"]: bas[f["namn"]] for f in M.MALLAR[mall]["falt"] if not _tom(bas.get(f["namn"]))}
        prompt = (f"Formulär: {M.MALLAR[mall]['titel']}. I dag är {idag}. Datum skrivs ÅÅÅÅ-MM-DD.\n"
                  f"Fälten du fyller i:\n{falt}\n\n"
                  + (FRAGOR_RAD + "\n" if any(f["namn"] == "fragor" for f in ai) else "")
                  + (SVAR_RAD + "\n" if steg == "svar" else "")
                  + (f"Det här har en människa redan skrivit i formuläret. Det står kvar. Använd det som underlag och "
                     f"upprepa det inte:\n{json.dumps(redan, ensure_ascii=False)[:12000 if steg == 'svar' else 4000]}\n\n"
                     if redan else "")
                  + f"Underlaget (ärendet):\n{text}")
        if llm is None:
            from .agent import ask_llm
            llm = lambda p, s, sc: ask_llm(p, s, sc, tank=False)  # noqa: E731
        try:
            svar = await asyncio.wait_for(llm(prompt, SYSTEM, _schema(mall, ai)), VANTA)
        except Exception as e:  # noqa: BLE001 – AI-stödet är ett stöd: utan svar fyller människan i
            print(f"eht_ai: inget förslag för uppgift {uppgift_id}: {type(e).__name__}: {e}", file=sys.stderr)
            return False
        if isinstance(svar, str):
            try:
                svar = json.loads(svar)
            except ValueError:
                return False
        forslag = stada(mall, svar, deltagar_id)
        if steg == "svar" and forslag.get("motivering"):
            forslag["motivering"] = rubriker_pa_egen_rad(forslag["motivering"])
        if isinstance(forslag.get("fragor"), list):
            forslag["fragor"] = sla_ihop_fragor(forslag["fragor"])[:8]
        # Bara AI-fälten, och bara där inget står: det som människan har skrivit står kvar.
        utkast = dict(bas)
        for f in ai:
            if _tom(utkast.get(f["namn"])):
                utkast[f["namn"]] = forslag[f["namn"]]
        data = json.loads(u["data"]) if u["data"] else {}
        if ifyllt is None and data.get("utkast_av") == "ANVANDARE":
            return False  # natten: en människa har redan sparat ett eget utkast, det skrivs aldrig över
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


# --- Formulera om och mallar, fält för fält (användaren 2026-10-23) --------------------------------------------------
# Förut formulerades texten i elevärendena som en allmän tjänsteanteckning, utan att AI-stödet visste vilket fält det
# var eller vad ärendet gällde. Nu får det fältets syfte (eht_mallar.SYFTE), formulärets andra värden och ärendet.
# Mallen (rubriker att skriva under) skriver AI-stödet utifrån det som står i ärendet; den vanliga mallen
# (eht_mallar.MALLTEXTER) gäller om AI-stödet inte svarar.
TEXT_SYSTEM = ("Du hjälper elevhälsoteamet på en svensk skola att skriva dokumentationen i ett elevärende. Dokumentet är "
               "internt och omfattas av sekretess, så namn får stå kvar. Hitta aldrig på fakta. Svara bara med JSON "
               "enligt schemat.")
TEXT_VANTA = 90


def _sammanhang(mall, ifyllt, utom):
    rader = []
    for f in M.MALLAR[mall]["falt"]:
        v = (ifyllt or {}).get(f["namn"])
        if f["namn"] == utom or _tom(v):
            continue
        rader.append(f"- {f['etikett']}: {json.dumps(v, ensure_ascii=False)[:800]}")
    return "\n".join(rader)


def _rad_med(ifyllt, info):
    if not info["rad"]:
        return ""
    lista, i = info["rad"]
    rader = (ifyllt or {}).get(lista) or []
    return (rader[i].get("med") or "") if i < len(rader) else ""


async def _fraga(prompt, schema, llm):
    import asyncio
    if llm is None:
        from .agent import ask_llm
        llm = lambda p, s, sc: ask_llm(p, s, sc, tank=False)  # noqa: E731
    try:
        svar = await asyncio.wait_for(llm(prompt, TEXT_SYSTEM, schema), TEXT_VANTA)
    except Exception as e:  # noqa: BLE001 – utan svar gäller personens egen text eller den vanliga mallen
        print(f"eht_ai: inget svar: {type(e).__name__}: {e}", file=sys.stderr)
        return None
    if isinstance(svar, str):
        try:
            svar = json.loads(svar)
        except ValueError:
            return None
    return svar if isinstance(svar, dict) else None


async def formulera_falt(conn, arende_id, uppgift_id, mall, namn, text, ifyllt=None, llm=None):
    """Formulera om det som personen har skrivit i ett textfält. Returnerar den nya texten, eller None (texten är bra,
    eller AI-stödet svarade inte). Inget sparas."""
    info = M.textfalt(mall, namn)
    text = (text or "").strip()
    if not info or len(text) < 3:
        return None
    med = _rad_med(ifyllt, info)
    syfte = info["syfte"].format(med=f" med {med}" if med else "")
    andra = _sammanhang(mall, ifyllt, namn)
    prompt = (f"Formulera om texten i fältet \"{info['etikett']}\" i formuläret \"{M.MALLAR[mall]['titel']}\". "
              f"Fältet är till för {syfte}\n\n"
              "Regler:\n"
              "- Behåll alla fakta: vem som sade eller gjorde vad, namn, datum, tider, platser och vad man kom överens om.\n"
              "- Lägg inte till något som inte står i texten. Ärendet nedan är bara till för att du ska förstå "
              "sammanhanget, till exempel vem ett förnamn syftar på.\n"
              "- Skriv sakligt och neutralt på korrekt svenska, i hela meningar. Gör om stödord och talspråk till "
              "meningar och skriv ut förkortningar.\n"
              "- Beskriv vad personer gjorde och sade, inte vad de är: inga ord som \"förövare\" eller \"mobbare\".\n"
              "- Skilj på vad någon berättar (\"Eleven berättar att …\") och vad personalen själv har sett.\n"
              "- Står texten under rubriker (rader som slutar med kolon eller frågetecken), behåll rubrikerna och deras "
              "ordning, skriv texten under rätt rubrik och ta bort en rubrik som inget står under.\n"
              "- Är det skolans bedömning, behåll bedömningen och skälen och skriv dem som skolans.\n\n"
              f"Texten som personen skrev:\n{text[:4000]}\n\n"
              + (f"Resten av formuläret (bara sammanhang):\n{andra}\n\n" if andra else "")
              + f"Ärendet (bara sammanhang):\n{underlag(conn, arende_id, uppgift_id)[:6000]}")
    schema = {"type": "object", "properties": {"text": {"type": "string", "maxLength": 6000}}, "required": ["text"]}
    svar = await _fraga(prompt, schema, llm)
    ny = str((svar or {}).get("text") or "").strip()
    if not ny or " ".join(ny.split()) == " ".join(text.split()):
        return None
    return ny[:8000]


def _rubrik(r):
    r = " ".join(str(r or "").split()).strip(" -•*#").rstrip(".")[:140]
    if not r:
        return ""
    return r if r.endswith((":", "?")) else r + ":"


async def mall_for_falt(conn, arende_id, uppgift_id, mall, namn, ifyllt=None, llm=None):
    """Rubriker att skriva under, anpassade efter ärendet. Returnerar (text, fran_ai). Utan svar från AI-stödet: den
    vanliga mallen (eht_mallar.MALLTEXTER), eller ("", False) om det inte finns någon."""
    info = M.textfalt(mall, namn)
    if not info or not info["mall_fran_ai"]:
        return "", False
    med = _rad_med(ifyllt, info)
    vanlig = M.MALLTEXTER.get((mall, namn)) or (f"Vad {med} berättar:\n\nVad ni kom överens om:\n" if info["rad"] else "")
    syfte = info["syfte"].format(med=f" med {med}" if med else "")
    andra = _sammanhang(mall, ifyllt, namn)
    # Skolans skäl (motiveringen): rubrikerna står fast, och AI-stödet skriver bara vad skolan bedömer, som en bisats
    # ("att Lina har blivit kränkt av Max"). Fria rubriker blev annars "vad eleven berättar", som hör till ett annat
    # fält, och en slutsats i förväg (prov med den lokala modellen 2026-10-23).
    fragemall = M.FRAGEMALLAR.get((mall, namn))
    prompt = (f"Skriv en mall för fältet \"{info['etikett']}\" i formuläret \"{M.MALLAR[mall]['titel']}\". "
              f"Fältet är till för {syfte}\n\n"
              "Mallen är rubriker som personen skriver under, till exempel efter ett samtal. Anpassa dem efter ärendet: "
              "vilka som är med (namn och roll), vad som har hänt så långt det står i ärendet, och vad som saknas för "
              "att skolan ska kunna göra en bedömning. Till exempel \"Vad Lina berättar om det som hände på bussen:\" "
              "eller \"Har det hänt förut, och i så fall när?\"\n\n"
              f"Andra fält i formuläret tar redan: {', '.join(f['etikett'] for f in M.MALLAR[mall]['falt'] if f['namn'] != (info['rad'] or (namn,))[0])}. "
              "Upprepa inte det de frågar efter.\n"
              "Regler: 3–6 rubriker som håller sig till det fältet är till för. "
              "Bara rubrikerna, aldrig svar eller fakta under dem. Hitta inte på personer eller händelser som inte "
              "står i ärendet.\n\n"
              + (f"Den vanliga mallen:\n{vanlig}\nUtgå från dess rubriker, i samma ordning, och gör dem konkreta för ärendet. "
                 "Lägg till högst två rubriker, och bara sådana som hör till fältets syfte.\n\n" if vanlig else "")
              + (f"Det som redan står i formuläret:\n{andra}\n\n" if andra else "")
              + f"Ärendet:\n{underlag(conn, arende_id, uppgift_id)[:6000]}")
    schema = {"type": "object", "properties": {"rubriker": {"type": "array", "minItems": 2, "maxItems": 6,
                                                            "items": {"type": "string", "maxLength": 140}}},
              "required": ["rubriker"]}
    if fragemall:
        prompt = (f"Fältet \"{info['etikett']}\" i formuläret \"{M.MALLAR[mall]['titel']}\" är till för {syfte}\n\n"
                  "Vad är det skolan ska ta ställning till i det här ärendet? Svara med en kort bisats som börjar med "
                  "\"att\", högst tolv ord, till exempel \"att Lina har blivit kränkt av Max på bussen\". Bara frågan, "
                  "inget svar och ingen slutsats. Hitta inte på något som inte står i ärendet.\n\n"
                  f"Ärendet:\n{underlag(conn, arende_id, uppgift_id)[:6000]}")
        schema = {"type": "object", "properties": {"fraga": {"type": "string", "maxLength": 120}}, "required": ["fraga"]}
        svar = await _fraga(prompt, schema, llm)
        fraga = " ".join(str((svar or {}).get("fraga") or "").split()).rstrip(".:?")
        if not fraga.lower().startswith("att ") or len(fraga.split()) > 14:
            return vanlig, False
        return fragemall.format(fraga=fraga), True
    svar = await _fraga(prompt, schema, llm)
    rubriker = [x for x in (_rubrik(r) for r in ((svar or {}).get("rubriker") or [])[:6]) if x]
    if len(rubriker) >= 2:
        return "\n\n".join(rubriker) + "\n", True
    return vanlig, False
