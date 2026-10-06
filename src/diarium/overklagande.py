"""Överklagande av ett beslut om avslag eller maskning, och korshänvisningar mellan ärenden.

En begäran får ett beslut av en beslutsfattare med delegation. Överklagas beslutet gör registratorn så här:
1. Registrera överklagandet. Det blir ett nytt ärende, som hänvisar till ärendet med beslutet (arende_lank).
2. Rättidsprövning: överklagandet ska ha kommit in inom tre veckor från att sökanden fick del av beslutet.
   Diariet räknar dagen. Kom det för sent, och besvärshänvisningen i beslutet var rätt, avvisas överklagandet.
3. Kom det in i tid: den som får besluta skriver skolans yttrande och gör ett paket till kammarrätten.
4. När kammarrätten har dömt registreras domen. Ändrade domstolen beslutet visas det på den ursprungliga begäran.

Allt som skolan skriver sparas som upprättade handlingar i överklagandets ärende. Lagrummen kommer från lagwikin
(osl-6): 6 kap. 7, 8 och 11 §§ OSL och 43-46 §§ förvaltningslagen. Det som lagwikin inte säger är markerat med
[kontrollera med jurist].
"""
import json
import re
from datetime import date, timedelta

from .db import logg
from .service import (stockholm_now, arende_skapa, arende_avsluta, handling_koppla, berakna_bevaras_till,
                      fts_uppdatera, pdf_fran_markdown, arbetsdagar_fram, svenska_helgdagar)

STATUS_TEXT = {"OVERKLAGAD": "Överklagad – rättidsprövas", "OVERLAMNAD": "Överlämnad till kammarrätten",
               "AVVISAD": "Avvisad", "AVGJORD": "Avgjord"}
STATUS_KLASS = {"OVERKLAGAD": "badge-varning", "OVERLAMNAD": "", "AVVISAD": "", "AVGJORD": "badge-ok"}
UTFALL = {"AVSLOGS": "Avslogs", "BIFOLLS": "Bifölls helt", "BIFOLLS_DELVIS": "Bifölls delvis",
          "ATERFORVISADES": "Återförvisades"}
# Domen ändrar beslutet: då ska skolan göra något mer på den ursprungliga begäran.
NASTA_STEG = {"BIFOLLS": "Kammarrätten har ändrat beslutet: lämna ut enligt domen.",
              "BIFOLLS_DELVIS": "Kammarrätten har ändrat beslutet: lämna ut enligt domen.",
              "ATERFORVISADES": "Kammarrätten har skickat tillbaka ärendet till skolan: pröva begäran på nytt enligt domen."}
FILTYPER = {".pdf", ".jpg", ".jpeg", ".png", ".eml"}
VECKODAGAR = ["måndag", "tisdag", "onsdag", "torsdag", "fredag", "lördag", "söndag"]
STANDARD_KAMMARRATT = "Kammarrätten i Stockholm"
BESLUT_TYPNAMN = {"AVSLAG": "Avslag", "DELVIS_AVSLAG": "Delvis avslag", "UTLAMNANDE": "Utlämnande med maskning"}


# ---------------------------------------------------------------------------------------------------------------------
# Datum och rättidsprövning
# ---------------------------------------------------------------------------------------------------------------------

def _idag():
    return stockholm_now().date()


def _datum(text, vad):
    """Ett datum från formuläret (ÅÅÅÅ-MM-DD), inte i framtiden."""
    try:
        d = date.fromisoformat((text or "").strip())
    except ValueError:
        raise ValueError(f"Skriv {vad} som år-månad-dag, till exempel 2027-03-14.")
    if d > _idag():
        raise ValueError(f"{vad[0].upper()}{vad[1:]} kan inte vara i framtiden.")
    return d


def sista_dag(fick_del):
    """Sista dag för att överklaga: tre veckor efter dagen då sökanden fick del av beslutet (44 § förvaltningslagen).
    Är den dagen en lördag, söndag eller helgdag flyttas den till nästa arbetsdag. Helgdagarna och arbetsdagarna kommer
    från service.py. Att midsommar-, jul- och nyårsafton också räknas som lediga dagar vid en frist stämmer med
    lagen om allmänna helgdagar [kontrollera med jurist]."""
    return arbetsdagar_fram(fick_del + timedelta(weeks=3), 0)


def _flytt_text(fick_del):
    """Förklaringen när sista dag har flyttats, annars tom."""
    nominell = fick_del + timedelta(weeks=3)
    if sista_dag(fick_del) == nominell:
        return ""
    helg = svenska_helgdagar(nominell.year).get(nominell)
    vad = f"{VECKODAGAR[nominell.weekday()]} {nominell.isoformat()}" + (f" ({helg.lower()})" if helg and nominell.weekday() < 5 else "")
    return f"Tre veckor efter {fick_del.isoformat()} är {vad}. Det är inte en arbetsdag, så sista dag är nästa arbetsdag."


def rattidsprovning(ov):
    """Rättidsprövningen för ett överklagande (en rad ur tabellen overklagande).
    Skickas vidare: överklagandet ska till kammarrätten. Det gäller om det kom in i tid, eller om det kom in för sent
    därför att besvärshänvisningen var fel eller saknades (45 § förvaltningslagen: då avvisas det inte)."""
    fick_del = date.fromisoformat(ov["fick_del_at"])
    inkom = date.fromisoformat(ov["inkom_at"])
    sd = sista_dag(fick_del)
    i_tid = inkom <= sd
    fel = bool(ov["hanvisning_fel"])
    return {"sista_dag": sd.isoformat(), "i_tid": i_tid, "hanvisning_fel": fel, "flytt": _flytt_text(fick_del),
            "skickas_vidare": i_tid or fel, "kan_avvisas": not i_tid and not fel,
            "text": "Kom in i tid" if i_tid else f"Kom in för sent (sista dag var {sd.isoformat()})"}


# ---------------------------------------------------------------------------------------------------------------------
# Korshänvisningar mellan ärenden
# ---------------------------------------------------------------------------------------------------------------------

def lankar_for(conn, arende_id):
    """Ärenden som hör ihop med ärendet, åt båda hållen, med en mening som säger hur."""
    ut = []
    for r in conn.execute(
            "SELECT l.id, l.from_id, l.till_id, l.typ, l.skapad_at, fa.arende_nr AS fran_nr, fa.rubrik AS fran_rubrik, "
            "ta.arende_nr AS till_nr, ta.rubrik AS till_rubrik FROM arende_lank l "
            "JOIN arende fa ON fa.id = l.from_id JOIN arende ta ON ta.id = l.till_id "
            "WHERE l.from_id = ? OR l.till_id = ? ORDER BY l.id", (arende_id, arende_id)):
        jag_ar_fran = r["from_id"] == arende_id
        andra_id = r["till_id"] if jag_ar_fran else r["from_id"]
        nr = r["till_nr"] if jag_ar_fran else r["fran_nr"]
        rubrik = r["till_rubrik"] if jag_ar_fran else r["fran_rubrik"]
        if r["typ"] == "OVERKLAGANDE_AV":
            text = f"Överklagande av beslut i ärende {nr}" if jag_ar_fran else f"Beslutet överklagades: ärende {nr}"
        else:
            text = f"Hör ihop med ärende {nr}"
        ut.append({"id": r["id"], "arende_id": andra_id, "arende_nr": nr, "rubrik": rubrik, "typ": r["typ"],
                   "text": text, "kan_ta_bort": r["typ"] == "RELATERAT"})
    return ut


