"""Styrdokument: planer, rutiner och beslut som huvudmannen fastställer (användaren 2026-10-17).

Samma flöde som delegationsbeslutet: registratorn gör ett utkast ur mallen och laddar ner det som PDF med en
kontrollkod. Styrelsen skriver under, på papper eller digitalt (till exempel med BankID). Registratorn laddar upp det
underskrivna dokumentet. Det registreras i diariet, och först då gäller det. Ett nytt dokument ersätter det gamla.
Översikten visar vad som gäller, vad som väntar på underskrift och vad som saknas.
"""
import hashlib
import json
import os
import re
from datetime import datetime, timedelta

from .db import logg
from .service import stockholm_now, berakna_bevaras_till, fts_uppdatera, pdf_fran_markdown

CONTENT = os.path.join(os.path.dirname(__file__), "content")
FILTYPER = {"application/pdf", "image/jpeg", "image/png"}
OVERSYN_DAGAR = 365  # styrdokumenten ses över varje år

# (nyckel, titel, mall i content/, krävs från, beslutas av, lagstöd). Ordningen är den i översikten.
# Delegationsbeslutet och informationshanteringsplanen har egna sidor: mall None.
DOKUMENT = [
    ("delegation", "Delegationsbeslut: vem får besluta om maskning och avslag", None, 2027, "Styrelsen",
     "6 kap. 3 § OSL, 2 kap. 3 a § OSL"),
    ("ihp", "Informationshanteringsplan", None, 2027, "Styrelsen",
     "29 kap. 16 e–16 f §§ skollagen, från 2029 arkivlagen 6 §"),
    ("beskrivning_16e", "Beskrivning av verksamheten och de allmänna handlingarna", "externa/beskrivning_16e_utkast", 2027,
     "Styrelsen", "29 kap. 16 e § skollagen, från 2029 4 kap. 2 § OSL"),
    ("rutin_begaran", "Rutin: begäran om allmän handling", "dokument/rutin_begaran", 2027, "Styrelsen",
     "29 kap. 16 a–16 c §§ skollagen, 6 kap. OSL"),
    ("beslut_avgifter", "Beslut om avgifter för kopior", "dokument/beslut_avgifter", 2027, "Styrelsen",
     "29 kap. 16 b § skollagen, 6 kap. 1 b § OSL"),
    ("beslut_gallring", "Beslut om gallring", "dokument/beslut_gallring", 2027, "Styrelsen",
     "29 kap. 16 f § skollagen, från 2029 arkivlagen 10 §"),
    ("delegationsordning", "Delegationsordning för allmänna handlingar", "dokument/delegationsordning", 2027, "Styrelsen",
     "6 kap. 3 § OSL"),
    ("policy_dataskydd", "Policy för dataskydd och informationssäkerhet", "dokument/policy_dataskydd", 2027, "Styrelsen",
     "GDPR art. 5, 24 och 32"),
    ("registerforteckning", "Registerförteckning", "dokument/registerforteckning", 2027, "Styrelsen", "GDPR art. 30"),
    ("rutin_registrerades_rattigheter", "Rutin för de registrerades rättigheter",
     "dokument/rutin_registrerades_rattigheter", 2027, "Styrelsen", "GDPR art. 12 och 15–21"),
    ("rutin_krankning_diarium", "Rutin: anmälan om kränkande behandling till diariet", "dokument/rutin_krankning_diarium",
     2027, "Styrelsen", "6 kap. 10 och 10 a §§ skollagen"),
    # Planen mot kränkande behandling (användaren 2026-11-01: "ska finnas tillgänglig vid anmälan och även för eht och
    # den behöver även ses över varje år"). Den gällande planen är öppen på /plan-mot-krankande-behandling.
    ("plan_krankande", "Plan mot kränkande behandling", "dokument/plan_krankande", 2026,
     "Rektorn, på uppdrag av huvudmannen", "6 kap. 8 § skollagen"),
    ("incidentrutin", "Rutin: personuppgiftsincident", "dokument/incidentrutin", 2027, "Styrelsen", "GDPR art. 33–34"),
    ("konsekvensbedomning", "Konsekvensbedömning för diariet och AI-stödet", "dokument/konsekvensbedomning", 2027,
     "Styrelsen", "GDPR art. 35"),
    ("personuppgiftsbitradesavtal", "Personuppgiftsbiträdesavtal", "dokument/personuppgiftsbitradesavtal", 2027,
     "Styrelsen och leverantören", "GDPR art. 28"),
    ("arkivbeskrivning", "Arkivbeskrivning", "dokument/arkivbeskrivning", 2029, "Styrelsen", "arkivlagen 6 §"),
    ("arkivforteckning", "Systematisk arkivförteckning", "dokument/arkivforteckning", 2029, "Styrelsen", "arkivlagen 6 §"),
]
NAMN = {d[0]: d[1] for d in DOKUMENT}
MALL = {d[0]: d[2] for d in DOKUMENT}
BESLUTAS_AV = {d[0]: d[4] for d in DOKUMENT}


