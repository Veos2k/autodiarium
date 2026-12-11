"""Ett ärende med fel sida om elevhälsans spärr rättas med ett nytt ärende (docs/plan/2026-12-10_skannade_sidor_och_
felregistrerat_arende.md, F1–F5). Hela vägen via sidorna (T1)."""
import pymupdf
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

from test_ui_flows import env, logga_in, rader  # noqa: F401


def _h(client):
    return {"X-CSRF": client.cookies.get("csrf", ""), "HX-Request": "true"}


def _pdf(text):
    d = pymupdf.open()
    d.new_page().insert_text((72, 72), text)
    return d.tobytes()


def _vanligt_med_handling(client):
    aid = client.post("/api/arenden", data={"rubrik": "Anmälan från en förälder"}, headers=_h(client)).json()["id"]
    r = client.post("/api/skapa/filer", data={"riktning": "INKOMMEN", "kanal": "BREV", "arende_id": str(aid)},
                    files=[("filer", ("anmalan.pdf", _pdf("Anmalan om krankning"), "application/pdf"))], headers=_h(client))
    assert r.status_code == 200, r.text
    return aid, r.json()["nya"][0]


def _klient(roll):
    from diarium.api import app
    c = TestClient(app)
    logga_in(c, roll)
    return c


def test_f1_registratorn_flyttar_ett_vanligt_arende_in_bakom_sparren(env):
    client, db = env
    logga_in(client, "ADMIN")
    aid, hid = _vanligt_med_handling(client)
    lopnr = rader(db, f"SELECT lopnr FROM handling WHERE id = {hid}")
    # Utan krysset händer inget, och svaret säger vad som kommer att hända.
    r = client.post(f"/api/arenden/{aid}/uppgifter", data={"typ": "KRANKNING"}, headers=_h(client))
    assert r.status_code == 409 and r.headers["x-fel-falt"] == "bekrafta"
    assert "nytt ärende" in r.json()["detail"]
    assert rader(db, f"SELECT typ FROM arende WHERE id = {aid}") == "ARENDE"
    # Krysset finns på sidan, bara för typerna på andra sidan om spärren.
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    rad = s.select_one("input[name=bekrafta]").find_parent(attrs={"data-bara-for-typ": True})
    assert set(rad["data-bara-for-typ"].split()) == {"KRANKNING", "ELEVHALSA", "FRANVARO"}

    r = client.post(f"/api/arenden/{aid}/uppgifter", data={"typ": "KRANKNING", "bekrafta": "1"}, headers=_h(client))
    assert r.status_code == 200, r.text
    ny = r.json()["ersatt_av"]
    nr = rader(db, f"SELECT arende_nr FROM arende WHERE id = {ny}")
    from urllib.parse import unquote
    assert nr in unquote(r.headers["X-Klart"])
    # Ändrat medvetet (2026-12-11): förut /arenden/{aid} med "registratorn ser inte elevärendet". Det var fel:
    # registratorn ser elevärendets nummer, rubrik och handlingar (E4/E8 i docs/plan/2026-10-21_eht.md), men arbetar
    # inte i det. Därför går registratorn till det nya ärendet, och ser handlingen där.
    assert r.headers["HX-Redirect"] == f"/arenden/{ny}"
    sida = client.get(f"/arenden/{ny}")
    assert sida.status_code == 200 and f'href="/handlingar/{hid}?arende={ny}"' in sida.text
    # Handlingen ligger i det nya ärendet med samma diarienummer. Det gamla finns kvar.
    assert rader(db, f"SELECT arende_id FROM handling WHERE id = {hid}") == ny
    assert rader(db, f"SELECT lopnr FROM handling WHERE id = {hid}") == lopnr
    assert rader(db, f"SELECT typ FROM arende WHERE id = {ny}") == "KRANKNING"
    assert rader(db, f"SELECT status || ' ' || ersatt_av FROM arende WHERE id = {aid}") == f"AVSLUTAD {ny}"
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE kanal = 'arende_ersatt'") == 2

    # Det gamla ärendet: sidan säger vad som hände, och det går inte att öppna eller ändra igen.
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    assert "Felregistrerat ärende." in s.select_one("#arende-ersatt").text and nr in s.select_one("#arende-ersatt").text
    # Ändrat medvetet (2026-12-11): förut ingen länk för registratorn. Registratorn ser elevärendet (E4/E8).
    assert s.select_one("#arende-ersatt a")["href"] == f"/arenden/{ny}"
    assert not s.select_one("#uppgifter")
    assert client.post(f"/api/arenden/{aid}/oppna", headers=_h(client)).status_code == 409
    # Det syns inte i listan över ärenden. Revisorn ser det, markerat (F4).
    assert f"/arenden/{aid}\"" not in client.get("/sok?visa=arenden").text
    rev = _klient("REVISOR")
    s = BeautifulSoup(rev.get("/sok?visa=arenden").text, "html.parser")
    rad = s.find("a", href=f"/arenden/{aid}").find_parent("tr")
    assert "Felregistrerat" in rad.text and nr in rad.text
    # T3: revisorn ser elevärenden bara utan namn (/elevarenden), så ingen länk till det nya elevärendet.
    s = BeautifulSoup(rev.get(f"/arenden/{aid}").text, "html.parser")
    assert nr in s.select_one("#arende-ersatt").text and not s.select_one("#arende-ersatt a")
    # Elevhälsan ser det nya ärendet.
    assert nr in _klient("EHT").get("/eht").text


def test_f2_bara_rektorn_tar_ut_ett_elevarende_och_registratorn_kommer_inte_at(env):
    client, db = env
    logga_in(client, "ADMIN")
    aid, hid = _vanligt_med_handling(client)
    elev = client.post(f"/api/arenden/{aid}/uppgifter", data={"typ": "ELEVHALSA", "bekrafta": "1"},
                       headers=_h(client)).json()["ersatt_av"]
    # T3: registratorn kan inte flytta tillbaka det.
    assert client.post(f"/api/arenden/{elev}/uppgifter", data={"typ": "ARENDE", "bekrafta": "1"},
                       headers=_h(client)).status_code == 403
    bo = _klient("BESLUTSFATTARE")
    r = bo.post(f"/api/arenden/{elev}/uppgifter", data={"typ": "ARENDE", "bekrafta": "1"}, headers=_h(bo))
    assert r.status_code == 200, r.text
    vanligt = r.json()["ersatt_av"]
    assert r.headers["HX-Redirect"] == f"/arenden/{vanligt}"
    assert rader(db, f"SELECT arende_id FROM handling WHERE id = {hid}") == vanligt
    # Det gamla elevärendet syns inte i elevhälsans lista.
    nr_elev = rader(db, f"SELECT arende_nr FROM arende WHERE id = {elev}")
    assert nr_elev not in _klient("EHT").get("/eht/sok?status=alla").text
    # Ett ersatt ärende ersätts inte igen.
    assert bo.post(f"/api/arenden/{elev}/uppgifter", data={"typ": "KRANKNING", "bekrafta": "1"},
                   headers=_h(bo)).status_code in (403, 409)


def test_f3_en_typ_pa_samma_sida_byts_som_forut(env):
    client, db = env
    logga_in(client, "ADMIN")
    aid, _ = _vanligt_med_handling(client)
    r = client.post(f"/api/arenden/{aid}/uppgifter", data={"typ": "SKADEGORELSE"}, headers=_h(client))
    assert r.status_code == 200, r.text
    assert rader(db, f"SELECT typ || ' ' || COALESCE(ersatt_av, '-') FROM arende WHERE id = {aid}") == "SKADEGORELSE -"