def lanka(conn, arende_id, nr, user):
    """Registratorn kopplar ärendet till ett annat ärende (typ RELATERAT). Returnerar länkens id."""
    if user["roll"] != "ADMIN":
        raise PermissionError("Bara registratorn kopplar ihop ärenden.")
    nr = " ".join((nr or "").split())
    if not nr:
        raise ValueError("Skriv numret på det andra ärendet, till exempel 2027-0012.")
    egna = conn.execute("SELECT id FROM arende WHERE id = ?", (arende_id,)).fetchone()
    if not egna:
        raise LookupError("Ärendet finns inte.")
    annat = conn.execute("SELECT id FROM arende WHERE arende_nr = ?", (nr,)).fetchone()
    if not annat:
        raise ValueError(f"Det finns inget ärende med numret {nr}. Skriv det som ÅÅÅÅ-NNNN, till exempel 2027-0012.")
    if annat["id"] == arende_id:
        raise ValueError("Ett ärende kan inte höra ihop med sig självt.")
    if conn.execute("SELECT 1 FROM arende_lank WHERE (from_id = ? AND till_id = ?) OR (from_id = ? AND till_id = ?)",
                    (arende_id, annat["id"], annat["id"], arende_id)).fetchone():
        raise ValueError("De två ärendena hör redan ihop.")
    with conn:
        lid = conn.execute("INSERT INTO arende_lank (from_id, till_id, typ, skapad_at, skapad_av) VALUES (?, ?, 'RELATERAT', ?, ?)",
                           (arende_id, annat["id"], stockholm_now().isoformat(), str(user["id"]))).lastrowid
        logg(conn, "ANVANDARE", "CREATE", "arende_lank", lid, aktor_id=str(user["id"]),
             efter=json.dumps({"typ": "RELATERAT", "from_id": arende_id, "till_id": annat["id"], "till_nr": nr}))
    return lid


def lank_ta_bort(conn, arende_id, lank_id, user):
    """Registratorn tar bort en vanlig koppling. Kopplingen mellan ett överklagande och beslutet går inte att ta bort."""
    if user["roll"] != "ADMIN":
        raise PermissionError("Bara registratorn tar bort en koppling mellan ärenden.")
    r = conn.execute("SELECT * FROM arende_lank WHERE id = ? AND (from_id = ? OR till_id = ?)",
                     (lank_id, arende_id, arende_id)).fetchone()
    if not r:
        raise LookupError("Kopplingen finns inte.")
    if r["typ"] != "RELATERAT":
        raise ValueError("Kopplingen mellan ett överklagande och beslutet kan inte tas bort.")
    with conn:
        conn.execute("DELETE FROM arende_lank WHERE id = ?", (lank_id,))
        logg(conn, "ANVANDARE", "DELETE", "arende_lank", lank_id, aktor_id=str(user["id"]),
             fore=json.dumps({"typ": r["typ"], "from_id": r["from_id"], "till_id": r["till_id"]}))


# ---------------------------------------------------------------------------------------------------------------------
# Hjälpmedel
# ---------------------------------------------------------------------------------------------------------------------

def _namn(conn, anv_id):
    r = conn.execute("SELECT namn FROM anvandare WHERE id = ?", (anv_id,)).fetchone() if str(anv_id or "").isdigit() else None
    return r["namn"] if r else ""


def _inst(conn, nyckel, standard=""):
    r = conn.execute("SELECT varde FROM installning WHERE nyckel = ?", (nyckel,)).fetchone()
    return r["varde"] if r and r["varde"] else standard


def _mall(mall_id, ersatt):
    """Mallens text med platshållarna ifyllda (content/mallar)."""
    from .katalog import ladda_mallar
    text = ladda_mallar()[mall_id]["text"]
    for k, v in ersatt.items():
        text = text.replace("{{" + k + "}}", v or "")
    return text


def _notis(conn, roll, anv_id, handling_id, text, lank):
    conn.execute("INSERT INTO notis (ts, roll, anvandare_id, handling_id, skal, lank) VALUES (?, ?, ?, ?, ?, ?)",
                 (stockholm_now().isoformat(), roll, anv_id, handling_id, text, lank))


def _notisera_beslutsfattare(conn, beslut, user, handling_id, text, lank):
    """Notis till den som fattade beslutet (eller, om hen inte längre är aktiv, till dem som får besluta nu)."""
    mottagare = [r for r in conn.execute("SELECT id, roll FROM anvandare WHERE id = ? AND aktiv = 1",
                                         (beslut["beslutsfattare"],))] if str(beslut["beslutsfattare"]).isdigit() else []
    if not mottagare:
        mottagare = list(conn.execute("SELECT id, roll FROM anvandare WHERE aktiv = 1 AND far_besluta = 1 "
                                      "AND roll IN ('SYSADMIN', 'ADMIN', 'BESLUTSFATTARE')"))
    for m in mottagare:
        if m["id"] != user["id"]:
            _notis(conn, m["roll"], m["id"], handling_id, text, lank)


def _kontrollera_fil(data, filnamn, mime):
    if not data:
        raise ValueError("Välj filen.")
    namn = (filnamn or "").lower()
    ext = "." + namn.rsplit(".", 1)[-1] if "." in namn else ""
    if ext not in FILTYPER and (mime or "") not in ("application/pdf", "image/jpeg", "image/png", "message/rfc822",
                                                       "application/eml"):
        raise ValueError("Filen ska vara en PDF, en bild (JPG eller PNG) eller ett e-postmeddelande (.eml).")
    return ext


def _upprattad(conn, store, user, arende_id, pdf, filnamn, beskrivning, mottagare=None):
    """Spara en PDF som skolan har skrivit som en upprättad handling i ärendet. Returnerar handlingens id."""
    from .intake import ingest
    nu = stockholm_now()
    aktor = ("ANVANDARE", str(user["id"]))
    hid = ingest(conn, store, pdf, filnamn, "application/pdf", aktor=aktor)
    handling_koppla(conn, hid, arende_id, aktor=aktor)
    with conn:
        conn.execute("""UPDATE handling SET riktning = 'UPPRATTAD', allman_status = 'ALLMAN', kanal = 'EGEN', inkom_at = NULL,
            upprattad_at = ?, avsandare = ?, mottagare = ?, beskrivning = ?, process_kod = '9.9', bevaras_till = ?,
            granskad_av = ?, granskad_at = ?, datum_osaker = 0 WHERE id = ?""",
                     (nu.isoformat(), f"{_inst(conn, 'huvudman_namn', 'Skolan')} ({user['namn']})", mottagare, beskrivning,
                      berakna_bevaras_till(conn, "9.9", nu.isoformat()), str(user["id"]), nu.isoformat(), hid))
        fts_uppdatera(conn, hid, beskrivning)
    return hid


