"""Tester för hjälpsidorna (/hjalp), markdown-rendering, innehållskontroller, länkar och publik design.

Samlar tidigare test_hjalp.py, test_hjalp_lankar.py och test_hjalp_design_och_innehall.py."""
import hashlib
import json
import os
import re

import pytest
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

import diarium.katalog as katalog
import diarium.ui as ui
from test_ui_flows import env, logga_in  # noqa: F401

CONTENT_DIR = katalog.CONTENT_DIR


@pytest.fixture
def db_path(tmp_path):
    from diarium.db import connect
    path = str(tmp_path / "test.db")
    os.environ["DIARIUM_DB"] = path
    os.environ["DIARIUM_STORE"] = str(tmp_path / "objects")
    conn = connect(path)
    token_hash = hashlib.sha256("testadmin".encode()).hexdigest()
    conn.execute("INSERT INTO anvandare (namn, roll, token_hash) VALUES (?, ?, ?)",
                 ("Test Admin", "ADMIN", token_hash))
    conn.commit()
    conn.close()
    return path


@pytest.fixture
def test_client(db_path):
    from diarium.api import app
    return TestClient(app)


def test_hjalp_markdown_filer_frontmatter_mcp_och_sok():
    """Samlar alla rena enhets- och filkontroller för markdown, content-mappar, frontmatter, MCP och hjalp_sok."""
    from diarium.chatt import hjalp_sok
    from diarium.katalog import las_frontmatter
    from diarium.mcp_server import manual_hjalp

    # Markdown-rendering och HTML-escape.
    esc = ui.render_markdown("<script>alert('xss')</script>")
    assert "&lt;script&gt;" in esc and "<script>" not in esc
    assert "<h1>Title</h1>" in ui.render_markdown("# Title")
    lst = ui.render_markdown("- Item 1\n- Item 2")
    assert "<li>Item 1</li>" in lst and "<li>Item 2</li>" in lst
    lt = ui.render_markdown("a < b")
    assert "a &lt; b" in lt and "&amp;lt;" not in lt

    # Content-mappar, onboarding, rubriker, rendering och frontmatter-variabler.
    onboarding = os.path.join(CONTENT_DIR, "onboarding.md")
    assert os.path.exists(onboarding)
    assert len([line for line in open(onboarding, encoding="utf-8").read().split("\n") if line.startswith("# ")]) == 1
    for mapp in ("handbok", "externa", "dokument"):
        mapp_path = os.path.join(CONTENT_DIR, mapp)
        assert os.path.exists(mapp_path) and len(os.listdir(mapp_path)) >= 1
        for f in os.listdir(mapp_path):
            if not f.endswith(".md"):
                continue
            full_path = os.path.join(mapp_path, f)
            content = open(full_path, encoding="utf-8").read()
            headings = [line for line in content.split("\n") if line.startswith("# ")]
            assert len(headings) == 1, f"{full_path}: expected 1 heading, got {len(headings)}"
            ui.render_markdown(content)
            if mapp == "dokument":
                front, body = las_frontmatter(content)
                vars_in_body = set(re.findall(r"\{\{(\w+)\}\}", body))
                varlist = front.get("variabler", "[]")
                vars_in_fm = set(json.loads(varlist) if isinstance(varlist, str) else varlist)
                assert vars_in_body == vars_in_fm, (f, vars_in_body ^ vars_in_fm)

    # MCP-resurs och AI-hjälpsökning (tidigare test_hjalp_lankar.py).
    assert manual_hjalp("handbok", "admin").startswith("# ")
    with pytest.raises(ValueError):
        manual_hjalp("uppdrag", "larm")
    traffar = hjalp_sok("informationshanteringsplan bevarandetid åtgärdsprogram")
    assert traffar and traffar[0]["lank"] == "/ihp", traffar[:3]
    assert not [t for t in traffar if t["lank"] == "/hjalp/dokument/informationshanteringsplan"]


def test_hjalp_rutter_anonym_inloggad_och_404(test_client):
    """Oinloggad åtkomstkontroll, publika externa guider, samt inloggad /hjalp-länkkontroll och 404/path traversal."""
    # Anonym: handbok kräver inloggning, /hjalp visar bara externa, begara_handlingar är publik.
    r_login = test_client.get("/hjalp/handbok/admin", follow_redirects=False)
    assert r_login.status_code == 303 and r_login.headers["location"] == "/inlogg"
    r_idx = test_client.get("/hjalp", follow_redirects=False)
    assert r_idx.status_code == 200 and "/hjalp/externa/begara_handlingar" in r_idx.text and "/hjalp/handbok/" not in r_idx.text
    r_ext = test_client.get("/hjalp/externa/begara_handlingar", follow_redirects=False)
    assert r_ext.status_code == 200 and "anonym" in r_ext.text

    # Inloggad: varje länk på /hjalp ger 200 och ogiltig mapp/path traversal ger 404.
    assert test_client.post("/inlogg", data={"token": "testadmin"}, follow_redirects=False).status_code == 303
    resp = test_client.get("/hjalp", follow_redirects=False)
    assert resp.status_code == 200
    links = re.findall(r'href="(/hjalp/[^"]+)"', resp.text)
    assert {l.split("/")[2] for l in links} == {"handbok", "externa", "dokument", "onboarding"}
    for link in links:
        assert test_client.get(link, follow_redirects=False).status_code == 200, link
    assert test_client.get("/hjalp/invalid/admin", follow_redirects=False).status_code == 404
    assert test_client.get("/hjalp/handbok/..%2Fapi", follow_redirects=False).status_code == 404


