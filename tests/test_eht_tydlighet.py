"""Elevärendenas sidor blir tydligare (användaren 2026-10-23).

- "Fyll i med AI-stödet": en rad med en snurra syns medan AI-stödet arbetar, som på andra ställen.
- Uppgifterna i ett elevärende har nummer i den ordning de görs, och nästa uppgift är markerad.
- Nytt elevärende står överst bland de öppna ärendena, inte som en egen sektion.
- Renskriv: knappen står kvar och beskedet står bredvid den (app.js).
- Ett fel vid ett fält i ett rutnät står under fältet, så att kolumnerna inte ändrar bredd (app.js).
"""
import os
import sys
from pathlib import Path

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import UPPGIFT_VAG, cid, env, logga_in, rader, skapa_elevarende  # noqa: E402,F401

STATIC = Path(__file__).resolve().parents[1] / "src" / "diarium" / "static"


def _sida(client, url):
    r = client.get(url)
    assert r.status_code == 200, (url, r.status_code)
    return BeautifulSoup(r.text, "html.parser")


def test_fyll_i_med_ai_stodet_visar_att_det_arbetar(env):
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client, "KRANKNING")
    uid = rader(db, "SELECT id FROM arende_uppgift WHERE arende_id = ? AND mall = 'INFORMERA_REKTOR'", (aid,))
    s = _sida(client, f"/eht/arenden/{aid}/uppgifter/{uid}")
    form = s.select_one(f'form.eht-ai-form[hx-post="/api/eht/arenden/{aid}/uppgifter/{uid}/ai"]')
    assert form.select_one("button").get_text(strip=True) == "Fyll i med AI-stödet"
    rad = form.select_one(".notis.ai-arbetar.skickar[role=status]")
    assert rad.select_one(".snurra") and "Sidan uppdateras själv" in rad.get_text(" ", strip=True)
    css = (STATIC / "app.css").read_text(encoding="utf-8")
    assert "form.htmx-request .notis.ai-arbetar.skickar { display: flex; }" in css
    assert "body:has(.eht-ai-form.htmx-request) #eht-formular" in css, "formuläret är låst medan AI-stödet fyller i"


def test_uppgifterna_har_nummer_och_nasta_ar_markerad(env):
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client, "KRANKNING")
    s = _sida(client, f"/eht/arenden/{aid}")
    rader_ = s.select("#eht-uppgifter tbody tr")
    assert [r.select_one(".eht-steg").get_text(strip=True) for r in rader_] == [str(n) for n in range(1, len(rader_) + 1)]
    assert "Informera rektorn" in rader_[0].get_text() and rader_[0].get("aria-current") == "step"
    assert rader_[0].select_one(".eht-nasta-bricka").get_text(strip=True) == "Nästa"
    assert len(s.select("#eht-uppgifter tr.eht-nasta")) == 1
    assert "Gör uppgifterna i nummerordning" in s.select_one("#uppgifter .ledtext").get_text()
    # Den första görs: den står kvar på sin plats med en bock, och nästa blir markerad.
    uid = rader(db, "SELECT id FROM arende_uppgift WHERE arende_id = ? AND mall = 'INFORMERA_REKTOR'", (aid,))
    import sqlite3
    c = sqlite3.connect(db)
    c.execute("UPDATE arende_uppgift SET klar_at = '2026-10-23T10:00:00+02:00' WHERE id = ?", (uid,))
    c.commit()
    c.close()
    s = _sida(client, f"/eht/arenden/{aid}")
    rader_ = s.select("#eht-uppgifter tbody tr")
    assert "Informera rektorn" in rader_[0].get_text() and rader_[0].select_one(".eht-steg").get_text(strip=True) == "✓"
    assert "eht-nasta" in rader_[1]["class"] and rader_[0].get("aria-current") is None


def test_nytt_elevarende_star_bland_de_oppna(env):
    client, db = env
    logga_in(client, "EHT")
    s = _sida(client, "/eht")
    ny = s.select_one("section#arenden > details#ny.lagg-till-del")
    assert ny is not None and ny.select_one("summary").get_text(strip=True) == "Nytt elevärende"
    assert ny.select_one('form[hx-post="/api/arenden"] #ny-rubrik')
    assert [x.get("id") for x in s.select("main section.kort.eht-sektion")] == ["vantar", "arenden"]


