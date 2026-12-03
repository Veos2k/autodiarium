"""Gate (senior): temaväljaren för ADMIN. Rör inte filen – ändra produkten."""
import json
import re
from pathlib import Path

import diarium
from bs4 import BeautifulSoup

from test_ui_flows import env, htmx_post, hx_element, logga_in, rader  # noqa: F401

TEMAN = json.loads((Path(diarium.__file__).parent / "content" / "teman.json").read_text(encoding="utf-8"))
T = {t["id"]: t for t in TEMAN["teman"]}


def css(client, url="/tema.css"):
    r = client.get(url, follow_redirects=False)
    assert r.status_code == 200, (url, r.status_code)
    assert r.headers["content-type"].startswith("text/css")
    return r.text


def har_tema(text, tid):
    f = T[tid]["farger"]
    return all(f"--{k.replace('_', '-')}:{v}" in text.replace(" ", "") for k, v in f.items())


def csrf(client):
    return {"X-CSRF": client.cookies.get("csrf")}


def test_tema_css_ger_standardtemat_utan_inloggning(env):
    client, _ = env
    t = css(client)
    assert ":root" in t and har_tema(t, TEMAN["standard"])
    assert "--font:" in t.replace(" ", "") and "--radie:" in t.replace(" ", "") and "--skugga:" in t.replace(" ", "")
    assert "color-scheme:light" in t.replace(" ", "")


def test_forhandsvisning_sparar_inget(env):
    client, _ = env
    assert har_tema(css(client, "/tema.css?tema=galax"), "galax")
    assert "color-scheme:dark" in css(client, "/tema.css?tema=galax").replace(" ", "")
    assert har_tema(css(client), TEMAN["standard"])
    # Okänt tema i adressen: standardtemat, aldrig fritext i CSS:en.
    t = css(client, "/tema.css?tema=%7D%20body%7Bdisplay:none")
    assert har_tema(t, TEMAN["standard"]) and "display:none" not in t


def test_installningssidan_bara_for_admin(env):
    client, _ = env
    for roll, vantat in (("BESLUTSFATTARE", 403), ("REVISOR", 403)):
        client.cookies.clear()
        logga_in(client, roll)
        assert client.get("/installningar", follow_redirects=False).status_code == vantat
        assert "/installningar" not in client.get("/hjalp", follow_redirects=False).text
    client.cookies.clear()
    assert client.get("/installningar", follow_redirects=False).status_code in (302, 303, 401)
    logga_in(client, "SYSADMIN")
    assert 'href="/installningar"' in client.get("/", follow_redirects=False).text


def test_sidan_visar_alla_teman_med_provbild(env):
    client, _ = env
    logga_in(client, "SYSADMIN")
    s = BeautifulSoup(client.get("/installningar", follow_redirects=False).text, "html.parser")
    assert len(s.find_all("h1")) == 1
    form = s.select_one("form[hx-post='/api/installningar/tema']")
    assert form is not None
    # Ändrat medvetet (beslut av användaren 2026-12-03): 16 utvalda teman med bredd visas direkt,
    # och resterande teman i teman.json ligger i en hopfälld utfällbar del ("Fler teman") under.
    direkt = form.select(":scope > .temagrid > .temakort")
    assert len(direkt) == 16
    fler = form.select_one("details.fler-teman")
    assert fler is not None and not fler.has_attr("open")
    assert "Fler teman" in fler.select_one("summary").get_text()
    ovriga = fler.select(".temagrid > .temakort")
    assert len(ovriga) == len(T) - 16
    kort = direkt + ovriga
    assert len(kort) == len(T)
    valda = []
    sedda = set()
    for k in kort:
        radio = k.select_one("input[type=radio][name=tema]")
        assert radio is not None and radio["value"] in T
        assert radio["value"] not in sedda, f"dubblett: {radio['value']}"
        sedda.add(radio["value"])
        t = T[radio["value"]]
        assert t["namn"] in k.get_text() and t["beskrivning"] in k.get_text()
        # Radion har en synlig etikett (WCAG 1.3.1 / 4.1.2).
        assert k.name == "label" or k.find("label") is not None
        prov = k.select_one(".temaprov")
        assert prov is not None
        stil = " ".join(sp.get("style", "") for sp in prov.find_all("span")).lower()
        for nyckel in ("bg", "surface", "primary", "text"):
            assert t["farger"][nyckel] in stil, (t["id"], nyckel)
        # Temat byts direkt vid klick. Ingen särskild förhandsvisning behövs.
        assert "Förhandsvisa" not in k.get_text()
        if radio.has_attr("checked"):
            valda.append(radio["value"])
    assert sedda == set(T)
    assert valda == [TEMAN["standard"]]
    # De 16 utvalda har både ljusa och mörka teman.
    direkt_ids = [k.select_one("input[name=tema]")["value"] for k in direkt]
    assert any(T[tid]["mork"] for tid in direkt_ids) and any(not T[tid]["mork"] for tid in direkt_ids)


def test_forhandsvisa_pa_installningssidan(env):
    client, _ = env
    logga_in(client, "SYSADMIN")
    s = BeautifulSoup(client.get("/installningar?tema=lingon", follow_redirects=False).text, "html.parser")
    assert s.select_one('link[href="/tema.css?tema=lingon"]') is not None
    assert "Förhandsvisning" in s.get_text()
    assert s.select_one("input[name=tema][value=lingon]").has_attr("checked")
    # Förhandsvisning av ett tema i Fler teman öppnar delen direkt så kortet syns.
    assert s.select_one("details.fler-teman").has_attr("open")
    # Förhandsvisningen ändrar inte det sparade temat.
    assert har_tema(css(client), TEMAN["standard"])


