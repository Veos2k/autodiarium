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
from .eht_anonym import utan_kon_ai

VANTA = 240  # sekunder: ett formulär med samtal och frågor är en lång text för den lokala modellen

# Kön pekar ut en elev i en liten klass (beslut av användaren 2026-12-22). I det som huvudmannen läser byter koden dessutom
# orden (eht_anonym.utan_kon). Be inte om datum i stället för "i går": modellen räknade då fel på år och dag.
HEN = ("Visa aldrig om någon är pojke eller flicka, man eller kvinna, inte heller när underlaget gör det. Rätt: \"Eleven säger "
       "att hen har ont i magen\", \"Sam berättar att hens mössa försvann\". Fel: \"att han har\", \"att hon har\", \"att den "
       "har\", \"hennes mössa\", \"sonen\", \"mamman\". Är flera elever med skriver du deras namn, så att det syns vem som "
       "gjorde vad. ")

SYSTEM = ("Du hjälper elevhälsoteamet på en svensk skola att dokumentera ett elevärende enligt skollagen 6 kap. "
          "(kränkande behandling) eller 7 kap. 19 a § (frånvaro). Du fyller i ett formulär "
          "utifrån det som står i ärendet. Hitta aldrig på fakta: det som inte står i underlaget lämnar du tomt, "
          "utom fältet 'fragor' där du skriver förslag på frågor. Skriv sakligt, kort och på korrekt svenska. "
          + "Det personalen gjorde direkt vid händelsen räknas som gjort arbete: att säga till eleverna, fråga vad som "
          "hände och prata med dem på plats är ett samtal, en första utredning och en åtgärd. De flesta händelser löses "
          "så, direkt. Skriv det som gjort, inte som något som ska göras. "
          + "Innan du svarar: kontrollera varje uppgift om vem som sa, gjorde, kände eller tyckte något mot underlaget, "
          "så att det är rätt person och rätt sak. Blanda aldrig ihop personerna. " + HEN +
          "Svara bara med JSON enligt schemat.")


def system_prompt():
    """Systemprompt med uppdragsreglerna i content/uppdrag/elevarende.md (P1.5)."""
    from .katalog import ladda_uppdrag
    handbok = ladda_uppdrag().get("elevarende", "").strip()
    return f"{SYSTEM}\n\n{handbok}" if handbok else SYSTEM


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
    from .eht import inblandade_lista
    delt = conn.execute("SELECT d.id, d.roll, d.namn, d.enhet, p.klass FROM arende_deltagare d "
                        "LEFT JOIN person p ON p.id = d.person_id WHERE d.arende_id = ? ORDER BY d.id", (arende_id,)).fetchall()
    # Alla inblandade i händelsen med sin del (användaren 2026-11-02): vem som blev utsatt och vem som utsatte någon.
    inbl = inblandade_lista(conn, arende_id, a["typ"])
    sedda = {i for d in inbl for i in d["ids"]}
    if delt or inbl:
        rader.append("Deltagare (id: roll, namn, klass, del i det som hände):")
        rader += [f"- {d['id']}: {d['roll']}, {d['namn']}, {d['klass'] or ''}, {d['del_text'].lower()}" for d in inbl]
        rader += [f"- {d['id']}: {d['roll']}, {d['namn']}, {d['klass'] or d['enhet'] or ''}" for d in delt if d["id"] not in sedda]
        rader.append("")
    for h in conn.execute("SELECT h.id, h.beskrivning, h.riktning, COALESCE(h.inkom_at, h.upprattad_at) AS datum, "
                          "(SELECT GROUP_CONCAT(f.extraherad_text, ' ') FROM fil f WHERE f.handling_id = h.id AND f.roll = 'ORIGINAL') AS text "
                          "FROM handling h WHERE (h.arende_id = ? OR h.id IN (SELECT handling_id FROM handling_lank WHERE arende_id = ?)) "
                          "AND h.makulerad_at IS NULL ORDER BY datum", (arende_id, arende_id)):
        rader += [f"## Handling {h['id']} ({h['riktning']}, {str(h['datum'])[:10]}): {h['beskrivning']}",
                  (h["text"] or "")[:4000], ""]
    for u in conn.execute("SELECT mall, data FROM arende_uppgift WHERE arende_id = ? AND id != ? AND data IS NOT NULL",
                          (arende_id, uppgift_id)):
        d = json.loads(u["data"]).get("varden")
        if d:
            rader += [f"## Ifyllt formulär {u['mall']}", json.dumps(d, ensure_ascii=False)[:3000], ""]
    return "\n".join(rader)[:20000]


def stada(mall, svar, deltagar_id, forskola=False):
    """Håll förslaget inom formuläret: okända fält bort, val utanför listan bort, deltagare bara ärendets."""
    m = M.mall_for_arende(mall, forskola=forskola) if forskola else M.MALLAR[mall]
    ut = M.tomma_varden(mall)
    if not isinstance(svar, dict):
        return ut
    for f in m["falt"]:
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
                    # Ett delfält som bara människan fyller i tas inte från modellen, som i _schema (säkerhetsgranskningen pass 03).
                    x = "" if u.get("ai") is False else str(r.get(u["namn"]) or "").strip()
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


def _atgarder_utan_elever(conn, aid, rader):
    """Den som gör en åtgärd är någon i personalen, aldrig en elev (demon 2026-10-25: AI-stödet skrev eleven som "vem").
    Koden tar bort ett namn som är en elevs i ärendet."""
    elever = set()
    for (namn,) in conn.execute("SELECT namn FROM arende_deltagare WHERE arende_id = ? AND roll = 'ELEV'", (aid,)):
        elever |= {x.lower() for x in [namn or ""] + (namn or "").split() if len(x) >= 2}
    for r in rader:
        vem = str(r.get("vem") or "")
        if vem and (vem.lower() in elever or any(w.lower().strip(",.") in elever for w in vem.split())):
            r["vem"] = ""
    return rader


