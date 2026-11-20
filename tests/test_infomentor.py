"""Vårdnadshavare från InfoMentor: import av en fil (användaren 2026-10-22).

Vårdnadshavarna finns inte i Google. Skolan exporterar klasslistan med vårdnadshavare (CSV eller
Excel) och registratorn laddar upp den under Inställningar → Skolregister. Testerna går genom HTTP
(som en människa gör, AGENTS.md T1) och prövar även fel roll (T3).

Demoskolan i testdatabasen: "Vera Vaskadotter" i 7A (vera.vaskadotter@demo.skola.se), "Adam Ahlberg"
i både 7A och 8A (två elever heter lika, så ett namn utan klass ska inte kopplas).
"""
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

# En klasslista med semikolon och två vårdnadshavare på första raden. Den första raden matchas på
# elevens e-post, den andra på namn och klass.
CSV = (
    "Elev;Elevens e-post;Klass;Vårdnadshavare 1;E-post vårdnadshavare 1;Mobil;"
    "Vårdnadshavare 2;E-post vårdnadshavare 2\r\n"
    "Vera Vaskadotter;vera.vaskadotter@demo.skola.se;7A;Karin Vaskadotter;karin.vaskadotter@exempel.se;"
    "070-123 45 67;Per Vaskadotter;per.vaskadotter@exempel.se\r\n"
    "Adam Ahlberg;;8A;Anna Ahlberg;anna.ahlberg@exempel.se;070-111 22 33;;\r\n"
)


def _xlsx(rader):
    """En liten .xlsx-fil (zipfile + xml, som InfoMentor-exporter gör det) med rubrikraden först."""
    delade = []
    for rad in rader:
        for cell in rad:
            if cell not in delade:
                delade.append(cell)
    si = "".join(f"<si><t>{cell}</t></si>" for cell in delade)
    shared = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
              '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
              f'count="{len(delade)}" uniqueCount="{len(delade)}">{si}</sst>')
    rader_xml = ""
    for i, rad in enumerate(rader, start=1):
        celler = ""
        for j, cell in enumerate(rad):
            kol = ""
            n = j
            while True:
                kol = chr(ord("A") + n % 26) + kol
                n = n // 26 - 1
                if n < 0:
                    break
            celler += f'<c r="{kol}{i}" t="s"><v>{delade.index(cell)}</v></c>'
        rader_xml += f'<row r="{i}">{celler}</row>'
    sheet = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
             '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
             f'<sheetData>{rader_xml}</sheetData></worksheet>')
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
        z.writestr("[Content_Types].xml", content_types)
        z.writestr("_rels/.rels", rels)
        z.writestr("xl/workbook.xml", workbook)
        z.writestr("xl/_rels/workbook.xml.rels", wb_rels)
        z.writestr("xl/sharedStrings.xml", shared)
        z.writestr("xl/worksheets/sheet1.xml", sheet)
    return buf.getvalue()


def _skicka(client, data, filnamn="klasslista.csv"):
    """Ladda upp en fil till importvägen."""
    return client.post(VAG, files={"fil": (filnamn, data, "application/octet-stream")}, headers=cid(client))


def _person_id(db, namn):
    return rader(db, "SELECT id FROM person WHERE typ = 'ELEV' AND namn = ?", (namn,))


def _loggrader(db):
    """Alla kolumner i alla rader i loggen, som text."""
    c = sqlite3.connect(db)
    try:
        return " ".join(str(v) for rad in c.execute("SELECT * FROM audit_logg") for v in tuple(rad))
    finally:
        c.close()


