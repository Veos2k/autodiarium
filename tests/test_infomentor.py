"""Vårdnadshavare från InfoMentor: CSV/XLSX-parsing, HTTP-import (T1), rollspärr (T3), dubbletter, inaktivering och logg."""
import io
import json
import os
import sqlite3
import sys
import zipfile

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_eht import byt  # noqa: E402,F401
from test_elevarende_p0 import cid, env, logga_in, rader  # noqa: E402,F401

VAG = "/api/installningar/infomentor"
CSV = (
    "Elev;Elevens e-post;Klass;Vårdnadshavare 1;E-post vårdnadshavare 1;Mobil;"
    "Vårdnadshavare 2;E-post vårdnadshavare 2\r\n"
    "Vera Vaskadotter;vera.vaskadotter@demo.skola.se;7A;Karin Vaskadotter;karin.vaskadotter@exempel.se;"
    "070-123 45 67;Per Vaskadotter;per.vaskadotter@exempel.se\r\n"
    "Adam Ahlberg;;8A;Anna Ahlberg;anna.ahlberg@exempel.se;070-111 22 33;;\r\n"
)


def _xlsx(rader_):
    delade = []
    for rad in rader_:
        for cell in rad:
            if cell not in delade:
                delade.append(cell)
    si = "".join(f"<si><t>{cell}</t></si>" for cell in delade)
    shared = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
              f'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="{len(delade)}" uniqueCount="{len(delade)}">{si}</sst>')
    rader_xml = ""
    for i, rad in enumerate(rader_, start=1):
        celler = ""
        for j, cell in enumerate(rad):
            kol, n = "", j
            while True:
                kol = chr(ord("A") + n % 26) + kol
                n = n // 26 - 1
                if n < 0:
                    break
            celler += f'<c r="{kol}{i}" t="s"><v>{delade.index(cell)}</v></c>'
        rader_xml += f'<row r="{i}">{celler}</row>'
    sheet = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
             f'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>{rader_xml}</sheetData></worksheet>')
    workbook = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                '<sheets><sheet name="Elev" sheetId="1" r:id="rId1"/></sheets></workbook>')
    content_types = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                     '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                     '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                     '<Default Extension="xml" ContentType="application/xml"/>'
                     '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                     '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                     '<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>'
                     '</Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            '</Relationships>')
    wb_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
               '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
               '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
               '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/>'
               '</Relationships>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for namn, xml in (("[Content_Types].xml", content_types), ("_rels/.rels", rels), ("xl/workbook.xml", workbook),
                          ("xl/_rels/workbook.xml.rels", wb_rels), ("xl/sharedStrings.xml", shared), ("xl/worksheets/sheet1.xml", sheet)):
            z.writestr(namn, xml)
    return buf.getvalue()


def _skicka(client, data, filnamn="klasslista.csv"):
    return client.post(VAG, files={"fil": (filnamn, data, "application/octet-stream")}, headers=cid(client))


def _person_id(db, namn):
    return rader(db, "SELECT id FROM person WHERE typ = 'ELEV' AND namn = ?", (namn,))


def _loggrader(db):
    c = sqlite3.connect(db)
    try:
        return " ".join(str(v) for rad in c.execute("SELECT * FROM audit_logg") for v in tuple(rad))
    finally:
        c.close()


