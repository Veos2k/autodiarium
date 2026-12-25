"""Huvudmannens ansvar: styrelsen begär en redovisning av rektorn, läser svaret och skriver sin bedömning
(docs/plan/2026-11-15_huvudmannens_ansvar.md, HA1–HA5).

Skollagen 6 kap. 10 a § ger huvudmannen skyldigheten att utreda och vidta åtgärder; rektorn gör arbetet. Här kontrollerar
och följer styrelsen upp det, i stället för att "kontakta rektorn". Varje sak styrelsen gör blir en rad i huvudman_steg,
en upprättad handling i ärendet, en rad i loggen utan namn och fritext, och en notis och ett mejl med bara en länk (R1).
Styrelsen ser aldrig namn (H1): rektorns svar tvättas i två steg innan styrelsen ser det (H5). Ett alias som styrelsen
skriver blir personens namn för rektorn och i handlingen (H9).

Styrelsen beslutar. Registratorn och systemadministratören får föra in styrelsens beslut, rektorn aldrig (HB2, R8).
Det registratorn skriver med namn sparas med alias för styrelsen (R7). Personalens namn kan styrelsen se i en anmälan om
kränkning, med ett skäl som loggas; elevernas och vårdnadshavarnas aldrig (HB3).
"""
import json
import re

from fastapi import HTTPException

BEDOMNING = {"RACKER": "Räcker: utredningen och åtgärderna räcker",
             "RACKER_INTE": "Räcker inte: mer behöver göras",
             "BRIST": "Brist i verksamheten (skollagen 4 kap. 7 §)"}
BESLUTSFORM = {"SAMMANTRADE": "Styrelsen beslutade på ett sammanträde", "DELEGATION": "Beslutat enligt delegation"}
STYRELSEN = ("HUVUDMAN", "ADMIN", "SYSADMIN")  # får föra in styrelsens steg (HB2); rektorn aldrig (R8)
BEDOMA_SORTER = ("KRANKNING",)  # huvudmannen ska själv utreda: skollagen 6 kap. 10 a § (HB1)
BEGARAN_DAGAR = 10  # förslag i formuläret; lagen säger "skyndsamt" (val (c) i planen)
TEXT_MAX = 2000
VANTAR = "AI-stödet tar bort namnen ur texten innan den visas. Det tar oftast några minuter."


def _nu():
    from .service import stockholm_now
    return stockholm_now()


def anmalan(conn, rid):
    r = conn.execute("SELECT * FROM huvudman_anmalan WHERE id = ?", (rid,)).fetchone()
    if not r:
        raise HTTPException(404, "Anmälan finns inte.")
    return dict(r)


def _arende(conn, aid):
    return dict(conn.execute("SELECT * FROM arende WHERE id = ?", (aid,)).fetchone())


def alias_till_namn(conn, aid, text):
    """Styrelsens text för skolan: varje alias för en person i ärendet (Elev 17, Elev A) blir personens namn (H9)."""
    from . import eht_anonym
    namn_for = {}
    for namn, alias in eht_anonym.alias_karta(conn, aid).items():
        if alias not in ("[namn]", eht_anonym.KLASS) and len(namn) > len(namn_for.get(alias, "")):  # [klass] står kvar (K13)
            namn_for[alias] = namn
    for alias in sorted(namn_for, key=len, reverse=True):
        text = re.sub(r"(?<!\w)" + re.escape(alias) + r"(?!\w)", namn_for[alias], text)
    return text


def till_alias(conn, aid, user, text):
    """Texten som styrelsen ser. Skriver registratorn med namn, blir namnen alias (R7). Styrelsens egen text är redan
    utan namn."""
    if not text or user.get("roll") == "HUVUDMAN":
        return text
    from . import eht_anonym
    return eht_anonym.tvatta(text, eht_anonym.alias_karta(conn, aid))


def _handling(conn, user, arende, rubrik, md):
    """En upprättad handling (PDF) i ärendet, med ärendets sekretess (handling_koppla, sekretess_golv). Rubriken har inga
    namn. Också i ett avslutat ärende (R6)."""
    from .intake import ingest
    from .service import pdf_fran_markdown, fts_uppdatera, handling_koppla, arv_fran_arendet
    from .db import logg
    from .api import get_store
    nu = _nu()
    if user.get("roll") == "HUVUDMAN":
        md += f"\n\nUpprättad {nu.strftime('%Y-%m-%d')} av {user['namn']} (huvudman).\n"
    else:  # registratorn för in styrelsens beslut (HB2)
        md += f"\n\nUpprättad {nu.strftime('%Y-%m-%d')} för huvudmannen. Införd av {user['namn']}.\n"
    hid = ingest(conn, get_store(), pdf_fran_markdown(md), f"huvudman_{nu.strftime('%Y-%m-%d')}.pdf", "application/pdf",
                 aktor=("ANVANDARE", str(user["id"])))
    with conn:
        conn.execute("UPDATE handling SET riktning = 'UPPRATTAD', upprattad_at = ?, inkom_at = NULL, kanal = 'EGEN', "
                     "beskrivning = ?, avsandare = NULL, mottagare = NULL, upprattad_av = ?, datum_osaker = 0 WHERE id = ?",
                     (nu.isoformat(timespec="seconds"), rubrik, user["namn"], hid))
        fts_uppdatera(conn, hid, rubrik)
        logg(conn, "ANVANDARE", "UPDATE", "handling", hid, efter=json.dumps({"riktning": "UPPRATTAD", "beskrivning": rubrik},
             ensure_ascii=False), orsak="Huvudmans uppföljning", aktor_id=str(user["id"]))
    handling_koppla(conn, hid, arende["id"], aktor=("ANVANDARE", str(user["id"])))
    arv_fran_arendet(conn, hid, arende["id"])  # ärendets process: inte "saknar process" i Att granska (G38)
    return hid


def _logga(conn, user, sid, sort, **varden):
    """Loggen: vad och när, aldrig styrelsens eller rektorns text (inga namn i loggen)."""
    from .db import logg
    logg(conn, "ANVANDARE", "CREATE", "huvudman_steg", sid, efter=json.dumps({"sort": sort, **varden}, ensure_ascii=False),
         kanal="huvudman", aktor_id=str(user["id"]))


def _till_rektorn(conn, aid, skal, lank, amne):
    from .eht import _notis, _mejla, _lank
    rektorer = conn.execute("SELECT id, epost FROM anvandare WHERE roll = 'BESLUTSFATTARE' AND aktiv = 1").fetchall()
    with conn:
        for r in rektorer:
            _notis(conn, r["id"], "BESLUTSFATTARE", skal, lank)
    for r in rektorer:
        _mejla(r["epost"], amne, f"{amne}.\n\n{_lank(lank)}\n\nAv hänsyn till sekretessen står inga namn i mejlet.",
               "Huvudman")


def _till_styrelsen(conn, rid, skal, amne):
    from .eht import _notis, _mejla, _lank, huvudman_mottagare
    lank = f"/huvudman/{rid}#uppfoljning"
    with conn:
        for h in conn.execute("SELECT id FROM anvandare WHERE roll = 'HUVUDMAN' AND aktiv = 1").fetchall():
            _notis(conn, h["id"], "HUVUDMAN", skal, lank)
    for a in huvudman_mottagare(conn):
        _mejla(a, amne, f"{amne}.\n\nLogga in och läs: {_lank(lank)}\n\nAv hänsyn till sekretessen står inga namn i mejlet.",
               "Till huvudman")