def test_csv_med_semikolon_och_cp1252_lases_ratt():
    from diarium import infomentor
    rader = infomentor.las_fil(CSV.encode("cp1252"), "klasslista.csv")
    assert len(rader) == 2
    assert rader[0]["elev_namn"] == "Vera Vaskadotter"
    assert rader[0]["elev_epost"] == "vera.vaskadotter@demo.skola.se"
    assert rader[0]["klass"] == "7A"
    assert rader[0]["vh1_namn"] == "Karin Vaskadotter"
    assert rader[0]["vh1_epost"] == "karin.vaskadotter@exempel.se"
    assert rader[0]["vh1_telefon"] == "070-123 45 67"
    assert rader[0]["vh2_namn"] == "Per Vaskadotter"
    assert rader[0]["vh2_epost"] == "per.vaskadotter@exempel.se"
    assert rader[1]["radnummer"] == 3, "rad 1 är rubrikraden"
    assert rader[1]["klass"] == "8A"


def test_xlsx_lases_ratt():
    from diarium import infomentor
    data = _xlsx([
        ["Elev", "Klass", "Vårdnadshavare", "E-post", "Mobil"],
        ["Vera Vaskadotter", "7A", "Karin Vaskadotter", "karin.vaskadotter@exempel.se", "070-123 45 67"],
    ])
    rader = infomentor.las_fil(data, "klasslista.xlsx")
    assert len(rader) == 1
    assert rader[0]["elev_namn"] == "Vera Vaskadotter"
    assert rader[0]["klass"] == "7A"
    assert rader[0]["vh1_namn"] == "Karin Vaskadotter"
    assert rader[0]["vh1_epost"] == "karin.vaskadotter@exempel.se"
    assert rader[0]["vh1_telefon"] == "070-123 45 67"


def test_importen_lagger_in_vardnadshavare_och_svarar_med_antalen(env):
    client, db = env
    byt(client, "ADMIN")
    r = _skicka(client, CSV.encode("cp1252"))
    assert r.status_code == 200, r.text
    assert "3 vårdnadshavare" in r.text, r.text
    assert "3 kopplingar" in r.text, r.text
    assert "2 elever" in r.text, r.text
    # Vårdnadshavarna finns i registret med källan INFOMENTOR.
    vh = rader(db, "SELECT COUNT(*) FROM person WHERE typ = 'VARDNADSHAVARE' AND kalla = 'INFOMENTOR'")
    assert vh == 3
    # Kopplingen sitter på rätt elev: den som matchades på e-post och den som matchades på namn + klass.
    kopplingar = rader(db, "SELECT COUNT(*) FROM person_vardnadshavare pv JOIN person e ON e.id = pv.elev_id "
                            "JOIN person v ON v.id = pv.vh_id WHERE pv.kalla = 'INFOMENTOR'")
    assert kopplingar == 3
    vera = rader(db, "SELECT COUNT(*) FROM person_vardnadshavare pv JOIN person v ON v.id = pv.vh_id "
                      "WHERE pv.elev_id = ? AND pv.kalla = 'INFOMENTOR'",
                 (_person_id(db, "Vera Vaskadotter"),))
    assert vera == 2, "två vårdnadshavare på samma elev"
    # Klass 8A: den andra Adam Ahlberg (två elever heter lika, klassen avgör).
    adam = rader(db, "SELECT COUNT(*) FROM person_vardnadshavare pv JOIN person v ON v.id = pv.vh_id "
                     "WHERE pv.elev_id IN (SELECT id FROM person WHERE namn = 'Adam Ahlberg') "
                     "AND pv.kalla = 'INFOMENTOR'")
    assert adam == 1


def test_rad_utan_elev_och_med_flera_elever_hoppas_over(env):
    client, db = env
    byt(client, "ADMIN")
    csv = ("Elev;Klass;Vårdnadshavare\r\n"
           "Adam Ahlberg;;Samma Namn\r\n"          # rad 2: två elever heter lika
           "Okänd Elev;7A;Ingen Känd\r\n"         # rad 3: ingen elev
           "Vera Vaskadotter;7A;Karin Vaskadotter\r\n")  # rad 4: passar (en fil där ingen rad passar avvisas)
    r = _skicka(client, csv.encode("utf-8"))
    assert r.status_code == 200, r.text
    assert "2" in r.text and "rad" in r.text.lower()
    assert "Raderna 2, 3" in r.text, r.text
    # Bara rad 4 lades in (raderna 2 och 3 hoppades över).
    assert rader(db, "SELECT COUNT(*) FROM person WHERE kalla = 'INFOMENTOR'") == 1
    # Antalen står i inställningen.
    senast = json.loads(rader(db, "SELECT varde FROM installning WHERE nyckel = 'infomentor_senast'"))
    assert senast["utan_elev"] == 1 and senast["flera_elever"] == 1
    assert senast["rader"] == [2, 3]


