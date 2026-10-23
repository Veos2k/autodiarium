"""Gate (senior): sökningen hittar handlingar på allt en människa kan tänkas skriva, och listan går att sortera.

Taggväljaren visar alla taggar grupperade, och e-post visas avkodad (inte som quoted-printable).
"""
import csv
import io
import re
import sqlite3

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401


def traffar(client, url):
    r = client.get(url, follow_redirects=False)
    assert r.status_code == 200, (url, r.status_code, r.text[:300])
    soup = BeautifulSoup(r.text, "html.parser")
    # Numret i listan är diarienumret (2026-0000-00017). Id:t står i länken.
    return [int(a["href"].rsplit("/", 1)[1].split("?")[0]) for a in soup.select("table.traffar tbody tr td:first-child > a")], soup


def test_sok_pa_nummer_arendenummer_datum_och_lagrum(env):
    client, db = env
    logga_in(client, "ADMIN")
    hid = rader(db, "SELECT id FROM handling WHERE beskrivning LIKE 'Tillbudsrapport%'")
    ids, _ = traffar(client, f"/sok?q={hid}")
    assert ids[0] == hid, "handlingsnumret ska ge träff, först i listan"
    ar = rader(db, "SELECT a.arende_nr FROM handling h JOIN arende a ON a.id = h.arende_id LIMIT 1")
    ids, _ = traffar(client, f"/sok?q={ar}")
    assert ids and all(rader(db, f"SELECT a.arende_nr FROM handling h LEFT JOIN arende a ON a.id = h.arende_id WHERE h.id = {i}") == ar
                       for i in ids if i != int(ar[-1])), "diarienumret ska ge ärendets handlingar"
    c = sqlite3.connect(db)
    iso = c.execute("SELECT COALESCE(inkom_at, upprattad_at) FROM handling WHERE id = ?", (hid,)).fetchone()[0]
    c.close()
    ids, _ = traffar(client, "/sok?q=" + iso[:10])
    assert hid in ids, "datumet ska ge träff"
    # "OSL 23:2", inte bara "23:2": klockslaget kan också innehålla 23:2 (testet föll mellan 23.20 och 23.29).
    ids, _ = traffar(client, "/sok?q=OSL+23:2")
    assert ids and all("23:2" in (rader(db, f"SELECT sekretess_lagrum FROM handling WHERE id = {i}") or "") for i in ids)


def test_sok_i_dokumentets_text_med_avkodade_bokstaver(env):
    client, db = env
    logga_in(client, "ADMIN")
    c = sqlite3.connect(db)
    hid, text = c.execute("SELECT handling_id, extraherad_text FROM fil WHERE extraherad_text != '' "
                          "AND handling_id IS NOT NULL ORDER BY id LIMIT 1").fetchone()
    c.close()
    assert "=C3" not in text and "=\n" not in text, "texten ska vara avkodad"
    ord_ = [w for w in re.findall(r"\w{7,}", text)
            if w.lower() not in (rader(db, f"SELECT beskrivning FROM handling WHERE id = {hid}") or "").lower()]
    assert ord_, text
    ids, soup = traffar(client, "/sok?q=" + ord_[0])
    assert hid in ids, "ett ord som bara finns i dokumentet ska ge träff"
    assert soup.select_one("p.utdrag mark"), "träffen ska visa ett utdrag med ordet markerat"


def test_sokstandard_eller_plus_minus_fras_och_parenteser(env):
    # Sökstandard (användaren 2026-10-08): flera ord = något av dem, flest träffar först. +ord måste finnas,
    # -ord får inte finnas, "fras", OCH/ELLER och parenteser.
    client, db = env
    logga_in(client, "ADMIN")
    alla, _ = traffar(client, "/sok?q=kränkande")
    assert len(alla) >= 2
    anm, _ = traffar(client, "/sok?q=anmälan")
    eller, _ = traffar(client, "/sok?q=kränkande anmälan")
    assert set(eller) == set(alla) | set(anm)
    bada, _ = traffar(client, "/sok?q=kränkande OCH anmälan")
    assert bada and set(bada) < set(alla) and set(bada) <= set(anm)
    assert eller[:len(bada)] == bada or set(eller[:len(bada)]) == set(bada), "de som har båda orden kommer först"
    assert set(traffar(client, "/sok?q=%2Bkränkande %2Banmälan")[0]) == set(bada)
    assert set(traffar(client, "/sok?q=%2Bkränkande anmälan")[0]) == set(alla), "+ord krävs, andra ord bara ordnar"
    ids2, _ = traffar(client, "/sok?q=kränkande -anmälan")
    assert ids2 and not set(bada) & set(ids2) and set(ids2) | set(bada) == set(alla)
    assert set(traffar(client, "/sok?q=kränkande OCH (anmälan ELLER xyzzy)")[0]) == set(bada)
    assert set(traffar(client, "/sok?q=(kränkande")[0]) == set(alla), "en ensam parentes ger inget fel"
    ids3, _ = traffar(client, '/sok?q="behandling kränkande"')
    assert ids3 == [], "en fras ska sökas i den ordningen"


