"""Gate (senior): sökningen hittar handlingar på allt en människa kan tänkas skriva, listan går att sortera,
N+1-skyddet gäller, långa listor har tak, makulerade hittas utan text, och e-post avkodas.

Samlar även de mindre söktesterna från tidigare separata filer (test_sok_fragor, test_sok_tak, test_makulerad_sok).
"""
import csv
import io
import os
import re
import sqlite3

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401


def traffar(client, url):
    r = client.get(url, follow_redirects=False)
    assert r.status_code == 200, (url, r.status_code, r.text[:300])
    soup = BeautifulSoup(r.text, "html.parser")
    return [int(a["href"].rsplit("/", 1)[1].split("?")[0]) for a in soup.select("table.traffar tbody tr td:first-child > a")], soup


def test_sok_nummer_text_operatorer_filter_sortering_csv_taggvaljare_och_epost(env, monkeypatch):
    """Samlar alla läsande sök-, filter-, sorterings-, CSV-, taggväljar-, N+1- och e-postkontroller på en bas."""
    from diarium import soklista
    client, db = env
    logga_in(client, "ADMIN")

    # Nummer, ärendenummer, datum, lagrum.
    hid = rader(db, "SELECT id FROM handling WHERE beskrivning LIKE 'Tillbudsrapport%'")
    ids, _ = traffar(client, f"/sok?q={hid}")
    assert ids[0] == hid
    ar = rader(db, "SELECT a.arende_nr FROM handling h JOIN arende a ON a.id = h.arende_id LIMIT 1")
    ids, _ = traffar(client, f"/sok?q={ar}")
    assert ids and all(rader(db, f"SELECT a.arende_nr FROM handling h LEFT JOIN arende a ON a.id = h.arende_id WHERE h.id = {i}") == ar
                       for i in ids if i != int(ar[-1]))
    c = sqlite3.connect(db)
    iso = c.execute("SELECT COALESCE(inkom_at, upprattad_at) FROM handling WHERE id = ?", (hid,)).fetchone()[0]
    hid_txt, text = c.execute("SELECT handling_id, extraherad_text FROM fil WHERE extraherad_text != '' "
                              "AND handling_id IS NOT NULL ORDER BY id LIMIT 1").fetchone()
    c.close()
    assert hid in traffar(client, "/sok?q=" + iso[:10])[0]
    ids_osl, _ = traffar(client, "/sok?q=OSL+23:2")
    assert ids_osl and all("23:2" in (rader(db, f"SELECT sekretess_lagrum FROM handling WHERE id = {i}") or "") for i in ids_osl)

    # Dokumentets text med avkodade bokstäver + markerat utdrag.
    assert "=C3" not in text and "=\n" not in text
    ord_ = [w for w in re.findall(r"\w{7,}", text)
            if w.lower() not in (rader(db, f"SELECT beskrivning FROM handling WHERE id = {hid_txt}") or "").lower()]
    assert ord_, text
    ids_d, soup_d = traffar(client, "/sok?q=" + ord_[0])
    assert hid_txt in ids_d and soup_d.select_one("p.utdrag mark")

    # Sökstandard: ELLER, OCH, +ord, -ord, parenteser, fras.
    alla, _ = traffar(client, "/sok?q=kränkande")
    assert len(alla) >= 2
    anm, _ = traffar(client, "/sok?q=anmälan")
    eller, _ = traffar(client, "/sok?q=kränkande anmälan")
    assert set(eller) == set(alla) | set(anm)
    bada, _ = traffar(client, "/sok?q=kränkande OCH anmälan")
    assert bada and set(bada) < set(alla) and set(bada) <= set(anm)
    assert eller[:len(bada)] == bada or set(eller[:len(bada)]) == set(bada)
    assert set(traffar(client, "/sok?q=%2Bkränkande %2Banmälan")[0]) == set(bada)
    assert set(traffar(client, "/sok?q=%2Bkränkande anmälan")[0]) == set(alla)
    ids2, _ = traffar(client, "/sok?q=kränkande -anmälan")
    assert ids2 and not set(bada) & set(ids2) and set(ids2) | set(bada) == set(alla)
    assert set(traffar(client, "/sok?q=kränkande OCH (anmälan ELLER xyzzy)")[0]) == set(bada)
    assert set(traffar(client, "/sok?q=(kränkande")[0]) == set(alla)
    assert traffar(client, '/sok?q="behandling kränkande"')[0] == []

    # Filter, sortering och taggar.
    ids_o, _ = traffar(client, "/sok?granskning=ogranskad")
    assert ids_o and all(rader(db, f"SELECT granskad_av FROM handling WHERE id = {i}") is None for i in ids_o)
    ids_s, _ = traffar(client, "/sok?sekretess=med")
    assert ids_s and all(rader(db, f"SELECT sekretess_lagrum FROM handling WHERE id = {i}") not in (None, "[]") for i in ids_s)
    ids_nr, soup_nr = traffar(client, "/sok?sort=nr&ordning=stigande")
    assert ids_nr == sorted(ids_nr) and len(ids_nr) == rader(db, "SELECT COUNT(*) FROM handling WHERE gallrad_at IS NULL")
    th = soup_nr.select_one('th[aria-sort] a')
    assert th and "Nr" in th.get_text()
    assert traffar(client, th["href"])[0] == sorted(ids_nr, reverse=True)
    for kol in ("datum", "beskrivning", "avsandare", "process", "sekretess", "status"):
        assert traffar(client, f"/sok?sort={kol}")[0], kol
    tagg = rader(db, "SELECT tagg_id FROM handling_tagg GROUP BY tagg_id ORDER BY COUNT(*) DESC LIMIT 1")
    ids_t, _ = traffar(client, f"/sok?tagg={tagg}")
    assert ids_t and len(ids_t) == rader(db, f"SELECT COUNT(*) FROM handling_tagg WHERE tagg_id = {tagg}")

    # CSV-export har samma träffar och loggas.
    ids_k, soup_k = traffar(client, "/sok?q=kränkande")
    href = [a["href"] for a in soup_k.find_all("a", href=True) if a["href"].startswith("/sok.csv")][0]
    r_csv = client.get(href)
    assert r_csv.status_code == 200 and r_csv.headers["content-type"].startswith("text/csv")
    rad = list(csv.reader(io.StringIO(r_csv.text.lstrip("\ufeff")), delimiter=";"))
    assert rad[0][0] == "Diarienummer" and sorted(int(x[0][-5:]) for x in rad[1:]) == sorted(
        rader(db, f"SELECT CAST(substr(lopnr, 6) AS INTEGER) FROM handling WHERE id = {i}") for i in ids_k)
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE atgard = 'EXPORT' AND kanal = 'sok.csv'") == 1

    # Taggväljaren visar alla taggar grupperade.
    hid1 = rader(db, "SELECT id FROM handling ORDER BY id LIMIT 1")
    soup_h = BeautifulSoup(client.get(f"/handlingar/{hid1}").text, "html.parser")
    val = soup_h.select_one("form#uppgifter [data-taggval]")
    assert val is not None and val.select_one("input.taggval-sok") and val.select_one("details.taggval-meny")
    rutor = val.select("input[type=checkbox][name=taggar]")
    assert len(rutor) >= rader(db, "SELECT COUNT(*) FROM tagg WHERE godkand = 1")
    grupper = [l.get_text(strip=True) for l in val.select("fieldset legend")]
    assert len(grupper) >= 9 and "Dokumenttyp" in grupper and all(r.get("data-namn") for r in rutor)
    assert not soup_h.find("datalist") and "indexOf(q)" in client.get("/static/app.js").text

    # E-post avkodad och originalet nedladdningsbart.
    fid = rader(db, "SELECT id FROM fil WHERE mime = 'application/eml' ORDER BY id LIMIT 1")
    r_eml = client.get(f"/filer/{fid}")
    assert r_eml.status_code == 200 and r_eml.headers["content-type"].startswith("text/html")
    t_eml = BeautifulSoup(r_eml.text, "html.parser").select_one(".epost-text").get_text()
    assert t_eml.strip() and "=C3" not in t_eml and "=\n" not in t_eml
    o_eml = client.get(f"/filer/{fid}?original=1")
    assert o_eml.status_code == 200 and "attachment" in o_eml.headers["content-disposition"]

    # N+1-skydd: /sok gör inte en fråga per rad (tidigare test_sok_fragor.py).
    fragor = []
    forbered = soklista.forbered

    def raknande(conn):
        forbered(conn)
        conn.set_trace_callback(lambda s: fragor.append(s) if not s.startswith("--") else None)

    monkeypatch.setattr(soklista, "forbered", raknande)
    r_n1 = client.get("/sok?q=handling+OR+anm%C3%A4lan+OR+e")
    assert r_n1.status_code == 200
    rader_n1 = BeautifulSoup(r_n1.text, "html.parser").select("table.traffar tbody tr td:first-child > a")
    assert len(rader_n1) >= 10
    assert len(fragor) < len(rader_n1) and not [f for f in fragor if re.search(r"handling_id = \d+", f)]
    assert sum("ht.handling_id IN (" in f for f in fragor) == 1


