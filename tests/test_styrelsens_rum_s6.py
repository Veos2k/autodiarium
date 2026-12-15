"""Styrelsens rum S6 (docs/plan/2026-12-14_styrelsens_rum.md): "Klar för beslut" och underskrift i appen (B5, beslut
av användaren 2026-12-14). Antalet underskrifter är F2 (förslag, inte beslutat): inställningen styrdok_underskrifter,
standard 2."""
import hashlib
import re
import sqlite3

import pymupdf
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401
from test_styrelsens_rum_s1 import _h, logga_in_ledamot
from test_styrelsens_rum_s2 import SIDA, _soup, checka_in, checka_ut, redigera_text


def klar_for_beslut(client, nyckel="rutin_begaran"):
    s = _soup(client, f"/installningar/styrdokument/{nyckel}")
    form = s.select_one(f"form[hx-post='/api/styrdokument/{nyckel}/utkast']")
    assert "Klar för beslut" in form.select_one("button").get_text()
    data = {i["name"]: (i.get_text() if i.name == "textarea" else i.get("value", "")) for i in form.select("[name]")}
    r = client.post(form["hx-post"], data=data, headers=_h(client))
    assert r.status_code == 200, r.text
    return r.json()["id"]


def skriv_under(client, sid, datum="2026-12-10", paragraf="§ 7", bekraftar="1"):
    return client.post(f"/api/styrdokument/{sid}/skriv-under",
                       data={"sammantrade": datum, "paragraf": paragraf, "bekraftar": bekraftar}, headers=_h(client))


def _ny_version(client, rad="Telefonsamtal antecknas samma dag."):
    """Checka ut, fyll i det som saknas i mallen och lägg till en rad, checka in."""
    assert checka_ut(client).status_code == 200
    text = re.sub(r"\{\{\s*\w+\s*\}\}", "3", redigera_text(client))
    assert checka_in(client, text + f"\n{rad}\n", "Ny rad").status_code == 200


def test_klar_for_beslut_och_tva_underskrifter_registrerar_dokumentet(env):
    client, db = env
    logga_in(client, "HUVUDMAN")
    _ny_version(client)
    sid = klar_for_beslut(client)
    assert rader(db, f"SELECT version_nr FROM styrdokument WHERE id = {sid}") == 1
    kod = rader(db, f"SELECT id FROM styrdokument WHERE id = {sid}")
    pdf = client.get(f"/api/styrdokument/{sid}/pdf")
    assert pdf.status_code == 200
    with pymupdf.open(stream=pdf.content, filetype="pdf") as d:
        assert f"S{kod}-" in "".join(p.get_text() for p in d)

    s = _soup(client, SIDA)
    beslut = s.select_one("#beslut")
    assert "0 av 2 underskrifter" in beslut.get_text(" ")
    form = beslut.select_one(f"form[hx-post='/api/styrdokument/{sid}/skriv-under']")
    assert form.select_one("input[name=sammantrade][type=date]") and form.select_one("input[name=paragraf]")
    assert form.select_one("input[name=bekraftar][type=checkbox]")

    assert skriv_under(client, sid, bekraftar="").headers.get("X-Fel-Falt") == "bekraftar"
    r = skriv_under(client, sid, datum="2099-01-01")
    assert r.status_code == 400 and r.headers["X-Fel-Falt"] == "sammantrade"
    assert skriv_under(client, sid, paragraf="").headers.get("X-Fel-Falt") == "paragraf"
    assert skriv_under(client, sid).status_code == 200
    assert skriv_under(client, sid).status_code == 409
    beslut = _soup(client, SIDA).select_one("#beslut")
    assert "1 av 2 underskrifter" in beslut.get_text(" ")
    assert "Hugo Huvudman" in beslut.get_text() and "Ordförande" in beslut.get_text()
    assert beslut.select_one(f"form[hx-post='/api/styrdokument/{sid}/skriv-under']") is None  # redan underskrivet

    logga_in_ledamot(client)
    r = skriv_under(client, sid, paragraf="§ 8")
    assert r.status_code == 400 and r.headers["X-Fel-Falt"] == "paragraf"
    assert skriv_under(client, sid).status_code == 200
    # Två av två: registrerat och gäller.
    assert rader(db, f"SELECT status FROM styrdokument WHERE id = {sid}") == "GALLER"
    assert rader(db, f"SELECT signering FROM styrdokument WHERE id = {sid}") == "APPEN"
    lage = _soup(client, SIDA).select_one("#lage").get_text(" ")
    assert "Gäller" in lage and "underskrivet i diariet" in lage
    assert "Ed25519" in _soup(client, SIDA).select_one("#lage #server-signatur").get_text()

    # PDF:en har underskriftssidan och är signerad med serverns nyckel.
    hid = rader(db, f"SELECT handling_id FROM styrdokument WHERE id = {sid}")
    c = sqlite3.connect(db)
    sha = c.execute("SELECT sha256 FROM fil WHERE handling_id = ? AND roll = 'ORIGINAL'", (hid,)).fetchone()[0]
    import os
    from diarium.store import Store
    data = Store(os.environ["DIARIUM_STORE"]).read(sha)
    with pymupdf.open(stream=data, filetype="pdf") as d:
        text = " ".join("".join(p.get_text() for p in d).split())
    # Beslutsversionens text är texten i utkastet som blev klart för beslut (version 1, utan tomrader i slutet).
    version_text = c.execute("SELECT text_md FROM styrdokument WHERE id = ?", (sid,)).fetchone()[0]
    assert version_text.strip() == c.execute("SELECT text_md FROM styrdok_version WHERE nr = 1").fetchone()[0].strip()
    for del_ in ("Underskrifter", "Hugo Huvudman", "Ordförande", "Lena Ledamot", "Ledamot, ansvarig för regelefterlevnad",
                 "2026-12-10", "§ 7", hashlib.sha256(version_text.encode()).hexdigest()):
        assert del_ in text, del_
    from diarium import signatur
    rad = c.execute("SELECT server_signatur FROM styrdokument WHERE id = ?", (sid,)).fetchone()[0]
    assert signatur.kontrollera_data(data, rad, db)
    assert not signatur.kontrollera_data(data + b"x", rad, db)
    # Loggen har inga namn.
    logg = [x[0] or "" for x in c.execute("SELECT efter FROM audit_logg WHERE tabell = 'styrdok_underskrift'")]
    assert len(logg) == 2 and not any("Hugo" in x or "Lena" in x for x in logg)
    # Utan namn på den öppna sidan? Underskrifterna står i den underskrivna PDF:en, som alla underskrifter gör.
    assert client.get("/styrdokument/rutin_begaran").status_code == 200


