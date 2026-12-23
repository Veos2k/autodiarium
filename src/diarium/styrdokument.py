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
from .service import stockholm_now, berakna_bevaras_till, fts_uppdatera, pdf_fran_markdown, sekretessmarkerad

CONTENT = os.path.join(os.path.dirname(__file__), "content")
# Det underskrivna dokumentet: en PDF, en skanning, eller ett färdigt dokument från Word eller LibreOffice (användaren
# 2026-11-03: "uppladdade signerade dokument i andra filtyper").
FILTYPER = {"application/pdf", "image/jpeg", "image/png",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "application/vnd.oasis.opendocument.text"}
FILTYPER_TEXT = "en PDF, ett Word-dokument (DOCX eller ODT) eller en bild (JPG eller PNG)"
ACCEPT = ".pdf,.docx,.odt,.jpg,.jpeg,.png"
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
    ("policy_offentlighet", "Policy för allmänna handlingar, offentlighet och meddelarskydd", "dokument/policy_offentlighet",
     2027, "Styrelsen", "2 kap. TF, 2 kap. 3 a § och 13 kap. 2 § OSL"),
    ("riktlinje_personal", "Riktlinje för personalen om allmänna handlingar", "dokument/riktlinje_personal",
     2027, "Styrelsen", "29 kap. 16 e § skollagen, 2 kap. TF"),
    ("beslut_avgifter", "Beslut om avgifter för kopior", "dokument/beslut_avgifter", 2027, "Styrelsen",
     "29 kap. 16 b § skollagen, 6 kap. 1 b § OSL"),
    ("beslut_gallring", "Beslut om gallring", "dokument/beslut_gallring", 2027, "Styrelsen",
     "29 kap. 16 f § skollagen, från 2029 arkivlagen 10 §"),
    ("delegationsordning", "Delegationsordning för allmänna handlingar", "dokument/delegationsordning", 2027, "Styrelsen",
     "6 kap. 3 § OSL"),
    ("policy_dataskydd", "Policy för dataskydd och informationssäkerhet", "dokument/policy_dataskydd", 2027, "Styrelsen",
     "GDPR art. 5, 24 och 32"),
    # Bara när styrelsen har bedömt att skolan inte behöver ett dataskyddsombud. Gäller beslutet säger dokumenten och
    # svaren det (inget_dataskyddsombud, beslut av användaren 2026-12-09).
    ("beslut_dataskyddsombud", "Beslut om dataskyddsombud", "dokument/beslut_dataskyddsombud", 2027, "Styrelsen",
     "GDPR art. 37"),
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
    ("konsekvensbedomning", "Konsekvensbedömning (DPIA) för diariet och AI-stödet", "dokument/konsekvensbedomning", 2027,
     "Styrelsen", "GDPR art. 35"),
    # Vilka av skolans behandlingar som kräver en konsekvensbedömning (dpia.py). De som gör det följer direkt efter.
    ("behov_konsekvensbedomning", "Bedömning av vilka behandlingar som kräver en konsekvensbedömning (DPIA)",
     "dokument/behov_konsekvensbedomning", 2027, "Styrelsen", "GDPR art. 35.1, 35.3 och 35.4"),
    ("personuppgiftsbitradesavtal", "Personuppgiftsbiträdesavtal", "dokument/personuppgiftsbitradesavtal", 2027,
     "Styrelsen och leverantören", "GDPR art. 28"),
    ("arkivbeskrivning", "Arkivbeskrivning", "dokument/arkivbeskrivning", 2029, "Styrelsen", "arkivlagen 6 §"),
    ("arkivforteckning", "Systematisk arkivförteckning", "dokument/arkivforteckning", 2029, "Styrelsen", "arkivlagen 6 §"),
]
NAMN = {d[0]: d[1] for d in DOKUMENT}
# Dokument som rektorn fastställer. Rektorn skriver och registrerar dem själv, som registratorn (S1,
# docs/plan/2026-11-13_sex_beslut.md). Andra styrdokument sköter bara registratorn.
REKTORNS = {"plan_krankande"}
# Villkorliga styrdokument (Decision #3 / P4-SLIM-03): krävs bara vid behov (kortare gallring än 7 år resp. externt biträde).
# Konsekvensbedömning (GDPR art. 35) och registerförteckning (GDPR art. 30) förblir obligatoriska.
VID_BEHOV = {"beslut_gallring", "personuppgiftsbitradesavtal", "beslut_dataskyddsombud"}
ARKIV_2029_START = "2028-07-01"


# Styrelsen (HUVUDMAN), registratorn och systemadministratören (rollen ADMIN) arbetar med alla styrdokument (B1 och B4,
# beslut av användaren 2026-12-14, docs/plan/2026-12-14_styrelsens_rum.md).
ARBETAR = ("ADMIN", "HUVUDMAN")


def far_arbeta(user, nyckel):
    """Får personen skriva, ladda ner och registrera dokumentet?"""
    roll = (user or {}).get("roll")
    return roll in ARBETAR or (roll == "BESLUTSFATTARE" and nyckel in REKTORNS)


def nyckel_for(conn, sid):
    """Vilket dokument ett utkast hör till, eller None."""
    forbered(conn)
    r = conn.execute("SELECT nyckel FROM styrdokument WHERE id = ?", (sid,)).fetchone()
    return r[0] if r else None
MALL = {d[0]: d[2] for d in DOKUMENT}
BESLUTAS_AV = {d[0]: d[4] for d in DOKUMENT}


def _behandling(conn, nyckel):
    """Behandlingen bakom konsekvensbedömningen dpia_<id> (dpia.py), eller None."""
    from . import dpia
    m = re.fullmatch(r"dpia_(\d+)", nyckel or "")
    b = dpia.hamta(conn, int(m[1])) if m else None
    return b if b and b["dpia"] else None


def titel(conn, nyckel):
    """Dokumentets titel, eller None om dokumentet inte finns."""
    from . import dpia
    b = None if nyckel in NAMN else _behandling(conn, nyckel)
    return dpia.titel(b) if b else NAMN.get(nyckel)


def dokument(conn):
    """DOKUMENT, med konsekvensbedömningarna för skolans egna behandlingar efter bedömningen av dem."""
    from . import dpia
    i = next(n for n, d in enumerate(DOKUMENT) if d[0] == "behov_konsekvensbedomning") + 1
    return DOKUMENT[:i] + dpia.dokument(conn) + DOKUMENT[i:]


def _nu():
    return stockholm_now()


def forbered(conn):
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'styrdokument'").fetchone():
        return
    conn.execute("""CREATE TABLE IF NOT EXISTS styrdokument (
        id INTEGER PRIMARY KEY, nyckel TEXT NOT NULL, status TEXT NOT NULL, text_md TEXT NOT NULL, ref_id INTEGER,
        skapad_at TEXT, skapad_av TEXT, utkast_sha TEXT, handling_id INTEGER, signering TEXT,
        registrerad_at TEXT, registrerad_av TEXT, val TEXT, version_nr INTEGER, server_signatur TEXT,
        beslut_handling_id INTEGER, beslut_arende_id INTEGER, beslut_paragraf TEXT)""")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_styrdokument_nyckel ON styrdokument(nyckel, status, id)")


def _rad(r):
    return dict(r) if r else None


def inget_dataskyddsombud(conn):
    """Sant när styrelsens underskrivna beslut säger att skolan inte behöver ett dataskyddsombud. Det finns ingen
    inställning för det: beslutet styr (beslut av användaren 2026-12-09). Ett nytt beslut med valet DSO (skolan har ett
    dataskyddsombud) stänger av läget (användaren 2026-12-10). Ett beslut från före valet (val NULL) kunde bara
    betyda INGET_DSO."""
    g = gallande(conn, "beslut_dataskyddsombud")
    return g is not None and (g.get("val") or "INGET_DSO") == "INGET_DSO"


def installningar_dso(conn):
    """Inställningarna, med inget_dso: om beslutet att skolan inte behöver ett dataskyddsombud gäller. Det är vad
    ui.dso_kontakt och mallarna läser."""
    s = {r[0]: r[1] for r in conn.execute("SELECT nyckel, varde FROM installning")}
    s["inget_dso"] = inget_dataskyddsombud(conn)
    return s


def gallande(conn, nyckel):
    forbered(conn)
    # Ett makulerat eller gallrat dokument gäller inte (säkerhetsgranskningen pass 03).
    return _rad(conn.execute("SELECT s.* FROM styrdokument s LEFT JOIN handling h ON h.id = s.handling_id "
                             "WHERE s.nyckel = ? AND s.status = 'GALLER' AND h.makulerad_at IS NULL AND h.gallrad_at IS NULL "
                             "ORDER BY s.id DESC LIMIT 1", (nyckel,)).fetchone())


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
            "FROM handling WHERE process_kod = ? AND gallrad_at IS NULL AND makulerad_at IS NULL "
            "AND COALESCE(allman_status, 'ALLMAN') NOT IN ('EJ_ALLMAN', 'FORE_2027')",
            (p["kod"],),
        ).fetchone()
        ar = f"{fran}–{till}" if fran and till and fran != till else (fran or "–")
        tid = f"{p['bevarandetid_ar']} år" if p["bevarandetid_ar"] is not None else "bevaras"
        rader.append(f"| {p['kod']} | {p['namn']} | {n} | {ar} | {tid} |")
    return "\n".join(rader)


def _handlingsbestand(conn):
    """Typerna av allmänna handlingar per process och var de finns, ur informationshanteringsplanen (L10,
    docs/plan/2026-11-19_lamna_in.md). Det svarar på "hålla ordnade" i 29 kap. 16 e § skollagen."""
    from . import ihp
    rader = ["| Process | Typer av handlingar | Var de finns |", "|---|---|---|"]
    for p in conn.execute("SELECT kod, namn FROM process ORDER BY kod").fetchall():
        typer = ihp.typer(conn, p["kod"])
        namn = [t.get("namn") for t in typer if t.get("namn")]
        var = sorted({t.get("forvaring") for t in typer if t.get("forvaring")})
        text = ", ".join(namn[:6]) + (" med flera" if len(namn) > 6 else "") if namn else "–"
        rader.append(f"| {p['kod']} {p['namn']} | {text} | {', '.join(var) or 'Diariet'} |")
    return "\n".join(rader)


def varden(conn):
    """Uppgifter som mallarna kan använda, från Inställningar."""
    s = installningar_dso(conn)
    from .ui import UPPGIFTER, avgift_text
    v = {plats: s.get(nyckel) or "" for nyckel, plats, _ in UPPGIFTER}
    v.setdefault("huvudman", s.get("huvudman_namn") or "")
    v["organisationsnummer"] = s.get("huvudman_orgnr") or ""
    v["kommun"] = s.get("huvudman_kommuner") or ""
    v["skolenheter"] = s.get("huvudman_enheter") or ""
    if s["inget_dso"]:
        v["dataskyddsombud"] = "Inget. Styrelsen har bedömt att skolan inte behöver ett dataskyddsombud (artikel 37)."
        v["dso_yttrande"] = "Skolan har inget dataskyddsombud."
    else:
        v["dataskyddsombud"] = ", ".join(x for x in (s.get("huvudman_dso"), s.get("huvudman_dso_epost")) if x)
    # Beslutet om dataskyddsombud med valet DSO namnger ombudet även när ett beslut utan ombud gäller i dag.
    v["utsett_dataskyddsombud"] = ", ".join(x for x in (s.get("huvudman_dso"), s.get("huvudman_dso_epost")) if x)
    v["kontaktperson"] = s.get("kontaktperson") or ""
    v["avgift_text"] = avgift_text(s)
    v["system"] = v.get("system") or "Diariet (Autodiarium), e-post"
    v["forteckning"] = _forteckning(conn)
    v["handlingsbestand"] = _handlingsbestand(conn)
    from . import dpia
    v["behandlingar"] = dpia.bedomning_md(conn)
    from .eht import _lank
    v["lamna_in"] = _lank("/lamna-in")
    return {k: x for k, x in v.items() if x}


