"""Gate (senior): Skapa. Många filer på en gång, alla filtyper sparas, dubletter, upprättade handlingar,
tjänsteanteckningar och att ordna handlingarna i ett ärende. Som webbläsaren: cookie, X-CSRF och inga omdirigeringar.
Ändra inte den här filen. Gör koden rätt i stället.
"""
import sqlite3

import pymupdf as fitz
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in  # noqa: F401


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def _pdf(text):
    d = fitz.open()
    d.new_page().insert_text((72, 72), text)
    return d.tobytes()


def _db(db):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    return c


def _ladda(client, filer, **falt):
    data = {"riktning": "INKOMMEN", "kanal": "BREV", **falt}
    return client.post("/api/skapa/filer", data=data, files=[("filer", f) for f in filer], headers=_h(client),
                       follow_redirects=False)


def test_skapa_for_registrator_och_beslutsfattare(env):
    # Registratorn och beslutsfattaren registrerar (en person gör ofta hela flödet). Revisorn granskar i efterhand.
    client, _ = env
    logga_in(client, "ADMIN")
    soup = BeautifulSoup(client.get("/", follow_redirects=False).text, "html.parser")
    assert soup.select_one('nav a[href="/skapa"]')
    sida = client.get("/skapa", follow_redirects=False)
    assert sida.status_code == 200 and "Dra filerna hit" in sida.text
    for roll in ("REVISOR",):
        client.cookies.clear()
        logga_in(client, roll)
        assert not BeautifulSoup(client.get("/", follow_redirects=False).text, "html.parser").select_one('nav a[href="/skapa"]')
        assert client.get("/skapa", follow_redirects=False).status_code in (303, 403)
        assert _ladda(client, [("a.txt", b"hej", "text/plain")]).status_code == 403
    client.cookies.clear()
    logga_in(client, "BESLUTSFATTARE")
    assert client.get("/skapa", follow_redirects=False).status_code == 200


def test_manga_filer_pa_en_gang_och_alla_sparas(env):
    client, db = env
    logga_in(client, "ADMIN")
    r = _ladda(client, [("brev.pdf", _pdf("Klagomål på skolskjutsen"), "application/pdf"),
                        ("anteckning.txt", "Mamma ringde om rastvakt".encode(), "text/plain"),
                        ("program.exe", b"MZ\x90\x00binary", "application/octet-stream")], datum="2026-01-15")
    assert r.status_code == 200, r.text
    nya = r.json()["nya"]
    assert len(nya) == 3
    assert r.headers["HX-Redirect"].startswith("/skapa?nya=" + ",".join(map(str, nya)))
    c = _db(db)
    for hid in nya:
        h = c.execute("SELECT riktning, kanal, inkom_at FROM handling WHERE id = ?", (hid,)).fetchone()
        assert (h["riktning"], h["kanal"]) == ("INKOMMEN", "BREV") and h["inkom_at"].startswith("2026-01-15")
    assert c.execute("SELECT rowid FROM fts_handling WHERE fts_handling MATCH 'skolskjutsen'").fetchone()[0] == nya[0]
    # Steg 2: sidan visar vad som kom in, och säger ärligt när texten inte går att söka i.
    soup = BeautifulSoup(client.get(r.headers["HX-Redirect"], follow_redirects=False).text, "html.parser")
    rader = soup.select("#nya-handlingar tbody tr")
    assert len(rader) == 3
    exe = [tr for tr in rader if "program.exe" in tr.get_text()][0]
    assert "Texten kan inte sökas" in exe.get_text()
    pdf = [tr for tr in rader if "brev.pdf" in tr.get_text()][0]
    assert "Texten kan sökas" in pdf.get_text() and "inte sökas" not in pdf.get_text()
    # Två steg: lägg till och granska. Inget steg för att lägga i ärende (beslut 2026-10-10).
    assert not soup.select_one('form[hx-post="/api/skapa/ordna"]') and not soup.select_one("#steg3")
    assert [li.select_one(".fasflode-namn").contents[0].strip() for li in soup.select("ol.steg li")] == ["Lägg till", "Granska"]


