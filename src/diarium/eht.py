"""EHT version 2 (användaren 2026-10-21): uppgifternas formulär, Elevkort och personalkort, skolregistret i ärendet.

Vägarna ligger under /eht och /api/eht, så att EHT-grinden (auth.EHT_VAGAR) släpper in dem utan ändring.
Rektorn (BESLUTSFATTARE) och elevhälsoteamet (EHT) arbetar här; ingen annan roll (E1).
"""
import json
import sys
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException, Request, Response
from fastapi.responses import JSONResponse

from . import eht_mallar as M
from .service import DEL_ROLLER, MED

ROLLER = ("EHT", "BESLUTSFATTARE")


def _nu():
    return datetime.now(ZoneInfo("Europe/Stockholm"))


def _arende(conn, id, oppet=True):
    from .service import ELEVARENDE_TYPER
    a = conn.execute("SELECT * FROM arende WHERE id = ?", (id,)).fetchone()
    if not a or a["typ"] not in ELEVARENDE_TYPER:
        raise HTTPException(404, "Elevärendet finns inte.")
    if oppet and a["status"] == "AVSLUTAD":
        raise HTTPException(409, "Ärendet är avslutat.")
    return dict(a)


# Huvudmans begäran besvaras också i ett avslutat ärende (G46). Ärendet öppnas inte för det.
I_AVSLUTAT = {"SVAR_HUVUDMAN"}


def _arende_och_uppgift(conn, id, uid):
    arende, u = _arende(conn, id, oppet=False), _uppgift(conn, id, uid)
    if arende["status"] == "AVSLUTAD" and u["mall"] not in I_AVSLUTAT:
        raise HTTPException(409, "Ärendet är avslutat.")
    return arende, u


def _uppgift(conn, arende_id, uid):
    u = conn.execute("SELECT * FROM arende_uppgift WHERE id = ? AND arende_id = ?", (uid, arende_id)).fetchone()
    if not u or not u["mall"] or u["mall"] not in M.MALLAR:
        raise HTTPException(404, "Uppgiften har inget formulär.")
    u = dict(u)
    u["data_"] = json.loads(u["data"]) if u["data"] else {}
    from .service import huvudman_ord
    u["text"] = huvudman_ord(u["text"])  # ett steg sparat före 2026-11-18 (användaren: "huvudman everywhere")
    return u


def _spara_data(conn, uid, data):
    conn.execute("UPDATE arende_uppgift SET data = ? WHERE id = ?", (json.dumps(data, ensure_ascii=False), uid))


def forifyll(conn, arende, uppgift):
    """Som _forifyll, men Vilka är inblandade? är alltid de inblandade i händelsen just nu (användaren 2026-11-02): de
    ändras under Deltagare, inte i formuläret."""
    varden, kalla = _forifyll(conn, arende, uppgift)
    if kalla != "GJORD":
        falt = [f["namn"] for f in M.MALLAR[uppgift["mall"]]["falt"] if f["typ"] == "deltagare"]
        if falt:
            ids = [str(d["id"]) for d in inblandade_lista(conn, arende["id"], arende.get("typ"))]
            varden = {**varden, **{f: ids for f in falt}}
        if uppgift["mall"] == "ANMAL_HUVUDMAN" and allvar_omprovad(arende):
            varden = {**varden, "allvar": allvar_omprovad(arende)["allvar"]}
        if uppgift["mall"] == "UNDERRATTA_HEMKOMMUN" and not varden.get("hemkommun"):
            from .skolregister import installning
            kommun = installning(conn, "huvudman_kommun")
            if kommun:
                varden = {**varden, "hemkommun": kommun}
    return varden, kalla


def _forifyll(conn, arende, uppgift):
    """Värdena som formuläret visar: sparat utkast (människans eller AI-stödets), annars det som redan står i ärendets
    tidigare formulär (samma fältnamn), annars tomt. Returnerar (varden, kalla) där kalla är AI, ANVANDARE, ARENDET
    eller None."""
    mall = uppgift["mall"]
    d = uppgift["data_"]
    if d.get("varden"):
        return M.normalisera(mall, d["varden"]), "GJORD"
    # Anmälaren har följt upp med länken i kvittot (eht_komplettera, användaren 2026-10-26): svaret står i Följ upp,
    # ifyllt av koden (inte AI-stödet), också över AI-stödets utkast. En människas utkast ändras inte.
    svar = json.loads(arende.get("anmalan_data") or "{}").get("uppfoljning_svar")
    if (mall.startswith("FOLJ_UPP") and svar and svar.get("fungerar") in M.FUNGERAR
            and not (d.get("utkast") and d.get("utkast_av") != "AI")):
        varden = {**M.tomma_varden(mall), **(d.get("utkast") or {})}
        varden["fungerar"] = svar["fungerar"]
        svar_rad = (f"Anmälaren svarade {str(svar.get('at') or '')[:10]}: {svar['fungerar']}."
                    + (f" {svar['text']}" if svar.get("text") else ""))
        falt_namn = "eleven" if "eleven" in varden else ("text" if "text" in varden else "eleven")
        varden[falt_namn] = svar_rad
        return M.normalisera(mall, varden), "ANMALAN"
    if d.get("utkast"):
        varden = {**M.tomma_varden(mall), **d["utkast"]}
        # Valet vid registreringen går före AI-stödets gissning (C1, genomgången 2026-11-15; samma ordning som arende_allvar).
        if d.get("utkast_av") == "AI" and "allvar" in varden and arende.get("allvar") in M.ALLVAR:
            varden["allvar"] = arende["allvar"]
        return M.normalisera(mall, varden), d.get("utkast_av")
    varden = M.tomma_varden(mall)
    kalla = None
    # Ärendet kom in som en anmälan på webben: det första formuläret får det anmälan sa (samma fältnamn).
    forsta = conn.execute("SELECT MIN(id) FROM arende_uppgift WHERE arende_id = ?", (arende["id"],)).fetchone()[0]
    if arende.get("anmalan_data") and uppgift["id"] == forsta:
        anm = json.loads(arende["anmalan_data"])
        namn = {f["namn"]: f for f in M.MALLAR[mall]["falt"]}
        for k, x in anm.items():
            if k in namn and x:
                varden[k] = x
        if "inblandade" in namn:
            varden["inblandade"] = [str(d["id"]) for d in inblandade_lista(conn, arende["id"], arende.get("typ"))]
        return varden, "ANMALAN"
    for r in conn.execute("SELECT data FROM arende_uppgift WHERE arende_id = ? AND id != ? AND data IS NOT NULL ORDER BY id",
                          (arende["id"], uppgift["id"])):
        tidigare = (json.loads(r["data"]) or {}).get("varden") or {}
        for f in M.MALLAR[mall]["falt"]:
            n = f["namn"]
            lista = f["typ"] in ("flerval", "deltagare")  # en lista i ett textfält blev Python-text (C5, 2026-11-15)
            if tidigare.get(n) and not varden.get(n) and f["typ"] != "rader" and isinstance(tidigare[n], list) == lista:
                varden[n] = tidigare[n]
                kalla = "ARENDET"
    return varden, kalla


def _spara_handling(conn, user, arende, mall, data):
    """Det ifyllda formuläret blir en upprättad handling (PDF) i ärendet. Rubriken är mallens dokumentnamn: inga namn."""
    from .intake import ingest
    from .service import pdf_fran_markdown, fts_uppdatera, handling_koppla, deltagar_lista, arv_fran_arendet
    from .db import logg
    from .api import get_store
    namn = {str(d["id"]): d["namn"] for d in deltagar_lista(conn, arende["id"])}
    # Vilka är inblandade?: hela händelsen, med klass och del (användaren 2026-11-02).
    namn.update({str(i): d["namn"] + " (" + ", ".join(x for x in (d["klass"], d["del_text"].lower()) if x) + ")"
                 for d in inblandade_lista(conn, arende["id"], arende.get("typ")) for i in d["ids"]})
    datum = _nu().strftime("%Y-%m-%d")
    from .skolregister import ar_forskola_arende
    forskola = ar_forskola_arende(conn, arende["id"])
    md = M.markdown(mall, data, namn, arende, forskola=forskola) + f"\nUpprättad {datum} av {user['namn']}.\n"
    rubrik = M.mall_for_arende(mall, forskola=forskola)["dokument"]
    hid = ingest(conn, get_store(), pdf_fran_markdown(md), f"{mall.lower()}_{datum}.pdf", "application/pdf",
                 aktor=("ANVANDARE", str(user["id"])))
    with conn:
        conn.execute("UPDATE handling SET riktning = 'UPPRATTAD', upprattad_at = ?, inkom_at = NULL, kanal = 'EGEN', "
                     "beskrivning = ?, avsandare = NULL, mottagare = NULL, upprattad_av = ?, datum_osaker = 0 WHERE id = ?",
                     (_nu().isoformat(timespec="seconds"), rubrik, user["namn"], hid))
        fts_uppdatera(conn, hid, rubrik)
        logg(conn, "ANVANDARE", "UPDATE", "handling", hid, efter=json.dumps({"riktning": "UPPRATTAD", "beskrivning": rubrik},
             ensure_ascii=False), orsak="Formulär i elevärende", aktor_id=str(user["id"]))
    handling_koppla(conn, hid, arende["id"], aktor=("ANVANDARE", str(user["id"])))
    arv_fran_arendet(conn, hid, arende["id"])  # ärendets process: inte "saknar process" i Att granska (G38)
    return hid


def _notis(conn, anvandare_id, roll, skal, lank):
    conn.execute("INSERT INTO notis (ts, roll, anvandare_id, handling_id, skal, lank) VALUES (?, ?, ?, NULL, ?, ?)",
                 (_nu().isoformat(timespec="seconds"), roll, anvandare_id, skal, lank))


def _mejla(till, amne, text, avsandare="Elevhälsan"):
    """Skicka ett mejl om e-posten är inställd. Ett fel stoppar inget (uppgiften är gjord ändå); det skrivs till stderr
    och returneras."""
    import sys
    from . import epost
    if not till or not epost.installd():
        return "E-posten är inte inställd" if till else "Ingen adress"
    try:
        epost.skicka(till, amne, text, avsandare=avsandare)
        return None
    except Exception as e:  # noqa: BLE001 – mejlet är en bonus; uppgiften och notisen finns
        print(f"eht: mejlet kunde inte skickas: {type(e).__name__}: {e}", file=sys.stderr)
        return str(e)[:200]


def _lank(vag):
    from . import epost
    bas = (epost.publik_url() or "").rstrip("/")
    return f"{bas}{vag}" if bas else vag


KRANKNING_AMNE = "En kränkning har anmälts"
REKTORNS_TEXT = "Det här steget gör rektorn. Rektorn loggar in och skickar det."


def meddela_rektor_krankning(conn, aid, utom=None):
    """Rektorn får en kort notis om att en kränkning har anmälts, automatiskt (användaren 2026-10-24: "Det ska helst
    inte finnas någon annan information i själva notismailet än att en kränkning skett och länken till ärendet").
    En notis i diariet och ett mejl till varje aktiv rektor (BESLUTSFATTARE), utom den som skapade ärendet (utom).
    En gång per händelse: alla elevernas ärenden gäller samma kränkning. Rektorn loggar in för att läsa mer.
    Bara när lagen kräver det (folj_lagen); ett larm ger i stället larmets notis. Returnerar antal rektorer."""
    from .service import handelse_arenden
    lankar = [f"/eht/arenden/{a['id']}" for a in handelse_arenden(conn, aid)]
    if conn.execute(f"SELECT 1 FROM notis WHERE skal IN ('eht_krankning', 'eht_larm') AND lank IN "
                    f"({','.join('?' * len(lankar))})", lankar).fetchone():
        return 0
    rektorer = [r for r in conn.execute("SELECT id, epost FROM anvandare WHERE roll = 'BESLUTSFATTARE' AND aktiv = 1")
                if str(r["id"]) != str(utom)]
    with conn:
        for r in rektorer:
            _notis(conn, r["id"], "BESLUTSFATTARE", "eht_krankning", f"/eht/arenden/{aid}")
    for r in rektorer:
        _mejla(r["epost"], KRANKNING_AMNE, f"{KRANKNING_AMNE}.\n\n{_lank(f'/eht/arenden/{aid}')}", "Kränkning")
    return len(rektorer)


# Skollagen 6 kap. 10 § från 1 augusti 2026 (prop. 2025/26:196): personalen informerar rektorn om allvarlig eller
# upprepad kränkning mellan elever och om all kränkning från personalen, och rektorn anmäler den till huvudmannen.
# Användaren 2026-10-25: notiser till rektorn och huvudmannen bara när lagen kräver det, och alltid vid larm.
LAG_ALLVAR = ("Allvarlig kränkning", "Upprepad kränkning", "Kränkning av någon i personalen")


def arende_allvar(conn, a):
    """Vad kränkningen gäller (ett val i eht_mallar.ALLVAR): det inskickade steget Dokumentera, valet vid
    registreringen, ett sparat utkast, anmälan på webben. Tom sträng när ingen har sagt det. En omprövning
    (omprova_allvar) går före allt annat."""
    a = dict(a)
    if allvar_omprovad(a):
        return allvar_omprovad(a)["allvar"]
    inskickat, utkast = "", ""
    for r in conn.execute("SELECT data FROM arende_uppgift WHERE arende_id = ? AND mall = 'INFORMERA_REKTOR' "
                          "AND data IS NOT NULL ORDER BY id", (a["id"],)):
        d = json.loads(r["data"]) or {}
        inskickat = (d.get("varden") or {}).get("allvar") or inskickat
        utkast = (d.get("utkast") or {}).get("allvar") or utkast
    anm = json.loads(a["anmalan_data"]) if a.get("anmalan_data") else {}
    webb = anm.get("allvar") or ""
    # Anmälarens egen bedömning går före AI-stödets utkast (användaren 2026-11-01).
    ordning = (inskickat, a.get("allvar") or "", webb, utkast) if anm.get("allvar_av") == "ANMALAREN" else \
        (inskickat, a.get("allvar") or "", utkast, webb)
    for v in ordning:
        if v in M.ALLVAR:
            return v
    return ""


def allvar_omprovad(a):
    """Omprövningen av vad kränkningen gäller ({allvar, skal, at}), eller None."""
    return json.loads(a["allvar_omprovad"]) if a.get("allvar_omprovad") else None


def omprova_allvar(conn, user, aid, allvar, skal):
    """Ompröva vad kränkningen gäller med ett kort skäl (genomgång 2026-12-05, G3; nedåt-omprövning beslut av användaren
    2026-12-16). Uppåt: rektorn eller ärendets ansvariga kan lägga till anmälningskrav när utredningen visar allvarlig,
    upprepad eller personal-kränkning. Nedåt: rektorn kan före utskick (och utan larm eller personal som utövare) ändra
    bedömningen till en nivå som inte kräver anmälan till huvudman (skollagen 6 kap. 10 §)."""
    from .db import logg
    a = _arende(conn, aid)
    if a["typ"] != "KRANKNING":
        raise HTTPException(400, "Bara en kränkning anmäls till huvudmannen här.")
    if user["roll"] != "BESLUTSFATTARE" and a["tilldelad_id"] != user["id"]:
        raise HTTPException(403, "Bara rektorn och den som ansvarar för ärendet kan ändra det här.")
    krav = lagen_kraver(conn, aid)
    if krav is False:
        if allvar not in LAG_ALLVAR:
            raise HTTPException(400, "Välj vad kränkningen gäller.", headers={"X-Fel-Falt": "allvar"})
        svar = "Steget Anmäl till huvudman är tillagt. Rektorn anmäler kränkningen till huvudmannen."
    elif krav is True:
        if allvar in LAG_ALLVAR:
            raise HTTPException(409, "Lagen kräver redan anmälan till huvudmannen.")
        if allvar not in M.ALLVAR:
            raise HTTPException(400, "Välj vad kränkningen gäller.", headers={"X-Fel-Falt": "allvar"})
        if user["roll"] != "BESLUTSFATTARE":
            raise HTTPException(403, "Bara rektorn kan ändra bedömningen så att ingen anmälan skickas till huvudmannen.")
        if huvudman_anmalan(conn, aid):
            raise HTTPException(409, "Kränkningen är redan anmäld till huvudmannen.")
        if larm_rader(conn, aid):
            raise HTTPException(409, "Ett larm har redan skickats till huvudmannen i det här ärendet.")
        if conn.execute("SELECT 1 FROM arende_deltagare WHERE arende_id = ? AND roll = 'PERSONAL' AND del_roll = 'UTOVARE'",
                        (aid,)).fetchone():
            raise HTTPException(409, "När någon i personalen står som den som utsatte eleven kräver lagen alltid anmälan till huvudmannen.")
        svar = "Bedömningen är ändrad. Ingen anmälan till huvudmannen behövs."
    else:
        raise HTTPException(409, "Det står inte än vad kränkningen gäller.")
    skal = " ".join(str(skal or "").split())
    if not skal:
        raise HTTPException(400, "Skriv kort varför.", headers={"X-Fel-Falt": "skal"})
    if len(skal) > 500:
        raise HTTPException(400, "Skälet är för långt (högst 500 tecken).", headers={"X-Fel-Falt": "skal"})
    with conn:
        conn.execute("UPDATE arende SET allvar_omprovad = ? WHERE id = ?",
                     (json.dumps({"allvar": allvar, "skal": skal, "at": _nu().isoformat(timespec="seconds")},
                                 ensure_ascii=False), aid))
        # Skälet är fritext och kan ha namn: det står i ärendet, inte i loggen.
        logg(conn, "ANVANDARE", "UPDATE", "arende", aid, efter=json.dumps({"allvar_omprovad": allvar}, ensure_ascii=False),
             orsak="Vad kränkningen gäller är omprövat", aktor_id=str(user["id"]))
    folj_lagen(conn, aid, utom=user["id"])
    return svar


def larm_rader(conn, aid):
    """Larmen om händelsen (alla elevernas ärenden), äldst först."""
    from .service import handelse_arenden
    ids = [a["id"] for a in handelse_arenden(conn, aid)] or [aid]
    return [dict(r) for r in conn.execute(
        f"SELECT * FROM huvudman_anmalan WHERE sort = 'LARM' AND arende_id IN ({','.join('?' * len(ids))}) ORDER BY id", ids)]


def lagen_kraver(conn, aid):
    """Kräver lagen att rektorn får veta och anmäler till huvudmannen? True vid larm eller en allvarlig, upprepad
    kränkning eller kränkning av personal; False när kränkningen är någon annan; None när ingen har sagt vad den gäller."""
    a = _arende(conn, aid, oppet=False)
    if larm_rader(conn, aid):
        return True
    if a["typ"] != "KRANKNING":
        return False
    # Någon i personalen står som den som utsatte eleven: lagen kräver anmälan, vad steget Dokumentera än säger
    # (genomgången 2026-11-15, C1: steget försvann när AI-stödets utkast sa "Eleven upplever sig kränkt").
    if conn.execute("SELECT 1 FROM arende_deltagare WHERE arende_id = ? AND roll = 'PERSONAL' AND del_roll = 'UTOVARE'",
                    (aid,)).fetchone():
        return True
    v = arende_allvar(conn, a)
    return (v in LAG_ALLVAR) if v else None


def folj_lagen(conn, aid, utom=None):
    """Det lagen kräver när det står klart vad kränkningen gäller: rektorns notis och steget Anmäl till huvudmannen
    (om ärendet har sina uppgifter och inte redan är anmält). Körs efter registreringen, AI-stödets sortering och steget
    Dokumentera. När lagen inte kräver det tas steget bort (ta_bort_onodig_anmalan)."""
    if not lagen_kraver(conn, aid):
        ta_bort_onodig_anmalan(conn, aid, ("ANVANDARE", str(utom)) if utom else ("SYSTEM", None))
        return False
    a = _arende(conn, aid, oppet=False)
    if a["typ"] == "KRANKNING" and not larm_rader(conn, aid):
        meddela_rektor_krankning(conn, aid, utom)
    if a["typ"] == "KRANKNING" and not huvudman_anmalan(conn, aid) and conn.execute(
            "SELECT 1 FROM arende_uppgift WHERE arende_id = ?", (aid,)).fetchone() and not conn.execute(
            "SELECT 1 FROM arende_uppgift WHERE arende_id = ? AND mall = 'ANMAL_HUVUDMAN'", (aid,)).fetchone():
        from .service import UPPGIFTSMALLAR, arbetsdagar_fram, rektor_id
        text, dagar, mall, _ = next(m for m in UPPGIFTSMALLAR["KRANKNING"] if m[2] == "ANMAL_HUVUDMAN")
        with conn:
            conn.execute("INSERT INTO arende_uppgift (arende_id, text, ansvarig, tidsmal_at, skapad_av, skapad_at, mall) "
                         "VALUES (?, ?, ?, ?, ?, ?, ?)", (aid, text, rektor_id(conn) or a["tilldelad_id"],
                                                          arbetsdagar_fram(_nu(), dagar).strftime("%Y-%m-%d"),
                                                          a["tilldelad_id"], _nu().isoformat(), mall))
    return True


def ta_bort_onodig_anmalan(conn, aid, aktor=("SYSTEM", None)):
    """Steget Anmäl till huvudmannen försvinner när lagen inte kräver anmälan (användaren 2026-10-25: "När ett ärende
    inte behöver anmälas till huvudmannen eller rektorn så ska det alternativet försvinna från listan med uppgifter").
    Förut stod steget kvar. Bara ett steg som inte är gjort och som ingen människa har börjat på (AI-stödets utkast
    räknas inte), och bara när ingen anmälan har skickats. Kommer det fram senare att lagen kräver anmälan läggs steget
    till igen (folj_lagen). Returnerar antalet borttagna steg."""
    from .db import logg
    if lagen_kraver(conn, aid) or huvudman_anmalan(conn, aid):
        return 0
    bort = []
    for r in conn.execute("SELECT id, text, data FROM arende_uppgift WHERE arende_id = ? AND mall = 'ANMAL_HUVUDMAN' "
                          "AND klar_at IS NULL", (aid,)).fetchall():
        d = json.loads(r["data"]) if r["data"] else {}
        if d.get("varden") or (d.get("utkast") and d.get("utkast_av") != "AI"):
            continue
        bort.append(r["id"])
    with conn:
        for uid in bort:
            conn.execute("DELETE FROM arende_uppgift WHERE id = ?", (uid,))
            logg(conn, aktor[0], "DELETE", "arende_uppgift", uid, fore=json.dumps({"mall": "ANMAL_HUVUDMAN"}),
                 orsak="Lagen kräver ingen anmälan till huvudmannen (skollagen 6 kap. 10 §)", kanal="arende_uppgift",
                 aktor_id=aktor[1])
    return len(bort)


def larma(conn, user, aid, skal):
    """Larm vid registreringen (användaren 2026-10-25): rektorn får larmets notis och huvudmannen ett larm, med bara
    en länk i mejlen. En gång per händelse. Returnerar texten till användaren."""
    if larm_rader(conn, aid):
        return ""
    return till_huvudmannen(conn, user, _arende(conn, aid), "LARM", skal=skal)[1]


# Huvudmannen (användaren 2026-10-24 kväll, docs/plan/2026-10-24_natt_huvudman_larm.md). Rektorn anmäler en kränkning
# till huvudmannen med ett klick; elevhälsan eller rektorn kan larma om ett allvarligt elevärende. Huvudmannen får ett
# mejl med bara vad det gäller och en länk, och loggar in med rollen HUVUDMAN. Där syns bara anmälan och ärendets läge
# (stegen och om det är avslutat): inga namn, ingen fritext (dataminimering, OSL 23 kap. 2 §).
HUVUDMAN_AMNE = {"KRANKNING": "En kränkning har anmälts till huvudmannen",
                 "FRANVARO": "En utredning av en elevs frånvaro har börjat",
                 "LARM": "Skolan larmar om ett allvarligt elevärende"}
HUVUDMAN_SORT = {"KRANKNING": "Kränkande behandling", "FRANVARO": "Frånvaro", "LARM": "Larm"}
HUVUDMAN_AVSANDARE = {"KRANKNING": "Anmälan till huvudman", "FRANVARO": "Anmälan till huvudman", "LARM": "Larm"}
LARM_SKAL = ("Risk för elevens liv eller hälsa", "Våld, hot eller brott", "Sexuella trakasserier eller övergrepp",
             "Någon i personalen har kränkt en elev", "Allvarlig eller upprepad kränkning", "Annat allvarligt")
# Fälten i anmälan som huvudmannen ser: valen, och två korta texter utan namn som rektorn har läst och godkänt (AH1 i
# docs/plan/2026-12-16_huvudman_forhand.md). Texterna prövas av huvudman_text innan de sparas.
HUVUDMAN_FALT = (("sammanfattning", "Vad har hänt?"), ("atgarder", "Vad har skolan gjort hittills?"),
                 ("datum", "När hände det?"), ("plats", "Var hände det?"), ("former", "Hur?"), ("allvar", "Vad gäller det?"),
                 ("omfattning", "Hur stor är frånvaron?"), ("utredning_startad", "Har utredningen börjat?"))
HUVUDMAN_TEXTER = ("sammanfattning", "atgarder")


def huvudman_falt(varden, sort="KRANKNING"):
    """[(etikett, text)] för det som är ifyllt."""
    from .eht_anonym import utan_kon
    etikett = {"sammanfattning": "Kort om läget"} if sort == "FRANVARO" else {}
    return [(etikett.get(k, e), ", ".join(varden[k]) if isinstance(varden[k], list) else utan_kon(varden[k]))
            for k, e in HUVUDMAN_FALT if varden.get(k)]


def huvudman_text(conn, aid, falt, text):
    """Texten som huvudman får läsa. 400 när den har något som pekar ut en person."""
    from .eht_anonym import kon_kvar, namn_kvar
    text = str(text or "").strip()[:2000]
    kvar = namn_kvar(conn, aid, text)
    if kvar:
        raise HTTPException(400, f"Huvudmannen får inte se namn eller klass. Ändra det här i texten: {', '.join(kvar[:5])}. "
                                 "Skriv till exempel eleven eller en klasskamrat.", headers={"X-Fel-Falt": falt})
    kon = kon_kvar(text)
    if kon:
        raise HTTPException(400, f"Huvudmannen får inte se om det gäller en pojke eller en flicka. Ändra: {', '.join(kon[:5])}. "
                                 "Skriv till exempel hen eller eleven.", headers={"X-Fel-Falt": falt})
    return text


def huvudman_mottagare(conn):
    """Adresserna som får huvudmannens mejl: adressen under Inställningar och huvudmannens aktiva konton."""
    from .skolregister import installning
    ut = []
    for a in [installning(conn, "eht_huvudman_epost")] + [r[0] for r in conn.execute(
            "SELECT epost FROM anvandare WHERE roll = 'HUVUDMAN' AND aktiv = 1 AND epost IS NOT NULL AND epost != ''")]:
        if a and a.strip().lower() not in [x.lower() for x in ut]:
            ut.append(a.strip())
    return ut


def huvudman_anmalan(conn, aid, sort="KRANKNING"):
    r = conn.execute("SELECT * FROM huvudman_anmalan WHERE arende_id = ? AND sort = ? ORDER BY id LIMIT 1", (aid, sort)).fetchone()
    return dict(r) if r else None