def test_quoted_printable_och_html_mejl_avkodas_i_visning_och_sokning(env):
    client, db = env
    logga_in(client, "ADMIN")
    from diarium.db import connect
    from diarium.intake import ingest
    from diarium.store import Store

    eml_qp = (b"From: Kalle <kalle@example.se>\r\nTo: skolan@example.se\r\nSubject: =?utf-8?q?Fr=C3=A5ga?=\r\n"
              b"Message-ID: <qp-1@example.se>\r\nMIME-Version: 1.0\r\n"
              b"Content-Type: text/plain; charset=utf-8\r\nContent-Transfer-Encoding: quoted-printable\r\n\r\n"
              b"Min son kl=C3=A4mde fingret och jag blev i=\r\nnformerad f=C3=B6rst i dag.\r\n")
    eml_html = (b"From: a@example.se\r\nSubject: Hej\r\nMessage-ID: <html-1@example.se>\r\nMIME-Version: 1.0\r\n"
                b"Content-Type: text/html; charset=utf-8\r\nContent-Transfer-Encoding: quoted-printable\r\n\r\n"
                b"<p>Fr=C3=A5ga om <b>l=C3=A4xhj=C3=A4lp</b></p><style>p{}</style>\r\n")
    conn = connect(db)
    store = Store(os.environ["DIARIUM_STORE"])
    hid_qp = ingest(conn, store, eml_qp, "fraga.eml", "application/eml")
    hid_html = ingest(conn, store, eml_html, "HTML.EML", "message/rfc822")
    conn.close()

    assert hid_qp in traffar(client, "/sok?q=klämde")[0]
    assert hid_qp in traffar(client, "/sok?q=informerad först")[0]
    fid_qp = rader(db, f"SELECT id FROM fil WHERE handling_id = {hid_qp} AND roll = 'ORIGINAL'")
    t_qp = BeautifulSoup(client.get(f"/filer/{fid_qp}").text, "html.parser")
    assert "klämde" in t_qp.select_one(".epost-text").get_text() and "informerad först" in t_qp.get_text()
    assert "Fråga" in t_qp.get_text() and "=C3" not in t_qp.get_text()

    assert hid_html in traffar(client, "/sok?q=läxhjälp")[0]
    fid_html = rader(db, f"SELECT id FROM fil WHERE handling_id = {hid_html} AND roll = 'ORIGINAL'")
    t_html = BeautifulSoup(client.get(f"/filer/{fid_html}").text, "html.parser").select_one(".epost-text").get_text()
    assert "Fråga om läxhjälp" in t_html and "<" not in t_html and "p{}" not in t_html


