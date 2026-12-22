"""Gate (senior): lagwikin i webben och för AI:n. Rör inte filen – ändra produkten."""
import re

import pytest
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in  # noqa: F401

from diarium.katalog import LAGRUM


def sida(client, url, status=200):
    r = client.get(url, follow_redirects=False)
    assert r.status_code == status, (url, r.status_code)
    return BeautifulSoup(r.text, "html.parser")


def test_ladda_wiki_ger_sidorna():
    from diarium.katalog import ladda_wiki
    w = ladda_wiki()
    s = w["osl-23"]
    assert s["titel"] == "Sekretess i skolan – 23 kap. OSL" and s["grupp"] == "Sekretess"
    assert "OSL 23:2 st.2" in s["lagrum"] and isinstance(s["relaterade"], list) and isinstance(s["kalla_fil"], list)
    assert s["kalla_url"].startswith("https://") and "{#p2}" in s["text"] and not s["text"].startswith("id:")


@pytest.mark.parametrize("lagrum,lank", [
    ("OSL 23:2", "/wiki/osl-23#p2"), ("OSL 23:2 st.2", "/wiki/osl-23#p2"), ("OSL 25:1", "/wiki/osl-25#p1"),
    ("OSL 19:1 a", "/wiki/osl-19#p1a"), ("OSL 99:1", None), ("", None), ("hej", None), (None, None)])
def test_lagrum_lank(lagrum, lank):
    from diarium.katalog import lagrum_lank
    assert lagrum_lank(lagrum) == lank


def test_varje_lagrum_i_katalogen_far_en_lank():
    from diarium.katalog import lagrum_lank
    assert all(lagrum_lank(k) for k in LAGRUM), [k for k in LAGRUM if not lagrum_lank(k)]


@pytest.mark.parametrize("roll", ["ADMIN", "BESLUTSFATTARE", "REVISOR"])
def test_alla_roller_ser_wikin(env, roll):
    client, _ = env
    logga_in(client, roll)
    # Ändrat medvetet (D6, docs/plan/2026-12-22_granskning_design.md): lagwikin nås från Hjälp när man är inloggad.
    assert sida(client, "/hjalp").select_one("main a[href='/wiki']") is not None, "Lagwiki på hjälpsidan"
    s = sida(client, "/wiki")
    from diarium.katalog import ladda_wiki
    w = ladda_wiki()
    grupper = {h.get_text(strip=True) for h in s.select("main h2")}
    assert {x["grupp"] for x in w.values()} <= grupper
    for id_ in w:
        assert s.select_one(f"main a[href='/wiki/{id_}']") is not None, id_


def test_utloggad_kan_lasa_lagwikin(env):
    """Lagwikin är öppen sedan 2026-10-10: där finns inget hemligt, och den nås från det öppna diariet."""
    client, _ = env
    r = client.get("/wiki/osl-23", follow_redirects=False)
    assert r.status_code == 200 and "23 kap. OSL" in r.text and "Fråga AI" not in r.text


def test_sidvy_har_ankare_forbehall_och_kalla(env):
    client, _ = env
    logga_in(client, "BESLUTSFATTARE")
    s = sida(client, "/wiki/osl-23")
    main = s.select_one("main")
    assert [h.get_text(strip=True) for h in s.select("h1")] == ["Sekretess i skolan – 23 kap. OSL"]
    assert main.find(id="p2") is not None and main.find(id="p2").name == "h2"
    assert "{#" not in main.get_text()
    assert "Den är inte juridisk rådgivning" in main.get_text()
    assert main.select_one("a[href^='https://data.riksdagen.se']") is not None, "länk till lagtexten"
    assert main.select_one("a[href='/wiki/osl-25']") is not None, "relaterade sidor"


@pytest.mark.parametrize("url", ["/wiki/finns-inte", "/wiki/..%2F..%2Fpyproject", "/wiki/OSL-23"])
def test_okand_sida_ger_404(env, url):
    client, _ = env
    logga_in(client, "ADMIN")
    assert client.get(url, follow_redirects=False).status_code == 404


def test_sok_i_wikin(env):
    client, _ = env
    logga_in(client, "REVISOR")
    s = sida(client, "/wiki?q=meddelarskydd")
    traffar = s.select("main .traff a[href^='/wiki/']")
    assert [a["href"] for a in traffar][:1] == ["/wiki/osl-13"]
    assert "meddelarskydd" in s.select_one("main .traff").get_text().lower(), "utdrag ur texten"
    s = sida(client, "/wiki?q=%3Cscript%3Ealert(1)%3C/script%3E")
    assert s.find("script", string=re.compile(r"alert\(1\)")) is None
    assert "Inga träffar" in s.select_one("main").get_text()


def test_sokträff_lankar_lagrum_till_wikin(env):
    client, _ = env
    logga_in(client, "ADMIN")
    s = sida(client, "/sok?q=kränkande")
    rad = [tr for tr in s.select("tbody tr") if "Anmälan" in tr.get_text()][0]
    a = rad.find("a", href=re.compile(r"^/wiki/osl-23#p2$"))
    assert a is not None and a.get_text(strip=True).startswith("OSL 23:2")
    assert "[" not in rad.get_text() and '"' not in rad.get_text(), "inga råa JSON-listor"


def test_jinja_filter_lagrum_lank():
    from diarium.ui import jinja_env
    t = jinja_env.from_string("{{ 'OSL 21:3' | lagrum_lank }}|{{ 'x' | lagrum_lank }}")
    assert t.render() == "/wiki/osl-21#p3|"


def test_mcp_wiki_sok_och_resurs():
    from diarium import mcp_server
    tr = mcp_server.tool_wiki_sok("meddelarskydd")
    assert tr and tr[0]["id"] == "osl-13" and tr[0]["lank"] == "/wiki/osl-13"
    assert set(tr[0]) >= {"id", "titel", "utdrag", "lank"} and len(tr[0]["utdrag"]) <= 300
    assert mcp_server.tool_wiki_sok("ordsomintefinns") == []
    txt = mcp_server.wiki_resurs("osl-23")
    assert "23 kap. 2 §" in txt and "Den är inte juridisk rådgivning" in txt
    assert "finns inte" in mcp_server.wiki_resurs("../../pyproject")
