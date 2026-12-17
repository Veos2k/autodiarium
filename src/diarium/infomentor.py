"""Vårdnadshavare från InfoMentor: import av en fil (användaren 2026-10-22).

Varför: vårdnadshavare finns inte i Google Workspace (där kommer elever och personal). InfoMentor har
inget öppet API som diariet kan använda nu, så skolan exporterar klasslistan med kontaktuppgifter
(CSV eller Excel) och registratorn laddar upp den under Inställningar → Skolregister. Vårdnadshavare
kan också läggas till för hand på Elevkortet (kalla MANUELL); de rörs aldrig av en import.

Filen läses med bara standardbiblioteket (csv, zipfile, xml.etree): inga nya beroenden. Rubrikerna i
filen varierar mellan skolor och mellan versioner av exporten, så RUBRIKER nedan listar de kända
rubrikerna; en ny rubrik läggs till där. Matchningen är skiftlägesokänslig och klarar sig utan å, ä
och ö ("Vardnadshavare" hittas lika väl som "Vårdnadshavare").

Importen är en enda transaktion: går något fel ändras ingenting. Loggen får bara antal, aldrig namn.
En vårdnadshavare som finns i registret men inte i filen blir inaktiv (raden finns kvar: den hör till
ärendenas historik). De länkar som har kalla INFOMENTOR byggs om varje gång; MANUELL-länkar rörs
inte alls.
"""
import csv
import io
import json
import re
import zipfile
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

from .db import logg

KALLA = "INFOMENTOR"
INSTALLNING = "infomentor_senast"

# Rubrikerna i filen, normaliserade (se _normalisera) -> nyckel i raden. Kan utökas.
RUBRIKER = {
    # Eleven
    "elev": "elev_namn",
    "elevnamn": "elev_namn",
    "elevensnamn": "elev_namn",
    "elevetsnamn": "elev_namn",
    "elevfornamn": "elev_fornamn",
    "elevensfornamn": "elev_fornamn",
    "elevetsfornamn": "elev_fornamn",
    "fornamnelev": "elev_fornamn",
    "elevensforename": "elev_fornamn",
    "elevforefternamn": "elev_efternamn",
    "elevensefternamn": "elev_efternamn",
    "efternamnelev": "elev_efternamn",
    "elevensepost": "elev_epost",
    "epostelev": "elev_epost",
    "elevpost": "elev_epost",
    "elevensmejl": "elev_epost",
    "elevensklass": "klass",
    "klass": "klass",
    "grupp": "klass",
    "elevklass": "klass",
    # Elevens kön (för statistiken, användaren 2026-10-24)
    "kon": "kon",
    "elevenskon": "kon",
    "elevkon": "kon",
    "kansidentitet": "kon",
    # Vårdnadshavare (utan nummer: den första på raden)
    "vardnadshavare": "vh1_namn",
    "vh": "vh1_namn",
    "vhnamn": "vh1_namn",
    "vardnadshavare1": "vh1_namn",
    "vardnadshavare2": "vh2_namn",
    "vh1": "vh1_namn",
    "vh2": "vh2_namn",
    "vh1namn": "vh1_namn",
    "vh2namn": "vh2_namn",
    "vhfornamn": "vh1_fornamn",
    "vhefternamn": "vh1_efternamn",
    "vhnamn1": "vh1_namn",
    "vhnamn2": "vh2_namn",
    "vh1fornamn": "vh1_fornamn",
    "vh2fornamn": "vh2_fornamn",
    "vh1efternamn": "vh1_efternamn",
    "vh2efternamn": "vh2_efternamn",
    "vhepost": "vh1_epost",
    "vh1epost": "vh1_epost",
    "vh2epost": "vh2_epost",
    "epostvardnadshavare": "vh1_epost",
    "epostvh": "vh1_epost",
    "epost": "vh1_epost",
    "mejl": "vh1_epost",
    "mobil": "vh1_telefon",
    "telefon": "vh1_telefon",
    "mobiltelefon": "vh1_telefon",
    "vhtelefon": "vh1_telefon",
    "vhmobil": "vh1_telefon",
    "vh1telefon": "vh1_telefon",
    "vh2telefon": "vh2_telefon",
    "vh1mobil": "vh1_telefon",
    "vh2mobil": "vh2_telefon",
}