def test_aldre_uppladdad_pdf_blir_sokbar(env):
    """Uppladdningar från före sökningen saknar sparad text. Texten läses ur filen när indexet byggs om."""
    client, db = env
    logga_in(client, "ADMIN")
    import pymupdf
    from diarium import db as dbmod
    from diarium.db import connect
    from diarium.store import Store

    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "Protokollet nämner ventilationsaggregatet")
    pdf = doc.tobytes()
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
    dbmod._KLARA.clear()
    connect(db).close()
    ids, soup = traffar(client, "/sok?q=ventilationsaggregatet")
    assert ids == [hid]
    assert "ventilationsaggregatet" in soup.select_one("p.utdrag mark").get_text()


def test_tak_for_listan(env):
    """Långa listor (tidigare test_sok_tak.py): autoladdning upp till 200 rader, tak vid 500 rader."""
    from test_sok_lang_lista import _fyll, _rader
    client, db = env
    logga_in(client, "ADMIN")
    _fyll(db, antal_h=620, antal_a=0)
    s = BeautifulSoup(client.get("/sok?visade=200").text, "html.parser")
    assert len(_rader(s)) == 200 and "revealed" not in s.select_one("tr.fler-rad button")["hx-trigger"]
    s5 = BeautifulSoup(client.get("/sok?visade=500").text, "html.parser")
    assert len(_rader(s5)) == 500
    stopp = s5.select_one("tr.fler-stopp")
    assert stopp and not s5.select_one("tr.fler-rad button") and "Lägg till ett ord eller ett filter" in stopp.get_text()
    assert stopp.select_one("a[href^='/sok.csv']")
    assert BeautifulSoup(client.get("/sok?q=Testhandling").text, "html.parser").select_one(".manga-traffar")