def till_huvudmannen(conn, user, arende, sort, data=None, skal=None, handling_id=None):
    """Spara anmälan eller larmet, ge huvudmannens konton en notis och mejla huvudmannen: vad det gäller och en länk,
    inget annat. Ett larm går också till rektorerna (utom den som larmar). Returnerar (id, texten till användaren)."""
    from .db import logg
    aid = arende["id"]
    nu = _nu().isoformat(timespec="seconds")
    synligt = {k: (data or {}).get(k) for k, _ in HUVUDMAN_FALT if (data or {}).get(k)}
    with conn:
        rid = conn.execute("INSERT INTO huvudman_anmalan (arende_id, sort, skal, data, skickad_at, skickad_av, handling_id) "
                           "VALUES (?, ?, ?, ?, ?, ?, ?)", (aid, sort, skal, json.dumps(synligt, ensure_ascii=False), nu,
                                                            user["id"], handling_id)).lastrowid
        logg(conn, "ANVANDARE", "CREATE", "huvudman_anmalan", rid, efter=json.dumps(
            {"arende_id": aid, "sort": sort, "skal": skal}, ensure_ascii=False), kanal="huvudman", aktor_id=str(user["id"]))
        for h in conn.execute("SELECT id FROM anvandare WHERE roll = 'HUVUDMAN' AND aktiv = 1").fetchall():
            _notis(conn, h["id"], "HUVUDMAN", f"huvudman_{sort.lower()}", f"/huvudman/{rid}")
        rektorer = [] if sort != "LARM" else [r for r in conn.execute(
            "SELECT id, epost FROM anvandare WHERE roll = 'BESLUTSFATTARE' AND aktiv = 1").fetchall() if r["id"] != user["id"]]
        for r in rektorer:
            _notis(conn, r["id"], "BESLUTSFATTARE", "eht_larm", f"/eht/arenden/{aid}")
    amne = HUVUDMAN_AMNE[sort]
    till = huvudman_mottagare(conn)
    fel = [f for f in (_mejla(a, amne, f"{amne}.\n\nLogga in och läs: {_lank(f'/huvudman/{rid}')}\n\n"
                                       "Av hänsyn till sekretessen står inga namn i mejlet.", HUVUDMAN_AVSANDARE[sort])
                       for a in till) if f]
    larm_amne = "Larm: en kränkning har anmälts" if arende["typ"] == "KRANKNING" else "Larm: ett allvarligt elevärende"
    for r in rektorer:
        _mejla(r["epost"], larm_amne, f"{larm_amne}.\n\n{_lank(f'/eht/arenden/{aid}')}", "Larm")
    if not till:
        text = ("Det är sparat, men huvudmannen har ingen e-postadress än (Inställningar, Anmälningar till huvudman). Huvudmannen ser det "
                "när hen loggar in." if conn.execute("SELECT 1 FROM anvandare WHERE roll = 'HUVUDMAN' AND aktiv = 1").fetchone()
                else "Det är sparat i ärendet, men huvudmannen har varken e-postadress eller konto än. Be systemadmin lägga "
                     "in dem under Inställningar, och meddela huvudmannen själv så länge.")
    elif fel:
        text = f"Det är sparat, men mejlet till huvudmannen kunde inte skickas ({fel[0]}). Meddela huvudmannen själv."
    else:
        text = "Huvudmannen har fått ett mejl med länk. Inga namn står i mejlet."
    if sort == "LARM" and rektorer:
        text += " Rektorn har fått en notis."
    return rid, text


def _krankningens_varden(conn, arende):
    """Det anmälan till huvudmannen säger, ur ärendet: när det hände och vad det gäller (ur Dokumentera vad som hände
    eller anmälan på webben), och om utredningen har börjat (någon har tagit ärendet)."""
    varden = M.tomma_varden("ANMAL_HUVUDMAN")
    kallor = [json.loads(arende["anmalan_data"]) if arende.get("anmalan_data") else {}]
    for r in conn.execute("SELECT data FROM arende_uppgift WHERE arende_id = ? AND data IS NOT NULL ORDER BY id", (arende["id"],)):
        d = json.loads(r["data"]) or {}
        kallor.append(d.get("varden") or d.get("utkast") or {})
    for k in kallor:
        for n in ("datum", "allvar"):
            if k.get(n) and not varden.get(n):
                varden[n] = k[n]
    if allvar_omprovad(arende):
        varden["allvar"] = allvar_omprovad(arende)["allvar"]
    if varden.get("allvar") not in M.ALLVAR:
        varden["allvar"] = ""
    # Vad som hände: helst ur steget Dokumentera, som en människa har sparat, annars ur anmälan (AH1).
    from .eht_anonym import utan_namn
    dok = [json.loads(r["data"]) or {} for r in conn.execute(
        "SELECT data FROM arende_uppgift WHERE arende_id = ? AND mall = 'INFORMERA_REKTOR' AND data IS NOT NULL", (arende["id"],))]
    dok = [d.get("varden") or d.get("utkast") or {} for d in dok] + kallor[:1]
    forst = lambda n: next((d[n] for d in dok if d.get(n)), "")  # noqa: E731
    varden["plats"] = forst("plats") if forst("plats") in (*M.PLATSER, *M.FORSKOLA_PLATSER) else ""
    varden["former"] = [f for f in forst("former") or [] if f in M.FORMER]
    varden["sammanfattning"] = utan_namn(conn, arende["id"], forst("vad"))
    varden["atgarder"] = utan_namn(conn, arende["id"], forst("direkt"))
    varden["utredning_startad"] = "Ja" if arende.get("tilldelad_id") else "Nej"
    return varden


def huvudman_forhand(conn, arende):
    """Exakt förhandsgranskning av vad huvudmannen kommer att se på /huvudman/{id} när rektorn skickar en anmälan om
    kränkande behandling (beslut av användaren 2026-12-16): valen, två korta texter utan namn (AH1), alias och skolans steg."""
    from .service import ARENDE_TYPER
    arende = dict(arende)
    aid = arende["id"]
    varden = _krankningens_varden(conn, arende)
    steg_rader = [u for u in conn.execute("SELECT mall, klar_at FROM arende_uppgift WHERE arende_id = ? AND mall IS NOT NULL "
                                          "ORDER BY id", (aid,)) if u["mall"] in M.MALLAR]
    steg = [{"titel": M.MALLAR[u["mall"]]["titel"], "klar": (u["klar_at"] or "")[:10] or None} for u in steg_rader]
    return {
        "arende_nr": arende.get("arende_nr") or "",
        "sort_text": HUVUDMAN_SORT["KRANKNING"],
        "typ_text": ARENDE_TYPER.get(arende["typ"], arende["typ"]),
        "av": "Rektorn",
        "varden": varden,
        "personer": eht_anonym_alias(conn, aid),
        "steg": steg,
    }


def anmal_krankning(conn, user, aid, andringar=None):
    """Rektorn anmäler kränkningen till huvudmannen (skollagen 6 kap. 10 §) efter förhandsgranskning: anmälan blir en
    handling i ärendet, huvudmannen får mejlet och rektorns uppgift Anmäl till huvudmannen blir gjord.
    Om andringar ges (datum, allvar, utredning_startad, former) används de granskade värdena i både handlingen och anmälan."""
    from .service import uppgift_klar
    arende = _arende(conn, aid)
    if arende["typ"] != "KRANKNING":
        raise HTTPException(400, "Bara en kränkning anmäls till huvudmannen här.")
    if huvudman_anmalan(conn, aid):
        raise HTTPException(409, "Kränkningen är redan anmäld till huvudmannen.")
    data = _krankningens_varden(conn, arende)
    # Bara en text som rektorn själv har sett och skickat går till huvudman, aldrig förslaget av sig självt.
    for k in HUVUDMAN_TEXTER:
        data[k] = huvudman_text(conn, aid, k, (andringar or {}).get(k))
    if "sammanfattning" in (andringar or {}) and not data["sammanfattning"]:
        raise HTTPException(400, "Skriv kort vad som har hänt, utan namn. Annars vet huvudmannen inte vad anmälan gäller.",
                            headers={"X-Fel-Falt": "sammanfattning"})
    if andringar:
        if "datum" in andringar:
            datum = str(andringar.get("datum") or "").strip()
            if datum:
                try:
                    date.fromisoformat(datum)
                except ValueError:
                    raise HTTPException(400, "Skriv ett giltigt datum (ÅÅÅÅ-MM-DD).", headers={"X-Fel-Falt": "datum"})
                data["datum"] = datum
        if "allvar" in andringar:
            allvar = str(andringar.get("allvar") or "").strip()
            if allvar:
                if allvar not in LAG_ALLVAR:
                    raise HTTPException(400, "Välj vad kränkningen gäller i listan.", headers={"X-Fel-Falt": "allvar"})
                data["allvar"] = allvar
        if "utredning_startad" in andringar:
            utr = str(andringar.get("utredning_startad") or "").strip()
            if utr:
                if utr not in ("Ja", "Nej"):
                    raise HTTPException(400, "Välj Ja eller Nej för om utredningen har börjat.",
                                        headers={"X-Fel-Falt": "utredning_startad"})
                data["utredning_startad"] = utr
        if "former" in andringar:
            data["former"] = [f for f in M.FORMER if f in andringar["former"]]
    hid = _spara_handling(conn, user, arende, "ANMAL_HUVUDMAN", data)
    rid, text = till_huvudmannen(conn, user, arende, "KRANKNING", data, handling_id=hid)
    for u in conn.execute("SELECT id, data FROM arende_uppgift WHERE arende_id = ? AND mall = 'ANMAL_HUVUDMAN' "
                          "AND klar_at IS NULL", (aid,)).fetchall():
        with conn:
            _spara_data(conn, u["id"], {**(json.loads(u["data"]) if u["data"] else {}), "varden": data, "handling_id": hid,
                                        "av": user["id"], "at": _nu().isoformat(timespec="seconds"), "resultat": text})
        uppgift_klar(conn, aid, u["id"], aktor=("ANVANDARE", str(user["id"])))
    # Den som ansvarar för ärendet får veta det (användaren 2026-11-02), och om allt nu är gjort: avsluta ärendet.
    agare = conn.execute("SELECT id, roll FROM anvandare WHERE id = ? AND aktiv = 1", (arende.get("tilldelad_id"),)).fetchone()
    if agare and agare["id"] != user["id"]:
        kvar = conn.execute("SELECT 1 FROM arende_uppgift WHERE arende_id = ? AND klar_at IS NULL", (aid,)).fetchone()
        with conn:
            _notis(conn, agare["id"], agare["roll"], "eht_huvudman_anmald" if kvar else "eht_klar_att_avsluta",
                   f"/eht/arenden/{aid}" + ("" if kvar else "#avsluta"))
    return text


def att_anmala_huvudman(conn):
    """Rektorns anmälningar som är kvar (användaren 2026-10-24 kväll): öppna kränkningar som inte är anmälda till
    huvudmannen, och öppna steg Anmäl till huvudmannen om frånvaro."""
    ut = [{"arende_id": r["id"], "arende_nr": r["arende_nr"], "sort": "Kränkning", "tidsmal_at": r["tidsmal_at"],
           "lank": f"/eht/arenden/{r['id']}#huvudman-ruta"} for r in conn.execute(
        "SELECT a.id, a.arende_nr, (SELECT MIN(u.tidsmal_at) FROM arende_uppgift u WHERE u.arende_id = a.id AND u.klar_at IS NULL "
        "AND u.mall = 'ANMAL_HUVUDMAN') AS tidsmal_at FROM arende a WHERE a.typ = 'KRANKNING' "
        "AND a.status = 'OPPEN' AND NOT EXISTS (SELECT 1 FROM huvudman_anmalan h WHERE h.arende_id = a.id "
        "AND h.sort = 'KRANKNING') ORDER BY a.id") if lagen_kraver(conn, r["id"])]  # bara när lagen kräver (2026-10-25)
    ut += [{"arende_id": r["arende_id"], "arende_nr": r["arende_nr"], "sort": "Frånvaro", "tidsmal_at": r["tidsmal_at"],
            "lank": f"/eht/arenden/{r['arende_id']}/uppgifter/{r['id']}"} for r in conn.execute(
        "SELECT u.id, u.arende_id, u.tidsmal_at, a.arende_nr FROM arende_uppgift u JOIN arende a ON a.id = u.arende_id "
        "WHERE u.mall = 'ANMAL_HUVUDMAN_FRANVARO' AND u.klar_at IS NULL AND a.status = 'OPPEN' ORDER BY u.id")]
    return ut


def huvudman_rad(conn, r):
    """En anmälan eller ett larm som huvudmannen ser: vad, när, vem som skickade (rollen), anmälans fält och ärendets
    läge. Inga namn."""
    r = dict(r)
    a = conn.execute("SELECT arende_nr, typ, status, avslutad_at, anonymiserad_at, anonym_godkand_at FROM arende WHERE id = ?",
                     (r["arende_id"],)).fetchone()
    av = conn.execute("SELECT roll FROM anvandare WHERE id = ?", (r["skickad_av"],)).fetchone()
    from .service import ARENDE_TYPER
    d = json.loads(r["data"]) if r["data"] else {}
    steg_rader = [u for u in conn.execute("SELECT mall, klar_at FROM arende_uppgift WHERE arende_id = ? AND mall IS NOT NULL "
                                          "ORDER BY id", (r["arende_id"],)) if u["mall"] in M.MALLAR]
    steg = [{"titel": M.MALLAR[u["mall"]]["titel"], "klar": (u["klar_at"] or "")[:10] or None} for u in steg_rader]
    hemkommun_klar = next(((u["klar_at"] or "")[:10] for u in steg_rader if u["mall"] == "UNDERRATTA_HEMKOMMUN" and u["klar_at"]), None)
    return {**r, "sort_text": HUVUDMAN_SORT[r["sort"]], "arende_nr": a["arende_nr"] if a else "",
            "typ_text": ARENDE_TYPER.get(a["typ"], a["typ"]) if a else "", "oppet": bool(a) and a["status"] == "OPPEN",
            "avslutat": (a["avslutad_at"] or "")[:10] if a else "", "anonymiserat": bool(a and a["anonymiserad_at"] and a["anonym_godkand_at"]),
            "av": "Rektorn" if av and av["roll"] == "BESLUTSFATTARE" else "Elevhälsan",
            "falt": huvudman_falt(d, r["sort"]), "steg": steg,
            "hemkommun_klar": hemkommun_klar,
            # Personerna i ärendet som alias: huvudmannen känner igen den som återkommer (användaren 2026-11-12).
            "personer": eht_anonym_alias(conn, r["arende_id"])}


def eht_anonym_alias(conn, arende_id):
    from . import eht_anonym
    return eht_anonym.alla_alias(conn, arende_id)

def _likt(a, b):
    """Samma ifyllda värden, oavsett tomma fält och mellanslag."""
    def norm(v):
        if isinstance(v, dict):
            return {k: norm(x) for k, x in v.items() if norm(x) not in (None, "", [], {})}
        if isinstance(v, list):
            return [norm(x) for x in v if norm(x) not in (None, "", [], {})]
        return " ".join(str(v).split()) if v is not None else None
    return norm(a or {}) == norm(b or {})


def _atgard_ansvarig(conn, namn, typ):
    """Användaren som namnet i åtgärdens fält Ansvarig betyder: en aktiv användare med precis det namnet som får arbeta
    i ärendet (service._kan_ansvara). None när ingen eller flera passar."""
    from .service import _kan_ansvara
    namn = " ".join(str(namn or "").split()).casefold()
    if not namn:
        return None
    traffar = [r["id"] for r in conn.execute("SELECT id, namn FROM anvandare WHERE aktiv = 1")
               if " ".join(r["namn"].split()).casefold() == namn]
    if len(traffar) != 1:
        return None
    try:
        return _kan_ansvara(conn, traffar[0], typ=typ)
    except ValueError:
        return None


def verkan(conn, user, arende, uppgift, data):
    """Det som knappen gör utöver att spara. Returnerar en kort text om vad som hände (visas för användaren)."""
    from .service import arbetsdagar_fram, uppgift_lagg_till
    sort = M.VERKAN.get(uppgift["mall"])
    aid = arende["id"]
    if sort == "informera_rektor":
        # Bara skadegörelsen (Dokumentera skadan): rektorn får en notis i diariet, inget mejl (användaren 2026-10-24:
        # mejl till rektorn bara om kränkning, och det går automatiskt, eht.meddela_rektor_krankning).
        rektorer = conn.execute("SELECT id FROM anvandare WHERE roll = 'BESLUTSFATTARE' AND aktiv = 1").fetchall()
        with conn:
            for r in rektorer:
                _notis(conn, r["id"], "BESLUTSFATTARE", "eht_informera_rektor_skada", f"/eht/arenden/{aid}")
        return f"Rektorn har fått en notis i diariet ({len(rektorer)} {'person' if len(rektorer) == 1 else 'personer'})."
    if sort == "anmal_huvudman":
        # Huvudmannen ser anmälan när hen loggar in (roll HUVUDMAN) och får ett mejl med bara länken (2026-10-24 kväll).
        hsort = "FRANVARO" if uppgift["mall"] == "ANMAL_HUVUDMAN_FRANVARO" else "KRANKNING"
        if huvudman_anmalan(conn, aid, hsort):
            return "Anmälan till huvudman var redan gjord."
        return "Anmälan är sparad. " + till_huvudmannen(conn, user, arende, hsort, data,
                                                        handling_id=uppgift.get("handling_id"))[1]
    if sort == "atgarder":
        from .service import uppgift_klar
        gjorda, utan_konto = 0, 0
        agare = arende["tilldelad_id"] or user["id"]
        for r in data.get("atgarder", []):
            # Ansvarig blir uppgiftens ansvariga när namnet är en användare som får arbeta i ärendet (genomgång
            # 2026-12-05, G4). Annars står uppgiften på ärendets ansvariga, och namnet står kvar i texten.
            vald = _atgard_ansvarig(conn, r.get("vem"), arende["typ"])
            utan_konto += bool(r.get("vem")) and not vald
            uid = uppgift_lagg_till(conn, aid, M.atgard_text(r)[:200], vald or agare, r["senast"],
                                    aktor=("ANVANDARE", str(user["id"])))
            if r.get("gjord") == "Redan gjord":  # gjord vid händelsen: en klar uppgift, aldrig försenad (2026-10-26)
                # Gjord den dag som står i formuläret, inte i dag (genomgång 2026-12-05, G5).
                uppgift_klar(conn, aid, uid, aktor=("ANVANDARE", str(user["id"])), klar_at=r["senast"])
                gjorda += 1
        n = len(data.get("atgarder", [])) - gjorda
        delar = ([f"{n} {'åtgärd blev en uppgift' if n == 1 else 'åtgärder blev uppgifter'}."] if n else []) + \
            ([f"{gjorda} {'åtgärd var' if gjorda == 1 else 'åtgärder var'} redan {'gjord' if gjorda == 1 else 'gjorda'}."]
             if gjorda else []) + \
            (["En ansvarig som inte kan få uppgifter i elevärenden står i texten; uppgiften står på ärendets ansvariga."
              if utan_konto == 1 else f"{utan_konto} ansvariga kan inte få uppgifter i elevärenden; de står i texten, "
              "och uppgifterna står på ärendets ansvariga."] if utan_konto else [])
        return " ".join(delar) or "Inga åtgärder."
    if sort == "folj_upp" and data.get("nasta") == "Nya åtgärder behövs":
        ny = {"FOLJ_UPP": "ATGARDER", "FOLJ_UPP_SKADA": "ATGARDER_SKADA",
              "FOLJ_UPP_STOD": "ATGARDSPROGRAM"}.get(uppgift["mall"], "UTRED_FRANVARO")
        uppf = uppgift["mall"]
        for mall, dagar in ((ny, 5), (uppf, 20)):
            uid = uppgift_lagg_till(conn, aid, M.MALLAR[mall]["titel"] + " (ny runda)", arende["tilldelad_id"] or user["id"],
                                    arbetsdagar_fram(_nu(), dagar).strftime("%Y-%m-%d"), aktor=("ANVANDARE", str(user["id"])))
            with conn:
                conn.execute("UPDATE arende_uppgift SET mall = ? WHERE id = ?", (mall, uid))
        return "En ny runda åtgärder och en ny uppföljning är tillagda."
    if sort == "folj_upp":
        return "Klart. Avsluta ärendet längst ner när du har läst resultatet."
    if sort == "svar_huvudman":  # rektorns svar på styrelsens begäran (huvudman_ansvar.py, 2026-11-15)
        from . import huvudman_ansvar
        return huvudman_ansvar.svar_mottaget(conn, user, uppgift, uppgift.get("handling_id"))
    return "Sparat i ärendet."



def deltagare_fran_person(conn, arende_id, person_id, aktor, roll=None, del_roll=None):
    """Lägg till en person ur skolregistret som deltagare (eleven med klass, personal med titel). Returnerar id, eller
    None om personen redan är med eller inte finns. del_roll: delen i händelsen (service.DEL_ROLLER)."""
    from .service import deltagare_lagg_till
    p = conn.execute("SELECT * FROM person WHERE id = ?", (person_id,)).fetchone()
    if not p:
        return None
    from .service import handelse_arenden
    roll = roll or {"ELEV": "ELEV", "VARDNADSHAVARE": "VARDNADSHAVARE"}.get(p["typ"], "PERSONAL")
    if conn.execute("SELECT 1 FROM arende_deltagare WHERE arende_id = ? AND person_id = ?", (arende_id, person_id)).fetchone():
        return None
    handelse = [a["id"] for a in handelse_arenden(conn, arende_id)]
    if roll == "ELEV" and conn.execute(
            f"SELECT 1 FROM arende_deltagare WHERE person_id = ? AND roll = 'ELEV' AND arende_id IN ({','.join('?' * len(handelse))})",
            (person_id, *handelse)).fetchone():
        return None  # eleven har redan sitt ärende i händelsen
    if roll == "VARDNADSHAVARE" and len(handelse) > 1:
        # En vårdnadshavare hör till sitt barns ärende i händelsen (ett ärende per elev, användaren 2026-10-24).
        barn = conn.execute(
            f"SELECT d.arende_id FROM arende_deltagare d JOIN person_vardnadshavare pv ON pv.elev_id = d.person_id "
            f"WHERE pv.vh_id = ? AND d.roll = 'ELEV' AND d.arende_id IN ({','.join('?' * len(handelse))}) ORDER BY d.arende_id = ? DESC",
            (person_id, *handelse, arende_id)).fetchone()
        if barn:
            arende_id = barn[0]
            if conn.execute("SELECT 1 FROM arende_deltagare WHERE arende_id = ? AND person_id = ?", (arende_id, person_id)).fetchone():
                return None
    return deltagare_lagg_till(conn, arende_id, roll, p["namn"], p["klass"] if p["typ"] == "ELEV" else p["titel"],
                               aktor=aktor, person_id=person_id,
                               del_roll=del_roll if roll == "ELEV" or (roll == "PERSONAL" and del_roll != "UTSATT") else None)


_PARTIKLAR = {"van", "von", "der", "den", "de", "af", "la", "le", "di", "da", "del", "du"}
_FONSTER = 5  # ett förnamn och ett efternamn räknas som ett namn när högst så många ord skiljer dem


def _ord(text):
    import re
    return re.findall(r"[^\W\d_]{2,}", (text or "").lower())


def _namndelar(p):
    """(förnamnens ord, efternamnens ord). Utan förnamn och efternamn i registret: första ordet och resten."""
    f, e = _ord(p["fornamn"]), _ord(p["efternamn"])
    if not f or not e:
        alla = _ord(p["namn"])
        f, e = alla[:1], alla[1:]
    return set(f) - _PARTIKLAR, set(e) - _PARTIKLAR


def hitta_personer(conn, text, typer=("ELEV", "PERSONAL", "VARDNADSHAVARE")):
    """Personerna i registret som nämns i texten (anmälan, mejl). En person räknas som nämnd när minst ett av hens
    förnamn och ett av hens efternamn står nära varandra, i vilken ordning som helst (användaren 2026-10-22: namn som
    "Ella Maria Ulvsdotter Lind Berg" och adresser som ella.maria.ulvsdotter@... ska hittas). Passar samma ställe i
    texten flera personer kopplas ingen av dem; de returneras som oklara så att en människa väljer.
    Returnerar (personer, oklara): personer är rader (id, namn, typ), oklara är [{"text", "kandidater": [id]}]."""
    ord_ = _ord(text)
    if not ord_:
        return [], []
    pos = {}
    for i, o in enumerate(ord_):
        pos.setdefault(o, []).append(i)
        if len(o) > 3 and o.endswith("s"):  # genitiv: "Hanna Holms mobil" (prov med riktig anmälan 2026-10-24)
            pos.setdefault(o[:-1], []).append(i)
    stallen = {}  # (första, sista ordets plats) -> personernas id
    rader = {}
    q = ",".join("?" * len(typer))
    for p in conn.execute(f"SELECT id, namn, typ, fornamn, efternamn FROM person WHERE aktiv = 1 AND typ IN ({q})", typer):
        f, e = _namndelar(p)
        if not (f & pos.keys()) or not (e & pos.keys()):
            continue
        for fo in f & pos.keys():
            for eo in e & pos.keys():
                for a in pos[fo]:
                    for b in pos[eo]:
                        if a != b and abs(a - b) <= _FONSTER:
                            stallen.setdefault((min(a, b), max(a, b)), set()).add(p["id"])
                            rader[p["id"]] = {"id": p["id"], "namn": p["namn"], "typ": p["typ"]}
    sakra = {next(iter(ids)) for ids in stallen.values() if len(ids) == 1}
    oklara, sedda = [], set()
    for (a, b), ids in sorted(stallen.items()):
        if len(ids) > 1 and not (ids & sakra) and frozenset(ids) not in sedda:
            sedda.add(frozenset(ids))
            oklara.append({"text": " ".join(ord_[a:b + 1]).title(), "kandidater": sorted(ids)})
    return [rader[i] for i in sorted(sakra)], oklara


def _arskurs_text(conn, klass, enhet=None):
    """Årskursen i en rubrik ("åk 8"), inte klassen: 8B kan peka ut eleven och blev [klass] i anonymiseringen
    (K13; G29 i genomgången 2026-12-05). Tom om den inte går att läsa."""
    from .eht_statistik import arskurs
    ak = arskurs(klass, enhet, conn) if klass else None
    return {"F": "förskoleklass", "Förskola": "förskola", "Fritidshem": "fritidshem"}.get(ak, f"åk {ak}" if ak else "")


def _klasser(conn, personer):
    """Årskurserna för eleverna i anmälan, till ärendets rubrik."""
    ids = [p["id"] for p in personer if p["typ"] == "ELEV" and (p.get("del") or "UTSATT") in ("UTSATT", MED)]
    return sorted({_arskurs_text(conn, r[0], r[1]) for r in conn.execute(
        f"SELECT klass, enhet FROM person WHERE klass IS NOT NULL AND id IN ({','.join('?' * len(ids)) or 'NULL'})", ids)} - {""})