def test_las_fil_csv_xlsx_och_zipbomb(monkeypatch):
    """CSV (semikolon + cp1252), XLSX och avvisad XLSX-zipbomb."""
    from diarium import infomentor
    r_csv = infomentor.las_fil(CSV.encode("cp1252"), "klasslista.csv")
    assert len(r_csv) == 2 and r_csv[0]["elev_namn"] == "Vera Vaskadotter" and r_csv[0]["elev_epost"] == "vera.vaskadotter@demo.skola.se"
    assert (r_csv[0]["klass"], r_csv[0]["vh1_namn"], r_csv[0]["vh1_epost"], r_csv[0]["vh1_telefon"]) == (
        "7A", "Karin Vaskadotter", "karin.vaskadotter@exempel.se", "070-123 45 67")
    assert (r_csv[0]["vh2_namn"], r_csv[0]["vh2_epost"], r_csv[1]["radnummer"], r_csv[1]["klass"]) == (
        "Per Vaskadotter", "per.vaskadotter@exempel.se", 3, "8A")

    data = _xlsx([["Elev", "Klass", "Vårdnadshavare", "E-post", "Mobil"],
                  ["Vera Vaskadotter", "7A", "Karin Vaskadotter", "karin.vaskadotter@exempel.se", "070-123 45 67"]])
    r_xl = infomentor.las_fil(data, "klasslista.xlsx")
    assert len(r_xl) == 1 and r_xl[0]["elev_namn"] == "Vera Vaskadotter" and r_xl[0]["klass"] == "7A"
    assert (r_xl[0]["vh1_namn"], r_xl[0]["vh1_epost"], r_xl[0]["vh1_telefon"]) == (
        "Karin Vaskadotter", "karin.vaskadotter@exempel.se", "070-123 45 67")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/workbook.xml", "<workbook/>")
        z.writestr("xl/worksheets/sheet1.xml", "<worksheet>" + ("A" * 5000) + "</worksheet>")
    monkeypatch.setattr(infomentor, "XLSX_MAX_OKOMPRIMERAT", 1024)
    with pytest.raises(ValueError, match="för stor"):
        infomentor.las_fil(buf.getvalue(), "stor.xlsx")


