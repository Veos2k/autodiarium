"""Elevärendenas sidor: tydlighet, elevval per klass, klara ärenden i listan och uppgifter först efter tilldelning.

Samlar tidigare separata filer (test_eht_avsluta_lista, test_eht_uppgift_efter_ta) med 100 % bevarade kontroller."""
import json
import os
import sqlite3
import sys
from pathlib import Path

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_eht import byt  # noqa: E402
from test_eht_anmal import _skicka, falsk_ai, nollstall  # noqa: E402,F401
from test_eht_formular import INFORMERA, nytt_krankningsarende, skicka, uppgift  # noqa: E402
from test_elevarende_p0 import cid, env, id_for_roll, logga_in, rader, skapa_elevarende  # noqa: E402,F401

STATIC = Path(__file__).resolve().parents[1] / "src" / "diarium" / "static"


def _sida(client, url):
    r = client.get(url)
    assert r.status_code == 200, (url, r.status_code)
    return BeautifulSoup(r.text, "html.parser")


def _elever_9z(db):
    c = sqlite3.connect(db)
    for namn in ("Vilma Provsson", "Albin Provsson"):
        c.execute("INSERT INTO person (typ, namn, klass, aktiv) VALUES ('ELEV', ?, '9Z', 1)", (namn,))
    c.commit()
    ids = dict(c.execute("SELECT namn, id FROM person WHERE klass = '9Z'").fetchall())
    c.close()
    return ids


def test_app_js_och_css_kontrakt_for_eht_tydlighet():
    """Samlar alla rena JS/CSS-kontroller: renskriv/fel-vid-fält, elevval, rörelse/prefers-reduced-motion och AI-lås."""
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    css = (STATIC / "app.css").read_text(encoding="utf-8")
    assert "body:has(.eht-ai-form.htmx-request) #eht-formular" in css
    assert "rad.className = 'renskriv-rad'" in js and "rad.append(k, notis)" in js
    assert "const NAMN = 'Formulera om med AI-stödet'" in js and "'Renskriv'" not in js
    assert "Jag låser fältet" in js and "k.disabled = true;" in js
    assert "const MNAMN = f.dataset.mallUrl ? 'Föreslå rubriker med AI-stödet' : 'Använd mallen';" in js
    assert "f.dataset.formuleraUrl || '/api/formulera'" in js and "body.set('_falt', f.name)" in js
    assert "function notisFor(ram)" in js and "notis: notisFor(ram)" in js
    assert "/grid/.test(getComputedStyle(foralder).display) && plats.matches('.form-row')" in js
    assert "e.target.closest('[data-valj-elev]')" in js and "dolt.name = 'person_id'" in js
    assert "if (e.key === 'Enter') e.preventDefault();" in js
    assert "const KURVA = 'cubic-bezier(.25,.1,.25,1)';" in js and "function rulla(el, block)" in js and "function vik(d, oppna)" in js
    assert "if (LUGN.matches) { window.scrollTo({top: mal, behavior: 'instant'}); return; }" in js
    assert "scrollIntoView({block" not in js and "vik(d, false)" in js