def grund_nyckel(prompt, idag):
    """Fingeravtrycket för underlaget: samma underlag ger samma förslag, så AI-stödet fyller inte i igen (användaren
    2026-10-26: "OM AI-stödet redan har analyserat och fyllt i så ska den inte gå igenom det igen ... eftersom inget
    har ändrats"). Dagens datum räknas inte."""
    import hashlib
    return hashlib.sha256(prompt.replace(idag, "").encode("utf-8")).hexdigest()[:32]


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


FLER_FRAGOR_RAD = ("Det finns redan frågor i formuläret (ovan). Föreslå bara nya frågor som inte redan står där och "
                   "som hjälper utredningen vidare; upprepa inte de gamla.")

# Utredningen fylls i direkt, innan någon har ställt frågor (användaren 2026-10-24): underlaget är anmälan och de
# tidigare stegen.
GRUND_RAD = (
    "Fyll i det som anmälan och de tidigare stegen i ärendet säger, så att den som utreder har det framför sig. Skriv "
    "bara det som står där; hitta aldrig på något. Om fälten:\n"
    "- samtal: ett samtal för varje gång underlaget visar att personal pratade med, sa till eller frågade elever i "
    "anslutning till händelsen (med vem, händelsens datum, Hur: Samtal, och vad som sades enligt underlaget). Bara "
    "samtal som har ägt rum, aldrig planerade. Tom lista om underlaget inte visar något samtal.\n"
    "- vad: vad som har hänt enligt det som är känt hittills, i den ordning det hände, och vem som har berättat vad.\n"
    "- bedomning: välj det svar i listan som underlaget stöder. Räcker underlaget inte, välj \"Det går inte att "
    "avgöra\". Det gäller också när eleverna säger olika saker om vad som hände, när det inte framgår om någon kände "
    "sig kränkt, eller när underlaget bara är en kort anmälan. Trakasserier (diskrimineringslagen) bara om det finns "
    "ett samband med en diskrimineringsgrund.\n"
    "- motivering: varför, med rubrikerna \"Det som talar för:\", \"Det som talar emot:\" och \"Skolans "
    "slutsats:\", och bara med det som står i underlaget. Frågade eller pratade personalen med eleverna vid "
    "händelsen är det en utredning som redan är gjord: skriv aldrig att utredningen inte har börjat. Löstes händelsen "
    "på plats och visar underlaget inget mer (ingen säger att det fortsätter, anmälaren skriver att det har "
    "upphört, eller det går inte att veta vem som kände sig kränkt), skriv i Skolans slutsats att ingen ytterligare utredning behövs, och varför.\n")

