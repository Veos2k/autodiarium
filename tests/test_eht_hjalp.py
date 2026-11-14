"""Mindre text i EHT: förklaringar bakom ?-ikonen och hopfällda listor (användaren 2026-10-22, uppdrag B3).

Målet är mindre röriga sidor: en förklaring som förklarar hur något fungerar ligger bakom ?-ikonen bredvid
rubriken, och en lista med mycket står hopfälld ("Visa alla"). Ett läge ("3 av 5 uppgifter är kvar", "Inga
deltagare än", en varning) ska däremot stå kvar synligt.

Testerna går hela vägen via HTTP, som en människa i EHT-portalen gör (AGENTS.md T1), och prövar också den roll
som inte får se sidorna (T3). Ingenting sätts in med SQL.
"""
import os
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, logga_in, rader  # noqa: E402,F401

MAX_LEDTEXT = 160  # en förklaring längre än detta ska inte stå synlig utanför en hopfälld del


def hjalp_ikoner(soup):
    """?-ikonerna i sidans eget innehåll (inte sidans allmänna instruktion, som ligger i .rubrik-med-hjalp)."""
    return [d for d in soup.select("details.hjalp") if not d.find_parent(class_="rubrik-med-hjalp")]


def synliga_ledtext(soup):
    """De ledtexter som står synliga: de ligger inte inne i någon hopfälld del."""
    ut = []
    for p in soup.find_all("p", class_="ledtext"):
        if p.find_parent("details"):
            continue
        text = " ".join(p.get_text().split())
        if len(text) > MAX_LEDTEXT:
            ut.append(text)
    return ut


