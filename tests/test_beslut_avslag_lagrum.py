"""Ett avslag eller delvis avslag ska ange lagrum (nattestet 2026-10-03).

Beslutet skrev "omfattas av sekretess enligt ." när ingen ruta var maskad och ingen handling prövad som sekretess.
"""
from test_beslut_fatta import BODY, _begaran, _logga_in, client, db_path  # noqa: F401


def test_avslag_utan_lagrum_nekas_vid_faltet(client, db_path):
    _begaran(db_path)
    csrf = _logga_in(client)
    for typ in ("DELVIS_AVSLAG", "AVSLAG"):
        r = client.post("/api/begaran/1/beslut", json={**BODY, "typ": typ},
                        headers={"X-CSRF": csrf, "X-Step-Up": "Bearer testbeslut"})
        assert r.status_code == 400, r.text
        assert r.headers.get("X-Fel-Falt") == "typ"
        assert "lagrum" in r.json()["detail"]


def test_avslag_med_lagrum_godtas(client, db_path):
    _begaran(db_path)
    csrf = _logga_in(client)
    r = client.post("/api/begaran/1/beslut", json={**BODY, "typ": "AVSLAG", "lagrum": ["OSL 23:2 st.2"]},
                    headers={"X-CSRF": csrf, "X-Step-Up": "Bearer testbeslut"})
    assert r.status_code == 200, r.text