_VAL = re.compile(r"(?ms)^<!-- val (\w+): (.+?) -->\n(.*?)(?=^<!-- val |^<!-- /val -->)")


def valen(nyckel):
    """Valen i ett dokument där styrelsen väljer mellan två eller fler beslut, {kod: etikett}. Mallen markerar varje
    val med <!-- val KOD: etikett --> ... <!-- /val -->. Tomt för de andra dokumenten."""
    mall = MALL.get(nyckel)
    if not mall:
        return {}
    with open(os.path.join(CONTENT, mall + ".md"), encoding="utf-8") as fh:
        return {m[1]: m[2] for m in _VAL.finditer(fh.read())}


def _valt(text, val):
    """Mallens text med bara det valda beslutet."""
    delar = {m[1]: m[3] for m in _VAL.finditer(text)}
    if not delar:
        return text
    return re.sub(r"(?ms)^<!-- val \w+: .+? -->\n.*?^<!-- /val -->\n?", lambda _: delar.get(val, ""), text, count=1)


def las_mall(mall):
    """Mallen i content/ utan sidhuvud, underskrift och version (dem lägger diariet till på PDF:en)."""
    with open(os.path.join(CONTENT, mall + ".md"), encoding="utf-8") as fh:
        text = fh.read()
    if text.startswith("id:") or text.startswith("---"):
        text = text.split("\n---\n", 1)[-1]
    text = re.sub(r"(?ms)^## (Underskrift|Underskrifter|Version|Beslut om fastställande)\b.*?(?=^## |\Z)", "", text)
    return re.sub(r"(?m)^> Mall.*\n?", "", text)


def mall_text(conn, nyckel, val=None):
    """Mallens text, med de uppgifter som finns ifyllda. För en egen behandling: AI-stödets utkast om det finns. val:
    det beslut som styrelsen väljer, när mallen har flera (valen)."""
    from . import dpia
    b = _behandling(conn, nyckel)
    text = (b and b["ai_text"]) or _valt(las_mall(dpia.MALL if b else MALL[nyckel]), val)
    v = {**varden(conn), **(dpia.varden(b) if b else {})}
    return re.sub(r"\{\{\s*(\w+)\s*\}\}", lambda m: v.get(m.group(1), m.group(0)), text).strip() + "\n"


def luckor(text):
    """Uppgifter som inte är ifyllda: {{namn}} som står kvar."""
    return sorted(set(re.findall(r"\{\{\s*(\w+)\s*\}\}", text)))


def vantar(conn, nyckel):
    """Utkastet som väntar på underskrift, med kontrollkod och titel för sidan, eller None."""
    u = utkast(conn, nyckel)
    if u:
        u.update(kod=kontrollkod(u), titel=titel(conn, nyckel), beslutas_av=BESLUTAS_AV.get(nyckel, "Styrelsen"))
    return u


def kontrollkod(d):
    return f"S{d['id']}-" + hashlib.sha256(f"{d['id']}|{d['skapad_at']}|{d['text_md']}".encode()).hexdigest()[:6].upper()


class ValSaknas(ValueError):
    """Dokumentet har flera möjliga beslut och inget av dem är valt."""


def _kontrollera_val(nyckel, val):
    if valen(nyckel) and val not in valen(nyckel):
        raise ValSaknas("Välj vad styrelsen beslutar.")


def skapa_utkast(conn, nyckel, text, user, ref_id=None, val=None, version_nr=None):
    """Ett nytt utkast för underskrift. Ersätter ett tidigare utkast av samma dokument. Returnerar id. val: det beslut
    som styrelsen väljer, när dokumentet har flera (valen); det följer med när utkastet registreras."""
    namn = titel(conn, nyckel)
    if not namn:
        raise LookupError("Dokumentet finns inte.")
    _kontrollera_val(nyckel, val)
    text = (text or "").strip()
    if not text:
        raise ValueError("Dokumentet är tomt.")
    if luckor(text):
        raise ValueError("Fyll i det som saknas först: " + ", ".join(x.replace("_", " ") for x in luckor(text)) + ".")
    forbered(conn)
    nu = _nu().isoformat()
    with conn:
        conn.execute("UPDATE styrdokument SET status = 'BORTTAGET' WHERE nyckel = ? AND status = 'UTKAST'", (nyckel,))
        sid = conn.execute("INSERT INTO styrdokument (nyckel, status, text_md, ref_id, skapad_at, skapad_av, val, "
                           "version_nr) VALUES (?, 'UTKAST', ?, ?, ?, ?, ?, ?)",
                           (nyckel, text, ref_id, nu, str(user["id"]), val if valen(nyckel) else None,
                            version_nr)).lastrowid
        logg(conn, "ANVANDARE", "CREATE", "styrdokument", sid, aktor_id=str(user["id"]),
             efter=json.dumps({"dokument": namn, "status": "UTKAST", **({"val": val} if valen(nyckel) else {}),
                               **({"version": version_nr} if version_nr else {})}, ensure_ascii=False))
    return sid


def _underskrift(nyckel):
    av = BESLUTAS_AV.get(nyckel, "Styrelsen")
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


_EGEN_RAD = re.compile(r"\s*(?:[-*+]\s|(?:\d+|[a-zåäö])[.)]\s|[#|>]|-{3,}\s*$|_{3,})")  # punkt, rubrik, tabellrad, citat, linje


def _hela_stycken(text):
    """En radbrytning inuti ett stycke är ett mellanslag i markdown, som på webbsidan. Mallarna bryter rader mitt i meningar."""
    ut = []
    for rad in text.split("\n"):
        fore = ut[-1] if ut else ""
        if (rad.strip() and fore.strip() and not _EGEN_RAD.match(rad) and not re.match(r"\s*(?:[#|]|-{3,}\s*$|_{3,})", fore)
                and not fore.endswith(("  ", "\\"))):
            ut[-1] = f"{fore.rstrip()} {rad.strip()}"
        else:
            ut.append(rad)
    return "\n".join(ut)


def dokument_pdf(text_md, sidfot, efter=""):
    """PDF av dokumentets text. efter: kontrollkod och underskrift, där varje rad står för sig."""
    return pdf_fran_markdown(_hela_stycken(text_md.rstrip()) + efter, sidfot=sidfot)


def pdf(conn, sid):
    """PDF för underskrift. Kom ihåg kontrollsumman: utkastet utan underskrift kan inte registreras."""
    d = _rad(conn.execute("SELECT * FROM styrdokument WHERE id = ? AND status = 'UTKAST'", (sid,)).fetchone())
    if not d:
        raise LookupError("Utkastet finns inte.")
    kod = kontrollkod(d)
    data = dokument_pdf(d["text_md"], f"{titel(conn, d['nyckel'])} · Kontrollkod {kod}",
                        f"\n\nKontrollkod: {kod}\n\n" + _underskrift(d["nyckel"]))
    with conn:
        conn.execute("UPDATE styrdokument SET utkast_sha = ? WHERE id = ?", (hashlib.sha256(data).hexdigest(), sid))
    return data


_BYTERANGE_RE = re.compile(rb"/ByteRange\s*\[\s*(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s*\]")


def _der_langd(raw):
    """Längden i byte för ett ASN.1 DER SEQUENCE-objekt i början av raw, eller None om ogiltigt."""
    if len(raw) < 2 or raw[0] != 0x30:
        return None
    b1 = raw[1]
    if b1 < 0x80:
        total = 2 + b1
    else:
        n = b1 & 0x7F
        if n == 0 or n > 4 or len(raw) < 2 + n:
            return None
        total = 2 + n + int.from_bytes(raw[2:2 + n], "big")
    return total if 2 < total <= len(raw) else None


def digitalt_signerad(data):
    """Kryptografisk kontroll av en PAdES-signerad PDF (/ByteRange + DER CMS/PKCS#7 i /Contents).
    Kontrollerar att sista signaturen täcker hela dokumentet till filslut och att signaturens hash
    och kryptografiska underskrift stämmer mot exakt de signerade bytena via openssl cms -verify.
    shortcut: -noverify verifierar kryptografisk integritet mot inbäddat certifikat utan CA-rotlista, lägg till svensk e-leg-CA-bunt vid behov."""
    import shutil
    import subprocess
    import tempfile

    if not data or data[:5] != b"%PDF-":
        return False
    openssl = shutil.which("openssl")
    if not openssl:
        return False
    # Hitta alla /ByteRange som inte ligger i en PDF-kommentar (% ...).
    traffar = []
    for m in _BYTERANGE_RE.finditer(data):
        radstart = max(data.rfind(b"\n", 0, m.start()), data.rfind(b"\r", 0, m.start())) + 1
        if b"%" in data[radstart:m.start()]:
            continue
        a, b, c, d = (int(x) for x in m.groups())
        if a == 0 and b > 0 and c > b and d > 0 and c + d <= len(data):
            traffar.append((a, b, c, d))
    if not traffar:
        return False
    # Sista signaturen måste täcka hela dokumentet (bara ev. avslutande blanktecken efter %%EOF tillåts).
    a, b, c, d = traffar[-1]
    if data[c + d:].strip():
        return False
    gap = data[b:c].strip()
    if not (gap.startswith(b"<") and gap.endswith(b">")):
        return False
    try:
        raw_sig = bytes.fromhex(re.sub(rb"\s+", b"", gap[1:-1]).decode("ascii"))
    except (ValueError, UnicodeDecodeError):
        return False
    langd = _der_langd(raw_sig)
    if not langd:
        return False
    der_sig = raw_sig[:langd]
    signerat = data[a:a + b] + data[c:c + d]
    try:
        with tempfile.NamedTemporaryFile(prefix="diarium-sig-", suffix=".der") as sf, \
             tempfile.NamedTemporaryFile(prefix="diarium-pdf-", suffix=".bin") as cf:
            sf.write(der_sig)
            sf.flush()
            cf.write(signerat)
            cf.flush()
            res = subprocess.run(
                [openssl, "cms", "-verify", "-inform", "DER", "-in", sf.name,
                 "-content", cf.name, "-binary", "-noverify", "-out", os.devnull],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5, check=False,
            )
            return res.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _pdf_text(data):
    import pymupdf
    try:
        with pymupdf.open(stream=data, filetype="pdf") as d:
            return "".join(p.get_text() for p in d)
    except Exception:
        return ""