# Åtgärderna (användaren 2026-10-26): "en åtgärd utfördes direkt vid händelsen och det var tillsägelse och samtalet
# med eleverna i direkt anslutning till händelsen och de borde stå som åtgärd. Ingen ytterligare åtgärd behöver
# genomföras." Det som redan är gjort står med Läge "Redan gjord" och blir en uppgift som redan är klar (eht.verkan).
ATGARD_RAD = (
    "Om fälten: 'atgarder' är skolans åtgärder, var och en med 'vem' (namnet på den i personalen som gör eller "
    "gjorde den, aldrig en elev; tomt om det inte står), 'gjord' och 'senast' (ett datum).\n"
    "- Det personalen redan gjorde vid händelsen, till exempel en tillsägelse och samtal med eleverna direkt, är en "
    "åtgärd som redan är gjord: atgard \"Egen åtgärd\", 'egen' kort vad som gjordes, 'gjord' \"Redan gjord\" och "
    "'senast' händelsens datum.\n"
    "- Nya åtgärder ('gjord' \"Ska göras\", 'senast' när den ska vara klar) bara om underlaget visar att det behövs, "
    "till exempel om det fortsätter, är allvarligt eller upprepat.\n"
    "- Behövs inget mer, skriv i 'inga' \"Ingen ytterligare åtgärd behövs\" och varför, kort. Annars lämna 'inga' tomt.\n")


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
        # Rektorn anmäler en kränkning till huvudmannen med ett klick (eht.anmal_krankning), som tar det den behöver ur de
        # andra stegen: formuläret används inte, så ett förslag i det vore två anrop i onödan.
        if mall == "ANMAL_HUVUDMAN" and conn.execute("SELECT typ FROM arende WHERE id = ?",
                                                     (u["arende_id"],)).fetchone()[0] == "KRANKNING":
            return False
        from .skolregister import ar_forskola_arende
        forskola = ar_forskola_arende(conn, u["arende_id"])
        mall_def = M.mall_for_arende(mall, forskola=forskola)
        ai_namn = [f["namn"] for f in (M.svar_falt(mall) if steg == "svar" else M.fragor_falt(mall) if steg == "fragor" else M.grund_falt(mall))]
        ai = [f for f in mall_def["falt"] if f["namn"] in ai_namn]
        if not ai:
            return False  # här skriver människan själv: AI-stödet har inget underlag att fylla i från
        if steg == "svar" and not M.har_svar(ifyllt or {}):
            return False  # steg 2 bygger bara på svaren och samtalen: utan dem finns inget underlag
        text = underlag(conn, u["arende_id"], uppgift_id)
        from .eht import inblandade_lista
        deltagar_id = {str(r[0]) for r in conn.execute("SELECT id FROM arende_deltagare WHERE arende_id = ?", (u["arende_id"],))}
        deltagar_id |= {str(i) for d in inblandade_lista(conn, u["arende_id"]) for i in d["ids"]}
        falt = "\n".join(f"- {f['namn']}: {f['etikett']}" + (" (val ur listan)" if f["typ"] in ("val", "flerval") else "")
                         + (" (deltagarnas id)" if f["typ"] == "deltagare" else "") for f in ai)
        idag = datetime.now(ZoneInfo("Europe/Stockholm")).strftime("%Y-%m-%d")
        data = json.loads(u["data"]) if u["data"] else {}
        mal = {f["namn"] for f in ai}
        # I bakgrunden (ifyllt None): det AI-stödet skrev förut i andra fält står kvar, till exempel frågorna.
        gammalt = {k: v for k, v in (data.get("utkast") or {}).items() if k not in mal} if ifyllt is None else {}
        bas = {**M.tomma_varden(mall), **gammalt, **{k: v for k, v in (ifyllt or {}).items() if not _tom(v)}}
        fragor_forut = [r for r in bas.get("fragor") or [] if isinstance(r, dict) and str(r.get("fraga") or "").strip()]
        redan = {f["etikett"]: bas[f["namn"]] for f in mall_def["falt"] if not _tom(bas.get(f["namn"]))}
        prompt = (f"Formulär: {mall_def['titel']}. I dag är {idag}. Datum skrivs ÅÅÅÅ-MM-DD.\n"
                  f"Fälten du fyller i:\n{falt}\n\n"
                  + (FRAGOR_RAD + "\n" if any(f["namn"] == "fragor" for f in ai) else "")
                  + (FLER_FRAGOR_RAD + "\n" if steg == "fragor" and fragor_forut else "")
                  + (SVAR_RAD + "\n" if steg == "svar" else "")
                  + (GRUND_RAD + "\n" if steg is None and M.SVAR_FALT.get(mall) else "")
                  + (ATGARD_RAD + "\n" if mall in ("ATGARDER", "ATGARDER_SKADA") else "")
                  + (f"Det här har en människa redan skrivit i formuläret. Det står kvar. Använd det som underlag och "
                     f"upprepa det inte:\n{json.dumps(redan, ensure_ascii=False)[:12000 if steg == 'svar' else 4000]}\n\n"
                     if redan else "")
                  + f"Underlaget (ärendet):\n{text}")
        nyckel = grund_nyckel(prompt, idag)
        if ifyllt is None and steg is None and data.get("utkast_av") == "AI" and data.get("grund") == nyckel:
            return False  # i bakgrunden: inget nytt i ärendet sedan förslaget, så det står kvar
        if llm is None:
            from .agent import ask_llm
            llm = lambda p, s, sc: ask_llm(p, s, sc, tank=False)  # noqa: E731
        try:
            svar = await asyncio.wait_for(llm(prompt, system_prompt(), _schema(mall, ai)), VANTA)
        except Exception as e:  # noqa: BLE001 – AI-stödet är ett stöd: utan svar fyller människan i
            print(f"eht_ai: inget förslag för uppgift {uppgift_id}: {type(e).__name__}: {e}", file=sys.stderr)
            return False
        if isinstance(svar, str):
            try:
                svar = json.loads(svar)
            except ValueError:
                return False
        forslag = utan_kon_ai(stada(mall, svar, deltagar_id, forskola=forskola), text)
        if isinstance(forslag.get("atgarder"), list):
            forslag["atgarder"] = _atgarder_utan_elever(conn, u["arende_id"], forslag["atgarder"])
        if steg != "fragor" and forslag.get("motivering"):
            forslag["motivering"] = rubriker_pa_egen_rad(forslag["motivering"])
        if isinstance(forslag.get("fragor"), list):
            forslag["fragor"] = sla_ihop_fragor(forslag["fragor"])[:8]
        # Bara AI-fälten, och bara där inget står: det som människan har skrivit står kvar.
        utkast = dict(bas)
        skrivet = {}
        if steg == "fragor" and fragor_forut:
            # Fler frågor: de som finns står kvar, de nya läggs till efter (användaren 2026-10-24).
            sedda = {" ".join(str(r.get("fraga") or "").lower().split()) for r in fragor_forut}
            nya = [r for r in forslag.get("fragor") or [] if " ".join(str(r.get("fraga") or "").lower().split()) not in sedda]
            utkast["fragor"] = (fragor_forut + nya)[:8]
            ai = []
        for f in ai:
            if _tom(utkast.get(f["namn"])):
                utkast[f["namn"]] = forslag[f["namn"]]
                if f["typ"] == "text" and forslag[f["namn"]]:
                    skrivet[f["namn"]] = forslag[f["namn"]]
        # Kontrollen: texten som AI-stödet skrev jämförs med underlaget (ärendet och det människan har skrivit).
        kontroll = None
        if skrivet:
            ratt, andringar = await kontrollera(
                (f"Det här har en människa skrivit i formuläret:\n{json.dumps(redan, ensure_ascii=False)}\n\n" if redan else "")
                + f"Ärendet:\n{text}", skrivet, llm)
            if ratt is None:
                kontroll = {"gjord": False}
            else:
                utkast.update(utan_kon_ai(ratt, text))
                if utkast.get("motivering") and "motivering" in ratt:
                    utkast["motivering"] = rubriker_pa_egen_rad(utkast["motivering"])
                kontroll = {"gjord": True, "andringar": andringar}
        # Svaret tar en stund (upp till VANTA s). Under tiden kan en människa ha sparat ett utkast eller skickat formuläret
        # (fel 2026-11-02, ärende 2026-0022: ett förslag som blev klart efter att Åtgärder var skickat skrev över det
        # inskickade). Läs uppgiften igen i samma transaktion som skrivningen, och skriv bara utkastets fält.
        with conn:
            if not conn.in_transaction:
                conn.execute("BEGIN IMMEDIATE")
            nu_rad = conn.execute("SELECT klar_at, data FROM arende_uppgift WHERE id = ?", (uppgift_id,)).fetchone()
            if not nu_rad or nu_rad["klar_at"]:
                return False  # uppgiften är gjord: det inskickade gäller
            nu_data = json.loads(nu_rad["data"]) if nu_rad["data"] else {}
            if nu_data.get("varden"):
                return False
            if nu_data.get("utkast_av") == "ANVANDARE" and (nu_data.get("utkast"), nu_data.get("utkast_at")) != (
                    data.get("utkast"), data.get("utkast_at")):
                return False  # en människa sparade ett utkast medan AI-stödet skrev: hennes text gäller
            if ifyllt is None and nu_data.get("utkast_av") == "ANVANDARE":
                return False  # i bakgrunden: en människas utkast skrivs aldrig över
            nu_data.update({"utkast": utkast, "utkast_av": "AI",
                            "utkast_at": datetime.now(ZoneInfo("Europe/Stockholm")).isoformat(timespec="seconds")})
            if steg is None:
                nu_data["grund"] = nyckel
            else:
                nu_data.pop("grund", None)
            if kontroll is not None:
                nu_data["kontroll"] = kontroll
            elif steg != "fragor":  # frågorna är inte text som kontrolleras: kontrollen av resten står kvar
                nu_data.pop("kontroll", None)
            conn.execute("UPDATE arende_uppgift SET data = ? WHERE id = ?", (json.dumps(nu_data, ensure_ascii=False), uppgift_id))
            logg(conn, "AI", "UPDATE", "arende_uppgift", uppgift_id, efter=json.dumps({"utkast": "i ärendet"}),
                 kanal="eht_ai")
        return True
    finally:
        if egen:
            conn.close()