def _lagg_deltagare(conn, arende_id, personer, oklara, aktor, rubrik=None):
    """Personerna blir deltagare; namnen som passar flera sparas på ärendet så att en människa väljer rätt person.
    Varje elev får ett eget ärende i samma händelse (service.deltagare_lagg_till, användaren 2026-10-24). Personalen
    läggs till först, så att den följer med till varje elevs ärende; vårdnadshavarna sist, i sitt barns ärende.
    rubrik: varje ärende i händelsen får rubriken med sin elevs årskurs. Returnerar ärendena i händelsen (id)."""
    from .service import handelse_arenden
    ordning = {"PERSONAL": 0, "ELEV": 1, "VARDNADSHAVARE": 2}
    # Den utsatta eleven först (användaren 2026-11-02): eleverna som utsatte någon eller såg det står med i hennes ärende.
    for p in sorted(personer, key=lambda p: (ordning.get(p.get("typ"), 0), (p.get("del") or "UTSATT") != "UTSATT")):
        deltagare_fran_person(conn, arende_id, p["id"], aktor, del_roll=p.get("del"))
    if oklara:
        with conn:
            conn.execute("UPDATE arende SET oklara_namn = ? WHERE id = ?", (json.dumps(oklara, ensure_ascii=False), arende_id))
    ids = [a["id"] for a in handelse_arenden(conn, arende_id)]
    if rubrik:
        _rubrik_med_klass(conn, ids, rubrik)
    return ids


def _rubrik_med_klass(conn, ids, rubrik):
    """Varje ärende i händelsen får rubriken med sin elevs årskurs ("Anmälan om kränkande behandling, åk 8")."""
    with conn:
        for aid in ids:
            kl = conn.execute("SELECT d.enhet, d.klass_enhet FROM arende_deltagare d "
                              "WHERE d.arende_id = ? AND d.roll = 'ELEV' AND COALESCE(d.del_roll, 'UTSATT') IN ('UTSATT', 'MED') "
                              "ORDER BY COALESCE(d.del_roll, 'UTSATT') = 'MED', d.id LIMIT 1", (aid,)).fetchone()
            ak = _arskurs_text(conn, kl[0], kl[1]) if kl else ""
            conn.execute("UPDATE arende SET rubrik = ? WHERE id = ?", (rubrik + (f", {ak}" if ak else ""), aid))


def anmal_delar_okanda(conn, aid):
    """Personerna i händelsen vars del ingen har sagt: eleverna som är MED, och personalen som anmälan lade till utan
    del. AI-stödet får dem med id när det sorterar anmälan (eht_ai.sortera_anmalan, anmal_delar)."""
    from .service import handelse_arenden
    ids = [a["id"] for a in handelse_arenden(conn, aid)] or [aid]
    return [dict(r) for r in conn.execute(
        "SELECT d.id, d.roll, d.namn, d.enhet AS klass FROM arende_deltagare d "
        "WHERE d.arende_id IN (%s) AND ((d.roll = 'ELEV' AND d.del_roll = 'MED') "
        "OR (d.roll = 'PERSONAL' AND d.del_roll IS NULL AND d.tillagd_av IS NULL)) ORDER BY d.id" % ",".join("?" * len(ids)), ids)]


def anmal_delar(conn, aid, svar, aktor=("AI", None)):
    """AI-stödets del för varje person som anmal_delar_okanda gav (användaren 2026-11-02: delen ska lösas automatiskt,
    inte av anmälaren). svar: [{"id": deltagarens id, "del": UTSATT, UTOVARE, ANNAN eller OKANT}]. OKANT lämnar personen
    som MED: då står hen bara med i ärendet. Varje elev som blev utsatt får ett eget ärende i samma händelse; bråkade
    två elever med varandra är båda utsatta (användaren: "om två bråkar kommer båda att anse sig utsatta"). Returnerar
    antalet ändrade personer."""
    from .service import handelse_arenden, elev_till_eget_arende
    from .db import logg
    okanda = {d["id"]: d for d in anmal_delar_okanda(conn, aid)}
    n = 0
    with conn:
        for x in svar if isinstance(svar, list) else []:
            d = okanda.get(x.get("id") if isinstance(x, dict) and isinstance(x.get("id"), int) else None)
            ny = x.get("del") if d else None
            if ny not in DEL_ROLLER or (d["roll"] == "PERSONAL" and ny == "UTSATT"):
                continue
            conn.execute("UPDATE arende_deltagare SET del_roll = ? WHERE id = ?", (ny, d["id"]))
            logg(conn, aktor[0], "UPDATE", "arende_deltagare", d["id"], fore=json.dumps({"del_roll": None if d["roll"] == "PERSONAL" else MED}),
                 efter=json.dumps({"del_roll": ny}), orsak="AI-stödet läste anmälan", kanal="arende_deltagare", aktor_id=aktor[1])
            okanda.pop(d["id"])
            n += 1
    if not n:
        return 0
    # Ett ärende per utsatt elev (sekretess, användaren 2026-10-24). Eleverna vars del är okänd står kvar.
    ids = [a["id"] for a in handelse_arenden(conn, aid)] or [aid]
    for a_id in list(ids):
        utsatta = conn.execute("SELECT id, person_id FROM arende_deltagare WHERE arende_id = ? AND roll = 'ELEV' "
                               "AND COALESCE(del_roll, 'UTSATT') = 'UTSATT' ORDER BY id", (a_id,)).fetchall()
        ids += [elev_till_eget_arende(conn, a_id, e, aktor) for e in utsatta[1:]]
    nu_rubrik = conn.execute("SELECT rubrik FROM arende WHERE id = ?", (aid,)).fetchone()[0]
    rubrik = max((r for r in set(ANMAL_RUBRIK.values()) if nu_rubrik.startswith(r)), key=len, default=None)
    if rubrik:
        _rubrik_med_klass(conn, ids, rubrik)
    return n


def handelse_inblandade(conn, aid):
    """Eleverna och personalen i hela händelsen, med sin del (användaren 2026-11-02: "Vilka är inblandade?" visade bara
    ärendets egen elev, fast två elever knuffade). En person en gång, den utsatta eleven först. Varje rad: id (en av
    personens rader i arende_deltagare), ids (alla), roll, namn, klass, del_roll, person_id, arende_id."""
    from .service import handelse_arenden
    handelse = [a["id"] for a in handelse_arenden(conn, aid)] or [aid]
    ut, sett = [], {}
    for d in conn.execute(
            f"SELECT d.id, d.arende_id, d.roll, d.namn, d.enhet AS klass, d.del_roll, d.person_id "
            f"FROM arende_deltagare d WHERE d.roll IN ('ELEV', 'PERSONAL') "
            f"AND d.arende_id IN ({','.join('?' * len(handelse))}) ORDER BY d.arende_id = ? DESC, d.id",
            (*handelse, aid)):
        nyckel = ("p", d["person_id"]) if d["person_id"] else ("n", d["roll"], d["namn"])
        if nyckel in sett:
            sett[nyckel]["ids"].append(d["id"])
            continue
        rad = {**dict(d), "ids": [d["id"]]}
        if d["roll"] == "ELEV" and d["arende_id"] != aid:
            rad["del_roll"] = MED  # delen gäller i elevens eget ärende, inte här (genomgång 2026-12-05, G7)
        sett[nyckel] = rad
        ut.append(rad)
    ordning = {"UTSATT": 0, "MED": 0, "UTOVARE": 1, "ANNAN": 2}
    return sorted(ut, key=lambda d: (d["roll"] != "ELEV", ordning.get(d["del_roll"] or "UTSATT", 0) if d["roll"] == "ELEV"
                                     else ordning.get(d["del_roll"] or "ANNAN", 2)))


def inblandade_lista(conn, aid, typ=None):
    """De inblandade i händelsen (handelse_inblandade): eleverna, och personalen som har en del i det som hände. Med
    delen i text (del_text). Fältet Vilka är inblandade? visar dem (användaren 2026-11-02)."""
    from .service import del_text
    return [{**d, "del_text": del_text(d["del_roll"], typ) if d["roll"] == "ELEV" else
             {"UTOVARE": "Utsatte en elev", "ANNAN": "Såg det eller var med"}.get(d["del_roll"], "Personal")}
            for d in handelse_inblandade(conn, aid) if d["roll"] == "ELEV" or d["del_roll"]]


def _klass(text):
    """Klassen som den skrivs i registret: "klass 8b" -> "8B". Tom om ingen."""
    import re
    m = re.search(r"\b(\d{1,2})\s*([a-zåäö]{1,3})?\b", (text or "").lower())
    return (m.group(1) + (m.group(2) or "")).upper() if m else ""


def matcha_namn(conn, namn, roll, klass, kalla):
    """Personerna i registret som ett namn ur en anmälan kan vara (användaren 2026-10-24: AI-stödet ska "matcha de
    inblandade personerna mot rätt elev/personal"). namn står som det skrevs, till exempel "Anton B" eller "Lisa".
    Första ordet är ett förnamn; ett ord till är ett efternamn eller dess första bokstav. klass ("8B") gör urvalet
    mindre. Namnet måste stå i kalla (anmälarens ord), så att AI-stödet inte kan hitta på någon. Returnerar id:n."""
    import re
    ord_ = re.findall(r"[^\W\d_]+", (namn or "").lower())
    if not ord_ or len(ord_[0]) < 2:
        return []
    ordet_i_texten = set(_ord(kalla)) | {o[:-1] for o in _ord(kalla) if len(o) > 3 and o.endswith("s")}
    if ord_[0] not in ordet_i_texten:
        return []
    typer = (roll,) if roll in ("ELEV", "PERSONAL", "VARDNADSHAVARE") else ("ELEV", "PERSONAL", "VARDNADSHAVARE")
    kl = _klass(klass)
    ut = []
    for p in conn.execute(f"SELECT id, namn, fornamn, efternamn, typ, klass FROM person WHERE aktiv = 1 AND typ IN "
                          f"({','.join('?' * len(typer))})", typer):
        f, e = _namndelar(p)
        if ord_[0] not in f:
            continue
        if not all(o in e or o in f or (len(o) == 1 and any(x.startswith(o) for x in e)) for o in ord_[1:]):
            continue
        if kl and p["typ"] == "ELEV" and (p["klass"] or "").upper() != kl:
            continue
        ut.append(p["id"])
    return ut


def okopplade_personer(conn, aid, personer, kalla):
    """Personer som AI-stödet läste ut ur anmälan men som inte matchade någon i registret (beslut av användaren
    2026-12-16). Namnets första ord måste stå i källtexten så att AI inte kan hitta på namn. Personer som redan är
    deltagare i händelsen filtreras bort."""
    import re
    from .service import handelse_arenden
    handelse = [a["id"] for a in handelse_arenden(conn, aid)] or [aid]
    q = ",".join("?" * len(handelse))
    redan_namn = {str(r[0] or "").strip().lower() for r in conn.execute(
        f"SELECT namn FROM arende_deltagare WHERE arende_id IN ({q})", handelse)}
    ordet_i_texten = set(_ord(kalla)) | {o[:-1] for o in _ord(kalla) if len(o) > 3 and o.endswith("s")}
    ut, sedda = [], set()
    for x in personer or []:
        if not isinstance(x, dict):
            continue
        namn = " ".join(str(x.get("namn") or "").split())[:80]
        ord_ = re.findall(r"[^\W\d_]+", namn.lower())
        if not ord_ or len(ord_[0]) < 2 or ord_[0] not in ordet_i_texten:
            continue
        roll = x.get("roll") if x.get("roll") in ("ELEV", "PERSONAL", "VARDNADSHAVARE", "ANNAN") else "ANNAN"
        klass = _klass(str(x.get("klass") or "")[:20])
        if matcha_namn(conn, namn, roll, klass, kalla):
            continue  # redan kopplad eller ligger under oklara_namn
        nyckel = namn.lower()
        if nyckel in redan_namn or nyckel in sedda:
            continue
        sedda.add(nyckel)
        ut.append({
            "namn": namn,
            "roll": roll,
            "klass": klass,
            "del": x.get("del") if x.get("del") in DEL_ROLLER else "ANNAN",
        })
    return ut


def anmal_koppla_personer(conn, aid, personer, kalla, aktor=("AI", "AI")):
    """Personerna som AI-stödet läste ut ur anmälan ({"namn", "roll", "klass"}) blir deltagare när namnet passar precis
    en person i registret. Passar det flera blir det ett oklart namn, som en människa väljer. Bara så länge ingen har
    börjat arbeta i händelsen (inga uppgifter): sedan bestämmer människorna vilka som är med.
    Returnerar [{"namn": namnet i registret, "som": som det stod}] för dem som kopplades."""
    from .service import handelse_arenden
    handelse = [a["id"] for a in handelse_arenden(conn, aid)]
    q = ",".join("?" * len(handelse))
    if conn.execute(f"SELECT 1 FROM arende_uppgift WHERE arende_id IN ({q})", handelse).fetchone() or conn.execute(
            f"SELECT 1 FROM arende WHERE id IN ({q}) AND status != 'OPPEN'", handelse).fetchone():
        return []
    med = {r[0] for r in conn.execute(f"SELECT person_id FROM arende_deltagare WHERE arende_id IN ({q}) AND person_id IS NOT NULL",
                                      handelse)}
    sakra, oklara, kopplade = {}, [], []
    for x in personer or []:
        if not isinstance(x, dict):
            continue
        ids = matcha_namn(conn, str(x.get("namn") or "")[:80], x.get("roll"), str(x.get("klass") or "")[:20], kalla)
        if not ids or med & set(ids):
            continue
        if len(ids) == 1:
            if ids[0] not in sakra:
                p = conn.execute("SELECT id, namn, typ, klass FROM person WHERE id = ?", (ids[0],)).fetchone()
                sakra[ids[0]] = {**dict(p), "del": x.get("del") if x.get("del") in DEL_ROLLER else None}
                kopplade.append({"namn": p["namn"] + (f" ({p['klass']})" if p["klass"] else ""), "som": str(x.get("namn"))[:80]})
        elif not any(set(o["kandidater"]) == set(ids) for o in oklara):
            oklara.append({"text": str(x.get("namn"))[:80], "kandidater": sorted(ids)})
    oklara = [o for o in oklara if not set(o["kandidater"]) & sakra.keys()]
    if not sakra and not oklara:
        return []
    forut = json.loads(conn.execute("SELECT oklara_namn FROM arende WHERE id = ?", (aid,)).fetchone()[0] or "[]")
    # Rubriken får elevens årskurs, som när anmälan kom in ("Anmälan om kränkande behandling, åk 8").
    nu_rubrik = conn.execute("SELECT rubrik FROM arende WHERE id = ?", (aid,)).fetchone()[0]
    rubrik = max((r for r in set(ANMAL_RUBRIK.values()) if nu_rubrik.startswith(r)), key=len, default=None)
    _lagg_deltagare(conn, aid, list(sakra.values()), forut + oklara, aktor, rubrik=rubrik)
    return kopplade


# --- Anmälan utan konto (användaren 2026-10-21): personal, elever och vårdnadshavare anmäler på webben ---------------
# Vad en anmälan kan gälla (användaren 2026-10-24: "många trovärdiga saker det kan gälla och även en övrigt").
# (nyckel, text i formuläret, ärendets typ, ärendets rubrik). Rubriken har inga namn. Grupperna är rubriker i formuläret.
ANMAL_GRUPPER = (
    ("Kränkning, hot och våld", (
        ("KRANKNING", "En elev har blivit kränkt, mobbad eller illa behandlad", "KRANKNING", "Anmälan om kränkande behandling"),
        ("NATKRANKNING", "Kränkning på nätet eller i mobilen, till exempel bilder, hot eller elaka meddelanden", "KRANKNING",
         "Anmälan om kränkning på nätet"),
        ("DISKRIMINERING", "Diskriminering, till exempel för kön, ursprung, religion, funktionsnedsättning eller sexuell läggning",
         "KRANKNING", "Anmälan om diskriminering"),
        ("HOT_VALD", "Hot eller våld mot en elev", "KRANKNING", "Anmälan om hot eller våld"),
        ("UTPRESSNING", "Utpressning eller rån, till exempel att en elev tvingas lämna ifrån sig pengar eller saker",
         "KRANKNING", "Anmälan om utpressning eller rån"),
        ("SEXUELLT", "Sexuella trakasserier eller sexuella övergrepp", "KRANKNING", "Anmälan om sexuella trakasserier eller övergrepp"),
        ("VUXEN", "En vuxen i skolan har kränkt en elev", "KRANKNING", "Anmälan om kränkning från en vuxen i skolan"),
    )),
    ("Oro för en elev", (
        ("FRANVARO", "Oro för en elevs frånvaro", "FRANVARO", "Anmälan om oro för frånvaro"),
        ("PSYKISK", "Oro för en elevs psykiska hälsa, till exempel nedstämdhet, ångest eller ätstörning", "ELEVHALSA",
         "Anmälan om oro för psykisk ohälsa"),
        ("SJALVSKADA", "Oro för självskada eller självmordstankar", "ELEVHALSA", "Anmälan om oro för självskada"),
        ("ALKOHOL_DROGER", "Oro för att en elev använder alkohol, narkotika eller andra droger", "ELEVHALSA",
         "Anmälan om oro för alkohol eller droger"),
        ("HEMMET", "Oro för hur en elev har det hemma, till exempel våld eller att eleven inte får det hen behöver",
         "ELEVHALSA", "Anmälan om oro för hemförhållanden"),
        ("HEDER", "Oro för hedersrelaterat våld eller förtryck", "ELEVHALSA", "Anmälan om oro för hedersrelaterat våld"),
        ("KRIMINALITET", "Oro för att en elev dras in i kriminalitet eller gäng", "ELEVHALSA", "Anmälan om oro för kriminalitet"),
        ("EXTREMISM", "Oro för våldsbejakande extremism", "ELEVHALSA", "Anmälan om oro för våldsbejakande extremism"),
        ("STOD", "En elev behöver mer stöd i skolarbetet", "ELEVHALSA", "Anmälan om behov av stöd"),
        ("ELEVHALSA", "Annan oro för en elev", "ELEVHALSA", "Anmälan om oro för en elev"),
    )),
    ("Annat som har hänt", (
        # Olycka eller tillbud som personal anmäler via /lamna-in?val=elev (beslut av användaren 2026-11-23):
        # sorteras till diariets OLYCKA utan tvångsmässigt elevärendegolv (OSL 23:2 st.2).
        ("OLYCKA", "Olycka eller tillbud som hänt en elev", "OLYCKA", "Anmälan om olycka eller tillbud"),
        # Skadegörelse är inte elevhälsans (användaren 2026-10-24 kväll): anmäls till registratorn.
        ("OVRIGT", "Något annat (skriv själv vad det gäller)", "ELEVHALSA", "Anmälan till elevhälsan"),
    )),
)
ANMAL_TYPER = {k: t for _, rader in ANMAL_GRUPPER for k, t, _, _ in rader}
ANMAL_ARENDETYP = {k: typ for _, rader in ANMAL_GRUPPER for k, _, typ, _ in rader}
ANMAL_RUBRIK = {k: r for _, rader in ANMAL_GRUPPER for k, _, _, r in rader}
# Kategorier som personalen kan välja i vägen Oro för barn eller elev (/lamna-in?val=oro).
ORO_KATEGORIER = tuple((k, t) for k, t, _, _ in ANMAL_GRUPPER[1][1])
ORO_KATEGORI_KODER = {k for k, _ in ORO_KATEGORIER}
ANMAL_HUR = tuple(k for k, typ in ANMAL_ARENDETYP.items() if typ == "KRANKNING")
# Sorterna där skolans personal också måste göra en orosanmälan till socialtjänsten om ett barn kan fara illa.
ANMAL_OROSANMALAN = ("SJALVSKADA", "HEMMET", "HEDER", "SEXUELLT", "ALKOHOL_DROGER", "KRIMINALITET", "EXTREMISM")
# Frivilliga frågor i anmälan (användaren 2026-10-26): det AI-stödet behöver för att fylla i formulären.
ANMAL_HUR = ("Jag såg det själv", "En elev berättade", "Någon annan berättade")
# Användaren 2026-10-26: anmälan säger alltid om kränkningen har upphört. Har den det behövs ingen uppföljning.
ANMAL_LOST = ("Ja, det har upphört", "Nej, det behöver följas upp", "Vet inte")
UPPHORT = ANMAL_LOST[0]
# Användaren 2026-11-01: anmälaren avgör om kränkningen är allvarlig eller upprepad (skollagen 6 kap. 10 §; förarbetena:
# "det är den personal som får kännedom om uppgifterna som avgör"), med hjälptexten _allvar_hjalp.html. En enstaka
# kränkning hanterar anmälaren själv (eht_vanlig). (nyckel, texten i formuläret, eht_mallar.ALLVAR eller tomt).
ANMAL_ALLVAR = (
    ("ENSTAKA", "En enstaka kränkning som jag hanterar själv", "Eleven upplever sig kränkt"),
    ("ALLVARLIG", "En allvarlig kränkning", "Allvarlig kränkning"),
    ("UPPREPAD", "En upprepad kränkning: det har hänt fler gånger", "Upprepad kränkning"),
    ("PERSONAL", "Någon i personalen har kränkt en elev", "Kränkning av någon i personalen"),
    ("VET_INTE", "Jag är osäker: elevhälsan och rektorn får bedöma", ""),
    ("ANNAT", "Inte en kränkning: oro för en elev, en olycka eller något annat", ""),
)
ANMAL_ALLVAR_VAL = {k: (t, a) for k, t, a in ANMAL_ALLVAR}
# Grunderna i formuläret Kränkning (beslut av användaren 2026-11-23, skollagen 6 kap. 10 § 2–3 st., Lag 2026:1096):
# (nyckel, rubrik, lagrum, definition). ENSTAKA kom tillbaka 2026-12-22 (D1, docs/plan/2026-12-22_granskning_design.md):
# den sparas utan meddelande, så att en upprepning syns. Övriga värden i ANMAL_ALLVAR behålls i ANMAL_ALLVAR_VAL för
# bakåtkompatibilitet (t.ex. Olycksfall med ANNAT samt befintliga ärenden och utkast).
ANMAL_ALLVAR_KRANKNING = (
    (
        "ALLVARLIG",
        "Allvarlig kränkande behandling, allvarliga trakasserier eller allvarliga sexuella trakasserier",
        "skollagen 6 kap. 10 § 2 st.",
        "En allvarlig händelse mot en elev — till exempel våld, hot, stöld, sexuella trakasserier, allvarliga trakasserier med koppling till en diskrimineringsgrund, flera elever mot en eller när eleven har särskilt svårt att skydda sig.",
    ),
    (
        "UPPREPAD",
        "Upprepad kränkande behandling, upprepade trakasserier eller upprepade sexuella trakasserier",
        "skollagen 6 kap. 10 § 2 st.",
        "Eleven anser sig utsatt vid fler än ett tillfälle — till exempel återkommande öknamn, knuffar, elaka meddelanden, trakasserier eller utfrysning.",
    ),
    (
        "PERSONAL",
        "Kränkande behandling, trakasserier eller sexuella trakasserier av någon i personalen",
        "skollagen 6 kap. 10 § 3 st.",
        "En elev anser sig ha blivit utsatt av någon som arbetar i verksamheten. Anmälningsplikt gäller alltid, även vid ett enstaka tillfälle.",
    ),
    (
        "ENSTAKA",
        "En enstaka, mindre händelse som jag löser själv",
        "skollagen 6 kap. 10 § 1 st.",
        "Behöver inte anmälas, men sparas. Ingen får ett meddelande. Händer det samma elev igen får du frågan om det är upprepat.",
    ),
)
_ANMAL_SENASTE = {}  # ip -> tidpunkter (i minnet; en omstart nollställer)
_GRANSKA_SENASTE = {}  # epost -> tidpunkter (PT3, högst 30/timme per verifierad e-postadress)
_GRANSKA_LAS = __import__("threading").Lock()
ANMAL_SIDA = [None]  # formuläret, för sidan Lämna in (E1); sätts när rutterna registreras
_KOMPL_SENASTE = {}  # ip -> tidpunkter för /komplettera (i minnet), högst 20 per timme
ANMAL_MAX_FILER = 10  # filer i elevvägen (E2)


def anmal_del_roller(allvar, typ):
    """Delarna i händelsen som går att välja för en person på ärendets sida (användaren 2026-11-02). Personalen är aldrig
    den utsatta i ett elevärende."""
    if typ == "PERSONAL":
        return (("UTOVARE", "Utsatte en elev"), ("ANNAN", "Såg det eller var med"))
    return (("UTSATT", "Den det gäller" if allvar == "ANNAT" else "Utsatt"), ("UTOVARE", "Utsatte någon"),
            ("ANNAN", "Såg det eller var med"))


def anmal_pa(conn):
    from .skolregister import installning
    return installning(conn, "eht_anmalan") != "av"


def anmal_las(form, idag=None, doman="", epost=None):
    """Läs och pröva formuläret. Returnerar (v, fel, falt).

    Användaren 2026-10-24: "väldigt få anmäler något om det ser avancerat och svårt ut". Användaren 2026-10-26:
    formuläret finns bara på intranätet för personalen. Vem är du? är bara e-postadressen (fornamn.efternamn@...);
    namnet hittar koden (anmal_namn). Anmälan säger alltid om kränkningen har upphört: har den det behövs ingen
    uppföljning, annars väljer anmälaren en dag för uppföljningen. Allt annat (sort, elever, när, var, hur) sorterar
    AI-stödet efteråt (eht_ai.sortera_anmalan). Användaren 2026-11-01: anmälaren väljer vad det är (ANMAL_ALLVAR).
    doman: bara adresser på domänen (inställningen eht_anmal_doman). epost: den verifierade adressen (eht_utkast)."""
    from datetime import date as _date
    from .service import _epost_adress
    v = {k: " ".join(str(form.get(k) or "").split()) for k in ("epost", "hur", "lost", "uppfoljning", "allvar")}
    sf = str(form.get("sort_forval") or "").strip()
    v["sort_forval"] = sf if sf in ("OLYCKA", "ORO") else ""
    oro_typ = str(form.get("oro_typ") or "").strip()
    v["oro_typ"] = oro_typ if v["sort_forval"] == "ORO" and oro_typ in ORO_KATEGORI_KODER else ""
    if v["sort_forval"] in ("OLYCKA", "ORO"):
        v["allvar"] = v["allvar"] or "ANNAT"
        v["lost"] = v["lost"] or UPPHORT
    if epost:
        v["epost"] = epost
    v["vad"] = str(form.get("vad") or "").strip()
    v["samtal"] = str(form.get("samtal") or "").strip()
    v["hur"] = v["hur"] if v["hur"] in ANMAL_HUR else ""
    v["lost"] = v["lost"] if v["lost"] in ANMAL_LOST else ""
    v["roll"] = "Personal"
    idag = idag or _nu().date()
    if form.get("webbplats"):  # syns inte för människor; bara robotar fyller i det
        return v, "Anmälan kunde inte skickas.", "vad"
    if not v["vad"]:
        return v, "Berätta vad som har hänt. Några meningar räcker.", "vad"
    if len(v["vad"]) < 10:
        return v, "Skriv lite mer om vad som har hänt (minst 10 tecken).", "vad"
    if v["allvar"] not in ANMAL_ALLVAR_VAL:
        return v, "Välj vad det är.", "allvar"
    if not v["lost"]:
        return v, "Svara om det har upphört.", "lost"
    if v["lost"] == UPPHORT:
        v["uppfoljning"] = ""
    else:
        try:
            dag = _date.fromisoformat(v["uppfoljning"])
        except ValueError:
            return v, "Välj vilken dag du följer upp.", "uppfoljning"
        if not idag < dag <= idag + timedelta(days=120):
            return v, "Välj en dag efter i dag och inom fyra månader.", "uppfoljning"
    if len(v["epost"]) > 200 or _epost_adress(v["epost"]) != v["epost"]:
        return v, "Skriv din e-postadress på jobbet, till exempel fornamn.efternamn@skolan.se.", "epost"
    v["epost"] = v["epost"].lower()
    if doman and v["epost"].rpartition("@")[2] != doman.lower():
        return v, f"Använd din e-postadress på jobbet, den som slutar på @{doman}.", "epost"
    for k, gr in (("vad", 8000), ("samtal", 4000)):
        if len(v[k]) > gr:
            return v, "Texten är för lång.", k
    return v, None, None