# En uppföljning per ärende (G46, hugo-U2): ett larm och en anmälan i samma ärende delar begäran, svar och bedömning.
_ARENDETS_STEG = "SELECT * FROM huvudman_steg WHERE arende_id = (SELECT arende_id FROM huvudman_anmalan WHERE id = ?) "


def _oppen_begaran(conn, rid):
    return conn.execute(_ARENDETS_STEG + "AND sort = 'BEGARAN' AND svar_at IS NULL", (rid,)).fetchone()


def _datum(v, falt="senast"):
    from datetime import date
    v = str(v or "").strip()
    try:
        d = date.fromisoformat(v)
    except ValueError:
        raise HTTPException(400, "Välj ett datum.", headers={"X-Fel-Falt": falt})
    if d < _nu().date():
        raise HTTPException(400, "Datumet har redan varit. Välj ett senare datum.", headers={"X-Fel-Falt": falt})
    return d.isoformat()


def _text(v, falt="text", krav=True):
    v = str(v or "").strip()
    if krav and not v:
        raise HTTPException(400, "Skriv vad du vill att rektorn ska svara på." if falt == "text" else "Fyll i fältet.",
                            headers={"X-Fel-Falt": falt})
    if len(v) > TEXT_MAX:
        raise HTTPException(400, f"Texten är för lång. Högst {TEXT_MAX} tecken.", headers={"X-Fel-Falt": falt})
    return v


def begara(conn, user, rid, text, senast, rubrik="Huvudmans begäran om redovisning", sort_text=None):
    """HA1: styrelsen begär en redovisning av rektorn senast ett datum. Rektorn får uppgiften Svara huvudmannen (R4).
    Returnerar texten till styrelsen."""
    from .db import logg
    from .service import rektor_id
    a = anmalan(conn, rid)
    text, senast = _text(text), _datum(senast)
    arende = _arende(conn, a["arende_id"])
    # En begäran går också i ett avslutat ärende och efter Räcker (G46, hugo-U3/U4): ärendet öppnas inte, och
    # uppföljningen pågår igen tills styrelsen har läst svaret och bedömt det.
    if _oppen_begaran(conn, rid):  # en begäran åt gången (C3, genomgången 2026-11-15): annars två likadana uppgifter hos rektorn
        raise HTTPException(409, "Rektorn har inte svarat på den förra begäran än.")
    rektor = rektor_id(conn)
    if not rektor:
        raise HTTPException(409, "Skolan har ingen rektor med konto i diariet än. Be systemadmin lägga in rektorn.")
    text = till_alias(conn, arende["id"], user, text)
    for_skolan = alias_till_namn(conn, arende["id"], text)
    nu = _nu().isoformat(timespec="seconds")
    hid = _handling(conn, user, arende, rubrik, f"# {rubrik}\n\nÄrende: {arende['arende_nr']} – {arende['rubrik']}\n\n"
                    f"{for_skolan}\n\nRektorn svarar senast {senast}.")
    with conn:
        uid = conn.execute("INSERT INTO arende_uppgift (arende_id, text, ansvarig, tidsmal_at, skapad_av, skapad_at, mall, data) "
                           "VALUES (?, ?, ?, ?, ?, ?, 'SVAR_HUVUDMAN', ?)",
                           (arende["id"], sort_text or "Svara huvudman: redovisa det huvudmannen frågar om", rektor,
                            senast, user["id"], nu, json.dumps({"huvudmannens_fraga": for_skolan}, ensure_ascii=False))
                           ).lastrowid
        logg(conn, "ANVANDARE", "CREATE", "arende_uppgift", uid, efter=json.dumps(
            {"mall": "SVAR_HUVUDMAN", "ansvarig": rektor, "tidsmal_at": senast}), kanal="arende_uppgift",
            aktor_id=str(user["id"]))
        sid = conn.execute("INSERT INTO huvudman_steg (anmalan_id, arende_id, sort, text, senast, uppgift_id, handling_id, "
                           "skapad_at, skapad_av) VALUES (?, ?, 'BEGARAN', ?, ?, ?, ?, ?, ?)",
                           (rid, arende["id"], text, senast, uid, hid, nu, user["id"])).lastrowid
        _logga(conn, user, sid, "BEGARAN", anmalan_id=rid, arende_id=arende["id"], senast=senast, uppgift_id=uid)
        if not a.get("sedd_at"):  # den som begär något har läst anmälan
            conn.execute("UPDATE huvudman_anmalan SET sedd_at = ?, sedd_av = ? WHERE id = ?", (nu, user["id"], rid))
        for k in conn.execute("SELECT id FROM huvudman_anmalan WHERE arende_id = ? AND avslutad_at IS NOT NULL",
                              (arende["id"],)).fetchall():
            conn.execute("UPDATE huvudman_anmalan SET avslutad_at = NULL, avslutad_av = NULL WHERE id = ?", (k["id"],))
            logg(conn, "ANVANDARE", "UPDATE", "huvudman_anmalan", k["id"], efter=json.dumps({"avslutad": False}),
                 kanal="huvudman", aktor_id=str(user["id"]))
    _till_rektorn(conn, arende["id"], "huvudman_begaran", f"/eht/arenden/{arende['id']}/uppgifter/{uid}",
                  "Huvudmannen begär en redovisning")
    return f"Rektorn har fått en uppgift att svara senast {senast}. Begäran är sparad som en handling i ärendet."


def svar_mottaget(conn, user, uppgift, hid):
    """HA2: rektorn har svarat i uppgiften Svara huvudmannen (eht.verkan). Styrelsen får veta det."""
    s = conn.execute("SELECT * FROM huvudman_steg WHERE uppgift_id = ?", (uppgift["id"],)).fetchone()
    if not s:
        return "Svaret är sparat i ärendet."
    with conn:
        conn.execute("UPDATE huvudman_steg SET svar_at = ?, svar_handling_id = ? WHERE id = ?",
                     (_nu().isoformat(timespec="seconds"), hid, s["id"]))
    _till_styrelsen(conn, s["anmalan_id"], "huvudman_svar", "Rektorn har svarat huvudmannen")
    return "Svaret är skickat till huvudmannen. Huvudmannen ser det utan namn och klasser."


