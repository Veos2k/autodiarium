"""D3 i docs/plan/2026-12-22_granskning_design.md: arbetet först på Idag."""
from bs4 import BeautifulSoup

from tests.test_ui_flows import env, logga_in  # noqa: F401


def _idag(client):
    return BeautifulSoup(client.get("/").text, "html.parser")


def _fore(soup, a, b):
    ordning = [e.get("id") for e in soup.main.find_all(id=True)]
    return ordning.index(a) < ordning.index(b)


def test_checklistan_star_forst_bara_i_borjan(env, monkeypatch):  # noqa: F811
    from diarium import ui
    client, _ = env
    logga_in(client, "ADMIN")
    riktig = ui.render_template

    def med(klara):
        def render(namn, ctx):
            if namn == "idag.html" and ctx.get("dag1"):
                ctx = {**ctx, "dag1": {**ctx["dag1"], "klara": klara, "alla_klara": klara == 5, "dold": False}}
            return riktig(namn, ctx)
        return render

    monkeypatch.setattr(ui, "render_template", med(1))
    s = _idag(client)
    assert _fore(s, "dag1-checklista", "att-gora") and s.find(id="dag1-checklista").has_attr("open")
    monkeypatch.setattr(ui, "render_template", med(4))
    s = _idag(client)
    assert _fore(s, "att-gora", "dag1-checklista") and not s.find(id="dag1-checklista").has_attr("open")


def test_det_forsenade_i_kalendariet_star_overst(env):  # noqa: F811
    client, _ = env
    logga_in(client, "ADMIN")
    assert _idag(client).find(id="idag-forsenat") is None
    from datetime import date, timedelta
    r = client.post("/api/kalendarium", data={"titel": "Prova larmet", "datum": (date.today() - timedelta(days=3)).isoformat()},
                    headers={"X-CSRF": client.cookies.get("csrf", "")})
    assert r.status_code in (200, 204), r.text
    s = _idag(client)
    rad = s.find(id="idag-forsenat")
    assert rad and "Prova larmet" in rad.get_text() and "3 dagar" in rad.get_text()
    assert _fore(s, "idag-forsenat", "att-gora")
    assert not s.select(".idag-genvag-rad a[href='/kalendarium']"), "kortet Kalendarium finns redan på sidan"