def test_uppgifter_nummerordning_nasta_och_ai_knapp(env):
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client, "KRANKNING")
    uid = rader(db, "SELECT id FROM arende_uppgift WHERE arende_id = ? AND mall = 'INFORMERA_REKTOR'", (aid,))
    sf = _sida(client, f"/eht/arenden/{aid}/uppgifter/{uid}")
    form = sf.select_one(f'form.eht-ai-form[hx-post="/api/eht/arenden/{aid}/uppgifter/{uid}/ai"]')
    assert form.select_one("button").get_text(strip=True) == "Fyll i med AI-stödet"
    cfg = json.loads(form["data-ai-knapp"])
    assert cfg["id"] == f"eht-u:{aid}:{uid}" and "låser formuläret" in cfg["text"]
    assert form.select_one(".notis.ai-arbetar.skickar") is None

    s = _sida(client, f"/eht/arenden/{aid}")
    rader_ = s.select("#eht-uppgifter tbody tr")
    assert [r.select_one(".eht-steg").get_text(strip=True) for r in rader_] == [str(n) for n in range(1, len(rader_) + 1)]
    assert "Dokumentera vad som hände" in rader_[0].get_text() and rader_[0].get("aria-current") == "step"
    assert rader_[0].select_one(".eht-nasta-bricka").get_text(strip=True) == "Nästa"
    assert len(s.select("#eht-uppgifter tr.eht-nasta")) == 1
    assert "Gör uppgifterna i nummerordning" in s.select_one("#uppgifter .ledtext").get_text()
    c = sqlite3.connect(db)
    c.execute("UPDATE arende_uppgift SET klar_at = '2026-10-23T10:00:00+02:00' WHERE id = ?", (uid,))
    c.commit()
    c.close()
    s2 = _sida(client, f"/eht/arenden/{aid}")
    rader2 = s2.select("#eht-uppgifter tbody tr")
    assert "Dokumentera vad som hände" in rader2[0].get_text() and rader2[0].select_one(".eht-steg").get_text(strip=True) == "✓"
    assert rader2[1].select_one(".badge").get_text(strip=True) == "Rektorn gör den" and "eht-nasta" not in (rader2[1].get("class") or [])
    assert "eht-nasta" in rader2[2]["class"] and rader2[0].get("aria-current") is None