def _nu():
    return stockholm_now()


def forbered(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS styrdokument (
        id INTEGER PRIMARY KEY, nyckel TEXT NOT NULL, status TEXT NOT NULL, text_md TEXT NOT NULL, ref_id INTEGER,
        skapad_at TEXT, skapad_av TEXT, utkast_sha TEXT, handling_id INTEGER, signering TEXT,
        registrerad_at TEXT, registrerad_av TEXT)""")


def _rad(r):
    return dict(r) if r else None


def gallande(conn, nyckel):
    forbered(conn)
    return _rad(conn.execute("SELECT * FROM styrdokument WHERE nyckel = ? AND status = 'GALLER' ORDER BY id DESC LIMIT 1",
                             (nyckel,)).fetchone())


def utkast(conn, nyckel):
    forbered(conn)
    return _rad(conn.execute("SELECT * FROM styrdokument WHERE nyckel = ? AND status = 'UTKAST' ORDER BY id DESC LIMIT 1",
                             (nyckel,)).fetchone())


def _forteckning(conn):
    """Arkivförteckningen ur diariet: en serie per process, med antal handlingar, åren och bevarandetiden."""
    rader = ["| Serie | Process | Handlingar | År | Bevaras |", "|---|---|---|---|---|"]
    for p in conn.execute("SELECT kod, namn, bevarandetid_ar FROM process ORDER BY kod").fetchall():
        n, fran, till = conn.execute(
            "SELECT COUNT(*), MIN(substr(COALESCE(inkom_at, upprattad_at), 1, 4)), MAX(substr(COALESCE(inkom_at, upprattad_at), 1, 4)) "
            "FROM handling WHERE process_kod = ? AND gallrad_at IS NULL", (p["kod"],)).fetchone()
        ar = f"{fran}–{till}" if fran and till and fran != till else (fran or "–")
        tid = f"{p['bevarandetid_ar']} år" if p["bevarandetid_ar"] is not None else "bevaras"
        rader.append(f"| {p['kod']} | {p['namn']} | {n} | {ar} | {tid} |")
    return "\n".join(rader)


def varden(conn):
    """Uppgifter som mallarna kan använda, från Inställningar."""
    s = {r[0]: r[1] for r in conn.execute("SELECT nyckel, varde FROM installning")}
    from .ui import UPPGIFTER, avgift_text
    v = {plats: s.get(nyckel) or "" for nyckel, plats, _ in UPPGIFTER}
    v.setdefault("huvudman", s.get("huvudman_namn") or "")
    v["organisationsnummer"] = s.get("huvudman_orgnr") or ""
    v["kommun"] = s.get("huvudman_kommuner") or ""
    v["skolenheter"] = s.get("huvudman_enheter") or ""
    v["dataskyddsombud"] = ", ".join(x for x in (s.get("huvudman_dso"), s.get("huvudman_dso_epost")) if x)
    v["kontaktperson"] = s.get("kontaktperson") or ""
    v["avgift_text"] = avgift_text(s)
    v["system"] = v.get("system") or "Diariet (Autodiarium), e-post"
    v["forteckning"] = _forteckning(conn)
    return {k: x for k, x in v.items() if x}


def mall_text(conn, nyckel):
    """Mallens text utan sidhuvud, med de uppgifter som finns ifyllda."""
    with open(os.path.join(CONTENT, MALL[nyckel] + ".md"), encoding="utf-8") as fh:
        text = fh.read()
    if text.startswith("id:") or text.startswith("---"):
        text = text.split("\n---\n", 1)[-1]
    # Underskrift och version lägger diariet till på PDF:en.
    text = re.sub(r"(?ms)^## (Underskrift|Underskrifter|Version|Beslut om fastställande)\b.*?(?=^## |\Z)", "", text)
    text = re.sub(r"(?m)^> Mall.*\n?", "", text)
    v = varden(conn)
    return re.sub(r"\{\{\s*(\w+)\s*\}\}", lambda m: v.get(m.group(1), m.group(0)), text).strip() + "\n"


def luckor(text):
    """Uppgifter som inte är ifyllda: {{namn}} som står kvar."""
    return sorted(set(re.findall(r"\{\{\s*(\w+)\s*\}\}", text)))


def vantar(conn, nyckel):
    """Utkastet som väntar på underskrift, med kontrollkod och titel för sidan, eller None."""
    u = utkast(conn, nyckel)
    if u:
        u.update(kod=kontrollkod(u), titel=NAMN[nyckel], beslutas_av=BESLUTAS_AV[nyckel])
    return u


def kontrollkod(d):
    return f"S{d['id']}-" + hashlib.sha256(f"{d['id']}|{d['skapad_at']}|{d['text_md']}".encode()).hexdigest()[:6].upper()


def skapa_utkast(conn, nyckel, text, user, ref_id=None):
    """Ett nytt utkast för underskrift. Ersätter ett tidigare utkast av samma dokument. Returnerar id."""
    if nyckel not in NAMN:
        raise LookupError("Dokumentet finns inte.")
    text = (text or "").strip()
    if not text:
        raise ValueError("Dokumentet är tomt.")
    if luckor(text):
        raise ValueError("Fyll i det som saknas först: " + ", ".join(x.replace("_", " ") for x in luckor(text)) + ".")
    forbered(conn)
    nu = _nu().isoformat()
    with conn:
        conn.execute("UPDATE styrdokument SET status = 'BORTTAGET' WHERE nyckel = ? AND status = 'UTKAST'", (nyckel,))
        sid = conn.execute("INSERT INTO styrdokument (nyckel, status, text_md, ref_id, skapad_at, skapad_av) "
                           "VALUES (?, 'UTKAST', ?, ?, ?, ?)", (nyckel, text, ref_id, nu, str(user["id"]))).lastrowid
        logg(conn, "ANVANDARE", "CREATE", "styrdokument", sid, aktor_id=str(user["id"]),
             efter=json.dumps({"dokument": NAMN[nyckel], "status": "UTKAST"}, ensure_ascii=False))
    return sid


def _underskrift(nyckel):
    av = BESLUTAS_AV[nyckel]
    rader = ["## Beslut", "", f"{av} fastställer dokumentet. Det gäller från den dag det registreras i diariet och ersätter "
             "tidigare versioner.", "", "## Underskrift", "",
             "Ort och datum: ______________________________", "", "______________________________", "Ordförande", "",
             "______________________________", "Ledamot", ""]
    if "leverantören" in av:
        rader += ["______________________________", "För leverantören", ""]
    rader += ["## Så registreras dokumentet",
              "Skriv under på papper och skanna, eller skriv under digitalt, till exempel med BankID. Ladda upp "
              "dokumentet i Diariet under Inställningar, Styrdokument. Först då gäller det.", ""]
    return "\n".join(rader)


def pdf(conn, sid):
    """PDF för underskrift. Kom ihåg kontrollsumman: utkastet utan underskrift kan inte registreras."""
    d = _rad(conn.execute("SELECT * FROM styrdokument WHERE id = ? AND status = 'UTKAST'", (sid,)).fetchone())
    if not d:
        raise LookupError("Utkastet finns inte.")
    kod = kontrollkod(d)
    text = d["text_md"].rstrip() + f"\n\nKontrollkod: {kod}\n\n" + _underskrift(d["nyckel"])
    data = pdf_fran_markdown(text, sidfot=f"{NAMN[d['nyckel']]} · Kontrollkod {kod}")
    with conn:
        conn.execute("UPDATE styrdokument SET utkast_sha = ? WHERE id = ?", (hashlib.sha256(data).hexdigest(), sid))
    return data


def digitalt_signerad(data):
    """En PDF med en digital underskrift har en signatur med /ByteRange (PAdES, till exempel BankID-tjänster)."""
    return data[:5] == b"%PDF-" and b"/ByteRange" in data and b"/Sig" in data


def _pdf_text(data):
    import pymupdf
    try:
        with pymupdf.open(stream=data, filetype="pdf") as d:
            return "".join(p.get_text() for p in d)
    except Exception:
        return ""


def registrera(conn, store, sid, data, filnamn, mime, user, bekraftar):
    """Registrera det underskrivna dokumentet i diariet. Då gäller det. Returnerar handlingens id."""
    from .intake import ingest
    d = _rad(conn.execute("SELECT * FROM styrdokument WHERE id = ? AND status = 'UTKAST'", (sid,)).fetchone())
    if not d:
        raise LookupError("Utkastet finns inte.")
    if not data:
        raise ValueError("Välj filen med det underskrivna dokumentet.")
    if mime not in FILTYPER:
        raise ValueError("Filen ska vara en PDF eller en bild (JPG eller PNG).")
    if d.get("utkast_sha") and hashlib.sha256(data).hexdigest() == d["utkast_sha"]:
        raise ValueError("Det här är utkastet utan underskrifter. Låt styrelsen skriva under det först.")
    digital = mime == "application/pdf" and digitalt_signerad(data)
    if digital:
        if kontrollkod(d) not in " ".join(_pdf_text(data).split()):
            raise ValueError(f"Den signerade PDF:en har inte kontrollkoden {kontrollkod(d)}. Ladda upp det dokument som "
                             "styrelsen har signerat.")
    elif not bekraftar:
        raise ValueError("Bekräfta att dokumentet är underskrivet.")
    nyckel = d["nyckel"]
    nu = _nu()
    beskr = f"{NAMN[nyckel]} – fastställd {nu.date().isoformat()}"
    hid = ingest(conn, store, data, filnamn or f"{nyckel}.pdf", mime, aktor=("ANVANDARE", str(user["id"])))
    # Typen i planen: styrdokument, planen och arkivhandlingarna bevaras för alltid.
    typ = ("Arkivbeskrivningar, arkivförteckningar och informationshanteringsplan"
           if nyckel in ("ihp", "arkivbeskrivning", "arkivforteckning") else
           "Avtal och överenskommelser" if nyckel == "personuppgiftsbitradesavtal" else
           "Styrdokument, policyer, reglementen och arbetsordningar")
    tidigare = gallande(conn, nyckel)
    with conn:
        conn.execute("""UPDATE handling SET riktning = 'UPPRATTAD', allman_status = 'ALLMAN', kanal = 'EGEN',
            inkom_at = NULL, upprattad_at = ?, avsandare = 'Styrelsen', beskrivning = ?, process_kod = '9.9',
            handlingstyp = ?, bevaras_till = ?, granskad_av = ?, granskad_at = ? WHERE id = ?""",
            (nu.isoformat(), beskr, typ, berakna_bevaras_till(conn, "9.9", nu.isoformat(), typ), user["namn"], nu.isoformat(), hid))
        fts_uppdatera(conn, hid, beskr)
        if tidigare:
            conn.execute("UPDATE styrdokument SET status = 'ERSATT' WHERE id = ?", (tidigare["id"],))
        conn.execute("UPDATE styrdokument SET status = 'GALLER', handling_id = ?, signering = ?, registrerad_at = ?, "
                     "registrerad_av = ? WHERE id = ?", (hid, "DIGITAL" if digital else "PAPPER", nu.isoformat(),
                                                         str(user["id"]), sid))
        logg(conn, "ANVANDARE", "UPDATE", "styrdokument", sid, aktor_id=str(user["id"]),
             efter=json.dumps({"dokument": NAMN[nyckel], "status": "GALLER", "handling_id": hid,
                               "underskrift": "digital" if digital else "papper",
                               "ersatter": tidigare["id"] if tidigare else None}, ensure_ascii=False))
    if nyckel == "ihp":
        from . import ihp
        ihp.aktivera(conn, d["ref_id"], user, hid)
    return hid


def ta_bort(conn, sid, user):
    d = _rad(conn.execute("SELECT * FROM styrdokument WHERE id = ? AND status = 'UTKAST'", (sid,)).fetchone())
    if not d:
        raise LookupError("Utkastet finns inte.")
    with conn:
        conn.execute("UPDATE styrdokument SET status = 'BORTTAGET' WHERE id = ?", (sid,))
        logg(conn, "ANVANDARE", "UPDATE", "styrdokument", sid, aktor_id=str(user["id"]),
             fore=json.dumps({"status": "UTKAST"}), efter=json.dumps({"status": "BORTTAGET"}))


def lage(conn, nyckel):
    """Läget för ett dokument: kod GALLER, UNDERSKRIFT (väntar på underskrift), SASES_OVER (gäller, men ska ses över)
    eller SAKNAS."""
    from . import delegation
    if nyckel == "delegation":
        g = delegation.galler(conn)
        u = delegation.utkast(conn)
        if u:
            return {"kod": "UNDERSKRIFT", "text": "Väntar på underskrift", "datum": u.get("skapad_at"), "lank": "/installningar#beslutsratt"}
        if g:
            return {"kod": "GALLER", "text": "Gäller", "datum": g.get("registrerad_at"), "handling_id": g.get("handling_id"),
                    "lank": "/installningar#beslutsratt"}
        return {"kod": "SAKNAS", "text": "Saknas", "lank": "/installningar#beslutsratt"}
    lank = "/installningar/ihp" if nyckel == "ihp" else f"/installningar/styrdokument/{nyckel}"
    u, g = utkast(conn, nyckel), gallande(conn, nyckel)
    if u:
        return {"kod": "UNDERSKRIFT", "text": "Väntar på underskrift", "datum": u["skapad_at"], "id": u["id"], "lank": lank}
    if g:
        try:
            gammal = _nu() - datetime.fromisoformat(g["registrerad_at"]) > timedelta(days=OVERSYN_DAGAR)
        except (TypeError, ValueError):
            gammal = False
        return {"kod": "SASES_OVER" if gammal else "GALLER", "text": "Dags att se över" if gammal else "Gäller",
                "datum": g["registrerad_at"], "handling_id": g["handling_id"], "signering": g["signering"], "lank": lank}
    return {"kod": "SAKNAS", "text": "Saknas", "lank": lank}


def oversikt(conn):
    """Alla styrdokument med läget. Att göra först: det som saknas eller väntar på underskrift."""
    ut = []
    for nyckel, titel, _, kravs, av, lag in DOKUMENT:
        ut.append({"nyckel": nyckel, "titel": titel, "kravs": kravs, "beslutas_av": av, "lagstod": lag, **lage(conn, nyckel)})
    return ut



def plan_lage(conn):
    """Planen mot kränkande behandling för /anmal och elevhälsan: läget (lage), när den ska ses över senast
    (oversyn, ÅÅÅÅ-MM-DD) och om det är mindre än 30 dagar kvar (snart)."""
    d = lage(conn, "plan_krankande")
    try:
        nar = (datetime.fromisoformat(d["datum"]) + timedelta(days=OVERSYN_DAGAR)).date() if d["kod"] in ("GALLER", "SASES_OVER") else None
    except (KeyError, TypeError, ValueError):
        nar = None
    d["oversyn"] = nar.isoformat() if nar else None
    d["snart"] = bool(nar) and (nar - _nu().date()).days <= 30
    return d