def test_admin_byter_tema_via_formularet(env):
    client, db = env
    logga_in(client, "SYSADMIN")
    sida = client.get("/installningar?tema=midnatt", follow_redirects=False).text
    form = BeautifulSoup(sida, "html.parser").select_one("form[hx-post='/api/installningar/tema']")
    fore = rader(db, "SELECT COUNT(*) FROM audit_logg")
    r = htmx_post(client, sida, form)
    assert r.status_code < 400, r.text
    assert har_tema(css(client), "midnatt")
    assert rader(db, "SELECT COUNT(*) FROM audit_logg") == fore + 1
    client.cookies.clear()
    assert har_tema(css(client), "midnatt"), "temat gäller alla, även inloggningssidan"


def test_fel_tema_och_fel_roll_nekas(env):
    client, _ = env
    logga_in(client, "SYSADMIN")
    assert client.post("/api/installningar/tema", data={"tema": "finnsinte"}, headers=csrf(client)).status_code == 400
    assert client.post("/api/installningar/tema", data={"tema": "lavendel"}).status_code == 403  # utan CSRF
    client.cookies.clear()
    logga_in(client, "BESLUTSFATTARE")
    assert client.post("/api/installningar/tema", data={"tema": "lavendel"}, headers=csrf(client)).status_code == 403
    assert har_tema(css(client), TEMAN["standard"])


def test_trasigt_varde_i_installningar_ger_standardtema(env):
    client, _ = env
    logga_in(client, "SYSADMIN")
    client.put("/api/installningar", json={"tema": "x;}body{display:none"}, headers=csrf(client))
    t = css(client)
    assert har_tema(t, TEMAN["standard"]) and "display:none" not in t


def test_alla_teman_kan_hamtas(env):
    client, _ = env
    for tid in T:
        t = css(client, f"/tema.css?tema={tid}")
        assert har_tema(t, tid), tid
        assert re.search(r"color-scheme:\s*" + ("dark" if T[tid]["mork"] else "light"), t), tid


def test_forhandsvisning_med_trasigt_id_ekas_inte(env):
    client, _ = env
    logga_in(client, "SYSADMIN")
    t = client.get('/installningar?tema="><script>alert(1)</script>', follow_redirects=False).text
    assert "<script>alert" not in t and "Förhandsvisning" not in t


def test_tema_css_har_bilden(env):
    """Bildtemat ger --bild (stilla, arbetssidorna) och --bild-levande (rör sig, bara inloggningssidan).
    Den animerade bakgrunden på arbetssidorna tog mycket CPU (användaren 2026-10-11). Färgteman ger --bild:none."""
    client, _ = env
    t = css(client, "/tema.css?tema=norrsken").replace(" ", "")
    # ?v= är filens hash: en ny bild får en ny adress, så att webbläsaren och Cloudflare hämtar den (2026-10-15).
    assert re.search(r"--bild:url\(/tema-bild/norrsken\.svg\?v=[0-9a-f]{10}\)", t)
    assert re.search(r"--bild-levande:url\(/static/teman/norrsken\.svg\?v=[0-9a-f]{10}\)", t)
    assert client.get("/static/teman/norrsken.svg").status_code == 200
    stilla = client.get("/tema-bild/norrsken.svg")
    assert stilla.status_code == 200 and stilla.headers["content-type"].startswith("image/svg+xml")
    assert "animation-play-state:paused!important" in stilla.text
    for fel in ("finns-inte.svg", "..%2Fapp.css", "teman.json"):
        assert client.get(f"/tema-bild/{fel}").status_code == 404
    assert "--bild:none" in css(client, "/tema.css?tema=lingon").replace(" ", "")
    app_css = (Path(diarium.__file__).parent / "static" / "app.css").read_text(encoding="utf-8")
    assert "body:has(.inlogg) { background: var(--bild-levande)" in app_css


def test_systemadmin_med_eget_tema_far_veta_varfor_inget_byts(env):
    """Med ett eget tema ser man inte systemtemat. Sidan säger det och erbjuder att följa systemtemat
    (användaren 2026-10-15, provat som Sam Systemadmin)."""
    client, db = env
    logga_in(client, "SYSADMIN")
    assert client.post("/api/konto/tema", data={"tema": "midnatt"}, headers=csrf(client)).status_code < 400
    sida = BeautifulSoup(client.get("/installningar").text, "html.parser")
    assert "eget tema" in sida.select_one("#utseende").get_text()
    knapp = sida.select_one("form.eget-tema-av")
    assert knapp and knapp.select_one("input[name=tema]")["value"] == ""
    svar = client.post("/api/installningar/tema", data={"tema": "lavendel"}, headers=csrf(client)).text
    assert "eget tema" in svar and har_tema(css(client), "midnatt")
    assert client.post("/api/konto/tema", data={"tema": ""}, headers=csrf(client)).status_code < 400
    assert har_tema(css(client), "lavendel")
    assert BeautifulSoup(client.get("/installningar").text, "html.parser").select_one("form.eget-tema-av") is None