def test_renskriv_och_fel_vid_faltet_i_app_js():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    # Renskriv: en egen rad med knappen och beskedet; knappen visar att den arbetar och går att klicka igen.
    assert "rad.className = 'renskriv-rad'" in js and "rad.append(k, notis)" in js
    assert "k.textContent = 'Renskriver …'" in js and "k.textContent = 'Renskriv'" in js
    # Beskedet hittas också i raden (förut skrevs det i knappen).
    assert "function notisFor(ram)" in js and "notis: notisFor(ram)" in js
    # Ett fel i ett rutnät står i fältets egen ruta.
    assert "/grid/.test(getComputedStyle(foralder).display) && plats.matches('.form-row')" in js


def test_nytt_elevarende_valjer_eleverna_dar_rubriken_skrivs(env):
    """Användaren 2026-10-23: eleven ska väljas där rubriken skrivs, inte först på ärendesidan."""
    client, db = env
    logga_in(client, "EHT")
    s = _sida(client, "/eht")
    ruta = s.select_one("#ny form .eht-elevval[data-elevval]")
    assert ruta.select_one("label[for=ny-elev-q]").get_text(strip=True) == "Vilken elev gäller det?"
    assert ruta.select_one("#ny-elev-q")["hx-get"] == "/eht/personer/val?ny=1"
    assert "välj vilken elev det gäller" in s.select_one("#ny .ledtext").get_text()
    # Sökningen ger bara elever, med en knapp som väljer (inget sparas än).
    import sqlite3
    c = sqlite3.connect(db)
    c.execute("INSERT INTO person (typ, namn, klass, aktiv) VALUES ('ELEV', 'Vilma Provsson', '9Z', 1)")
    c.execute("INSERT INTO person (typ, namn, klass, aktiv) VALUES ('ELEV', 'Albin Provsson', '9Z', 1)")
    c.execute("INSERT INTO person (typ, namn, titel, aktiv) VALUES ('PERSONAL', 'Vilma Lärare', 'Lärare', 1)")
    c.commit()
    vera, adam = [r[0] for r in c.execute("SELECT id FROM person WHERE namn IN ('Vilma Provsson', 'Albin Provsson') ORDER BY namn DESC")]
    c.close()
    tr = BeautifulSoup(client.get("/eht/personer/val?ny=1&q=vilma").text, "html.parser")
    knappar = tr.select("button[data-valj-elev]")
    assert [(b["data-valj-elev"], b["data-namn"], b["data-klass"]) for b in knappar] == [(str(vera), "Vilma Provsson", "9Z")]
    assert "Välj" == knappar[0].get_text(strip=True) and knappar[0]["type"] == "button"
    assert len(BeautifulSoup(client.get("/eht/personer/val?ny=1&q=9z").text, "html.parser").select("[data-valj-elev]")) == 2
    # Skapa med två valda elever: båda blir deltagare.
    r = client.post("/api/arenden", data={"typ": "FRANVARO", "rubrik": "Frånvaro, åk 9", "person_id": [str(vera), str(adam), str(vera)]},
                    headers=cid(client))
    assert r.status_code == 200, r.text
    aid = r.json()["id"]
    s = _sida(client, f"/eht/arenden/{aid}")
    namn = [a.get_text(strip=True) for a in s.select("#eht-deltagare a")]
    assert sorted(namn) == ["Albin Provsson", "Vilma Provsson"] and s.select_one("#ingen-elev") is None


def test_arende_utan_elev_sager_det(env):
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client, "FRANVARO")
    notis = _sida(client, f"/eht/arenden/{aid}").select_one("main #ingen-elev")
    assert "Ingen elev är med i ärendet än" in notis.get_text() and notis.select_one('a[href="#deltagare"]')


def test_elevvalet_kraver_eht_rollen(env):
    client, db = env
    for roll in ("ADMIN", "REVISOR"):
        logga_in(client, roll)
        r = client.get("/eht/personer/val?ny=1&q=vera", follow_redirects=False)
        assert r.status_code in (303, 403), (roll, r.status_code)


def test_elevvalet_i_app_js():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "e.target.closest('[data-valj-elev]')" in js and "dolt.name = 'person_id'" in js
    assert "if (e.key === 'Enter') e.preventDefault();" in js, "Enter i sökrutan skapar inte ärendet"