def _fil_id(conn, handling_id):
    r = conn.execute("SELECT id FROM fil WHERE handling_id = ? AND roll IN ('ORIGINAL', 'BESLUT') ORDER BY id LIMIT 1",
                     (handling_id,)).fetchone() if handling_id else None
    return r[0] if r else None


def hamta(conn, ov_id):
    r = conn.execute("SELECT * FROM overklagande WHERE id = ?", (ov_id,)).fetchone()
    if not r:
        raise LookupError("Överklagandet finns inte.")
    return dict(r)


def _logg_status(conn, ov, user, efter, orsak=None, fore=None):
    logg(conn, "ANVANDARE", "UPDATE", "overklagande", ov["id"], aktor_id=str(user["id"]), orsak=orsak,
         fore=json.dumps(fore, ensure_ascii=False) if fore else None, efter=json.dumps(efter, ensure_ascii=False))


# ---------------------------------------------------------------------------------------------------------------------
# Registrera överklagandet
# ---------------------------------------------------------------------------------------------------------------------

def beslut_att_overklaga(conn, begaran_id):
    """Det senaste beslutet i begäran som går att överklaga: avslag, delvis avslag eller utlämnande med maskning
    (6 kap. 7 § OSL). Ett beslut att lämna ut allt går inte att överklaga. Returnerar en rad eller None."""
    b = conn.execute("SELECT arende_id FROM begaran WHERE id = ?", (begaran_id,)).fetchone()
    if not b:
        return None
    for r in conn.execute("SELECT * FROM beslut WHERE arende_id = ? ORDER BY id DESC", (b["arende_id"],)):
        if r["typ"] in ("AVSLAG", "DELVIS_AVSLAG") or json.loads(r["omfattning"] or "{}").get("maskning_ids"):
            return r
    return None


def kan_registrera(conn, begaran_id):
    """(beslutet, None) om ett överklagande kan registreras, annars (None, orsaken)."""
    beslut = beslut_att_overklaga(conn, begaran_id)
    if not beslut:
        return None, "Det finns inget beslut om avslag eller maskning som går att överklaga."
    if conn.execute("SELECT 1 FROM overklagande WHERE beslut_id = ? AND status IN ('OVERKLAGAD', 'OVERLAMNAD')",
                    (beslut["id"],)).fetchone():
        return None, "Beslutet är redan överklagat, och överklagandet är inte avgjort."
    return beslut, None


def forslag_fick_del(conn, begaran_id):
    """Dagen då sökanden fick del av beslutet, som förslag: när mottagningsbeviset kom, annars när begäran expedierades
    (eller handlingarna lämnades ut). Registratorn kan ändra dagen."""
    b = conn.execute("SELECT mottagningsbevis_at, expedierad_at, lamnad_at FROM begaran WHERE id = ?", (begaran_id,)).fetchone()
    return ((b["mottagningsbevis_at"] or b["expedierad_at"] or b["lamnad_at"] or "")[:10]) if b else ""


def registrera(conn, store, begaran_id, user, data, filnamn, mime, kom_in, fick_del, kanal="BREV"):
    """Registrera ett överklagande: nytt ärende, överklagandet som inkommen handling, korshänvisning och notiser.
    Returnerar (överklagandets id, ärendets id)."""
    from . import skapa
    from .intake import ingest
    if user["roll"] != "ADMIN":
        raise PermissionError("Bara registratorn registrerar ett överklagande.")
    beg = conn.execute("SELECT b.*, a.arende_nr FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE b.id = ?",
                       (begaran_id,)).fetchone()
    if not beg:
        raise LookupError("Begäran finns inte.")
    beslut, orsak = kan_registrera(conn, begaran_id)
    if not beslut:
        raise ValueError(orsak)
    ext = _kontrollera_fil(data, filnamn, mime)
    if ext != ".eml" and kanal not in skapa.KANALER_IN:
        raise ValueError("Välj hur överklagandet kom in.")
    inkom = _datum(kom_in, "dagen då överklagandet kom in")
    fick = _datum(fick_del, "dagen då sökanden fick del av beslutet")
    if fick < date.fromisoformat(beslut["beslutat_at"][:10]):
        raise ValueError("Sökanden kan inte ha fått beslutet före dagen då det fattades. Kontrollera datumet.")
    if fick > inkom:
        raise ValueError("Sökanden kan inte ha fått beslutet efter att överklagandet kom in. Kontrollera datumen.")
    finns = skapa.dublett(conn, data)
    if finns:
        raise ValueError(f"Samma fil finns redan i diariet (handling {finns}). Är det samma överklagande, öppna den handlingen i stället.")

    nu = stockholm_now()
    aktor = ("ANVANDARE", str(user["id"]))
    uid = str(user["id"])
    rubrik = f"Överklagande av beslut i ärende {beg['arende_nr']}"
    fore = conn.execute("SELECT COALESCE(MAX(id), 0) FROM handling").fetchone()[0]
    hid = ingest(conn, store, data, filnamn or "overklagande", mime or "application/octet-stream", aktor=aktor,
                 kanal=None if ext == ".eml" else kanal, inkom=inkom.isoformat() + "T12:00:00")
    if hid <= fore:
        raise ValueError(f"Det här e-postmeddelandet finns redan i diariet (handling {hid}).")
    aid = arende_skapa(conn, rubrik, process_kod="9.9", aktor=aktor)
    handling_koppla(conn, hid, aid, aktor=aktor)
    with conn:
        conn.execute("""UPDATE handling SET beskrivning = ?, process_kod = '9.9', allman_status = 'ALLMAN',
            avsandare = COALESCE(avsandare, ?), bevaras_till = ?, granskad_av = ?, granskad_at = ? WHERE id = ?""",
                     (rubrik, beg["sokande"] or "Sökanden", berakna_bevaras_till(conn, "9.9", nu.isoformat()), uid,
                      nu.isoformat(), hid))
        fts_uppdatera(conn, hid, rubrik)
        lid = conn.execute("INSERT INTO arende_lank (from_id, till_id, typ, skapad_at, skapad_av) "
                           "VALUES (?, ?, 'OVERKLAGANDE_AV', ?, ?)", (aid, beg["arende_id"], nu.isoformat(), uid)).lastrowid
        logg(conn, "ANVANDARE", "CREATE", "arende_lank", lid, aktor_id=uid,
             efter=json.dumps({"typ": "OVERKLAGANDE_AV", "from_id": aid, "till_id": beg["arende_id"]}))
        oid = conn.execute(
            "INSERT INTO overklagande (begaran_id, beslut_id, arende_id, handling_id, inkom_at, fick_del_at, status, skapad_at, skapad_av) "
            "VALUES (?, ?, ?, ?, ?, ?, 'OVERKLAGAD', ?, ?)",
            (begaran_id, beslut["id"], aid, hid, inkom.isoformat(), fick.isoformat(), nu.isoformat(), uid)).lastrowid
        ov = hamta(conn, oid)
        rp = rattidsprovning(ov)
        logg(conn, "ANVANDARE", "CREATE", "overklagande", oid, aktor_id=uid,
             efter=json.dumps({"begaran_id": begaran_id, "beslut_id": beslut["id"], "arende": aid, "handling_id": hid,
                               "inkom": ov["inkom_at"], "fick_del": ov["fick_del_at"], "sista_dag": rp["sista_dag"],
                               "i_tid": rp["i_tid"]}, ensure_ascii=False))
        # Beslutsfattaren och registratorerna får veta. Den som registrerade vet redan.
        text = (f"Beslutet i ärende {beg['arende_nr']} har överklagats (ärende {_arendenr(conn, aid)}). "
                + ("Överklagandet kom in i tid." if rp["i_tid"] else f"Överklagandet kom in för sent (sista dag var {rp['sista_dag']})."))
        lank = f"/arenden/{aid}#overklagande"
        _notisera_beslutsfattare(conn, beslut, user, hid, text, lank)
        _notis(conn, "ADMIN", None, hid, text, lank)
    return oid, aid


