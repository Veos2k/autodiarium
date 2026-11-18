"""Elevhälsans statistik med ett datum före 2000 ger perioden som vanligt, inte ett fel (granskningen 2026-11-18)."""
from test_ui_flows import env, logga_in  # noqa: F401


def test_ett_datum_fore_2000_ger_ingen_krasch(env):
    client, _ = env
    logga_in(client, "EHT")
    r = client.get("/eht/statistik?fran=0001-01-01&till=0001-01-05")
    assert r.status_code == 200 and "<h1" in r.text
    r = client.get("/eht/statistik/export?format=csv&fran=0001-01-01&till=0001-01-05")
    assert r.status_code == 200
