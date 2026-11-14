"""Skapa: en fråga, en del i taget (docs/plan/2026-11-14_skapa.md, beslut av användaren 2026-11-14)."""
import os
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401

DELAR = ["steg1", "anteckning", "nytt-arende", "ny-begaran"]


def _sida(client, url="/skapa"):
    return BeautifulSoup(client.get(url, follow_redirects=False).text, "html.parser")


def _oppna(s):
    return [d["id"] for d in s.select("details.skapa-del") if d.has_attr("open")]


def test_en_fraga_och_fyra_delar_bara_filer_oppen(env):
    """A: frågan överst, fyra delar i en grupp (name=skapa), bara Filer öppen första gången. Alla formulär finns."""
    client, _ = env
    logga_in(client, "ADMIN")
    s = _sida(client)
    assert s.select_one("h2.skapa-fraga").get_text(strip=True) == "Vad vill du lägga in?"
    delar = s.select("details.skapa-del")
    assert [d["id"] for d in delar] == DELAR
    assert all(d.get("name") == "skapa" for d in delar)
    assert [d.select_one("summary .sum-rubrik").get_text(strip=True) for d in delar] == \
        ["Filer", "Tjänsteanteckning", "Nytt ärende", "Begäran om handlingar"]
    assert _oppna(s) == ["steg1"]
    for post in ("/api/skapa/filer", "/api/skapa/anteckning", "/api/arenden", "/api/begaran"):
        assert s.select_one(f'details.skapa-del form[hx-post="{post}"]') is not None, post


def test_adressen_och_minnet_valjer_delen(env):
    """A: ?vad= öppnar den delen; annars den personen öppnade senast."""
    client, _ = env
    logga_in(client, "ADMIN")
    for vad, id_ in (("anteckning", "anteckning"), ("arende", "nytt-arende"), ("begaran", "ny-begaran"), ("filer", "steg1")):
        assert _oppna(_sida(client, f"/skapa?vad={vad}")) == [id_], vad
    h = {"X-CSRF": client.cookies.get("csrf", "")}
    assert client.post("/api/konto/oppna-delar", data={"nyckel": "skapa-begaran", "oppen": "1"}, headers=h).status_code < 400
    assert _oppna(_sida(client)) == ["ny-begaran"]
    assert _oppna(_sida(client, "/skapa?vad=anteckning")) == ["anteckning"], "adressen går före minnet"


def test_filfragorna_och_stegraden_ligger_i_filer(env):
    """B och C: frågorna om filerna står i .efter-filer (visas när filerna är valda), stegraden i delen Filer.
    E: förklaringarna är ?-ikoner, inte text som alltid syns. F: inga fasetiketter."""
    client, _ = env
    logga_in(client, "ADMIN")
    s = _sida(client)
    f = s.select_one("#steg1 form")
    efter = f.select_one(".efter-filer")
    for sel in ("input[name=riktning]", "#skapa-kanal", "#skapa-datum", "button[type=submit]"):
        assert efter.select_one(sel) is not None, sel
    assert f.select_one("#skapa-filer").find_parent(class_="efter-filer") is None
    assert s.select_one("#steg1 > ol.steg") is not None and len(s.select("ol.steg")) == 1
    text = " ".join(s.select_one("main").get_text(" ").split())
    assert "TF 2 kap. 10 §" in text  # finns kvar, i ?-rutan
    tf = [d for d in s.select("#steg1 details.hjalp") if "TF 2 kap. 10 §" in d.get_text()]
    assert tf and tf[0].find_parent("legend")
    datum = [d for d in s.select("#steg1 details.hjalp") if "fredagens datum" in d.get_text()]
    assert datum and datum[0].find_parent(class_="etikett-rad")
    assert not s.select("main p.fas"), "inga fasetiketter"


def test_vagar_in_bara_som_lank_och_bara_for_registratorn(env):
    """D: tabellen finns inte på Skapa. Registratorn har länken Alla vägar in; beslutsfattaren har inte Inställningar."""
    client, _ = env
    logga_in(client, "ADMIN")
    s = _sida(client)
    assert s.select_one("#kallor") is None and "Kommer senare" not in s.get_text()
    assert s.select_one('a[href="/installningar#kallor"]') is not None
    client.cookies.clear()
    logga_in(client, "BESLUTSFATTARE")
    s = _sida(client)
    assert _oppna(s) == ["steg1"] and s.select_one('a[href="/installningar#kallor"]') is None


def test_revisorn_far_inte_skapa(env):
    client, _ = env
    logga_in(client, "REVISOR")
    assert client.get("/skapa", follow_redirects=False).status_code == 403


def test_granska_efter_registreringen_har_stegraden_overst(env):
    """C: efter Registrera filerna står stegraden överst med Granska som pågående steg, och delarna visas inte."""
    client, _ = env
    logga_in(client, "ADMIN")
    h = {"X-CSRF": client.cookies.get("csrf", ""), "HX-Request": "true"}
    r = client.post("/api/skapa/filer", files=[("filer", ("a.txt", b"Ett brev om skolskjuts", "text/plain"))],
                    data={"riktning": "INKOMMEN", "kanal": "BREV"}, headers=h)
    assert r.status_code == 200, r.text
    s = _sida(client, r.headers["HX-Redirect"].split("#")[0])
    assert s.select_one("#steg2") is not None and not s.select("details.skapa-del")
    assert s.select_one('ol.steg li[aria-current="step"]').get_text(strip=True).startswith("Granska")
