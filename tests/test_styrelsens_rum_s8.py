"""Styrelsens rum S8 (docs/plan/2026-12-14_styrelsens_rum.md): en skrivskyddad tillsynsöversikt för styrelsen, och
personuppgiftsincidenterna utan namn med 72-timmarsklockan och om IMY har fått en anmälan (B5, beslut av användaren
2026-12-14)."""
import json
from datetime import datetime, timedelta

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401
from test_styrelsens_rum_s1 import _h
from test_styrelsens_rum_s2 import _soup

TILLSYN = "/huvudman/tillsyn"


def _incident(client, rubrik="Mejl med elevlista till Kalle Karlsson skickades fel"):
    kannedom = (datetime.now() - timedelta(hours=10)).replace(second=0, microsecond=0)
    r = client.post("/api/arenden", data={"rubrik": rubrik, "typ": "PU_INCIDENT",
                                          "kannedom_at": kannedom.strftime("%Y-%m-%d %H:%M")}, headers=_h(client))
    assert r.status_code == 200, r.text[:200]
    return r.json()["id"]


def test_styrelsens_tillsyn_och_incidenterna_med_imy(env):
    client, db = env
    logga_in(client, "ADMIN")
    aid = _incident(client)
    aid2 = _incident(client, "Borttappad usb-sticka")
    # Registratorn säger, när IMY-steget görs, om incidenten anmäldes till IMY.
    s = _soup(client, f"/arenden/{aid}")
    uid = rader(db, f"SELECT id FROM arende_uppgift WHERE arende_id = {aid} AND mall = 'IMY_72H'")
    form = s.select_one(f"form[hx-post='/api/arenden/{aid}/uppgift/{uid}/klar']")
    knappar = {b.get("value"): b.get_text(strip=True) for b in form.select("button[name=imy]")}
    assert knappar == {"ANMALD": "Anmäld till IMY", "INTE_ANMALD": "Anmäls inte, skälet står i ärendet"}
    r = client.post(form["hx-post"], data={"imy": "FEL"}, headers=_h(client))
    assert r.status_code == 400 and r.headers["X-Fel-Falt"] == "imy"
    assert client.post(form["hx-post"], data={"imy": "ANMALD"}, headers=_h(client)).status_code == 200
    assert json.loads(rader(db, f"SELECT data FROM arende_uppgift WHERE id = {uid}"))["imy"] == "ANMALD"
    uid2 = rader(db, f"SELECT id FROM arende_uppgift WHERE arende_id = {aid2} AND mall = 'IMY_72H'")
    assert client.post(f"/api/arenden/{aid2}/uppgift/{uid2}/klar", data={"imy": "INTE_ANMALD"}, headers=_h(client)).status_code == 200

    logga_in(client, "HUVUDMAN")
    idag = _soup(client, "/huvudman")
    assert idag.find("a", href=TILLSYN)
    t = _soup(client, TILLSYN)
    assert t.h1.get_text(strip=True) == "Regelefterlevnad och tillsyn"
    tal = t.select_one("#tillsyn .tillsyn-grid").get_text(" ")
    assert "Gällande styrdokument" in tal and "Försenade begäranden" in tal and "Rader i hashkedjan" in tal
    inc = t.select_one("#incidenter").get_text(" ", strip=True)
    nr = rader(db, f"SELECT arende_nr FROM arende WHERE id = {aid}")
    assert nr in inc and "Anmäld till IMY" in inc and "Inte anmäld" in inc
    assert "Kalle" not in t.get_text() and "usb" not in t.get_text().lower()  # inga rubriker eller namn
    # Bara läsa: inga formulär som ändrar något (årsrapporten i S10 är ett GET-formulär).
    assert not t.select("main form[hx-post], main form[method=post]")
    # Styrelsens Idag visar samma IMY-läge.
    assert "Anmäld till IMY" in _soup(client, "/huvudman").select_one("#incidenter").get_text()


def test_tillsynen_ar_styrelsens_och_registratorns(env):
    client, db = env
    for roll in ("HUVUDMAN", "ADMIN", "SYSADMIN"):
        logga_in(client, roll)
        assert client.get(TILLSYN).status_code == 200, roll
    for roll in ("REVISOR", "BESLUTSFATTARE", "EHT"):
        logga_in(client, roll)
        assert client.get(TILLSYN, follow_redirects=False).status_code in (403, 303), roll
