"""Skolregister utan Google Workspace: CSV/Excel-import och manuell hantering (P3-EXT-05 + P4-EXT-02).

Prövar allt via HTTP (T1), negativa roller (T3), noll personuppgifter i audit_logg, dubblettskydd mot
Google/demo och att Google-synk aldrig rör importerade eller manuella rader.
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
from test_eht import byt  # noqa: E402
from test_elevarende_p0 import cid, env, logga_in, rader  # noqa: E402,F401


def _bygg_xlsx(rader_data):
    """Bygg en minimal giltig .xlsx i minnet (bara standardbiblioteket)."""
    def _col(idx):
        return chr(65 + idx)

    sheet_rows = []
    for ri, row in enumerate(rader_data, 1):
        cells = []
        for ci, val in enumerate(row):
            esc = str(val).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            cells.append(f'<c r="{_col(ci)}{ri}" t="inlineStr"><is><t>{esc}</t></is></c>')
        sheet_rows.append(f'<row r="{ri}">{"".join(cells)}</row>')
    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(sheet_rows)}</sheetData></worksheet>'
    )
    wb_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"/>'
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("xl/workbook.xml", wb_xml)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    return buf.getvalue()


def _loggtext(db):
    c = sqlite3.connect(db)
    try:
        return " ".join(str(v) for row in c.execute("SELECT * FROM audit_logg") for v in tuple(row))
    finally:
        c.close()


def test_csv_import_forskola_utan_epost_additiv_och_ersatt(env):
    client, db = env
    byt(client, "ADMIN")

    # 1. Importera personal för förskoleavdelning
    pers_csv = (
        "Namn;Titel;E-post;Enhet;Avdelning\r\n"
        "Klara Kotte;Förskollärare;klara.kotte@forskola.se;Förskola;Avd Blåbäret\r\n"
    ).encode("utf-8")
    r = client.post(
        "/api/installningar/skolregister/importera",
        files={"fil": ("personal.csv", pers_csv, "text/csv")},
        headers={**cid(client), "Accept": "application/json"},
    )
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["personal"] == 1 and d["elever"] == 0

    # 2. Importera förskolebarn utan e-post + vårdnadshavare + mentor
    barn_csv = (
        "Barn;Avdelning;Enhet;Vårdnadshavare 1;Telefon 1;Mentor\r\n"
        "Maja Blå;Avd Blåbäret;Förskola;Erik Blå;070-555 11 22;klara.kotte@forskola.se\r\n"
        "Nils Grön;Avd Blåbäret;Förskola;Anna Grön;070-555 33 44;Klara Kotte\r\n"
    ).encode("utf-8")
    r = client.post(
        "/api/installningar/skolregister/importera",
        files={"fil": ("forskola.csv", barn_csv, "text/csv")},
        headers={**cid(client), "Accept": "application/json"},
    )
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["elever"] == 2 and d["vardnadshavare"] == 2 and d["mentorspar"] == 2

    maja_id = rader(db, "SELECT id FROM person WHERE namn = 'Maja Blå' AND kalla = 'IMPORT'")
    assert maja_id is not None
    assert rader(db, "SELECT epost FROM person WHERE id = ?", (maja_id,)) is None
    assert rader(db, "SELECT enhet FROM person WHERE id = ?", (maja_id,)) == "Förskola"
    assert rader(db, "SELECT COUNT(*) FROM person_vardnadshavare WHERE elev_id = ?", (maja_id,)) == 1
    assert rader(db, "SELECT COUNT(*) FROM person_mentor WHERE elev_id = ?", (maja_id,)) == 1

    # 3. Additiv import (standard): uppladdning av F–3 avaktiverar INTE förskolebarnen
    skola_csv = (
        "Elev;Klass;Enhet;E-post\r\n"
        "Oskar Ny;2B;Grundskola;oskar.ny@skola.se\r\n"
    ).encode("utf-8")
    r = client.post(
        "/api/installningar/skolregister/importera",
        files={"fil": ("f3.csv", skola_csv, "text/csv")},
        headers={**cid(client), "Accept": "application/json"},
    )
    assert r.status_code == 200, r.text
    assert rader(db, "SELECT aktiv FROM person WHERE id = ?", (maja_id,)) == 1
    assert rader(db, "SELECT aktiv FROM person WHERE namn = 'Oskar Ny'") == 1

    # 4. Om-import med ersatt_import=1 bevarar person.id för Maja Blå, inaktiverar saknade IMPORT-elever,
    #    men rör inte personal (bara ELEV fanns i filen) och rör inte DEMO-elever.
    ersatt_csv = "Barn;Avdelning;Enhet\r\nMaja Blå;Avd Blåbäret;Förskola\r\n".encode("utf-8")
    r = client.post(
        "/api/installningar/skolregister/importera",
        data={"ersatt_import": "1"},
        files={"fil": ("forskola_ny.csv", ersatt_csv, "text/csv")},
        headers={**cid(client), "Accept": "application/json"},
    )
    assert r.status_code == 200, r.text
    assert rader(db, "SELECT id FROM person WHERE namn = 'Maja Blå' AND kalla = 'IMPORT'") == maja_id
    assert rader(db, "SELECT aktiv FROM person WHERE id = ?", (maja_id,)) == 1
    assert rader(db, "SELECT aktiv FROM person WHERE namn = 'Nils Grön'") == 0
    assert rader(db, "SELECT aktiv FROM person WHERE namn = 'Klara Kotte'") == 1, "Personal i annan import rörs inte"
    assert rader(db, "SELECT aktiv FROM person WHERE namn = 'Alma Asp' AND kalla = 'DEMO'") == 1

    # 5. Loggen innehåller inga namn, e-postadresser eller telefonnummer
    logg = _loggtext(db)
    for pii in ("Maja Blå", "Erik Blå", "070-555", "klara.kotte@forskola.se", "oskar.ny@skola.se"):
        assert pii not in logg, f"PII läckte till audit_logg: {pii}"


def test_xlsx_import_och_dubblettskydd_och_google_samexistens(env):
    client, db = env
    byt(client, "SYSADMIN")

    # Importera en Excel-fil med både en befintlig demo-elev (dubblettskydd) och en ny elev
    xlsx = _bygg_xlsx([
        ["Barn", "Avdelning", "Enhet", "Vårdnadshavare 1", "Telefon 1"],
        ["Alma Asp", "Förskola Ekorren", "Förskola", "Ny Extra Vh", "070-987 65 43"],
        ["Sigge Sol", "Förskola Solen", "Förskola", "Lina Sol", "070-111 00 99"],
    ])
    r = client.post(
        "/api/installningar/skolregister/importera",
        files={"fil": ("barn.xlsx", xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        headers={**cid(client), "HX-Request": "true"},
    )
    assert r.status_code == 200, r.text
    assert "Importerat:" in r.text
    # Alma Asp ska inte ha duplicerats
    assert rader(db, "SELECT COUNT(*) FROM person WHERE namn = 'Alma Asp' AND typ = 'ELEV'") == 1
    alma_id = rader(db, "SELECT id FROM person WHERE namn = 'Alma Asp' AND typ = 'ELEV'")
    assert rader(db, "SELECT COUNT(*) FROM person_vardnadshavare WHERE elev_id = ?", (alma_id,)) >= 2
    sigge_id = rader(db, "SELECT id FROM person WHERE namn = 'Sigge Sol' AND kalla = 'IMPORT'")
    assert sigge_id is not None

    # Simulera Google Workspace-synk: får ALDRIG inaktivera IMPORT- eller MANUELL-rader
    from diarium import db as db_mod, skolregister
    from test_skolregister import g, nyckel as _nyckel_fn

    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    k = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    nyckel = ({"type": "service_account", "client_email": "diarium@projekt.iam.gserviceaccount.com", "private_key": pem}, k.public_key())

    conn = db_mod.connect(db)
    try:
        skolregister.synka(conn, g(nyckel, []))
    finally:
        conn.close()
    assert rader(db, "SELECT aktiv FROM person WHERE id = ?", (sigge_id,)) == 1, "Google-synk får inte inaktivera IMPORT"


def test_manuell_person_admin_och_eht_och_rollkontroll(env):
    client, db = env
    byt(client, "ADMIN")

    # Kontrollera att inställningssidan visar importsektionen och CSV-exempel inuti #skolregister
    soup = BeautifulSoup(client.get("/installningar").text, "html.parser")
    sr = soup.find(id="skolregister")
    assert sr is not None
    assert sr.find("form", attrs={"hx-post": "/api/installningar/skolregister/importera"}) is not None
    assert sr.find(id="skolregister-import-exempel") is not None
    assert "Barn;Avdelning;Enhet;Vårdnadshavare 1;Telefon 1" in sr.get_text()

    # Lägg till manuellt via Admin utan e-post
    r = client.post(
        "/api/installningar/skolregister/person",
        data={"typ": "ELEV", "namn": "Freja Frö", "klass": "Avd Eken", "enhet": "Förskola"},
        headers={**cid(client), "Accept": "application/json"},
    )
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    assert rader(db, "SELECT kalla FROM person WHERE id = ?", (pid,)) == "MANUELL"
    assert rader(db, "SELECT epost FROM person WHERE id = ?", (pid,)) is None

    # Inaktivera och aktivera igen via Admin
    assert client.post(
        f"/api/installningar/skolregister/person/{pid}/aktiv",
        data={"aktiv": "0"},
        headers=cid(client),
    ).status_code == 200
    assert rader(db, "SELECT aktiv FROM person WHERE id = ?", (pid,)) == 0
    assert client.post(
        f"/api/installningar/skolregister/person/{pid}/aktiv",
        data={"aktiv": "1"},
        headers=cid(client),
    ).status_code == 200
    assert rader(db, "SELECT aktiv FROM person WHERE id = ?", (pid,)) == 1

    # Fel roller på Admin-rutterna -> 403
    for roll in ("REVISOR", "EHT", "BESLUTSFATTARE"):
        byt(client, roll)
        assert client.post(
            "/api/installningar/skolregister/importera",
            files={"fil": ("x.csv", b"Barn;Avdelning\r\nA B;Avd 1\r\n", "text/csv")},
            headers=cid(client),
        ).status_code == 403, roll
        assert client.post(
            "/api/installningar/skolregister/person",
            data={"typ": "ELEV", "namn": "Test Barn"},
            headers=cid(client),
        ).status_code == 403, roll
        assert client.post(
            f"/api/installningar/skolregister/person/{pid}/aktiv",
            data={"aktiv": "0"},
            headers=cid(client),
        ).status_code == 403, roll

    # EHT lägger till förskolebarn för hand (303 -> /eht/personer/{ny_id}) och redigerar det
    byt(client, "EHT")
    r_ny = client.post(
        "/api/eht/personer",
        data={"typ": "ELEV", "namn": "Ture Tall", "klass": "Avd Granen", "enhet": "Förskola"},
        headers=cid(client),
        follow_redirects=False,
    )
    assert r_ny.status_code == 303, r_ny.text
    loc = r_ny.headers["location"]
    assert loc.startswith("/eht/personer/")
    ny_id = int(loc.rsplit("/", 1)[1])

    r_and = client.post(
        f"/api/eht/personer/{ny_id}/andra",
        data={"klass": "Avd Tallen", "enhet": "Förskola", "aktiv": "1"},
        headers=cid(client),
    )
    assert r_and.status_code == 200, r_and.text
    assert rader(db, "SELECT klass FROM person WHERE id = ?", (ny_id,)) == "Avd Tallen"

    # DEMO-rad får 409 på /andra
    demo_id = rader(db, "SELECT id FROM person WHERE kalla = 'DEMO' AND typ = 'ELEV' LIMIT 1")
    assert client.post(
        f"/api/eht/personer/{demo_id}/andra",
        data={"klass": "9Z"},
        headers=cid(client),
    ).status_code == 409

    # Fel roller på EHT-rutterna -> 403
    for roll in ("ADMIN", "REVISOR", "SYSADMIN"):
        byt(client, roll)
        assert client.post(
            "/api/eht/personer",
            data={"typ": "ELEV", "namn": "Otillåten"},
            headers=cid(client),
        ).status_code == 403, roll
        assert client.post(
            f"/api/eht/personer/{ny_id}/andra",
            data={"klass": "X"},
            headers=cid(client),
        ).status_code == 403, roll

    # Inga namn i audit_logg
    logg = _loggtext(db)
    for namn in ("Freja Frö", "Ture Tall"):
        assert namn not in logg, f"Namn läckte till loggen: {namn}"
