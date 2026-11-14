"""Svaret på en avslutad begäran går att hitta och skicka i efterhand (användaren 2026-11-14: "jag markerade den
klar, men om jag glömde att skicka den: var hittar jag svaret?")."""
import sqlite3

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in  # noqa: F401


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def _avsluta_utan_uppgifter(client, db):
    c = sqlite3.connect(db)
    bid = c.execute("SELECT b.id FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE a.typ = 'BEGARAN_GDPR' "
                    "AND b.status = 'NY' AND NOT EXISTS (SELECT 1 FROM begaran_handling bh WHERE bh.begaran_id = b.id) "
                    "ORDER BY b.id").fetchone()[0]
    logga_in(client, "ADMIN")
    r = client.post(f"/api/begaran/{bid}/inga-handlingar",
                    data={"sokta": "Diariet", "svar": "Vi har inga personuppgifter om dig."}, headers=_h(client))
    assert r.status_code == 200, r.text
    r = client.post(f"/api/begaran/{bid}/skicka", data={"text": "Vi har inga personuppgifter om dig."}, headers=_h(client))
    assert r.status_code == 200, r.text
    return bid


def test_avslutad_begaran_visar_svaret_och_var_det_ligger(env):
    client, db = env
    bid = _avsluta_utan_uppgifter(client, db)
    hid = sqlite3.connect(db).execute("SELECT svar_handling_id FROM begaran WHERE id = ?", (bid,)).fetchone()[0]
    s = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    nu = s.select_one("#nu")
    assert "Begäran är avslutad" in nu.get_text(" ")
    # Var svaret ligger: en länk till handlingen i ärendet.
    assert nu.select_one(f'#svaret a[href="/handlingar/{hid}"]').get_text(strip=True) == "öppna svaret"
    # Texten att skicka, med vägar att skicka den, och vad man gör om man redan har skickat den.
    panel = nu.select_one("#skicka-sjalv")
    assert panel and "Vi har inga personuppgifter om dig." in panel.select_one("textarea").get_text()
    assert panel.select_one("button[data-kopiera='svar-sjalv']") and panel.select_one("a[href$='/brev.pdf']")
    assert "Har du redan skickat det på ett annat sätt" in panel.get_text(" ")
    # Svaret på en begäran om registerutdrag heter så i diariet.
    h = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser")
    assert "Svar på begäran om registerutdrag" in h.get_text(" ")


def test_revisorn_ser_inte_svarstexten(env):
    """T3: revisorn får inte skicka: ingen panel med texten."""
    client, db = env
    bid = _avsluta_utan_uppgifter(client, db)
    client.cookies.clear()
    logga_in(client, "REVISOR")
    r = client.get(f"/begaran/{bid}")
    if r.status_code == 200:
        assert not BeautifulSoup(r.text, "html.parser").select_one("#skicka-sjalv")
    else:
        assert r.status_code in (403, 404)