# --- Kontrollen (användaren 2026-10-24: "Att AI:n blandade ihop en sådan sak är allvarligt och behöver förebyggas.
# Instruera AI:n att alltid dubbelkolla sådan viktig information") ---------------------------------------------------
# Ett andra anrop läser texten som AI-stödet skrev, påstående för påstående, och letar upp var i underlaget det står.
# Påståendena med citat kommer först i svaret, så att modellen jämför innan den skriver den rättade texten.
KONTROLL_SYSTEM = ("Du granskar en text som ett AI-stöd har skrivit i ett elevärende på en svensk skola. Du jämför "
                   "texten med underlaget och rättar fel. Du är noggrann: fel person är ett allvarligt fel. Texten ska "
                   "inte visa kön: \"hen\" och \"eleven\" är rätt också när underlaget skriver han, hon, son eller "
                   "dotter. Svara bara "
                   "med JSON enligt schemat.")


def _kontroll_schema(falt):
    return {"type": "object", "properties": {
        "pastaenden": {"type": "array", "maxItems": 30, "items": {"type": "object", "properties": {
            "pastaende": {"type": "string"}, "citat": {"type": "string"}, "stammer": {"type": "boolean"}},
            "required": ["pastaende", "citat", "stammer"]}},
        "andringar": {"type": "array", "maxItems": 15, "items": {"type": "string"}},
        **{f: {"type": "string"} for f in falt}}, "required": ["pastaenden", "andringar", *falt]}


async def kontrollera(kalla, texter, llm=None):
    """Kontrollera texterna ({fält: text}) mot underlaget (kalla). Returnerar (rättade texter, ändringar) eller
    (None, None) om AI-stödet inte svarade. Ett tomt fält i svaret betyder att texten står kvar."""
    import asyncio
    texter = {k: v for k, v in texter.items() if str(v or "").strip()}
    if not texter:
        return {}, []
    prompt = ("Kontrollera texten nedan mot underlaget.\n"
              "1. Gå igenom texten mening för mening. Skriv i 'pastaenden' varje uppgift om vem som sa, gjorde, kände, "
              "tyckte eller såg något, och när och var. I 'citat' skriver du ordagrant det ställe i underlaget som "
              "uppgiften bygger på (tomt om det inte finns). 'stammer' är true bara om citatet säger samma sak om samma "
              "person.\n"
              "2. Rätta varje uppgift som inte stämmer: rätt person, rätt ordning, och ta bort det som inte står i "
              "underlaget. Ta också bort beskrivningar och värderingar av personer som inte står i underlaget, till "
              "exempel \"oberoende\", \"erkänner\", \"hävdar\" eller \"provocerade\": skriv \"berättar\" eller "
              "\"säger\" och vad personen gjorde. Ändra inget annat, behåll rubrikerna och radbrytningarna.\n"
              "3. Skriv i 'andringar' kort varje fakta du rättade, till exempel \"Det var Hanna, inte Gustav, som sa att "
              "hon skojade\". Bara fakta: rätta inte språket och skriv inte om språk där. Tom lista om alla fakta "
              "stämmer.\n"
              "4. Skriv den rättade texten i varje fält (samma text om allt stämmer).\n\n"
              f"Texten:\n{json.dumps(texter, ensure_ascii=False, indent=1)[:8000]}\n\n"
              f"Underlaget:\n{kalla[:14000]}")
    if llm is None:
        from .agent import ask_llm
        llm = lambda p, s, sc: ask_llm(p, s, sc, tank=False)  # noqa: E731
    try:
        svar = await asyncio.wait_for(llm(prompt, KONTROLL_SYSTEM, _kontroll_schema(list(texter))), VANTA)
        if isinstance(svar, str):
            svar = json.loads(svar)
    except Exception as e:  # noqa: BLE001 – utan kontroll står utkastet kvar, och sidan säger att den inte gjordes
        print(f"eht_ai: ingen kontroll: {type(e).__name__}: {e}", file=sys.stderr)
        return None, None
    if not isinstance(svar, dict):
        return None, None
    ratt = {k: (str(svar.get(k) or "").strip() or v) for k, v in texter.items()}
    andringar = [" ".join(str(x).split())[:300] for x in (svar.get("andringar") or []) if str(x).strip()][:15]
    andringar = utan_kon_ai(andringar, kalla)
    if not andringar:
        ratt = texter  # inget att rätta: texten står som den var (modellen skriver ibland om den ändå)
    return ratt, andringar