def elevareende(client):
    """Ett elevärende av typ KRANKNING, skapat som en människa i EHT-portalen. Ger uppgifter med sig."""
    r = client.post("/api/arenden", data={"typ": "KRANKNING", "rubrik": "Kränkande behandling, åk 7"},
                    headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    return r.json()["id"]


def sida(client, url):
    r = client.get(url, follow_redirects=False)
    assert r.status_code == 200, (url, r.status_code, r.text[:200])
    return BeautifulSoup(r.text, "html.parser")


def en_elev(db):
    """Id:t till en elev i skolregistret (demodata), så att Elevkortet finns att hämta."""
    return rader(db, "SELECT id FROM person WHERE typ = 'ELEV' AND aktiv = 1 ORDER BY id LIMIT 1")


def uppgiftslank(arende, aid):
    """Länken till en uppgifts formulär, som den syns i listan på ärendesidan."""
    lankar = arende.find(id="eht-uppgifter").find_all(
        "a", href=lambda h: h and h.startswith(f"/eht/arenden/{aid}/uppgifter/"))
    assert lankar, "Listan ska länka till uppgiftens formulär"
    return lankar[0]["href"]


def test_varje_eht_sida_har_en_hjalp_ikon_bredvid_rubriken(env):
    """Varje sida i EHT har minst en ?-ikon i sitt eget innehåll: förklaringen ska gå att hitta (B3)."""
    client, db = env
    logga_in(client, "EHT")
    aid = elevareende(client)
    arende = sida(client, f"/eht/arenden/{aid}")
    uppgift = uppgiftslank(arende, aid)
    pid = en_elev(db)
    for url in ("/eht", f"/eht/arenden/{aid}", uppgift, "/eht/personer", f"/eht/personer/{pid}"):
        s = sida(client, url)
        assert hjalp_ikoner(s), f"Sidan {url} saknar ?-ikon i innehållet"
        # Ikonen ska sitta i en rubrik (eller i en sammanfattning), inte lös på sidan.
        # Ändrat medvetet (Modern Web Guidance, accordion, 2026-11-14, användaren godkände): en ?-ikon för en hel
        # utfällbar del står först i delens innehåll (div.sektion-om). I rubrikraden (<summary>) var den ogiltig HTML.
        assert all(d.find_parent(["h2", "h3", "legend", "summary"]) or d.find_parent("div", class_="sektion-om")
                   for d in hjalp_ikoner(s)), \
            f"Alla ?-ikoner på {url} ska sitta vid en rubrik"


def test_inga_langa_forklaringar_star_synligt(env):
    """Ingen förklaring längre än 160 tecken får stå synlig utanför en hopfälld del (B3)."""
    client, db = env
    logga_in(client, "EHT")
    aid = elevareende(client)
    arende = sida(client, f"/eht/arenden/{aid}")
    uppgift = uppgiftslank(arende, aid)
    pid = en_elev(db)
    for url in ("/eht", f"/eht/arenden/{aid}", uppgift, "/eht/personer", f"/eht/personer/{pid}"):
        s = sida(client, url)
        assert not synliga_ledtext(s), f"På {url} står en lång förklaring synlig: {synliga_ledtext(s)}"


def test_forsta_texten_finns_kvar_bakom_ikonen(env):
    """Förklaringen ska inte försvinna: den ligger kvar på sidan, inne i ?-ikonen (T4)."""
    client, db = env
    logga_in(client, "EHT")
    aid = elevareende(client)
    s = sida(client, f"/eht/arenden/{aid}")
    hjalp = hjalp_ikoner(s)
    texter = [" ".join(d.find(class_="hjalp-text").get_text().split()) for d in hjalp]
    assert any("De som hör till ärendet" in t for t in texter), \
        "Förklaringen om deltagarna ska finnas i en ?-ikon på ärendesidan"
    assert any("sparas i ärendet i diariet" in t for t in texter), \
        "Förklaringen om filer och anteckningar ska finnas i en ?-ikon på ärendesidan"
    # Läget står kvar synligt: hur många uppgifter som är kvar.
    assert "uppgifter är kvar" in s.find(id="uppgifter").get_text(), \
        "Läget (hur många uppgifter som är kvar) ska stå kvar synligt"
    # Men förklaringen ska inte stå kvar som en egen synlig rad.
    for p in s.find_all("p", class_="ledtext"):
        assert "De som hör till ärendet" not in p.get_text(), "Förklaringen står kvar synlig under Deltagare"
        assert "sparas i ärendet i diariet" not in p.get_text(), "Förklaringen står kvar synlig under Filer och anteckningar"


def test_uppgiftsformularet_har_hjalp_ikon_ved_etiketten(env):
    """På uppgiftssidan ligger hjälptexten bakom ?-ikonen bredvid etiketten, inte som en rad under rubriken."""
    client, db = env
    logga_in(client, "EHT")
    aid = elevareende(client)
    arende = sida(client, f"/eht/arenden/{aid}")
    lankar = arende.find(id="eht-uppgifter").find_all(
        "a", href=lambda h: h and h.startswith(f"/eht/arenden/{aid}/uppgifter/"))
    assert len(lankar) >= 2, "Ärendet ska ha flera uppgifter med formulär"
    ikon = False
    for lank in lankar:
        s = sida(client, lank["href"])
        for etikett in s.select("form label, form legend"):
            if etikett.find("details", class_="hjalp"):
                ikon = True
            spann = etikett.find_parent(class_="eht-falt-hjalp")
            if spann is not None and spann.find("details", class_="hjalp"):
                ikon = True
        # Hjälptexten får inte stå som en egen synlig rad under rubriken.
        assert not synliga_ledtext(s), f"Hjälptexten står synlig på {lank['href']}: {synliga_ledtext(s)}"
        # Etiketternas for ska peka på fältet, så att fältet går att fylla i.
        for falt in s.select("#eht-formular input, #eht-formular select, #eht-formular textarea"):
            if falt.get("type") == "hidden":
                continue
            assert s.find("label", attrs={"for": falt.get("id")}), \
                f"Fältet {falt.get('name')} saknar etikett på {lank['href']}"
    assert ikon, "Minst ett fält ska ha en ?-ikon bredvid etiketten"


def test_filer_och_anteckningar_fallas_ihop_nar_det_blir_manga(env):
    """Själva listan med filer och anteckningar fälls ihop: de tre senaste syns, resten under "Visa alla"."""
    client, db = env
    logga_in(client, "EHT")
    aid = elevareende(client)
    for i in range(4):
        r = client.post(f"/api/eht/arenden/{aid}/anteckning", headers=cid(client),
                        data={"typ": "MOTE", "datum": f"2026-10-{10 + i:02d}", "rubrik": f"Möte nummer {i + 1}",
                              "med_vem": "", "text": "Vi pratade om läget."})
        assert r.status_code == 200, r.text[:200]
    s = sida(client, f"/eht/arenden/{aid}")
    sektion = s.find(id="handlingar")
    tabell = sektion.find(id="eht-handlingar")
    assert tabell is not None, "Listan över filer och anteckningar ska finnas"
    synliga = tabell.find("tbody").find_all("tr")
    assert len(synliga) == 3, f"De tre senaste ska synas, {len(synliga)} rader syntes"
    visa_allt = sektion.find("details", class_="lagg-till-del")
    assert visa_allt is not None, "Resten ska ligga i en hopfälld del"
    assert visa_allt.find("summary").get_text(strip=True) == "Visa alla (4)", \
        "Sammanfattningen ska säga hur många det finns"
    assert len(visa_allt.find("tbody").find_all("tr")) == 1, "Den fjärde raden ska ligga i den hopfällda delen"


def test_historiken_pa_elevkortet_fallas_ihop_nar_det_blir_manga(env):
    """Historiken på Elevkortet visar de fem senaste; resten ligger under "Visa alla"."""
    client, db = env
    logga_in(client, "EHT")
    pid = en_elev(db)
    for i in range(6):
        r = client.post("/api/arenden", data={"typ": "ELEVHALSA", "rubrik": f"Elevärende {i + 1}",
                                              "person_id": str(pid)}, headers=cid(client))
        assert r.status_code == 200, r.text[:200]
    s = sida(client, f"/eht/personer/{pid}")
    historik = s.find(id="historik")
    assert historik is not None, "Elevkortet ska ha en historik"
    synlig = historik.find("ol").find_all("li")
    assert len(synlig) == 5, f"De fem senaste ska synas, {len(synlig)} syntes"
    visa_allt = historik.find("details", class_="lagg-till-del")
    assert visa_allt is not None, "Resten av historiken ska ligga i en hopfälld del"
    assert "Visa alla" in visa_allt.find("summary").get_text(strip=True)


def test_revisorn_och_registratorn_far_inte_se_eht_sidorna(env):
    """Den som är utomstående når inte sidorna (T3)."""
    client, db = env
    logga_in(client, "EHT")
    aid = elevareende(client)
    for roll in ("REVISOR", "ADMIN"):
        client.cookies.clear()
        logga_in(client, roll)
        for url in ("/eht", f"/eht/arenden/{aid}", "/eht/personer"):
            r = client.get(url, follow_redirects=False)
            assert r.status_code in (403, 303), f"{roll} ska inte nå {url} (svar {r.status_code})"
