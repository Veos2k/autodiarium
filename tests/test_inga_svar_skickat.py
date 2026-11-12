"""Avslutad begäran utan uppgifter: svaret ska vara registrerat som skickat (användaren 2026-10-20).
Vägen går via att svaret sparas: registratorn sparar svaret och skickar det själv (regel M1, 2026-11-12).
För en begäran enligt TF fattas först ett beslut om avslag."""
import sqlite3

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in  # noqa: F401


def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def _gdpr(db):
    c = sqlite3.connect(db)
    return c.execute("SELECT b.id FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE a.typ = 'BEGARAN_GDPR' "
                     "AND b.status = 'NY' AND NOT EXISTS (SELECT 1 FROM begaran_handling bh WHERE bh.begaran_id = b.id) "
                     "ORDER BY b.id").fetchone()[0]


def _tf(db):
    """Begäran 2026-0003 (TF) med tom lista: ta bort handlingen ur listan."""
    c = sqlite3.connect(db)
    bid = c.execute("SELECT b.id FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE a.typ = 'BEGARAN_TF' "
                    "AND b.status = 'NY' ORDER BY b.id DESC").fetchone()[0]
    c.execute("DELETE FROM begaran_handling WHERE begaran_id = ?", (bid,))
    c.commit()
    return bid


def _epost_pa(env_, monkeypatch):
    """Samma som att SMTP är inställd: diariet kan skicka e-post själv."""
    from diarium import epost
    skickade = []
    monkeypatch.setattr(epost, "installd", lambda: True)
    monkeypatch.setattr(epost, "skicka", lambda till, amne, text, **k: skickade.append((till, amne, text)))
    return skickade


def _spara(client, db, bid, svar):
    """Registratorn (ADMIN) letar, skriver svaret och sparar det."""
    client.cookies.clear()
    logga_in(client, "ADMIN")
    r = client.post(f"/api/begaran/{bid}/inga-handlingar",
                    data={"sokta": "Diariet och elevregistret", "svar": svar},
                    headers=_h(client), follow_redirects=False)
    assert r.status_code == 200, r.text


def _spara_och_skicka(client, db, bid, svar, roll):
    """Registratorn sparar svaret. Sedan skickar den som är inloggad som roll det med knappen Skicka svaret.

    Ändrat medvetet (beslut av användaren 2026-11-12, regel M1 i docs/plan/2026-11-12_rektorn_bara_nar_det_behovs.md): förut kontrollerade beslutsfattaren och skickade i ett eget formulär. Nu skickar den som skrev svaret
    (eller någon annan som öppnar begäran) med samma formulär."""
    _spara(client, db, bid, svar)
    client.cookies.clear()
    logga_in(client, roll)
    nu = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser").select_one("section#nu")
    assert nu.select_one("details#inga-handlingar button[data-skicka-svar]"), "knappen Skicka svaret saknas"
    text = nu.select_one("textarea#inga-svar").get_text().strip()
    assert text == svar, "svaret ska vara ifyllt från steget dessförinnan"
    r = client.post(f"/api/begaran/{bid}/inga-handlingar", data={"svar": text, "skicka": "1"}, headers=_h(client),
                    follow_redirects=False)
    assert r.status_code == 200, r.text


def test_gdpr_registrerar_svaret_nar_det_skickas(env, monkeypatch):
    client, db = env
    skickade = _epost_pa(env, monkeypatch)
    bid = _gdpr(db)
    # Ändrat medvetet (beslut av användaren 2026-11-12, regel M1 i docs/plan/2026-11-12_rektorn_bara_nar_det_behovs.md): förut skickade BESLUTSFATTARE. Nu skickar registratorn som skrev svaret.
    _spara_och_skicka(client, db, bid, "Vi har inga personuppgifter om dig.", "ADMIN")
    assert skickade, "e-posten ska skickas i steget"
    c = sqlite3.connect(db)
    status, svar_at = c.execute("SELECT status, svar_epost_at FROM begaran WHERE id = ?", (bid,)).fetchone()
    assert status == "EXPEDIERAD" and svar_at, "svaret ska vara registrerat som skickat"
    nu = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser").select_one("section#nu")
    assert "Inga personuppgifter fanns" in nu.get_text() and "Svaret skickades till personen" in nu.get_text()


def test_tf_registrerar_svaret_nar_det_skickas(env, monkeypatch):
    """TF: registratorn sparar svaret, beslutsfattaren fattar beslut om avslag och skickar svaret."""
    client, db = env
    skickade = _epost_pa(env, monkeypatch)
    bid = _tf(db)
    _spara(client, db, bid, "Vi hittar inte handlingen.")
    client.cookies.clear()
    logga_in(client, "BESLUTSFATTARE")
    r = client.post(f"/api/begaran/{bid}/inga-handlingar",
                    data={"beslut": "1", "step_up": "beslutsfattare-token", "sokta": "Diariet och elevregistret"},
                    headers=_h(client), follow_redirects=False)
    assert r.status_code == 200, r.text
    c = sqlite3.connect(db)
    assert c.execute("SELECT status FROM begaran WHERE id = ?", (bid,)).fetchone()[0] == "BESLUTAD"
    nu = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser").select_one("section#nu")
    text = nu.find("form", attrs={"hx-post": f"/api/begaran/{bid}/skicka"}).find(
        "textarea", attrs={"name": "text"}).get_text().strip()
    assert "överklag" in text, "svaret med beslutet ska skickas"
    r = client.post(f"/api/begaran/{bid}/skicka", data={"text": text}, headers=_h(client), follow_redirects=False)
    assert r.status_code == 200, r.text
    assert skickade, "e-posten ska skickas i steget"
    c = sqlite3.connect(db)
    status, svar_at = c.execute("SELECT status, svar_epost_at FROM begaran WHERE id = ?", (bid,)).fetchone()
    assert status == "EXPEDIERAD" and svar_at
    nu = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser").select_one("section#nu")
    assert "Svaret skickades" in nu.get_text()