# --- Anmälan med AI först (användaren 2026-10-24) --------------------------------------------------------------------
# Anmälaren skriver bara vad som har hänt. AI-stödet sorterar: (1) vilken sort det är (eht.ANMAL_GRUPPER, som ger
# ärendets typ och mallar) och en saklig sammanfattning; (2) det första formuläret för ärendets typ fylls i enligt
# mallen (eht_mallar.AI_FALT), bara med det som står i anmälan; (3) kontrollen jämför texten med anmälarens ord.
# Anmälarens egna ord står kvar ordagrant (anmalan_data.original och handlingen).
SORT_SYSTEM = ("Du tar emot anmälningar till elevhälsan på en svensk skola och sorterar dem, så att elevhälsoteamet "
               "snabbt ser vad det gäller. Hitta aldrig på fakta: det som inte står i anmälan lämnar du tomt. Kontrollera "
               "att varje uppgift om vem som gjorde eller sa något gäller rätt person. " + HEN +
               "Svara bara med JSON enligt schemat.")


def _forsta_mall(typ):
    from .service import UPPGIFTSMALLAR
    m = UPPGIFTSMALLAR.get(typ) or ()
    return m[0][2] if m else None


def _anmal_deltagare(conn, aid):
    from .service import handelse_arenden
    ids = [h["id"] for h in handelse_arenden(conn, aid)]
    q = ",".join("?" * len(ids))
    return [f"- {d['roll']}: {d['namn']}{', ' + d['klass'] if d['klass'] else ''}" for d in conn.execute(
        f"SELECT DISTINCT d.roll, d.namn, COALESCE(p.klass, d.enhet) AS klass FROM arende_deltagare d "
        f"LEFT JOIN person p ON p.id = d.person_id WHERE d.arende_id IN ({q}) ORDER BY d.roll, d.namn", ids)]


def _anmal_svar(anm):
    """Anmälarens svar på AI-stödets och elevhälsans frågor (eht_komplettera.svara), som text."""
    delar = []
    for s in anm.get("svar") or []:
        for i, f in enumerate(s.get("fragor") or []):
            sv = (s.get("svar") or [])[i] if i < len(s.get("svar") or []) else ""
            delar.append(f"Fråga: {f}\nSvar: {sv or '(inget svar)'}")
        if s.get("ovrigt"):
            delar.append(f"Något mer: {s['ovrigt']}")
    return "\n".join(delar)


def _anmal_kalla(conn, aid, anm, idag):
    """Det AI-stödet läser: när och från vem, personerna i registret som är med, anmälarens egna ord, och anmälarens
    svar på frågor (2026-11-02)."""
    delt = _anmal_deltagare(conn, aid)
    svar = _anmal_svar(anm)
    return (f"Anmälan kom in {str(anm.get('at') or '')[:16]} från {anm.get('avsandare') or ('en ' + str(anm.get('roll') or 'okänd').lower())}. "
            f"I dag är {idag}.\n"
            + ("Personer i skolans register som nämns i anmälan:\n" + "\n".join(delt) + "\n" if delt else "")
            + f"\nAnmälarens egna ord:\n{anm['original'][:8000]}"
            + (f"\n\nAnmälaren har svarat på frågor efteråt:\n{svar[:4000]}" if svar else ""))


# Frågor till anmälaren (användaren 2026-10-26: "om den tycker det saknas information, skickar en länk till lärarens
# e-post"). Bara när anmälaren är personal och skrev sin e-post (eht_komplettera).
KOMPL_RAD = ("Skriv i 'saknas' högst tre korta frågor till anmälaren om det som saknas och som skolan behöver för att "
             "förstå vad som hände: vem det gäller, när och var, vad som hände, och vad som sades och gjordes på plats "
             "(om det har upphört svarar anmälaren alltid i anmälan). Fråga bara om det som verkligen saknas, särskilt när händelsen "
             "verkar allvarlig eller upprepad. Fråga inte om det som anmälaren redan har svarat på. Skriv inga namn i frågorna (skriv \"eleven\" eller \"eleverna\"). Tom "
             "lista om anmälan räcker.\n")