def bedoma(conn, user, rid, form):
    """HA3: styrelsens bedömning, en upprättad handling i ärendet. Räcker: uppföljningen är klar. Räcker inte eller brist:
    rektorn får en ny begäran att åtgärda och återrapportera. Är ärendet avslutat öppnas det igen (R6, genomgången
    2026-11-15)."""
    a = anmalan(conn, rid)
    bed = str(form.get("bedomning") or "")
    if bed not in BEDOMNING:
        raise HTTPException(400, "Välj en bedömning.", headers={"X-Fel-Falt": "bedomning"})
    text = _text(form.get("text"), krav=bed != "RACKER")
    form_ = str(form.get("beslutsform") or "")
    if form_ not in BESLUTSFORM:
        raise HTTPException(400, "Välj hur beslutet fattades.", headers={"X-Fel-Falt": "beslutsform"})
    protokoll = " ".join(str(form.get("protokoll") or "").split())[:100]
    arende = _arende(conn, a["arende_id"])
    oppet = arende["status"] == "OPPEN"
    senast = _datum(form.get("senast")) if bed != "RACKER" else None
    if a.get("avslutad_at"):
        raise HTTPException(409, "Din uppföljning av ärendet är redan klar.")
    if _oppen_begaran(conn, rid):
        raise HTTPException(409, "Rektorn har inte svarat på din begäran än. Bedöm när svaret har kommit.")
    if _vantar_svar(conn, rid):
        raise HTTPException(409, "Rektorns svar kontrolleras fortfarande av AI-stödet. Försök igen om en stund.")
    beg_prefix = "Åtgärda och återrapportera: "
    if senast:
        from .service import rektor_id
        if not rektor_id(conn):
            raise HTTPException(409, "Skolan har ingen rektor med konto i diariet än. Be systemadmin lägga in rektorn.")
        if len(beg_prefix) + len(text) > TEXT_MAX:
            raise HTTPException(400, f"Skriv högst {TEXT_MAX - len(beg_prefix)} tecken.", headers={"X-Fel-Falt": "text"})
    if senast and not oppet:
        # Räcker inte, eller brist, i ett avslutat ärende: ärendet öppnas igen, så att rektorn kan åtgärda och
        # återrapportera i det (förut fick rektorn bara en notis och kunde inte göra något i ärendet; genomgången
        # 2026-11-15). Den anonyma kopian gäller inte längre, som när registratorn öppnar ett ärende igen.
        from .db import logg
        with conn:
            conn.execute("UPDATE arende SET status = 'OPPEN', avslutad_at = NULL, anonym = NULL, anonymiserad_at = NULL "
                         "WHERE id = ?", (arende["id"],))
            logg(conn, "ANVANDARE", "UPDATE", "arende", arende["id"], efter=json.dumps({"status": "OPPEN"}),
                 orsak="Huvudmannen bedömde att mer behöver göras", aktor_id=str(user["id"]))
        arende = _arende(conn, a["arende_id"])
    text = till_alias(conn, arende["id"], user, text)
    md = [f"# Huvudmans bedömning", "", f"Ärende: {arende['arende_nr']} – {arende['rubrik']}", "",
          f"Bedömning: {BEDOMNING[bed]}", ""]
    if text:
        md += [alias_till_namn(conn, arende["id"], text), ""]
    md.append(BESLUTSFORM[form_] + (f", {protokoll}" if protokoll else "") + ".")
    if senast:
        md.append(f"\nRektorn åtgärdar och återrapporterar senast {senast}.")
    hid = _handling(conn, user, arende, "Huvudmans bedömning", "\n".join(md))
    nu = _nu().isoformat(timespec="seconds")
    with conn:
        sid = conn.execute("INSERT INTO huvudman_steg (anmalan_id, arende_id, sort, text, bedomning, beslutsform, protokoll, "
                           "handling_id, skapad_at, skapad_av) VALUES (?, ?, 'BEDOMNING', ?, ?, ?, ?, ?, ?, ?)",
                           (rid, arende["id"], text, bed, form_, protokoll or None, hid, nu, user["id"])).lastrowid
        _logga(conn, user, sid, "BEDOMNING", anmalan_id=rid, arende_id=arende["id"], bedomning=bed, beslutsform=form_)
        # Den som bedömer har läst anmälan (förut stod den som Inte läst efter Räcker inte, genomgången 2026-11-15).
        conn.execute("UPDATE huvudman_anmalan SET sedd_at = COALESCE(sedd_at, ?), sedd_av = COALESCE(sedd_av, ?) "
                     "WHERE id = ?", (nu, user["id"], rid))
        if bed == "RACKER":  # uppföljningen av ärendet är klar, för larmet och anmälan (G46)
            from .db import logg
            for k in conn.execute("SELECT id FROM huvudman_anmalan WHERE arende_id = ? AND avslutad_at IS NULL",
                                  (arende["id"],)).fetchall():
                conn.execute("UPDATE huvudman_anmalan SET avslutad_at = ?, avslutad_av = ? WHERE id = ?",
                             (nu, user["id"], k["id"]))
                logg(conn, "ANVANDARE", "UPDATE", "huvudman_anmalan", k["id"], efter=json.dumps({"avslutad": True}),
                     kanal="huvudman", aktor_id=str(user["id"]))
    if senast:
        begara(conn, user, rid, beg_prefix + text, senast, rubrik="Huvudmans begäran om åtgärder",
               sort_text="Svara huvudman: åtgärda och återrapportera")
        return f"Bedömningen är sparad som en handling. Rektorn ska åtgärda och återrapportera senast {senast}."
    _till_rektorn(conn, arende["id"], "huvudman_bedomning", f"/eht/arenden/{arende['id']}", "Huvudmannen har bedömt ärendet")
    if bed == "RACKER":
        return "Bedömningen är sparad som en handling. Din uppföljning av ärendet är klar."
    return "Bedömningen är sparad som en handling. Rektorn har fått en notis."


# --- Rektorns svar, tvättat för styrelsen (H5, samma sätt som klagomal.anonym) -------------------------------------
def _kallor(conn, s):
    u = conn.execute("SELECT data FROM arende_uppgift WHERE id = ?", (s["uppgift_id"],)).fetchone() if s["uppgift_id"] else None
    v = ((json.loads(u["data"]) if u and u["data"] else {}) or {}).get("varden") or {}
    return [(n, e, str(v.get(n) or "")) for n, e in (("svar", "Svar till huvudman"),
                                                       ("atgarder", "Åtgärder och uppföljning")) if str(v.get(n) or "").strip()]


def tvattat(conn, s):
    """({nyckel: tvättad text eller None}, väntar något?) för rektorns svar på en begäran."""
    from .klagomal import _karta, _summa
    try:
        kopia = json.loads(s["anonym"] or "{}")
    except ValueError:
        kopia = {}
    _k, ks = _karta(conn, s["arende_id"])
    ut = {}
    for n, _e, text in _kallor(conn, s):
        rad = kopia.get(n) or {}
        ut[n] = rad.get("t") if rad.get("h") == _summa(text, ks) else None
    from .eht_anonym import utan_klass_och_kon  # en tvätt från före K13 (granskningen 2026-11-18)
    return utan_klass_och_kon(conn, ut), any(v is None for v in ut.values())


def _vantar_svar(conn, rid):
    return [s["id"] for s in conn.execute(_ARENDETS_STEG + "AND sort = 'BEGARAN' AND svar_at IS NOT NULL ORDER BY id",
                                          (rid,)).fetchall() if tvattat(conn, s)[1]]


def _tvatta_svar_task(sids):
    from starlette.background import BackgroundTask
    from .api import get_db

    async def kor():
        conn2 = get_db()
        try:
            for sid in sids:
                await anonymisera(conn2, sid)
        finally:
            conn2.close()
    return BackgroundTask(kor)