def test_elevval_klassbladdring_klasskort_och_t3(env):
    """Nytt elevärende med elevval, ett ärende per elev, bläddra per klass i formulär/lista/deltagare, klasskort och T3."""
    client, db = env
    ids = _elever_9z(db)
    c = sqlite3.connect(db)
    c.execute("INSERT INTO person (typ, namn, titel, aktiv) VALUES ('PERSONAL', 'Vilma Lärare', 'Lärare', 1)")
    c.commit()
    c.close()
    vera, adam = ids["Vilma Provsson"], ids["Albin Provsson"]

    logga_in(client, "EHT")
    s_eht = _sida(client, "/eht")
    ny = s_eht.select_one("main .eht-ny-ram > details#ny.lagg-till-del")
    assert ny is not None and ny.select_one("summary").get_text(strip=True) == "Nytt elevärende"
    assert ny.select_one('form[hx-post="/api/arenden"] #ny-rubrik')
    assert [x.get("id") for x in s_eht.select("main details.kort.eht-sektion")] == ["vantar", "arenden"]

    ruta = s_eht.select_one("#ny form .eht-elevval[data-elevval]")
    assert ruta.select_one("label[for=ny-elev-q]").get_text(strip=True) == "Vilken elev gäller det?"
    assert ruta.select_one("#ny-elev-q")["hx-get"] == "/eht/personer/val?ny=1"
    # Etiketten ovan säger redan att man väljer elev. Ledtexten säger det som inte syns (GD3, 2026-12-22).
    assert "varje elev ett eget ärende" in s_eht.select_one("#ny .ledtext").get_text()
    knapp9 = s_eht.select_one('#ny .klassval button[data-klassknapp][hx-get="/eht/personer/val?ny=1&klass=9Z"]')
    assert knapp9 and knapp9.get_text(strip=True) == "9Z" and knapp9["hx-target"] == "#ny-elevval"

    # Klasskort (före några ärenden i 9Z).
    kort = _sida(client, "/eht/personer").select("#klasser ul.eht-klasser li a")
    assert kort and all(k.select_one(".klass-oppna") for k in kort)
    assert "Inget öppet elevärende" in [k for k in kort if k.strong.get_text() == "9Z"][0].get_text()

    # Sökning och klassbläddring i elevvalet.
    tr_v = BeautifulSoup(client.get("/eht/personer/val?ny=1&q=vilma").text, "html.parser")
    knappar = tr_v.select("button[data-valj-elev]")
    assert [(b["data-valj-elev"], b["data-namn"], b["data-klass"]) for b in knappar] == [(str(vera), "Vilma Provsson", "9Z")]
    assert "Välj" == knappar[0].get_text(strip=True) and knappar[0]["type"] == "button"
    assert len(BeautifulSoup(client.get("/eht/personer/val?ny=1&q=9z").text, "html.parser").select("[data-valj-elev]")) == 2
    tr_k = BeautifulSoup(client.get("/eht/personer/val?ny=1&klass=9Z").text, "html.parser")
    assert "Klass 9Z, 2 elever" in tr_k.select_one(".eht-personval-rubrik").get_text()
    assert {b["data-namn"]: b["data-valj-elev"] for b in tr_k.select("[data-valj-elev]")} == {k: str(v) for k, v in ids.items()}
    assert client.get("/eht/personer/val?ny=1&q=").text.strip() == ""

    # Skapa med två elever -> ett ärende per elev länkade i samma händelse.
    r = client.post("/api/arenden", data={"typ": "FRANVARO", "rubrik": "Frånvaro, åk 9", "person_id": [str(vera), str(adam), str(vera)]},
                    headers=cid(client))
    assert r.status_code == 200, r.text
    aid = r.json()["id"]
    sa = _sida(client, f"/eht/arenden/{aid}")
    assert [a.get_text(strip=True) for a in sa.select("#eht-deltagare a")] == ["Vilma Provsson"] and sa.select_one("#ingen-elev") is None
    andra = sa.select("#handelse li:not([aria-current]) a")
    assert len(andra) == 1
    assert [a.get_text(strip=True) for a in _sida(client, andra[0]["href"]).select("#eht-deltagare a")] == ["Albin Provsson"]

    # Ärende utan elev + deltagarbläddring per klass + klassfilter i ärendelistan.
    utan = skapa_elevarende(client, "FRANVARO")
    su = _sida(client, f"/eht/arenden/{utan}")
    notis = su.select_one("main #ingen-elev")
    assert "Ingen elev är med i ärendet än" in notis.get_text() and notis.select_one('a[href="#deltagare"]')
    assert su.select_one(f'#deltagare .klassval button[hx-get="/eht/personer/val?arende={utan}&klass=9Z"]')
    tr_d = BeautifulSoup(client.get(f"/eht/personer/val?arende={utan}&klass=9Z").text, "html.parser")
    assert "Klass 9Z" in tr_d.select_one(".eht-personval-rubrik").get_text() and len(tr_d.select("li")) == 2

    s_list = _sida(client, "/eht")
    assert s_list.select_one('#arenden .klassval a.klassknapp[href="/eht?status=alla&klass=9Z"]')
    assert s_list.select_one('#eht-sok-klass option[value="9Z"]')
    rad = {r_.select_one("td.nrcell a")["href"]: r_ for r_ in s_list.select("#eht-arenden tbody tr")}
    assert rad[f"/eht/arenden/{aid}"].select_one('td[data-etikett=Elev]').get_text(" ", strip=True) == "Vilma Provsson 9Z"
    tom = rad[f"/eht/arenden/{utan}"].select_one('td[data-etikett=Elev]')
    assert tom.get_text(strip=True) == "–" and not tom.select(".eht-meta")
    s9 = _sida(client, "/eht?status=alla&klass=9Z")
    assert set(a["href"] for a in s9.select("#eht-arenden td.nrcell a")) >= {f"/eht/arenden/{aid}"}
    assert f"/eht/arenden/{utan}" not in [a["href"] for a in s9.select("#eht-arenden td.nrcell a")]
    assert s9.select_one('#arenden .klassval a.klassknapp.vald[aria-current="true"]').get_text(strip=True) == "9Z"

    # T3: elevvalet kräver EHT-rollen.
    for roll in ("ADMIN", "REVISOR"):
        logga_in(client, roll)
        assert client.get("/eht/personer/val?ny=1&q=vera", follow_redirects=False).status_code in (303, 403), roll


