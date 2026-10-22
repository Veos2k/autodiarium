"""Idag: kalendariet och styrdokumenten i ett kort med listor, och rättelser utan rå JSON (användaren 2026-10-22:
"en del av Idag sidan är väldigt dåligt formaterad och behöver snyggas till och struktureras upp ordentligt")."""
from bs4 import BeautifulSoup

from test_ai_forslag import _db
from test_ui_flows import env, logga_in  # noqa: F401


def test_planering_ar_ett_kort_med_listor(env):
    client, db = env
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/").text, "html.parser")
    kort = s.select_one("section#planering")
    assert kort and kort.find("h2").get_text(strip=True) == "Kalendarium och styrdokument"
    for del_id in ("kalender-snart", "styrdokument-att-gora"):
        d = kort.select_one(f"#{del_id}")
        assert d and d.find("h3") and d.select("ul.planering-lista > li"), del_id
    assert len(kort.select("#kalender-snart li")) <= 5
    # Beslutsfattaren ser kalendariet men inte styrdokumenten, och inga länkar till registratorns sidor.
    logga_in(client, "BESLUTSFATTARE")
    s = BeautifulSoup(client.get("/").text, "html.parser")
    assert s.select_one("#planering #kalender-snart") and not s.select_one("#styrdokument-att-gora")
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