async def sortera_anmalan(arende_id, llm=None, conn=None, igen=False, fraga=False):
    """Sortera en anmälan som kom in via /anmal. True om sorteringen sparades. Gör inget om anmälan redan är sorterad
    (utom med igen=True) eller om ärendet inte kom in som en sådan anmälan. fraga: anmälaren har svarat på en fråga
    om en enstaka kränkning; saknas det fortfarande något frågar AI-stödet igen (högst eht_vanlig.FRAGA_RUNDOR gånger)."""
    import asyncio
    from . import eht
    from .db import connect, db_sokvag
    egen = conn is None
    conn = conn or connect(db_sokvag())
    try:
        a = conn.execute("SELECT * FROM arende WHERE id = ?", (arende_id,)).fetchone()
        anm = json.loads(a["anmalan_data"] or "{}") if a else {}
        if not anm.get("original") or (anm.get("sorterad") and not igen):
            return False
        if llm is None:
            from .agent import ask_llm
            llm = lambda p, s, sc: ask_llm(p, s, sc, tank=False)  # noqa: E731
        idag = datetime.now(ZoneInfo("Europe/Stockholm")).strftime("%Y-%m-%d")
        kalla = _anmal_kalla(conn, arende_id, anm, idag)
        sorter = "\n".join(f"{grupp}:\n" + "\n".join(f"- {k}: {t}" for k, t, _, _ in rader) for grupp, rader in eht.ANMAL_GRUPPER)
        # 1. Sorten och en sammanfattning.
        schema1 = {"type": "object", "properties": {
            "sort": {"type": "string", "enum": list(eht.ANMAL_TYPER)},
            "sort_text": {"type": "string", "maxLength": 120},
            "sammanfattning": {"type": "string", "maxLength": 1500},
            "personer": {"type": "array", "maxItems": 12, "items": {"type": "object", "properties": {
                "namn": {"type": "string", "maxLength": 80},
                "roll": {"type": "string", "enum": ["ELEV", "PERSONAL", "VARDNADSHAVARE", "ANNAN"]},
                "klass": {"type": "string", "maxLength": 20},
                "del": {"type": "string", "enum": ["UTSATT", "UTOVARE", "ANNAN"]}}, "required": ["namn", "roll", "klass", "del"]}},
            "saknas": {"type": "array", "maxItems": 3, "items": {"type": "string", "maxLength": 200}}},
            "required": ["personer", "sort", "sort_text", "sammanfattning"] + (["saknas"] if anm.get("epost") else [])}
        # Personerna som anmälaren valde ur registret, utan del (användaren 2026-11-02: anmälaren väljer inte delen).
        okanda = eht.anmal_delar_okanda(conn, arende_id)
        if okanda:
            schema1["properties"]["delar"] = {"type": "array", "maxItems": len(okanda), "items": {"type": "object", "properties": {
                "id": {"type": "integer", "enum": [d["id"] for d in okanda]},
                "del": {"type": "string", "enum": ["UTSATT", "UTOVARE", "ANNAN", "OKANT"]}}, "required": ["id", "del"]}}
            schema1["required"].append("delar")
        delar_rad = ("De här personerna i skolans register är med i anmälan:\n" + "\n".join(
            f"- id {d['id']}: {d['namn']} ({'elev' if d['roll'] == 'ELEV' else 'personal'}{', ' + d['klass'] if d['klass'] else ''})"
            for d in okanda) + "\nSkriv i 'delar' varje persons del i det som hände, med id ur listan: UTSATT för den som "
            "blev utsatt eller som oron gäller, UTOVARE för den som utsatte någon, ANNAN för den som såg det eller var med, "
            "och OKANT om anmälan inte säger det. Bråkade eller slogs eleverna med varandra, eller blev flera illa "
            "behandlade, är var och en UTSATT: var och en kan uppleva sig kränkt och har rätt till en egen utredning. "
            "Personal är aldrig UTSATT.\n") if okanda else ""
        p1 = ("Vilken sort är anmälan? Välj en nyckel ur listan. Gäller den flera saker, välj den allvarligaste (fara för "
              "liv och hälsa, våld, sexuella övergrepp och kränkningar först). Passar ingen, välj OVRIGT och skriv i "
              "'sort_text' kort med egna ord vad den gäller; annars lämna 'sort_text' tomt.\n"
              "Skriv i 'sammanfattning' en saklig sammanfattning på 1–3 meningar: vem det gäller, vad som har hänt, när "
              "och var, bara det som står i anmälan. Skriv \"Anmälaren berättar att …\".\n"
              "Skriv i 'personer' varje person som anmälan nämner med namn (inte anmälaren): namnet precis som det står, "
              "också bara ett förnamn eller ett förnamn och en bokstav (till exempel \"Anton B\"); rollen (ELEV, "
              "PERSONAL för lärare och annan personal, VARDNADSHAVARE, annars ANNAN); och klassen om den står, till "
              "exempel \"8B\", annars tomt; och personens del i det som hände ('del'): UTSATT för den som blev utsatt eller som "
              "oron gäller, UTOVARE för den som utsatte någon, annars ANNAN (till exempel den som såg det). "
              "Ta inte med någon som inte nämns med namn.\n"
              + delar_rad + (KOMPL_RAD if anm.get("epost") else "") + "\n"
              f"Sorterna:\n{sorter}\n\n{kalla}")
        try:
            s1 = await asyncio.wait_for(llm(p1, SORT_SYSTEM, schema1), VANTA)
            if isinstance(s1, str):
                s1 = json.loads(s1)
        except Exception as e:  # noqa: BLE001 – utan sortering står anmälan som en anmälan till elevhälsan
            print(f"eht_ai: anmälan {arende_id} sorterades inte: {type(e).__name__}: {e}", file=sys.stderr)
            return False
        nyckel = (s1 or {}).get("sort") if isinstance(s1, dict) else None
        if nyckel not in eht.ANMAL_TYPER:
            return False
        falt = {"sammanfattning": str(s1.get("sammanfattning") or "").strip()[:1500],
                "sort_text": " ".join(str(s1.get("sort_text") or "").split())[:120]}
        # Personerna som nämns kopplas till registret (användaren 2026-10-24). Koden matchar, inte AI-stödet: namnet
        # måste stå i anmälan och passa precis en person. Okopplade namn (inte i registret) sparas som förslag under
        # Deltagare (beslut av användaren 2026-12-16). Formuläret nedan får sedan veta vilka som är med.
        kalla_text = anm["original"] + "\n" + str(anm.get("avsandare") or "") + "\n" + _anmal_svar(anm)
        ai_personlista = s1.get("personer") if isinstance(s1.get("personer"), list) else []
        kopplade = eht.anmal_koppla_personer(conn, arende_id, ai_personlista, kalla_text)
        if kopplade:
            falt["ai_personer"] = kopplade + list(anm.get("ai_personer") or [])
        okopp = eht.okopplade_personer(conn, arende_id, ai_personlista, kalla_text)
        # Inkommet mejl: ta även med avsändaren som förslag om hen inte matchade i registret.
        if anm.get("kalla") and anm.get("anmalare"):
            avsandare_extra = eht.okopplade_personer(
                conn, arende_id,
                [{"namn": anm["anmalare"], "roll": "VARDNADSHAVARE", "klass": "", "del": "ANNAN"}],
                kalla_text,
            )
            sedda_okopp = {x["namn"].lower() for x in okopp}
            okopp += [x for x in avsandare_extra if x["namn"].lower() not in sedda_okopp]
        if okopp:
            falt["ai_okopplade"] = okopp
        # Delen för personerna som anmälaren valde; varje utsatt elev får ett eget ärende (eht.anmal_delar).
        if (eht.anmal_delar(conn, arende_id, s1.get("delar")) if okanda else 0) or kopplade:
            kalla = _anmal_kalla(conn, arende_id, anm, idag)
        # 2. Det första formuläret för ärendets typ, enligt mallen.
        mall = _forsta_mall(eht.ANMAL_ARENDETYP[nyckel])
        ai = [f for f in M.ai_falt(mall) if f["typ"] not in ("deltagare", "rader")] if mall else []
        if ai:
            lista = "\n".join(f"- {f['namn']}: {f['etikett']}" + (" (val ur listan)" if f["typ"] in ("val", "flerval") else "")
                              for f in ai)
            p2 = (f"Anmälan gäller: {eht.ANMAL_TYPER[nyckel]}. Fyll i formuläret \"{M.MALLAR[mall]['titel']}\" utifrån "
                  f"anmälan. Datum skrivs ÅÅÅÅ-MM-DD; står det \"i går\" eller en veckodag, räkna ut datumet från dagen "
                  f"anmälan kom in. Det som inte står i anmälan lämnar du tomt. Fälten:\n{lista}\n\n{kalla}")
            try:
                s2 = await asyncio.wait_for(llm(p2, SORT_SYSTEM, _schema(mall, ai)), VANTA)
                if isinstance(s2, str):
                    s2 = json.loads(s2)
            except Exception as e:  # noqa: BLE001 – sorten räcker; formuläret fylls i av AI-stödet senare eller av en människa
                print(f"eht_ai: formuläret för anmälan {arende_id} fylldes inte i: {type(e).__name__}: {e}", file=sys.stderr)
                s2 = {}
            ifyllt = stada(mall, s2, set())
            for f in ai:
                if not _tom(ifyllt.get(f["namn"])):
                    falt[f["namn"]] = ifyllt[f["namn"]]
        # 3. Kontrollen mot anmälarens ord.
        texter = {k: x for k, x in falt.items() if isinstance(x, str) and len(x) > 20}
        ratt, andringar = await kontrollera(kalla, texter, llm)
        if ratt:
            falt.update(ratt)
        falt.update(utan_kon_ai({k: falt[k] for k in texter}, kalla))
        kontroll = {"gjord": False} if ratt is None else {"gjord": True, "andringar": andringar}
        eht.anmal_sortering_spara(conn, arende_id, nyckel, falt, kontroll)
        # Saknas något viktigt får anmälaren (personal) frågorna med en säker länk, en gång per anmälan.
        saknas = [str(x) for x in (s1.get("saknas") or []) if isinstance(x, str) and x.strip()] if anm.get("epost") else []
        if saknas and (not igen or fraga):
            from . import eht_komplettera, eht_vanlig
            # Bara frågor räknas: länken för anmälarens uppföljning (kvittot) hindrar inte en fråga (fel 2026-11-01).
            fragor = [k for k in eht_komplettera.lista(conn, arende_id) if k["sort"] == "KOMPLETTERING"]
            if not fragor or fraga and eht_vanlig.ar_vanlig(conn, arende_id) and \
                    sum(k["skapad_av"] == "AI" for k in fragor) < eht_vanlig.FRAGA_RUNDOR:
                eht_komplettera.skapa(conn, arende_id, saknas[:3], av="AI")
        # Rektorn får notisen när lagen kräver det, och en enstaka kränkning följs upp — bara för elevärenden
        # (inte t.ex. OLYCKA som sorterats till diariet, beslut av användaren 2026-11-23).
        from .service import ELEVARENDE_TYPER, handelse_arenden
        if eht.ANMAL_ARENDETYP[nyckel] in ELEVARENDE_TYPER:
            for a_ in handelse_arenden(conn, arende_id) or [{"id": arende_id}]:
                eht.folj_lagen(conn, a_["id"])
            from . import eht_vanlig
            eht_vanlig.kontrollera(conn, arende_id)
        return True
    finally:
        if egen:
            conn.close()