# Rubriker med ett nummer (1 eller 2) och en del (till exempel "Vårdnadshavare 2 förnamn").
_DELAR = {"fornamn": "fornamn", "forename": "fornamn", "efternamn": "efternamn",
          "familjename": "efternamn", "namn": "namn", "epost": "epost", "mejl": "epost",
          "mail": "epost", "mobil": "telefon", "telefon": "telefon", "mobiltelefon": "telefon"}
_NUMRERAD_ELEV = re.compile(r"^elev(?:ens|ets)?([a-z]+)?$")
_VH_PREFIX = ("vh", "vardnadshavare")

# De delar av en rad som hör till en vårdnadshavare.
_VH_DELAR = ("fornamn", "efternamn", "namn", "epost", "telefon")


def _normalisera(text):
    """Rubriken eller ett värde: små bokstäver, utan å/ä/ö och utan skiljetecken."""
    s = str(text or "").strip().lower()
    s = s.replace("å", "a").replace("ä", "a").replace("ö", "o").replace("é", "e").replace("ü", "u")
    return "".join(c for c in s if c.isalnum())


def _rensa(text):
    """Ett värde från filen: ordmellanrum i stället för flera, inga kanter."""
    return " ".join(str(text or "").split())


def _vh_nummer(del_):
    """("1", "epost") ur "vh1epost", ("2", None) ur "vardnadshavare2", (None, None) annars.
    Den andra delen är None när rubriken inte säger vilken del det är."""
    for prefix in _VH_PREFIX:
        if not del_.startswith(prefix):
            continue
        rest = del_[len(prefix):]
        if rest in ("", "1"):
            return "1", None
        if rest == "2":
            return "2", None
        m = re.match(r"^([12])([a-z]*)$", rest)
        if m and m.group(2) in _DELAR:
            return m.group(1), _DELAR[m.group(2)]
        return None, None
    return None, None


def _nyckel_vh(n):
    """Rubriker som hör till en vårdnadshavare: "Vårdnadshavare 2", "VH e-post", "E-post vårdnadshavare 2" …"""
    # Formen med kontaktuppgiften först: "E-post vårdnadshavare 2".
    for ord_ in sorted(_DELAR, key=len, reverse=True):
        if n.startswith(ord_) and n[len(ord_):].startswith(_VH_PREFIX):
            nummer, _ = _vh_nummer(n[len(ord_):])
            if nummer:
                return f"vh{nummer}_{_DELAR[ord_]}"
    # Formen "VH 1 e-post" eller "Vårdnadshavare 2".
    nummer, slut = _vh_nummer(n)
    if not nummer:
        return None
    return f"vh{nummer}_{slut or 'namn'}"


def _nyckel(rubrik):
    """Rubriken (normaliserad) -> nyckel i raden, eller None om rubriken är okänd."""
    n = _normalisera(rubrik)
    if not n:
        return None
    if n in RUBRIKER:
        return RUBRIKER[n]
    nyckel = _nyckel_vh(n)
    if nyckel:
        return nyckel
    m = _NUMRERAD_ELEV.match(n)
    if m:
        del_ = m.group(1)
        if del_ and del_ not in _DELAR:
            return None
        if del_ == "epost":
            return "elev_epost"
        if del_ == "klass":
            return "klass"
        if del_ in ("fornamn", "efternamn", "namn"):
            return f"elev_{del_}"
    return None