def _arendenr(conn, arende_id):
    r = conn.execute("SELECT arende_nr FROM arende WHERE id = ?", (arende_id,)).fetchone()
    return r[0] if r else ""


# ---------------------------------------------------------------------------------------------------------------------
# Rättidsprövningen: dagen och besvärshänvisningen kan rättas
# ---------------------------------------------------------------------------------------------------------------------

def _krav_rolle(user):
    if user["roll"] not in ("ADMIN", "BESLUTSFATTARE"):
        raise PermissionError("Du har inte behörighet till det här.")


def _krav_beslutsratt(user):
    if not user.get("kan_besluta"):
        raise PermissionError("Bara den som har delegation får göra det här.")


def spara_rattidsprovning(conn, ov_id, user, fick_del, hanvisning_fel):
    """Dagen då sökanden fick del av beslutet och om besvärshänvisningen var fel eller saknades. Loggas."""
    _krav_rolle(user)
    ov = hamta(conn, ov_id)
    if ov["status"] != "OVERKLAGAD":
        raise ValueError("Överklagandet är redan prövat.")
    fick = _datum(fick_del, "dagen då sökanden fick del av beslutet")
    if fick > date.fromisoformat(ov["inkom_at"]):
        raise ValueError("Sökanden kan inte ha fått beslutet efter att överklagandet kom in.")
    fel = 1 if hanvisning_fel else 0
    with conn:
        conn.execute("UPDATE overklagande SET fick_del_at = ?, hanvisning_fel = ? WHERE id = ?", (fick.isoformat(), fel, ov_id))
        ny = hamta(conn, ov_id)
        _logg_status(conn, ov, user, {"fick_del_at": ny["fick_del_at"], "hanvisning_fel": fel,
                                      "sista_dag": rattidsprovning(ny)["sista_dag"], "i_tid": rattidsprovning(ny)["i_tid"]},
                     fore={"fick_del_at": ov["fick_del_at"], "hanvisning_fel": ov["hanvisning_fel"]},
                     orsak="Rättidsprövning ändrad")


# ---------------------------------------------------------------------------------------------------------------------
# Yttrande och paket till kammarrätten
# ---------------------------------------------------------------------------------------------------------------------

def yttrande_forslag(conn, ov):
    """Det första förslaget till vad beslutet gick ut på, skrivet av diariet ur beslutet."""
    beslut = conn.execute("SELECT * FROM beslut WHERE id = ?", (ov["beslut_id"],)).fetchone()
    nr = _arendenr(conn, conn.execute("SELECT arende_id FROM begaran WHERE id = ?", (ov["begaran_id"],)).fetchone()[0])
    handl = [r[0] for r in conn.execute(
        "SELECT h.beskrivning FROM begaran_handling bh JOIN handling h ON h.id = bh.handling_id WHERE bh.begaran_id = ? ORDER BY h.id",
        (ov["begaran_id"],)) if r[0]]
    vad = ("Skolan avslog begäran." if beslut["typ"] == "AVSLAG"
           else "Skolan lämnade ut handlingarna, men dolde vissa uppgifter (maskning).")
    from .service import lagrum_text
    lagrum = [lagrum_text(x) for x in json.loads(beslut["lagrum"] or "[]")]
    return (f"{vad} Beslutet fattades {beslut['beslutat_at'][:10]} i ärende {nr}."
            + (f" Det gällde: {'; '.join(handl)}." if handl else "")
            + (f" Skälet var sekretess enligt {', '.join(lagrum)}." if lagrum else ""))


def spara_yttrande(conn, ov_id, user, beslutet, asikt, skal):
    """Spara utkastet till skolans yttrande. Det blir en handling först när paketet görs."""
    _krav_beslutsratt(user)
    ov = hamta(conn, ov_id)
    if ov["status"] != "OVERKLAGAD" or not rattidsprovning(ov)["skickas_vidare"]:
        raise ValueError("Det går inte att skriva ett yttrande nu.")
    text = [(x or "").strip() for x in (beslutet, asikt, skal)]
    if any(len(x) > 10000 for x in text):
        raise ValueError("Texten är för lång. Skriv högst 10 000 tecken i varje ruta.")
    with conn:
        conn.execute("UPDATE overklagande SET yttrande_beslutet = ?, yttrande_asikt = ?, yttrande_skal = ? WHERE id = ?",
                     (*text, ov_id))
        _logg_status(conn, ov, user, {"yttrande_utkast": True, "tecken": sum(len(x) for x in text)}, orsak="Utkast till yttrande")


def yttrande_klart(ov):
    return bool((ov.get("yttrande_beslutet") or "").strip() and (ov.get("yttrande_asikt") or "").strip()
                and (ov.get("yttrande_skal") or "").strip())


