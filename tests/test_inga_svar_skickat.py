"""Avslutad begäran utan uppgifter: svaret ska vara registrerat som skickat (användaren 2026-10-20)."""
import sqlite3

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in  # noqa: F401


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def test_avslut_gdpr_registrerar_svaret(env):
    client, db = env
    logga_in(client, "ADMIN")
    c = sqlite3.connect(db)
    bid = c.execute("SELECT b.id FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE a.typ = 'BEGARAN_GDPR' "
                    "AND b.status = 'NY' AND NOT EXISTS (SELECT 1 FROM begaran_handling bh WHERE bh.begaran_id = b.id) "
                    "ORDER BY b.id").fetchone()[0]
    s = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    assert s.select_one("details#inga-handlingar summary")["class"] == ["knapp"], "vägen vidare ska vara tydlig"
    r = client.post(f"/api/begaran/{bid}/inga-handlingar", data={"sokta": "Diariet och elevregistret"},
                    headers=_h(client), follow_redirects=False)
    assert r.status_code == 200, r.text
    status, svar_at = c.execute("SELECT status, svar_epost_at FROM begaran WHERE id = ?", (bid,)).fetchone()
    assert status == "EXPEDIERAD" and svar_at, "svaret ska vara registrerat som skickat"
    nu = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser").select_one("section#nu")
    assert "Inga personuppgifter fanns" in nu.get_text() and "Svaret skickades till personen" in nu.get_text()


def test_avslut_tf_registrerar_svaret(env):
    client, db = env
    logga_in(client, "ADMIN")
    c = sqlite3.connect(db)
    bid = c.execute("SELECT b.id FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE a.typ = 'BEGARAN_TF' "
                    "AND b.status = 'NY' ORDER BY b.id DESC").fetchone()[0]
    c.execute("DELETE FROM begaran_handling WHERE begaran_id = ?", (bid,))
    c.commit()
    r = client.post(f"/api/begaran/{bid}/inga-handlingar", data={}, headers=_h(client), follow_redirects=False)
    assert r.status_code == 200, r.text
    status, svar_at = c.execute("SELECT status, svar_epost_at FROM begaran WHERE id = ?", (bid,)).fetchone()
    assert status == "EXPEDIERAD" and svar_at
    nu = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser").select_one("section#nu")
    assert "Inga handlingar fanns" in nu.get_text() and "Svaret skickades till personen" in nu.get_text()
