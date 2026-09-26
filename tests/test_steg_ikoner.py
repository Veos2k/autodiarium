"""Gate (senior): stegraden på handlingar och ärenden, egna ikoner och chattknappen."""
import re
import sqlite3

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in  # noqa: F401

EMOJI = re.compile("[\U0001F000-\U0001FFFF\u2600-\u27BF\u2B00-\u2BFF]")


def _soup(client, url):
    r = client.get(url, follow_redirects=False)
    assert r.status_code == 200, (url, r.status_code)
    return BeautifulSoup(r.text, "html.parser")


def _aktivt_steg(soup):
    li = soup.select('ol.steg li[aria-current="step"]')
    return li[0].get_text(" ", strip=True) if li else None


def test_handling_visar_steg(env):
    client, db = env
    logga_in(client, "ADMIN")
    c = sqlite3.connect(db)
    ogranskad = c.execute("SELECT MIN(id) FROM handling WHERE granskad_av IS NULL").fetchone()[0]
    assert _aktivt_steg(_soup(client, f"/handlingar/{ogranskad}")) == "Kontrollera"
    rad = c.execute("SELECT id, arende_id FROM handling WHERE granskad_av IS NOT NULL LIMIT 1").fetchone()
    if rad:
        steg = _aktivt_steg(_soup(client, f"/handlingar/{rad[0]}"))
        assert steg == (None if rad[1] else "Ordna i ärende"), steg


def test_arende_med_begaran_har_samma_steg_som_begaran(env):
    client, db = env
    logga_in(client, "ADMIN")
    c = sqlite3.connect(db)
    rader = c.execute("SELECT id, arende_id FROM begaran WHERE arende_id IS NOT NULL").fetchall()
    assert rader
    for bid, aid in rader:
        pa_begaran = _aktivt_steg(_soup(client, f"/begaran/{bid}"))
        pa_arendet = _aktivt_steg(_soup(client, f"/arenden/{aid}"))
        assert pa_begaran == pa_arendet, (bid, pa_begaran, pa_arendet)


def test_egna_ikoner_inga_emoji_i_menyn_och_chatten(env):
    client, _ = env
    logga_in(client, "ADMIN")
    soup = _soup(client, "/")
    header = soup.select_one("header")
    assert not EMOJI.search(header.get_text()), header.get_text()
    for href in ("/hjalp", "/installningar", "/loggut"):
        a = header.find("a", href=href)
        assert a is not None and a.find("svg") is not None, href
        assert a.select_one(".dold").get_text(strip=True), href
    summary = soup.select_one("details#chatt > summary")
    assert summary.get_text(" ", strip=True) == "Fråga AI"
    assert summary.find("svg") is not None
    assert not EMOJI.search(soup.select_one("#chatt").get_text())


def test_idag_har_ingen_skapa_knapp(env):
    client, _ = env
    logga_in(client, "ADMIN")
    soup = _soup(client, "/")
    assert not soup.select("main a.knapp[href='/skapa']")