def yttrande_text(conn, ov, user):
    """Yttrandet som markdown (till PDF), ifyllt ur utkastet."""
    nr_beslut = _arendenr(conn, conn.execute("SELECT arende_id FROM begaran WHERE id = ?", (ov["begaran_id"],)).fetchone()[0])
    return _mall("yttrande_overklagande", {
        "huvudman": _inst(conn, "huvudman_namn", "Huvudmannen"), "diarienummer": nr_beslut,
        "overklagande_nr": _arendenr(conn, ov["arende_id"]),
        "beslutet": (ov.get("yttrande_beslutet") or "").strip(), "skolans_uppfattning": (ov.get("yttrande_asikt") or "").strip(),
        "skal": (ov.get("yttrande_skal") or "").strip(), "beslutsfattare": user["namn"],
        "datum": _idag().isoformat()})


def yttrande_pdf(conn, ov, user):
    return pdf_fran_markdown(yttrande_text(conn, ov, user), sidfot=f"Yttrande · ärende {_arendenr(conn, ov['arende_id'])}")


def _pdf_av_fil(conn, store, fil_id):
    """PDF-bytes för en fil (PDF-kopia om originalet är en bild eller ett e-postmeddelande), eller None."""
    from .pdfkopia import pdf_kopia
    kid = pdf_kopia(conn, store, fil_id)
    f = conn.execute("SELECT sha256 FROM fil WHERE id = ?", (kid,)).fetchone() if kid else None
    try:
        return store.read(f["sha256"]) if f else None
    except (FileNotFoundError, ValueError):
        return None


def urval_handlingar(conn, ov):
    """Handlingarna ur den ursprungliga begäran som följer med till kammarrätten.
    Med följer bara det som redan är maskat, eller som är offentligt och lämnades ut hel. Ett original med sekretess
    följer aldrig med. Returnerar (med: [{fil_id, titel}], ej_med: [beskrivning])."""
    beslut = conn.execute("SELECT * FROM beslut WHERE id = ?", (ov["beslut_id"],)).fetchone()
    fil_ids = [] if beslut["typ"] == "AVSLAG" else json.loads(beslut["omfattning"] or "{}").get("fil_ids", [])
    med, sedda, med_handlingar = [], set(), set()
    for fid in fil_ids:
        f = conn.execute("SELECT f.id, f.sha256, f.roll, f.handling_id, h.beskrivning, h.sekretess_lagrum FROM fil f "
                         "JOIN handling h ON h.id = f.handling_id WHERE f.id = ?", (fid,)).fetchone()
        if not f or f["sha256"] in sedda:
            continue
        beskr = f["beskrivning"] or f"handling {f['handling_id']}"
        if f["roll"] == "MASKERAD":
            titel = f"{beskr} (maskad)"
        else:
            bh = conn.execute("SELECT status FROM begaran_handling WHERE begaran_id = ? AND handling_id = ?",
                              (ov["begaran_id"], f["handling_id"])).fetchone()
            if f["roll"] != "ORIGINAL" or not bh or bh["status"] != "OFFENTLIG" or json.loads(f["sekretess_lagrum"] or "[]"):
                continue
            titel = f"{beskr} (lämnades ut hel)"
        sedda.add(f["sha256"])
        med_handlingar.add(f["handling_id"])
        med.append({"fil_id": f["id"], "handling_id": f["handling_id"], "titel": titel})
    ej_med = [r[0] or f"handling {r[1]}" for r in conn.execute(
        "SELECT h.beskrivning, h.id FROM begaran_handling bh JOIN handling h ON h.id = bh.handling_id "
        "WHERE bh.begaran_id = ? ORDER BY h.id", (ov["begaran_id"],)) if r[1] not in med_handlingar]
    return med, ej_med


def _stampla(pdf, text):
    """Liten grå text överst på första sidan, så att man ser vilken bilaga sidan hör till."""
    import pymupdf
    with pymupdf.open(stream=pdf, filetype="pdf") as d:
        if d.page_count:
            skrivare = pymupdf.TextWriter(d[0].rect, color=(0.35, 0.35, 0.35))
            skrivare.append((24, 16), text, font=pymupdf.Font("helv"), fontsize=7.5)  # som i pdf_fran_markdown: Unicode
            skrivare.write_text(d[0])
        return d.tobytes()


def _slaihop(delar):
    import pymupdf
    ut = pymupdf.open()
    for d in delar:
        with pymupdf.open(stream=d, filetype="pdf") as kalla:
            ut.insert_pdf(kalla)
    return ut.tobytes(garbage=3, deflate=True)


def paket_bilagor(conn, store, ov, yttrande_pdf_):
    """Bilagorna i paketet i ordning: [(titel, pdf)], och en lista med det som inte kunde följa med."""
    beslut = conn.execute("SELECT * FROM beslut WHERE id = ?", (ov["beslut_id"],)).fetchone()
    nr_beslut = _arendenr(conn, conn.execute("SELECT arende_id FROM begaran WHERE id = ?", (ov["begaran_id"],)).fetchone()[0])
    bilagor, ej = [], []
    fil_id = _fil_id(conn, ov["handling_id"])
    pdf = _pdf_av_fil(conn, store, fil_id) if fil_id else None
    if pdf:
        bilagor.append((f"Överklagandet (kom in {ov['inkom_at']})", pdf))
    else:
        ej.append("överklagandet (filen går inte att göra om till PDF)")
    bilagor.append(("Skolans yttrande", yttrande_pdf_))
    if beslut["dokument_fil_id"]:
        bpdf = _pdf_av_fil(conn, store, beslut["dokument_fil_id"])
        if bpdf:
            bilagor.append((f"Beslutet {beslut['beslutat_at'][:10]} i ärende {nr_beslut}", bpdf))
        else:
            ej.append("beslutet")
    med, _ = urval_handlingar(conn, ov)
    for m in med:
        hpdf = _pdf_av_fil(conn, store, m["fil_id"])
        if hpdf:
            bilagor.append((m["titel"], hpdf))
        else:
            ej.append(m["titel"] + " (går inte att göra om till PDF)")
    return bilagor, ej