async def sortera_alla(llm=None, max_antal=10):
    """Agentens slinga och natten (agent.py): anmälningar (webb eller larmade mejl) som inte blev sorterade ännu."""
    from . import eht
    from .db import connect, db_sokvag
    conn = connect(db_sokvag())
    try:
        # Fånga även befintliga öppna KRANKNING-ärenden från larmade mejl som saknar anmalan_data (2026-12-16).
        for (aid,) in conn.execute(
            "SELECT DISTINCT a.id FROM arende a JOIN handling h ON h.arende_id = a.id "
            "WHERE a.status = 'OPPEN' AND a.typ = 'KRANKNING' AND a.anmalan_data IS NULL "
            "AND h.riktning = 'INKOMMEN' AND h.ai_larm = 'krankning' AND h.makulerad_at IS NULL "
            "AND h.gallrad_at IS NULL ORDER BY a.id LIMIT ?", (max_antal,)
        ).fetchall():
            eht.forbered_anmalan_fran_handling(conn, aid)
        ids = [r[0] for r in conn.execute(
            "SELECT id FROM arende WHERE status = 'OPPEN' AND json_extract(anmalan_data, '$.original') IS NOT NULL "
            "AND json_extract(anmalan_data, '$.sorterad') IS NULL AND (handelse_id IS NULL OR handelse_id = id) "
            "ORDER BY id LIMIT ?", (max_antal,))]
    finally:
        conn.close()
    n = 0
    for aid in ids:
        n += bool(await sortera_anmalan(aid, llm))
    return n