async def anonymisera(conn, sid, llm=None):
    """Tvätta rektorns svar för styrelsen. Sant när allt är tvättat; falskt när AI-stödet inte svarade (görs senare)."""
    from . import eht_anonym
    from .db import logg
    from .klagomal import _karta, _summa
    s = conn.execute("SELECT * FROM huvudman_steg WHERE id = ?", (sid,)).fetchone()
    if not s or not s["svar_at"]:
        return False
    if not tvattat(conn, s)[1]:
        return True
    kallor = _kallor(conn, s)
    karta, ks = _karta(conn, s["arende_id"])
    ny = await eht_anonym.tvatta_texter(kallor, karta, llm, vad="rektorns svar till skolans huvudman",
                                        skydd=eht_anonym.huvudmannens_namn(conn))
    if ny is None:
        return False
    with conn:
        conn.execute("UPDATE huvudman_steg SET anonym = ? WHERE id = ?", (json.dumps(
            {n: {"h": _summa(text, ks), "t": ny[n]} for n, _e, text in kallor}, ensure_ascii=False), sid))
        logg(conn, "AI", "UPDATE", "huvudman_steg", sid, efter=json.dumps({"anonymiserad": len(kallor)}),
             kanal="anonym", aktor_id="AI")
    return True


async def vantande(conn, llm=None, max_antal=3):
    """Svar som väntar på tvätten (agentens slinga). Returnerar antalet som blev klara."""
    klara = 0
    for s in conn.execute("SELECT * FROM huvudman_steg WHERE sort = 'BEGARAN' AND svar_at IS NOT NULL ORDER BY id DESC "
                          "LIMIT 50").fetchall():
        if klara >= max_antal:
            break
        if tvattat(conn, s)[1] and await anonymisera(conn, s["id"], llm):
            klara += 1
    return klara


# --- Det styrelsen ser -------------------------------------------------------------------------------------------
def uppfoljning(conn, rid):
    """Styrelsens uppföljning av en anmälan, för sidan /huvudman/{rid}: stegen (begäran med rektorns svar tvättat,
    bedömningar), om något väntar på tvätten, och vad styrelsen kan göra nu."""
    a = anmalan(conn, rid)
    arende = conn.execute("SELECT status FROM arende WHERE id = ?", (a["arende_id"],)).fetchone()
    steg, vantar = [], []
    for s in conn.execute(_ARENDETS_STEG + "ORDER BY id", (rid,)).fetchall():
        d = {k: s[k] for k in s.keys() if k != "anonym"}
        if s["sort"] == "BEGARAN" and s["svar_at"]:
            tv, v = tvattat(conn, s)
            d["svar"] = [(e, tv.get(n) if tv.get(n) is not None else VANTAR) for n, e, _t in _kallor(conn, s)]
            if v:
                vantar.append(s["id"])
        # Förd in av registratorn eller systemadministratören (HB2): styrelsen ser det, utan namnet.
        vem = conn.execute("SELECT roll FROM anvandare WHERE id = ?", (s["skapad_av"],)).fetchone()
        d["inford_av"] = {"ADMIN": "registratorn", "SYSADMIN": "systemadministratören"}.get(vem["roll"] if vem else "", "")
        d["bedomning_text"] = BEDOMNING.get(s["bedomning"] or "", "")
        d["beslutsform_text"] = BESLUTSFORM.get(s["beslutsform"] or "", "")
        steg.append(d)
    oppen = _oppen_begaran(conn, rid)
    oppet = bool(arende) and arende["status"] == "OPPEN"
    return {"steg": steg, "vantar": vantar, "klar": bool(a.get("avslutad_at")), "avslutad_at": a.get("avslutad_at"),
            "oppen_begaran": bool(oppen), "kan_begara": not oppen,
            "kan_bedoma": not oppen and not a.get("avslutad_at") and not vantar, "oppet": oppet,
            "forslag_senast": _forslag_senast()}


def _forslag_senast():
    from .service import arbetsdagar_fram
    return arbetsdagar_fram(_nu(), BEGARAN_DAGAR).strftime("%Y-%m-%d")


def _anvandare_namn(conn, anvandare_id) -> str:
    rad = conn.execute("SELECT namn FROM anvandare WHERE id = ?", (int(anvandare_id),)).fetchone()
    return (rad["namn"] or "").strip().casefold() if rad else ""


def _i_klagomal_jav(jav_json, namn_cf: str) -> bool:
    if not namn_cf or not jav_json:
        return False
    try:
        lista = json.loads(jav_json)
    except (ValueError, TypeError):
        return False
    return any(isinstance(j, dict) and (j.get("namn") or "").strip().casefold() == namn_cf for j in lista)


def sjalv_jav_set(conn, anvandare_id):
    """Mängder av klagomål (arende_id) och anmälningar (anmalan_id) där ledamoten har jäv (eget eller antecknat)."""
    if not anvandare_id:
        return {"KLAGOMAL": set(), "ANMALAN": set()}
    ut = {"KLAGOMAL": set(), "ANMALAN": set()}
    for sort, oid in conn.execute(
        "SELECT sort, objekt_id FROM huvudman_jav WHERE anvandare_id = ?", (int(anvandare_id),)
    ).fetchall():
        if sort in ut:
            ut[sort].add(int(oid))
    namn_cf = _anvandare_namn(conn, anvandare_id)
    if namn_cf:
        for aid, jav_json in conn.execute(
            "SELECT arende_id, jav FROM klagomal WHERE jav IS NOT NULL AND jav != '' AND jav != '[]'"
        ).fetchall():
            if _i_klagomal_jav(jav_json, namn_cf):
                ut["KLAGOMAL"].add(int(aid))
    return ut


def har_sjalv_jav(conn, anvandare_id, sort, objekt_id) -> bool:
    """Sant om anvandare_id har anmält eget jäv eller är antecknad som jävig i klagomålet."""
    if not anvandare_id or sort not in ("KLAGOMAL", "ANMALAN"):
        return False
    if conn.execute(
        "SELECT 1 FROM huvudman_jav WHERE anvandare_id = ? AND sort = ? AND objekt_id = ?",
        (int(anvandare_id), sort, int(objekt_id)),
    ).fetchone() is not None:
        return True
    if sort == "KLAGOMAL":
        namn_cf = _anvandare_namn(conn, anvandare_id)
        if namn_cf:
            rad = conn.execute("SELECT jav FROM klagomal WHERE arende_id = ?", (int(objekt_id),)).fetchone()
            if rad and _i_klagomal_jav(rad["jav"], namn_cf):
                return True
    return False