def test_makulerad_syns_i_sok_men_inte_innehallet(env, tmp_path, monkeypatch):
    """Makulerad felregistrering hittas på nummer/beskrivning men inte filtext; gallrad visas inte (tidigare test_makulerad_sok.py)."""
    from test_makulera import _h, _ny
    client, db = env
    monkeypatch.setenv("DIARIUM_GALLRINGSJOURNAL", str(tmp_path / "j.jsonl"))
    logga_in(client, "ADMIN")
    hid = _ny(client, "Hemligt innehåll om giraffhuset").json()["nya"][0]
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE handling SET beskrivning = 'Protokoll om zebrapassagen' WHERE id = ?", (hid,))
    assert f'href="/handlingar/{hid}"' in client.get("/sok", params={"q": "giraffhuset"}).text
    r = client.post(f"/api/handlingar/{hid}/makulera", data={"skal": "TEST", "text": "Provregistrering i testet."},
                    headers=_h(client), follow_redirects=False)
    assert r.status_code == 200, r.text
    sida = client.get("/sok", params={"q": "zebrapassagen"}).text
    assert f'href="/handlingar/{hid}"' in sida and ">Makulerad<" in sida and sida.count(">Makulerad<") == 1
    assert f'href="/handlingar/{hid}"' not in client.get("/sok", params={"q": "giraffhuset"}).text
    assert f'href="/handlingar/{hid}"' in client.get("/sok", params={"q": str(hid)}).text
    with c:
        c.execute("UPDATE handling SET gallrad_at = '2026-10-02T00:00:00', makulerad_at = NULL WHERE id = ?", (hid,))
    c.close()
    assert f'href="/handlingar/{hid}"' not in client.get("/sok", params={"q": "zebrapassagen"}).text


def test_tolkningen_av_sokfragan():
    from diarium.soklista import parse, positiva_termer
    assert positiva_termer(parse("kränkning OCH (4B ELLER 5A) -utkast")) == ["kränkning", "4b", "5a"]
    assert parse("OSL 23:2") == {"term": "osl 23:2"}
    assert parse('"abc') == {"term": "abc"} and parse("a)") == {"term": "a"} and parse("") is None
    assert parse("+a b -c") == {"grupp": [("+", {"term": "a"}), ("", {"term": "b"}), ("-", {"term": "c"})]}