def registrera(conn, store, sid, data, filnamn, mime, user, bekraftar, fardigt=False, signering=None,
               beslut_handling_id=None, beslut_arende_id=None, beslut_paragraf=None):
    """Registrera det underskrivna dokumentet i diariet. Då gäller det. Returnerar handlingens id. fardigt: ett dokument
    som skrevs utanför diariet (registrera_fardigt), utan kontrollkod. signering: APPEN när styrelsen skrev under i
    diariet (styrdok_arbete.skriv_under); annars DIGITAL, PROTOKOLL eller PAPPER."""
    from .intake import ingest
    d = _rad(conn.execute("SELECT * FROM styrdokument WHERE id = ? AND status = 'UTKAST'", (sid,)).fetchone())
    if not d:
        raise LookupError("Utkastet finns inte.")
    har_beslut = bool(beslut_handling_id or beslut_arende_id)
    if not data:
        if not har_beslut:
            raise ValueError("Välj filen med det underskrivna dokumentet, eller välj det signerade protokollet eller ärendet som fastställer dokumentet.")
        # SK7 (beslut av användaren 2026-12-16): utkastet är antaget genom signerat styrelseprotokoll/ärende –
        # skapa fastställd PDF direkt ur utkastet med hänvisning till protokollet (ingen skanning krävs).
        info = beslut_info(conn, {"beslut_handling_id": beslut_handling_id, "beslut_arende_id": beslut_arende_id,
                                  "beslut_paragraf": beslut_paragraf})
        beslut_txt = info["etikett"] + (f", {info['paragraf']}" if info and info.get("paragraf") else "") if info else "styrelsens protokoll"
        data = dokument_pdf(d.get("text_md") or titel(conn, d["nyckel"]) or d["nyckel"],
                            f"{titel(conn, d['nyckel'])} · Fastställt i protokoll",
                            f"\n\n---\nFastställt genom signerat beslut: {beslut_txt}.\n")
        mime = "application/pdf"
        filnamn = f"{d['nyckel']}-faststalld.pdf"
    if mime not in FILTYPER:
        raise ValueError(f"Filen ska vara {FILTYPER_TEXT}.")
    if not fardigt and d.get("utkast_sha") and hashlib.sha256(data).hexdigest() == d["utkast_sha"]:
        raise ValueError("Det här är utkastet utan underskrifter. Låt styrelsen skriva under det först.")
    digital = mime == "application/pdf" and digitalt_signerad(data)
    if digital and not fardigt:
        if kontrollkod(d) not in " ".join(_pdf_text(data).split()):
            raise ValueError(f"Den signerade PDF:en har inte kontrollkoden {kontrollkod(d)}. Ladda upp det dokument som "
                             "styrelsen har signerat.")
    elif not digital and not bekraftar and not har_beslut:
        raise ValueError("Bekräfta att dokumentet är underskrivet, eller välj det signerade protokollet eller ärendet som fastställer dokumentet.")
    nyckel = d["nyckel"]
    nu = _nu()
    namn = titel(conn, nyckel)
    beskr = f"{namn} – fastställd {nu.date().isoformat()}"
    hid = ingest(conn, store, data, filnamn or f"{nyckel}.pdf", mime, aktor=("ANVANDARE", str(user["id"])))
    # Process och typ i planen (K2, 2026-12-06): styrdokument och arkiv i 1.1 (Bevaras), PUB-avtal i 1.2 (10 år).
    proc, typ = _standard_process_och_typ(nyckel)
    tidigare = gallande(conn, nyckel)
    vald_sign = signering or ("DIGITAL" if digital else ("PROTOKOLL" if har_beslut else "PAPPER"))
    with conn:
        conn.execute("""UPDATE handling SET riktning = 'UPPRATTAD', allman_status = 'ALLMAN', kanal = 'EGEN',
            inkom_at = NULL, upprattad_at = ?, avsandare = 'Styrelsen', beskrivning = ?, process_kod = ?,
            handlingstyp = ?, bevaras_till = ?, granskad_av = ?, granskad_at = ? WHERE id = ?""",
            (nu.isoformat(), beskr, proc, typ, berakna_bevaras_till(conn, proc, nu.isoformat(), typ), user["namn"], nu.isoformat(), hid))
        fts_uppdatera(conn, hid, beskr)
        if tidigare:
            conn.execute("UPDATE styrdokument SET status = 'ERSATT' WHERE id = ?", (tidigare["id"],))
        if not conn.execute("UPDATE styrdokument SET status = 'GALLER', handling_id = ?, signering = ?, registrerad_at = ?, "
                            "registrerad_av = ?, beslut_handling_id = ?, beslut_arende_id = ?, beslut_paragraf = ? "
                            "WHERE id = ? AND status = 'UTKAST'",
                            (hid, vald_sign, nu.isoformat(), str(user["id"]),
                             beslut_handling_id, beslut_arende_id, beslut_paragraf, sid)).rowcount:
            raise ValueError("Utkastet togs bort eller ersattes medan filen laddades upp. Ladda upp på nytt.")
        logg(conn, "ANVANDARE", "UPDATE", "styrdokument", sid, aktor_id=str(user["id"]),
             efter=json.dumps({"dokument": namn, "status": "GALLER", "handling_id": hid,
                               "underskrift": vald_sign.lower(),
                               **({"beslut_handling_id": beslut_handling_id} if beslut_handling_id else {}),
                               **({"beslut_arende_id": beslut_arende_id} if beslut_arende_id else {}),
                               **({"beslut_paragraf": beslut_paragraf} if beslut_paragraf else {}),
                               "ersatter": tidigare["id"] if tidigare else None}, ensure_ascii=False))
    if har_beslut:
        _lanka_protokoll_beslut(conn, sid, beslut_handling_id, beslut_arende_id, beslut_paragraf)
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


def lage(conn, nyckel, _utkast=None, _gallande=None):
    """Läget för ett dokument: kod GALLER, UNDERSKRIFT (väntar på underskrift), SASES_OVER (gäller, men ska ses över)
    eller SAKNAS."""
    from . import delegation
    if nyckel == "delegation":
        g = delegation.galler(conn)
        u = delegation.utkast(conn)
        v = delegation.vantande(conn)
        if u:
            return {"kod": "UNDERSKRIFT", "text": "Väntar på underskrift", "datum": u.get("skapad_at"), "lank": "/installningar#beslutsratt"}
        if g:
            return {"kod": "GALLER", "text": "Gäller", "datum": g.get("registrerad_at"), "handling_id": g.get("handling_id"),
                    "nytt_galler_fran": v.get("galler_fran") if v else None,
                    "lank": "/installningar#beslutsratt"}
        if v:
            # SK3 (beslut av användaren 2026-12-16): ett underskrivet delegationsbeslut med framtida startdatum
            # (status VANTAR) visas som "Gäller från <datum>" i stället för "Saknas".
            return {"kod": "GALLER", "text": f"Gäller från {v.get('galler_fran')}", "datum": v.get("registrerad_at"),
                    "vantar_datum": v.get("galler_fran"), "handling_id": v.get("handling_id"),
                    "lank": "/installningar#beslutsratt"}
        return {"kod": "SAKNAS", "text": "Saknas", "lank": "/installningar#beslutsratt"}
    lank = "/installningar/ihp" if nyckel == "ihp" else f"/installningar/styrdokument/{nyckel}"
    u = _utkast.get(nyckel) if _utkast is not None else utkast(conn, nyckel)
    g = _gallande.get(nyckel) if _gallande is not None else gallande(conn, nyckel)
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
    forbered(conn)
    gallande_map = {}
    for r in conn.execute(
        "SELECT s.* FROM styrdokument s LEFT JOIN handling h ON h.id = s.handling_id "
        "WHERE s.status = 'GALLER' AND h.makulerad_at IS NULL AND h.gallrad_at IS NULL "
        "ORDER BY s.id DESC"
    ):
        if r["nyckel"] not in gallande_map:
            gallande_map[r["nyckel"]] = dict(r)
    utkast_map = {}
    for r in conn.execute("SELECT * FROM styrdokument WHERE status = 'UTKAST' ORDER BY id DESC"):
        if r["nyckel"] not in utkast_map:
            utkast_map[r["nyckel"]] = dict(r)
    ut = []
    for nyckel, namn, _, kravs, av, lag in dokument(conn):
        ut.append({"nyckel": nyckel, "titel": namn, "kravs": kravs, "beslutas_av": av, "lagstod": lag,
                   "vid_behov": nyckel in VID_BEHOV,
                   **lage(conn, nyckel, _utkast=utkast_map, _gallande=gallande_map)})
    return ut


def ar_framtida_2029(d, nu=None):
    """Sant om dokumentet är ett 2029-arkivdokument och dagens datum är före 2028-07-01 (Decision #3 / P4-SLIM-03)."""
    if d["kravs"] < 2029:
        return False
    dag = (nu or _nu()).date().isoformat()
    return dag < ARKIV_2029_START


def aktuella(conn, ar=None):
    """Dela upp översikten i `(aktuella, framtida)`. Före 2028-07-01 räknas 2029-arkivdokumenten som framtida
    (visas som "från 2029" och räknas inte som saknade, P2-SLIM-03 / Decision #3)."""
    alla = oversikt(conn)
    if ar is not None:
        grans = max(int(ar), 2027)
        return [d for d in alla if d["kravs"] <= grans], [d for d in alla if d["kravs"] > grans]
    nu = _nu()
    return [d for d in alla if not ar_framtida_2029(d, nu)], [d for d in alla if ar_framtida_2029(d, nu)]


def rakna(conn):
    """Styrdokumenten som krävs nu, räknade på ett sätt för alla sidor (revisorns och styrelsens tillsyn, styrelsens Idag
    och årsrapporten; docs/plan/2026-12-14_styrelsens_rum.md). Ett dokument som bara krävs vid behov räknas bara när det
    är påbörjat eller gäller; arkivlagens dokument från 2029 räknas inte före 2028-07-01 (aktuella). Returnerar antalet
    per läge (GALLER, SASES_OVER, UNDERSKRIFT, SAKNAS), totalt, vid_behov (de som inte räknas) och fran_2029."""
    akt, framtida = aktuella(conn)
    antal = {"GALLER": 0, "SASES_OVER": 0, "UNDERSKRIFT": 0, "SAKNAS": 0, "vid_behov": 0}
    for d in akt:
        if d["kod"] == "SAKNAS" and d["vid_behov"]:
            antal["vid_behov"] += 1
        else:
            antal[d["kod"]] += 1
    antal["totalt"] = antal["GALLER"] + antal["SASES_OVER"] + antal["UNDERSKRIFT"] + antal["SAKNAS"]
    antal["fran_2029"] = len(framtida)
    return antal