def anmal_namn(conn, epost):
    """Anmälarens namn: personen i skolans register (eller användaren) med e-postadressen, annars ur adressen
    (fornamn.efternamn@ blir Fornamn Efternamn). Koden gör det, inte AI-stödet: det blir alltid samma svar."""
    for sql in ("SELECT namn FROM person WHERE lower(epost) = ? AND aktiv = 1", "SELECT namn FROM anvandare WHERE lower(epost) = ?"):
        r = conn.execute(sql, (epost.lower(),)).fetchone()
        if r and r[0]:
            return r[0]
    lokal = re.sub(r"\d+", "", epost.split("@")[0])
    delar = [d for d in re.split(r"[._]+", lokal) if d]
    return " ".join("-".join(x[:1].upper() + x[1:] for x in d.split("-") if x) for d in delar) or epost


def anmal_doman_krav(conn):
    """Domänen som anmälarens e-postadress måste ha (inställningen eht_anmal_doman, användaren 2026-11-01), eller
    tomt: alla adresser godtas."""
    from .skolregister import installning
    return (installning(conn, "eht_anmal_doman") or "").strip().lstrip("@").lower()


def _anmal_doman(conn):
    """Skolans e-postdomän, för exemplet i formuläret (domänen som krävs, annars huvudmannens e-post)."""
    from .skolregister import installning
    return anmal_doman_krav(conn) or (installning(conn, "huvudman_epost") or "").partition("@")[2] or "skolan.se"


def anmal_kvitto(conn, aid, v):
    """Kvittot till anmälaren (användaren 2026-10-26): alltid ärendets nummer, så att det är lätt att hänvisa till.
    Har det inte upphört står den planerade uppföljningen i kvittot, med länken där anmälaren svarar
    (eht_komplettera.skapa_uppfoljning). Inga namn eller detaljer om händelsen i mejlet. Returnerar (mejlat, nummer)."""
    from . import eht_komplettera
    nummer = eht_komplettera.nummer(conn, aid)
    rad = (f"Ärendets nummer: {nummer[0]}" if len(nummer) == 1 else
           f"Anmälan gäller {len(nummer)} elever, och varje elev har ett eget ärende. Ärendenas nummer: {', '.join(nummer)}")
    if v["lost"] == UPPHORT:
        uppf = "Du skrev att det har upphört. Då behövs ingen uppföljning från dig."
    else:
        token = eht_komplettera.skapa_uppfoljning(conn, aid, v["uppfoljning"])
        uppf = (f"Du följer upp {v['uppfoljning']}. Svara då på en fråga: {eht_komplettera.UPPF_FRAGA.lower()} Du får en "
                f"påminnelse dagen innan. Svara med den här länken (den går också att använda tidigare, en gång):\n\n"
                f"{_lank('/komplettera/' + token)}" if token else "")
    if v.get("allvar") == "ENSTAKA":  # eht_vanlig (användaren 2026-11-01)
        inled = ("Tack. Din anmälan är registrerad. Du hanterar en enstaka kränkning själv, och ingen i elevhälsan "
                 "behöver granska den.")
        slut = ("Saknas något får du ett mejl med en länk. När det har upphört sparas anmälan hos elevhälsan och "
                "ärendet avslutas. Blir det allvarligt eller upprepat får rektorn och elevhälsan veta.")
    else:
        inled, slut = "Tack. Din anmälan har kommit in till elevhälsan och rektorn.", "Elevhälsan hör av sig om de behöver veta mer."
    fel = _mejla(v["epost"], f"Kvitto: din anmälan har nummer {nummer[0]}",
                 f"{inled}\n\n{rad}\n\nHänvisa till numret om du kontaktar elevhälsan om anmälan.\n\n{uppf}\n\n{slut} "
                 "Svara inte på det här mejlet.", "Kvitto på anmälan")
    return fel is None, nummer


def anmal_filer(conn, store, aid, filer, v, nu=None):
    """Filerna som anmälaren bifogade (E2, docs/plan/2026-11-19_en_sida_samtal_notiser.md) blir inkomna handlingar i
    ärendet, med ärendets process och sekretess, och länkas in i händelsens andra ärenden (som en komplettering).
    Returnerar handlingarnas id."""
    from .db import logg
    from .intake import ingest
    from .service import arv_fran_arendet, fts_uppdatera, handling_koppla, handelse_arenden
    nu = nu or _nu()
    # Samma avsändare som anmälan (anmal_skapa): namnet ur e-postadressen.
    v = {**v, "roll": "Personal", "namn": v.get("namn") or anmal_namn(conn, v["epost"])}
    ids = [aid] + [a["id"] for a in handelse_arenden(conn, aid) if a["id"] != aid]
    ut = []
    for f in filer:
        hid = ingest(conn, store, f["data"], f["filnamn"], f["mime"], aktor=("SYSTEM", None), kanal="PERSONALPORTAL")
        # Inga namn i diariets rad: filnamnet kan ha elevens namn. Upprättad av personal i tjänst (2 kap. 10–11 §§ TF,
        # beslut av användaren 2026-11-23).
        besk = "Fil bifogad till en anmälan"
        with conn:
            conn.execute("UPDATE handling SET riktning = 'UPPRATTAD', upprattad_at = ?, inkom_at = NULL, "
                         "beskrivning = ?, avsandare = NULL, upprattad_av = ?, datum_osaker = 0 WHERE id = ?",
                         (nu.isoformat(timespec="seconds"), besk, anmalare_text(v), hid))
            fts_uppdatera(conn, hid, besk)
            logg(conn, "SYSTEM", "UPDATE", "handling", hid, efter=json.dumps({"riktning": "UPPRATTAD", "beskrivning": besk},
                 ensure_ascii=False), orsak="Fil bifogad till anmälan via Personalportalen", kanal="PERSONALPORTAL")
        handling_koppla(conn, hid, ids[0])
        arv_fran_arendet(conn, hid, ids[0])
        with conn:
            for a in ids[1:]:
                conn.execute("INSERT OR IGNORE INTO handling_lank (handling_id, arende_id, lankad_at) VALUES (?, ?, ?)",
                             (hid, a, nu.isoformat(timespec="seconds")))
        ut.append(hid)
    return ut


def anmal_markdown(v, nu, valda=()):
    """Handlingen är det som lämnades in: anmälarens metadata, berörda personer valda i formuläret (PT1,
    beslut av användaren 2026-12-04: 27 § FL, 3 § arkivlagen, 6 kap. 10 § SL) och anmälarens egna ord, ordagrant.
    AI-stödets sortering står i ärendet, inte här."""
    rad = lambda e, x: f"**{e}:** {x}  \n" if x else ""  # noqa: E731
    # För olycka och ANNAT används en neutral rubrik så att AI:ns sekretessbedömning inte leds fel av "elevhälsan".
    if v.get("sort_forval") == "OLYCKA":
        titel = "Anmälan om olycka eller tillbud"
    elif v.get("sort_forval") == "ORO":
        titel = "Anmälan om oro för barn eller elev"
    elif v.get("allvar") == "ANNAT":
        titel = "Anmälan från personal"
    else:
        titel = "Anmälan till elevhälsan"
    person_rader = []
    for p in (valda or ()):
        namn = " ".join(str(p.get("namn") or "").split())
        if not namn:
            continue
        roll_etikett = "elev" if p.get("typ") == "ELEV" else ("personal" if p.get("typ") == "PERSONAL" else "")
        extra = p.get("klass") if p.get("typ") == "ELEV" else p.get("titel")
        detaljer = ", ".join(x for x in (roll_etikett, extra) if x)
        person_rader.append(f"- {namn}" + (f" ({detaljer})" if detaljer else ""))
    # Personerna som valdes ur registret står sist, som en egen bilaga (plan 2026-12-11_nyckelstatus_och_namngivna_elever,
    # D1). Stora organisationer lägger namn och hemliga uppgifter i en bilaga (domstolarnas partsbilaga, Eslöv: hemliga
    # punkter sist), så att resten lättare kan lämnas ut. Personalen ska inte behöva skriva på ett särskilt sätt: det
    # gör anmälan svårare (användaren 2026-10-24). Maskningen vid en begäran föreslås av AI-stödet.
    person_del = ("\n## Bilaga: berörda personer\n\n" + "\n".join(person_rader) + "\n") if person_rader else ""
    return (f"# {titel}\n\nSkickades in via Personalportalen {nu.strftime('%Y-%m-%d %H.%M')}.\n\n"
            + rad("Anmäld av", (v.get("namn") or "Utan namn") + f" ({v['roll'].lower()})") + rad("E-post", v.get("epost"))
            + f"\n## Anmälarens egna ord\n\n{anmal_text(v)}\n"
            + person_del)


def anmalare_text(v):
    """Avsändaren i diariet för det som anmälaren skickar: namnet (ur adressen), annars adressen. Ingen roll efter."""
    return " ".join(str(v.get("anmalare") or v.get("namn") or "").split()) or v.get("epost") or "Anmälaren"


def anmal_text(v):
    """Anmälarens ord med svaren på frågorna (användaren 2026-10-26). Det är det AI-stödet läser."""
    oro_rad = (f"\n\nVad oron gäller: {ANMAL_TYPER[v['oro_typ']]}"
               if v.get("sort_forval") == "ORO" and v.get("oro_typ") in ANMAL_TYPER else "")
    return (v["vad"] + oro_rad
            + (f"\n\nHur anmälaren fick veta det: {v['hur']}" if v.get("hur") else "")
            + (f"\n\nSamtal med eleverna: {v['samtal']}" if v.get("samtal") else "")
            + (f"\n\nAnmälarens bedömning: {ANMAL_ALLVAR_VAL[v['allvar']][0]}" if v.get("allvar") in ANMAL_ALLVAR_VAL else "")
            + (f"\n\nHar det upphört: {v['lost']}" if v.get("lost") else "")
            + (f"\n\nUppföljning med anmälaren planerad: {v['uppfoljning']}" if v.get("uppfoljning") else ""))



def anmal_skapa(conn, store, v, nu=None, valda=()):
    """Anmälan blir en inkommen handling i ett nytt elevärende utan ansvarig, först som en anmälan till elevhälsan.
    Elever och personal vars hela namn står i texten blir deltagare (hitta_personer), och varje elev får ett eget
    ärende i samma händelse; anmälan länkas in i vart och ett. Elevhälsan och rektorn får ett meddelande. Sedan sorterar
    AI-stödet anmälan (eht_ai.sortera_anmalan): sorten blir ärendets typ, och det första formuläret fylls i.
    valda: elever och personal som anmälaren valde ur registret (person.id, användaren 2026-11-01). En enstaka
    kränkning (ANMAL_ALLVAR ENSTAKA) hanterar anmälaren själv: då får elevhälsan och rektorn inget meddelande
    (eht_vanlig). Returnerar (arende_id, arende_nr)."""
    from .intake import ingest
    from .service import arende_skapa, handling_koppla, pdf_fran_markdown, fts_uppdatera
    from .db import logg
    nu = nu or _nu()
    v = {**v, "roll": "Personal", "namn": v.get("namn") or anmal_namn(conn, v["epost"])}
    ar_olycka = v.get("sort_forval") == "OLYCKA"
    ar_oro = v.get("sort_forval") == "ORO"
    oro_nyckel = v.get("oro_typ") if ar_oro and v.get("oro_typ") in ANMAL_ARENDETYP else "ELEVHALSA"
    rubrik = ANMAL_RUBRIK["OLYCKA"] if ar_olycka else (ANMAL_RUBRIK[oro_nyckel] if ar_oro else ANMAL_RUBRIK["OVRIGT"])
    arende_typ = ANMAL_ARENDETYP["OLYCKA"] if ar_olycka else (ANMAL_ARENDETYP[oro_nyckel] if ar_oro else ANMAL_ARENDETYP["OVRIGT"])
    sokt = anmal_text(v) + " " + v["namn"]
    personer, oklara = hitta_personer(conn, sokt)
    # valda: person.id, eller (person.id, delen i händelsen) från personvalet (användaren 2026-11-02).
    delar = dict((int(x[0]), x[1] if x[1] in DEL_ROLLER else None) if isinstance(x, (tuple, list)) else (int(x), None)
                 for x in valda if str(x[0] if isinstance(x, (tuple, list)) else x).isdecimal())
    valda = list(delar)[:20]
    valda_rader = []
    if valda:
        ordning = {pid: i for i, pid in enumerate(valda)}
        valda_rader = sorted(
            [dict(r) for r in conn.execute(
                f"SELECT id, namn, typ, klass, titel FROM person WHERE aktiv = 1 AND typ IN ('ELEV', 'PERSONAL') "
                f"AND COALESCE(skydd, 0) = 0 AND id IN ({','.join('?' * len(valda))})",  # som sökningen (pass 03)
                valda)],
            key=lambda r: ordning.get(r["id"], 999),
        )
        personer = [p for p in personer if p["id"] not in delar] + [{**r, "del": delar[r["id"]]} for r in valda_rader]
    # Flera elever: de står med i samma ärende tills delen är känd (MED). AI-stödet sätter delen när det sorterar
    # anmälan, och varje elev som blev utsatt får då ett eget ärende (anmal_delar, användaren 2026-11-02).
    if sum(1 for p in personer if p["typ"] == "ELEV" and not p.get("del")) > 1:
        personer = [{**p, "del": MED} if p["typ"] == "ELEV" and not p.get("del") else p for p in personer]
    klasser = _klasser(conn, personer)
    hid = ingest(conn, store, pdf_fran_markdown(anmal_markdown(v, nu, valda=valda_rader)), f"anmalan_{nu.strftime('%Y-%m-%d')}.pdf",
                 "application/pdf", aktor=("SYSTEM", None), kanal="PERSONALPORTAL")
    with conn:
        # Inga elevnamn i diariets rader: de står i själva anmälan (PDF:en).
        # Personal i tjänst som anmäler via Personalportalen upprättar en intern handling (2 kap. 10–11 §§ TF,
        # beslut av användaren 2026-11-23): UPPRATTAD med upprattad_av = anmälaren, ingen avsändare.
        conn.execute("UPDATE handling SET riktning = 'UPPRATTAD', upprattad_at = ?, inkom_at = NULL, "
                     "beskrivning = ?, avsandare = NULL, upprattad_av = ?, datum_osaker = 0 WHERE id = ?",
                     (nu.isoformat(timespec="seconds"), rubrik, anmalare_text(v), hid))
        fts_uppdatera(conn, hid, rubrik)
        logg(conn, "SYSTEM", "UPDATE", "handling", hid, efter=json.dumps({"riktning": "UPPRATTAD", "beskrivning": rubrik},
             ensure_ascii=False), orsak="Anmälan via Personalportalen", kanal="PERSONALPORTAL")
    aid = arende_skapa(conn, rubrik + (", " + ", ".join(klasser) if 0 < len(klasser) <= 2 else ""), typ=arende_typ)
    handling_koppla(conn, hid, aid)
    ids = _lagg_deltagare(conn, aid, personer, oklara, ("SYSTEM", None), rubrik=rubrik) if not ar_olycka else [aid]
    # Anmälarens egna ord står kvar ordagrant (original), så att mottagaren kan dubbelkolla AI-stödets sortering.
    # "vad" förifyller det första formuläret tills AI-stödet har sorterat.
    # Anmälarens e-post: kvittot, uppföljningen och frågor med en säker länk (eht_komplettera, 2026-10-26). lost:
    # har det upphört; uppfoljning: dagen anmälaren följer upp (bara om det inte har upphört).
    anm = {"original": anmal_text(v), "roll": v["roll"], "vad": v["vad"], "at": nu.isoformat(timespec="seconds"),
           "epost": v["epost"], "anmalare": v["namn"], "lost": v["lost"], "uppfoljning": v["uppfoljning"]}
    if ar_olycka:
        anm.update({"sort": ANMAL_TYPER["OLYCKA"], "sort_nyckel": "OLYCKA"})
    elif ar_oro and v.get("oro_typ") in ANMAL_TYPER:
        anm.update({"sort": ANMAL_TYPER[oro_nyckel], "sort_nyckel": oro_nyckel})
    # Anmälarens bedömning (användaren 2026-11-01) gäller; AI-stödet ändrar den inte (anmal_sortering_spara).
    val = v.get("allvar") or ""
    anm.update({"allvar_val": val, "spar": "ANMALAREN" if val == "ENSTAKA" else "ELEVHALSAN"})
    if ANMAL_ALLVAR_VAL.get(val, ("", ""))[1]:
        anm.update({"allvar": ANMAL_ALLVAR_VAL[val][1], "allvar_av": "ANMALAREN"})
    with conn:
        conn.executemany("UPDATE arende SET anmalan_data = ? WHERE id = ?", [(json.dumps(anm, ensure_ascii=False), i) for i in ids])
    nr = conn.execute("SELECT arende_nr FROM arende WHERE id = ?", (aid,)).fetchone()[0]
    if not ar_olycka and anm["spar"] != "ANMALAREN":
        anmal_meddela(conn, ids)
    return aid, nr


def anmal_meddela(conn, ids):
    """Elevhälsan och rektorn får notisen om en ny anmälan; elevhälsan också ett mejl (bara länken). ids: händelsens
    ärenden, det första först. För en enstaka kränkning först när den går till elevhälsan (eht_vanlig)."""
    aid = ids[0]
    nr = conn.execute("SELECT arende_nr FROM arende WHERE id = ?", (aid,)).fetchone()[0]
    mottagare = conn.execute("SELECT id, roll, epost FROM anvandare WHERE aktiv = 1 AND roll IN ('EHT', 'BESLUTSFATTARE')").fetchall()
    with conn:
        for m in mottagare:
            for i in ids:
                _notis(conn, m["id"], m["roll"], "eht_ny_anmalan", f"/eht/arenden/{i}")
    flera = f" Den gäller {len(ids)} elever, och varje elev har ett eget ärende." if len(ids) > 1 else ""
    for m in mottagare:
        if m["roll"] != "EHT":
            continue  # rektorn har notisen i diariet; mejl bara om kränkning (användaren 2026-10-24)
        _mejla(m["epost"], f"Ny anmälan: ärende {nr}", f"En anmälan har kommit in via webben.{flera}\n\n"
               f"Ta hand om den i diariet: {_lank(f'/eht/arenden/{aid}')}\n\nInga namn står i det här mejlet.",
               "Ny anmälan")


def anmal_sortering_spara(conn, aid, nyckel, falt, kontroll, aktor=("AI", "AI")):
    """Spara AI-stödets sortering i alla ärenden i händelsen. Sorten blir ärendets typ och rubrik, men bara så länge
    ärendet inte har några uppgifter (ingen har börjat arbeta i det); annars är sorten bara ett förslag på sidan.
    falt: det som AI-stödet fyllde i enligt det första formuläret, och sammanfattning. Inga namn i loggen."""
    from .service import (ELEVARENDE_LAGRUM, ELEVARENDE_TYPER, _lagg_uppgiftsmall, fts_uppdatera,
                          handelse_arenden, person_satta_falt, stockholm_now)
    from .db import logg
    typ, rubrik = ANMAL_ARENDETYP[nyckel], ANMAL_RUBRIK[nyckel]
    sort = falt.pop("sort_text", "") if nyckel == "OVRIGT" else ANMAL_TYPER[nyckel]
    with conn:
        for h in handelse_arenden(conn, aid):
            a = conn.execute("SELECT * FROM arende WHERE id = ?", (h["id"],)).fetchone()
            anm = json.loads(a["anmalan_data"] or "{}")
            egen = anm.get("allvar") if anm.get("allvar_av") == "ANMALAREN" else None
            anm.update({k: x for k, x in falt.items() if x not in (None, "", [])})
            if egen:  # anmälaren avgör om det är allvarligt eller upprepat (användaren 2026-11-01)
                anm["allvar"] = egen
            anm.update({"sort": sort or ANMAL_TYPER[nyckel], "sort_nyckel": nyckel,
                        "sorterad": {"av": "AI", "at": stockholm_now().isoformat(timespec="seconds"), "kontroll": kontroll}})
            conn.execute("UPDATE arende SET anmalan_data = ? WHERE id = ?", (json.dumps(anm, ensure_ascii=False), a["id"]))
            uppg = conn.execute("SELECT COUNT(*) FROM arende_uppgift WHERE arende_id = ?", (a["id"],)).fetchone()[0]
            if a["status"] != "OPPEN" or uppg or a["typ"] == typ and a["rubrik"].startswith(rubrik):
                continue
            bas_rubrik = next((r for r in (ANMAL_RUBRIK["OVRIGT"], ANMAL_RUBRIK["ELEVHALSA"]) if a["rubrik"].startswith(r)), "")
            kl = a["rubrik"][len(bas_rubrik):] if bas_rubrik else ""
            conn.execute("UPDATE arende SET typ = ?, rubrik = ? WHERE id = ?", (typ, rubrik + kl, a["id"]))
            logg(conn, aktor[0], "UPDATE", "arende", a["id"], fore=json.dumps({"typ": a["typ"], "rubrik": a["rubrik"]}, ensure_ascii=False),
                 efter=json.dumps({"typ": typ, "rubrik": rubrik + kl}, ensure_ascii=False), orsak="AI-stödet sorterade anmälan",
                 aktor_id=aktor[1])
            if a["tilldelad_id"]:  # någon har redan tagit ärendet: typens uppgifter kommer nu
                _lagg_uppgiftsmall(conn, a["id"], typ, stockholm_now(), aktor, ansvarig=a["tilldelad_id"])
            for (hid,) in conn.execute("SELECT id FROM handling WHERE arende_id = ? AND kanal IN ('WEBB', 'PERSONALPORTAL') "
                                       "AND riktning IN ('INKOMMEN', 'UPPRATTAD') AND beskrivning IN (?, ?)",
                                       (a["id"], ANMAL_RUBRIK["OVRIGT"], ANMAL_RUBRIK["ELEVHALSA"])).fetchall():
                conn.execute("UPDATE handling SET beskrivning = ? WHERE id = ?", (rubrik, hid))
                fts_uppdatera(conn, hid, rubrik)
                logg(conn, aktor[0], "UPDATE", "handling", hid, efter=json.dumps({"beskrivning": rubrik}, ensure_ascii=False),
                     orsak="AI-stödet sorterade anmälan", aktor_id=aktor[1])
            # Blev ärendet inget elevärende (t.ex. OLYCKA, beslut av användaren 2026-11-23): ta bort det automatiska
            # elevärendegolvet (OSL 23:2 st.2) om ingen människa satt sekretessen, så att innehållet styr sekretessen.
            if typ not in ELEVARENDE_TYPER:
                for hr in conn.execute("SELECT id, sekretess_lagrum FROM handling WHERE arende_id = ? AND gallrad_at IS NULL",
                                       (a["id"],)).fetchall():
                    if "sekretess_lagrum" in person_satta_falt(conn, hr["id"]):
                        continue
                    fore_lr = json.loads(hr["sekretess_lagrum"] or "[]")
                    if fore_lr in ([ELEVARENDE_LAGRUM], ["OSL 23:1"]):
                        conn.execute("UPDATE handling SET sekretess_lagrum = NULL, sekretess_ai_at = NULL WHERE id = ?", (hr["id"],))
                        logg(conn, aktor[0], "UPDATE", "handling", hr["id"],
                             fore=json.dumps({"sekretess_lagrum": fore_lr}), efter=json.dumps({"sekretess_lagrum": []}),
                             orsak="Ärendet sorterades som olycka/tillbud, inte elevärende: sekretess prövas på innehållet",
                             aktor_id=aktor[1])
                conn.execute("UPDATE notis SET lest = 1 WHERE skal = 'eht_ny_anmalan' AND lank = ? AND lest = 0",
                             (f"/eht/arenden/{a['id']}",))


def _avsandare_namn(avsandare):
    """Visningsnamn ur t.ex. 'Sara Lindqvist <sara@example.se>' -> 'Sara Lindqvist'."""
    import re
    s = str(avsandare or "").strip()
    if not s:
        return ""
    namn = re.sub(r"\s*<[^>]+>\s*", "", s).strip().strip('"\'')
    if namn and "@" not in namn:
        return namn[:100]
    return ""


def _anmalan_data_fran_handling(conn, handling_id, text=None):
    """Bygg anmalan_data från en inkommen handling (t.ex. e-post med larm='krankning', beslut av användaren
    2026-12-16). Sätter inte 'epost' för externa avsändare så att interna kompletteringslänkar aldrig skickas ut."""
    h = conn.execute(
        "SELECT id, kanal, avsandare, inkom_at, upprattad_at, beskrivning FROM handling WHERE id = ?",
        (handling_id,),
    ).fetchone()
    if not h:
        return None
    if text is None:
        text = " ".join(r[0] or "" for r in conn.execute(
            "SELECT extraherad_text FROM fil WHERE handling_id = ? AND roll = 'ORIGINAL'", (handling_id,)))
    text = (text or "").strip()
    if not text:
        return None
    avsandare = (h["avsandare"] or "").strip()
    anmalare = _avsandare_namn(avsandare)
    kanal = (h["kanal"] or "MEJL").upper()
    roll = "E-post" if kanal == "MEJL" else "Inkommen handling"
    at = h["inkom_at"] or h["upprattad_at"] or _nu().isoformat(timespec="seconds")
    return {
        "original": text[:12000],
        "kalla": kanal,
        "roll": roll,
        "avsandare": avsandare[:200],
        "anmalare": anmalare,
        "at": str(at)[:19],
        "handling_id": handling_id,
    }


def forbered_anmalan_fran_handling(conn, arende_id):
    """Fyll i anmalan_data från ärendets inkomna handling om den saknas (t.ex. ärenden skapade före 2026-12-16).
    Returnerar True om anmalan_data sparades, annars False."""
    a = conn.execute("SELECT id, typ, status, anmalan_data FROM arende WHERE id = ?", (arende_id,)).fetchone()
    if not a or a["status"] != "OPPEN":
        return False
    if json.loads(a["anmalan_data"] or "{}").get("original"):
        return False
    h = conn.execute(
        "SELECT id FROM handling WHERE arende_id = ? AND riktning = 'INKOMMEN' AND makulerad_at IS NULL "
        "AND gallrad_at IS NULL ORDER BY ai_larm = 'krankning' DESC, id LIMIT 1",
        (arende_id,),
    ).fetchone()
    if not h:
        return False
    anm = _anmalan_data_fran_handling(conn, h["id"])
    if not anm:
        return False
    with conn:
        conn.execute("UPDATE arende SET anmalan_data = ? WHERE id = ?", (json.dumps(anm, ensure_ascii=False), arende_id))
    return True


