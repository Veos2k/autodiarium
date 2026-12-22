"""Gör det här nu (NS1-NS6 i docs/plan/2026-12-22_granskning_design.md): rektorn ser vad som ska göras och knappen
direkt, i stället för att leta efter vad som är försenat (användaren 2026-12-22). Hela vägen går genom sidorna (T1)."""
from datetime import date, datetime, timedelta

from bs4 import BeautifulSoup

from test_personal_uppgifter import (ANMALAN, TZ, _db, _falsk_llm_foremal, _rensa, env, logga_in,  # noqa: F401
                                     mejl, porten)


def _foremal(client, db, monkeypatch):
    """En lärare tar ett föremål, och ärendet lyfts till rektorn dag 3."""
    from diarium import personal_uppgift
    monkeypatch.setattr("diarium.formulera._llm", _falsk_llm_foremal())
    c = _db(db)
    elev = c.execute("SELECT id FROM person WHERE aktiv = 1 AND typ = 'ELEV' AND COALESCE(skydd, 0) = 0 LIMIT 1").fetchone()
    porten(client, ANMALAN["epost"])
    r = client.post("/lamna-in/foremal", data={
        "person_id": str(elev["id"]), "foremal": "Vape", "grund": "STORANDE", "aterlamnande": "VARDNADSHAVARE",
        "beskrivning": "Omhändertog vape efter rasten. Vårdnadshavare behöver kontaktas."})
    nr = BeautifulSoup(r.text, "html.parser").select_one("#foremal-nr").get_text(strip=True)
    d = date.today() + timedelta(days=3)
    personal_uppgift.paminn(c, nu=datetime(d.year, d.month, d.day, 8, 5, tzinfo=TZ), tvinga=True)
    aid = c.execute("SELECT id FROM arende WHERE arende_nr = ?", (nr,)).fetchone()["id"]
    c.close()
    return aid, nr


def _sida(client, vag):
    r = client.get(vag, headers={"Accept": "text/html"})
    assert r.status_code == 200, (vag, r.status_code)
    return BeautifulSoup(r.text, "html.parser")


def _klicka(client, ruta):
    r = client.post(ruta.form["hx-post"], headers={"X-CSRF": client.cookies.get("csrf", "")})
    assert r.status_code == 200, r.text
    return r


def test_rektorn_leds_fran_idag_till_avslutat_arende(env, mejl, monkeypatch):  # noqa: F811
    client, db = env
    aid, nr = _foremal(client, db, monkeypatch)
    logga_in(client, "BESLUTSFATTARE")

    # Idag: en rad som säger vad han ska göra, inte två om samma ärende.
    rader = [a for a in _sida(client, "/").find(id="att-gora").select("li > a") if nr in a.get_text()]
    assert [a.get_text() for a in rader] == [f"Ärende {nr}: se till att det omhändertagna föremålet lämnas tillbaka"]
    assert rader[0]["href"] == f"/arenden/{aid}#gor-nu"

    # Rutan står före uppgifterna och listorna, med en fråga och en knapp.
    s = _sida(client, f"/arenden/{aid}")
    ruta = s.find(id="gor-nu")
    assert ruta.h2.get_text() == "Vet vårdnadshavaren att föremålet är omhändertaget?"
    assert "Fråga " in ruta.get_text() and [b.get_text(strip=True) for b in ruta.select("button")] == ["Ja, vårdnadshavaren vet"]
    assert ruta in s.find(id="handlingar").find_all_previous("section")
    hjalp = s.find(id="sidans-hjalp").get_text()
    assert "Ja, vårdnadshavaren vet" in hjalp and "Gallringsstopp" not in hjalp

    # Handlingen: inget att göra där, och en väg tillbaka.
    lank = next(a["href"] for a in ruta.select("a") if a["href"].startswith("/handlingar/"))
    c = _db(db)
    c.execute("UPDATE handling SET granskad_av = 'Rita' WHERE arende_id = ? AND granskad_av IS NULL", (aid,))
    c.commit()
    c.close()
    h = _sida(client, lank)
    assert "Du behöver inte göra något på den här sidan" in h.find(id="inget-har").get_text()
    assert h.find(id="inget-har").a["href"] == f"/arenden/{aid}#gor-nu"
    assert "Tillbaka till det du ska göra" in h.find(id="sidans-hjalp").get_text()

    # En fråga i taget. Att föremålet är tillbaka gör också rektorns egen uppgift klar.
    _klicka(client, ruta)
    ruta = _sida(client, f"/arenden/{aid}").find(id="gor-nu")
    assert ruta.h2.get_text() == "Har föremålet lämnats tillbaka?"
    _klicka(client, ruta)
    ruta = _sida(client, f"/arenden/{aid}").find(id="gor-nu")
    assert ruta.h2.get_text() == "Allt är gjort. Avsluta ärendet"
    assert "Avsluta ärendet" in ruta.button.get_text()
    _klicka(client, ruta)
    ruta = _sida(client, f"/arenden/{aid}").find(id="gor-nu")
    assert "Du är klar här" in ruta.get_text() and ruta.a["href"] == "/"
    assert not [a for a in _sida(client, "/").find(id="att-gora").select("li > a") if nr in a.get_text()]


def test_rutan_visas_bara_for_den_som_har_nagot_att_gora(env, mejl, monkeypatch):  # noqa: F811
    client, db = env
    aid, _ = _foremal(client, db, monkeypatch)
    for roll in ("ADMIN", "REVISOR"):
        logga_in(client, roll)
        assert _sida(client, f"/arenden/{aid}").find(id="gor-nu") is None, roll


def test_tiden_sags_med_ett_datum():
    from diarium.nasta_steg import tid_text
    idag = date(2026, 12, 22)
    assert tid_text("2026-12-17", idag) == ("Det skulle ha varit klart 17 december.", True)
    assert tid_text("2026-12-22", idag) == ("Det ska vara klart i dag.", False)
    assert tid_text("2027-01-04", idag) == ("Det ska vara klart senast 4 januari.", False)
    assert tid_text(None, idag) == ("", False)