def styrelsepaket_zip(conn, store):
    """Bygg ett samlat styrelsepaket (ZIP) med aktuella utkast, mallar och gällande styrdokument (P4-EXT-03).
    Returnerar (bytes, filnamn)."""
    import io
    import zipfile
    from . import delegation as _del, ihp as _ihp

    nu = _nu()
    akt, _fram = aktuella(conn)
    buf = io.BytesIO()
    rader_index = [
        f"Styrelsepaket – styrdokument ({nu.date().isoformat()})",
        "=" * 56,
        "",
        "Paketet innehåller skolans aktuella 2027-styrdokument (gällande versioner, pågående utkast",
        "eller ifyllda mallutkast att ta upp på styrelsemötet). Kontrollera eventuella markerade luckor",
        "innan dokumenten fastställs och skrivs under.",
        "",
    ]
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        nr = 0
        for d in akt:
            nyckel = d["nyckel"]
            # Villkorliga dokument tas med om de redan är påbörjade/gällande eller som mall (märkt vid behov).
            nr += 1
            prefix = f"{nr:02d}_{nyckel}"
            status_rad = f"{nr:02d}. {d['titel']} — {d['text']}"
            if d.get("vid_behov"):
                status_rad += " (vid behov)"
            status_rad += f" · Beslutas av: {d['beslutas_av']} · {d['lagstod']}"

            fil_data = None
            fil_ext = ".pdf"
            luckor_lista = []
            text_pdf = None  # texten bredvid ett underskrivet dokument som bara är en bild (rita-B4, genomgången 2026-12-05)

            if nyckel == "ihp":
                _ihp.forbered(conn)
                g_ihp = _ihp.gallande(conn)
                u_ihp = _ihp.utkast(conn, skapa=False)
                plan = json.loads((u_ihp or g_ihp)["plan_json"]) if (u_ihp or g_ihp) else _ihp.mall(conn)
                _ihp.synka_huvudman(conn, plan)
                md = _ihp.som_markdown(plan, u_ihp or g_ihp or {})
                fil_data = pdf_fran_markdown(md, sidfot=f"{d['titel']} · Styrelsepaket {nu.date().isoformat()}")
            elif nyckel == "delegation":
                dg = _del.utkast(conn) or _del.galler(conn)
                if dg:
                    md = _del.utkast_text(conn, dg)
                else:
                    md = (f"# {d['titel']}\n\nInget utkast till delegationsbeslut är skapat ännu.\n\n"
                          "Skapa ett utkast under Inställningar → Vem får besluta? för att välja vilka personer som "
                          "får besluta om maskning och avslag.\n")
                fil_data = pdf_fran_markdown(md, sidfot=f"{d['titel']} · Styrelsepaket {nu.date().isoformat()}")
            else:
                u = utkast(conn, nyckel)
                g = gallande(conn, nyckel)
                if u:
                    kod = kontrollkod(u)
                    fil_data = dokument_pdf(u["text_md"], f"{d['titel']} · Kontrollkod {kod}",
                                            f"\n\nKontrollkod: {kod}\n\n" + _underskrift(nyckel))
                elif g and g.get("handling_id"):
                    f = conn.execute("SELECT sha256, mime, ursprungsnamn FROM fil WHERE handling_id = ? AND roll = 'ORIGINAL' ORDER BY id LIMIT 1",
                                     (g["handling_id"],)).fetchone()
                    if f:
                        try:
                            fil_data = store.read(f["sha256"])
                            ext = os.path.splitext(f["ursprungsnamn"] or "")[1].lower()
                            fil_ext = ext if ext in _MIME_EXT.values() else _MIME_EXT.get(f["mime"], ".pdf")
                        except FileNotFoundError:
                            fil_data = None
                        if fil_data is not None and f["mime"].startswith("image/") and g.get("text_md"):
                            text_pdf = dokument_pdf(g["text_md"], f"{d['titel']} · Texten i det gällande dokumentet")
                    if fil_data is None and g.get("text_md"):
                        fil_data = dokument_pdf(g["text_md"], f"{d['titel']} · Gällande")
                if fil_data is None and (MALL.get(nyckel) or _behandling(conn, nyckel)):
                    md = mall_text(conn, nyckel)
                    luckor_lista = luckor(md)
                    fil_data = dokument_pdf(md, f"{d['titel']} · Mallutkast {nu.date().isoformat()}", "\n\n" + _underskrift(nyckel))

            if fil_data is not None:
                zf.writestr(f"{prefix}{fil_ext}", fil_data)
            if text_pdf is not None:
                zf.writestr(f"{prefix}_text.pdf", text_pdf)
                status_rad += f" · Underskriften är en bild: texten finns i {prefix}_text.pdf"
            if luckor_lista:
                status_rad += f" [Att fylla i: {', '.join(x.replace('_', ' ') for x in luckor_lista)}]"
            rader_index.append(status_rad)
        zf.writestr("00-INNEHALL.txt", ("\n".join(rader_index) + "\n").encode("utf-8"))
    return buf.getvalue(), f"styrelsepaket-{nu.date().isoformat()}.zip"



def registrera_fardigt(conn, store, nyckel, data, filnamn, mime, user, bekraftar, val=None,
                       beslut_ref=None, beslut_paragraf=None):
    """Ett styrdokument som redan är skrivet och underskrivet (eller fastställt i signerat protokoll/ärende)
    utanför diariet, till exempel i Word och med BankID (användaren 2026-11-03; SK4 2026-12-16). Det registreras och
    gäller direkt, och ersätter ett utkast som väntar. Returnerar handlingens id."""
    if nyckel in ("ihp", "delegation") or not titel(conn, nyckel):
        raise LookupError("Dokumentet finns inte.")
    if not data:
        raise ValueError("Välj filen med det underskrivna dokumentet.")
    if mime not in FILTYPER:
        raise ValueError(f"Filen ska vara {FILTYPER_TEXT}.")
    beslut_hid, beslut_aid, paragraf = _tolka_beslut_ref(conn, beslut_ref, beslut_paragraf)
    if not (mime == "application/pdf" and digitalt_signerad(data)) and not bekraftar and not (beslut_hid or beslut_aid):
        raise ValueError("Bekräfta att dokumentet är underskrivet, eller välj det signerade protokollet eller ärendet som fastställer dokumentet.")
    _kontrollera_val(nyckel, val)
    forbered(conn)
    with conn:
        # Texten finns i filen. En tom text betyder att dokumentet skrevs utanför diariet.
        sid = conn.execute("INSERT INTO styrdokument (nyckel, status, text_md, skapad_at, skapad_av, val) "
                           "VALUES (?, 'UTKAST', '', ?, ?, ?)", (nyckel, _nu().isoformat(), str(user["id"]),
                                                                 val if valen(nyckel) else None)).lastrowid
    try:
        hid = registrera(conn, store, sid, data, filnamn, mime, user, bekraftar, fardigt=True,
                         beslut_handling_id=beslut_hid, beslut_arende_id=beslut_aid, beslut_paragraf=paragraf)
    except Exception:
        with conn:
            conn.execute("UPDATE styrdokument SET status = 'BORTTAGET' WHERE id = ?", (sid,))
        raise
    with conn:
        conn.execute("UPDATE styrdokument SET status = 'BORTTAGET' WHERE nyckel = ? AND status = 'UTKAST'", (nyckel,))
    return hid


def far_koppla(user, nyckel):
    """Får användaren koppla en befintlig handling i diariet till styrdokumentet?
    ADMIN (inkl. SYSADMIN) för alla styrdokument utom ihp/delegation; BESLUTSFATTARE bara för plan_krankande.
    HUVUDMAN ser inte diariets handlingar direkt."""
    if nyckel in ("ihp", "delegation"):
        return False
    roll = user.get("roll")
    return roll == "ADMIN" or (roll == "BESLUTSFATTARE" and nyckel in REKTORNS)


def _standard_process_och_typ(nyckel):
    if nyckel in ("ihp", "arkivbeskrivning", "arkivforteckning"):
        return "1.1", "Arkivbeskrivningar, arkivförteckningar och informationshanteringsplan"
    if nyckel == "personuppgiftsbitradesavtal":
        return "1.2", "Personuppgiftsbiträdesavtal (PUB) och dataskyddsavtal"
    return "1.1", "Styrdokument, policyer, reglementen och arbetsordningar"


def _handling_ogiltig_orsak(rad, nyckel=None, *, krav_allman=True, krav_sekretess=True):
    """Gemensam kontroll för en handling som ska kopplas till, föreslås för eller visas som styrdokument (SK1,
    granskningen 2026-12-17). Sekretess räknas både i lagrum och i dolda fält (service.sekretessmarkerad), och en
    elevhandling (process 3.x) får aldrig bli ett öppet styrdokument. Returnerar None om handlingen får användas,
    annars en kort orsak: borttagen, sekretess, elevhandling, ej_allman eller ogranskad."""
    def v(falt):
        try:
            return rad[falt]
        except (KeyError, IndexError):
            return None

    from .service import ELEVARENDE_TYPER
    if v("gallrad_at") or v("makulerad_at"):
        return "borttagen"
    if krav_sekretess and nyckel not in VALBAR_PUBLICERING and sekretessmarkerad(rad):
        return "sekretess"
    if (str(v("process_kod") or "").startswith("3.")
            or str(v("arende_process_kod") or "").startswith("3.")
            or v("arende_typ") in ELEVARENDE_TYPER):
        return "elevhandling"
    if krav_allman:
        # FORE_2027-handlingar (t.ex. styrdokument och protokoll antagna före 2027-01-01) får sökas, väljas och
        # kopplas som öppna styrdokument redan före 2027 (beslut av användaren 2026-12-17). EJ_ALLMAN och tom/NULL
        # allman_status nekas alltid (fail-closed, säkerhetsgranskning 2026-12-19).
        if (v("allman_status") or "") not in ("ALLMAN", "FORE_2027"):
            return "ej_allman"
        if not v("granskad_av"):
            return "ogranskad"
    return None


def kandidat_handlingar(conn, nyckel, limit=40):
    """Befintliga handlingar i diariet som kan kopplas till styrdokumentet (SK1). Använder samma behörighetskontroll
    som kopplingen: gallrade/makulerade, sekretessmarkerade (utom för valbara dokument), elevhandlingar (3.x),
    icke-allmänna och ogranskade handlingar tas bort."""
    from .service import diarienummer
    kopplade = {
        r["handling_id"]: r["nyckel"]
        for r in conn.execute("SELECT handling_id, nyckel FROM styrdokument WHERE status = 'GALLER' AND handling_id IS NOT NULL")
    }
    rader = conn.execute(
        "SELECT h.id, h.lopnr, h.arende_id, h.beskrivning, h.process_kod, h.handlingstyp, h.sekretess_lagrum, "
        "h.sekretess_falt, h.allman_status, h.granskad_av, h.gallrad_at, h.makulerad_at, "
        "COALESCE(h.upprattad_at, h.inkom_at) AS datum, "
        "a.arende_nr AS arende_nr, a.process_kod AS arende_process_kod, a.typ AS arende_typ, "
        "(SELECT f.ursprungsnamn FROM fil f WHERE f.handling_id = h.id AND f.roll = 'ORIGINAL' ORDER BY f.id LIMIT 1) AS filnamn, "
        "(SELECT SUBSTR(COALESCE(f.extraherad_text, ''), 1, 500) FROM fil f WHERE f.handling_id = h.id AND f.roll IN ('ORIGINAL', 'OCR') "
        " ORDER BY CASE WHEN f.roll = 'ORIGINAL' AND COALESCE(f.extraherad_text, '') != '' THEN 0 ELSE 1 END, f.id LIMIT 1) AS text "
        "FROM handling h LEFT JOIN arende a ON a.id = h.arende_id "
        "WHERE h.gallrad_at IS NULL AND h.makulerad_at IS NULL "
        "AND COALESCE(h.process_kod, '') NOT LIKE '3.%' AND COALESCE(a.process_kod, '') NOT LIKE '3.%' "
        "AND EXISTS (SELECT 1 FROM fil f WHERE f.handling_id = h.id AND f.roll = 'ORIGINAL') "
        "ORDER BY CASE WHEN h.process_kod IN ('1.1', '1.2') THEN 0 WHEN h.process_kod IS NULL THEN 1 ELSE 2 END, "
        "COALESCE(h.upprattad_at, h.inkom_at) DESC, h.id DESC LIMIT ?",
        (int(limit) * 2,),
    ).fetchall()
    ut = []
    for r in rader:
        if _handling_ogiltig_orsak(r, nyckel):
            continue
        k_nyckel = kopplade.get(r["id"])
        ut.append({
            "id": r["id"],
            "diarienr": diarienummer(r["lopnr"], r["arende_nr"]) or f"#{r['id']}",
            "beskrivning": (r["beskrivning"] or "").strip(),
            "filnamn": (r["filnamn"] or "").strip(),
            "process_kod": r["process_kod"] or "",
            "datum": r["datum"] or "",
            "text": (r["text"] or "")[:500],
            "kopplad_till": NAMN.get(k_nyckel, k_nyckel) if k_nyckel else None,
            "fore_2027": r["allman_status"] == "FORE_2027",
        })
        if len(ut) >= limit:
            break
    return ut


