"""Gate (senior): långa listor på Sök laddas en sida i taget (fråga från användaren 2026-09-28: tusentals
handlingar och ärenden efter ett år). Första sidan visar 50, nästa sida hämtas när man rullar ned, adressen säger
hur många som visas (så att Tillbaka visar lika många), och ärendelistan fungerar likadant."""
import sqlite3

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401


def _fyll(db, antal_h=130, antal_a=70):
    c = sqlite3.connect(db)
    with c:
        for i in range(antal_a):
            c.execute("INSERT INTO arende (arende_nr, rubrik, typ, status, oppnad_at) VALUES (?, ?, 'ARENDE', 'OPPEN', '2027-01-02T10:00:00+01:00')",
                      (f"2027-{8000 + i}", f"Testärende {i}"))
        for i in range(antal_h):
            c.execute("INSERT INTO handling (riktning, allman_status, inkom_at, beskrivning, granskad_av) "
                      "VALUES ('INKOMMEN', 'ALLMAN', ?, ?, 'Rita')", (f"2027-02-{1 + i % 28:02d}T10:00:00+01:00", f"Testhandling {i}"))
    c.close()


def _rader(soup):
    return soup.select("table.traffar tbody tr:not(.fler-rad)")


def test_handlingar_en_sida_i_taget(env):
    client, db = env
    logga_in(client, "ADMIN")
    _fyll(db)
    totalt = rader(db, "SELECT COUNT(*) FROM handling WHERE gallrad_at IS NULL")
    s = BeautifulSoup(client.get("/sok?sort=nr").text, "html.parser")
    assert len(_rader(s)) == 50
    fler = s.select_one("tr.fler-rad button")
    assert fler and "revealed" in fler["hx-trigger"] and "bara_rader=1" in fler["hx-get"] and "sida=2" in fler["hx-get"]
    assert f"Visar 50 av {totalt}" in s.select_one("tr.fler-rad").get_text()
    r = client.get(fler["hx-get"], headers={"HX-Request": "true"})
    frag = BeautifulSoup("<table><tbody>" + r.text + "</tbody></table>", "html.parser")
    assert len(frag.select("tbody tr:not(.fler-rad)")) == 50 and "<html" not in r.text
    assert "visade=100" in r.headers["HX-Replace-Url"]
    assert "sida=3" in frag.select_one("tr.fler-rad button")["hx-get"]
    # Tillbaka till listan: lika många rader som innan.
    s = BeautifulSoup(client.get("/sok?visade=100").text, "html.parser")
    assert len(_rader(s)) == 100 and "sida=3" in s.select_one("tr.fler-rad button")["hx-get"]


def test_arenden_en_sida_i_taget(env):
    client, db = env
    logga_in(client, "ADMIN")
    _fyll(db)
    totalt = rader(db, "SELECT COUNT(*) FROM arende")
    s = BeautifulSoup(client.get("/sok?visa=arenden").text, "html.parser")
    assert len(s.select("table.arenden tbody tr:not(.fler-rad)")) == 50
    assert str(totalt) in s.select_one("#resultat h2").get_text()
    fler = s.select_one("table.arenden tr.fler-rad button")
    r = client.get(fler["hx-get"], headers={"HX-Request": "true"})
    frag = BeautifulSoup("<table><tbody>" + r.text + "</tbody></table>", "html.parser")
    assert len(frag.select("tbody tr:not(.fler-rad)")) == totalt - 50
    assert not frag.select_one("tr.fler-rad button"), "sista sidan: inget mer att hämta"