def anmal_sjalv_jav(conn, user, sort, objekt_id):
    """Registrera eget jäv för en styrelseledamot (HUVUDMAN). Döljer ärendet enbart för hen och loggar utan elev-PII."""
    from .db import logg
    from . import klagomal
    if user.get("roll") != "HUVUDMAN":
        raise HTTPException(403, "Bara styrelseledamöter (huvudman) kan anmäla eget jäv.")
    if sort == "KLAGOMAL":
        if not klagomal.finns(conn, objekt_id):
            raise HTTPException(404, "Klagomålet finns inte.")
    elif sort == "ANMALAN":
        if not conn.execute("SELECT 1 FROM huvudman_anmalan WHERE id = ?", (objekt_id,)).fetchone():
            raise HTTPException(404, "Anmälan finns inte.")
    else:
        raise HTTPException(400, "Ogiltig sort.")
    nu = _nu().isoformat(timespec="seconds")
    with conn:
        cur = conn.execute(
            "INSERT OR IGNORE INTO huvudman_jav (anvandare_id, sort, objekt_id, skapad_at) VALUES (?, ?, ?, ?)",
            (int(user["id"]), sort, int(objekt_id), nu),
        )
        if cur.rowcount:
            logg(
                conn,
                "ANVANDARE",
                "CREATE",
                "huvudman_jav",
                f"{sort}:{int(objekt_id)}",
                efter=json.dumps({"sort": sort, "objekt_id": int(objekt_id)}, ensure_ascii=False),
                orsak="Styrelseledamot anmälde eget jäv",
                kanal="huvudman_jav",
                aktor_id=str(user["id"]),
            )
    # För öppna klagomål antecknas ledamoten även i klagomålets jävslista (utan elev-PII i loggen).
    if sort == "KLAGOMAL":
        a = conn.execute("SELECT status FROM arende WHERE id = ?", (objekt_id,)).fetchone()
        k = klagomal.hamta(conn, objekt_id)
        if a and a["status"] != "AVSLUTAD" and k:
            finns_redan = any((j.get("namn") or "").strip().casefold() == (user.get("namn") or "").strip().casefold()
                              for j in k.get("jav_lista") or [])
            if not finns_redan and (user.get("namn") or "").strip():
                klagomal.jav_lagg_till(conn, objekt_id, user["namn"], "Anmält eget jäv",
                                       aktor=("ANVANDARE", str(user["id"])))


def att_gora(conn, anvandare_id=None):
    """HA4: det som väntar på styrelsen, äldst först. [{"sort", "text", "lank", "arende_nr", "sedan"}]."""
    from . import klagomal
    jav = sjalv_jav_set(conn, anvandare_id) if anvandare_id else {"KLAGOMAL": set(), "ANMALAN": set()}
    ut, arenden = [], set()
    idag = _nu().strftime("%Y-%m-%d")
    for a in conn.execute("SELECT h.*, a.arende_nr, a.status FROM huvudman_anmalan h JOIN arende a ON a.id = h.arende_id "
                          "WHERE h.avslutad_at IS NULL ORDER BY h.id").fetchall():
        if a["id"] in jav["ANMALAN"]:
            continue
        lank = f"/huvudman/{a['id']}"
        # Larmet och anmälan i samma ärende har en uppföljning (G46): raden om rektorns svar står en gång.
        forsta = a["arende_id"] not in arenden
        arenden.add(a["arende_id"])
        sista = conn.execute(_ARENDETS_STEG + "ORDER BY id DESC LIMIT 1", (a["id"],)).fetchone()
        n = len(ut)
        if forsta and sista and sista["sort"] == "BEGARAN" and sista["svar_at"]:
            # Svaret syns först när AI-stödet har tagit bort namnen (hugo-U8 i genomgången 2026-12-05).
            text = ("Rektorn har svarat. AI-stödet tar bort namnen ur svaret innan du kan läsa det. Det tar oftast "
                    "några minuter." if tvattat(conn, sista)[1] else "Rektorn har svarat: läs svaret och skriv din bedömning")
            ut.append({"sort": "Bedöma", "text": text, "lank": lank + "#uppfoljning",
                       "arende_nr": a["arende_nr"], "sedan": sista["svar_at"], "amne": amne(a["sort"])})
        elif forsta and sista and sista["sort"] == "BEGARAN" and (sista["senast"] or "9999") < idag:
            ut.append({"sort": "Försenat", "text": f"Rektorn har inte svarat. Svaret skulle komma senast {sista['senast']}",
                       "lank": lank + "#uppfoljning", "arende_nr": a["arende_nr"], "sedan": sista["senast"],
                       "amne": amne(a["sort"])})
        elif forsta and a["status"] == "AVSLUTAD" and a["sort"] in BEDOMA_SORTER and not sista:
            # Bara tills styrelsen har gjort något: efter en bedömning (Räcker inte i ett avslutat ärende) stod raden
            # kvar (genomgången 2026-11-15).
            ut.append({"sort": "Bedöma", "text": "Ärendet är avslutat: skriv din bedömning", "lank": lank + "#uppfoljning",
                       "arende_nr": a["arende_nr"], "sedan": a["skickad_at"], "amne": amne(a["sort"])})
        if len(ut) == n and not a["sedd_at"]:  # inget annat att göra med anmälan: läs den
            ut.append({"sort": "Läsa", "text": "Läs anmälan" if a["sort"] != "LARM" else "Läs larmet", "lank": lank,
                       "arende_nr": a["arende_nr"], "sedan": a["skickad_at"], "amne": amne(a["sort"])})
    for i in incidenter(conn):
        if i["oppet"] and not i["imy_klar"]:
            ut.append({"sort": "Personuppgiftsincident", "text": f"IMY-steget är inte gjort: {i['tid']}",
                       "lank": "/huvudman#incidenter", "arende_nr": i["arende_nr"], "sedan": i["inkom"],
                       "amne": amne("INCIDENT")})
    for k in conn.execute(
            "SELECT a.id, a.arende_nr, a.oppnad_at, k.yttrande_begart_at, k.yttrande_senast, k.yttrande_at, "
            "k.beslut_typ, k.atgard_senast, k.atgardad_at FROM arende a JOIN klagomal k ON k.arende_id = a.id "
            "WHERE a.typ = ? AND a.status <> 'AVSLUTAD' ORDER BY a.id", (klagomal.TYP,)).fetchall():
        if k["id"] in jav["KLAGOMAL"]:
            continue
        # Steget efter det senaste som är gjort: styrelsen kan ha beslutat utan ett tidigare steg (beslut B4).
        lage = klagomal.lage(conn, k["id"])
        sist = max([i for i, s in enumerate(lage) if s[3]] or [-1])
        nasta = next((s for s in lage[sist + 1:] if not s[3]), None) or next((s for s in lage if not s[3]), None)
        nyckel, text, vem = nasta[:3] if nasta else (None, None, None)
        if vem == "HUVUDMAN" and text:
            ut.append({"sort": "Klagomål", "text": text, "lank": f"/klagomal/{k['id']}", "arende_nr": k["arende_nr"],
                       "sedan": k["oppnad_at"], "amne": amne("KLAGOMAL")})
        elif nyckel == "svar" and k["yttrande_begart_at"] and not k["yttrande_at"] and (k["yttrande_senast"] or "9999") < idag:
            ut.append({"sort": "Försenat", "text": f"Rektorn har inte lämnat yttrande. Skulle komma senast {k['yttrande_senast']}",
                       "lank": f"/klagomal/{k['id']}", "arende_nr": k["arende_nr"], "sedan": k["yttrande_senast"],
                       "amne": amne("KLAGOMAL")})
        elif nyckel == "atgard" and k["beslut_typ"] == "BRIST" and not k["atgardad_at"] and (k["atgard_senast"] or "9999") < idag:
            ut.append({"sort": "Försenat", "text": f"Rektorn har inte återrapporterat åtgärden. Skulle komma senast {k['atgard_senast']}",
                       "lank": f"/klagomal/{k['id']}", "arende_nr": k["arende_nr"], "sedan": k["atgard_senast"],
                       "amne": amne("KLAGOMAL")})
    return ut