def _tolka_beslut_ref(conn, beslut_ref, beslut_paragraf=None):
    """Tolka beslut_ref ('h:<handling_id>' eller 'a:<arende_id>') för fastställande via signerat protokoll/ärende (SK4).
    Returnerar (beslut_handling_id, beslut_arende_id, paragraf) eller kastar ValueError."""
    ref = str(beslut_ref or "").strip()
    paragraf = " ".join(str(beslut_paragraf or "").split())[:30] or None
    if not ref:
        return None, None, None
    kind, sep, raw_id = ref.partition(":")
    if sep != ":" or kind not in ("h", "a") or not raw_id.isdecimal():
        raise ValueError("Välj ett giltigt protokoll (handling) eller ärende som beslutsunderlag.")
    obj_id = int(raw_id)
    if kind == "h":
        h = conn.execute(
            "SELECT h.id, h.gallrad_at, h.makulerad_at, h.sekretess_lagrum, h.sekretess_falt, h.process_kod, "
            "h.allman_status, h.granskad_av, a.process_kod AS arende_process_kod, a.typ AS arende_typ "
            "FROM handling h LEFT JOIN arende a ON a.id = h.arende_id WHERE h.id = ?",
            (obj_id,),
        ).fetchone()
        if not h or h["gallrad_at"] or h["makulerad_at"]:
            raise ValueError("Den valda beslutshandlingen finns inte eller är borttagen.")
        orsak = _handling_ogiltig_orsak(h)
        if orsak:
            raise ValueError("Den valda handlingen kan inte anges som beslutsprotokoll: "
                             + {"sekretess": "den är sekretessmarkerad.", "elevhandling": "det är en elevhandling.",
                                "ej_allman": "den är inte allmän handling.",
                                "ogranskad": "den är inte granskad och godkänd."}.get(orsak, "den är borttagen."))
        return obj_id, None, paragraf
    a = conn.execute("SELECT id, typ, process_kod FROM arende WHERE id = ?", (obj_id,)).fetchone()
    if not a:
        raise ValueError("Det valda beslutsärendet finns inte.")
    if a["typ"] != "ARENDE":
        raise ValueError("Ett elevärende eller en begäran kan inte anges som beslutsärende för ett styrdokument.")
    if str(a["process_kod"] or "").startswith("3."):
        raise ValueError("Ett ärende i process 3.x (elev) kan inte anges som beslutsärende för ett styrdokument.")
    return None, obj_id, paragraf


def _lanka_protokoll_beslut(conn, styrdok_id, beslut_handling_id, beslut_arende_id, beslut_paragraf):
    """Auto-koppla styrelse_protokoll_beslut när beslutshandlingen är ett registrerat styrelseprotokoll och kom ihåg
    senaste valda protokoll/ärende så fler policyer från samma möte går att koppla med ett klick (SK4)."""
    ref = f"h:{beslut_handling_id}" if beslut_handling_id else (f"a:{beslut_arende_id}" if beslut_arende_id else "")
    with conn:
        if ref:
            conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('styrdok_senaste_beslut', ?)", (ref,))
        if beslut_handling_id:
            prot = conn.execute("SELECT id FROM styrelse_protokoll WHERE handling_id = ? ORDER BY id DESC LIMIT 1",
                                (beslut_handling_id,)).fetchone()
            if prot:
                conn.execute(
                    "INSERT OR REPLACE INTO styrelse_protokoll_beslut (protokoll_id, styrdokument_id, paragraf) "
                    "VALUES (?, ?, ?)",
                    (prot["id"], styrdok_id, beslut_paragraf or "–"),
                )


_EJ_VALBAR_TEXT = {
    "ogranskad": "Väntar på granskning — godkänn handlingen först",
    "ej_allman": "Inte allmän handling",
    "sekretess": "Sekretessmarkerad — kan inte anges här",
}


def _matchar_sok(q, *texter):
    """Sant om varje ord i sökfrågan q finns i någon av texterna (case-insensitive)."""
    ord_ = [w for w in (q or "").lower().split() if w]
    if not ord_:
        return True
    hay = " ".join(str(t or "") for t in texter).lower()
    return all(w in hay for w in ord_)


def sok_beslut_kandidater(conn, q="", endast_protokoll=False, limit=30):
    """Sök i ALLA handlingar och ärenden efter ett signerat protokoll eller beslutsärende (beslut av användaren
    2026-12-17). Returnerar valbara träffar samt icke-3.x-handlingar som matchade men inte får väljas än (med skäl
    och länk), så användaren alltid ser varför en uppladdad handling inte syns."""
    from .service import diarienummer
    prot_map = {
        r["handling_id"]: r["sammantrade"]
        for r in conn.execute("SELECT handling_id, sammantrade FROM styrelse_protokoll ORDER BY sammantrade DESC, id DESC")
    }
    q_ren = (q or "").strip()
    if endast_protokoll:
        h_rader = conn.execute(
            "SELECT h.id, h.lopnr, h.beskrivning, h.process_kod, h.handlingstyp, h.avsandare, h.mottagare, "
            "h.sekretess_lagrum, h.sekretess_falt, h.allman_status, h.granskad_av, h.gallrad_at, h.makulerad_at, "
            "COALESCE(h.upprattad_at, h.inkom_at) AS datum, "
            "a.arende_nr AS arende_nr, a.process_kod AS arende_process_kod, a.typ AS arende_typ, "
            "(SELECT f.ursprungsnamn FROM fil f WHERE f.handling_id = h.id AND f.roll = 'ORIGINAL' ORDER BY f.id LIMIT 1) AS filnamn, "
            "'' AS text "
            "FROM handling h JOIN styrelse_protokoll p ON p.handling_id = h.id "
            "LEFT JOIN arende a ON a.id = h.arende_id "
            "WHERE h.gallrad_at IS NULL AND h.makulerad_at IS NULL "
            "AND COALESCE(h.process_kod, '') NOT LIKE '3.%' AND COALESCE(a.process_kod, '') NOT LIKE '3.%' "
            "ORDER BY p.sammantrade DESC, h.id DESC LIMIT 200"
        ).fetchall()
    else:
        h_rader = conn.execute(
            "SELECT h.id, h.lopnr, h.beskrivning, h.process_kod, h.handlingstyp, h.avsandare, h.mottagare, "
            "h.sekretess_lagrum, h.sekretess_falt, h.allman_status, h.granskad_av, h.gallrad_at, h.makulerad_at, "
            "COALESCE(h.upprattad_at, h.inkom_at) AS datum, "
            "a.arende_nr AS arende_nr, a.process_kod AS arende_process_kod, a.typ AS arende_typ, "
            "(SELECT f.ursprungsnamn FROM fil f WHERE f.handling_id = h.id AND f.roll = 'ORIGINAL' ORDER BY f.id LIMIT 1) AS filnamn, "
            "(SELECT SUBSTR(COALESCE(f.extraherad_text, ''), 1, 4000) FROM fil f WHERE f.handling_id = h.id AND f.roll IN ('ORIGINAL', 'OCR') "
            " ORDER BY CASE WHEN f.roll = 'ORIGINAL' AND COALESCE(f.extraherad_text, '') != '' THEN 0 ELSE 1 END, f.id LIMIT 1) AS text "
            "FROM handling h LEFT JOIN arende a ON a.id = h.arende_id "
            "WHERE h.gallrad_at IS NULL AND h.makulerad_at IS NULL "
            "AND COALESCE(h.process_kod, '') NOT LIKE '3.%' AND COALESCE(a.process_kod, '') NOT LIKE '3.%' "
            "ORDER BY CASE "
            "  WHEN EXISTS (SELECT 1 FROM styrelse_protokoll p WHERE p.handling_id = h.id) THEN 0 "
            "  WHEN lower(COALESCE(h.beskrivning, '') || ' ' || COALESCE(h.handlingstyp, '')) LIKE '%protokoll%' THEN 1 "
            "  WHEN lower(COALESCE(h.beskrivning, '') || ' ' || COALESCE(h.handlingstyp, '')) LIKE '%styrelse%' THEN 2 "
            "  WHEN h.process_kod IN ('1.1', '1.2') THEN 3 "
            "  ELSE 4 END, COALESCE(h.upprattad_at, h.inkom_at) DESC, h.id DESC LIMIT 500"
        ).fetchall()

    valbara = []
    ej_valbara = []
    for r in h_rader:
        orsak = _handling_ogiltig_orsak(r)
        # Sekretessmarkerade och elevhandlingar (inkl. parent 3.x) får aldrig sökas i fritext eller läckas i ej_valbara
        # (säkerhetsgranskning 2026-12-19: förhindrar fulltext-sökorakel och omaskerade beskrivningar).
        if orsak in ("borttagen", "sekretess", "elevhandling"):
            continue
        dnr = diarienummer(r["lopnr"], r["arende_nr"]) or f"#{r['id']}"
        namn = (r["beskrivning"] or r["filnamn"] or f"Handling {r['id']}").strip()
        samm = prot_map.get(r["id"]) or ""
        if orsak:
            if q_ren and not _matchar_sok(q_ren, dnr, namn, r["filnamn"], r["handlingstyp"], r["process_kod"], samm):
                continue
            if not endast_protokoll and orsak in _EJ_VALBAR_TEXT and len(ej_valbara) < 10:
                ej_valbara.append({
                    "id": r["id"],
                    "dnr": dnr,
                    "etikett": f"{dnr} – {namn}",
                    "orsak": orsak,
                    "orsak_text": _EJ_VALBAR_TEXT[orsak],
                    "url": f"/handlingar/{r['id']}",
                })
            continue
        if q_ren and not _matchar_sok(q_ren, dnr, namn, r["filnamn"], r["handlingstyp"], r["avsandare"],
                                      r["mottagare"], r["process_kod"], samm, (r["text"] or "")[:4000]):
            continue
        if len(valbara) < limit:
            prefix = f"Styrelseprotokoll {samm} · " if samm else ""
            valbara.append({
                "ref": f"h:{r['id']}",
                "typ": "handling",
                "dnr": dnr,
                "etikett": f"{prefix}{dnr} – {namn}",
                "datum": (r["datum"] or "")[:10],
                "process_kod": r["process_kod"] or "",
                "ar_protokoll": bool(samm),
                "fore_2027": r["allman_status"] == "FORE_2027",
                "url": f"/handlingar/{r['id']}" if not endast_protokoll else "",
            })

    if not endast_protokoll and len(valbara) < limit:
        a_rader = conn.execute(
            "SELECT id, arende_nr, rubrik, process_kod, oppnad_at FROM arende WHERE typ = 'ARENDE' "
            "ORDER BY CASE "
            "  WHEN lower(COALESCE(rubrik, '')) LIKE '%protokoll%' OR lower(COALESCE(rubrik, '')) LIKE '%styrelse%' THEN 0 "
            "  WHEN process_kod IN ('1.1', '1.2') THEN 1 ELSE 2 END, oppnad_at DESC, id DESC"
        ).fetchall()
        for a in a_rader:
            if str(a["process_kod"] or "").startswith("3."):
                continue
            anr = a["arende_nr"] or f"#{a['id']}"
            rub = (a["rubrik"] or "Ärende").strip()
            if q_ren and not _matchar_sok(q_ren, anr, rub, a["process_kod"]):
                continue
            valbara.append({
                "ref": f"a:{a['id']}",
                "typ": "arende",
                "dnr": anr,
                "etikett": f"Ärende {anr} – {rub}",
                "datum": (a["oppnad_at"] or "")[:10],
                "process_kod": a["process_kod"] or "",
                "ar_protokoll": False,
                "fore_2027": False,
                "url": f"/arenden/{a['id']}",
            })
            if len(valbara) >= limit:
                break
    return {"valbara": valbara, "ej_valbara": ej_valbara}