def skapa_paket(conn, store, ov_id, user, kammarratt):
    """Gör paketet till kammarrätten: följebrev, överklagandet, yttrandet, beslutet och de maskade handlingarna i en PDF.
    Yttrandet och paketet sparas som upprättade handlingar i överklagandets ärende. Överklagandet markeras som
    överlämnat. Returnerar paketets handling-id."""
    _krav_beslutsratt(user)
    ov = hamta(conn, ov_id)
    if ov["status"] != "OVERKLAGAD":
        raise ValueError("Överklagandet är redan överlämnat eller avgjort.")
    rp = rattidsprovning(ov)
    if not rp["skickas_vidare"]:
        raise ValueError("Överklagandet kom in för sent. Det ska avvisas, inte skickas till kammarrätten.")
    if not yttrande_klart(ov):
        raise ValueError("Skriv skolans yttrande först: alla tre rutorna ska vara ifyllda.")
    kammarratt = " ".join((kammarratt or "").split())
    if not kammarratt or len(kammarratt) > 100:
        raise ValueError("Skriv vilken kammarrätt paketet ska till, till exempel Kammarrätten i Stockholm.")
    beslut = conn.execute("SELECT * FROM beslut WHERE id = ?", (ov["beslut_id"],)).fetchone()
    nr = _arendenr(conn, ov["arende_id"])
    nr_beslut = _arendenr(conn, conn.execute("SELECT arende_id FROM begaran WHERE id = ?", (ov["begaran_id"],)).fetchone()[0])

    ypdf = yttrande_pdf(conn, ov, user)
    bilagor, ej = paket_bilagor(conn, store, ov, ypdf)
    _, ej_handlingar = urval_handlingar(conn, ov)
    ej += ej_handlingar
    rader = [f"Bilaga {i}. {titel}" for i, (titel, _) in enumerate(bilagor, 1)]
    ej_text = ("Det här följer inte med: " + "; ".join(ej) + ". De innehåller sekretessbelagda uppgifter som inte är maskade, "
               "eller går inte att skicka som PDF. Skolan har dem och skickar dem om kammarrätten ber om det."
               if ej else "Alla handlingar som begäran gäller följer med.")
    foljebrev = pdf_fran_markdown(_mall("oversandelse_kammarratten", {
        "huvudman": _inst(conn, "huvudman_namn", "Huvudmannen"), "kammarratt": kammarratt, "diarienummer": nr_beslut,
        "overklagande_nr": nr, "beslutsdatum": beslut["beslutat_at"][:10], "fick_del": ov["fick_del_at"],
        "inkom": ov["inkom_at"], "bilagor": "\n".join(rader), "ej_med": ej_text,
        "postadress": _inst(conn, "huvudman_postadress", "[uppgift saknas: postadress]"),
        "epost": _inst(conn, "huvudman_epost", "[uppgift saknas: e-post]"), "beslutsfattare": user["namn"],
        "datum": _idag().isoformat()}), sidfot=f"Överlämnande till kammarrätten · ärende {nr}")
    delar = [foljebrev] + [_stampla(pdf, f"Bilaga {i} – {titel} – ärende {nr}") for i, (titel, pdf) in enumerate(bilagor, 1)]
    paket = _slaihop(delar)

    y_hid = _upprattad(conn, store, user, ov["arende_id"], ypdf, "yttrande.pdf",
                       f"Yttrande till kammarrätten – ärende {nr_beslut}", mottagare=kammarratt)
    p_hid = _upprattad(conn, store, user, ov["arende_id"], paket, "paket_till_kammarratten.pdf",
                       f"Paket till kammarrätten – överklagande, ärende {nr_beslut}", mottagare=kammarratt)
    idag = _idag().isoformat()
    with conn:
        conn.execute("UPDATE overklagande SET status = 'OVERLAMNAD', overlamnad_at = ?, kammarratt = ?, "
                     "yttrande_handling_id = ?, paket_handling_id = ? WHERE id = ?", (idag, kammarratt, y_hid, p_hid, ov_id))
        conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('kammarratt', ?)", (kammarratt,))
        _logg_status(conn, ov, user, {"status": "OVERLAMNAD", "overlamnad_at": idag, "kammarratt": kammarratt,
                                      "yttrande_handling_id": y_hid, "paket_handling_id": p_hid, "sidor_bilagor": len(bilagor),
                                      "ej_med": len(ej)}, fore={"status": "OVERKLAGAD"})
        text = (f"Paketet till kammarrätten för överklagandet i ärende {nr} är klart. Skicka det skyndsamt till {kammarratt}. "
                "Diariet skickar inget själv.")
        _notis(conn, "ADMIN", None, p_hid, text, f"/arenden/{ov['arende_id']}#overklagande")
    return p_hid


# ---------------------------------------------------------------------------------------------------------------------
# Avvisa ett överklagande som kom in för sent
# ---------------------------------------------------------------------------------------------------------------------

def avvisa(conn, store, ov_id, user):
    """Beslut om att avvisa överklagandet (45 § förvaltningslagen, 6 kap. 11 § OSL). Sparas som upprättad handling i
    överklagandets ärende och som beslut. Returnerar handlingens id."""
    _krav_beslutsratt(user)
    ov = hamta(conn, ov_id)
    if ov["status"] != "OVERKLAGAD":
        raise ValueError("Överklagandet är redan prövat.")
    rp = rattidsprovning(ov)
    if rp["i_tid"]:
        raise ValueError("Överklagandet kom in i tid. Det ska inte avvisas.")
    if rp["hanvisning_fel"]:
        raise ValueError("Besvärshänvisningen var fel eller saknades. Då får överklagandet inte avvisas (45 § förvaltningslagen).")
    beslut = conn.execute("SELECT * FROM beslut WHERE id = ?", (ov["beslut_id"],)).fetchone()
    nr = _arendenr(conn, ov["arende_id"])
    nr_beslut = _arendenr(conn, conn.execute("SELECT arende_id FROM begaran WHERE id = ?", (ov["begaran_id"],)).fetchone()[0])
    huvudman = _inst(conn, "huvudman_namn")
    anv = conn.execute("SELECT delegation_ref FROM anvandare WHERE id = ?", (user["id"],)).fetchone()
    hanv = _mall("besvarshanvisning", {
        "huvudman": huvudman or "[uppgift saknas: huvudman – fyll i under Inställningar]",
        "postadress": _inst(conn, "huvudman_postadress", "[uppgift saknas: postadress – fyll i under Inställningar]"),
        "epost": _inst(conn, "huvudman_epost", "[uppgift saknas: epost – fyll i under Inställningar]")})
    hanv = re.sub(r"^# ", "## ", hanv.strip(), flags=re.M)  # underrubrik i beslutet
    text = _mall("beslut_avvisning_overklagande", {
        "diarienummer": nr_beslut, "overklagande_nr": nr,
        "overklagat_beslut_datum": beslut["beslutat_at"][:10], "fick_del": ov["fick_del_at"], "sista_dag": rp["sista_dag"],
        "inkom": ov["inkom_at"], "beslutsfattare": user["namn"],
        "delegationsbeslut_ref": (anv["delegation_ref"] if anv and anv["delegation_ref"]
                                  else "[uppgift saknas: delegationsbeslut – fyll i under Inställningar]"),
        "beslutsdatum": _idag().isoformat(), "besvarshanvisning": hanv})
    pdf = pdf_fran_markdown(text)
    beg = conn.execute("SELECT sokande, sokande_kontakt FROM begaran WHERE id = ?", (ov["begaran_id"],)).fetchone()
    hid = _upprattad(conn, store, user, ov["arende_id"], pdf, "beslut_avvisning.pdf",
                     f"Beslut – avvisning av överklagande, ärende {nr_beslut}",
                     mottagare=(beg["sokande_kontakt"] or beg["sokande"] or "Den som har överklagat"))
    nu = stockholm_now()
    with conn:
        fil_id = _fil_id(conn, hid)
        bid = conn.execute("INSERT INTO beslut (arende_id, typ, omfattning, lagrum, motivering, beslutsfattare, beslutat_at, "
                           "dokument_fil_id) VALUES (?, 'AVVISNING', '{}', ?, ?, ?, ?, ?)",
                           (ov["arende_id"], json.dumps(["FL 45", "OSL 6:11"]),
                            f"Överklagandet kom in {ov['inkom_at']}, efter sista dag {rp['sista_dag']}.", str(user["id"]),
                            nu.isoformat(), fil_id)).lastrowid
        logg(conn, "ANVANDARE", "DECIDE", "beslut", bid, aktor_id=str(user["id"]), efter=json.dumps({"typ": "AVVISNING"}),
             orsak="Överklagandet kom in för sent")
        conn.execute("UPDATE overklagande SET status = 'AVVISAD', avvisad_at = ?, avvisning_handling_id = ? WHERE id = ?",
                     (nu.strftime("%Y-%m-%d"), hid, ov_id))
        _logg_status(conn, ov, user, {"status": "AVVISAD", "avvisning_handling_id": hid, "beslut_id": bid},
                     fore={"status": "OVERKLAGAD"})
        _notis(conn, "ADMIN", None, hid, f"Överklagandet i ärende {nr} är avvisat eftersom det kom in för sent. "
               "Skicka beslutet till den som överklagade.", f"/arenden/{ov['arende_id']}#overklagande")
    arende_avsluta(conn, ov["arende_id"], "Överklagandet avvisades eftersom det kom in för sent.",
                   aktor=("ANVANDARE", str(user["id"])))
    return hid