def test_arenden_i_sok_skapa_kvitto_sparat_och_skala(env):
    """Ärendefliken på Sök, Skapa-kvitto, Spara-vid-ändring, sok_lista bortom sista sidan och tidszonssortering."""
    import pymupdf as fitz
    from diarium.db import connect
    from diarium.soklista import sok_lista
    client, db = env
    logga_in(client, "ADMIN")
    h = {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}

    # 1. Ärenden som egna poster på Sök + antal/statusfilter.
    assert [a.get_text(" ", strip=True).split()[0] for a in BeautifulSoup(client.get("/sok").text, "html.parser").select(".flikar a")] == ["Handlingar", "Ärenden"]
    assert len(BeautifulSoup(client.get("/sok?visa=arenden").text, "html.parser").select("table.arenden tbody tr")) == rader(db, "SELECT COUNT(*) FROM arende")
    nr = rader(db, "SELECT arende_nr FROM arende ORDER BY id LIMIT 1")
    assert [a.get_text(strip=True) for a in BeautifulSoup(client.get(f"/sok?visa=arenden&q={nr}").text, "html.parser").select("table.arenden tbody tr td:first-child a")] == [nr]
    assert len(BeautifulSoup(client.get("/sok?visa=arenden&status=AVSLUTAD").text, "html.parser").select("table.arenden tbody tr")) == rader(db, "SELECT COUNT(*) FROM arende WHERE status = 'AVSLUTAD'")

    # 2. Skapa visar när handlingen är registrerad; ärendesidan har data-spara-vid-andring + .sparlage.
    d = fitz.open(); d.new_page().insert_text((72, 72), "Protokoll")
    hid = client.post("/api/skapa/filer", data={"riktning": "UPPRATTAD"}, files=[("filer", ("p.pdf", d.tobytes(), "application/pdf"))],
                      headers=h, follow_redirects=False).json()["nya"][0]
    assert "Granska senare" in client.get(f"/skapa?nya={hid}").text and "registrerade i diariet" not in client.get(f"/skapa?nya={hid}").text
    client.post(f"/api/handlingar/{hid}?godkann=1", data={"beskrivning": "Protokoll – ledningsgruppen", "riktning": "UPPRATTAD",
                "allman_status": "ALLMAN", "process_kod": "9.9", "kanal": "EGEN", "datum": "2026-09-01T10:00"}, headers=h, follow_redirects=False)
    t_sk = client.get(f"/skapa?nya={hid}").text
    assert "Granska senare" not in t_sk and "De är registrerade i diariet" in t_sk
    aid = rader(db, "SELECT id FROM arende WHERE typ = 'ARENDE' ORDER BY id LIMIT 1")
    form = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser").select_one("#uppgifter form")
    assert form.has_attr("data-spara-vid-andring") and form.select_one(".sparlage")

    # 3. sok_lista: rätt antal bortom sista sidan och datumsortering över olika tidszoner.
    c = connect(db)
    try:
        alla, tom = sok_lista(c, {}), sok_lista(c, {}, sida=99)
        assert tom["rader"] == [] and tom["antal"] == alla["antal"] > 0 and all("_antal" in r for r in alla["rader"])
        a_id, b_id = [r[0] for r in c.execute("SELECT id FROM handling ORDER BY id LIMIT 2")]
        c.execute("UPDATE handling SET inkom_at = '2031-01-01T09:30:00+01:00' WHERE id = ?", (a_id,))
        c.execute("UPDATE handling SET inkom_at = '2031-01-01T08:00:00Z' WHERE id = ?", (b_id,))
        c.commit()
        assert [r["id"] for r in sok_lista(c, {"sort": "datum", "ordning": "fallande"})["rader"][:2]] == [a_id, b_id]
    finally:
        c.close()


def test_sokord_rensas_ur_svaret_till_personen(env):
    """utan_sokord rensar sökord från förslag, sparat svar och skicka-själv-panel men behåller ai_sokord internt."""
    from diarium.service import utan_sokord
    assert utan_sokord("diariet, både uppgifterna och dokumentens text (sökord: anders)") == "diariet, både uppgifterna och dokumentens text"
    assert utan_sokord("diariet (uppgifterna om handlingarna och texten i dem, sökord: Mikael Andersson, 7b)") == "diariet (uppgifterna om handlingarna och texten i dem)"
    assert utan_sokord("Vi har sökt i e-posten, Sökord: Kalle 8a. Vi hittade inget.") == "Vi har sökt i e-posten. Vi hittade inget."
    assert utan_sokord("Hej Anders Berg,") == "Hej Anders Berg," and utan_sokord(None) is None

    client, db = env
    h = {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}
    c = sqlite3.connect(db)
    bid = c.execute("SELECT b.id FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE a.typ = 'BEGARAN_GDPR' "
                    "AND b.status = 'NY' AND NOT EXISTS (SELECT 1 FROM begaran_handling bh WHERE bh.begaran_id = b.id) ORDER BY b.id").fetchone()[0]
    c.execute("UPDATE begaran SET kontroll_notering = ?, ai_sokord = ? WHERE id = ?",
              ("diariet, både uppgifterna och dokumentens text (sökord: Kalle Elevsson)", '["Kalle Elevsson"]', bid))
    c.commit()
    logga_in(client, "ADMIN")
    h = {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}
    s = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    falt, svar = s.find(attrs={"name": "sokta"}), s.find("textarea", attrs={"name": "svar"})
    assert falt and "Kalle" not in (falt.get("value") or falt.get_text()) and svar and "Kalle" not in svar.get_text()
    assert client.post(f"/api/begaran/{bid}/inga-handlingar", data={"sokta": "e-posten (sökord: Kalle Elevsson)",
                       "svar": "Vi har sökt i e-posten (sökord: Kalle Elevsson)."}, headers=h).status_code == 200
    assert client.post(f"/api/begaran/{bid}/skicka", data={"text": "Vi har sökt i e-posten, sökord: Kalle Elevsson."}, headers=h).status_code == 200
    hid = c.execute("SELECT svar_handling_id FROM begaran WHERE id = ?", (bid,)).fetchone()[0]
    sparat = c.execute("SELECT extraherad_text FROM fil WHERE handling_id = ?", (hid,)).fetchone()[0]
    assert "Kalle" not in sparat and "sökord" not in sparat.lower()
    panel = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser").select_one("#skicka-sjalv textarea")
    assert panel and "Kalle" not in panel.get_text()
    assert "Kalle" in (c.execute("SELECT ai_sokord FROM begaran WHERE id = ?", (bid,)).fetchone()[0] or "")
    c.close()