def sok_handling_kandidater(conn, nyckel, q="", limit=30):
    """Sök i ALLA uppladdade handlingar (med originalfil) som kan kopplas till ett styrdokument eller IHP
    (beslut av användaren 2026-12-17). Returnerar valbara och ej valbara (aldrig 3.x elevhandlingar)."""
    from .service import diarienummer
    kopplade = {
        r["handling_id"]: r["nyckel"]
        for r in conn.execute("SELECT handling_id, nyckel FROM styrdokument WHERE status = 'GALLER' AND handling_id IS NOT NULL")
    }
    q_ren = (q or "").strip()
    rader = conn.execute(
        "SELECT h.id, h.lopnr, h.arende_id, h.beskrivning, h.process_kod, h.handlingstyp, h.sekretess_lagrum, "
        "h.sekretess_falt, h.allman_status, h.granskad_av, h.gallrad_at, h.makulerad_at, "
        "COALESCE(h.upprattad_at, h.inkom_at) AS datum, "
        "a.arende_nr AS arende_nr, a.process_kod AS arende_process_kod, a.typ AS arende_typ, "
        "(SELECT f.ursprungsnamn FROM fil f WHERE f.handling_id = h.id AND f.roll = 'ORIGINAL' ORDER BY f.id LIMIT 1) AS filnamn, "
        "EXISTS (SELECT 1 FROM fil f WHERE f.handling_id = h.id AND f.roll = 'ORIGINAL') AS har_fil, "
        "(SELECT SUBSTR(COALESCE(f.extraherad_text, ''), 1, 4000) FROM fil f WHERE f.handling_id = h.id AND f.roll IN ('ORIGINAL', 'OCR') "
        " ORDER BY CASE WHEN f.roll = 'ORIGINAL' AND COALESCE(f.extraherad_text, '') != '' THEN 0 ELSE 1 END, f.id LIMIT 1) AS text "
        "FROM handling h LEFT JOIN arende a ON a.id = h.arende_id "
        "WHERE h.gallrad_at IS NULL AND h.makulerad_at IS NULL "
        "AND COALESCE(h.process_kod, '') NOT LIKE '3.%' AND COALESCE(a.process_kod, '') NOT LIKE '3.%' "
        "ORDER BY CASE WHEN h.process_kod IN ('1.1', '1.2') THEN 0 WHEN h.process_kod IS NULL THEN 1 ELSE 2 END, "
        "COALESCE(h.upprattad_at, h.inkom_at) DESC, h.id DESC LIMIT 500"
    ).fetchall()
    valbara = []
    ej_valbara = []
    for r in rader:
        orsak = _handling_ogiltig_orsak(r, nyckel)
        if orsak in ("borttagen", "sekretess", "elevhandling"):
            continue
        if not orsak and not r["har_fil"]:
            orsak = "saknar_fil"
        dnr = diarienummer(r["lopnr"], r["arende_nr"]) or f"#{r['id']}"
        namn = (r["beskrivning"] or r["filnamn"] or f"Handling {r['id']}").strip()
        if orsak:
            if q_ren and not _matchar_sok(q_ren, dnr, namn, r["filnamn"], r["handlingstyp"], r["process_kod"]):
                continue
            orsak_txt = _EJ_VALBAR_TEXT.get(orsak) or ("Saknar uppladdad originalfil" if orsak == "saknar_fil" else None)
            if orsak_txt and (q_ren or orsak != "saknar_fil") and len(ej_valbara) < 10:
                ej_valbara.append({
                    "id": r["id"],
                    "dnr": dnr,
                    "etikett": f"{dnr} – {namn}",
                    "orsak": orsak,
                    "orsak_text": orsak_txt,
                    "url": f"/handlingar/{r['id']}",
                })
            continue
        if q_ren and not _matchar_sok(q_ren, dnr, namn, r["filnamn"], r["handlingstyp"], r["process_kod"],
                                      (r["text"] or "")[:4000]):
            continue
        if len(valbara) < limit:
            k_nyckel = kopplade.get(r["id"])
            etikett = f"{dnr} – {namn}"
            if r["process_kod"]:
                etikett += f" ({r['process_kod']})"
            if k_nyckel:
                etikett += " [redan kopplad]"
            valbara.append({
                "id": r["id"],
                "ref": str(r["id"]),
                "dnr": dnr,
                "etikett": etikett,
                "filnamn": (r["filnamn"] or "").strip(),
                "datum": (r["datum"] or "")[:10],
                "process_kod": r["process_kod"] or "",
                "kopplad_till": NAMN.get(k_nyckel, k_nyckel) if k_nyckel else None,
                "fore_2027": r["allman_status"] == "FORE_2027",
                "url": f"/handlingar/{r['id']}",
            })
    return {"valbara": valbara, "ej_valbara": ej_valbara}


def beslut_kandidater(conn):
    """Möjliga protokoll (handlingar) och ärenden som kan utgöra undertecknat beslut för ett styrdokument (SK4)."""
    from .service import diarienummer
    prot_map = {
        r["handling_id"]: r["sammantrade"]
        for r in conn.execute("SELECT handling_id, sammantrade FROM styrelse_protokoll ORDER BY sammantrade DESC, id DESC")
    }
    h_rader = conn.execute(
        "SELECT h.id, h.lopnr, h.beskrivning, h.process_kod, h.handlingstyp, h.sekretess_lagrum, h.sekretess_falt, "
        "h.allman_status, h.granskad_av, h.gallrad_at, h.makulerad_at, "
        "a.arende_nr AS arende_nr, a.process_kod AS arende_process_kod, a.typ AS arende_typ, "
        "(SELECT f.ursprungsnamn FROM fil f WHERE f.handling_id = h.id AND f.roll = 'ORIGINAL' ORDER BY f.id LIMIT 1) AS filnamn "
        "FROM handling h LEFT JOIN arende a ON a.id = h.arende_id "
        "WHERE h.gallrad_at IS NULL AND h.makulerad_at IS NULL "
        "AND COALESCE(h.process_kod, '') NOT LIKE '3.%' AND COALESCE(a.process_kod, '') NOT LIKE '3.%' "
        "ORDER BY CASE "
        "  WHEN EXISTS (SELECT 1 FROM styrelse_protokoll p WHERE p.handling_id = h.id) THEN 0 "
        "  WHEN lower(COALESCE(h.beskrivning, '') || ' ' || COALESCE(h.handlingstyp, '')) LIKE '%protokoll%' THEN 1 "
        "  WHEN lower(COALESCE(h.beskrivning, '') || ' ' || COALESCE(h.handlingstyp, '')) LIKE '%styrelse%' THEN 2 "
        "  WHEN h.process_kod IN ('1.1', '1.2') THEN 3 "
        "  ELSE 4 END, COALESCE(h.upprattad_at, h.inkom_at) DESC, h.id DESC LIMIT 80"
    ).fetchall()
    handlingar = []
    for r in h_rader:
        if _handling_ogiltig_orsak(r):
            continue
        dnr = diarienummer(r["lopnr"], r["arende_nr"]) or f"#{r['id']}"
        namn = (r["beskrivning"] or r["filnamn"] or f"Handling {r['id']}").strip()
        prefix = f"Styrelseprotokoll {prot_map[r['id']]} · " if r["id"] in prot_map else ""
        fore = r["allman_status"] == "FORE_2027"
        suffix = " [Från före 2027]" if fore else ""
        handlingar.append({"ref": f"h:{r['id']}", "etikett": f"{prefix}{dnr} – {namn}{suffix}", "fore_2027": fore})
        if len(handlingar) >= 30:
            break

    a_rader = conn.execute(
        "SELECT id, arende_nr, rubrik, process_kod FROM arende WHERE typ = 'ARENDE' "
        "ORDER BY CASE "
        "  WHEN lower(COALESCE(rubrik, '')) LIKE '%protokoll%' OR lower(COALESCE(rubrik, '')) LIKE '%styrelse%' THEN 0 "
        "  WHEN process_kod IN ('1.1', '1.2') THEN 1 ELSE 2 END, oppnad_at DESC, id DESC LIMIT 20"
    ).fetchall()
    arenden = [{"ref": f"a:{a['id']}", "etikett": f"{a['arende_nr'] or ('#' + str(a['id']))} – {a['rubrik'] or 'Ärende'}"}
               for a in a_rader if not str(a["process_kod"] or "").startswith("3.")]

    giltiga = {x["ref"] for x in handlingar} | {x["ref"] for x in arenden}
    senaste = _installning(conn, "styrdok_senaste_beslut")
    if senaste not in giltiga:
        senaste = next((f"h:{hid}" for hid in prot_map if f"h:{hid}" in giltiga), "")
    return {"handlingar": handlingar, "arenden": arenden, "senaste": senaste}