# ---------------------------------------------------------------------------------------------------------------------
# Domen
# ---------------------------------------------------------------------------------------------------------------------

def registrera_dom(conn, store, ov_id, user, data, filnamn, mime, utfall, datum, kanal="BREV"):
    """Registrera kammarrättens dom: filen som inkommen handling i överklagandets ärende, utfallet och datumet.
    Ändrade domstolen beslutet får registratorerna en notis, och den ursprungliga begäran visar nästa steg."""
    from . import skapa
    from .intake import ingest
    if user["roll"] != "ADMIN" and not user.get("kan_besluta"):
        raise PermissionError("Bara registratorn eller den som får besluta registrerar en dom.")
    ov = hamta(conn, ov_id)
    if ov["status"] != "OVERLAMNAD":
        raise ValueError("Domen kan registreras först när överklagandet är överlämnat till kammarrätten.")
    if utfall not in UTFALL:
        raise ValueError("Välj hur kammarrätten dömde.")
    ext = _kontrollera_fil(data, filnamn, mime)
    if ext != ".eml" and kanal not in skapa.KANALER_IN:
        raise ValueError("Välj hur domen kom in.")
    dag = _datum(datum, "dagen då domen kom")
    if dag < date.fromisoformat(ov["overlamnad_at"]):
        raise ValueError("Domen kan inte vara från före dagen då överklagandet överlämnades.")
    finns = skapa.dublett(conn, data)
    if finns:
        raise ValueError(f"Samma fil finns redan i diariet (handling {finns}).")
    nr = _arendenr(conn, ov["arende_id"])
    nr_beslut = _arendenr(conn, conn.execute("SELECT arende_id FROM begaran WHERE id = ?", (ov["begaran_id"],)).fetchone()[0])
    aktor = ("ANVANDARE", str(user["id"]))
    uid = str(user["id"])
    nu = stockholm_now()
    fore = conn.execute("SELECT COALESCE(MAX(id), 0) FROM handling").fetchone()[0]
    hid = ingest(conn, store, data, filnamn or "dom", mime or "application/octet-stream", aktor=aktor,
                 kanal=None if ext == ".eml" else kanal, inkom=dag.isoformat() + "T12:00:00")
    if hid <= fore:
        raise ValueError(f"Det här e-postmeddelandet finns redan i diariet (handling {hid}).")
    handling_koppla(conn, hid, ov["arende_id"], aktor=aktor)
    beskrivning = f"Dom från kammarrätten – överklagande, ärende {nr_beslut}"
    with conn:
        conn.execute("""UPDATE handling SET beskrivning = ?, process_kod = '9.9', allman_status = 'ALLMAN',
            avsandare = ?, bevaras_till = ?, granskad_av = ?, granskad_at = ? WHERE id = ?""",
                     (beskrivning, ov["kammarratt"] or "Kammarrätten", berakna_bevaras_till(conn, "9.9", nu.isoformat()), uid,
                      nu.isoformat(), hid))
        fts_uppdatera(conn, hid, beskrivning)
        conn.execute("UPDATE overklagande SET status = 'AVGJORD', dom_handling_id = ?, dom_utfall = ?, dom_at = ? WHERE id = ?",
                     (hid, utfall, dag.isoformat(), ov_id))
        _logg_status(conn, ov, user, {"status": "AVGJORD", "dom_handling_id": hid, "utfall": utfall, "dom_at": dag.isoformat()},
                     fore={"status": "OVERLAMNAD"})
        if utfall in NASTA_STEG:
            _notis(conn, "ADMIN", None, hid, f"Domen i överklagandet av beslutet i ärende {nr_beslut} är registrerad: "
                   f"{UTFALL[utfall].lower()}. {NASTA_STEG[utfall]}", f"/begaran/{ov['begaran_id']}#overklagande")
    arende_avsluta(conn, ov["arende_id"], f"Kammarrätten har dömt: {UTFALL[utfall].lower()}.", aktor=aktor)
    return hid


def dom_atgardad(conn, ov_id, user):
    """Skolan har gjort det domen kräver (till exempel lämnat ut handlingarna). Beskedet försvinner då från begäran och Idag."""
    if user["roll"] != "ADMIN" and not user.get("kan_besluta"):
        raise PermissionError("Bara registratorn eller den som får besluta kan markera det som gjort.")
    ov = hamta(conn, ov_id)
    if ov["status"] != "AVGJORD" or ov["dom_utfall"] not in NASTA_STEG:
        raise ValueError("Domen kräver ingen åtgärd av skolan.")
    with conn:
        conn.execute("UPDATE overklagande SET dom_atgardad_at = ? WHERE id = ?", (stockholm_now().isoformat(), ov_id))
        _logg_status(conn, ov, user, {"dom_atgardad": True}, orsak="Skolan har gjort det domen kräver")


# ---------------------------------------------------------------------------------------------------------------------
# Vyer: data till sidorna
# ---------------------------------------------------------------------------------------------------------------------