def test_hjalp_design_kontakt_styrdokument_och_lassidor(env):
    """Tidigare test_hjalp_design_och_innehall.py och test_hjalp_lankar.py: publik design, kontaktkort, länkar och lässidor."""
    client, _ = env

    # 1. Publik /hjalp och externa guider.
    r = client.get("/hjalp")
    assert r.status_code == 200
    soup = BeautifulSoup(r.text, "html.parser")
    assert soup.select_one(".hjalp-hero h1") is not None and len(soup.find_all("h1")) == 1
    for href in ("/styrdokument", "/lamna-in", "/wiki"):
        assert soup.select_one(f".hjalp-genvag[href='{href}']") is not None
    kort_hrefs = {a["href"] for a in soup.select(".hjalp-kort")}
    for namn in ("begara_handlingar", "vardnadshavare", "klagomal_och_synpunkter", "personuppgifter", "myndigheter"):
        assert f"/hjalp/externa/{namn}" in kort_hrefs
    assert "/hjalp/externa/beskrivning_16e_utkast" not in kort_hrefs
    assert client.get("/hjalp/externa/beskrivning_16e_utkast", follow_redirects=False).status_code == 404
    kontakt = soup.select_one(".hjalp-kontakt").get_text(" ", strip=True)
    assert "Exempelskolan AB" in kontakt and "Snabbfakta" in kontakt
    hero_hrefs = {a["href"] for a in soup.select(".hjalp-hero-knappar a")}
    # Ändrat medvetet (beslut av användaren 2026-12-10, I1/I3): allmänheten mejlar; knapparna leder till hjälpen.
    assert "/hjalp/externa/begara_handlingar" in hero_hrefs and "/oppet/begar" not in hero_hrefs
    assert "/inlogg" not in hero_hrefs
    assert "/installningar" not in r.text and "/hjalp/handbok/" not in r.text

    r_beg = client.get("/hjalp/externa/begara_handlingar")
    assert r_beg.status_code == 200 and "vardagar vardagar" not in r_beg.text and "/oppet/begar" not in r_beg.text  # I3, 2026-12-10
    beg_txt = BeautifulSoup(r_beg.text, "html.parser").get_text(" ", strip=True)
    assert "{{" not in beg_txt and "}}" not in beg_txt and "hämtlänk" in beg_txt and "arbetsdag" in beg_txt

    pu_html = client.get("/hjalp/externa/personuppgifter").text
    assert "[kontaktperson dso]" not in pu_html and "Dataskyddsombudet" in pu_html

    r_klag = client.get("/hjalp/externa/klagomal_och_synpunkter")
    assert r_klag.status_code == 200
    soup_k = BeautifulSoup(r_klag.text, "html.parser")
    txt_k = soup_k.get_text(" ", strip=True)
    assert "{{" not in txt_k and "}}" not in txt_k and "Exempelskolan AB" in txt_k and "Skolinspektionen" in txt_k
    rel = {a["href"] for a in soup_k.select(".hjalp-relaterade a.hjalp-kort")}
    assert "/hjalp/externa/begara_handlingar" in rel and "/hjalp/externa/klagomal_och_synpunkter" not in rel

    # 2. Inloggad ADMIN: rundtur, handböcker, IHP-omdirigering, styrdokument-notis och inga instruktioner på lässidor.
    logga_in(client, "ADMIN")
    soup_in = BeautifulSoup(client.get("/hjalp").text, "html.parser")
    assert len(soup_in.find_all("h1")) == 1
    for sel in ("button[data-tur-start]", "a[href='/sa-arbetar-vi']", "a[href='/hjalp/handbok/admin']",
                "a[href='/hjalp/onboarding/onboarding']"):
        assert soup_in.select_one(sel) is not None
    r_ihp = client.get("/hjalp/dokument/informationshanteringsplan", follow_redirects=False)
    assert r_ihp.status_code == 303 and r_ihp.headers["location"] == "/ihp"
    s_gal = BeautifulSoup(client.get("/hjalp/dokument/beslut_gallring").text, "html.parser")
    assert "mallen" in s_gal.select_one(".notis").get_text()
    assert s_gal.select_one(".notis a[href='/installningar/styrdokument/beslut_gallring']")
    for sida in ("/hjalp/dokument/rutin_begaran", "/hjalp/handbok/admin", "/wiki", "/ihp", "/sa-arbetar-vi"):
        assert not BeautifulSoup(client.get(sida).text, "html.parser").select_one("#sidans-hjalp"), sida
    assert BeautifulSoup(client.get("/skapa").text, "html.parser").select_one("#sidans-hjalp")