def elevarende_fran_larm(conn, handling_id):
    """En inkommen handling som AI-stödet märkte med larmet kränkning (agent.py) blir ett elevärende om kränkande
    behandling, utan ansvarig, så att elevhälsan kan ta det direkt (användaren 2026-10-21). Personerna som nämns i
    handlingen blir deltagare (hitta_personer), och anmalan_data sparas så att eht_ai.sortera_anmalan kan analysera
    mejlet (beslut av användaren 2026-12-16). Gör inget om handlingen redan hör till ett ärende."""
    from .service import arende_skapa, handling_koppla
    h = conn.execute("SELECT arende_id, riktning, avsandare FROM handling WHERE id = ?", (handling_id,)).fetchone()
    if not h or h["arende_id"] or h["riktning"] == "UPPRATTAD":
        return None
    text = " ".join(r[0] or "" for r in conn.execute(
        "SELECT extraherad_text FROM fil WHERE handling_id = ? AND roll = 'ORIGINAL'", (handling_id,)))
    personer, oklara = hitta_personer(conn, text + " " + (h["avsandare"] or ""))
    klasser = _klasser(conn, personer)
    ai = ("AI", "AI")
    aid = arende_skapa(conn, ANMAL_RUBRIK["KRANKNING"] + (", " + ", ".join(klasser) if 0 < len(klasser) <= 2 else ""),
                       typ="KRANKNING", aktor=ai)
    handling_koppla(conn, handling_id, aid, aktor=ai)
    ids = _lagg_deltagare(conn, aid, personer, oklara, ai, rubrik=ANMAL_RUBRIK["KRANKNING"])  # ett ärende per elev
    anm = _anmalan_data_fran_handling(conn, handling_id, text=text)
    with conn:
        if anm:
            conn.executemany("UPDATE arende SET anmalan_data = ? WHERE id = ?",
                             [(json.dumps(anm, ensure_ascii=False), i) for i in ids])
        for m in conn.execute("SELECT id FROM anvandare WHERE aktiv = 1 AND roll = 'EHT'").fetchall():
            for i in ids:
                _notis(conn, m["id"], "EHT", "eht_ny_anmalan", f"/eht/arenden/{i}")
    # Ett larmat mejl om kränkning ger rektorn notisen (användaren 2026-10-25, svar 7), en gång per händelse.
    meddela_rektor_krankning(conn, aid)
    return aid


def _typer_sql():
    from .service import ELEVARENDE_TYPER
    return ",".join("?" * len(ELEVARENDE_TYPER)), tuple(ELEVARENDE_TYPER)

def _arenden_for(conn, p):
    """Elevärenden där personen är deltagare: kopplad till registret, eller (äldre rader) med samma namn."""
    t, typer = _typer_sql()
    return [dict(r) for r in conn.execute(
        f"SELECT DISTINCT a.id, a.arende_nr, a.rubrik, a.typ, a.status, a.oppnad_at, a.avslutad_at, d.roll AS deltagarroll, "
        f"(SELECT COUNT(*) FROM arende_uppgift u WHERE u.arende_id = a.id AND u.klar_at IS NULL) AS oppna "
        f"FROM arende_deltagare d JOIN arende a ON a.id = d.arende_id WHERE a.typ IN ({t}) AND "
        f"(d.person_id = ? OR (d.person_id IS NULL AND lower(d.namn) = lower(?))) ORDER BY a.oppnad_at DESC",
        (*typer, p["id"], p["namn"]))]


def deltagar_forslag(conn, arende):
    """Det ärendesidan föreslår under Deltagare: namn i anmälan som passade flera personer (med kandidaterna), och
    vårdnadshavarna till eleverna i ärendet som inte är med än."""
    from .service import handelse_arenden
    handelse = [a["id"] for a in handelse_arenden(conn, arende["id"])] or [arende["id"]]
    # Hela händelsen: en elev som valdes står i sitt eget ärende (ett ärende per elev, användaren 2026-10-24).
    med = {r[0] for r in conn.execute(
        f"SELECT person_id FROM arende_deltagare WHERE arende_id IN ({','.join('?' * len(handelse))}) AND person_id IS NOT NULL",
        handelse)}
    egna = {r[0] for r in conn.execute("SELECT person_id FROM arende_deltagare WHERE arende_id = ? AND person_id IS NOT NULL",
                                       (arende["id"],))}

    def person(pid):
        p = conn.execute("SELECT id, namn, typ, klass, titel FROM person WHERE id = ?", (pid,)).fetchone()
        return dict(p) if p else None
    oklara = []
    for o in json.loads(arende.get("oklara_namn") or "[]"):
        if med & set(o["kandidater"]):
            continue  # någon har redan valt rätt person
        k = [p for p in (person(i) for i in o["kandidater"]) if p]
        if k:
            oklara.append({"text": o["text"], "kandidater": k})
    vh = [dict(r) for r in conn.execute(
        "SELECT DISTINCT v.id, v.namn, v.telefon, v.epost, e.namn AS elev FROM arende_deltagare d "
        "JOIN person_vardnadshavare pv ON pv.elev_id = d.person_id JOIN person v ON v.id = pv.vh_id "
        # En elev med skyddade personuppgifter får inga förslag: en människa väljer själv vem som ska vara med, eftersom
        # hotet kan komma från en vårdnadshavare (användaren 2026-10-23).
        "JOIN person e ON e.id = d.person_id WHERE d.arende_id = ? AND d.roll = 'ELEV' AND v.aktiv = 1 AND e.skydd = 0 "
        "ORDER BY e.namn, v.namn",
        (arende["id"],)) if r["id"] not in egna]
    return oklara, vh

def personer_sok(conn, q="", klass=""):
    """Elever och personal i skolregistret: sök på namn eller e-post, eller välj en klass (användaren 2026-10-21). Utan
    sökning bara klasserna, med antal elever med öppet elevärende. Returnerar (klasser, traffar)."""
    from .soklista import forbered
    from .skolregister import klass_ordning
    forbered(conn)  # ulower: hittar också Å, Ä och Ö
    t, typer = _typer_sql()
    oppna_sql = (f"(SELECT COUNT(DISTINCT a.id) FROM arende_deltagare d JOIN arende a ON a.id = d.arende_id "
                 f"WHERE d.person_id = p.id AND a.status = 'OPPEN' AND a.typ IN ({t}))")
    alla_sql = (f"(SELECT COUNT(DISTINCT a.id) FROM arende_deltagare d JOIN arende a ON a.id = d.arende_id "
                f"WHERE d.person_id = p.id AND a.typ IN ({t}))")
    klasser = [dict(r) for r in conn.execute(
        f"SELECT p.klass, COUNT(*) AS elever, SUM({oppna_sql} > 0) AS med_oppna FROM person p "
        f"WHERE p.typ = 'ELEV' AND p.aktiv = 1 AND p.klass IS NOT NULL GROUP BY p.klass ORDER BY p.klass", typer)]
    klasser.sort(key=lambda k: klass_ordning(k["klass"]))  # förskolan först, sedan F–9
    traffar = []
    if q or klass:
        # En vårdnadshavare hittas så länge något barn går kvar.
        villkor, param = ["p.aktiv = 1", "(p.typ != 'VARDNADSHAVARE' OR p.id NOT IN (SELECT vh_id FROM person_vardnadshavare) OR p.id IN "
                          "(SELECT pv.vh_id FROM person_vardnadshavare pv JOIN person e ON e.id = pv.elev_id WHERE e.aktiv = 1))"], []
        if q:
            villkor.append("(ulower(p.namn) LIKE ? ESCAPE '\\' OR ulower(p.epost) LIKE ? ESCAPE '\\')")
            esc = "%" + q.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            param += [esc, esc]
        if klass:
            villkor.append("p.klass = ?")
            param.append(klass)
        traffar = [dict(r) for r in conn.execute(
            f"SELECT p.id, p.typ, p.namn, p.klass, p.titel, p.skydd, {oppna_sql} AS oppna, {alla_sql} AS alla, "
            f"(SELECT GROUP_CONCAT(m.namn, ', ') FROM person_mentor pm JOIN person m ON m.id = pm.mentor_id "
            f"WHERE pm.elev_id = p.id) AS mentorer FROM person p WHERE {' AND '.join(villkor)} "
            f"ORDER BY p.typ, p.klass, p.namn LIMIT 200", (*typer, *typer, *param))]
    return klasser, traffar