def _rader_till_dict(rader, rubrikrad):
    """Raderna (listor av celler) -> en dict per rad med normaliserade nycklar. Radnumret (rad 1 är
    rubrikraden) läggs i "radnummer", så att en rad som hoppas över kan pekas ut i kvittot.
    Rader utan något innehåll (en tom rad sist i filen) hoppas över."""
    nycklar = [_nyckel(r) for r in rubrikrad]
    ut = []
    for i, rad in enumerate(rader):
        d = {"radnummer": i + 2}
        for j, cell in enumerate(rad):
            if j >= len(nycklar):
                break
            nyckel = nycklar[j]
            if not nyckel:
                continue
            värde = _rensa(cell)
            if värde and not d.get(nyckel):
                d[nyckel] = värde  # två kolumner med samma rubrik: den första med innehåll gäller
        if not any(v for k, v in d.items() if k != "radnummer"):
            continue
        ut.append(d)
    return ut


def _avgransare(text):
    """Avgränsaren i en CSV-fil: gissas av csv.Sniffer, annars räknas den i rubrikraden."""
    sample = text[:4096]
    try:
        return csv.Sniffer().sniff(sample, delimiters=";,\t").delimiter
    except csv.Error:
        pass
    rubrik = sample.splitlines()[0] if sample.splitlines() else ""
    antal = {d: rubrik.count(d) for d in (";", ",", "\t")}
    bäst = max(antal, key=lambda d: antal[d])
    return bäst if antal[bäst] else ";"


def _las_csv(data):
    """CSV-texten (med rubrikraden först) som en lista med rader."""
    text = None
    for kod in ("utf-8-sig", "cp1252"):
        try:
            text = data.decode(kod)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise ValueError("Filen kunde inte läsas. Spara den som CSV (UTF-8 eller cp1252) eller som Excel (.xlsx).")
    läsare = csv.reader(io.StringIO(text, newline=""), delimiter=_avgransare(text))
    rader = [r for r in läsare]
    if not rader:
        raise ValueError("Filen är tom. Ladda upp en klasslista med vårdnadshavare.")
    return rader[0], rader[1:]


_XL_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def _kolumn(ref):
    """"C5" -> 2 (nollbaserat)."""
    s = "".join(c for c in str(ref or "") if c.isalpha()).upper()
    n = 0
    for c in s:
        n = n * 26 + (ord(c) - 64)
    return max(n - 1, 0)


def _text_si(element):
    """Texten i en delad sträng (kan vara flera stycken)."""
    if element is None:
        return ""
    return "".join(t.text or "" for t in element.iter(f"{_XL_NS}t"))


XLSX_MAX_OKOMPRIMERAT = 50 * 1024 * 1024  # 50 MB okomprimerat XML-tak (zipbomb-skydd)


def _las_zip_post(zf, namn, max_bytes):
    """Läs en post ur en .xlsx-zip med tak för okomprimerad storlek."""
    info = zf.getinfo(namn)
    if info.file_size > max_bytes:
        raise ValueError("Excel-filen är för stor när den packas upp.")
    with zf.open(info, "r") as f:
        data = f.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError("Excel-filen är för stor när den packas upp.")
    return data


def _las_xml(raw):
    """Samma DOCTYPE-skydd som intake._xml. Parsefel blir ValueError som resten av _las_xlsx."""
    from .intake import _xml
    try:
        return _xml(raw)
    except ET.ParseError:
        raise ValueError("Filen är inte en giltig Excel-fil (.xlsx).") from None


def _bladets_fil(zf, namn, blad, max_bytes):
    """Sökvägen i zip-filen till bladet som heter blad (workbook.xml och dess rels). LookupError om det saknas."""
    rel_ns = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
    wb = _las_xml(_las_zip_post(zf, "xl/workbook.xml", max_bytes))
    rid = next((s.get(f"{rel_ns}id") for s in wb.iter(f"{_XL_NS}sheet") if s.get("name") == blad), None)
    if rid is None or "xl/_rels/workbook.xml.rels" not in namn:
        raise LookupError(f"Excel-filen har inget blad som heter {blad}.")
    rels = _las_xml(_las_zip_post(zf, "xl/_rels/workbook.xml.rels", max_bytes))
    mal = next((r.get("Target") for r in rels if r.get("Id") == rid), None)
    if not mal:
        raise LookupError(f"Excel-filen har inget blad som heter {blad}.")
    mal = mal.lstrip("/")
    return mal if mal.startswith("xl/") else "xl/" + mal