PAGAR = set()  # uppgifterna som AI-stödet fyller i i bakgrunden just nu (sidan säger det)
# Det människan hade skrivit när hon klickade på en AI-knapp, medan AI-stödet arbetar: sidan visar det i stället för det
# som var sparat förut, så att hennes arbete inte ser borttappat ut (G43, genomgången 2026-12-05).
PAGAR_IFYLLT = {}


async def fyll_arende(arende_id, llm=None, max_antal=4, bara_tomma=False):
    """Fyll i stegen i ett elevärende direkt, i bakgrunden (användaren 2026-10-24: "Utred vad som hänt kan direkt
    fyllas i av AI:n"). Körs när någon tar ärendet eller sätts som ansvarig, och när ett steg är gjort. Utredningen
    först, sedan stegen i ordning. Ett utkast som AI-stödet skrev och som ingen människa har sparat fylls i igen, med
    det som de gjorda stegen har lagt till, men bara om underlaget har ändrats (grund_nyckel). bara_tomma: bara steg
    utan förslag (steget som just sparades lade inget nytt till, användaren 2026-10-26). Returnerar antalet."""
    from .db import connect, db_sokvag
    conn = connect(db_sokvag())
    try:
        rader = conn.execute(
            "SELECT u.id, u.mall FROM arende_uppgift u JOIN arende a ON a.id = u.arende_id WHERE u.arende_id = ? "
            "AND u.klar_at IS NULL AND u.mall IS NOT NULL AND a.status = 'OPPEN' "
            "AND (u.data IS NULL OR json_extract(u.data, '$.utkast') IS NULL"
            + ("" if bara_tomma else " OR json_extract(u.data, '$.utkast_av') = 'AI'") + ") "
            "ORDER BY u.tidsmal_at, u.id", (arende_id,)).fetchall()
        forsta = conn.execute("SELECT MIN(id) FROM arende_uppgift WHERE arende_id = ?", (arende_id,)).fetchone()[0]
    finally:
        conn.close()
    # Användaren 2026-11-02: också det första formuläret, fast sorteringen redan har fyllt i det som anmälan sa ("Ingenting
    # är heller automatiskt ifyllt av AI utan jag var tvungen att själv klicka på fyll i"). Utredningen först
    # (2026-10-24), sedan det första formuläret.
    ids = [r["id"] for r in sorted(rader, key=lambda r: (not M.SVAR_FALT.get(r["mall"]), r["id"] != forsta))
           if M.grund_falt(r["mall"])]
    n = 0
    for uid in [i for i in ids if i not in PAGAR][:max_antal]:
        PAGAR.add(uid)
        try:
            n += bool(await fyll_uppgift(uid, llm))
        finally:
            PAGAR.discard(uid)
    return n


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
               "internt och omfattas av sekretess, så namn får stå kvar. Hitta aldrig på fakta. Kontrollera innan du "
               "svarar att varje uppgift om vem som sa, gjorde, kände eller tyckte något gäller rätt person. " + HEN +
               "Svara bara med JSON enligt schemat.")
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
    # Kontrollen (användaren 2026-10-24): den nya texten jämförs med det personen skrev, så att ingen uppgift har bytt
    # person. Svarar AI-stödet inte på kontrollen står den nya texten kvar; pilen i fältet tar tillbaka personens text.
    ratt, _andringar = await kontrollera(f"Texten som personen skrev (det enda underlaget för fakta):\n{text[:4000]}\n\n"
                                         f"Ärendet (bara sammanhang, till exempel vem ett förnamn syftar på):\n"
                                         f"{underlag(conn, arende_id, uppgift_id)[:6000]}", {"text": ny}, llm)
    ny = utan_kon_ai((ratt or {}).get("text") or ny, text)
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
        return fragemall.format(fraga=utan_kon_ai(fraga)), True
    svar = await _fraga(prompt, schema, llm)
    rubriker = [x for x in (_rubrik(r) for r in ((svar or {}).get("rubriker") or [])[:6]) if x]
    if len(rubriker) >= 2:
        return "\n\n".join(utan_kon_ai(rubriker)) + "\n", True
    return vanlig, False
