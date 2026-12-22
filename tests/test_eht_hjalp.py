"""Mindre text i EHT: förklaringar bakom ?-ikonen och hopfällda listor (användaren 2026-10-22, uppdrag B3).
Via HTTP (AGENTS.md T1) och med utomstående roller (T3)."""
import os
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, logga_in, rader  # noqa: E402,F401

MAX_LEDTEXT = 160


def hjalp_ikoner(soup):
    return [d for d in soup.select("details.hjalp") if not d.find_parent(class_="rubrik-med-hjalp")]


def synliga_ledtext(soup):
    ut = []
    for p in soup.find_all("p", class_="ledtext"):
        if p.find_parent("details"):
            continue
        text = " ".join(p.get_text().split())
        if len(text) > MAX_LEDTEXT:
            ut.append(text)
    return ut


def elevareende(client):
    r = client.post("/api/arenden", data={"typ": "KRANKNING", "rubrik": "Kränkande behandling, åk 7"}, headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    return r.json()["id"]


def sida(client, url):
    r = client.get(url, follow_redirects=False)
    assert r.status_code == 200, (url, r.status_code, r.text[:200])
    return BeautifulSoup(r.text, "html.parser")


def en_elev(db):
    return rader(db, "SELECT id FROM person WHERE typ = 'ELEV' AND aktiv = 1 ORDER BY id LIMIT 1")


def test_eht_sidor_hjalp_ikoner_ledtext_formular_och_roller(env):
    """Samlar ?-ikoner, korta ledtexter, förklaringstexter, formuläretiketter och T3-spärr över alla EHT-sidor."""
    client, db = env
    logga_in(client, "EHT")
    aid = elevareende(client)
    arende = sida(client, f"/eht/arenden/{aid}")
    lankar = arende.find(id="eht-uppgifter").find_all(
        "a", href=lambda h: h and h.startswith(f"/eht/arenden/{aid}/uppgifter/"))
    assert len(lankar) >= 2, "Ärendet ska ha flera uppgifter med formulär"
    pid = en_elev(db)

    # 1. Varje EHT-sida har ?-ikon i rubrik/sektion-om och inga långa synliga ledtexter.
    sidor = {"/eht": sida(client, "/eht"), f"/eht/arenden/{aid}": arende,
             "/eht/personer": sida(client, "/eht/personer"), f"/eht/personer/{pid}": sida(client, f"/eht/personer/{pid}")}
    for lank in lankar:
        sidor[lank["href"]] = sida(client, lank["href"])
    for url in ("/eht", f"/eht/arenden/{aid}", lankar[0]["href"], "/eht/personer", f"/eht/personer/{pid}"):
        s = sidor[url]
        assert hjalp_ikoner(s), f"Sidan {url} saknar ?-ikon i innehållet"
        # Ikoner i fällbara <details>-kort sitter i .kort-hjalp-rad eftersom HTML5 förbjuder <details> i <summary>
        # (beslut av användaren 2026-12-15).
        assert all(d.find_parent(["h2", "h3", "legend", "summary"])
                   or d.find_parent("div", class_="sektion-om")
                   or d.find_parent(class_="kort-hjalp-rad")
                   for d in hjalp_ikoner(s)), f"Alla ?-ikoner på {url} ska sitta vid en rubrik"
        assert not synliga_ledtext(s), f"På {url} står en lång förklaring synlig: {synliga_ledtext(s)}"

    # 2. Första förklaringstexten finns kvar bakom ?-ikonen på ärendesidan, och läget står synligt.
    texter = [" ".join(d.find(class_="hjalp-text").get_text().split()) for d in hjalp_ikoner(arende)]
    # Deltagarna har ingen ?-ikon: den sa samma sak som den synliga raden (mindre text, GD3, 2026-12-22).
    assert any(p.get_text(strip=True) == "Namnen står bara här, aldrig i rubriker." for p in arende.find_all("p", class_="ledtext"))
    assert any("sparas i ärendet i diariet" in t for t in texter)
    assert "uppgifter är kvar" in arende.find(id="uppgifter").get_text()
    for p in arende.find_all("p", class_="ledtext"):
        assert "sparas i ärendet i diariet" not in p.get_text()

    # 3. Uppgiftsformulären har ?-ikon vid etiketten, inga långa ledtexter och for-kopplade etiketter.
    ikon = False
    for lank in lankar:
        s = sidor[lank["href"]]
        for etikett in s.select("form label, form legend"):
            if etikett.find("details", class_="hjalp"):
                ikon = True
            spann = etikett.find_parent(class_="eht-falt-hjalp")
            if spann is not None and spann.find("details", class_="hjalp"):
                ikon = True
        assert not synliga_ledtext(s), f"Hjälptexten står synlig på {lank['href']}"
        for falt in s.select("#eht-formular input, #eht-formular select, #eht-formular textarea"):
            if falt.get("type") == "hidden":
                continue
            assert s.find("label", attrs={"for": falt.get("id")}), f"Fältet {falt.get('name')} saknar etikett"
    assert ikon, "Minst ett fält ska ha en ?-ikon bredvid etiketten"

    # 4. T3: revisorn och registratorn får inte se EHT-sidorna.
    for roll in ("REVISOR", "ADMIN"):
        client.cookies.clear()
        logga_in(client, roll)
        for url in ("/eht", f"/eht/arenden/{aid}", "/eht/personer"):
            assert client.get(url, follow_redirects=False).status_code in (403, 303), (roll, url)


def test_eht_hopfallda_listor_anteckningar_och_historik(env):
    """Filer/anteckningar (3 synliga + Visa alla) och elevkortets historik (5 synliga + Visa alla)."""
    client, db = env
    logga_in(client, "EHT")
    aid = elevareende(client)
    for i in range(4):
        assert client.post(f"/api/eht/arenden/{aid}/anteckning", headers=cid(client),
                           data={"typ": "MOTE", "datum": f"2026-10-{10 + i:02d}", "rubrik": f"Möte nummer {i + 1}",
                                 "med_vem": "", "text": "Vi pratade om läget."}).status_code == 200
    sektion = sida(client, f"/eht/arenden/{aid}").find(id="handlingar")
    assert len(sektion.find(id="eht-handlingar").find("tbody").find_all("tr")) == 3
    visa_allt = sektion.find("details", class_="lagg-till-del")
    assert visa_allt is not None and visa_allt.find("summary").get_text(strip=True) == "Visa alla (4)"
    assert len(visa_allt.find("tbody").find_all("tr")) == 1

    pid = en_elev(db)
    for i in range(6):
        assert client.post("/api/arenden", data={"typ": "ELEVHALSA", "rubrik": f"Elevärende {i + 1}",
                                                 "person_id": str(pid)}, headers=cid(client)).status_code == 200
    historik = sida(client, f"/eht/personer/{pid}").find(id="historik")
    assert len(historik.find("ol").find_all("li")) == 5
    visa_hist = historik.find("details", class_="lagg-till-del")
    assert visa_hist is not None and "Visa alla" in visa_hist.find("summary").get_text(strip=True)