def _kort(conn, ov):
    """Det som både överklagandets ärende och den ursprungliga begäran visar om ett överklagande."""
    d = dict(ov)
    d["status_text"] = STATUS_TEXT[d["status"]]
    d["status_klass"] = STATUS_KLASS[d["status"]]
    d["arende_nr"] = _arendenr(conn, d["arende_id"])
    d["rp"] = rattidsprovning(d)
    d["utfall_text"] = UTFALL.get(d["dom_utfall"], "")
    d["nasta_steg"] = NASTA_STEG.get(d["dom_utfall"], "") if d["status"] == "AVGJORD" else ""
    return d


def begaran_vy(conn, user, begaran_id):
    """Överklagandena av en begäran, om ett nytt går att registrera, och beskedet när domen ändrade beslutet."""
    lista = [_kort(conn, r) for r in conn.execute("SELECT * FROM overklagande WHERE begaran_id = ? ORDER BY id DESC", (begaran_id,))]
    beslut, orsak = kan_registrera(conn, begaran_id)
    dom = next((o for o in lista if o["nasta_steg"]), None)
    return {"lista": lista, "kan_registrera": beslut is not None and user["roll"] == "ADMIN", "orsak": orsak,
            "finns_beslut": beslut_att_overklaga(conn, begaran_id) is not None,
            "dom_notis": dom if dom and not dom["dom_atgardad_at"] else None,
            "kan_atgarda": user["roll"] == "ADMIN" or bool(user.get("kan_besluta"))}


def beslut_rader(conn, beslut_ids):
    """För listan Senaste beslut: för varje beslut om det går att registrera ett överklagande och hur det står till."""
    ut = {}
    for bid in beslut_ids:
        b = conn.execute("SELECT b.id, bg.id AS begaran_id FROM beslut b JOIN begaran bg ON bg.arende_id = b.arende_id "
                         "WHERE b.id = ?", (bid,)).fetchone()
        if not b:
            continue
        senaste = beslut_att_overklaga(conn, b["begaran_id"])
        if not senaste or senaste["id"] != bid:
            continue
        ov = conn.execute("SELECT * FROM overklagande WHERE beslut_id = ? ORDER BY id DESC LIMIT 1", (bid,)).fetchone()
        ut[bid] = {"begaran_id": b["begaran_id"], "kan": kan_registrera(conn, b["begaran_id"])[0] is not None,
                   "overklagande": _kort(conn, ov) if ov else None}
    return ut


def arende_vy(conn, user, arende_id):
    """Allt som överklagandets ärende visar: status, rättidsprövning, nästa steg och handlingarna. None om ärendet
    inte är ett överklagande."""
    r = conn.execute("SELECT * FROM overklagande WHERE arende_id = ? ORDER BY id DESC LIMIT 1", (arende_id,)).fetchone()
    if not r:
        return None
    d = _kort(conn, r)
    beslut = conn.execute("SELECT * FROM beslut WHERE id = ?", (d["beslut_id"],)).fetchone()
    bg = conn.execute("SELECT b.id, b.arende_id, a.arende_nr FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE b.id = ?",
                      (d["begaran_id"],)).fetchone()
    d["begaran"] = dict(bg)
    d["beslut"] = {"id": beslut["id"], "typ_text": BESLUT_TYPNAMN.get(beslut["typ"], beslut["typ"]),
                   "datum": beslut["beslutat_at"][:10], "av": _namn(conn, beslut["beslutsfattare"])}
    for falt in ("handling_id", "yttrande_handling_id", "paket_handling_id", "avvisning_handling_id", "dom_handling_id"):
        d[falt.replace("handling_id", "fil_id")] = _fil_id(conn, d[falt])
    # Yttrandet: utkastet fylls i med ett förslag första gången.
    d["yttrande"] = {"beslutet": d["yttrande_beslutet"] if d["yttrande_beslutet"] is not None else yttrande_forslag(conn, d),
                     "asikt": d["yttrande_asikt"] if d["yttrande_asikt"] is not None
                     else "Skolan anser att beslutet ska stå fast och att överklagandet ska avslås.",
                     "skal": d["yttrande_skal"] or "", "klart": yttrande_klart(d)}
    d["kammarratt_forslag"] = d["kammarratt"] or _inst(conn, "kammarratt", STANDARD_KAMMARRATT)
    med, ej = urval_handlingar(conn, d)
    d["med"], d["ej_med"] = med, ej
    d["kan_andra"] = user["roll"] in ("ADMIN", "BESLUTSFATTARE") and d["status"] == "OVERKLAGAD"
    d["kan_besluta"] = bool(user.get("kan_besluta"))
    d["kan_dom"] = d["status"] == "OVERLAMNAD" and (user["roll"] == "ADMIN" or bool(user.get("kan_besluta")))
    from .delegation import personer_med_ratt
    d["personer_med_ratt"] = [p["namn"] for p in personer_med_ratt(conn)]
    return d


def att_gora_punkter(conn, user):
    """Rader till listan Att göra på Idag: överklaganden som väntar på skolan (rättidsprövning, yttrande, paket) och en dom
    som har ändrat beslutet. Samma form som guide.att_gora använder: (fas, text, url, tid, prio, id)."""
    roll = user["roll"]
    ut = []
    if roll not in ("ADMIN", "BESLUTSFATTARE"):
        return ut
    beslutar = bool(user.get("kan_besluta"))
    for r in conn.execute("SELECT * FROM overklagande WHERE status IN ('OVERKLAGAD', 'AVGJORD') ORDER BY id"):
        o = _kort(conn, r)
        url = f"/arenden/{o['arende_id']}#overklagande"
        vad = f"Överklagande {o['arende_nr']}"
        if o["status"] == "AVGJORD":
            if o["nasta_steg"] and not o["dom_atgardad_at"] and roll == "ADMIN":
                ut.append(("skicka", f"{vad}: {o['nasta_steg'][:-1]}", f"/begaran/{o['begaran_id']}#overklagande", "", 0,
                           f"o{o['id']}-dom"))
            continue
        if o["rp"]["skickas_vidare"]:
            if beslutar:
                steg = ("yttrandet är skrivet. Skapa paketet och skicka det skyndsamt till kammarrätten" if yttrande_klart(o)
                        else "kom in i tid. Skriv skolans yttrande och skicka paketet skyndsamt till kammarrätten")
                ut.append(("prova", f"{vad}: {steg}", url, "", 0, f"o{o['id']}-yttrande"))
            elif roll == "ADMIN":
                ut.append(("prova", f"{vad}: väntar på yttrande från någon som får besluta", url, "", 3, f"o{o['id']}-vantar"))
        elif beslutar:
            ut.append(("prova", f"{vad}: kom in för sent. Avvisa det", url, "", 0, f"o{o['id']}-avvisa"))
        elif roll == "ADMIN":
            ut.append(("prova", f"{vad}: kom in för sent och väntar på beslut om avvisning av någon som får besluta", url, "", 3,
                       f"o{o['id']}-vantar"))
    return ut
