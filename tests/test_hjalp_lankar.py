"""Länkar från AI:n och hjälpen går till sidor som stämmer (användaren 2026-10-18).

Den gamla mallen för informationshanteringsplanen var en intetsägande sida: planen är en egen sida (/ihp). Ett
styrdokument i hjälpen visar den underskrivna versionen, eller säger tydligt att det bara är mallen. Sidor som man
bara läser har ingen ruta med instruktioner."""
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in  # noqa: F401


def test_planen_och_styrdokumenten_i_hjalpen(env):
    client, db = env
    logga_in(client, "ADMIN")
    r = client.get("/hjalp/dokument/informationshanteringsplan", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/ihp"
    s = BeautifulSoup(client.get("/hjalp/dokument/beslut_gallring").text, "html.parser")
    assert "mallen" in s.select_one(".notis").get_text()
    assert s.select_one(".notis a[href='/installningar/styrdokument/beslut_gallring']")


def test_inga_instruktioner_pa_lassidor(env):
    client, db = env
    logga_in(client, "ADMIN")
    for sida in ("/hjalp/dokument/rutin_begaran", "/hjalp/handbok/admin", "/wiki", "/ihp", "/sa-arbetar-vi"):
        s = BeautifulSoup(client.get(sida).text, "html.parser")
        assert not s.select_one("#instruktion"), sida
    assert BeautifulSoup(client.get("/skapa").text, "html.parser").select_one("#instruktion")


def test_ai_hittar_planen_pa_sin_sida(env):
    from diarium.chatt import hjalp_sok
    traffar = hjalp_sok("informationshanteringsplan bevarandetid åtgärdsprogram")
    assert traffar and traffar[0]["lank"] == "/ihp", traffar[:3]
    assert not [t for t in traffar if t["lank"] == "/hjalp/dokument/informationshanteringsplan"]
