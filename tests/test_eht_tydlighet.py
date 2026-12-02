"""Elevärendenas sidor blir tydligare (användaren 2026-10-23).

- "Fyll i med AI-stödet": en rad med en snurra syns medan AI-stödet arbetar, som på andra ställen.
- Uppgifterna i ett elevärende har nummer i den ordning de görs, och nästa uppgift är markerad.
- Nytt elevärende står överst bland de öppna ärendena, inte som en egen sektion.
- Formulera om med AI-stödet (förut Renskriv): knappen står kvar och beskedet står bredvid den (app.js).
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
    # Ändrat medvetet (beslut av användaren 2026-12-02, docs/plan/2026-12-02_ai_status_i_fraga_ai.md):
    # i stället för en lokal snurrande notis skickar formuläret data-ai-knapp till Fråga AI, och formuläret är låst.
    import json
    cfg = json.loads(form["data-ai-knapp"])
    assert cfg["id"] == f"eht-u:{aid}:{uid}" and "låser formuläret" in cfg["text"]
    assert form.select_one(".notis.ai-arbetar.skickar") is None
    css = (STATIC / "app.css").read_text(encoding="utf-8")
    assert "body:has(.eht-ai-form.htmx-request) #eht-formular" in css, "formuläret är låst medan AI-stödet fyller i"


def test_uppgifterna_har_nummer_och_nasta_ar_markerad(env):
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client, "KRANKNING")
    s = _sida(client, f"/eht/arenden/{aid}")
    rader_ = s.select("#eht-uppgifter tbody tr")
    assert [r.select_one(".eht-steg").get_text(strip=True) for r in rader_] == [str(n) for n in range(1, len(rader_) + 1)]
    assert "Dokumentera vad som hände" in rader_[0].get_text() and rader_[0].get("aria-current") == "step"  # förut "Informera rektorn": användaren 2026-10-24 tog bort utskicket, steget dokumenterar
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
    assert "Dokumentera vad som hände" in rader_[0].get_text() and rader_[0].select_one(".eht-steg").get_text(strip=True) == "✓"  # förut "Informera rektorn": användaren 2026-10-24 tog bort utskicket, steget dokumenterar
    # Steg 2 är rektorns (anmälan till huvudmannen, användaren 2026-10-24): för EHT står "Rektorn gör den", och nästa
    # för EHT är steg 3.
    assert rader_[1].select_one(".badge").get_text(strip=True) == "Rektorn gör den" and "eht-nasta" not in (rader_[1].get("class") or [])
    assert "eht-nasta" in rader_[2]["class"] and rader_[0].get("aria-current") is None


def test_nytt_elevarende_star_bland_de_oppna(env):
    client, db = env
    logga_in(client, "EHT")
    s = _sida(client, "/eht")
    # Ändrat medvetet (användaren 2026-11-02): listorna är hopfällda, så Nytt elevärende står för sig överst, alltid
    # synligt. Varje lista är en egen hopfällbar del.
    ny = s.select_one("main .eht-ny-ram > details#ny.lagg-till-del")
    assert ny is not None and ny.select_one("summary").get_text(strip=True) == "Nytt elevärende"
    assert ny.select_one('form[hx-post="/api/arenden"] #ny-rubrik')
    assert [x.get("id") for x in s.select("main details.kort.eht-sektion")] == ["vantar", "arenden"]


def test_renskriv_och_fel_vid_faltet_i_app_js():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    # Ändrat medvetet (beslut av användaren 2026-12-02, docs/plan/2026-12-02_ai_status_i_fraga_ai.md):
    # knappen hålls avaktiverad utan snurra/textbyte; Fråga AI berättar att fältet är låst medan texten formuleras om.
    assert "rad.className = 'renskriv-rad'" in js and "rad.append(k, notis)" in js
    assert "const NAMN = 'Formulera om med AI-stödet'" in js and "'Renskriv'" not in js
    assert "Jag låser fältet" in js and "k.disabled = true;" in js
    # Användaren 2026-10-23: mallen skrivs av AI-stödet utifrån ärendet (data-mall-url); den vanliga mallen är reserv.
    assert "const MNAMN = f.dataset.mallUrl ? 'Föreslå rubriker med AI-stödet' : 'Använd mallen';" in js
    assert "f.dataset.formuleraUrl || '/api/formulera'" in js and "body.set('_falt', f.name)" in js
    # Beskedet hittas också i raden (reserv när Fråga AI inte finns).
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
    # Skapa med två valda elever. Användaren 2026-10-24: ett ärende per elev (sekretess), så den andra eleven får ett
    # eget ärende i samma händelse (förut blev båda deltagare i samma ärende).
    r = client.post("/api/arenden", data={"typ": "FRANVARO", "rubrik": "Frånvaro, åk 9", "person_id": [str(vera), str(adam), str(vera)]},
                    headers=cid(client))
    assert r.status_code == 200, r.text
    aid = r.json()["id"]
    s = _sida(client, f"/eht/arenden/{aid}")
    namn = [a.get_text(strip=True) for a in s.select("#eht-deltagare a")]
    assert namn == ["Vilma Provsson"] and s.select_one("#ingen-elev") is None
    andra = s.select("#handelse li:not([aria-current]) a")
    assert len(andra) == 1, "händelsen länkar till den andra elevens ärende"
    s2 = _sida(client, andra[0]["href"])
    assert [a.get_text(strip=True) for a in s2.select("#eht-deltagare a")] == ["Albin Provsson"]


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


def _elever_9z(db):
    import sqlite3
    c = sqlite3.connect(db)
    for namn in ("Vilma Provsson", "Albin Provsson"):
        c.execute("INSERT INTO person (typ, namn, klass, aktiv) VALUES ('ELEV', ?, '9Z', 1)", (namn,))
    c.commit()
    ids = dict(c.execute("SELECT namn, id FROM person WHERE klass = '9Z'").fetchall())
    c.close()
    return ids


def test_bladdra_fram_eleven_per_klass_i_nytt_elevarende(env):
    """Användaren 2026-10-23: man vet inte alltid vad eleven heter. Bläddra per klass, inte bara söka."""
    client, db = env
    ids = _elever_9z(db)
    logga_in(client, "EHT")
    s = _sida(client, "/eht")
    knapp = s.select_one('#ny .klassval button[data-klassknapp][hx-get="/eht/personer/val?ny=1&klass=9Z"]')
    assert knapp and knapp.get_text(strip=True) == "9Z" and knapp["hx-target"] == "#ny-elevval"
    tr = BeautifulSoup(client.get("/eht/personer/val?ny=1&klass=9Z").text, "html.parser")
    assert "Klass 9Z, 2 elever" in tr.select_one(".eht-personval-rubrik").get_text()
    assert {b["data-namn"]: b["data-valj-elev"] for b in tr.select("[data-valj-elev]")} == {k: str(v) for k, v in ids.items()}
    # Utan sökning står ingen text under rutan (den stod för nära, användaren 2026-10-23).
    assert client.get("/eht/personer/val?ny=1&q=").text.strip() == ""


def test_bladdra_arenden_per_klass_och_se_eleverna(env):
    client, db = env
    ids = _elever_9z(db)
    logga_in(client, "EHT")
    med = client.post("/api/arenden", data={"typ": "FRANVARO", "rubrik": "Frånvaro, åk 9", "person_id": str(ids["Vilma Provsson"])},
                      headers=cid(client)).json()["id"]
    utan = skapa_elevarende(client)
    s = _sida(client, "/eht")
    assert s.select_one('#arenden .klassval a.klassknapp[href="/eht?status=alla&klass=9Z"]')
    assert s.select_one("#eht-sok-klass option[value=\"9Z\"]")
    rad = {r.select_one("td.nrcell a")["href"]: r for r in s.select("#eht-arenden tbody tr")}
    assert rad[f"/eht/arenden/{med}"].select_one('td[data-etikett=Elev]').get_text(" ", strip=True) == "Vilma Provsson 9Z"
    # Utan elev: ett streck i samma stil som namnen (användaren 2026-10-25: "Ingen elev än" stack ut).
    tom = rad[f"/eht/arenden/{utan}"].select_one('td[data-etikett=Elev]')
    assert tom.get_text(strip=True) == "–" and not tom.select(".eht-meta")
    s = _sida(client, "/eht?status=alla&klass=9Z")
    assert [a["href"] for a in s.select("#eht-arenden td.nrcell a")] == [f"/eht/arenden/{med}"]
    assert s.select_one('#arenden .klassval a.klassknapp.vald[aria-current="true"]').get_text(strip=True) == "9Z"


def test_deltagare_bladdras_per_klass_pa_arendesidan(env):
    client, db = env
    _elever_9z(db)
    logga_in(client, "EHT")
    aid = skapa_elevarende(client)
    s = _sida(client, f"/eht/arenden/{aid}")
    # Ändrat medvetet (2026-11-24, T2, P3-IMP-09): klassknapparna skickar &klass=9Z (som eht.html) i stället för &q=9Z.
    assert s.select_one(f'#deltagare .klassval button[hx-get="/eht/personer/val?arende={aid}&klass=9Z"]')
    tr = BeautifulSoup(client.get(f"/eht/personer/val?arende={aid}&klass=9Z").text, "html.parser")
    assert "Klass 9Z" in tr.select_one(".eht-personval-rubrik").get_text() and len(tr.select("li")) == 2


def test_rorelse_i_app_js():
    """Användaren 2026-10-23: menyer, delar som fälls ut och sidan som flyttas rör sig synligt, långsammare på slutet.
    Mindre rörelse (prefers-reduced-motion) ger det direkt."""
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "const KURVA = 'cubic-bezier(.25,.1,.25,1)';" in js and "function rulla(el, block)" in js and "function vik(d, oppna)" in js
    assert "if (LUGN.matches) { window.scrollTo({top: mal, behavior: 'instant'}); return; }" in js
    assert "scrollIntoView({block" not in js, "sidan hoppar inte längre: rulla() används"
    assert "vik(d, false)" in js, "menyerna fälls också ihop"


def test_klasskorten_har_samma_rader(env):
    """Användaren 2026-10-23: korten var olika höga. Varje klasskort har nu raden om öppna elevärenden."""
    client, db = env
    _elever_9z(db)
    logga_in(client, "EHT")
    s = _sida(client, "/eht/personer")
    kort = s.select("#klasser ul.eht-klasser li a")
    assert kort and all(k.select_one(".klass-oppna") for k in kort)
    assert "Inget öppet elevärende" in [k for k in kort if k.strong.get_text() == "9Z"][0].get_text()