def test_import_tva_ganger_ger_inga_dubbletter_och_inaktiverar_den_som_forsvinner(env):
    client, db = env
    byt(client, "ADMIN")
    assert _skicka(client, CSV.encode("cp1252")).status_code == 200
    # En vårdnadshavare som läggs till för hand på Elevkortet (kalla MANUELL).
    byt(client, "EHT")
    elev_id = _person_id(db, "Vera Vaskadotter")
    r = client.post(f"/api/eht/personer/{elev_id}/vardnadshavare",
                    data={"fornamn": "Manuell", "efternamn": "Vårdnadshavare", "epost": "", "telefon": "070-999 00 00"},
                    headers=cid(client))
    assert r.status_code == 200, r.text
    # Andra importen: bara Karin finns kvar i filen (samma e-post, så det är samma personrad).
    byt(client, "ADMIN")
    csv = ("Elev;Klass;Vårdnadshavare 1;E-post vårdnadshavare 1\r\n"
           "Vera Vaskadotter;7A;Karin Vaskadotter;karin.vaskadotter@exempel.se\r\n")
    assert _skicka(client, csv.encode("utf-8")).status_code == 200
    # Inga dubbletter: samma personrad, inte två.
    assert rader(db, "SELECT COUNT(*) FROM person WHERE typ = 'VARDNADSHAVARE' AND kalla = 'INFOMENTOR'") == 3
    per = rader(db, "SELECT aktiv FROM person WHERE kalla = 'INFOMENTOR' AND namn = 'Per Vaskadotter'")
    assert per == 0, "en vårdnadshavare som inte finns i filen blir inaktiv"
    karin = rader(db, "SELECT aktiv FROM person WHERE kalla = 'INFOMENTOR' AND namn = 'Karin Vaskadotter'")
    assert karin == 1
    # Länken till Per är borta (länkarna byggs om), länken som lagts till för hand finns kvar.
    assert rader(db, "SELECT COUNT(*) FROM person_vardnadshavare pv JOIN person v ON v.id = pv.vh_id "
                      "WHERE pv.kalla = 'INFOMENTOR' AND v.namn = 'Per Vaskadotter'") == 0
    assert rader(db, "SELECT COUNT(*) FROM person_vardnadshavare WHERE elev_id = ? AND kalla = 'MANUELL'",
                 (elev_id,)) == 1


def test_samma_fil_tva_ganger_ger_inga_dubbletter(env):
    client, db = env
    byt(client, "ADMIN")
    assert _skicka(client, CSV.encode("cp1252")).status_code == 200
    antal1 = rader(db, "SELECT COUNT(*) FROM person WHERE kalla = 'INFOMENTOR'")
    assert _skicka(client, CSV.encode("cp1252")).status_code == 200
    assert rader(db, "SELECT COUNT(*) FROM person WHERE kalla = 'INFOMENTOR'") == antal1
    assert rader(db, "SELECT COUNT(*) FROM person_vardnadshavare WHERE kalla = 'INFOMENTOR'") == 3


def test_loggen_har_antal_men_inga_namn(env):
    client, db = env
    byt(client, "ADMIN")
    assert _skicka(client, CSV.encode("cp1252")).status_code == 200
    loggen = _loggrader(db)
    assert "Karin" not in loggen and "Vaskadotter" not in loggen and "Ahlberg" not in loggen
    assert "karin.vaskadotter@exempel.se" not in loggen
    # Loggen visar att något importerades, med antal.
    rad = rader(db, "SELECT efter FROM audit_logg WHERE atgard = 'IMPORT' AND kanal = 'INFOMENTOR' AND aktor_typ = 'ANVANDARE'")
    assert json.loads(rad)["vardnadshavare"] == 3


