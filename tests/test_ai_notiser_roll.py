"""Tester för ansvarskedjan för AI-notiser (beslut av användaren 2026-12-15):
- Registratorn (ADMIN) ser alltid AI-förslag, AI-utkast och AI-notiser.
- Beslutsfattaren (BESLUTSFATTARE) ser INGA AI-förslagstaggar eller AI-notiser när ärendet/begäran/handlingen
  redan har granskats eller lämnats över av registratorn.
- När beslutsfattaren är första människa direkt efter AI:n (ingen registratorgranskning/överlämning än)
  visas AI-notiserna även för beslutsfattaren."""
import sqlite3
import sys
import os

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: F401


def _csrf(client):
    return {"X-CSRF": client.cookies.get("csrf", "")}


def test_beslut_och_begaran_dold_ai_for_rektor_efter_registrator(env):
    client, db = env
    # I seed_demo har begäran 3 lämnats över av Rita Registrator (kommentar med tilldelad_id = Bo),
    # medan begäran 1 inte har någon registrator-överlämning eller sökintyg ännu.

    # 1. Registratorn (ADMIN) ser alltid AI-förslag och AI-notiser, även på begäran 3.
    logga_in(client, "ADMIN")
    s_reg_b3 = BeautifulSoup(client.get("/beslut/3").text, "html.parser")
    t_reg_b3 = s_reg_b3.get_text(" ", strip=True)
    assert "AI-stödet föreslår" in t_reg_b3
    assert "AI-utkast – du beslutar" in t_reg_b3
    assert "(AI:n)" in t_reg_b3

    # 2. Beslutsfattaren (BESLUTSFATTARE) på begäran 3 (lämnad av registrator) ser INGA AI-förslagsnotiser.
    logga_in(client, "BESLUTSFATTARE")
    r_bo_b3 = client.get("/beslut/3")
    assert r_bo_b3.status_code == 200
    t_bo_b3 = BeautifulSoup(r_bo_b3.text, "html.parser").get_text(" ", strip=True)
    assert "AI-förslag" not in t_bo_b3
    assert "AI-stödet föreslår" not in t_bo_b3
    assert "AI-utkast" not in t_bo_b3
    assert "(AI:n)" not in t_bo_b3
    assert "Förslag från registratorn:" in t_bo_b3
    assert "Registratorns beredning – du beslutar" in t_bo_b3
    assert "(förberedd ruta)" in t_bo_b3

    # Begäransidan för begäran 3 döljer också AI-sökrutan för beslutsfattaren.
    s_bo_beg3 = BeautifulSoup(client.get("/begaran/3").text, "html.parser")
    assert s_bo_beg3.select_one(".ai-etikett") is None

    # Registratorn ser fortfarande AI-sökrutan på /begaran/3 (när ai_forslag_at finns).
    c = sqlite3.connect(db)
    c.execute("UPDATE begaran SET ai_forslag_at = '2026-12-14T10:00:00+01:00' WHERE id = 3")
    c.commit()
    c.close()
    logga_in(client, "ADMIN")
    s_reg_beg3 = BeautifulSoup(client.get("/begaran/3").text, "html.parser")
    assert s_reg_beg3.select_one(".ai-etikett") is not None
    logga_in(client, "BESLUTSFATTARE")
    s_bo_beg3_2 = BeautifulSoup(client.get("/begaran/3").text, "html.parser")
    assert s_bo_beg3_2.select_one(".ai-etikett") is None

    # 3. Beslutsfattaren på begäran 1 (INTE granskad/överlämnad av registrator än -> första människa efter AI)
    #    ska se AI-förslag och AI-utkast!
    r_bo_b1 = client.get("/beslut/1")
    assert r_bo_b1.status_code == 200
    t_bo_b1 = BeautifulSoup(r_bo_b1.text, "html.parser").get_text(" ", strip=True)
    assert "AI-förslag" in t_bo_b1
    assert "AI-stödet föreslår" in t_bo_b1
    assert "AI-utkast – du beslutar" in t_bo_b1

    # 4. När registratorn intygar sökningen på begäran 1 via HTTP försvinner AI-notiserna för beslutsfattaren!
    logga_in(client, "ADMIN")
    r_intyg = client.post(
        "/api/begaran/1/till-provning",
        data={"sokt_i": "E-post", "sokning_intyg": "1"},
        headers=_csrf(client),
    )
    assert r_intyg.status_code in (200, 204), r_intyg.text
    # Registratorn ser fortfarande AI-notiser (om hen öppnar /beslut/1)
    t_reg_b1 = BeautifulSoup(client.get("/beslut/1").text, "html.parser").get_text(" ", strip=True)
    assert "AI-utkast – du beslutar" in t_reg_b1
    assert "AI-förslag" in t_reg_b1

    # Men beslutsfattaren ser nu registratorns beredning i stället för AI-notiser!
    logga_in(client, "BESLUTSFATTARE")
    t_bo_b1_efter = BeautifulSoup(client.get("/beslut/1").text, "html.parser").get_text(" ", strip=True)
    assert "AI-förslag" not in t_bo_b1_efter
    assert "AI-utkast" not in t_bo_b1_efter
    assert "AI-stödet föreslår" not in t_bo_b1_efter
    assert "Registratorns beredning – du beslutar" in t_bo_b1_efter


def test_handling_dold_ai_for_rektor_efter_registrator_godkant(env):
    client, db = env
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    # Hitta en godkänd handling och en ogodkänd handling
    godkand = c.execute(
        "SELECT id FROM handling WHERE granskad_av IS NOT NULL AND gallrad_at IS NULL AND makulerad_at IS NULL LIMIT 1"
    ).fetchone()
    ogodkand = c.execute(
        "SELECT id FROM handling WHERE granskad_av IS NULL AND gallrad_at IS NULL AND makulerad_at IS NULL LIMIT 1"
    ).fetchone()
    assert godkand and ogodkand
    c.close()

    # Registratorn ser fortfarande AI-sekretessrutan på godkänd handling.
    logga_in(client, "ADMIN")
    s_reg = BeautifulSoup(client.get(f"/handlingar/{godkand['id']}").text, "html.parser")
    assert s_reg.select_one("#ai-sekretess") is not None

    # Beslutsfattaren ser INTE AI-sekretessrutan eller AI:ns anledning på godkänd handling.
    logga_in(client, "BESLUTSFATTARE")
    s_bo_ok = BeautifulSoup(client.get(f"/handlingar/{godkand['id']}").text, "html.parser")
    assert s_bo_ok.select_one("#ai-sekretess") is None
    assert "Visa AI:ns anledning" not in s_bo_ok.get_text(" ", strip=True)

    # På en ogodkänd handling (första människa efter AI) ser beslutsfattaren fortfarande AI-rutan.
    s_bo_ny = BeautifulSoup(client.get(f"/handlingar/{ogodkand['id']}").text, "html.parser")
    assert s_bo_ny.select_one("#ai-sekretess") is not None