def test_underskrifterna_faller_nar_versionen_andras_eller_oppnas_igen(env):
    client, db = env
    logga_in(client, "HUVUDMAN")
    _ny_version(client)
    sid = klar_for_beslut(client)
    assert skriv_under(client, sid).status_code == 200
    # Ledamoten ändrar texten: dokumentet är inte längre klart för beslut, och underskriften faller.
    logga_in_ledamot(client)
    _ny_version(client, "En rad till.")
    assert rader(db, f"SELECT status FROM styrdokument WHERE id = {sid}") == "BORTTAGET"
    assert _soup(client, SIDA).select_one("#beslut") is None
    sid2 = klar_for_beslut(client)
    assert "0 av 2 underskrifter" in _soup(client, SIDA).select_one("#beslut").get_text(" ")
    # Öppna igen.
    form = _soup(client, SIDA).select_one(f"#beslut form[hx-post='/api/styrdokument/{sid2}/ta-bort']")
    assert form is not None and "Öppna igen" in _soup(client, SIDA).select_one("#beslut").get_text()
    assert client.post(form["hx-post"], headers=_h(client)).status_code == 200
    assert rader(db, f"SELECT status FROM styrdokument WHERE id = {sid2}") == "BORTTAGET"
    assert skriv_under(client, sid2).status_code == 404


def test_en_underskrift_racker_nar_installningen_sager_det(env):
    client, db = env
    logga_in(client, "ADMIN")
    assert client.post("/api/installningar/styrdok-underskrifter", data={"antal": "1"}, headers=_h(client)).status_code == 403
    logga_in(client, "SYSADMIN")
    s = _soup(client, "/installningar/styrdokument")
    assert s.select_one("form[hx-post='/api/installningar/styrdok-underskrifter'] select[name=antal]")
    r = client.post("/api/installningar/styrdok-underskrifter", data={"antal": "3"}, headers=_h(client))
    assert r.status_code == 400 and r.headers["X-Fel-Falt"] == "antal"
    assert client.post("/api/installningar/styrdok-underskrifter", data={"antal": "1"}, headers=_h(client)).status_code == 200
    _ny_version(client)
    sid = klar_for_beslut(client)  # systemadministratören markerar som registratorn (B4)
    logga_in(client, "HUVUDMAN")
    assert "0 av 1 underskrift" in _soup(client, SIDA).select_one("#beslut").get_text(" ")
    assert skriv_under(client, sid).status_code == 200
    assert rader(db, f"SELECT status FROM styrdokument WHERE id = {sid}") == "GALLER"


def test_bara_styrelsen_skriver_under_och_bara_styrelsens_beslut(env):
    client, db = env
    logga_in(client, "ADMIN")
    _ny_version(client)
    sid = klar_for_beslut(client)
    assert "Skriv under" not in " ".join(b.get_text() for b in _soup(client, SIDA).select("#beslut button"))
    for roll in ("ADMIN", "SYSADMIN", "REVISOR", "BESLUTSFATTARE", "EHT"):
        logga_in(client, roll)
        assert skriv_under(client, sid).status_code == 403, roll
    # Planen mot kränkande behandling beslutar rektorn: den skrivs inte under av styrelsen i appen.
    logga_in(client, "BESLUTSFATTARE")
    form = _soup(client, "/installningar/styrdokument/plan_krankande").select_one("form[hx-post='/api/styrdokument/plan_krankande/utkast']")
    assert "Gör dokumentet för underskrift" in form.get_text()
    r = client.post(form["hx-post"], data={"text": "# Plan\n\nText."}, headers=_h(client))
    plan_sid = r.json()["id"]
    logga_in(client, "HUVUDMAN")
    assert skriv_under(client, plan_sid).status_code == 409
    assert rader(db, "SELECT COUNT(*) FROM styrdok_underskrift") == 0