def beslut_info(conn, g):
    """Information om det länkade protokollet/beslutsärendet för ett gällande styrdokument, eller None (SK4)."""
    if not g:
        return None
    from .service import diarienummer
    paragraf = (g.get("beslut_paragraf") or "").strip()
    if g.get("beslut_handling_id"):
        h = conn.execute(
            "SELECT h.id, h.lopnr, h.beskrivning, (SELECT a.arende_nr FROM arende a WHERE a.id = h.arende_id) AS arende_nr "
            "FROM handling h WHERE h.id = ?",
            (g["beslut_handling_id"],),
        ).fetchone()
        if h:
            dnr = diarienummer(h["lopnr"], h["arende_nr"]) or f"#{h['id']}"
            prot = conn.execute("SELECT id, sammantrade FROM styrelse_protokoll WHERE handling_id = ? ORDER BY id DESC LIMIT 1",
                                (h["id"],)).fetchone()
            return {
                "typ": "handling",
                "id": h["id"],
                "etikett": f"{dnr} – {h['beskrivning'] or 'Protokoll / beslut'}",
                "url": f"/handlingar/{h['id']}",
                "paragraf": paragraf,
                "protokoll_id": prot["id"] if prot else None,
                "sammantrade": prot["sammantrade"] if prot else None,
            }
    if g.get("beslut_arende_id"):
        a = conn.execute("SELECT id, arende_nr, rubrik FROM arende WHERE id = ?", (g["beslut_arende_id"],)).fetchone()
        if a:
            return {
                "typ": "arende",
                "id": a["id"],
                "etikett": f"Ärende {a['arende_nr'] or a['id']} – {a['rubrik'] or ''}".strip(" –"),
                "url": f"/arenden/{a['id']}",
                "paragraf": paragraf,
                "protokoll_id": None,
                "sammantrade": None,
            }
    return None


def koppla_befintlig_handling(conn, store, nyckel, handling_id, user, bekraftar, val=None,
                              beslut_ref=None, beslut_paragraf=None):
    """Koppla en redan registrerad handling i diariet som gällande styrdokument utan att skapa dubblett (SK1/SK4,
    beslut av användaren 2026-12-16)."""
    if nyckel in ("ihp", "delegation") or not titel(conn, nyckel):
        raise LookupError("Dokumentet finns inte.")
    _kontrollera_val(nyckel, val)
    beslut_hid, beslut_aid, paragraf = _tolka_beslut_ref(conn, beslut_ref, beslut_paragraf)
    h = conn.execute(
        "SELECT h.id, h.beskrivning, h.process_kod, h.handlingstyp, h.upprattad_at, h.inkom_at, h.granskad_av, "
        "h.gallrad_at, h.makulerad_at, h.sekretess_lagrum, h.sekretess_falt, h.allman_status, "
        "a.process_kod AS arende_process_kod, a.typ AS arende_typ "
        "FROM handling h LEFT JOIN arende a ON a.id = h.arende_id WHERE h.id = ?",
        (int(handling_id),),
    ).fetchone()
    if not h:
        raise LookupError("Handlingen finns inte.")
    orsak = _handling_ogiltig_orsak(h, nyckel)
    if orsak:
        raise ValueError({
            "borttagen": "En gallrad eller makulerad handling kan inte kopplas som styrdokument.",
            "sekretess": "En sekretessmarkerad handling kan inte kopplas som ett öppet styrdokument.",
            "elevhandling": "En elevhandling kan inte kopplas som styrdokument.",
            "ej_allman": "En handling som inte är allmän kan inte kopplas som ett öppet styrdokument.",
            "ogranskad": "Handlingen är inte granskad och godkänd. Granska den i diariet först.",
        }[orsak])
    fil = conn.execute(
        "SELECT sha256, mime FROM fil WHERE handling_id = ? AND roll = 'ORIGINAL' ORDER BY id LIMIT 1",
        (h["id"],),
    ).fetchone()
    if not fil:
        raise ValueError("Handlingen saknar originalfil.")
    digital = False
    if fil["mime"] == "application/pdf":
        try:
            digital = digitalt_signerad(store.read(fil["sha256"]))
        except FileNotFoundError:
            raise ValueError("Handlingens fil saknas i filförrådet.")
    har_beslut = bool(beslut_hid or beslut_aid)
    if not digital and not bekraftar and not har_beslut:
        raise ValueError("Bekräfta att dokumentet är underskrivet, eller välj det signerade protokollet eller ärendet som fastställer dokumentet.")

    forbered(conn)
    nu = _nu()
    namn = titel(conn, nyckel)
    proc_std, typ_std = _standard_process_och_typ(nyckel)
    proc = h["process_kod"] or proc_std
    typ = h["handlingstyp"] or typ_std
    ref_datum = h["upprattad_at"] or h["inkom_at"] or nu.isoformat()
    tidigare = gallande(conn, nyckel)
    signering = "DIGITAL" if digital else ("PROTOKOLL" if har_beslut else "PAPPER")
    with conn:
        if not h["process_kod"] or not h["handlingstyp"]:
            conn.execute(
                "UPDATE handling SET process_kod = ?, handlingstyp = ?, bevaras_till = COALESCE(bevaras_till, ?) "
                "WHERE id = ?",
                (proc, typ, berakna_bevaras_till(conn, proc, ref_datum, typ), h["id"]),
            )
        if tidigare:
            conn.execute("UPDATE styrdokument SET status = 'ERSATT' WHERE id = ?", (tidigare["id"],))
        conn.execute("UPDATE styrdokument SET status = 'BORTTAGET' WHERE nyckel = ? AND status = 'UTKAST'", (nyckel,))
        sid = conn.execute(
            "INSERT INTO styrdokument (nyckel, status, text_md, skapad_at, skapad_av, handling_id, signering, "
            "registrerad_at, registrerad_av, val, beslut_handling_id, beslut_arende_id, beslut_paragraf) "
            "VALUES (?, 'GALLER', '', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (nyckel, nu.isoformat(), str(user["id"]), h["id"], signering, nu.isoformat(), str(user["id"]),
             val if valen(nyckel) else None, beslut_hid, beslut_aid, paragraf),
        ).lastrowid
        logg(conn, "ANVANDARE", "UPDATE", "styrdokument", sid, aktor_id=str(user["id"]),
             efter=json.dumps({"dokument": namn, "status": "GALLER", "handling_id": h["id"],
                               "kopplad": True, "underskrift": signering.lower(),
                               **({"beslut_handling_id": beslut_hid} if beslut_hid else {}),
                               **({"beslut_arende_id": beslut_aid} if beslut_aid else {}),
                               **({"beslut_paragraf": paragraf} if paragraf else {}),
                               "ersatter": tidigare["id"] if tidigare else None}, ensure_ascii=False))
    if har_beslut:
        _lanka_protokoll_beslut(conn, sid, beslut_hid, beslut_aid, paragraf)
    return h["id"]


SOK_LLM = None  # Går att byta ut i testerna; standard är ihp._llm.
_SOK_SCHEMA = {
    "type": "object",
    "required": ["traffar"],
    "properties": {
        "traffar": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["handling_id", "skal"],
                "properties": {
                    "handling_id": {"type": "integer"},
                    "skal": {"type": "string"},
                },
            },
        }
    },
}
_STOPPORD = frozenset({"och", "för", "om", "av", "att", "som", "med", "den", "det", "en", "ett", "på", "i", "till", "från", "avser", "skolans", "de"})


def _nyckelord_poang(nyckel, titel_txt, lagstod, kand):
    ord_mal = {w for w in re.findall(r"[a-zåäö0-9]{3,}", f"{nyckel.replace('_', ' ')} {titel_txt} {lagstod}".lower())
               if w not in _STOPPORD}
    if not ord_mal:
        return 0
    hay = f"{kand['beskrivning']} {kand['filnamn']} {kand['text']}".lower()
    poang = sum(3 if w in f"{kand['beskrivning']} {kand['filnamn']}".lower() else 1 for w in ord_mal if w in hay)
    if kand["process_kod"] in ("1.1", "1.2"):
        poang += 1
    return poang


def sok_passande_handlingar(conn, nyckel, max_traffar=5):
    """Låt AI-stödet (med deterministisk fallback) föreslå befintliga handlingar i diariet som matchar styrdokumentet
    eller informationshanteringsplanen (SK2, 2026-12-16; utökad till IHP 2026-12-17)."""
    if nyckel == "ihp":
        namn, av, lagstod = "Informationshanteringsplan (dokumenthanteringsplan)", "Styrelsen", "29 kap. 16 f § skollagen, arkivlagen"
    else:
        dok = next((d for d in dokument(conn) if d[0] == nyckel), None)
        if not dok or nyckel == "delegation":
            raise LookupError("Dokumentet finns inte.")
        _, namn, _, _, av, lagstod = dok
    kandidater = kandidat_handlingar(conn, nyckel, limit=200)
    ogranskade_antal = conn.execute(
        "SELECT COUNT(*) FROM handling h LEFT JOIN arende a ON a.id = h.arende_id "
        "WHERE h.gallrad_at IS NULL AND h.makulerad_at IS NULL "
        "AND COALESCE(h.process_kod, '') NOT LIKE '3.%' AND COALESCE(a.process_kod, '') NOT LIKE '3.%' "
        "AND COALESCE(h.allman_status, '') IN ('ALLMAN', 'FORE_2027') "
        "AND COALESCE(h.sekretess_lagrum, '[]') IN ('[]', '') AND COALESCE(h.sekretess_falt, '[]') IN ('[]', '') "
        "AND h.granskad_av IS NULL "
        "AND EXISTS (SELECT 1 FROM fil f WHERE f.handling_id = h.id AND f.roll = 'ORIGINAL')"
    ).fetchone()[0]
    tips = (f" ({ogranskade_antal} uppladdad{'e handlingar' if ogranskade_antal != 1 else ' handling'} väntar på granskning under Att granska — godkänn först om filen finns där.)"
            if ogranskade_antal else "")
    if not kandidater:
        return {"traffar": [], "kalla": "sok",
                "meddelande": "Det finns inga godkända uppladdade handlingar att matcha mot än." + tips}

    poang_map = {k["id"]: _nyckelord_poang(nyckel, namn, lagstod, k) for k in kandidater}
    sorterade = sorted(kandidater, key=lambda k: (-poang_map[k["id"]], -k["id"]))[:20]
    tillatna = {k["id"]: k for k in sorterade}

    # Bygg kompakt kandidatlista för AI:n.
    rader = []
    for k in sorterade:
        utdrag = " ".join((k["text"] or "").split())[:300]
        rader.append(f"- ID {k['id']} ({k['diarienr']}, process {k['process_kod'] or 'saknas'}): "
                     f"Beskrivning: {k['beskrivning'] or '–'} | Fil: {k['filnamn'] or '–'}"
                     + (f" | Utdrag: {utdrag}" if utdrag else ""))
    system = (
        "Du hjälper en registrator i en svensk skola att hitta vilken befintlig handling i diariet som motsvarar ett "
        "efterfrågat styrdokument. Välj bara handlingar ur kandidatlistan som verkligen verkar vara det dokumentet "
        "(högst 5, bäst träff först). Skriv ett kort skäl på svenska (högst en mening) per träff. "
        "Om ingen handling matchar, returnera en tom lista."
    )
    prompt = (
        f"Sökt styrdokument: {namn} (nyckel: {nyckel})\n"
        f"Beslutas av: {av}\n"
        f"Lagstöd: {lagstod}\n\n"
        f"Kandidathandlingar i diariet:\n" + "\n".join(rader)
    )

    llm_fn = SOK_LLM
    if llm_fn is None:
        from . import ihp
        llm_fn = ihp.LLM
    try:
        svar = llm_fn(system, prompt, _SOK_SCHEMA, tanke_tak=1024)
        traffar = []
        sedda = set()
        for t in (svar or {}).get("traffar") or []:
            hid = t.get("handling_id")
            if isinstance(hid, int) and hid in tillatna and hid not in sedda:
                sedda.add(hid)
                k = tillatna[hid]
                traffar.append({**k, "skal": " ".join(str(t.get("skal") or "").split())[:240]})
                if len(traffar) >= max_traffar:
                    break
        return {
            "traffar": traffar,
            "kalla": "ai",
            "meddelande": (f"AI-stödet hittade {len(traffar)} {'möjlig träff' if len(traffar) == 1 else 'möjliga träffar'}."
                           if traffar else "AI-stödet hittade ingen godkänd handling som tydligt matchar dokumentet." + tips),
        }
    except Exception:
        # Deterministisk fallback om den lokala AI-servern inte svarar.
        traffar = [
            {**k, "skal": "Matchar på titel, filnamn eller text i diariet."}
            for k in sorterade if poang_map[k["id"]] >= 2
        ][:max_traffar]
        return {
            "traffar": traffar,
            "kalla": "sok",
            "meddelande": ("AI-stödet svarade inte just nu – visar träffar utifrån namn och text i diariet."
                           if traffar else "AI-stödet svarade inte just nu och ingen tydlig namn- eller textträff hittades."),
        }