def register(app):
    from .api import require_role, get_db
    from .ui import render_template
    from . import huvudman_ansvar
    huvudman_ansvar.register(app)  # styrelsens begäran och bedömning (2026-11-15)

    def user_for(request):
        return require_role(request, *ROLLER)

    @app.post("/api/eht/arenden/{id}/huvudman")
    async def eht_huvudman_anmal(request: Request, id: int):
        """Rektorn anmäler kränkningen till huvudmannen efter granskning av förhandsgranskningen (skollagen 6 kap. 10 §,
        beslut av användaren 2026-12-16). Bara BESLUTSFATTARE."""
        user = require_role(request, "BESLUTSFATTARE")
        form = await request.form()
        # Bekräftelsen krävs för varje POST, även ett tomt formulär (granskningen 2026-12-17). granska_krav är
        # bara en ledtråd i webblanketten.
        if str(form.get("granskad", "")) != "1":
            raise HTTPException(400, "Kryssa i rutan att du har granskat förhandsgranskningen innan du skickar.",
                                headers={"X-Fel-Falt": "granskad"})
        andringar = {k: str(form.get(k, "")) for k in ("datum", "allvar", "utredning_startad", *HUVUDMAN_TEXTER) if k in form}
        if "former" in form:
            andringar["former"] = form.getlist("former")
        conn = get_db()
        try:
            text = anmal_krankning(conn, user, id, andringar=andringar)
            arende = _arende(conn, id, oppet=False)
            # BK2 (beslut av användaren 2026-12-03): när ärendet ägs av någon annan (EHT) landar rektorn överst
            # på "Du är klar med din del" i stället för att scrollas förbi till uppgifterna.
            if arende.get("tilldelad_id") != user["id"]:
                har_kvar = conn.execute(
                    "SELECT 1 FROM arende_uppgift WHERE arende_id = ? AND ansvarig = ? AND klar_at IS NULL LIMIT 1",
                    (id, user["id"])).fetchone()
                mal = f"/eht/arenden/{id}?klart={'steg-kvar' if har_kvar else 'huvudman'}"
            else:
                mal = f"/eht/arenden/{id}?huvudman=1#huvudman-ruta"
            return JSONResponse({"ok": True, "text": text}, headers={"HX-Redirect": mal})
        finally:
            conn.close()

    @app.post("/api/eht/arenden/{id}/allvar")
    async def eht_allvar_omprova(request: Request, id: int):
        """Kränkningen är allvarlig, upprepad eller av personal fast Dokumentera sa annat (G3): steget Anmäl till
        huvudman läggs till. Rektorn och ärendets ansvariga."""
        user = require_role(request, "BESLUTSFATTARE", "EHT")
        form = await request.form()
        conn = get_db()
        try:
            text = omprova_allvar(conn, user, id, str(form.get("allvar", "")), str(form.get("skal", "")))
            return JSONResponse({"ok": True, "text": text}, headers={"HX-Redirect": f"/eht/arenden/{id}#huvudman-ruta"})
        finally:
            conn.close()

    @app.get("/huvudman")
    async def huvudman_sida(request: Request):
        """Styrelsens Idag (M9): Att göra, anmälningarna och larmen (nyast först), klagomålen till huvudmannen och
        personuppgiftsincidenterna. Styrelsen, och registratorn som för in styrelsens beslut (HB2). Rektorn aldrig (R8)."""
        user = require_role(request, *huvudman_ansvar.STYRELSEN)
        conn = get_db()
        try:
            from . import klagomal as _kl
            jav = (huvudman_ansvar.sjalv_jav_set(conn, user["id"]) if user["roll"] == "HUVUDMAN"
                   else {"KLAGOMAL": set(), "ANMALAN": set()})
            rader = []
            for raw in conn.execute("SELECT * FROM huvudman_anmalan ORDER BY id DESC LIMIT 500"):
                rad = huvudman_rad(conn, raw)
                if rad["id"] in jav["ANMALAN"]:
                    rad["eget_jav"] = True
                    rad["skal"] = ""
                    rad["personer"] = []
                    rad["falt"] = []
                    rad["sort_text"] = "Dolt (eget jäv anmält)"
                rader.append(rad)
            # M9: klagomålen till huvudmannen står också här (förut ett eget menyval).
            kl = []
            for krad in _kl.for_huvudman(conn, user["roll"]):
                if krad["arende_id"] in jav["KLAGOMAL"]:
                    krad = {**krad, "eget_jav": True, "rubrik": "Dolt (eget jäv anmält)", "vad": "", "personer": []}
                kl.append(krad)
            att_gora, styrdok_kvar = huvudman_ansvar.idag_lista(conn, user)
            html = render_template("huvudman.html", {"active": "huvudman", "user": user, "rader": rader,
                                                     "att_gora": att_gora,
                                                     "vantar_rektorn": huvudman_ansvar.vantar_pa_rektorn(
                                                         conn, anvandare_id=user["id"] if user["roll"] == "HUVUDMAN" else None),
                                                     "incidenter": huvudman_ansvar.incidenter(conn),
                                                     "styrdok": huvudman_ansvar.styrdokument_lage(conn),
                                                     "att_besluta": styrdok_kvar,
                                                     "klagomal_rader": kl, "beslut_typer": _kl.BESLUT})
            return Response(html, media_type="text/html",
                            background=_klagomal_tvatta_bakgrund([r["arende_id"] for r in kl if r.get("vantar") and not r.get("eget_jav")]))
        finally:
            conn.close()

    @app.get("/huvudman/statistik")
    async def huvudman_statistik_sida(request: Request):
        """Statistik för styrelsen (docs/plan/2026-11-15_styrelsens_statistik.md och 2026-11-16_styrelsens_sidor.md).
        En månad, vecka eller ett år med jämförelse (ST9). Bara antal, andelar och dagar (ST6). Samma roller som
        /huvudman (ST1)."""
        from . import huvudman_statistik as HS
        from .statistik_rapport import FORMAT, SIDAN
        from .service import stockholm_now
        user = require_role(request, *huvudman_ansvar.STYRELSEN)
        conn = get_db()
        try:
            c = HS.vy(conn, request.query_params, stockholm_now().date())
        finally:
            conn.close()
        idag = stockholm_now().date()
        html = render_template("huvudman_statistik.html", {
            **c, "active": "huvudman-statistik", "user": user, "idag_kod": HS.kod(c["skala"], idag),
            "ladda_ner": [(f, FORMAT[f][0]) for f in ["pptx", "pdf"] + [x for x in SIDAN if x not in ("pptx", "pdf")]],
            "skala_val": [(k, n) for k, n in HS.SNABBVAL_SKALA]})
        return Response(html, media_type="text/html")

    @app.get("/huvudman/statistik/export")
    async def huvudman_statistik_export(request: Request):
        """ST7: allt som sidan visar, som fil (PowerPoint till styrelsemötet, PDF, Excel, CSV eller JSON)."""
        from . import huvudman_statistik as HS
        from . import statistik_rapport as R
        from .service import stockholm_now
        require_role(request, *huvudman_ansvar.STYRELSEN)
        format_ = request.query_params.get("format", "xlsx")
        if format_ not in R.FORMAT:
            raise HTTPException(400, f"Okänt format: {format_}")
        conn = get_db()
        try:
            c = HS.vy(conn, request.query_params, stockholm_now().date())
        finally:
            conn.close()
        innehall, mime = R.fil(HS.rapport(c), format_)
        return Response(innehall, media_type=mime, headers={
            "Content-Disposition": f'attachment; filename="styrelsen-statistik-{c["period"]}.{format_}"'})

    @app.get("/huvudman/delegationsbeslut")
    async def huvudman_delegationsbeslut(request: Request):
        """Anonymiserad förteckning över anmälningspliktiga delegationsbeslut (K2, 2026-12-14).
        Avslag, delvis avslag, utlämnande med förbehåll, särskilda avgiftsbeslut samt överklaganden.
        Inga namn eller kontaktuppgifter på sökande visas."""
        from . import delegation as deleg_mod
        user = require_role(request, "HUVUDMAN", "ADMIN", "BESLUTSFATTARE", "REVISOR", "SYSADMIN")
        fran = request.query_params.get("fran") or ""
        till = request.query_params.get("till") or ""
        conn = get_db()
        try:
            try:
                data = deleg_mod.anmalningspliktiga_beslut(conn, fran=fran, till=till)
            except ValueError as e:
                raise HTTPException(400, str(e))
        finally:
            conn.close()
        html = render_template("huvudman_delegationsbeslut.html", {
            **data, "active": "huvudman-statistik", "user": user,
        })
        return Response(html, media_type="text/html")

    @app.get("/huvudman/sok")
    async def huvudman_sok(request: Request):
        """Sök för styrelsen (M10, docs/plan/2026-11-16_styrelsens_sidor.md): det styrelsen redan ser, med samma
        tvättade text och alias. Fritext, sort, år och läge. Samma roller som Idag."""
        from .service import stockholm_now
        user = require_role(request, *huvudman_ansvar.STYRELSEN)
        qp = request.query_params
        q, sort = str(qp.get("q", ""))[:100].strip(), str(qp.get("sort", ""))
        ar, lage = str(qp.get("ar", "")), str(qp.get("lage", ""))
        sort = sort if sort in huvudman_ansvar.SOK_SORTER else ""
        ar = ar if ar.isdigit() and len(ar) == 4 else ""
        lage = lage if lage in huvudman_ansvar.SOK_LAGE else ""
        conn = get_db()
        try:
            alla = huvudman_ansvar.sok(conn, user["roll"], q=q, ar=ar, lage=lage,
                                       anvandare_id=user["id"] if user["roll"] == "HUVUDMAN" else None)
        finally:
            conn.close()
        from .eht_anonym import visa_rubrik
        traffar = [{**r, "text": visa_rubrik(r["text"])} for r in alla if not sort or r["sort"] == sort]
        from urllib.parse import urlencode
        # SU1: antalet träffar per sort i toppen, i ämnets färg. Ett tal leder till listan med bara den sorten.
        kort = {"KRANKNING": "Kränkningar", "FRANVARO": "Frånvaro", "LARM": "Larm", "KLAGOMAL": "Klagomål",
                "ELEVARENDE": "Elevärenden", "INCIDENT": "Incidenter"}
        tal = [{"n": sum(1 for r in alla if r["sort"] == k), "text": kort.get(k, t), "amne": huvudman_ansvar.amne(k),
                "klass": "vald" if sort == k else "",
                "href": "/huvudman/sok?" + urlencode([(a, v) for a, v in (("q", q), ("sort", "" if sort == k else k),
                                                                          ("ar", ar), ("lage", lage)) if v])
                        + "#sok-resultat"} for k, t in huvudman_ansvar.SOK_SORTER.items()]
        nu = stockholm_now().year
        html = render_template("huvudman_sok.html", {
            "active": "huvudman-sok", "user": user, "traffar": traffar, "q": q, "sort": sort, "ar": ar, "lage": lage,
            "sorter": huvudman_ansvar.SOK_SORTER, "lagen": huvudman_ansvar.SOK_LAGE, "tal": tal,
            "ar_val": [str(a) for a in range(nu, nu - 6, -1)]})
        return Response(html, media_type="text/html")

    @app.get("/huvudman/personer")
    async def huvudman_personer(request: Request):
        """Personerna i huvudmannens ärenden, som alias: den som finns i flest ärenden först (användaren 2026-11-12)."""
        from . import eht_anonym
        user = require_role(request, "HUVUDMAN")
        conn = get_db()
        try:
            html = render_template("huvudman_personer.html", {"active": "personer", "user": user,
                                                              "rader": eht_anonym.personer(conn)})
            return Response(html, media_type="text/html")
        finally:
            conn.close()

    @app.get("/huvudman/personer/{kod}")
    async def huvudman_person(request: Request, kod: str):
        """Ärendena där en person finns, utan namn: sort, nummer, datum, läge och personens del."""
        from . import eht_anonym
        from .db import logg
        user = require_role(request, "HUVUDMAN")
        conn = get_db()
        try:
            pid = eht_anonym.alias_person(conn, kod)
            if pid is None:
                raise HTTPException(404, "Personen finns inte.")
            a = conn.execute("SELECT typ, nr FROM huvudman_alias WHERE person_id = ?", (pid,)).fetchone()
            with conn:
                logg(conn, "ANVANDARE", "READ", "huvudman_alias", kod, kanal="anonym", aktor_id=str(user["id"]))
            html = render_template("huvudman_person.html", {
                "active": "personer", "user": user, "alias": eht_anonym._alias(a["typ"], a["nr"]),
                "rader": eht_anonym.person_arenden(conn, pid)})
            return Response(html, media_type="text/html")
        finally:
            conn.close()

    def _klagomal_tvatta_bakgrund(arende_ids):
        """Tvätta text som väntar, efter svaret: huvudmannen öppnade en sida där något inte var kontrollerat än."""
        from starlette.background import BackgroundTask

        async def kor():
            from . import klagomal as _kl
            conn = get_db()
            try:
                for aid in arende_ids[:3]:
                    await _kl.anonymisera(conn, aid)
            except Exception as fel:  # noqa: BLE001 – görs om senare (agentens slinga)
                print(f"klagomal: tvätten gick inte: {type(fel).__name__}: {fel}", file=sys.stderr)
            finally:
                conn.close()
        return BackgroundTask(kor) if arende_ids else None

    def _svar_tvatta_bakgrund(steg_ids):
        """Tvätta rektorns svar till styrelsen efter svaret, när styrelsen öppnade sidan innan det var tvättat."""
        from starlette.background import BackgroundTask

        async def kor():
            conn = get_db()
            try:
                for sid in steg_ids[:3]:
                    await huvudman_ansvar.anonymisera(conn, sid)
            except Exception as fel:  # noqa: BLE001 – görs om senare (agentens slinga)
                print(f"huvudman: tvätten gick inte: {type(fel).__name__}: {fel}", file=sys.stderr)
            finally:
                conn.close()
        return BackgroundTask(kor) if steg_ids else None

    @app.get("/klagomal")
    async def klagomal_lista(request: Request):
        """Klagomålen till huvudmannen: vad de gäller och var de står (skollagen 4 kap. 8 §, användaren 2026-11-10).
        Huvudmannen ser rubriken och texten tvättade, och personerna som alias (användaren 2026-11-12)."""
        from . import klagomal as _kl
        user = require_role(request, "HUVUDMAN", "ADMIN", "SYSADMIN")
        conn = get_db()
        try:
            jav = (huvudman_ansvar.sjalv_jav_set(conn, user["id"])["KLAGOMAL"]
                   if user["roll"] == "HUVUDMAN" else set())
            rader = [
                ({**r, "eget_jav": True, "rubrik": "Dolt (eget jäv anmält)", "vad": "", "personer": []}
                 if r["arende_id"] in jav else r)
                for r in _kl.for_huvudman(conn, user["roll"])
            ]
            html = render_template("klagomal_lista.html", {"active": "klagomal", "user": user, "rader": rader,
                                                           "beslut_typer": _kl.BESLUT})
            return Response(html, media_type="text/html",
                            background=_klagomal_tvatta_bakgrund([r["arende_id"] for r in rader if r.get("vantar") and not r.get("eget_jav")]))
        finally:
            conn.close()

    @app.get("/klagomal/{arende_id}")
    async def klagomal_sida(request: Request, arende_id: int):
        """Ett klagomål för huvudmannen: tvättad text, alias för personerna, och inga handlingar utom underlaget."""
        from . import klagomal as _kl
        user = require_role(request, "HUVUDMAN", "ADMIN", "SYSADMIN")
        conn = get_db()
        try:
            if not _kl.finns(conn, arende_id):
                raise HTTPException(404, "Klagomålet finns inte.")
            a = conn.execute("SELECT id, arende_nr, status FROM arende WHERE id = ?", (arende_id,)).fetchone()
            if user["roll"] == "HUVUDMAN" and huvudman_ansvar.har_sjalv_jav(conn, user["id"], "KLAGOMAL", arende_id):
                html = render_template("klagomal_sida.html", {"active": "klagomal", "user": user, "arende": dict(a),
                                                              "klagomal": None, "eget_jav": True})
                return Response(html, media_type="text/html")
            vy = _kl.vy(conn, arende_id, user["roll"])
            from .db import logg_las
            logg_las(conn, "arende", arende_id, user, kanal="WEBB")  # som /arenden/{id} (säkerhetsgranskningen pass 03)
            html = render_template("klagomal_sida.html", {"active": "klagomal", "user": user, "arende": dict(a),
                                                          "klagomal": vy, "eget_jav": False})
            return Response(html, media_type="text/html",
                            background=_klagomal_tvatta_bakgrund([arende_id] if vy["vantar"] else []))
        finally:
            conn.close()

    @app.get("/klagomal/{arende_id}/fil/{fil_id}")
    async def klagomal_fil(request: Request, arende_id: int, fil_id: int):
        """Huvudmannen läser en fil i en handling som ligger i klagomålet: underlaget, yttrandet, klagomålet självt.
        Huvudmannen ser inte diariets handlingssidor, så förut gick inget dokument att öppna (granskningen 2026-11-11,
        F19). Bara filer i klagomålets handlingar, och varje läsning loggas."""
        from . import klagomal as _kl
        from .db import logg
        from .store import get_store
        from .ui import fil_svar
        user = require_role(request, "HUVUDMAN")
        conn = get_db()
        try:
            if huvudman_ansvar.har_sjalv_jav(conn, user["id"], "KLAGOMAL", arende_id):
                raise HTTPException(403, "Du har anmält eget jäv i det här klagomålet.")
            fil = _kl.fil_i_klagomalet(conn, arende_id, fil_id)
            if fil is None:
                raise HTTPException(404, "Filen finns inte i klagomålet.")
            try:
                data = get_store().read(fil["sha256"])
            except FileNotFoundError:
                raise HTTPException(404, "Filen är borttagen (makulerad eller gallrad).")
            logg(conn, "ANVANDARE", "READ", "fil", fil_id, kanal="WEBB", aktor_id=str(user["id"]),
                 orsak=f"Huvudmannen läste en fil i klagomålet (ärende {arende_id})")
            conn.commit()
            return fil_svar(dict(fil), data)
        finally:
            conn.close()

    @app.get("/huvudman/{rid:int}")  # bara tal: /huvudman/tillsyn är en egen sida (styrelsens rum S8)
    async def huvudman_visa(request: Request, rid: int):
        user = require_role(request, *huvudman_ansvar.STYRELSEN)
        conn = get_db()
        try:
            r = conn.execute("SELECT * FROM huvudman_anmalan WHERE id = ?", (rid,)).fetchone()
            if not r:
                raise HTTPException(404, "Anmälan finns inte.")
            if user["roll"] == "HUVUDMAN" and huvudman_ansvar.har_sjalv_jav(conn, user["id"], "ANMALAN", rid):
                a = conn.execute("SELECT arende_nr FROM arende WHERE id = ?", (r["arende_id"],)).fetchone()
                html = render_template("huvudman_anmalan.html", {
                    "active": "huvudman", "user": user,
                    "r": {"id": r["id"], "arende_nr": a["arende_nr"] if a else "", "sort": r["sort"],
                          "sort_text": "Dolt (eget jäv anmält)"},
                    "upp": None, "bedomningar": {}, "har_personal": False, "beslutsformer": {}, "eget_jav": True,
                })
                return Response(html, media_type="text/html")
            upp = huvudman_ansvar.uppfoljning(conn, rid)
            html = render_template("huvudman_anmalan.html", {"active": "huvudman", "user": user, "r": huvudman_rad(conn, r),
                                                             "upp": upp, "bedomningar": huvudman_ansvar.BEDOMNING,
                                                             "har_personal": user["roll"] == "HUVUDMAN" and bool(
                                                                 huvudman_ansvar.personal(conn, rid)),
                                                             "beslutsformer": huvudman_ansvar.BESLUTSFORM,
                                                             "eget_jav": False})
            return Response(html, media_type="text/html", background=_svar_tvatta_bakgrund(upp["vantar"]))
        finally:
            conn.close()

    @app.get("/elevarenden")
    async def anonyma_elevarenden(request: Request):
        """Elevärendena för huvudmannen och revisorn (användaren 2026-10-25): de avslutade och anonymiserade går att
        läsa; de andra står i en egen lista med bara nummer, rubrik utan klass och namn, sort och datum."""
        from . import eht_anonym
        user = require_role(request, "HUVUDMAN", "REVISOR")
        conn = get_db()
        try:
            # Huvudmannen ser personernas alias, och känner igen samma person i flera ärenden (användaren 2026-11-12).
            # Revisorn får inga alias (docs/plan/2026-11-12_huvudmannen_anonymt.md, regel H8).
            visa_alias = user["roll"] == "HUVUDMAN"
            klara, ovriga = eht_anonym.lista(conn, alias=visa_alias)
            html = render_template("elevarenden_anonyma.html", {"active": "anonyma", "user": user, "klara": klara,
                                                                 "ovriga": ovriga, "visa_alias": visa_alias})
            return Response(html, media_type="text/html")
        finally:
            conn.close()

    @app.get("/elevarenden/{id}")
    async def anonymt_elevarende(request: Request, id: int):
        """Ett anonymiserat elevärende. 404 för ett ärende som inte är anonymiserat än (eller inte är ett elevärende):
        då står det bara i listan."""
        from .db import logg
        user = require_role(request, "HUVUDMAN", "REVISOR")
        conn = get_db()
        try:
            from .eht_anonym import GODKAND_SQL
            r = conn.execute(f"SELECT anonym FROM arende WHERE id = ? AND {GODKAND_SQL}", (id,)).fetchone()
            if not r:
                raise HTTPException(404, "Elevärendet är inte anonymiserat än.")
            with conn:
                logg(conn, "ANVANDARE", "READ", "arende", id, efter=json.dumps({"anonym": True}), kanal="anonym",
                     aktor_id=str(user["id"]))
            from . import eht_anonym
            kopia, personer = eht_anonym.utan_klass_och_kon(conn, json.loads(r["anonym"])), []
            from .service import huvudman_ord  # stegens namn i en kopia från före 2026-11-18
            kopia["steg"] = [{**s, "titel": huvudman_ord(s.get("titel"))} for s in kopia.get("steg") or []]
            if user["roll"] == "HUVUDMAN":  # alias i stället för bokstäver, bara för huvudmannen (2026-11-12)
                kopia = eht_anonym.med_alias(conn, id, kopia)
                personer = eht_anonym.arende_alias(conn, [id])[id]
            kopia["rubrik"] = eht_anonym.visa_rubrik(kopia.get("rubrik"))
            html = render_template("elevarende_anonymt.html", {"active": "anonyma", "user": user, "a": kopia,
                                                               "v": eht_anonym.visning(kopia), "personer": personer})
            return Response(html, media_type="text/html")
        finally:
            conn.close()

    @app.get("/eht/arenden/{id}/anonym-kopia")
    async def anonym_kopia_granska(request: Request, id: int):
        """Den anonyma kopian som huvudmannen och revisorn får se, för rektorn och elevhälsan att läsa och godkänna
        först (säkerhetsgranskningen pass 03, punkt 34)."""
        from . import eht_anonym
        from .service import ELEVARENDE_TYPER
        user = require_role(request, "BESLUTSFATTARE", "EHT")
        conn = get_db()
        try:
            a = conn.execute("SELECT id, typ, anonym, anonymiserad_at, anonym_godkand_at FROM arende WHERE id = ?",
                             (id,)).fetchone()
            if not a or a["typ"] not in ELEVARENDE_TYPER or not a["anonymiserad_at"]:
                raise HTTPException(404, "Det finns ingen anonym kopia av ärendet än.")
            if not eht_anonym.far_godkanna(conn, id, user):
                raise HTTPException(403, "Kopian godkänns av den som ansvarar för ärendet, eller av rektorn när ingen "
                                         "aktiv ansvarig finns.")
            kopia = eht_anonym.utan_klass_och_kon(conn, json.loads(a["anonym"]))
            kopia["rubrik"] = eht_anonym.visa_rubrik(kopia.get("rubrik"))
            granska = {"id": id, "summa": eht_anonym.kopia_summa(a["anonym"]), "godkand_at": a["anonym_godkand_at"]}
            html = render_template("elevarende_anonymt.html", {"active": "eht", "user": user, "a": kopia,
                                                               "v": eht_anonym.visning(kopia), "personer": [],
                                                               "granska": granska})
            return Response(html, media_type="text/html")
        finally:
            conn.close()

    @app.post("/api/eht/arenden/{id}/anonym-kopia")
    async def anonym_kopia_godkann(request: Request, id: int):
        """Godkänn den anonyma kopian, eller ta bort fler ord ur den (då ska den läsas och godkännas igen)."""
        from . import eht_anonym
        from .api import kvitto
        from .service import ELEVARENDE_TYPER
        user = require_role(request, "BESLUTSFATTARE", "EHT")
        conn = get_db()
        try:
            a = conn.execute("SELECT id, typ, anonymiserad_at FROM arende WHERE id = ?", (id,)).fetchone()
            if not a or a["typ"] not in ELEVARENDE_TYPER or not a["anonymiserad_at"]:
                raise HTTPException(404, "Det finns ingen anonym kopia av ärendet.")
            if not eht_anonym.far_godkanna(conn, id, user):
                raise HTTPException(403, "Kopian godkänns av den som ansvarar för ärendet, eller av rektorn när ingen "
                                         "aktiv ansvarig finns.")
            form = await request.form()
            if "dolj" in form and not eht_anonym.dolj_lista(str(form["dolj"])):
                raise HTTPException(400, "Skriv det som ska tas bort, minst två tecken.", headers={"X-Fel-Falt": "dolj"})
            try:
                klar = eht_anonym.godkann(conn, id, user, str(form.get("summa", "")), str(form.get("dolj", ""))[:2000])
            except LookupError as e:
                raise HTTPException(404, str(e))
            except eht_anonym.Andrad as e:
                raise HTTPException(409, str(e))
            text = ("Klart. Huvudmannen och revisorn kan nu läsa kopian." if klar else
                    "Klart. Orden är borttagna. Läs kopian igen och godkänn den.")
            return Response(json.dumps({"ok": True, "godkand": klar}), media_type="application/json",
                            headers=kvitto(text, **{"HX-Refresh": "true"}))
        finally:
            conn.close()

    @app.post("/api/huvudman/{rid}/last")
    async def huvudman_last(request: Request, rid: int):
        """Huvudmannen har läst anmälan eller larmet. Rektorn ser det i ärendet."""
        from .db import logg
        user = require_role(request, "HUVUDMAN")
        conn = get_db()
        try:
            if huvudman_ansvar.har_sjalv_jav(conn, user["id"], "ANMALAN", rid):
                raise HTTPException(403, "Du har anmält eget jäv i den här anmälan.")
            with conn:
                n = conn.execute("UPDATE huvudman_anmalan SET sedd_at = ?, sedd_av = ? WHERE id = ? AND sedd_at IS NULL",
                                 (_nu().isoformat(timespec="seconds"), user["id"], rid)).rowcount
                if n:
                    logg(conn, "ANVANDARE", "UPDATE", "huvudman_anmalan", rid, efter=json.dumps({"sedd": True}),
                         kanal="huvudman", aktor_id=str(user["id"]))
            if not n and not conn.execute("SELECT 1 FROM huvudman_anmalan WHERE id = ?", (rid,)).fetchone():
                raise HTTPException(404, "Anmälan finns inte.")
            return Response(status_code=204, headers={"HX-Refresh": "true"})
        finally:
            conn.close()

    @app.get("/api/eht/arenden/{id}/uppgifter/{uid}/ai-lage")
    async def eht_uppgift_ai_lage(request: Request, id: int, uid: int):
        """Fyller AI-stödet i formuläret just nu? Sidan frågar var 5:e sekund medan det pågår: 204 så länge, sedan
        HX-Refresh så att förslaget syns (användaren 2026-10-26, i stället för "Ladda om sidan om en minut")."""
        from . import eht_ai
        user_for(request)
        conn = get_db()
        try:
            _arende(conn, id, oppet=False)
            _uppgift(conn, id, uid)
        finally:
            conn.close()
        if uid in eht_ai.PAGAR:
            return Response(status_code=204)
        return Response("", headers={"HX-Refresh": "true"})

    @app.get("/eht/arenden/{id}/uppgifter/{uid}")
    async def eht_uppgift_sida(request: Request, id: int, uid: int):
        from .service import deltagar_lista
        from . import eht_ai
        user = user_for(request)
        conn = get_db()
        try:
            arende = _arende(conn, id, oppet=False)
            u = _uppgift(conn, id, uid)
            # Rektorn anmäler kränkningen med ett klick i ärendet (2026-10-24 kväll), inte med ett 5-fältsformulär.
            if u["mall"] == "ANMAL_HUVUDMAN" and not u["klar_at"]:
                from fastapi.responses import RedirectResponse
                return RedirectResponse(f"/eht/arenden/{id}#huvudman-ruta", status_code=303)
            from .db import logg_las
            logg_las(conn, "arende_uppgift", uid, user, kanal="EHT", efter=json.dumps({"arende_id": id}))
            varden, kalla = forifyll(conn, arende, u)
            if uid in eht_ai.PAGAR_IFYLLT:  # AI-stödet arbetar: det du skrev står kvar på sidan (G43)
                varden = {**varden, **{k: v for k, v in eht_ai.PAGAR_IFYLLT[uid].items() if not eht_ai._tom(v)}}
            if u["mall"] == "ANMAL_HUVUDMAN_FRANVARO" and not u["klar_at"] and varden.get("sammanfattning"):
                from .eht_anonym import utan_namn
                varden = {**varden, "sammanfattning": utan_namn(conn, id, varden["sammanfattning"])}
            personal = [r[0] for r in conn.execute(
                "SELECT namn FROM person WHERE typ = 'PERSONAL' AND aktiv = 1 UNION SELECT namn FROM anvandare "
                "WHERE aktiv = 1 AND roll IN ('EHT', 'BESLUTSFATTARE') ORDER BY 1")]
            deltagare = deltagar_lista(conn, id)
            inblandade = inblandade_lista(conn, id, arende["typ"])
            from .service import uppgift_vantar_pa, steg_text
            from .skolregister import ar_forskola_arende
            forskola = ar_forskola_arende(conn, id)
            mall_def = M.mall_for_arende(u["mall"], forskola=forskola, sparade_varden=varden)
            grund_namn = {f["namn"] for f in M.grund_falt(u["mall"])}
            svar_namn = {f["namn"] for f in M.svar_falt(u["mall"])}
            skriv_namn = M.skriv_sjalv(u["mall"])
            vantar = [] if u["klar_at"] else uppgift_vantar_pa(conn, id, uid)
            html = render_template("eht_uppgift.html", {
                "vantar": vantar, "vantar_text": steg_text(vantar) if vantar else "",
                "inblandade": inblandade, "inblandade_id": {str(i): d for d in inblandade for i in d["ids"]},
                "active": "eht", "user": user, "arende": arende, "u": u, "mall": mall_def, "varden": varden,
                # gjord: formuläret är låst (gjort, eller rektorns steg för någon annan); klar: uppgiften är gjord.
                "kalla": kalla, "gjord": bool(u["klar_at"]) or M.bara_rektorn(u["mall"], user), "klar": bool(u["klar_at"]),
                "rektorns_las": not u["klar_at"] and M.bara_rektorn(u["mall"], user),
                "pagar": uid in eht_ai.PAGAR,
                "fragor_falt": [f for f in mall_def["falt"] if f["namn"] == "fragor"], "rader_max": M.RADER_MAX,
                "deltagare": deltagare, "personal": personal,
                "oppet": arende["status"] == "OPPEN" or u["mall"] in I_AVSLUTAT, "utkast_at": u["data_"].get("utkast_at"),
                "idag": _nu().strftime("%Y-%m-%d"),
                "ai_falt": [f for f in mall_def["falt"] if f["namn"] in grund_namn],
                "svar_falt": [f for f in mall_def["falt"] if f["namn"] in svar_namn],
                "malltexter": {f: t for (m, f), t in M.MALLTEXTER.items() if m == u["mall"]},
                "skriv_sjalv": skriv_namn,
                "du_skriver": [f for f in mall_def["falt"]
                               if f["namn"] in skriv_namn and f["namn"] not in M.SVAR_FALT.get(u["mall"], ())
                               or (f["typ"] == "rader" and any(n.startswith(f["namn"] + "-") for n in skriv_namn))],
            })
            return Response(html, media_type="text/html")
        finally:
            conn.close()

    @app.post("/api/eht/arenden/{id}/uppgifter/{uid}")
    async def eht_uppgift_spara(request: Request, id: int, uid: int):
        """Spara formuläret. Med utkast=1 sparas det bara (uppgiften är kvar); annars blir uppgiften gjord, en handling
        sparas i ärendet och knappens verkan körs (rektorn meddelas, åtgärderna blir uppgifter ...)."""
        from .service import uppgift_klar
        from .api import _fyll_direkt
        user = user_for(request)
        conn = get_db()
        try:
            _a, u = _arende_och_uppgift(conn, id, uid)
            if u["klar_at"]:
                raise HTTPException(409, "Uppgiften är redan gjord.")
            if M.bara_rektorn(u["mall"], user):
                raise HTTPException(403, REKTORNS_TEXT)
            if u["mall"] == "ANMAL_HUVUDMAN":
                raise HTTPException(409, "Anmälan till huvudman görs med knappen på ärendets sida (/api/eht/arenden/.../huvudman).")
            from .skolregister import ar_forskola_arende
            forskola = ar_forskola_arende(conn, id)
        finally:
            conn.close()
        form = await request.form()
        sparade_v = (u.get("data_") or {}).get("varden") or (u.get("data_") or {}).get("utkast")
        data, fel = M.las_formular(u["mall"], form, forskola=forskola, sparade_varden=sparade_v)
        utkast = str(form.get("utkast") or "") == "1"
        conn = get_db()
        try:
            arende = _arende_och_uppgift(conn, id, uid)[0]
            # Sparades det som stod ifyllt (AI-stödets förslag eller anmälan) utan ändring, har steget inget nytt att
            # lägga till: då fyller AI-stödet inte i nästa steg igen (användaren 2026-10-26: "kaka på kaka").
            visat, kalla = forifyll(conn, arende, u)
            oandrat = kalla in ("AI", "ANMALAN", "ARENDET") and _likt(data, visat)
            if utkast:
                with conn:
                    _spara_data(conn, uid, {**u["data_"], "utkast": data, "utkast_av": "ANVANDARE",
                                            "utkast_at": _nu().isoformat(timespec="seconds")})
                return Response(status_code=204, headers={"HX-Refresh": "true"})
            if fel:
                falt, text = next(iter(fel.items()))
                raise HTTPException(400, text + (f" ({len(fel)} fält behöver fyllas i.)" if len(fel) > 1 else ""),
                                    headers={"X-Fel-Falt": falt})
            # Stegen görs i ordning (användaren 2026-11-02): kolla innan något sparas som en handling.
            from .service import uppgift_vantar_pa, steg_text
            vantar = uppgift_vantar_pa(conn, id, uid)
            if vantar:
                raise HTTPException(409, steg_text(vantar))
            if u["mall"] == "ANMAL_HUVUDMAN_FRANVARO":
                data["sammanfattning"] = huvudman_text(conn, id, "sammanfattning", data.get("sammanfattning"))
            hid = _spara_handling(conn, user, arende, u["mall"], data)
            resultat = verkan(conn, user, arende, {**u, "handling_id": hid}, data)
            with conn:
                _spara_data(conn, uid, {**u["data_"], "varden": data, "handling_id": hid, "av": user["id"],
                                        "at": _nu().isoformat(timespec="seconds"), "resultat": resultat})
            uppgift_klar(conn, id, uid, aktor=("ANVANDARE", str(user["id"])))
            if u["mall"].startswith("FOLJ_UPP"):  # uppföljningen är gjord: anmälaren får inga fler påminnelser
                from . import eht_komplettera
                eht_komplettera.stang(conn, id, "UPPFOLJNING")
            if u["mall"] == "INFORMERA_REKTOR":  # nu står det vad kränkningen gäller (användaren 2026-10-25)
                folj_lagen(conn, id, user["id"])
            # Nästa steg fylls i igen med det som det här steget lade till (användaren 2026-10-24). När rektorn svarar
            # styrelsen tvättas svaret direkt i bakgrunden så att /api/huvudman/{rid}/bedomning släpps igenom (P3-SLIM-06).
            sids = ([r[0] for r in conn.execute(
                "SELECT id FROM huvudman_steg WHERE uppgift_id = ? ORDER BY id", (uid,)).fetchall()]
                if u["mall"] == "SVAR_HUVUDMAN" else [])
            if sids:
                from starlette.background import BackgroundTasks

                async def _tvatta_svar(steg_ids):
                    from . import huvudman_ansvar
                    conn2 = get_db()
                    try:
                        for sid in steg_ids:
                            await huvudman_ansvar.anonymisera(conn2, sid)
                    finally:
                        conn2.close()

                ft = _fyll_direkt(id, bara_tomma=oandrat)
                bg = BackgroundTasks()
                bg.add_task(ft.func, *ft.args, **ft.kwargs)
                bg.add_task(_tvatta_svar, sids)
            else:
                bg = _fyll_direkt(id, bara_tomma=oandrat)
            # BK2 (beslut av användaren 2026-12-03): när BESLUTSFATTARE avslutar ett steg i ett ärende som EHT äger
            # landar hen överst på tydligt besked (klar med sin del, eller sitt eget kvarvarande steg) i stället för
            # att knuffas rakt in i EHT:s nästa uppgift.
            mal = f"/eht/arenden/{id}#uppgifter"
            if user["roll"] == "BESLUTSFATTARE" and arende.get("tilldelad_id") != user["id"]:
                har_kvar = conn.execute(
                    "SELECT 1 FROM arende_uppgift WHERE arende_id = ? AND ansvarig = ? AND klar_at IS NULL LIMIT 1",
                    (id, user["id"])).fetchone()
                mal = f"/eht/arenden/{id}?klart={'steg-kvar' if har_kvar else 'din-del'}"
            return JSONResponse({"ok": True, "text": resultat}, headers={"HX-Redirect": mal},
                                background=bg)
        finally:
            conn.close()

    @app.post("/api/eht/arenden/{id}/uppgifter/{uid}/underlag-sett")
    async def eht_underlag_sett(request: Request, id: int, uid: int):
        """Någon har sett över ett gjort steg efter anmälarens sena svar (användaren 2026-11-03). Markeringen försvinner
        tills ett nytt svar kommer."""
        from .db import logg
        user = user_for(request)
        conn = get_db()
        try:
            _arende(conn, id)
            u = _uppgift(conn, id, uid)
            if not u["klar_at"]:
                raise HTTPException(409, "Uppgiften är inte gjord.")
            nu = _nu().isoformat(timespec="seconds")
            with conn:
                _spara_data(conn, uid, {**u["data_"], "underlag_sett_at": nu, "underlag_sett_av": user["id"]})
                logg(conn, "ANVANDARE", "UPDATE", "arende_uppgift", uid, efter=json.dumps({"underlag_sett_at": nu}),
                     aktor_id=str(user["id"]))
            return Response(status_code=204, headers={"HX-Refresh": "true"})
        finally:
            conn.close()

    @app.post("/api/eht/arenden/{id}/uppgifter/{uid}/ai")
    async def eht_uppgift_ai(request: Request, id: int, uid: int):
        """Be AI-stödet fylla i formuläret nu (annars gör det det själv under natten). Människan granskar sedan.
        Formulärets värden skickas med (hx-include): det som människan har skrivit står kvar och blir underlag."""
        from . import eht_ai
        user = user_for(request)
        conn = get_db()
        try:
            _a, u = _arende_och_uppgift(conn, id, uid)
            if u["klar_at"]:
                raise HTTPException(409, "Uppgiften är redan gjord.")
            if M.bara_rektorn(u["mall"], user):
                raise HTTPException(403, REKTORNS_TEXT)
            form = await request.form()
            steg = form.get("steg") if form.get("steg") in ("svar", "fragor") else None
            falt = M.svar_falt(u["mall"]) if steg == "svar" else M.fragor_falt(u["mall"]) if steg else M.grund_falt(u["mall"])
            if not falt:
                raise HTTPException(400, "Det här fyller du i själv: AI-stödet vet inte vad som har hänt sedan dess. "
                                         "Skriv i fälten och klicka Formulera om med AI-stödet när du är klar.")
            gammal = json.loads(u["data"]) if u["data"] else {}
        finally:
            conn.close()
        ifyllt, _fel = M.las_formular(u["mall"], form)
        if steg == "svar" and not M.har_svar(ifyllt):
            raise HTTPException(400, "Skriv först svaren på frågorna eller vad som sades i samtalen. Stödord räcker. "
                                     "Det är underlaget som AI-stödet fyller i resten utifrån.")
        # "Fyll i igen": det som AI-stödet skrev förra gången räknas inte som människans text, det får skrivas om.
        if gammal.get("utkast_av") == "AI":
            for f in falt:
                if f["typ"] == "rader" and M.har_svar({f["namn"]: ifyllt.get(f["namn"])}):
                    continue  # svaren och samtalen har en människa skrivit: frågorna står kvar med dem
                if ifyllt.get(f["namn"]) == (gammal.get("utkast") or {}).get(f["namn"]):
                    ifyllt[f["namn"]] = M.tomma_varden(u["mall"])[f["namn"]]
        # AI-stödet fyller redan i formuläret i bakgrunden (ett steg blev gjort): vänta på det i stället för att fråga
        # en gång till (fel 2026-11-02: två svar samtidigt, och det sista skrev över ett inskickat formulär).
        if uid in eht_ai.PAGAR:
            raise HTTPException(409, "AI-stödet fyller redan i formuläret. Sidan visar förslaget när det är klart.")
        eht_ai.PAGAR.add(uid)
        eht_ai.PAGAR_IFYLLT[uid] = ifyllt
        try:
            ok = await eht_ai.fyll_uppgift(uid, ifyllt=ifyllt, steg=steg)
        finally:
            eht_ai.PAGAR.discard(uid)
            eht_ai.PAGAR_IFYLLT.pop(uid, None)
        if not ok:
            conn = get_db()
            try:
                nu = _uppgift(conn, id, uid)["data_"]
            finally:
                conn.close()
            # Människan sparade medan AI-stödet arbetade: då skriver AI-stödet inget, och säger det (G43).
            if nu.get("varden") or (nu.get("utkast_av") == "ANVANDARE" and nu.get("utkast_at") != gammal.get("utkast_at")):
                raise HTTPException(409, "Du sparade formuläret medan AI-stödet arbetade. Det du sparade står kvar, "
                                         "och AI-stödet ändrade inget.")
            raise HTTPException(503, "AI-stödet svarade inte. Fyll i själv, eller försök igen om en stund.")
        return Response(status_code=204, headers={"HX-Refresh": "true"})

    async def _textfalt_anrop(request, id, uid):
        """Gemensamt för Formulera om och mallen: behörighet, uppgiften, fältet och formulärets värden."""
        user_for(request)
        form = await request.form()
        conn = get_db()
        try:
            _arende(conn, id)
            u = _uppgift(conn, id, uid)
            if u["klar_at"]:
                raise HTTPException(409, "Uppgiften är redan gjord.")
        finally:
            conn.close()
        namn = str(form.get("_falt", ""))[:60]
        if not M.textfalt(u["mall"], namn):
            raise HTTPException(400, "Okänt fält.")
        ifyllt, _fel = M.las_formular(u["mall"], form)
        return u, namn, form, ifyllt

    @app.post("/api/eht/arenden/{id}/uppgifter/{uid}/formulera")
    async def eht_uppgift_formulera(request: Request, id: int, uid: int):
        """Formulera om ett textfält i uppgiftens formulär (användaren 2026-10-23). AI-stödet får fältets syfte,
        formulärets andra värden och ärendet. Inget sparas: {"text": ...}, null när texten är bra som den är."""
        from . import eht_ai
        u, namn, form, ifyllt = await _textfalt_anrop(request, id, uid)
        conn = get_db()
        try:
            ny = await eht_ai.formulera_falt(conn, id, uid, u["mall"], namn, str(form.get("_text", "")), ifyllt)
        finally:
            conn.close()
        return JSONResponse({"text": ny})

    @app.post("/api/eht/arenden/{id}/uppgifter/{uid}/mall")
    async def eht_uppgift_mall(request: Request, id: int, uid: int):
        """En mall (rubriker att skriva under) för ett textfält, anpassad efter ärendet (användaren 2026-10-23).
        {"text": ..., "ai": true} från AI-stödet, eller den vanliga mallen med "ai": false. Inget sparas."""
        from . import eht_ai
        u, namn, _form, ifyllt = await _textfalt_anrop(request, id, uid)
        conn = get_db()
        try:
            text, ai = await eht_ai.mall_for_falt(conn, id, uid, u["mall"], namn, ifyllt)
        finally:
            conn.close()
        return JSONResponse({"text": text, "ai": ai})



    # --- Anmälan utan konto -------------------------------------------------------------------------------------
    _UTAN_SPAR = {"X-Robots-Tag": "noindex", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"}

    def _anmal_sida(request, conn, v=None, fel=None, falt=None, status=200, utkast=None, token=None, valda=(), byt=None,
                    olycka=False, oro=False):
        """Formuläret. utkast och token: anmälaren har verifierat sin e-post (eht_utkast), och kan välja personer.
        byt: länken tillbaka till valet på /lamna-in syns (E1, docs/plan/2026-11-19_en_sida_samtal_notiser.md); None:
        när sidan Lämna in också tar emot filer. olycka: vägen Olycksfall (2026-11-23); oro: vägen Oro för barn eller elev."""
        from . import eht_utkast, inlamning, porten
        olycka = bool(olycka or (v or {}).get("sort_forval") == "OLYCKA")
        oro = bool(oro or (v or {}).get("sort_forval") == "ORO") and not olycka
        s_porten = None if utkast else porten.hitta(conn, request)  # P5, P6: låst adress och hjälpen
        if byt is None:
            byt = inlamning.pa(conn)
        from . import styrdokument
        from .skolregister import klass_ordning
        delar = dict(valda) if valda and isinstance(valda[0], (tuple, list)) else {x: None for x in valda}
        valda_rader = [{**dict(r), "del": delar.get(r["id"])} for r in conn.execute(
            f"SELECT id, namn, klass, titel, typ FROM person WHERE aktiv = 1 AND COALESCE(skydd, 0) = 0 "
            f"AND typ IN ('ELEV', 'PERSONAL') AND id IN ({','.join('?' * len(delar))})", list(delar))] if delar else []
        personval_url = (f"/anmal/bekrafta/{token}/personer" if utkast
                         else ("/lamna-in/anmal/personer" if s_porten else ""))
        html = render_template("anmal.html", {
            "active": "anmal", "user": None, "v": v or {}, "fel": fel, "falt": falt, "olycka": olycka, "oro": oro,
            "oro_kategorier": ORO_KATEGORIER, "anmal_hur": ANMAL_HUR, "anmal_lost": ANMAL_LOST, "upphort": UPPHORT,
            "doman": _anmal_doman(conn), "anmal_allvar": ANMAL_ALLVAR_KRANKNING, "utkast": utkast, "token_url": token,
            "valda": valda_rader, "byt": byt, "personval_url": personval_url,
            "porten": s_porten, "hjalp": porten.hjalp_ctx(conn, s_porten) if s_porten else None,
            "max_filer": ANMAL_MAX_FILER,
            "filer": (eht_utkast.filer(conn, utkast["id"]) if utkast else []),
            "plan": styrdokument.plan_lage(conn),
            "klasser": sorted([dict(r) for r in conn.execute(
                "SELECT klass, COUNT(*) AS elever FROM person WHERE typ = 'ELEV' AND aktiv = 1 "
                "AND COALESCE(skydd, 0) = 0 AND COALESCE(klass, '') <> '' "
                "GROUP BY klass")], key=lambda k: klass_ordning(k["klass"])) if (utkast or s_porten) else [],
            "idag": _nu().strftime("%Y-%m-%d"), "imorgon": (_nu() + timedelta(days=1)).strftime("%Y-%m-%d"),
            "om_tva_veckor": (_nu() + timedelta(days=14)).strftime("%Y-%m-%d"),
            "senast": (_nu() + timedelta(days=120)).strftime("%Y-%m-%d")})
        return Response(html, media_type="text/html", status_code=status, headers=_UTAN_SPAR if utkast else {"X-Robots-Tag": "noindex"})

    def _anmal_klar(ctx, status=200, background=None):
        from .api import kvitto
        html = render_template("anmal_klar.html", {"active": "anmal", "user": None, **ctx})
        return Response(html, media_type="text/html", status_code=status, headers={**_UTAN_SPAR, **kvitto(None)},
                        background=background)

    ANMAL_SIDA[0] = _anmal_sida  # sidan Lämna in visar formuläret (inlamning_rutter, E1)

    @app.get("/anmal")
    async def anmal_sida(request: Request):
        """Formuläret där personalen anmäler kränkande behandling eller oro för en elev, utan konto. Användaren
        2026-11-19: en sida för att lämna in (E1); /anmal leder till elevvägen på /lamna-in."""
        conn = get_db()
        try:
            if not anmal_pa(conn):
                raise HTTPException(404, "Anmälan på webben är inte påslagen. Kontakta skolan.")
        finally:
            conn.close()
        from fastapi.responses import RedirectResponse
        return RedirectResponse("/lamna-in?val=elev", status_code=302)

    @app.post("/anmal")
    async def anmal_skicka(request: Request):
        """Första steget: formuläret sparas som ett utkast och anmälaren får en länk för att verifiera sin e-post
        (eht_utkast, användaren 2026-11-01). Inget blir en handling förrän anmälaren skickar från länken."""
        import time
        from . import eht_utkast
        conn = get_db()
        try:
            if not anmal_pa(conn):
                raise HTTPException(404, "Anmälan på webben är inte påslagen. Kontakta skolan.")
            # Porten först (P1, P5, docs/plan/2026-11-19_porten.md): adressen är redan bekräftad. Formuläret läses först
            # därefter, så att en okänd avsändare inte kan fylla servern med en stor fil (säkerhetsgranskningen pass 03).
            from . import porten
            s = porten.hitta(conn, request)
            if not s:
                return porten.sida(conn, val="elev", status=403)
            form = await request.form(max_files=ANMAL_MAX_FILER + 1)
            v, fel, falt = anmal_las(form, doman=anmal_doman_krav(conn), epost=s["epost"])
            valda = [int(x) for x in dict.fromkeys(form.getlist("person_id")) if str(x).isdecimal()][:20]
            # Filer i elevvägen (E2): skärmbilder, mejl som PDF. Samma största storlek som Lämna in.
            from .api import MAX_FIL
            filer = []
            for f in form.getlist("filer"):
                if not hasattr(f, "read") or not (f.filename or "").strip():
                    continue
                if len(filer) >= ANMAL_MAX_FILER:
                    if not fel:
                        fel, falt = f"Bifoga högst {ANMAL_MAX_FILER} filer.", "filer"
                    break
                data = await f.read(MAX_FIL + 1)
                if not fel and len(data) > MAX_FIL:
                    fel, falt = f"Filen {f.filename} är för stor. Största storlek är {MAX_FIL // 1_000_000} MB.", "filer"
                elif not fel and not data:
                    fel, falt = f"Filen {f.filename} är tom.", "filer"
                filer.append((f.filename.strip()[:200], data, f.content_type))
            ip = request.client.host if request.client else "?"
            t = time.time()
            senaste = [x for x in _ANMAL_SENASTE.get(ip, []) if t - x < 3600]
            if not fel and len(senaste) >= 5:
                fel, falt = "Du har skickat många anmälningar på kort tid. Ring eller mejla skolan i stället.", "vad"
            if fel:
                return _anmal_sida(request, conn, v, fel, falt, 400, valda=valda)
            _ANMAL_SENASTE[ip] = senaste + [t]
            if valda:
                v["valda"] = valda
            # Bakom porten behövs inget mejl med en länk (P5): anmälaren kommer direkt till sidan där hen väljer vilka
            # det gäller och skickar (användaren 2026-11-01).
            _mejlfel, token = eht_utkast.skapa(conn, v, mejla=False, filer=filer)
        finally:
            conn.close()
        from .api import kvitto
        from urllib.parse import quote
        return Response(status_code=303, headers={"Location": f"/anmal/bekrafta/{quote(token, safe='')}", **_UTAN_SPAR,
                                                  **kvitto(None)})


    @app.get("/anmal/bekrafta/{token}")
    async def anmal_bekrafta_sida(request: Request, token: str):
        """Länken i mejlet: formuläret ifyllt, med "Din e-postadress är verifierad" och personvalet."""
        from . import eht_utkast
        conn = get_db()
        try:
            u = eht_utkast.hitta(conn, token) if anmal_pa(conn) else None
            if not u:
                return _anmal_klar({"ogiltig": True}, 404)
            return _anmal_sida(request, conn, u["v"], utkast=u, token=token, valda=u["v"].get("valda") or ())
        finally:
            conn.close()

    @app.post("/anmal/bekrafta/{token}")
    async def anmal_bekrafta(request: Request, token: str):
        """Anmälaren skickar från länken, som det var eller ändrat. Nu blir anmälan en handling (anmal_skapa)."""
        from .api import get_store
        from . import eht_utkast
        form = await request.form()
        conn = get_db()
        try:
            u = eht_utkast.hitta(conn, token) if anmal_pa(conn) else None
            if not u:
                return _anmal_klar({"ogiltig": True}, 404)
            # Anmälaren väljer bara personerna, inte deras del (användaren 2026-11-02: "ytterligare information som
            # kommer att göra det svårare att anmäla"). AI-stödet sätter delen när det sorterar anmälan (anmal_delar).
            valda = [int(x) for x in dict.fromkeys(form.getlist("person_id")) if str(x).isdecimal()][:20]
            v, fel, falt = anmal_las(form, epost=u["epost"])
            if fel:
                return _anmal_sida(request, conn, v, fel, falt, 400, utkast=u, token=token, valda=valda)
            bifogade = eht_utkast.filer(conn, u["id"], data=True)
            if not eht_utkast.anvand(conn, u["id"]):
                return _anmal_klar({"ogiltig": True}, 404)
            aid, nr = anmal_skapa(conn, get_store(), v, valda=valda)
            anmal_filer(conn, get_store(), aid, bifogade, v)
            mejlat, nummer = anmal_kvitto(conn, aid, v)
        finally:
            conn.close()
        # AI-stödet sorterar anmälan när svaret har skickats: anmälaren väntar inte (användaren 2026-10-24).
        # För olycksfall är ärendet redan direkt skapat som OLYCKA utan EHT-sortering (användaren 2026-11-23).
        from starlette.background import BackgroundTask
        from . import eht_ai
        ar_olycka = v.get("sort_forval") == "OLYCKA"
        ar_oro = v.get("sort_forval") == "ORO"
        return _anmal_klar({"nr": nr, "nummer": nummer, "mejlat": mejlat, "epost": v["epost"], "v": v,
                            "vanlig": v.get("allvar") == "ENSTAKA", "olycka": ar_olycka, "oro": ar_oro},
                           background=None if ar_olycka else BackgroundTask(eht_ai.sortera_anmalan, aid))

    @app.post("/anmal/avbryt/{token}")
    async def anmal_avbryt(request: Request, token: str):
        """Anmälaren klickade Avbryt på ett utkast (beslut av användaren 2026-11-23): arbetsmaterial och bifogade filer
        kastas direkt och personen återvänder till Personalingång (/lamna-in)."""
        from .api import kvitto
        from . import eht_utkast
        conn = get_db()
        try:
            u = eht_utkast.hitta(conn, token) if anmal_pa(conn) else None
            if not u:
                return _anmal_klar({"ogiltig": True}, 404)
            eht_utkast.kasta(conn, u["id"])
        finally:
            conn.close()
        return Response(status_code=303, headers={"Location": "/lamna-in", **_UTAN_SPAR, **kvitto(None)})

    _PERSONVAL_SENASTE = {}
    _PERSONVAL_LAS = __import__("threading").Lock()

    def _personval_sok(conn, epost, q, klass):
        """Gemensam sökning i skolregistret för personalingången (döljer skydd=1, loggar utan namn, max 60/timme per adress)."""
        from .db import logg
        from .soklista import forbered
        import time as _t
        # Högst 60 sökningar i timmen per person, den verifierade adressen, inte per dator (KR5, användaren
        # 2026-11-21): på en skola delar all personal ofta en adress utåt.
        vem, nu_t = epost.strip().lower(), _t.time()
        with _PERSONVAL_LAS:
            for k in [k for k, v_ in _PERSONVAL_SENASTE.items() if not v_ or nu_t - v_[-1] >= 3600]:
                _PERSONVAL_SENASTE.pop(k, None)
            sen = [x for x in _PERSONVAL_SENASTE.get(vem, []) if nu_t - x < 3600]
            if len(sen) >= 60:
                raise HTTPException(429, "För många sökningar. Försök igen senare.")
            _PERSONVAL_SENASTE[vem] = sen + [nu_t]
        forbered(conn)
        traffar = []
        if klass:
            traffar = [dict(r) for r in conn.execute(
                "SELECT id, namn, klass, titel, typ FROM person WHERE aktiv = 1 AND typ = 'ELEV' "
                "AND COALESCE(skydd, 0) = 0 AND klass = ? ORDER BY namn LIMIT 60",
                (klass,))]
        elif len(q) >= 2:
            esc = "%" + q.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            traffar = [dict(r) for r in conn.execute(
                "SELECT id, namn, klass, titel, typ FROM person WHERE aktiv = 1 AND typ IN ('ELEV', 'PERSONAL') "
                "AND COALESCE(skydd, 0) = 0 AND "
                "(ulower(namn) LIKE ? ESCAPE '\\' OR ulower(COALESCE(klass, '')) = ?) ORDER BY typ, klass, namn LIMIT 15",
                (esc, q.lower()))]
        if klass or len(q) >= 2:
            with conn:
                logg(conn, "SYSTEM", "READ", "person", None, kanal="anmal_personval",
                     efter=json.dumps({"antal": len(traffar), "sort": "klass" if klass else "sok"}))
        return Response(render_template("_eht_elevval.html", {"traffar": traffar, "q": q, "klass": klass, "anmal": True}),
                        media_type="text/html", headers=_UTAN_SPAR)

    @app.get("/anmal/bekrafta/{token}/personer")
    async def anmal_personval(request: Request, token: str):
        """Sökträffar i skolans register för anmälaren (htmx). Bara med en verifierad länk som gäller."""
        from . import eht_utkast
        q = " ".join(str(request.query_params.get("q", "")).split())[:80]
        klass = str(request.query_params.get("klass", "")).strip()[:20]
        conn = get_db()
        try:
            if not anmal_pa(conn):
                raise HTTPException(404, "Anmälan på webben är inte påslagen.")
            utkast = eht_utkast.hitta(conn, token)
            if not utkast:
                raise HTTPException(404, "Länken gäller inte.")
            return _personval_sok(conn, utkast["epost"], q, klass)
        finally:
            conn.close()

    @app.get("/lamna-in/anmal/personer")
    async def lamna_in_anmal_personval(request: Request):
        """Sökträffar i skolans register direkt på steg 1 i Personalingången (PT8, beslut av användaren 2026-12-04).
        Kräver aktiv Porten-session, döljer skydd=1 och begränsas per verifierad adress."""
        from . import porten
        q = " ".join(str(request.query_params.get("q", "")).split())[:80]
        klass = str(request.query_params.get("klass", "")).strip()[:20]
        conn = get_db()
        try:
            if not anmal_pa(conn):
                raise HTTPException(404, "Anmälan på webben är inte påslagen.")
            s = porten.hitta(conn, request)
            if not s:
                raise HTTPException(403, "Sidan är stängd. Öppna Personalingång med din e-postadress först.")
            return _personval_sok(conn, s["epost"], q, klass)
        finally:
            conn.close()

    @app.post("/lamna-in/anmal/granska")
    async def anmal_granska(request: Request):
        """AI-granskning och förslag till saklig formulering i Personalingångens anmälningsformulär (PT3 + PT6 + PT8,
        beslut av användaren 2026-12-04). Kräver Porten-session eller giltig utkast-token. Matchar även fullständiga
        namn i texten mot aktiva icke-skyddade personer (COALESCE(skydd, 0) = 0). Sparar ingenting."""
        from . import eht_utkast, formulera, porten
        import time as _t
        form = await request.form()
        vad = str(form.get("vad") or "").strip()
        valda_ids = [int(x) for x in dict.fromkeys(form.getlist("person_id")) if str(x).isdecimal()][:20]
        valda_namn = []
        matchade_personer = []
        conn = get_db()
        try:
            if not anmal_pa(conn):
                raise HTTPException(404, "Anmälan på webben är inte påslagen.")
            s = porten.hitta(conn, request)
            epost = s["epost"] if s else None
            if not epost:
                tok = str(form.get("token") or "").strip()
                u = eht_utkast.hitta(conn, tok) if tok else None
                epost = u["epost"] if u else None
            if not epost:
                raise HTTPException(403, "Sidan är stängd. Öppna Personalingång med din e-postadress först.")
            vem, nu_t = epost.strip().lower(), _t.time()
            with _GRANSKA_LAS:
                for k in [k for k, v_ in _GRANSKA_SENASTE.items() if not v_ or nu_t - v_[-1] >= 3600]:
                    _GRANSKA_SENASTE.pop(k, None)
                sen = [x for x in _GRANSKA_SENASTE.get(vem, []) if nu_t - x < 3600]
                if len(sen) >= 30:
                    raise HTTPException(429, "Du har kört många granskningar på kort tid. Försök igen senare.")
                _GRANSKA_SENASTE[vem] = sen + [nu_t]
            if len(vad) < 10:
                raise HTTPException(400, "Skriv minst 10 tecken om vad som har hänt innan du kontrollerar texten.",
                                    headers={"X-Fel-Falt": "vad"})
            if len(vad) > 8000:
                raise HTTPException(400, "Texten är för lång (högst 8000 tecken).", headers={"X-Fel-Falt": "vad"})
            if valda_ids:
                for r in conn.execute(
                    f"SELECT id, namn, klass, titel, typ FROM person WHERE aktiv = 1 AND COALESCE(skydd, 0) = 0 "
                    f"AND typ IN ('ELEV', 'PERSONAL') AND id IN ({','.join('?' * len(valda_ids))})",
                    valda_ids,
                ):
                    extra = r["klass"] if r["typ"] == "ELEV" else r["titel"]
                    valda_namn.append(f"{r['namn']} ({extra})" if extra else r["namn"])
            hittade, _okl = hitta_personer(conn, vad, typer=("ELEV", "PERSONAL"))
            nya_ids = [p["id"] for p in hittade if p["id"] not in set(valda_ids)]
            if nya_ids:
                for r in conn.execute(
                    f"SELECT id, namn, klass, titel, typ FROM person WHERE aktiv = 1 AND COALESCE(skydd, 0) = 0 "
                    f"AND typ IN ('ELEV', 'PERSONAL') AND id IN ({','.join('?' * len(nya_ids))}) ORDER BY typ, klass, namn",
                    nya_ids,
                ):
                    matchade_personer.append({
                        "id": r["id"],
                        "namn": r["namn"],
                        "klass": r["klass"] or r["titel"] or "",
                        "typ": r["typ"],
                    })
        finally:
            conn.close()
        samtal = str(form.get("samtal") or "").strip()[:4000]
        sort = str(form.get("sort") or "KRANKNING").strip().upper()
        res = await formulera.anmalan_granska(vad, sort=sort, samtal=samtal, valda_namn=valda_namn)
        res["matchade_personer"] = matchade_personer
        res["saknar_personer"] = (not valda_ids) and (not matchade_personer)
        return JSONResponse(res, headers=_UTAN_SPAR)

    @app.get("/plan-mot-krankande-behandling")
    async def plan_krankande(request: Request):
        """Skolans gällande plan mot kränkande behandling (6 kap. 8 § skollagen), öppen för alla (användaren
        2026-11-01: "ska finnas tillgänglig vid anmälan och även för eht"). Planen innehåller inga personuppgifter."""
        from . import styrdokument
        conn = get_db()
        try:
            g = styrdokument.gallande(conn, "plan_krankande")
            lage = styrdokument.lage(conn, "plan_krankande")
        finally:
            conn.close()
        # Rubriken står redan på sidan; texten börjar med den.
        text = re.sub(r"\A\s*# .*\n", "", g["text_md"], count=1) if g else ""
        # Tillbaka dit man kom ifrån (användaren 2026-11-02: från Elevärenden fanns ingen väg tillbaka). Sidan är öppen;
        # är man inloggad syns menyn och länken går till elevärendena eller startsidan.
        from .api import get_user
        try:
            user = get_user(request)
        except HTTPException:
            user = None
        if not user:
            tillbaka, active = ("/anmal", "Till anmälan"), "anmal"
        elif user["roll"] in ("EHT", "BESLUTSFATTARE"):
            tillbaka, active = ("/eht", "Till Elevärenden"), "eht"
        elif user["roll"] == "HUVUDMAN":
            tillbaka, active = ("/huvudman", "Till anmälningarna"), None
        else:
            tillbaka, active = ("/", "Till Idag"), None
        html = render_template("plan_krankande.html", {"active": active, "user": user, "plan": g, "lage": lage,
                                                       "plan_text": text, "tillbaka_till": tillbaka,
                                                       "skriva": styrdokument.far_arbeta(user, "plan_krankande")})
        # Utan plan: 200 med texten att den saknas, eftersom /anmal och /eht alltid länkar hit.
        return Response(html, media_type="text/html")


    def _kompl_sida(mall, ctx, status=200, utan_kvitto=False):
        html = render_template(mall, {"active": "anmal", "user": None, **ctx})
        # Koden i adressen ska inte följa med till andra sidor eller sparas (Referrer-Policy, Cache-Control).
        # utan_kvitto: samtalet fortsätter (E5); kvittot "Tack. Svaret har kommit in" gäller först när det är klart.
        from .api import kvitto
        return Response(html, media_type="text/html", status_code=status,
                        headers={"X-Robots-Tag": "noindex", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store",
                                 **(kvitto(None) if utan_kvitto else {})})

    @app.get("/komplettera/{token}")
    async def komplettera_sida(request: Request, token: str):
        """Sidan bakom länken i mejlet till anmälaren (eht_komplettera). Utan inloggning; bara frågorna."""
        from . import eht_komplettera
        conn = get_db()
        try:
            k = eht_komplettera.hitta(conn, token)
        finally:
            conn.close()
        if not k:
            return _kompl_sida("komplettera.html", {"k": None}, 404)
        action = f"/komplettera/{token}"
        if k["sort"] == "KOMPLETTERING":
            return _samtal_sida(k, action)
        return _kompl_sida("komplettera.html", _kompl_ctx(k, token, post_url=action))

    def _samtal_sida(k, action, fel=None, status=200):
        """En fråga om en anmälan är ett samtal (E5, samtal.py). Formuläret med svar per fråga tar emot svar från äldre
        sidor (POST med svar-0 …)."""
        from . import samtal
        conn = get_db()
        try:
            s = samtal.for_anmalan(conn, k)
            ctx = samtal.sidans_ctx(conn, s, action, fel=fel)
        finally:
            conn.close()
        return _kompl_sida("samtal.html", {**ctx, "rubrik": "Samtal om din anmälan"}, status, utan_kvitto=True)

    def _kompl_ctx(k, token, post_url=None, **extra):
        from . import eht_komplettera, eht_vanlig
        return {"k": k, "token_url": token, "post_url": post_url or f"/komplettera/{token}",
                "fungerar": M.FUNGERAR, "fraga": eht_komplettera.UPPF_FRAGA,
                "upprepad_val": eht_vanlig.UPPREPAD_VAL, "igen_val": eht_vanlig.IGEN_VAL,
                "imorgon": (_nu() + timedelta(days=1)).strftime("%Y-%m-%d"),
                "om_tva_veckor": (_nu() + timedelta(days=14)).strftime("%Y-%m-%d"),
                "senast": (_nu() + timedelta(days=120)).strftime("%Y-%m-%d"), **extra}

    async def _samtal_post(k, action, form):
        """Ett meddelande i samtalet, eller Jag är klar (E5). Klart: kompletteringen sparas, och sedan samma steg som
        efter ett svar i formuläret."""
        from . import eht_ai, eht_vanlig, samtal
        from .api import get_store
        from .eht_komplettera import utan_namn as eht_komplettera_utan_namn
        from starlette.background import BackgroundTasks
        conn = get_db()
        try:
            s = samtal.for_anmalan(conn, k)
            klar = form.get("val") == "klar"
            text = str(form.get("meddelande") or "").strip()
            if len(text) > samtal.MAX_TEXT:
                return _samtal_sida(k, action, fel=f"Skriv högst {samtal.MAX_TEXT} tecken i ett meddelande.", status=400)
            if not text and not klar:
                return _samtal_sida(k, action, fel="Skriv något först, eller klicka Jag är klar.", status=400)
            if text and klar:
                samtal._lagg_till(conn, s["id"], "PERSON", text)
            elif text:
                klar = await samtal.svara(conn, s, text)
            if not klar:
                return _samtal_sida(k, action)
            sista = [r for r in samtal.rader(conn, s["id"]) if r["fran"] == "AI"][-1:]
            avslut = {"vem": samtal.vem(conn, "AI"), "text": eht_komplettera_utan_namn(conn, sista[0]["text"])} \
                if sista and form.get("val") != "klar" else None  # bara när assistenten avslutade samtalet
            ids, nej = samtal.klart_anmalan(conn, get_store(), s, k)
            vanlig = bool(ids) and eht_vanlig.ar_vanlig(conn, k["arende_id"])
            if vanlig and nej:
                eht_vanlig.kontrollera(conn, k["arende_id"])
        finally:
            conn.close()
        bg = BackgroundTasks()
        if vanlig and not nej:
            bg.add_task(eht_ai.sortera_anmalan, k["arende_id"], igen=True, fraga=True)
        elif not nej:
            for aid in ids:
                bg.add_task(eht_ai.fyll_arende, aid)
        resp = _kompl_sida("komplettera_klar.html", {"nej": nej, "sort": "KOMPLETTERING", "svar": [], "vanlig": vanlig,
                                                     "steg": None, "ny_dag": "", "samtal": True, "avslut": avslut})
        resp.background = bg
        return resp

    async def _komplettera_hantera_post(conn, k, token, action, form):
        """Gemensam POST-hantering för /komplettera/{token} och /lamna-in/mina/komplettera/{kid}."""
        from . import eht_komplettera, eht_ai, eht_vanlig
        from .api import get_store
        from starlette.background import BackgroundTasks
        if k["sort"] == "KOMPLETTERING" and ("meddelande" in form or form.get("val") == "klar"):
            conn.close()
            return await _samtal_post(k, action, form)
        nej = str(form.get("val") or "") == "nej"
        svar = [str(form.get(f"svar-{i}") or "").strip()[:4000] for i in range(len(k["fragor_"]))]
        ovrigt = str(form.get("ovrigt") or "").strip()[:4000]
        igen, ny_dag = str(form.get("igen") or ""), str(form.get("ny_uppfoljning") or "")
        if k["sort"] == "UPPREPAD":
            # Anmälaren avgör om det är en upprepad kränkning (eht_vanlig, användaren 2026-11-01).
            val = str(form.get("upprepad") or "")
            if val not in eht_vanlig.UPPREPAD_VAL:
                return _kompl_sida("komplettera.html", _kompl_ctx(k, token, post_url=action, fel="Svara om det är en upprepad kränkning."), 400)
            eht_vanlig.svara_upprepning(conn, k, val, ovrigt)
            return _kompl_sida("komplettera_klar.html", {"sort": "UPPREPAD", "svar": [val], "nej": False})
        if k["sort"] == "UPPFOLJNING":
            # Uppföljningen: har kränkningen upphört? Ett av svaren i steget Följ upp (eht_mallar.FUNGERAR).
            nej, svar = False, [str(form.get("fungerar") or "")]
            if svar[0] not in M.FUNGERAR:
                return _kompl_sida("komplettera.html", _kompl_ctx(k, token, post_url=action, fel="Svara om det har upphört."), 400)
            # En enstaka kränkning som inte har slutat: rektorn ska få veta, eller en ny dag (eht_vanlig).
            if k["vanlig"] and svar[0] != M.FUNGERAR[0]:
                if igen not in eht_vanlig.IGEN_VAL:
                    return _kompl_sida("komplettera.html", _kompl_ctx(k, token, post_url=action, fel="Svara om rektorn ska få veta.",
                                                                      falt="igen"), 400)
                if igen not in eht_vanlig.IGEN_ALLVAR:
                    try:
                        dag = date.fromisoformat(ny_dag)
                    except ValueError:
                        dag = None
                    if not dag or not _nu().date() < dag <= _nu().date() + timedelta(days=120):
                        return _kompl_sida("komplettera.html", _kompl_ctx(
                            k, token, post_url=action, fel="Välj en dag efter i dag och inom fyra månader.", falt="ny_uppfoljning"), 400)
        elif not nej and not any(svar) and not ovrigt:
            return _kompl_sida("komplettera.html", {"k": k, "token_url": token, "post_url": action,
                                                    "fel": "Skriv ett svar, eller klicka Jag har inget mer att lägga till."}, 400)
        ids = eht_komplettera.svara(conn, get_store(), k, svar, ovrigt, nej)
        vanlig, steg = bool(ids) and eht_vanlig.ar_vanlig(conn, k["arende_id"]), None
        if vanlig and k["sort"] == "UPPFOLJNING":
            if svar[0] == M.FUNGERAR[0]:
                steg = eht_vanlig.kontrollera(conn, k["arende_id"])
            else:
                steg = eht_vanlig.efter_uppfoljning(conn, k["arende_id"], igen, ny_dag)
        elif vanlig and nej:
            steg = eht_vanlig.kontrollera(conn, k["arende_id"])
        # Svaret är nytt underlag: AI-stödet fyller i formulären igen (bara de som ingen människa har sparat).
        bg = BackgroundTasks()
        if vanlig and not nej and k["sort"] == "KOMPLETTERING":
            # En enstaka kränkning: AI-stödet läser igen, frågar om något fortfarande saknas, och tar nästa steg.
            bg.add_task(eht_ai.sortera_anmalan, k["arende_id"], igen=True, fraga=True)
        elif not nej and k["sort"] != "UPPFOLJNING":  # uppföljningen förifyller koden (forifyll), inte AI-stödet
            for aid in ids:
                bg.add_task(eht_ai.fyll_arende, aid)
        resp = _kompl_sida("komplettera_klar.html", {"nej": nej, "sort": k["sort"], "svar": svar, "vanlig": vanlig,
                                                     "steg": steg, "ny_dag": ny_dag})
        resp.background = bg
        return resp

    @app.post("/komplettera/{token}")
    async def komplettera_svara(request: Request, token: str):
        """Anmälaren svarar, eller säger att hen inte har mer att lägga till. Länken gäller bara en gång."""
        import time
        from . import eht_komplettera
        ip = request.client.host if request.client else "?"
        t = time.time()
        senaste = [x for x in _KOMPL_SENASTE.get(ip, []) if t - x < 3600]
        if len(senaste) >= 20:
            return _kompl_sida("komplettera.html", {"k": None}, 429)
        _KOMPL_SENASTE[ip] = senaste + [t]
        form = await request.form()
        conn = get_db()
        try:
            k = eht_komplettera.hitta(conn, token)
            if not k:
                return _kompl_sida("komplettera.html", {"k": None}, 404)
            return await _komplettera_hantera_post(conn, k, token, f"/komplettera/{token}", form)
        finally:
            conn.close()

    @app.get("/lamna-in/mina/komplettera/{kid}")
    async def mina_komplettera_sida(request: Request, kid: int):
        """Komplettering/uppföljning öppnad direkt från /lamna-in/mina via verifierad porten-session (P1-EXT-02)."""
        from . import eht_komplettera, porten as pt
        conn = get_db()
        try:
            p = pt.hitta(conn, request)
            if not p:
                return pt.sida(conn, val="mina", status=403)
            k = eht_komplettera.hitta_for_epost(conn, kid, p["epost"])
        finally:
            conn.close()
        if not k:
            return _kompl_sida("komplettera.html", {"k": None}, 404)
        action = f"/lamna-in/mina/komplettera/{kid}"
        if k["sort"] == "KOMPLETTERING":
            return _samtal_sida(k, action)
        return _kompl_sida("komplettera.html", _kompl_ctx(k, "", post_url=action))

    @app.post("/lamna-in/mina/komplettera/{kid}")
    async def mina_komplettera_svara(request: Request, kid: int):
        """Svar på komplettering/uppföljning via /lamna-in/mina (P1-EXT-02)."""
        import time
        from . import eht_komplettera, porten as pt
        form = await request.form()
        conn = get_db()
        try:
            p = pt.hitta(conn, request)
            if not p:
                return pt.sida(conn, val="mina", status=403)
            ip = request.client.host if request.client else "?"
            t = time.time()
            senaste = [x for x in _KOMPL_SENASTE.get(ip, []) if t - x < 3600]
            if len(senaste) >= 20:
                return _kompl_sida("komplettera.html", {"k": None}, 429)
            _KOMPL_SENASTE[ip] = senaste + [t]
            k = eht_komplettera.hitta_for_epost(conn, kid, p["epost"])
            if not k:
                return _kompl_sida("komplettera.html", {"k": None}, 404)
            return await _komplettera_hantera_post(conn, k, "", f"/lamna-in/mina/komplettera/{kid}", form)
        finally:
            conn.close()

    @app.post("/api/eht/arenden/{id}/komplettering")
    async def eht_be_om_komplettering(request: Request, id: int):
        """Elevhälsan ber anmälaren (personal) om mer information, med en säker länk i ett mejl (eht_komplettera)."""
        from . import eht_komplettera
        user = user_for(request)
        if user.get("visa_som_av"):
            raise HTTPException(403, "Du ser Autodiarium som någon annan och kan inte ändra ärendet.")
        form = await request.form()
        fragor = [x for x in str(form.get("fragor") or "").splitlines() if x.strip()]
        conn = get_db()
        try:
            _arende(conn, id)
            token, hinder = eht_komplettera.skapa(conn, id, fragor, av="ANVANDARE", aktor_id=user["id"])
        finally:
            conn.close()
        if hinder:
            raise HTTPException(400, hinder)
        return Response(status_code=204, headers={"HX-Refresh": "true"})

    @app.post("/api/eht/arenden/{id}/sortera")
    async def eht_sortera(request: Request, id: int):
        """Låt AI-stödet sortera anmälan nu (om det inte blev gjort när den kom in), eller igen."""
        from . import eht_ai
        user = require_role(request, "BESLUTSFATTARE", "EHT")
        if user.get("visa_som_av"):
            raise HTTPException(403, "Du ser Autodiarium som någon annan och kan inte ändra ärendet.")
        conn = get_db()
        try:
            a = _arende(conn, id)
            if not json.loads(a.get("anmalan_data") or "{}").get("original"):
                if not forbered_anmalan_fran_handling(conn, id):
                    raise HTTPException(400, "Ärendet saknar en anmälan eller inkommen handling att sortera.")
            ok = await eht_ai.sortera_anmalan(id, conn=conn, igen=True)
        finally:
            conn.close()
        if not ok:
            raise HTTPException(503, "AI-stödet svarade inte. Försök igen om en stund, eller läs anmälan och välj själv.")
        return Response(status_code=204, headers={"HX-Refresh": "true"})

    # --- Elever och personal: skolregistret, Elevkortet och personalkortet (användaren 2026-10-21) ---------------
    def _historik(conn, arende_ids, max_antal=40):
        from .service import huvudman_ord
        """Det som har hänt i ärendena, nyast först: öppnat, uppgifter gjorda, handlingar, avslutat."""
        if not arende_ids:
            return []
        q = ",".join("?" * len(arende_ids))
        namn = {r[0]: r[1] for r in conn.execute("SELECT id, namn FROM anvandare")}
        h = []
        for a in conn.execute(f"SELECT id, arende_nr, rubrik, oppnad_at, avslutad_at, avslut_anteckning FROM arende WHERE id IN ({q})", arende_ids):
            h.append({"at": a["oppnad_at"], "arende": a["arende_nr"], "arende_id": a["id"], "text": f"Ärendet öppnades: {a['rubrik']}", "slag": "in"})
            if a["avslutad_at"]:
                h.append({"at": a["avslutad_at"], "arende": a["arende_nr"], "arende_id": a["id"],
                          "text": "Ärendet avslutades" + (f": {a['avslut_anteckning']}" if a["avslut_anteckning"] else ""), "slag": "klar"})
        for u in conn.execute(f"SELECT u.arende_id, a.arende_nr, u.text, u.klar_at, u.klar_av FROM arende_uppgift u "
                              f"JOIN arende a ON a.id = u.arende_id WHERE u.arende_id IN ({q}) AND u.klar_at IS NOT NULL", arende_ids):
            h.append({"at": u["klar_at"], "arende": u["arende_nr"], "arende_id": u["arende_id"],
                      "text": huvudman_ord(u["text"]) + (f" ({namn.get(u['klar_av'])})" if u["klar_av"] in namn else ""),
                      "slag": "samla"})
        for d in conn.execute(f"SELECT h.arende_id, a.arende_nr, h.beskrivning, COALESCE(h.inkom_at, h.upprattad_at) AS at, h.riktning "
                              f"FROM handling h JOIN arende a ON a.id = h.arende_id WHERE h.arende_id IN ({q}) "
                              f"AND h.makulerad_at IS NULL AND h.gallrad_at IS NULL", arende_ids):
            h.append({"at": d["at"], "arende": d["arende_nr"], "arende_id": d["arende_id"],
                      "text": ("Inkom: " if d["riktning"] == "INKOMMEN" else "") + (d["beskrivning"] or "Handling"), "slag": "prova"})
        h.sort(key=lambda x: str(x["at"] or ""), reverse=True)
        return h[:max_antal]

    @app.get("/eht/personer/val")
    async def eht_personval(request: Request):
        """Sökträffar för att lägga till en deltagare ur registret (htmx, på ärendesidan). Med ny=1: elever att välja
        i Nytt elevärende, innan ärendet finns (användaren 2026-10-23: eleven väljs där rubriken skrivs)."""
        user_for(request)
        q = " ".join(str(request.query_params.get("q", "")).split())[:80]
        aid = str(request.query_params.get("arende", ""))
        ny = request.query_params.get("ny") == "1"
        if not ny and not aid.isdecimal():
            raise HTTPException(400, "Ärendet saknas.")
        conn = get_db()
        try:
            from .soklista import forbered
            forbered(conn)
            if ny:
                traffar = []
                klass = str(request.query_params.get("klass", "")).strip()[:20]
                if klass:
                    traffar = [dict(r) for r in conn.execute(
                        "SELECT p.id, p.namn, p.klass FROM person p WHERE p.aktiv = 1 AND p.typ = 'ELEV' AND p.klass = ? "
                        "ORDER BY p.namn LIMIT 60", (klass,))]
                    return Response(render_template("_eht_elevval.html", {"traffar": traffar, "q": "", "klass": klass}),
                                    media_type="text/html")
                if len(q) >= 2:
                    esc = "%" + q.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
                    traffar = [dict(r) for r in conn.execute(
                        "SELECT p.id, p.namn, p.klass FROM person p WHERE p.aktiv = 1 AND p.typ = 'ELEV' AND "
                        "(ulower(p.namn) LIKE ? ESCAPE '\\' OR ulower(p.klass) = ?) ORDER BY p.klass, p.namn LIMIT 15",
                        (esc, q.lower()))]
                return Response(render_template("_eht_elevval.html", {"traffar": traffar, "q": q}), media_type="text/html")
            _arende(conn, int(aid))
            klass = str(request.query_params.get("klass", "")).strip()[:20]
            traffar = []
            if klass:
                traffar = [dict(r) for r in conn.execute(
                    "SELECT p.id, p.typ, p.namn, p.klass, p.titel, EXISTS(SELECT 1 FROM arende_deltagare d WHERE d.arende_id = ? "
                    "AND d.person_id = p.id) AS med FROM person p WHERE p.aktiv = 1 AND ulower(p.klass) = ? "
                    "ORDER BY p.typ, p.klass, p.namn LIMIT 60", (int(aid), klass.lower()))]
            elif len(q) >= 2:
                esc = "%" + q.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
                traffar = [dict(r) for r in conn.execute(
                    "SELECT p.id, p.typ, p.namn, p.klass, p.titel, EXISTS(SELECT 1 FROM arende_deltagare d WHERE d.arende_id = ? "
                    "AND d.person_id = p.id) AS med FROM person p WHERE p.aktiv = 1 AND (ulower(p.namn) LIKE ? ESCAPE '\\' "
                    "OR ulower(p.klass) = ?) ORDER BY p.typ, p.klass, p.namn LIMIT 60", (int(aid), esc, q.lower()))]
            klass_vald = bool(klass) or (bool(traffar) and all((t["klass"] or "").lower() == q.lower() for t in traffar))
            html = render_template("_eht_personval.html", {
                "traffar": traffar, "q": "" if klass else q, "klass": klass, "aid": int(aid), "klass_vald": klass_vald
            })
            return Response(html, media_type="text/html")
        finally:
            conn.close()

    @app.get("/eht/personer/{pid}")
    async def eht_kort(request: Request, pid: int):
        """Elevkortet eller personalkortet: bakgrund och tidigare elevärenden. Varje visning loggas (utan namn)."""
        from .db import logg
        from .service import ARENDE_TYPER, ELEVARENDE_TYPER, DELTAGAR_ROLLER
        user = user_for(request)
        conn = get_db()
        try:
            p = conn.execute("SELECT * FROM person WHERE id = ?", (pid,)).fetchone()
            if not p:
                raise HTTPException(404, "Personen finns inte i registret.")
            p = dict(p)
            mentorer = [dict(r) for r in conn.execute(
                "SELECT m.id, m.namn, m.titel, m.epost FROM person_mentor pm JOIN person m ON m.id = pm.mentor_id "
                "WHERE pm.elev_id = ? ORDER BY m.namn", (pid,))]
            elever = [dict(r) for r in conn.execute(
                "SELECT e.id, e.namn, e.klass FROM person_mentor pm JOIN person e ON e.id = pm.elev_id "
                "WHERE pm.mentor_id = ? AND e.aktiv = 1 ORDER BY e.klass, e.namn", (pid,))]
            vardnadshavare = [dict(r) for r in conn.execute(
                "SELECT v.id, v.namn, v.epost, v.telefon, v.aktiv, pv.kalla FROM person_vardnadshavare pv "
                "JOIN person v ON v.id = pv.vh_id WHERE pv.elev_id = ? ORDER BY v.namn", (pid,))]
            barn = [dict(r) for r in conn.execute(
                "SELECT e.id, e.namn, e.klass FROM person_vardnadshavare pv JOIN person e ON e.id = pv.elev_id "
                "WHERE pv.vh_id = ? ORDER BY e.namn", (pid,))]
            from .skolregister_gallring import kontakt_visas
            visa_kontakt = kontakt_visas(conn, pid)
            if not visa_kontakt:
                p.update(epost=None, telefon=None)
                vardnadshavare = [{**v, "epost": None, "telefon": None} for v in vardnadshavare]
            arenden = _arenden_for(conn, p)
            # Personalkortet: också de öppna ärendena för elever hen är mentor för.
            mentors_arenden = []
            if elever:
                for e in elever:
                    for a in _arenden_for(conn, e):
                        if a["status"] == "OPPEN":
                            mentors_arenden.append({**a, "elev": e["namn"], "elev_id": e["id"]})
            historik = _historik(conn, [a["id"] for a in arenden])
            klasskamrater = conn.execute("SELECT COUNT(*) FROM person WHERE klass = ? AND typ = 'ELEV' AND aktiv = 1",
                                         (p["klass"],)).fetchone()[0] if p["klass"] else 0
            with conn:
                logg(conn, "ANVANDARE", "READ", "person", pid, kanal="EHT", aktor_id=str(user["id"]))
            from .skolregister import KON, ar_forskola
            ar_forskola_person = p["typ"] == "ELEV" and ar_forskola(p.get("klass"), p.get("enhet"), conn)
            personal_lista = [dict(r) for r in conn.execute(
                "SELECT id, namn, titel FROM person WHERE typ = 'PERSONAL' AND aktiv = 1 ORDER BY namn"
            )]
            html = render_template("eht_kort.html", {
                "active": "eht-sok", "user": user, "p": p, "visa_kontakt": visa_kontakt, "KON": KON, "mentorer": mentorer, "elever": elever, "arenden": arenden,
                "mentors_arenden": mentors_arenden, "historik": historik, "vardnadshavare": vardnadshavare, "barn": barn, "klasskamrater": klasskamrater,
                "typer": {k: ARENDE_TYPER[k] for k in ELEVARENDE_TYPER}, "deltagar_roller": DELTAGAR_ROLLER,
                "allvar_val": M.ALLVAR, "larm_skal": LARM_SKAL,
                "oppna": sum(1 for a in arenden if a["status"] == "OPPEN"),
                "ar_forskola_person": ar_forskola_person,
                "personal_lista": personal_lista,
                "aktuell_mentor_id": mentorer[0]["id"] if mentorer else None,
            })
            return Response(html, media_type="text/html")
        finally:
            conn.close()

    @app.post("/api/eht/arenden/{id}/deltagare-person")
    async def eht_deltagare_person(request: Request, id: int):
        """Lägg till en elev eller någon i personalen ur skolregistret som deltagare i elevärendet."""
        user = user_for(request)
        conn = get_db()
        try:
            _arende(conn, id)
        finally:
            conn.close()
        form = await request.form()
        pid = str(form.get("person_id", "") or "")
        roll = str(form.get("roll", "") or "") or None
        # Delen i det som hände (användaren 2026-11-02): bara den utsatta eleven får ett eget ärende.
        del_roll = str(form.get("del_roll", "") or "") or None
        from .service import DELTAGAR_ROLLER
        if not pid.isdecimal():
            raise HTTPException(400, "Välj en person i listan.")
        if roll and roll not in DELTAGAR_ROLLER:
            raise HTTPException(400, "Välj en roll i listan.")
        if del_roll and del_roll not in DEL_ROLLER:
            raise HTTPException(400, "Välj vad personen har för del i det som hände.")
        conn = get_db()
        try:
            _arende(conn, id)
            did = deltagare_fran_person(conn, id, int(pid), ("ANVANDARE", str(user["id"])), roll, del_roll=del_roll)
            if did is None:
                raise HTTPException(409, "Personen finns inte i registret eller är redan med i ärendet eller händelsen.")
            # En elev till får ett eget ärende i samma händelse (användaren 2026-10-24): visa vilket.
            hamnade = conn.execute("SELECT arende_id FROM arende_deltagare WHERE id = ?", (did,)).fetchone()[0]
            if hamnade != id:
                return JSONResponse({"id": did, "arende_id": hamnade},
                                    headers={"HX-Redirect": f"/eht/arenden/{id}?eget={hamnade}#handelse"})
            return JSONResponse({"id": did}, headers={"HX-Refresh": "true"})
        finally:
            conn.close()

    @app.post("/api/eht/arenden/{id}/deltagare/{did}/del")
    async def eht_deltagare_del(request: Request, id: int, did: int):
        """Ändra en deltagares del i det som hände (utsatt, utsatte någon, såg det). Användaren 2026-11-02: "hur ändrar
        man den om den inte stämmer"."""
        from .service import deltagare_del_satt, ArendeStangt
        user = user_for(request)
        form = await request.form()
        conn = get_db()
        try:
            _arende(conn, id)
            try:
                deltagare_del_satt(conn, id, did, str(form.get("del_roll") or ""), ("ANVANDARE", str(user["id"])))
            except LookupError as e:
                raise HTTPException(404, str(e))
            except ArendeStangt as e:
                raise HTTPException(409, str(e))
            except ValueError as e:
                raise HTTPException(400, str(e))
            return Response(status_code=204, headers={"HX-Refresh": "true"})
        finally:
            conn.close()

    @app.post("/api/eht/arenden/{id}/dela")
    async def eht_dela(request: Request, id: int):
        """Dela ett äldre elevärende med flera elever: varje elev utom den första får ett eget ärende i samma händelse
        (användaren 2026-10-24, sekretess). Handlingarna och det ifyllda står kvar i det här ärendet."""
        from .service import dela_per_elev
        user = user_for(request)
        if user.get("visa_som_av"):
            raise HTTPException(403, "Du ser Autodiarium som någon annan och kan inte ändra ärendet.")
        conn = get_db()
        try:
            _arende(conn, id)
            nya = dela_per_elev(conn, id, ("ANVANDARE", str(user["id"])))
            if not nya:
                raise HTTPException(409, "Ärendet har bara en elev. Det finns inget att dela.")
            return JSONResponse({"nya": nya}, headers={"HX-Redirect": f"/eht/arenden/{id}?delat={len(nya)}#handelse"})
        finally:
            conn.close()


    # --- Vårdnadshavare för hand (användaren 2026-10-22: finns inte i Google; InfoMentor eller för hand) -----------
    @app.post("/api/eht/personer/{pid}/vardnadshavare")
    async def eht_vh_ny(request: Request, pid: int):
        """Lägg till en vårdnadshavare till eleven. Finns redan någon med samma e-post kopplas den personen."""
        import uuid
        from .db import logg
        user = user_for(request)
        form = await request.form()
        v = {k: " ".join(str(form.get(k) or "").split()) for k in ("fornamn", "efternamn", "epost", "telefon")}
        for k, gr in (("fornamn", 100), ("efternamn", 100), ("epost", 200), ("telefon", 40)):
            if len(v[k]) > gr:
                raise HTTPException(400, "Texten är för lång.", headers={"X-Fel-Falt": f"vh-{k}"})
        if len(v["fornamn"]) < 1 or len(v["efternamn"]) < 1:
            raise HTTPException(400, "Skriv förnamn och efternamn.", headers={"X-Fel-Falt": "vh-fornamn" if not v["fornamn"] else "vh-efternamn"})
        if v["epost"] and (v["epost"].count("@") != 1 or "." not in v["epost"].split("@")[1]):
            raise HTTPException(400, "E-postadressen ser inte rätt ut.", headers={"X-Fel-Falt": "vh-epost"})
        conn = get_db()
        try:
            e = conn.execute("SELECT id FROM person WHERE id = ? AND typ = 'ELEV'", (pid,)).fetchone()
            if not e:
                raise HTTPException(404, "Eleven finns inte i registret.")
            with conn:
                finns = conn.execute("SELECT id FROM person WHERE typ = 'VARDNADSHAVARE' AND lower(epost) = lower(?) AND ? != ''",
                                     (v["epost"], v["epost"])).fetchone()
                if finns:
                    vid = finns[0]
                else:
                    vid = conn.execute(
                        "INSERT INTO person (typ, kalla, extern_id, epost, namn, fornamn, efternamn, telefon, synkad_at) "
                        "VALUES ('VARDNADSHAVARE', 'MANUELL', ?, ?, ?, ?, ?, ?, ?)",
                        (uuid.uuid4().hex, v["epost"].lower() or None, f"{v['fornamn']} {v['efternamn']}", v["fornamn"],
                         v["efternamn"], v["telefon"] or None, _nu().isoformat(timespec="seconds"))).lastrowid
                    logg(conn, "ANVANDARE", "CREATE", "person", vid, efter=json.dumps({"typ": "VARDNADSHAVARE"}),
                         kanal="EHT", aktor_id=str(user["id"]))
                if conn.execute("INSERT OR IGNORE INTO person_vardnadshavare (elev_id, vh_id, kalla) VALUES (?, ?, 'MANUELL')",
                                (pid, vid)).rowcount == 0:
                    raise HTTPException(409, "Vårdnadshavaren finns redan på Elevkortet.")
                logg(conn, "ANVANDARE", "CREATE", "person_vardnadshavare", pid, efter=json.dumps({"vh_id": vid}),
                     kanal="EHT", aktor_id=str(user["id"]))
            return JSONResponse({"id": vid}, headers={"HX-Refresh": "true"})
        finally:
            conn.close()

    @app.post("/api/eht/personer/{pid}/vardnadshavare/{vid}/ta-bort")
    async def eht_vh_ta_bort(request: Request, pid: int, vid: int):
        """Ta bort kopplingen mellan eleven och vårdnadshavaren (personen finns kvar för ärendenas historik)."""
        from .db import logg
        user = user_for(request)
        conn = get_db()
        try:
            with conn:
                if conn.execute("DELETE FROM person_vardnadshavare WHERE elev_id = ? AND vh_id = ?", (pid, vid)).rowcount == 0:
                    raise HTTPException(404, "Kopplingen finns inte.")
                logg(conn, "ANVANDARE", "DELETE", "person_vardnadshavare", pid, fore=json.dumps({"vh_id": vid}),
                     kanal="EHT", aktor_id=str(user["id"]))
            return JSONResponse({"ok": True}, headers={"HX-Refresh": "true"})
        finally:
            conn.close()

    @app.post("/api/eht/personer/{pid}/kon")
    async def eht_person_kon(request: Request, pid: int):
        """Elevens kön, för statistikens urval (användaren 2026-10-24). FLICKA, POJKE, ANNAT eller tomt (uppgift saknas).
        Loggraden säger bara att en uppgift ändrades, som för skyddet."""
        from .skolregister import KON
        from .db import logg
        user = user_for(request)
        if user.get("visa_som_av"):
            raise HTTPException(403, "Du ser Autodiarium som någon annan och kan inte ändra kortet.")
        form = await request.form()
        kon = str(form.get("kon") or "")
        if kon and kon not in KON:
            raise HTTPException(400, "Välj ett kön i listan.")
        conn = get_db()
        try:
            with conn:
                if not conn.execute("SELECT 1 FROM person WHERE id = ? AND typ = 'ELEV'", (pid,)).fetchone():
                    raise HTTPException(404, "Eleven finns inte i registret.")
                if conn.execute("UPDATE person SET kon = ? WHERE id = ? AND COALESCE(kon, '') != ?",
                                (kon or None, pid, kon)).rowcount:
                    logg(conn, "ANVANDARE", "UPDATE", "person", pid, kanal="EHT", aktor_id=str(user["id"]),
                         orsak="En uppgift på kortet ändrades.")
        finally:
            conn.close()
        from datetime import datetime as _dt
        return Response(f"Sparat kl. {_dt.now().strftime('%H.%M')}.", media_type="text/plain")

    @app.post("/api/eht/personer/{pid}/skydd")
    async def eht_person_skydd(request: Request, pid: int):
        """Skyddade personuppgifter: ja eller nej (användaren 2026-10-23). Elevhälsan och rektorn sätter flaggan på kortet."""
        from .service import person_skydd_satt
        user = user_for(request)
        form = await request.form()
        conn = get_db()
        try:
            try:
                person_skydd_satt(conn, user, pid, form.get("skydd") == "1")
            except ValueError as e:
                raise HTTPException(404, str(e))
            return JSONResponse({"ok": True}, headers={"HX-Refresh": "true"})
        finally:
            conn.close()

    @app.post("/api/eht/personer")
    async def eht_person_ny(request: Request):
        """Lägg till ett barn/en elev eller personal för hand i skolregistret (EHT, BESLUTSFATTARE)."""
        from fastapi.responses import RedirectResponse
        from . import skolregister_import as SI
        user = user_for(request)
        if user.get("visa_som_av"):
            raise HTTPException(403, "Du ser Autodiarium som någon annan och kan inte ändra registret.")
        form = await request.form()
        conn = get_db()
        try:
            try:
                ny_id = SI.skapa_person_manuell(
                    conn,
                    typ=form.get("typ") or "ELEV",
                    namn=form.get("namn"),
                    klass=form.get("klass") or form.get("avdelning"),
                    enhet=form.get("enhet"),
                    titel=form.get("titel"),
                    epost=form.get("epost"),
                    telefon=form.get("telefon"),
                    kon=form.get("kon"),
                    mentor_id=form.get("mentor_id"),
                    aktor=("ANVANDARE", str(user["id"])),
                    kanal="EHT",
                )
            except ValueError as e:
                msg, falt = e.args[0] if isinstance(e.args[0], tuple) else (str(e), "namn")
                raise HTTPException(400, msg, headers={"X-Fel-Falt": falt})
            if request.headers.get("hx-request") == "true":
                return JSONResponse({"id": ny_id}, headers={"HX-Redirect": f"/eht/personer/{ny_id}"})
            return RedirectResponse(f"/eht/personer/{ny_id}", status_code=303)
        finally:
            conn.close()

    @app.post("/api/eht/personer/{pid}/andra")
    async def eht_person_andra(request: Request, pid: int):
        """Ändra avdelning/klass, enhet, titel, mentor eller aktiv-status på MANUELL/IMPORT-rader (EHT, BESLUTSFATTARE)."""
        from . import skolregister_import as SI
        user = user_for(request)
        if user.get("visa_som_av"):
            raise HTTPException(403, "Du ser Autodiarium som någon annan och kan inte ändra kortet.")
        form = dict(await request.form())
        if "avdelning" in form and "klass" not in form:
            form["klass"] = form["avdelning"]
        conn = get_db()
        try:
            try:
                res = SI.uppdatera_person(conn, pid, form, aktor=("ANVANDARE", str(user["id"])), kanal="EHT")
            except LookupError as e:
                raise HTTPException(404, str(e))
            except PermissionError as e:
                raise HTTPException(409, str(e))
            except ValueError as e:
                msg, falt = e.args[0] if isinstance(e.args[0], tuple) else (str(e), "klass")
                raise HTTPException(400, msg, headers={"X-Fel-Falt": falt})
            return JSONResponse(res, headers={"HX-Refresh": "true"})
        finally:
            conn.close()