def _las_xlsx(data, blad=None):
    """En .xlsx-fil (bara standardbiblioteket: zipfile + xml.etree) som (rubrikrad, rader). Första bladet, eller bladet
    som heter blad (diariemappens manuella förteckning har två blad)."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ValueError("Filen är inte en giltig Excel-fil (.xlsx).")
    with zf:
        namn = zf.namelist()
        if "xl/workbook.xml" not in namn:
            raise ValueError("Filen är inte en giltig Excel-fil (.xlsx).")
        kvar = XLSX_MAX_OKOMPRIMERAT
        delade = []
        if "xl/sharedStrings.xml" in namn:
            raw_ss = _las_zip_post(zf, "xl/sharedStrings.xml", kvar)
            kvar -= len(raw_ss)
            rot = _las_xml(raw_ss)
            for si in rot.findall(f"{_XL_NS}si"):
                delade.append(_text_si(si))
        if blad is not None:
            blad = _bladets_fil(zf, namn, blad, kvar)
            if blad not in namn:
                raise LookupError("Excel-filen har inget sådant blad.")
        else:
            blad = "xl/worksheets/sheet1.xml"
        if blad not in namn:
            kandidater = sorted(n for n in namn if n.startswith("xl/worksheets/") and n.endswith(".xml"))
            if not kandidater:
                raise ValueError("Excel-filen har inget blad.")
            blad = kandidater[0]
        rot = _las_xml(_las_zip_post(zf, blad, kvar))
        rader = []
        for rad_el in rot.iter(f"{_XL_NS}row"):
            celler = {}
            for c in rad_el.findall(f"{_XL_NS}c"):
                kol = _kolumn(c.get("r"))
                typ = c.get("t")
                v = c.find(f"{_XL_NS}v")
                if typ == "s" and v is not None and v.text:
                    val = delade[int(v.text)] if int(v.text) < len(delade) else ""
                elif typ == "inlineStr":
                    val = _text_si(c.find(f"{_XL_NS}is"))
                elif v is not None:
                    val = v.text or ""
                else:
                    val = ""
                celler[kol] = val
            rader.append([celler.get(i, "") for i in range(max(celler) + 1)] if celler else [])
    if not rader:
        raise ValueError("Filen är tom. Ladda upp en klasslista med vårdnadshavare.")
    return rader[0], rader[1:]


def las_fil(data: bytes, filnamn: str) -> list[dict]:
    """Läs en klasslista med vårdnadshavare (CSV eller .xlsx). Returnerar en dict per rad med
    normaliserade nycklar (elev_namn, elev_epost, klass, vh1_namn, vh1_epost, vh2_telefon …).
    ValueError med ett begripligt fel om filen inte går att läsa."""
    if not data:
        raise ValueError("Filen är tom. Ladda upp en klasslista med vårdnadshavare.")
    namn = str(filnamn or "").lower().strip()
    if namn.endswith(".xlsx") or data[:2] == b"PK":  # en zip är aldrig en CSV
        rubrikrad, rader = _las_xlsx(data)
    else:
        rubrikrad, rader = _las_csv(data)
    if not any(_nyckel(r) for r in rubrikrad):
        raise ValueError("Filen har inga kända rubriker. Kolumnerna ska till exempel kallas "
                         "Elev, Klass, Vårdnadshavare, E-post och Mobil.")
    rader = _rader_till_dict(rader, rubrikrad)
    if not rader:
        raise ValueError("Filen har inga rader med elever. Ladda upp en klasslista med vårdnadshavare.")
    return rader


def _namnformer(person):
    """De namnformer en person kan hittas på: hela namnet och förnamn + efternamn."""
    former = set()
    namn = _rensa(person["namn"]).lower()
    if namn:
        former.add(namn)
    f, e = _rensa(person["fornamn"]), _rensa(person["efternamn"])
    if f and e:
        former.add(f"{f} {e}".lower())
    return former


def _radnamn(rad):
    """Elevens namn på raden (förnamn + efternamn om de står var för sig), i små bokstäver."""
    namn = _rensa(rad.get("elev_namn")).lower()
    f, e = _rensa(rad.get("elev_fornamn")), _rensa(rad.get("elev_efternamn"))
    if f and e:
        namn = f"{f} {e}".lower()
    return namn


def _elever_i_register(conn):
    """Alla aktiva elever (id, namnformer, klass) — en gång per import, så att matchningen inte
    går igenom hela registret för varje rad i filen."""
    ut = []
    for p in conn.execute("SELECT id, namn, fornamn, efternamn, klass FROM person "
                          "WHERE typ = 'ELEV' AND aktiv = 1"):
        ut.append((p["id"], _namnformer(p), _rensa(p["klass"]).lower()))
    return ut


def _matcha_elev(conn, rad, elever):
    """Elevens id på raden. Returnerar (id, fel) där fel är "utan_elev" eller "flera_elever"."""
    epost = _rensa(rad.get("elev_epost")).lower()
    if epost:
        träff = [r["id"] for r in conn.execute(
            "SELECT id FROM person WHERE typ = 'ELEV' AND aktiv = 1 AND lower(epost) = ?", (epost,))]
        if len(träff) == 1:
            return träff[0], None
        if len(träff) > 1:
            return None, "flera_elever"
    namn = _radnamn(rad)
    if not namn:
        return None, "utan_elev"
    klass = _rensa(rad.get("klass")).lower()
    träff = []
    for id_, former, persons_klass in elever:
        if namn not in former:
            continue
        if klass and persons_klass != klass:
            continue
        träff.append(id_)
    if len(träff) == 1:
        return träff[0], None
    return None, ("flera_elever" if träff else "utan_elev")


def _vh_av(rad):
    """De vårdnadshavare som står på raden (en eller två), som dictar."""
    ut = []
    for n in (1, 2):
        vh = {}
        for del_ in _VH_DELAR:
            vh[del_] = _rensa(rad.get(f"vh{n}_{del_}"))
        if not vh["namn"] and vh["fornamn"] and vh["efternamn"]:
            vh["namn"] = f"{vh['fornamn']} {vh['efternamn']}".strip()
        if not vh["namn"]:
            continue  # en vårdnadshavare utan namn kan inte bli en personrad
        vh["epost"] = vh["epost"].lower()
        vh["extern_id"] = vh["epost"] or f"{vh['namn']}|{vh['telefon']}"
        ut.append(vh)
    return ut


def importera(conn, rader, nu=None, aktor=("SYSTEM", None)):
    """Importera raderna (från las_fil) till registret och bygg om vårdnadshavarens länkar.
    Returnerar antalen: vardnadshavare, kopplingar, utan_elev, flera_elever och rader (radnummer
    med problem). Allt i en transaktion: går något fel ändras ingenting."""
    nu = nu or datetime.now(timezone.utc).isoformat(timespec="seconds")
    utan_elev, flera_elever, problem = [], [], []
    antal_vh = set()
    antal_kopplingar = 0
    med_gh = {}  # extern_id -> id
    with conn:
        # Allt i en transaktion: går något fel ändras ingenting.
        elever = _elever_i_register(conn)
        rader_med_elev = []
        for i, rad in enumerate(rader):
            radnummer = rad.get("radnummer") or (i + 2)
            elev_id, fel = _matcha_elev(conn, rad, elever)
            if fel:
                (flera_elever if fel == "flera_elever" else utan_elev).append(radnummer)
                problem.append(radnummer)
                continue
            rader_med_elev.append((elev_id, rad))
        if rader and not rader_med_elev:
            # Fel fil (eller fel skola): annars skulle alla vårdnadshavare bli inaktiva. Seniorn 2026-10-22.
            raise ValueError("Ingen rad i filen passar en elev i skolregistret. Inget är ändrat. Kontrollera att "
                             "det är klasslistan med vårdnadshavare och att skolregistret är hämtat.")
        # Elevens kön, om filen har det (statistiken för elevhälsan, användaren 2026-10-24). Tomt ändrar inget.
        from .skolregister import tolka_kon
        for elev_id, rad in rader_med_elev:
            if k := tolka_kon(rad.get("kon")):
                conn.execute("UPDATE person SET kon = ? WHERE id = ?", (k, elev_id))
        # Alla INFOMENTOR-länkar byggs om. Länkar som lagts till för hand (MANUELL) rörs inte.
        conn.execute("DELETE FROM person_vardnadshavare WHERE kalla = ?", (KALLA,))
        for elev_id, rad in rader_med_elev:
            for vh in _vh_av(rad):
                conn.execute(
                    "INSERT INTO person (typ, kalla, extern_id, epost, namn, fornamn, efternamn, telefon, aktiv, synkad_at) "
                    "VALUES ('VARDNADSHAVARE', ?, ?, ?, ?, ?, ?, ?, 1, ?) "
                    "ON CONFLICT(kalla, extern_id) DO UPDATE SET epost = excluded.epost, namn = excluded.namn, "
                    "fornamn = excluded.fornamn, efternamn = excluded.efternamn, telefon = excluded.telefon, "
                    "aktiv = 1, synkad_at = excluded.synkad_at",
                    (KALLA, vh["extern_id"], vh["epost"] or None, vh["namn"], vh["fornamn"] or None,
                     vh["efternamn"] or None, vh["telefon"] or None, nu))
                rad_id = conn.execute("SELECT id FROM person WHERE kalla = ? AND extern_id = ?",
                                      (KALLA, vh["extern_id"])).fetchone()["id"]
                med_gh[vh["extern_id"]] = rad_id
                antal_vh.add(vh["extern_id"])
                antal_kopplingar += conn.execute(
                    "INSERT OR IGNORE INTO person_vardnadshavare (elev_id, vh_id, kalla) VALUES (?, ?, ?)",
                    (elev_id, rad_id, KALLA)).rowcount
        # Vårdnadshavare som inte finns i filen blir inaktiva (raden finns kvar för ärendenas historik).
        gamla = conn.execute("SELECT id, extern_id FROM person WHERE kalla = ? AND typ = 'VARDNADSHAVARE'",
                             (KALLA,)).fetchall()
        for p in gamla:
            if p["extern_id"] not in med_gh:
                conn.execute("UPDATE person SET aktiv = 0 WHERE id = ?", (p["id"],))
        antal = {"vardnadshavare": len(antal_vh), "kopplingar": antal_kopplingar,
                 "elever": len({e for e, _ in rader_med_elev}), "utan_elev": len(utan_elev),
                 "flera_elever": len(flera_elever), "rader": problem,
                 "rader_utan_elev": utan_elev, "rader_flera_elever": flera_elever, "at": nu}
        conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES (?, ?)",
                     (INSTALLNING, json.dumps(antal)))
        # Loggen får bara antal, aldrig namn.
        logg(conn, aktor[0], "IMPORT", "person", None, aktor_id=aktor[1],
             efter=json.dumps({k: antal[k] for k in ("vardnadshavare", "kopplingar", "elever",
                                                       "utan_elev", "flera_elever")}), kanal="INFOMENTOR")
    from . import skolregister
    skolregister.koppla_deltagare(conn)
    return antal


def senast(conn):
    """Senaste importen (antal och tid), eller None om ingen fil har importerats."""
    rad = conn.execute("SELECT varde FROM installning WHERE nyckel = ?", (INSTALLNING,)).fetchone()
    try:
        return json.loads(rad[0]) if rad else None
    except ValueError:
        return None