# --- Publicering (användaren 2026-11-03) ---
# "Alla styrdokument ska vara allmänna." De gällande visas för alla på /styrdokument, utan inloggning. Undantaget är
# personuppgiftsbiträdesavtalet med en extern aktör: det publiceras bara om skolan väljer det. Annars finns det i diariet
# och lämnas ut efter en begäran. En kopia kan också sparas i en mapp på skolans filserver. Mappen väljs när systemet
# installeras; det finns ingen standard.
VALBAR_PUBLICERING = {"personuppgiftsbitradesavtal"}
_MIME_EXT = {"application/pdf": ".pdf", "image/jpeg": ".jpg", "image/png": ".png",
             "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
             "application/vnd.oasis.opendocument.text": ".odt"}


def _installning(conn, nyckel):
    r = conn.execute("SELECT varde FROM installning WHERE nyckel = ?", (nyckel,)).fetchone()
    return (r[0] or "") if r else ""


def publiceras(conn, nyckel):
    """Visas dokumentet på den öppna sidan när det gäller?"""
    return nyckel not in VALBAR_PUBLICERING or _installning(conn, "publicera_" + nyckel) == "pa"


def satt_publicering(conn, nyckel, pa, user):
    if nyckel not in VALBAR_PUBLICERING:
        raise LookupError("Det här dokumentet visas alltid på den öppna sidan när det gäller.")
    fore, efter = ("pa" if publiceras(conn, nyckel) else "av"), ("pa" if pa else "av")
    if fore == efter:
        return
    with conn:
        conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES (?, ?)", ("publicera_" + nyckel, efter))
        logg(conn, "ANVANDARE", "UPDATE", "installning", "publicera_" + nyckel, aktor_id=str(user["id"]), fore=fore, efter=efter)


def gallande_alla(conn, alla=False):
    """De dokument som gäller nu, med filen: oversikt() och lopnr, fil (id, sha256, mime, ursprungsnamn), text_md
    (tom om dokumentet skrevs utanför diariet) och publik. alla=True (diariemappen, som bara rektor, registrator och
    systemadministratör kan läsa): också de som inte är allmänna eller har sekretess, och de som gäller medan en ny
    version väntar på underskrift."""
    ut = []
    for d in oversikt(conn):
        if alla and d["kod"] == "UNDERSKRIFT":
            from . import delegation as _del
            g = _del.galler(conn) if d["nyckel"] == "delegation" else gallande(conn, d["nyckel"])
            if g and g.get("handling_id"):
                d = {**d, "kod": "GALLER", "handling_id": g["handling_id"], "datum": g.get("registrerad_at")}
        if d["kod"] not in ("GALLER", "SASES_OVER") or not d.get("handling_id"):
            continue
        h = conn.execute(
            "SELECT h.lopnr, h.gallrad_at, h.makulerad_at, h.allman_status, h.sekretess_lagrum, h.sekretess_falt, "
            "h.process_kod, h.granskad_av, a.process_kod AS arende_process_kod, a.typ AS arende_typ "
            "FROM handling h LEFT JOIN arende a ON a.id = h.arende_id WHERE h.id = ?", (d["handling_id"],)).fetchone()
        # Sidorna är öppna för alla: inget som registratorn har markerat som sekretess eller inte allmänt, inga
        # elevhandlingar och bara granskade handlingar (säkerhetsgranskningen pass 03, granskningen 2026-12-17).
        # Diariemappen (alla=True) får däremot in även sekretessmarkerade och icke-allmänna dokument.
        if not h or _handling_ogiltig_orsak(h, krav_allman=not alla, krav_sekretess=not alla):
            continue
        f = conn.execute("SELECT id, sha256, mime, ursprungsnamn FROM fil WHERE handling_id = ? AND roll = 'ORIGINAL' "
                         "ORDER BY id LIMIT 1", (d["handling_id"],)).fetchone()
        if d["nyckel"] == "delegation":
            from . import delegation as _del
            dg = _del.galler(conn)
            md = _del.utkast_text(conn, dg) if dg else ""
            text_md = re.sub(r"(?ms)^## Underskrift\b.*", "", md).strip()
        else:
            g = gallande(conn, d["nyckel"])
            text_md = (g or {}).get("text_md") or ""
        ut.append({**d, "lopnr": h["lopnr"], "fil": dict(f) if f else None, "text_md": text_md,
                   "publik": publiceras(conn, d["nyckel"])})
    return ut


def _titel_for_fil(titel):
    # Filnamnet ska fungera också på en Windows-server: inga kolon eller snedstreck.
    return re.sub(r'[\\/:*?"<>|]+', "-", titel.replace(": ", " – ")).strip()


def kopians_namn(d):
    ext = os.path.splitext((d["fil"] or {}).get("ursprungsnamn") or "")[1].lower()
    ext = ext if ext in _MIME_EXT.values() else _MIME_EXT.get((d["fil"] or {}).get("mime"), ".pdf")
    return f"{_titel_for_fil(d['titel'])} (gäller från {str(d['datum'])[:10]}){ext}"


_KOPIA = re.compile(r"^(?P<titel>.+) \(gäller från \d{4}-\d{2}-\d{2}\)\.\w+$")


def kontrollera_mapp(conn, sokvag):
    """Mappen för kopiorna, normaliserad, eller ValueError. Den får inte vara en inlämningsmapp: då läser diariet in
    sina egna kopior."""
    from .kallor import kontrollera_sokvag, mappar
    try:
        sokvag = kontrollera_sokvag(sokvag)
    except ValueError:
        raise ValueError("Välj en egen mapp för styrdokumenten, till exempel /srv/delat/Styrdokument. Inte en systemmapp "
                         "eller diariets egen mapp.")
    for m in mappar(conn):
        i = os.path.normpath(m["sokvag"])
        if sokvag == i or sokvag.startswith(i + "/") or i.startswith(sokvag + "/"):
            raise ValueError("Mappen är en inlämningsmapp, eller ligger i en. Då skulle diariet läsa in kopiorna igen. "
                             "Välj en annan mapp.")
    if not os.path.isdir(sokvag):
        raise ValueError("Mappen finns inte på servern.")
    if not os.access(sokvag, os.W_OK):
        raise ValueError("Diariet får inte skriva i mappen. Be den som sköter servern ge diariet skrivrätt.")
    return sokvag


def kopiera_till_mappen(conn, store):
    """Spara de publicerade, gällande dokumenten i mappen på filservern. En äldre version flyttas till undermappen
    Tidigare. Ett dokument som inte längre ska publiceras tas bort ur mappen. Bara filer som diariet har sparat rörs.
    Returnerar antalet nya filer, eller None utan mapp. OSError om mappen inte går att skriva i."""
    mapp = _installning(conn, "styrdokument_mapp")
    if not mapp:
        return None
    if not os.path.isdir(mapp):
        raise OSError(f"Mappen {mapp} finns inte.")
    nu = {kopians_namn(d): d for d in gallande_alla(conn) if d["publik"] and d["fil"]}
    titlar = {_titel_for_fil(d[1]): d[0] for d in dokument(conn)}
    stangda = {t for t, n in titlar.items() if not publiceras(conn, n)}
    nya = 0
    for namn, d in nu.items():
        mal = os.path.join(mapp, namn)
        if not os.path.exists(mal):
            with open(mal + ".tmp", "wb") as fh:
                fh.write(store.read(d["fil"]["sha256"]))
            os.replace(mal + ".tmp", mal)
            nya += 1
    tidigare = os.path.join(mapp, "Tidigare")
    for namn in os.listdir(mapp):
        m, full = _KOPIA.match(namn), os.path.join(mapp, namn)
        if not m or namn in nu or m["titel"] not in titlar or not os.path.isfile(full):
            continue
        if m["titel"] in stangda:
            os.remove(full)
        else:
            os.makedirs(tidigare, exist_ok=True)
            os.replace(full, os.path.join(tidigare, namn))
    if os.path.isdir(tidigare):
        for namn in os.listdir(tidigare):
            m = _KOPIA.match(namn)
            if m and m["titel"] in stangda and os.path.isfile(os.path.join(tidigare, namn)):
                os.remove(os.path.join(tidigare, namn))
    return nya


def kopiera_tyst(conn, store):
    """Som kopiera_till_mappen, efter en registrering: ett fel i mappen stoppar inte registreringen. Felet sparas och
    visas under Inställningar."""
    try:
        kopiera_till_mappen(conn, store)
        fel = ""
    except OSError as e:
        fel = f"Kopian kunde inte sparas i mappen ({e.strerror or e})."
    with conn:
        conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('styrdokument_mapp_fel', ?)", (fel,))


def avgifter_i_beslutet(conn):
    """Stämmer avgiften i Inställningar med styrelsens beslut om avgifter (genomgången 2026-11-04)? Beslutet säger att
    beloppen kommer från inställningarna och att ett nytt beslut behövs när de ändras.
    Returnerar {"lage": ..., "beslut": lage(...)}: SAKNAS (inget beslut gäller), ANDRAD (beslutets text har inte den
    avgift som gäller nu), OK, eller OKANT (beslutet laddades upp färdigt, utan text att jämföra med)."""
    from .ui import avgift_text
    d = lage(conn, "beslut_avgifter")
    if d["kod"] not in ("GALLER", "SASES_OVER"):
        return {"lage": "SAKNAS", "beslut": d}
    g = gallande(conn, "beslut_avgifter")
    text = " ".join((g.get("text_md") or "").split())
    if not text:
        return {"lage": "OKANT", "beslut": d}
    s = {r[0]: r[1] for r in conn.execute("SELECT nyckel, varde FROM installning WHERE nyckel LIKE 'avgift_%'")}
    nu = avgift_text(s) or "ingen avgift"
    return {"lage": "OK" if nu.lower() in text.lower() else "ANDRAD", "beslut": d}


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