def vantar_pa_rektorn(conn, anvandare_id=None):
    """Begäran och klagomål som rektorn inte har svarat på, för styrelsens Idag (G46, hugo-U6): ärendet, datumet, länken. Inga namn."""
    from . import klagomal
    jav = sjalv_jav_set(conn, anvandare_id) if anvandare_id else {"KLAGOMAL": set(), "ANMALAN": set()}
    idag = _nu().strftime("%Y-%m-%d")
    ut = []
    for s in conn.execute("SELECT s.senast, s.skapad_at, s.anmalan_id AS rid, a.arende_nr FROM huvudman_steg s "
                          "JOIN arende a ON a.id = s.arende_id "
                          "WHERE s.sort = 'BEGARAN' AND s.svar_at IS NULL ORDER BY s.senast, s.id").fetchall():
        if s["rid"] in jav["ANMALAN"]:
            continue
        ut.append({"arende_nr": s["arende_nr"], "senast": s["senast"], "skickad": s["skapad_at"],
                   "forsenad": (s["senast"] or "9999") < idag, "lank": f"/huvudman/{s['rid']}#uppfoljning", "vad": ""})
    for k in conn.execute(
            "SELECT a.id, a.arende_nr, k.yttrande_begart_at, k.yttrande_senast, k.yttrande_at, "
            "k.beslut_typ, k.beslut_at, k.atgard_senast, k.atgardad_at FROM klagomal k "
            "JOIN arende a ON a.id = k.arende_id WHERE a.typ = ? AND a.status <> 'AVSLUTAD' ORDER BY a.id",
            (klagomal.TYP,)).fetchall():
        if k["id"] in jav["KLAGOMAL"]:
            continue
        if k["yttrande_begart_at"] and not k["yttrande_at"]:
            ut.append({"arende_nr": k["arende_nr"], "senast": k["yttrande_senast"], "skickad": k["yttrande_begart_at"],
                       "forsenad": (k["yttrande_senast"] or "9999") < idag, "lank": f"/klagomal/{k['id']}",
                       "vad": "klagomål – yttrande"})
        elif k["beslut_typ"] == "BRIST" and not k["atgardad_at"]:
            ut.append({"arende_nr": k["arende_nr"], "senast": k["atgard_senast"], "skickad": k["beslut_at"],
                       "forsenad": (k["atgard_senast"] or "9999") < idag, "lank": f"/klagomal/{k['id']}",
                       "vad": "klagomål – åtgärdsrapport"})
    ut.sort(key=lambda r: (r["senast"] or "9999", r["arende_nr"]))
    return ut


def styrdokument_att_skriva_under(conn, roll):
    """Styrdokument som väntar på styrelsens underskrift (G39, rita-U13). Registratorn får länken till dokumentets sida,
    där hon för in det underskrivna dokumentet. Styrelsen får styrelsepaketet: där finns utkasten att skriva under."""
    from . import styrdok_arbete, styrdokument
    if roll not in ("ADMIN", "HUVUDMAN"):  # systemadministratören når varken sidan eller paketet
        return []
    return [{"sort": "Skriva under", "text": f"{d['titel']}: väntar på styrelsens underskrift", "arende_nr": None,
             # Styrelsen når dokumentets sida (styrelsens rum S1), utom registratorns egna sidor för planen och delegationen.
             "lank": d["lank"] if roll == "ADMIN" or d["nyckel"] not in ("ihp", "delegation")
             else "/styrdokument/styrelsepaket.zip", "sedan": d.get("datum"),
             "amne": "amne-uppfoljning"}
            for d in styrdokument.oversikt(conn) if d["kod"] == "UNDERSKRIFT" and d["beslutas_av"] == "Styrelsen"
            # Det som styrelsen skriver under i diariet kommer från styrdok_arbete.att_besluta (idag_lista), inte två gånger.
            and not styrdok_arbete.i_appen(d["nyckel"])]


def idag_lista(conn, user):
    """Styrelsens Idag (D9, 2026-12-22): (allt som ska göras i en lista, styrdokument att ta fram eller följa upp).
    Listan: försenat först, sedan äldst först. Det som inte har något datum, och styrdokumenten som saknas eller ska ses
    över som en enda rad, står sist: annars dränker de det som någon väntar på."""
    from . import styrdok_arbete
    dokument = styrdok_arbete.att_besluta(conn, user)
    gora_nu = [d for d in dokument if d["sort"] in ("Skriv under", "Kommentar")]
    kvar = [d for d in dokument if d not in gora_nu]
    lista = (att_gora(conn, anvandare_id=user["id"] if user["roll"] == "HUVUDMAN" else None)
             + styrdokument_att_skriva_under(conn, user["roll"])
             + [{**d, "arende_nr": None, "sedan": None, "amne": "amne-uppfoljning"} for d in gora_nu])
    lista.sort(key=lambda p: (p["sort"] != "Försenat", str(p["sedan"] or "9999")))
    saknas = sum(d["sort"].startswith("Saknas") for d in kvar)
    ses_over = sum(d["sort"] == "Se över" for d in kvar)
    if saknas or ses_over:
        delar = ([f"{saknas} saknas"] if saknas else []) + ([f"{ses_over} ska ses över"] if ses_over else [])
        lista.append({"sort": "Styrdokument", "text": " och ".join(delar), "lank": "#styrdokument-styrelsen",
                      "arende_nr": None, "sedan": None, "amne": "amne-uppfoljning"})
    return lista, kvar


def styrdokument_lage(conn):
    """Hur många av de styrdokument som krävs nu som saknas, väntar på underskrift, ska ses över och gäller, för
    styrelsens Idag (docs/plan/2026-12-14_styrelsens_rum.md S1). Ett dokument som bara krävs vid behov räknas inte som
    saknat."""
    from . import styrdokument
    return styrdokument.rakna(conn)


# --- Personuppgiftsincidenter (HA7): huvudmannen är personuppgiftsansvarig (GDPR art. 5.2, 24, 33) ----------------
def incident_till_styrelsen(conn, aid):
    """Styrelsen får en notis och ett mejl med bara länken när en personuppgiftsincident registreras."""
    from .eht import _notis, _mejla, _lank, huvudman_mottagare
    with conn:
        for h in conn.execute("SELECT id FROM anvandare WHERE roll = 'HUVUDMAN' AND aktiv = 1").fetchall():
            _notis(conn, h["id"], "HUVUDMAN", "huvudman_incident", "/huvudman#incidenter")
    amne = "En personuppgiftsincident har registrerats"
    for a in huvudman_mottagare(conn):
        _mejla(a, amne, f"{amne}.\n\nLogga in och läs: {_lank('/huvudman#incidenter')}", "Till huvudman")