def test_filter_och_sortering(env):
    client, db = env
    logga_in(client, "ADMIN")
    ids, _ = traffar(client, "/sok?granskning=ogranskad")
    assert ids and all(rader(db, f"SELECT granskad_av FROM handling WHERE id = {i}") is None for i in ids)
    ids, _ = traffar(client, "/sok?sekretess=med")
    assert ids and all(rader(db, f"SELECT sekretess_lagrum FROM handling WHERE id = {i}") not in (None, "[]") for i in ids)
    ids, soup = traffar(client, "/sok?sort=nr&ordning=stigande")
    assert ids == sorted(ids) and len(ids) == rader(db, "SELECT COUNT(*) FROM handling WHERE gallrad_at IS NULL")
    th = soup.select_one('th[aria-sort] a')
    assert th and "Nr" in th.get_text()
    ids2, _ = traffar(client, th["href"])
    assert ids2 == sorted(ids, reverse=True), "ett klick till på rubriken vänder ordningen"
    for kol in ("datum", "beskrivning", "avsandare", "process", "sekretess", "status"):
        assert traffar(client, f"/sok?sort={kol}")[0], kol
    tagg = rader(db, "SELECT tagg_id FROM handling_tagg GROUP BY tagg_id ORDER BY COUNT(*) DESC LIMIT 1")
    ids, _ = traffar(client, f"/sok?tagg={tagg}")
    assert ids and len(ids) == rader(db, f"SELECT COUNT(*) FROM handling_tagg WHERE tagg_id = {tagg}")


def test_csv_export_har_samma_traffar(env):
    client, db = env
    logga_in(client, "ADMIN")
    ids, soup = traffar(client, "/sok?q=kränkande")
    href = [a["href"] for a in soup.find_all("a", href=True) if a["href"].startswith("/sok.csv")][0]
    r = client.get(href)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    rad = list(csv.reader(io.StringIO(r.text.lstrip("\ufeff")), delimiter=";"))
    assert rad[0][0] == "Diarienummer" and sorted(int(x[0][-5:]) for x in rad[1:]) == sorted(
        rader(db, f"SELECT CAST(substr(lopnr, 6) AS INTEGER) FROM handling WHERE id = {i}") for i in ids)
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE atgard = 'EXPORT' AND kanal = 'sok.csv'") == 1


def test_taggvaljaren_visar_alla_taggar_grupperade(env):
    client, db = env
    logga_in(client, "ADMIN")
    hid = rader(db, "SELECT id FROM handling ORDER BY id LIMIT 1")
    soup = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser")
    val = soup.select_one("form#uppgifter [data-taggval]")
    assert val is not None and val.select_one("input.taggval-sok") and val.select_one("details.taggval-meny")
    rutor = val.select("input[type=checkbox][name=taggar]")
    godk = rader(db, "SELECT COUNT(*) FROM tagg WHERE godkand = 1")
    assert len(rutor) >= godk, "alla godkända taggar ska gå att välja"
    grupper = [l.get_text(strip=True) for l in val.select("fieldset legend")]
    assert len(grupper) >= 9 and "Dokumenttyp" in grupper
    assert all(r.get("data-namn") for r in rutor)
    assert not soup.find("datalist"), "datalist matchar inte exakt; filtret sköts av app.js"
    js = client.get("/static/app.js").text
    assert "indexOf(q)" in js, "filtret ska vara exakt delsträng (mellanslag räknas)"


def test_epost_visas_avkodad_och_originalet_finns_kvar(env):
    client, db = env
    logga_in(client, "ADMIN")
    fid = rader(db, "SELECT id FROM fil WHERE mime = 'application/eml' ORDER BY id LIMIT 1")
    r = client.get(f"/filer/{fid}")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    t = BeautifulSoup(r.text, "html.parser").select_one(".epost-text").get_text()
    assert t.strip() and "=C3" not in t and "=\n" not in t
    o = client.get(f"/filer/{fid}?original=1")
    assert o.status_code == 200 and "attachment" in o.headers["content-disposition"]