def test_import_roller_logg_sida_dubbletter_och_avvisad_tom_fil(env):
    """T3-rollspärr, import -> antal/logg utan namn/inställningssida, idempotent re-import, fel fil oförändrad, manuell + inaktivering."""
    client, db = env
    # 1. Fel roller nekas (T3) och dåliga filer ger 400.
    for roll in ("REVISOR", "EHT", "BESLUTSFATTARE"):
        byt(client, roll)
        assert _skicka(client, CSV.encode("cp1252")).status_code == 403
        assert rader(db, "SELECT COUNT(*) FROM person WHERE kalla = 'INFOMENTOR'") == 0
    byt(client, "ADMIN")
    r_bin = _skicka(client, b"\x00\x01\x02\x03\x04", "fil.bin")
    assert r_bin.status_code == 400 and r_bin.headers.get("X-Fel-Falt") == "fil"
    assert client.post(VAG, data={}, headers=cid(client)).status_code == 400

    # 2. Första importen: vårdnadshavare, kopplingar, logg utan namn, sida /installningar.
    r = _skicka(client, CSV.encode("cp1252"))
    assert r.status_code == 200 and "3 vårdnadshavare" in r.text and "3 kopplingar" in r.text and "2 elever" in r.text
    assert rader(db, "SELECT COUNT(*) FROM person WHERE typ = 'VARDNADSHAVARE' AND kalla = 'INFOMENTOR'") == 3
    assert rader(db, "SELECT COUNT(*) FROM person_vardnadshavare pv JOIN person e ON e.id = pv.elev_id "
                     "JOIN person v ON v.id = pv.vh_id WHERE pv.kalla = 'INFOMENTOR'") == 3
    elev_id = _person_id(db, "Vera Vaskadotter")
    assert rader(db, "SELECT COUNT(*) FROM person_vardnadshavare WHERE elev_id = ? AND kalla = 'INFOMENTOR'", (elev_id,)) == 2
    assert rader(db, "SELECT COUNT(*) FROM person_vardnadshavare WHERE elev_id IN (SELECT id FROM person WHERE namn = 'Adam Ahlberg') "
                     "AND kalla = 'INFOMENTOR'") == 1

    loggen = _loggrader(db)
    assert all(n not in loggen for n in ("Karin", "Vaskadotter", "Ahlberg", "karin.vaskadotter@exempel.se"))
    assert json.loads(rader(db, "SELECT efter FROM audit_logg WHERE atgard = 'IMPORT' AND kanal = 'INFOMENTOR' AND aktor_typ = 'ANVANDARE'"))["vardnadshavare"] == 3

    sektion = BeautifulSoup(client.get("/installningar", follow_redirects=False).text, "html.parser").find(id="skolregister")
    assert sektion and "Vårdnadshavare från InfoMentor" in " ".join(sektion.get_text(" ").split()) and "Senaste import" in sektion.get_text()
    form = sektion.find("form", attrs={"hx-post": VAG})
    assert form and form.get("hx-encoding") == "multipart/form-data" and form.find("input", attrs={"type": "file"}) and "Importera" in form.get_text()

    # 3. Samma fil igen -> inga dubbletter; fil utan matchande rad avvisas och ändrar inget.
    assert _skicka(client, CSV.encode("cp1252")).status_code == 200
    assert rader(db, "SELECT COUNT(*) FROM person WHERE kalla = 'INFOMENTOR'") == 3
    assert rader(db, "SELECT COUNT(*) FROM person_vardnadshavare WHERE kalla = 'INFOMENTOR'") == 3
    fore = sqlite3.connect(db).execute("SELECT id, aktiv FROM person WHERE kalla = 'INFOMENTOR' ORDER BY id").fetchall()
    r_tom = _skicka(client, "Elev;Klass;Vårdnadshavare\r\nOkänd Elev;9C;Någon Annan\r\n".encode("utf-8"))
    assert r_tom.status_code == 400 and "Inget är ändrat" in r_tom.json()["detail"]
    assert sqlite3.connect(db).execute("SELECT id, aktiv FROM person WHERE kalla = 'INFOMENTOR' ORDER BY id").fetchall() == fore

    # 4. Manuell vårdnadshavare bevaras; försvunnen InfoMentor-vårdnadshavare inaktiveras utan dubbletter.
    byt(client, "EHT")
    assert client.post(f"/api/eht/personer/{elev_id}/vardnadshavare",
                       data={"fornamn": "Manuell", "efternamn": "Vårdnadshavare", "epost": "", "telefon": "070-999 00 00"},
                       headers=cid(client)).status_code == 200
    byt(client, "ADMIN")
    csv2 = "Elev;Klass;Vårdnadshavare 1;E-post vårdnadshavare 1\r\nVera Vaskadotter;7A;Karin Vaskadotter;karin.vaskadotter@exempel.se\r\n"
    assert _skicka(client, csv2.encode("utf-8")).status_code == 200
    assert rader(db, "SELECT COUNT(*) FROM person WHERE typ = 'VARDNADSHAVARE' AND kalla = 'INFOMENTOR'") == 3
    assert rader(db, "SELECT aktiv FROM person WHERE kalla = 'INFOMENTOR' AND namn = 'Per Vaskadotter'") == 0
    assert rader(db, "SELECT aktiv FROM person WHERE kalla = 'INFOMENTOR' AND namn = 'Karin Vaskadotter'") == 1
    assert rader(db, "SELECT COUNT(*) FROM person_vardnadshavare pv JOIN person v ON v.id = pv.vh_id "
                     "WHERE pv.kalla = 'INFOMENTOR' AND v.namn = 'Per Vaskadotter'") == 0
    assert rader(db, "SELECT COUNT(*) FROM person_vardnadshavare WHERE elev_id = ? AND kalla = 'MANUELL'", (elev_id,)) == 1


def test_rad_utan_elev_och_med_flera_elever_hoppas_over(env):
    client, db = env
    byt(client, "ADMIN")
    csv = ("Elev;Klass;Vårdnadshavare\r\n"
           "Adam Ahlberg;;Samma Namn\r\n"
           "Okänd Elev;7A;Ingen Känd\r\n"
           "Vera Vaskadotter;7A;Karin Vaskadotter\r\n")
    r = _skicka(client, csv.encode("utf-8"))
    assert r.status_code == 200 and "2" in r.text and "rad" in r.text.lower() and "Raderna 2, 3" in r.text
    assert rader(db, "SELECT COUNT(*) FROM person WHERE kalla = 'INFOMENTOR'") == 1
    senast = json.loads(rader(db, "SELECT varde FROM installning WHERE nyckel = 'infomentor_senast'"))
    assert senast["utan_elev"] == 1 and senast["flera_elever"] == 1 and senast["rader"] == [2, 3]