def incidenter(conn, antal=50, ar=None):
    """Incidenterna för styrelsen: nummer, när, 72-timmarsgränsen och om IMY-steget är gjort. Inte rubriken (den kan
    ha namn) och ingen fritext. antal=None: alla. ar: bara de som registrerades det året (årsrapporten)."""
    from .service import incident_tid_kvar
    ut = []
    for a in conn.execute("SELECT id, arende_nr, oppnad_at, tidsmal_at, status, avslutad_at FROM arende "
                          "WHERE typ = 'PU_INCIDENT' AND (? IS NULL OR substr(oppnad_at, 1, 4) = ?) ORDER BY id DESC LIMIT ?",
                          (ar and str(ar), ar and str(ar), -1 if antal is None else antal)).fetchall():
        u = conn.execute("SELECT klar_at, data FROM arende_uppgift WHERE arende_id = ? AND mall = 'IMY_72H' ORDER BY id LIMIT 1",
                         (a["id"],)).fetchone()
        klar_at = (u["klar_at"] or "") if u else ""
        klar = klar_at[:10]
        try:  # ANMALD eller INTE_ANMALD (styrelsens rum S8); saknas för steg som gjordes före valet
            imy = (json.loads(u["data"] or "{}") or {}).get("imy") if u else None
        except (TypeError, ValueError, AttributeError):
            imy = None
        oppet = a["status"] == "OPPEN"
        tid = incident_tid_kvar(a["tidsmal_at"])[0] if a["tidsmal_at"] and not klar and oppet else ""
        ut.append({"arende_nr": a["arende_nr"], "inkom": a["oppnad_at"], "grans": a["tidsmal_at"], "imy_klar": klar,
                   "imy": imy, "tid": tid, "oppet": oppet, "avslutat": (a["avslutad_at"] or "")[:10],
                   "sen": tid.endswith("för sent"), "i_tid": _fore(klar_at, a["tidsmal_at"])})
    return ut


def _fore(klar_at, grans):
    """Gjordes IMY-steget före 72-timmarsgränsen?"""
    from datetime import datetime
    try:
        return bool(klar_at and grans) and datetime.fromisoformat(klar_at) <= datetime.fromisoformat(grans)
    except (TypeError, ValueError):
        return False


def incident_rakning(rader):
    """Talen ur incidenter(): samma rader som tabellen, så att tal och tabell alltid stämmer."""
    return {"antal": len(rader), "oppna": sum(1 for i in rader if i["oppet"]),
            "utan_imy": sum(1 for i in rader if i["oppet"] and not i["imy_klar"]),
            "sena": sum(1 for i in rader if i["sen"]),
            "anmalda": sum(1 for i in rader if i["imy"] == "ANMALD"),
            "inte_anmalda": sum(1 for i in rader if i["imy"] == "INTE_ANMALD"),
            "i_tid": sum(1 for i in rader if i["i_tid"])}


# SU2, regel F7 (docs/plan/2026-11-14_utseende.md): ämnet för en sort, för färgen på styrelsens sidor (amne-*).
AMNE = {"KRANKNING": "krankning", "FRANVARO": "franvaro", "LARM": "franvaro", "KLAGOMAL": "klagomal",
        "KLAGOMAL_SKOLA": "klagomal", "INCIDENT": "incident", "BEGARAN_TF": "handlingar", "BEGARAN_GDPR": "handlingar"}


def amne(kod):
    """Klassen för ämnets färg (amne-krankning), eller tom text."""
    return f"amne-{AMNE[kod]}" if kod in AMNE else ""


# --- Sök för styrelsen (M10, docs/plan/2026-11-16_styrelsens_sidor.md, användaren 2026-11-16) ------------------------
SOK_SORTER = {"KRANKNING": "Anmälan om kränkande behandling", "FRANVARO": "Anmälan om frånvaro", "LARM": "Larm",
              "KLAGOMAL": "Klagomål till huvudman", "ELEVARENDE": "Elevärende", "INCIDENT": "Personuppgiftsincident"}
SOK_LAGE = {"oppna": "Pågår", "avslutade": "Avslutade"}


def sok(conn, roll, q="", sort="", ar="", lage="", anvandare_id=None):
    """Det som styrelsen redan ser på sina sidor, som en lista att söka i: samma tvättade text och samma alias (M10).
    Inga handlingar och inga namn. Fritexten söks i det som står på raden."""
    from . import eht_anonym
    from . import klagomal as _kl
    from .eht import HUVUDMAN_SORT, huvudman_rad
    alias = roll == "HUVUDMAN"
    jav = sjalv_jav_set(conn, anvandare_id) if (roll == "HUVUDMAN" and anvandare_id) else {"KLAGOMAL": set(), "ANMALAN": set()}
    rader = []
    for r in conn.execute("SELECT * FROM huvudman_anmalan ORDER BY id DESC"):
        if r["id"] in jav["ANMALAN"]:
            continue
        h = huvudman_rad(conn, r)
        text = h["skal"] if h["sort"] == "LARM" and h.get("skal") else HUVUDMAN_SORT[h["sort"]]
        rader.append({"sort": h["sort"], "text": text, "arende_nr": h["arende_nr"], "datum": h["skickad_at"],
                      "lank": f"/huvudman/{h['id']}", "personer": h["personer"], "oppet": h["oppet"],
                      "extra": " ".join(str(v) for _, v in h["falt"])})
    for k in _kl.for_huvudman(conn, roll):
        if k["arende_id"] in jav["KLAGOMAL"]:
            continue
        rader.append({"sort": "KLAGOMAL", "text": k["rubrik"], "arende_nr": k["arende_nr"],
                      "datum": k["inkom_at"] or k["oppnad_at"], "lank": f"/klagomal/{k['arende_id']}",
                      "personer": k.get("personer") or [], "oppet": k["status"] != "AVSLUTAD", "extra": k["vad"] or ""})
    klara, ovriga = eht_anonym.lista(conn, alias=alias)
    for e, lank in [(e, f"/elevarenden/{e['id']}") for e in klara] + [(e, None) for e in ovriga]:
        rader.append({"sort": "ELEVARENDE", "typ_kod": e.get("typ_kod"), "text": f"{e['typ']}: {e['rubrik']}",
                      "arende_nr": e["arende_nr"],
                      "datum": e["inkom"], "lank": lank, "personer": e["personer"], "oppet": e["oppet"], "extra": ""})
    for i in incidenter(conn, antal=500):
        rader.append({"sort": "INCIDENT", "text": SOK_SORTER["INCIDENT"], "arende_nr": i["arende_nr"], "datum": i["inkom"],
                      "lank": "/huvudman#incidenter", "personer": [], "oppet": i["oppet"], "extra": ""})
    ord_ = [o.casefold() for o in str(q or "").split()]
    ut = []
    for r in rader:
        r["sort_text"] = SOK_SORTER[r["sort"]]
        r["amne"] = amne(r.get("typ_kod") or r["sort"])
        hela = " ".join([r["sort_text"], r["text"] or "", r["arende_nr"] or "", r["extra"],
                         " ".join(p["text"] for p in r["personer"])]).casefold()
        if (sort in SOK_SORTER and r["sort"] != sort) or (ar and not str(r["datum"] or "").startswith(str(ar))):
            continue
        if (lage == "oppna" and not r["oppet"]) or (lage == "avslutade" and r["oppet"]):
            continue
        if all(o in hela for o in ord_):
            ut.append(r)
    ut.sort(key=lambda r: str(r["datum"] or ""), reverse=True)
    return ut


# --- Personalens namn för styrelsen (HB3, användaren 2026-11-15) ----------------------------------------------------
PERSONAL_DEL = {"UTOVARE": "Utsatte en elev", "ANNAN": "Såg det eller var med"}