def test_klart_arende_avslutas_i_listan_och_fargkodning(env):
    """Tidigare test_eht_avsluta_lista.py: klara ärenden avslutas direkt i listan + konsekvent färgkodning (T1, T3, T4)."""
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    annat = nytt_krankningsarende(client)
    utan = nytt_krankningsarende(client)
    for a_ in (aid, annat):
        assert client.post(f"/api/eht/arenden/{a_}/ta", headers=cid(client)).status_code == 200
    assert rader(db, "SELECT tilldelad_id FROM arende WHERE id = ?", (aid,)) == id_for_roll(db, "EHT")
    assert skicka(client, aid, uppgift(db, aid, "INFORMERA_REKTOR"), INFORMERA).status_code == 200
    with sqlite3.connect(db) as c:
        c.execute("UPDATE arende_uppgift SET klar_at = '2026-11-02T10:00:00+01:00' WHERE arende_id = ? AND klar_at IS NULL", (aid,))
        c.execute("UPDATE arende_uppgift SET tidsmal_at = date('now', 'localtime') WHERE arende_id = ?", (annat,))
        c.execute("UPDATE arende_uppgift SET tidsmal_at = date('now', '+30 days') WHERE arende_id = ?", (utan,))
        c.execute("UPDATE arende SET tilldelad_id = NULL WHERE id = ?", (utan,))

    s = _sida(client, "/eht")
    # Samma färg betyder samma sak (Senast i dag = .idag, utan ansvarig = .info).
    rubrik = s.select_one("#arenden > summary")
    assert "1 senast i dag" in rubrik.select_one(".bricka.idag").get_text()
    assert "utan ansvarig" in rubrik.select_one(".bricka.info").get_text() and not rubrik.select(".bricka.varning")
    rad_a = s.find(id="arenden").find("a", href=f"/eht/arenden/{annat}").find_parent("tr")
    assert rad_a.select_one(".datumcell .bricka.idag").get_text() == "Senast i dag"
    assert s.select_one("#vantar > summary .bricka.idag")

    # Klart ärende står först i Väntar på dig med direkt Avsluta-formulär.
    vantar = s.find(id="vantar")
    assert "1 klar att avsluta" in vantar.select_one("summary .bricka.ok").get_text()
    kort = vantar.select(".vantar-grupp")
    assert kort[0]["id"] == f"kort-{aid}" and "vantar-klar" in kort[0]["class"]
    form = kort[0].select_one(".vantar-avsluta form")
    assert form["hx-post"] == f"/api/arenden/{aid}/avsluta?stanna=1" and form.select_one("button").get_text(strip=True) == "Avsluta ärendet"
    assert "Inga uppgifter för dig" not in kort[0].get_text() and vantar.find(id=f"kort-{annat}").select_one(".vantar-avsluta") is None
    byt(client, "REVISOR")
    assert client.post(f"/api/arenden/{aid}/avsluta?stanna=1", data={"anteckning": "Utrett."}, headers=cid(client)).status_code in (403, 404)
    assert rader(db, "SELECT status FROM arende WHERE id = ?", (aid,)) == "OPPEN"
    byt(client, "EHT")
    r_av = client.post(f"/api/arenden/{aid}/avsluta?stanna=1", data={"anteckning": "Utrett och åtgärdat."}, headers=cid(client))
    assert r_av.status_code == 200 and r_av.headers.get("HX-Refresh") == "true" and "HX-Redirect" not in r_av.headers
    assert rader(db, "SELECT status FROM arende WHERE id = ?", (aid,)) == "AVSLUTAD" and _sida(client, "/eht").find(id=f"kort-{aid}") is None
    with sqlite3.connect(db) as c:
        c.execute("UPDATE arende_uppgift SET klar_at = '2026-11-02T10:00:00+01:00' WHERE arende_id = ? AND klar_at IS NULL", (annat,))
    r_av2 = client.post(f"/api/arenden/{annat}/avsluta", data={"anteckning": "Utrett och åtgärdat."}, headers=cid(client))
    assert r_av2.status_code == 200 and r_av2.headers.get("HX-Redirect") == f"/eht/arenden/{annat}"