def test_sok_massatgarder_validering_och_roller(env):
    """P2-EXT-03: massverktyg på /sok bara för ADMIN/SYSADMIN, mass-process/arende/sekretess med loggning, validering och 403 för övriga roller."""
    from diarium.katalog import IHP
    client, db = env
    csrf = lambda: {"X-CSRF": client.cookies.get("csrf", ""), "HX-Request": "true"}

    for roll in ("ADMIN", "SYSADMIN"):
        logga_in(client, roll)
        s = BeautifulSoup(client.get("/sok").text, "html.parser")
        rad = s.find(id="massa-rad")
        assert rad and s.select("input.massa-check"), roll
        assert rad.select_one(".massa-topp") and rad.select_one(".massa-atgarder"), roll
    for roll in ("BESLUTSFATTARE", "REVISOR"):
        logga_in(client, roll)
        s = BeautifulSoup(client.get("/sok").text, "html.parser")
        assert s.find(id="massa-rad") is None and not s.select("input.massa-check"), roll

    c = sqlite3.connect(db)
    hids = [r[0] for r in c.execute("SELECT id FROM handling WHERE gallrad_at IS NULL AND makulerad_at IS NULL ORDER BY id LIMIT 2")]
    c.close()
    logga_in(client, "ADMIN")

    # Validering (tom lista, >50, ogiltig process_kod) -> 400 + X-Fel-Falt.
    for payload, falt in (({"handling_ids": [], "atgard": "process", "process_kod": "1.1"}, "handling_ids"),
                          ({"handling_ids": list(range(1, 55)), "atgard": "sekretess"}, "handling_ids"),
                          ({"handling_ids": hids[:1], "atgard": "process", "process_kod": "99.99"}, "process_kod")):
        r_f = client.post("/api/handlingar/massa", json=payload, headers=csrf())
        assert r_f.status_code == 400 and r_f.headers.get("X-Fel-Falt") == falt

    kod = next(iter(IHP))
    logg_fore = rader(db, "SELECT COUNT(*) FROM audit_logg WHERE kanal = 'massa'")
    r1 = client.post("/api/handlingar/massa", json={"handling_ids": hids, "atgard": "process", "process_kod": kod}, headers=csrf())
    assert r1.status_code == 200 and r1.json()["uppdaterade"] == 2
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE kanal = 'massa'") == logg_fore + 2
    aid = client.post("/api/arenden", data={"rubrik": "Masskopplingstest"}, headers=csrf()).json()["id"]
    r2 = client.post("/api/handlingar/massa", json={"handling_ids": hids, "atgard": "arende", "arende_id": aid}, headers=csrf())
    assert r2.status_code == 200 and r2.json()["uppdaterade"] == 2
    r3 = client.post("/api/handlingar/massa", json={"handling_ids": hids, "atgard": "sekretess"}, headers=csrf())
    assert r3.status_code == 200 and r3.json()["uppdaterade"] >= 1
    c = sqlite3.connect(db)
    for hid in hids:
        assert c.execute("SELECT process_kod, arende_id FROM handling WHERE id = ?", (hid,)).fetchone() == (kod, aid)
        assert c.execute("SELECT sekretess_ai_begard_at FROM handling WHERE id = ?", (hid,)).fetchone()[0] is not None
    c.close()

    for roll in ("BESLUTSFATTARE", "REVISOR", "EHT", "HUVUDMAN"):
        logga_in(client, roll)
        assert client.post("/api/handlingar/massa", json={"handling_ids": hids[:1], "atgard": "sekretess"}, headers=csrf()).status_code == 403
