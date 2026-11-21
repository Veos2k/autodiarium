"""Tester för WCAG-kontrast, tillgänglighet och UI/UX-förbättringar (PR #8)."""
import sqlite3

from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

from test_ui_flows import env, logga_in, rader  # noqa: F401


def test_diagram_aria_och_ring_total_med_ovrigt():
    """SVG-diagram ska ha aria-labelledby, WCAG-säker palett (ej #F0E442/#000000) och ring() ska räkna alla poster."""
    from diarium import diagram

    assert "#F0E442" not in diagram.OKABE_ITO
    assert "#000000" not in diagram.OKABE_ITO

    svg = diagram.stapel([("A", [2, 3])], ["jan", "feb"], "Testdiagram")
    assert 'aria-labelledby="' in svg and 'aria-describedby="' in svg

    # 8 delar -> 5 största + Övrigt, med totalen = summan av alla 8 (= 36, inte 21)
    delar = [(f"Del {i}", i) for i in range(1, 9)]
    ring_svg = diagram.ring(delar, "Ringtest")
    assert ">36<" in ring_svg
    assert "Övrigt" in ring_svg


def test_inlogg_lank_till_oppet_styrs_av_portal_installning(env):
    """Länken till /oppet på /inlogg ska bara visas när det öppna diariet (portal='pa') är aktiverat."""
    client, db = env
    anonym = TestClient(client.app)

    # Av som standard
    assert 'href="/oppet"' not in anonym.get("/inlogg").text

    c = sqlite3.connect(db)
    with c:
        c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('portal', 'pa')")
    c.close()

    assert 'href="/oppet"' in anonym.get("/inlogg").text


def test_ogranskad_handling_visar_forhandsvisning_bredvid_formularet(env):
    """Registratorn ska se filens förhandsvisning bredvid formuläret även innan handlingen är granskad."""
    client, db = env
    hid = rader(
        db,
        "SELECT h.id FROM handling h JOIN fil f ON f.handling_id = h.id "
        "WHERE h.gallrad_at IS NULL AND h.makulerad_at IS NULL LIMIT 1",
    )
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE handling SET granskad_av = NULL, granskad_at = NULL WHERE id = ?", (hid,))
    c.close()

    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser")
    assert s.select_one("form") is not None
    assert s.select_one(".forhand-ram") is not None


def test_huvudman_statistik_har_siffertabeller_och_beslut_ingen_lank_i_summary(env):
    """Styrelsens statistik ska ha 'Visa siffrorna'-tabeller och beslut.html får inte ha <a> inuti <summary>."""
    client, db = env
    logga_in(client, "HUVUDMAN")
    s = BeautifulSoup(client.get("/huvudman/statistik").text, "html.parser")
    assert len(s.select("details.stat-siffror")) >= 5

    logga_in(client, "BESLUTSFATTARE")
    bid = rader(db, "SELECT id FROM begaran ORDER BY id LIMIT 1")
    sb = BeautifulSoup(client.get(f"/beslut?begaran={bid}").text, "html.parser")
    for summary in sb.select("details.handling > summary"):
        assert not summary.select("a"), "interaktiv länk inuti <summary> bryter tangentbords-/skärmläsarsemantik"


def test_morkt_tema_css_satter_on_fas_och_idag_har_genvagslankar(env):
    """Mörka teman ska definiera --on-fas i /tema.css och Idag ska alltid ge åtkomst till kalendarium/tjanst."""
    client, _db = env
    r = client.get("/tema.css?tema=rymden")
    assert r.status_code == 200
    assert "--on-fas:" in r.text

    logga_in(client, "ADMIN")
    html = client.get("/").text
    for vag in ("/kalendarium", "/gallring", "/inlamningar", "/tjanst"):
        assert f'href="{vag}"' in html, vag