def test_sidan_installningar_visar_importen(env):
    client, db = env
    byt(client, "ADMIN")
    assert _skicka(client, CSV.encode("cp1252")).status_code == 200
    html = client.get("/installningar", follow_redirects=False).text
    soup = BeautifulSoup(html, "html.parser")
    sektion = soup.find(id="skolregister")
    assert sektion is not None
    text = " ".join(sektion.get_text(" ").split())
    assert "Vårdnadshavare från InfoMentor" in text
    assert "Senaste import" in text
    form = sektion.find("form", attrs={"hx-post": VAG})
    assert form is not None, "formuläret för importen ska finnas i sektionen"
    assert form.get("hx-encoding") == "multipart/form-data"
    assert form.find("input", attrs={"type": "file"}) is not None
    assert "Importera" in form.get_text()


@pytest.mark.parametrize("roll", ["REVISOR", "EHT", "BESLUTSFATTARE"])
def test_fel_roll_far_inte_importera(env, roll):
    client, db = env
    byt(client, roll)
    r = _skicka(client, CSV.encode("cp1252"))
    assert r.status_code == 403, r.text
    assert rader(db, "SELECT COUNT(*) FROM person WHERE kalla = 'INFOMENTOR'") == 0


def test_en_fil_som_inte_kan_lasas_ger_400(env):
    client, _ = env
    byt(client, "ADMIN")
    r = _skicka(client, b"\x00\x01\x02\x03\x04", "fil.bin")
    assert r.status_code == 400, r.text
    assert r.headers.get("X-Fel-Falt") == "fil"


def test_utan_fil_ger_400(env):
    client, _ = env
    byt(client, "ADMIN")
    r = client.post(VAG, data={}, headers=cid(client))
    assert r.status_code == 400, r.text


def test_en_fil_dar_ingen_rad_passar_avvisas_och_inget_andras(env):
    """Seniorn 2026-10-22: fel fil skulle annars göra alla vårdnadshavare inaktiva."""
    client, db = env
    byt(client, "ADMIN")
    assert _skicka(client, CSV.encode("cp1252")).status_code == 200
    fore = sqlite3.connect(db).execute("SELECT id, aktiv FROM person WHERE kalla = 'INFOMENTOR' ORDER BY id").fetchall()
    kopplingar = rader(db, "SELECT COUNT(*) FROM person_vardnadshavare WHERE kalla = 'INFOMENTOR'")
    r = _skicka(client, "Elev;Klass;Vårdnadshavare\r\nOkänd Elev;9C;Någon Annan\r\n".encode("utf-8"))
    assert r.status_code == 400 and "Inget är ändrat" in r.json()["detail"]
    assert sqlite3.connect(db).execute("SELECT id, aktiv FROM person WHERE kalla = 'INFOMENTOR' ORDER BY id").fetchall() == fore
    assert rader(db, "SELECT COUNT(*) FROM person_vardnadshavare WHERE kalla = 'INFOMENTOR'") == kopplingar


def test_xlsx_zipbomb_avvisas(monkeypatch):
    """En Excel-fil vars okomprimerade XML överskrider taket ska avvisas utan att packas upp i minnet."""
    import io
    import zipfile
    from diarium import infomentor

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/workbook.xml", "<workbook/>")
        z.writestr("xl/worksheets/sheet1.xml", "<worksheet>" + ("A" * 5000) + "</worksheet>")
    monkeypatch.setattr(infomentor, "XLSX_MAX_OKOMPRIMERAT", 1024)
    with pytest.raises(ValueError, match="för stor"):
        infomentor.las_fil(buf.getvalue(), "stor.xlsx")