def test_quoted_printable_avkodas_i_visning_och_sokning(env, tmp_path):
    client, db = env
    logga_in(client, "ADMIN")
    import os
    from diarium.db import connect
    from diarium.intake import ingest
    from diarium.store import Store
    eml = (b"From: Kalle <kalle@example.se>\r\nTo: skolan@example.se\r\nSubject: =?utf-8?q?Fr=C3=A5ga?=\r\n"
           b"Message-ID: <qp-1@example.se>\r\nMIME-Version: 1.0\r\n"
           b"Content-Type: text/plain; charset=utf-8\r\nContent-Transfer-Encoding: quoted-printable\r\n\r\n"
           b"Min son kl=C3=A4mde fingret och jag blev i=\r\nnformerad f=C3=B6rst i dag.\r\n")
    conn = connect(db)
    hid = ingest(conn, Store(os.environ["DIARIUM_STORE"]), eml, "fraga.eml", "application/eml")
    conn.close()
    ids, _ = traffar(client, "/sok?q=klämde")
    assert hid in ids
    ids, _ = traffar(client, "/sok?q=informerad först")
    assert hid in ids
    fid = rader(db, f"SELECT id FROM fil WHERE handling_id = {hid} AND roll = 'ORIGINAL'")
    t = BeautifulSoup(client.get(f"/filer/{fid}").text, "html.parser")
    assert "klämde" in t.select_one(".epost-text").get_text() and "informerad först" in t.get_text()
    assert "Fråga" in t.get_text() and "=C3" not in t.get_text()


def test_aldre_uppladdad_pdf_blir_sokbar(env):
    """Uppladdningar från före sökningen saknar sparad text. Texten läses ur filen när indexet byggs om."""
    client, db = env
    logga_in(client, "ADMIN")
    import os
    import pymupdf
    from diarium.db import connect
    from diarium.store import Store
    doc = pymupdf.open(); doc.new_page().insert_text((72, 72), "Protokollet nämner ventilationsaggregatet"); pdf = doc.tobytes()
    conn = connect(db)
    with conn:
        conn.execute("INSERT INTO handling (riktning, allman_status, kanal, inkom_at, beskrivning) "
                     "VALUES ('INKOMMEN', 'ALLMAN', 'UPLOAD', '2027-03-02T10:00:00+01:00', 'Gammal uppladdning')")
        hid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        sha = Store(os.environ["DIARIUM_STORE"]).write(pdf)
        conn.execute("INSERT INTO fil (handling_id, sha256, mime, storlek, ursprungsnamn, roll, skapad_at) "
                     "VALUES (?, ?, 'application/pdf', ?, 'gammal.pdf', 'ORIGINAL', '2027-03-02')", (hid, sha, len(pdf)))
        conn.execute("DELETE FROM installning WHERE nyckel = 'fts_version'")
    conn.close()
    # Ombyggnaden körs en gång per process (db._KLARA, mätningen 2026-10-23): låtsas att servern startar om.
    from diarium import db as dbmod
    dbmod._KLARA.clear()
    connect(db).close()  # ombyggnaden körs när databasen öppnas
    ids, soup = traffar(client, "/sok?q=ventilationsaggregatet")
    assert ids == [hid]
    assert "ventilationsaggregatet" in soup.select_one("p.utdrag mark").get_text()


def test_mejl_med_bara_html_blir_lasbart_och_sokbart(env):
    client, db = env
    logga_in(client, "ADMIN")
    import os
    from diarium.db import connect
    from diarium.intake import ingest
    from diarium.store import Store
    eml = (b"From: a@example.se\r\nSubject: Hej\r\nMessage-ID: <html-1@example.se>\r\nMIME-Version: 1.0\r\n"
           b"Content-Type: text/html; charset=utf-8\r\nContent-Transfer-Encoding: quoted-printable\r\n\r\n"
           b"<p>Fr=C3=A5ga om <b>l=C3=A4xhj=C3=A4lp</b></p><style>p{}</style>\r\n")
    conn = connect(db)
    hid = ingest(conn, Store(os.environ["DIARIUM_STORE"]), eml, "HTML.EML", "message/rfc822")
    conn.close()
    ids, _ = traffar(client, "/sok?q=läxhjälp")
    assert hid in ids
    fid = rader(db, f"SELECT id FROM fil WHERE handling_id = {hid} AND roll = 'ORIGINAL'")
    t = BeautifulSoup(client.get(f"/filer/{fid}").text, "html.parser").select_one(".epost-text").get_text()
    assert "Fråga om läxhjälp" in t and "<" not in t and "p{}" not in t


def test_tolkningen_av_sokfragan():
    from diarium.soklista import parse, positiva_termer
    assert positiva_termer(parse("kränkning OCH (4B ELLER 5A) -utkast")) == ["kränkning", "4b", "5a"]
    assert parse("OSL 23:2") == {"term": "osl 23:2"}, "ett lagrum är en term"
    assert parse('"abc') == {"term": "abc"} and parse("a)") == {"term": "a"} and parse("") is None
    assert parse("+a b -c") == {"grupp": [("+", {"term": "a"}), ("", {"term": "b"}), ("-", {"term": "c"})]}
