"""Idag: kalendariet och styrdokumenten i ett kort med listor, och rättelser utan rå JSON (användaren 2026-10-22:
"en del av Idag sidan är väldigt dåligt formaterad och behöver snyggas till och struktureras upp ordentligt")."""
import re

from bs4 import BeautifulSoup

from test_ai_forslag import _db
from test_ui_flows import env, logga_in  # noqa: F401


def test_planering_ar_en_tabell_med_nar_vad_och_vilka(env):
    client, db = env
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/").text, "html.parser")
    # Ändrat medvetet (användaren 2026-11-14, docs/plan/2026-11-14_utseende.md U6): kortet är en hopfälld <details>,
    # inte en <section>. Innehållet är detsamma.
    kort = s.select_one("details#planering")
    assert kort and kort.find("h2").get_text(strip=True) == "Kalendarium"
    rader = kort.select("#kalender-snart table tbody tr")
    assert 0 < len(rader) <= 8
    for tr in rader:
        nar = tr.select_one("td.planering-nar").get_text(" ", strip=True)
        # Hur försenat eller hur lång tid kvar, och datumet.
        assert re.search(r"(Försenat \d+ dagar?|Om \d+ dagar?|I dag) .*\d{4}-\d{2}-\d{2}", nar), nar
    # Saknade styrdokument står med namn, inte bara ett antal.
    saknas = [tr for tr in rader if "styrdokument ska finnas" in tr.get_text()]
    assert saknas and saknas[0].select("ul.planering-namn li")
    assert "saknas" in kort.select_one("#styrdokument-att-gora").get_text()
    # Beslutsfattaren ser kalendariet men inte styrdokumenten, och inga länkar till registratorns sidor.
    logga_in(client, "BESLUTSFATTARE")
    s = BeautifulSoup(client.get("/").text, "html.parser")
    assert s.select("#planering #kalender-snart tbody tr") and not s.select_one("#styrdokument-att-gora")
    assert not s.select("#planering a[href^='/installningar']")


def test_rattelse_visar_lagrum_utan_json(env):
    from diarium.service import rattelse_foresla
    client, db = env
    c = _db(db)
    hid = c.execute("SELECT id FROM handling WHERE granskad_av IS NOT NULL ORDER BY id LIMIT 1").fetchone()[0]
    with c:
        rattelse_foresla(c, hid, "sekretess_lagrum", '["OSL 23:2 st.2", "OSL 25:1"]', "test", aktor=("AI", "AI"))
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/").text, "html.parser")
    text = s.select_one("section[aria-labelledby=rattelser]").get_text(" ", strip=True)
    assert "OSL 23:2 st.2, OSL 25:1" in text and '["' not in text