def test_agaren_far_notis_nar_rektorn_anmalt(env):
    """Tidigare test_eht_avsluta_lista.py: ansvarig får notis när rektorn anmält och alla övriga steg är klara."""
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    assert client.post(f"/api/eht/arenden/{aid}/ta", headers=cid(client)).status_code == 200
    assert skicka(client, aid, uppgift(db, aid, "INFORMERA_REKTOR"), INFORMERA).status_code == 200
    with sqlite3.connect(db) as c:
        c.execute("UPDATE arende_uppgift SET klar_at = '2026-11-02T10:00:00+01:00' WHERE arende_id = ? AND klar_at IS NULL "
                  "AND COALESCE(mall, '') != 'ANMAL_HUVUDMAN'", (aid,))
    byt(client, "BESLUTSFATTARE")
    assert client.post(f"/api/eht/arenden/{aid}/huvudman", data={"granskad": "1"}, headers=cid(client)).status_code == 200
    eva = id_for_roll(db, "EHT")
    assert rader(db, "SELECT skal || ' ' || lank FROM notis WHERE anvandare_id = ? AND skal LIKE 'eht_%'", (eva,)) == \
        f"eht_klar_att_avsluta /eht/arenden/{aid}#avsluta"
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE anvandare_id = ? AND skal LIKE 'eht_%avsluta%'",
                 (id_for_roll(db, "BESLUTSFATTARE"),)) == 0


def test_uppgifter_forst_efter_att_nagon_tagit_eller_tilldelats_arendet(env, monkeypatch):
    """Tidigare test_eht_uppgift_efter_ta.py: inga manuella uppgifter innan ärendet tas/tilldelas + REVISOR 404 (T3)."""
    client, db = env
    falsk_ai(monkeypatch)
    aid = _skicka(client, db)
    aid2 = _skicka(client, db)
    eva, bo = id_for_roll(db, "EHT"), id_for_roll(db, "BESLUTSFATTARE")

    def lagg_till(a_):
        return client.post(f"/api/arenden/{a_}/uppgift", data={"text": "Ringa hem", "ansvarig": str(eva),
                                                               "tidsmal_at": "2027-06-01"}, headers=cid(client))

    # T3: revisorn får 404.
    logga_in(client, "REVISOR")
    assert lagg_till(aid).status_code == 404
    assert rader(db, "SELECT COUNT(*) FROM arende_uppgift WHERE arende_id = ? AND text = 'Ringa hem'", (aid,)) == 0

    # EHT: blockerat före "Jag tar ärendet", sedan skapas malluppgifter och manuella uppgifter fungerar.
    logga_in(client, "EHT")
    sek = _sida(client, f"/eht/arenden/{aid}").find(id="uppgifter")
    assert not sek.find(id="lagg-till-uppgift") and "när någon tar ärendet" in sek.find(id="uppgifter-vantar").get_text()
    r409 = lagg_till(aid)
    assert r409.status_code == 409 and "Ingen har tagit ärendet" in r409.text
    assert rader(db, "SELECT count(*) FROM arende_uppgift WHERE arende_id = ?", (aid,)) == 0
    assert client.post(f"/api/eht/arenden/{aid}/ta", headers=cid(client)).status_code == 200
    mall = rader(db, "SELECT count(*) FROM arende_uppgift WHERE arende_id = ?", (aid,))
    assert mall > 0 and _sida(client, f"/eht/arenden/{aid}").find(id="uppgifter").find(id="lagg-till-uppgift")
    assert lagg_till(aid).status_code == 200
    assert rader(db, "SELECT count(*) FROM arende_uppgift WHERE arende_id = ?", (aid,)) == mall + 1

    # Att sätta ansvarig via /tilldela skapar också uppgiftslistan en gång utan dubbletter.
    assert client.post(f"/api/arenden/{aid2}/tilldela", data={"tilldelad_id": str(eva)}, headers=cid(client)).status_code in (200, 204)
    mall2 = rader(db, "SELECT count(*) FROM arende_uppgift WHERE arende_id = ?", (aid2,))
    assert mall2 > 0 and rader(db, "SELECT count(*) FROM arende_uppgift WHERE arende_id = ? AND ansvarig = ?", (aid2, eva)) > 0
    assert client.post(f"/api/arenden/{aid2}/tilldela", data={"tilldelad_id": str(bo)}, headers=cid(client)).status_code in (200, 204)
    assert rader(db, "SELECT count(*) FROM arende_uppgift WHERE arende_id = ?", (aid2,)) == mall2