def test_samma_fil_tva_ganger_blir_en_handling(env):
    client, db = env
    logga_in(client, "ADMIN")
    fil = ("protokoll.txt", "Protokoll elevrådet".encode(), "text/plain")
    forsta = _ladda(client, [fil]).json()["nya"][0]
    r = _ladda(client, [fil, ("annan.txt", b"Annat innehall", "text/plain")])
    assert r.status_code == 200
    assert r.json()["fanns"] == [forsta] and len(r.json()["nya"]) == 1
    soup = BeautifulSoup(client.get(r.headers["HX-Redirect"], follow_redirects=False).text, "html.parser")
    assert soup.find("a", href=f"/handlingar/{forsta}") and "fanns redan" in soup.get_text()


def test_upprattad_handling(env):
    client, db = env
    logga_in(client, "ADMIN")
    r = _ladda(client, [("kvalitetsrapport.txt", b"Kvalitetsrapport 2027", "text/plain")], riktning="UPPRATTAD",
               datum="2026-02-01")
    hid = r.json()["nya"][0]
    h = _db(db).execute("SELECT riktning, upprattad_at, inkom_at, kanal FROM handling WHERE id = ?", (hid,)).fetchone()
    assert h["riktning"] == "UPPRATTAD" and h["upprattad_at"].startswith("2026-02-01") and not h["inkom_at"]
    assert h["kanal"] == "EGEN"


def test_felaktiga_val_stoppas(env):
    client, _ = env
    logga_in(client, "ADMIN")
    fil = [("a.txt", b"hej hej", "text/plain")]
    assert _ladda(client, fil, riktning="").status_code == 400
    assert _ladda(client, fil, kanal="FAX").status_code == 400
    assert _ladda(client, fil, datum="2999-01-01").status_code == 400
    assert _ladda(client, fil, datum="15/1").status_code == 400
    assert _ladda(client, []).status_code == 400
    assert _ladda(client, [("tom.txt", b"", "text/plain")]).status_code == 400


def test_tjansteanteckning_blir_upprattad_och_sokbar(env):
    client, db = env
    logga_in(client, "ADMIN")
    aid = _db(db).execute("SELECT MIN(id) FROM arende WHERE status != 'AVSLUTAD'").fetchone()[0]
    r = client.post("/api/skapa/anteckning", data={
        "typ": "TELEFON", "rubrik": "Samtal med vårdnadshavare om skolskjuts", "datum": "2026-03-02",
        "med_vem": "vårdnadshavare", "text": "Bussen kommer för sent varje måndag.", "arende_id": str(aid)},
        headers=_h(client), follow_redirects=False)
    assert r.status_code == 200, r.text
    hid = r.json()["handling_id"]
    c = _db(db)
    h = c.execute("SELECT riktning, beskrivning, arende_id, upprattad_at FROM handling WHERE id = ?", (hid,)).fetchone()
    assert h["riktning"] == "UPPRATTAD" and h["arende_id"] == aid and h["upprattad_at"].startswith("2026-03-02")
    assert h["beskrivning"] == "Samtal med vårdnadshavare om skolskjuts"
    assert c.execute("SELECT rowid FROM fts_handling WHERE fts_handling MATCH 'måndag'").fetchone()[0] == hid
    text = " ".join(c.execute("SELECT extraherad_text FROM fil WHERE handling_id = ?", (hid,)).fetchone()[0].split())
    assert "Bussen kommer för sent" in text and "Rita" in text  # vem som antecknade
    # Rubriken får inte avslöja personnummer.
    r = client.post("/api/skapa/anteckning", data={"typ": "TELEFON", "rubrik": "Samtal 20150101-1234", "text": "x"},
                    headers=_h(client), follow_redirects=False)
    assert r.status_code == 400 and "personnummer" in r.json()["detail"]
    # P2-IMP-06: process kan väljas frivilligt vid registrering av tjänsteanteckning.
    r_p = client.post("/api/skapa/anteckning", data={
        "typ": "MOTE", "rubrik": "Möte med vårdnadshavare", "datum": "2026-03-03",
        "text": "Kort anteckning.", "process_kod": "3.1"}, headers=_h(client), follow_redirects=False)
    assert r_p.status_code == 200, r_p.text
    hid_p = r_p.json()["handling_id"]
    row_p = c.execute("SELECT process_kod, bevaras_till FROM handling WHERE id = ?", (hid_p,)).fetchone()
    from diarium.service import berakna_bevaras_till
    assert row_p["process_kod"] == "3.1" and row_p["bevaras_till"] == berakna_bevaras_till(c, "3.1", "2026-03-03T12:00:00")
    r_fel = client.post("/api/skapa/anteckning", data={
        "typ": "MOTE", "rubrik": "Ogiltig process", "datum": "2026-03-03",
        "text": "Test.", "process_kod": "99.9"}, headers=_h(client), follow_redirects=False)
    assert r_fel.status_code == 400 and r_fel.headers.get("X-Fel-Falt") == "process_kod"