def personal(conn, rid):
    """Personalen i ärendet för en anmälan om kränkning: [{"namn", "enhet", "alias", "del"}]. Tom lista för andra ärenden.
    Bara personalen: styrelsens ledamöter är föräldrar i skolan, så elevers och vårdnadshavares namn visas aldrig (R7).
    Delen i det som hände står med, så att styrelsen ser vem som utsatte eleven (genomgången 2026-12-05, G10)."""
    a = anmalan(conn, rid)
    arende = _arende(conn, a["arende_id"])
    if arende["typ"] != "KRANKNING":
        return []
    from . import eht_anonym
    karta = eht_anonym.alias_karta(conn, arende["id"])
    return [{"namn": d["namn"], "enhet": d["enhet"], "alias": karta.get(d["namn"]),
             "del": PERSONAL_DEL.get(d["del_roll"], "Ingen del angiven")} for d in conn.execute(
        "SELECT namn, enhet, del_roll FROM arende_deltagare WHERE arende_id = ? AND roll = 'PERSONAL' AND namn IS NOT NULL "
        "AND TRIM(namn) != '' ORDER BY id", (arende["id"],))]


def personal_utovare_saknas(conn, aid):
    """En kränkning av någon i personalen där ingen i personalen står som den som utsatte eleven (G10)."""
    from .eht import arende_allvar
    a = _arende(conn, aid)
    return a["typ"] == "KRANKNING" and arende_allvar(conn, a) == "Kränkning av någon i personalen" and not conn.execute(
        "SELECT 1 FROM arende_deltagare WHERE arende_id = ? AND roll = 'PERSONAL' AND del_roll = 'UTOVARE'", (aid,)).fetchone()


def visa_personal(conn, user, rid, skal):
    """Styrelsen ser personalens namn, till exempel för att kunna vidta åtgärder som arbetsgivare. Skälet krävs och
    loggas, men inte namnen."""
    from .db import logg
    skal = " ".join(str(skal or "").split())
    if not skal:
        raise HTTPException(400, "Skriv varför styrelsen behöver se namnet.", headers={"X-Fel-Falt": "skal"})
    if len(skal) > 500:
        raise HTTPException(400, "Skälet är för långt. Högst 500 tecken.", headers={"X-Fel-Falt": "skal"})
    lista = personal(conn, rid)
    if not lista:
        raise HTTPException(409, "Ingen i personalen är med i ärendet. Namnet kan bara visas för personal i en anmälan "
                                 "om kränkning.")
    with conn:
        logg(conn, "ANVANDARE", "READ", "huvudman_anmalan", rid, efter=json.dumps(
            {"visade": "personalens namn", "antal": len(lista), "skal": skal}, ensure_ascii=False), kanal="huvudman",
            aktor_id=str(user["id"]))
    return lista

def register(app):
    from fastapi import Request
    from fastapi.responses import JSONResponse
    from .api import require_role, get_db

    @app.post("/api/huvudman/{rid}/begaran")
    async def huvudman_begaran(request: Request, rid: int):
        """HA1: styrelsen begär en redovisning av rektorn senast ett datum. Styrelsen, eller registratorn som för in den (HB2)."""
        user = require_role(request, *STYRELSEN)
        form = await request.form()
        conn = get_db()
        try:
            if user["roll"] == "HUVUDMAN" and har_sjalv_jav(conn, user["id"], "ANMALAN", rid):
                raise HTTPException(403, "Du har anmält eget jäv i den här anmälan.")
            text = begara(conn, user, rid, form.get("text"), form.get("senast"))
            from .api import kvitto
            return JSONResponse({"ok": True, "text": text}, headers=kvitto("Klart. " + text, **{"HX-Refresh": "true"}))
        finally:
            conn.close()

    @app.post("/api/huvudman/{rid}/bedomning")
    async def huvudman_bedomning(request: Request, rid: int):
        """HA3: styrelsens bedömning av ärendet, en handling i ärendet. Styrelsen, eller registratorn som för in den (HB2)."""
        user = require_role(request, *STYRELSEN)
        form = await request.form()
        conn = get_db()
        try:
            if user["roll"] == "HUVUDMAN" and har_sjalv_jav(conn, user["id"], "ANMALAN", rid):
                raise HTTPException(403, "Du har anmält eget jäv i den här anmälan.")
            a = anmalan(conn, rid)
            vantar_ids = _vantar_svar(conn, rid)
            if not a.get("avslutad_at") and not _oppen_begaran(conn, rid) and vantar_ids:
                return JSONResponse(
                    {"detail": "Rektorns svar kontrolleras fortfarande av AI-stödet. Försök igen om en stund."},
                    status_code=409, background=_tvatta_svar_task(vantar_ids))
            text = bedoma(conn, user, rid, form)
            # Kvittot säger vad som händer nu (rektorn ska återrapportera, eller uppföljningen är klar).
            from .api import kvitto
            return JSONResponse({"ok": True, "text": text}, headers=kvitto("Klart. " + text, **{"HX-Refresh": "true"}))
        finally:
            conn.close()

    @app.post("/api/huvudman/{rid}/visa-personal")
    async def huvudman_visa_personal(request: Request, rid: int):
        """HB3: styrelsen ser namnen på personalen i en anmälan om kränkning, med ett skäl som loggas. Bara HUVUDMAN."""
        from html import escape
        from fastapi.responses import HTMLResponse
        user = require_role(request, "HUVUDMAN")
        form = await request.form()
        conn = get_db()
        try:
            if har_sjalv_jav(conn, user["id"], "ANMALAN", rid):
                raise HTTPException(403, "Du har anmält eget jäv i den här anmälan.")
            lista = visa_personal(conn, user, rid, form.get("skal"))
            saknas = personal_utovare_saknas(conn, anmalan(conn, rid)["arende_id"])
        finally:
            conn.close()
        rader = "".join(f"<li>{escape(p['alias'] + ': ') if p['alias'] else ''}<strong>{escape(p['namn'])}</strong>"
                        f"{escape(', ' + p['enhet']) if p['enhet'] else ''}. {escape(p['del'])}.</li>" for p in lista)
        saknas = ('<p class="notis varning">Kränkningen gäller någon i personalen, men skolan har inte angett vem i personalen '
                  "som utsatte eleven.</p>") if saknas else ""
        # Svaret visas på sidan: utan X-Ingen-Omladdning laddar app.js om sidan, och namnet syns aldrig (genomgången 2026-11-15).
        return HTMLResponse(f'<ul id="personal-lista">{rader}</ul>{saknas}<p><small>Det är loggat att du såg namnet, och varför.'
                            "</small></p>", headers={"X-Ingen-Omladdning": "1", "Cache-Control": "no-store"})

    @app.post("/api/huvudman/{rid}/sjalv-jav")
    async def huvudman_sjalv_jav(request: Request, rid: int):
        """Styrelseledamot (HUVUDMAN) anmäler eget jäv i en huvudmansanmälan och döljer den för sig själv (P3-EXT-03)."""
        from .api import kvitto
        user = require_role(request, "HUVUDMAN")
        conn = get_db()
        try:
            anmal_sjalv_jav(conn, user, "ANMALAN", rid)
            return JSONResponse(
                {"ok": True},
                headers=kvitto("Klart. Eget jäv är anmält och anmälan är dold för dig.",
                               **{"HX-Redirect": f"/huvudman/{rid}"}),
            )
        finally:
            conn.close()