def test_skapa_lagger_inte_i_arende_och_begaran_bara_pa_handlingen(env):
    """Skapa: bara lägg till och granska. Ärende väljs på ärendesidan eller via begäran (beslut 2026-10-10).
    Knappen Det är en begäran finns på handlingen, bara för inkomna handlingar som inte redan är en begäran."""
    client, db = env
    logga_in(client, "ADMIN")
    nya = _ladda(client, [("a.txt", b"Anmalan del ett", "text/plain")]).json()["nya"]
    s = BeautifulSoup(client.get(f"/skapa?nya={nya[0]}").text, "html.parser")
    assert "Det är en begäran" not in s.get_text() and not s.select_one("#nya-handlingar input[type=checkbox]")
    assert s.select_one('a.knapp[href="/"]').get_text(strip=True) == "Granska senare"
    assert client.post("/api/skapa/ordna", data={"handling_ids": [str(nya[0])], "ny_rubrik": "X"},
                       headers=_h(client), follow_redirects=False).status_code in (404, 405)
    h = BeautifulSoup(client.get(f"/handlingar/{nya[0]}").text, "html.parser")
    assert h.select_one('button[aria-controls="starta-begaran"]').get_text(strip=True) == "Det är en begäran"
    assert not h.select_one('[aria-controls="koppla-arende"]')
    upp = _ladda(client, [("p.txt", b"Protokoll", "text/plain")], riktning="UPPRATTAD").json()["nya"]
    h = BeautifulSoup(client.get(f"/handlingar/{upp[0]}").text, "html.parser")
    assert not h.select_one('[aria-controls="starta-begaran"]')


def test_kallor_visas_under_installningar_utan_kommer_senare(env):
    """Ändrat medvetet (docs/plan/2026-11-14_skapa.md, D, beslut av användaren 2026-11-14): förut stod tabellen på
    Skapa med fyra rader "Kommer senare". Nu står den under Inställningar och visar bara vägar som finns."""
    client, _ = env
    logga_in(client, "ADMIN")
    skapa_sida = BeautifulSoup(client.get("/skapa", follow_redirects=False).text, "html.parser")
    assert skapa_sida.select_one("#kallor") is None
    assert skapa_sida.select_one('a[href="/installningar#kallor"]').get_text(strip=True) == "Alla vägar in"
    t = BeautifulSoup(client.get("/installningar").text, "html.parser").select_one("#kallor").get_text()
    for namn in ("Uppladdning i Skapa", "E-post", "Inlämningsmappar"):  # skannermappen heter Inlämningsmappar sedan 2026-10-10
        assert namn in t, namn
    for namn in ("Google Drive", "Google Chat", "InfoMentor", "Nextcloud", "Kommer senare"):
        assert namn not in t, namn
    assert "Aktiv" in t


def test_ocr_text_blir_sokbar_och_markeras(env):
    """Text som AI-stödet har läst ur en skannad sida syns som maskinläst, och handlingen blir sökbar."""
    import os
    import pymupdf as fitz
    from diarium import ocr
    from diarium.store import Store
    client, db = env
    logga_in(client, "ADMIN")
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 60, 30), False)
    r = client.post("/api/skapa/filer", files=[("filer", ("skanning.png", pix.tobytes("png"), "image/png"))],
                    data={"riktning": "INKOMMEN", "kanal": "BREV"}, headers=_h(client), follow_redirects=False)
    assert r.status_code == 200
    hid = r.json()["nya"][0]
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    fil_id = c.execute("SELECT id FROM fil WHERE handling_id = ?", (hid,)).fetchone()[0]
    assert "AI-stödet läser texten" in client.get(f"/skapa?nya={hid}").text
    ocr.spara(c, Store(os.environ["DIARIUM_STORE"]), fil_id, "Anmälan om krossad ruta i gympasalen")
    assert "Texten kan sökas" in client.get(f"/skapa?nya={hid}").text
    sida = client.get(f"/handlingar/{hid}").text
    assert "maskinläst, kan innehålla fel" in sida and "skanning.png.txt" not in sida
    assert f"/handlingar/{hid}" in client.get("/sok", params={"q": "gympasalen"}).text
