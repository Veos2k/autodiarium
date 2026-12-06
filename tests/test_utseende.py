"""Utseende: ikonplattor, ton på öppna delar och tomma lägen (docs/plan/2026-11-14_utseende.md, regler F1–F6).

Användaren 2026-11-14: färgerna får inte förvirra. Samma färg betyder samma sak (samma steg i arbetet).
"""
import os
import re
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401

CSS = open(os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "static", "app.css"), encoding="utf-8").read()
STEGFARG = {"fas-in", "fas-samla", "fas-prova", "fas-skicka", "fas-klar"}


def _sida(client, url):
    r = client.get(url, follow_redirects=False)
    assert r.status_code == 200, url
    return BeautifulSoup(r.text, "html.parser")


def _ikonrader(s):
    return [d for d in s.select("details") if d.select_one(":scope > summary > .del-ikon")]


def test_alla_delar_i_installningar_och_mitt_konto_har_en_ikon(env):
    """U1: varje utfällbar del i Inställningar och Mitt konto har en ikon (en svg) i rubrikraden, och ingen stegfärg (F2)."""
    client, _ = env
    logga_in(client, "ADMIN")
    for url in ("/installningar", "/mitt-konto"):
        s = _sida(client, url)
        delar = s.select("details.installning")
        assert delar, url
        for d in delar:
            ikon = d.select_one(":scope > summary > .del-ikon svg.ikon-svg")
            assert ikon is not None, (url, d.summary.get_text(" ", strip=True)[:40])
            assert not STEGFARG & set(d.get("class", [])), (url, d.get("class"))


def test_skapa_delarna_har_stegets_farg(env):
    """F1: på Skapa är filer, anteckning och begäran blå (Ta emot) och Nytt ärende lila (Samla). Ingen egen färg per del."""
    client, _ = env
    logga_in(client, "ADMIN")
    s = _sida(client, "/skapa")
    farg = {d["id"]: STEGFARG & set(d["class"]) for d in s.select("details.skapa-del")}
    assert farg == {"steg1": {"fas-in"}, "anteckning": {"fas-in"}, "nytt-arende": {"fas-samla"}, "ny-begaran": {"fas-in"}}
    assert len(_ikonrader(s)) == 4
    assert not s.select('[class*="ton-"]')
    assert s.select_one("#steg1 .slapp .slapp-ikon svg") is not None
    assert s.select_one("p.skapa-under").get_text(strip=True).startswith("Välj det som passar.")


def test_tonen_kommer_bara_fran_steget_eller_texten():
    """F1–F4: delens färg (--ton) är stegets färg, annars textens färg. Aldrig temats huvudfärg eller en statusfärg."""
    m = re.search(r"details, section, \.slapp, \.del-ikon, \.slapp-ikon \{ --ton: ([^;]+);", CSS)
    assert m and m.group(1) == "var(--fas-farg, var(--text))"
    sista = CSS[CSS.index("/* Utseende på hela webbplatsen"):]
    assert "--ton:" not in sista.replace(m.group(0), "")      # ingen del får en egen färg
    for fel in ("var(--ok)", "var(--warn)", "var(--danger)", "var(--primary)"):
        assert fel not in sista, fel


def test_idag_pagaende_har_ingen_stegfarg_men_en_ikon(env):
    """F2: Allt som pågår blandar steg, så delen är grå. Korten på Idag har en ikon i rubriken (U5)."""
    client, _ = env
    logga_in(client, "ADMIN")
    s = _sida(client, "/")
    pag = s.find(id="pagaende")
    assert pag is not None and pag.select_one("summary > .del-ikon") is not None
    assert not STEGFARG & set(pag.get("class", []))
    assert s.select_one("#att-gora-rubrik > .del-ikon svg") is not None
    assert s.select_one("#planering > summary > .del-ikon svg") is not None


def test_tomt_lage_star_i_en_gra_ruta(env):
    """U3: ett tomt läge står i en grå ruta (tom-ruta), inte i grönt (F4)."""
    client, _ = env
    logga_in(client, "EHT")
    s = _sida(client, "/eht/sok?q=finnsintealls")
    tomma = s.select("p.tom-ruta")
    assert any("matchar sökningen" in p.get_text() for p in tomma)
    css_tom = re.search(r"\.tom-ruta \{[^}]+\}", CSS).group(0)
    assert "--text" in css_tom and "--ok" not in css_tom


def test_revisorn_far_inte_installningarna(env):
    """T3: ikonerna ändrar inte vem som får se en sida. Revisorn får fortfarande inte öppna Inställningar."""
    client, _ = env
    logga_in(client, "REVISOR")
    r = client.get("/installningar", follow_redirects=False)
    assert r.status_code in (302, 303, 403)
    assert "del-ikon" not in r.text


def test_kalendarium_och_att_granska_ar_hopfallda_med_laget_i_rubriken(env):
    """U6 (användaren 2026-11-14): Kalendarium och Att granska är hopfällda från början. Rubrikraden visar antalet
    försenade och kommande, och antalet gröna, gula och röda. Att granska behåller stegets färg (Ta emot)."""
    client, _ = env
    logga_in(client, "ADMIN")
    s = _sida(client, "/")
    kal, gr = s.find(id="planering"), s.find(id="granska-kort")
    assert kal.name == "details" and not kal.has_attr("open")
    assert gr.name == "details" and not gr.has_attr("open")
    assert "fas-in" in gr["class"] and gr.select_one("summary > .fas.fas-in").get_text(strip=True) == "Ta emot"
    rader = kal.select("#kalender-snart tbody tr")
    sena = len([tr for tr in rader if "sen" in tr.get("class", [])])
    lage = kal.select_one("#planering-lage").get_text(" ", strip=True)
    if sena:
        assert re.search(rf"\b{sena} försenad(e)?\b", lage), lage
    if len(rader) - sena:
        assert f"{len(rader) - sena} på gång" in lage, lage
    # Antalet per färg i rubriken är detsamma som i tabellen.
    tabell = [sp["class"][1] for sp in gr.select("#att-granska td.k-sakerhet .sakerhet")]
    assert tabell, "demon har handlingar att granska"
    lage = {sp["class"][1]: int(sp.get_text().split()[0]) for sp in gr.select("#granska-lage .sakerhet")}
    assert lage == {k: tabell.count(k) for k in set(tabell)}
    # Ingen knapp i rubrikraden (ogiltig HTML i en summary): hjälpen står i innehållet.
    assert not gr.select("summary details.hjalp") and gr.select_one(".sektion-om details.hjalp")


def test_revisorn_ser_inte_att_granska(env):
    """T3: revisorn har inget att granska och ser inte kortet."""
    client, _ = env
    logga_in(client, "REVISOR")
    s = _sida(client, "/")
    assert s.find(id="granska-kort") is None


def test_rubrikerna_pa_arbetssidorna_har_ikoner(env):
    """U7: korten på arbetssidorna har en ikon i rubriken. Samma sak har samma ikon (F6)."""
    client, _ = env
    logga_in(client, "ADMIN")
    for url in ("/kalendarium", "/gallring", "/arenden/1"):
        s = _sida(client, url)
        rubriker = s.select("section.kort > h2")
        assert rubriker and all(h.select_one(":scope > .del-ikon svg") for h in rubriker), \
            (url, [h.get_text(strip=True) for h in rubriker if not h.select_one(".del-ikon")])


def test_sok_utan_rad_for_riktning_och_med_ikoner(env):
    """U8 (användaren 2026-11-14): Inkommen/Upprättad står inte i datumkolumnen (en egen rad som inte hjälper).
    Sökrutan står i en egen ruta, snabbvalen har ikoner och ärendenumret står i en liten ruta med ärendets färg."""
    client, _ = env
    logga_in(client, "ADMIN")
    s = _sida(client, "/sok")
    celler = s.select("table.traffar td.datumcell")
    assert celler
    for c in celler:
        text = c.get_text(" ", strip=True)
        assert "Inkommen" not in text and "Upprättad" not in text, text
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}( \d{2}:\d{2})?", text), text
    assert s.select_one("form.sokform.sok-panel")
    chips = s.select(".snabbval a.chip")
    assert chips and all(c.select_one("svg.ikon-svg") for c in chips)
    assert s.select_one("td.nrcell a.arende-chip[href^='/arenden/'] svg")
    # Riktningen går fortfarande att välja i filtret.
    assert s.select_one("select[name=riktning]")
    tom = _sida(client, "/sok?q=xyzzyfinnsinte")
    assert tom.select_one("#resultat p.tom-ruta").get_text(strip=True).startswith("Inga handlingar matchar")


def test_revisorn_far_inte_diarieutdraget_i_sok(env):
    """T3: knappen för diarieutdraget är bara registratorns, också med det nya utseendet."""
    client, _ = env
    logga_in(client, "REVISOR")
    s = _sida(client, "/sok")
    assert s.select_one(".ladda-rad a.knapp") and "Diarieutdrag" not in s.select_one(".ladda-rad").get_text()


def _godkann(client, hid):
    from test_ui_flows import htmx_post
    html = client.get(f"/handlingar/{hid}").text
    el = BeautifulSoup(html, "html.parser").find(attrs={"hx-post": f"/api/handlingar/{hid}?godkann=1"})
    r = htmx_post(client, html, el)
    assert r.status_code == 200, r.text
    return r.headers["HX-Redirect"]


def test_nyss_godkand_star_kvar_avbockad_och_nasta_ar_markerad(env):
    """U10 (användaren 2026-11-14): efter Spara och godkänn står handlingen kvar en stund i Att granska, avbockad,
    och raden efter är markerad som nästa. Den räknas inte i antalen. Hela vägen över HTTP (T1)."""
    import sqlite3
    client, db = env
    logga_in(client, "ADMIN")
    s = _sida(client, "/")
    rader = [tr for tr in s.select("#att-granska tbody tr") if tr.select_one("td.k-rubrik a")]
    hrefs = [tr.select_one("td.k-rubrik a")["href"] for tr in rader]
    enkla = [i for i, tr in enumerate(rader[:-1]) if tr.select_one("input.granska-check")]
    assert enkla, "en handling som går att godkänna direkt"
    i = enkla[0]
    hid = int(hrefs[i].rsplit("/", 1)[1])
    gront_fore = sum(1 for sp in s.select("#granska-lage .sakerhet"))
    ut = _godkann(client, hid)
    assert ut.endswith(f"nyss={hid}#granska-kort")
    s2 = _sida(client, ut.split("#")[0])
    spok = s2.select_one("#att-granska tr[data-nyss-godkand]")
    assert spok and "Godkänd nu" in spok.get_text() and spok.select_one(f'a[href="/handlingar/{hid}"]')
    assert not spok.select("input")                               # går inte att välja igen
    nasta = s2.select_one("#att-granska tr[data-nasta]")
    assert nasta and nasta.select_one("td.k-rubrik a")["href"] == hrefs[i + 1]
    # Antalet i rubriken räknar inte den godkända.
    tal = sum(int(sp.get_text().split()[0]) for sp in s2.select("#granska-lage .sakerhet"))
    fore = sum(int(sp.get_text().split()[0]) for sp in s.select("#granska-lage .sakerhet"))
    assert tal == fore - 1 and gront_fore
    # En gammal godkännande visas inte som nyss godkänd (bara de senaste tio minuterna).
    c = sqlite3.connect(db)
    c.execute("UPDATE handling SET granskad_at = '2020-01-01T00:00:00+01:00' WHERE id = ?", (hid,))
    c.commit()
    assert not _sida(client, f"/?nyss={hid}").select_one("tr[data-nyss-godkand]")


def test_nyss_bara_for_godkanda_och_bara_for_registratorn(env):
    """T3: ?nyss= med en handling som inte är godkänd ger ingen extra rad, och beslutsfattaren ser ingen lista."""
    client, _ = env
    logga_in(client, "ADMIN")
    s = _sida(client, "/")
    hid = s.select_one("#att-granska td.k-rubrik a")["href"].rsplit("/", 1)[1]
    s2 = _sida(client, f"/?nyss={hid}")
    assert not s2.select_one("tr[data-nyss-godkand]")
    assert len(s2.select(f'#att-granska a[href="/handlingar/{hid}"]')) == 1
    assert not _sida(client, "/?nyss=abc").select_one("tr[data-nyss-godkand]")
    logga_in(client, "BESLUTSFATTARE")
    assert not _sida(client, f"/?nyss={hid}").select_one("#att-granska")


def test_klagomalets_steg_ar_en_tidslinje_med_steget_som_ar_nu(env):
    """U11 (användaren 2026-11-14): stegen i klagomålet är en tidslinje. Ett steg är nu och länkar dit man gör det.
    Rutan "Nästa steg" och raden med datum under är borta: det står vid stegen. Hela vägen över HTTP (T1)."""
    from test_klagomal import _klagomal
    client, _ = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client)
    h = {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf", "")}
    for st, d in (("kvittera", {}), ("jav_kontrollera", {})):
        assert client.post(f"/api/klagomal/{aid}/steg", data={"steg": st, **d}, headers=h).status_code == 200
    assert client.post(f"/api/klagomal/{aid}/fraga", data={"text": "Vilken tid gäller?"}, headers=h).status_code == 200
    assert client.post(f"/api/klagomal/{aid}/steg", data={"steg": "begar_yttrande", "yttrande_senast": "2027-12-01"},
                       headers=h).status_code == 200
    logga_in(client, "BESLUTSFATTARE")
    s = _sida(client, f"/arenden/{aid}")
    k = s.select_one("#klagomal")
    steg = k.select("ol.steg-tidslinje > li")
    assert len(steg) >= 9
    nu = k.select("ol.steg-tidslinje > li.nu")
    assert len(nu) == 1 and nu[0].get("aria-current") == "step"
    assert nu[0].select_one('a[href="#klagomal-fragor"]').get_text(strip=True) == "Ditt yttrande till styrelsen"
    assert "Nu" in nu[0].select_one(".steg-nu").get_text()
    klara = k.select("ol.steg-tidslinje > li.klar")
    assert klara and all(li.select_one(".steg-punkt svg") for li in klara)
    assert "Klart:" in klara[0].get_text(" ")                       # skärmläsaren hör att steget är klart
    assert "steg klara" in k.select_one("#klagomal-lage").get_text() and "2027-12-01" in k.select_one("#klagomal-lage").get_text()
    assert "Nästa steg:" not in k.get_text(" ") and not k.select_one(".klagomal-tider")
    # Frågan i ett eget kort med bokstaven, och delarna med ikon och läge i rubrikraden.
    assert k.select_one("#klagomal-fragor ul.klagomal-fragor .fraga-nr").get_text(strip=True) == "a"
    for del_id in ("klagomal-fragor", "klagomal-jav", "klagomal-bilagor", "klagomal-kronologi"):
        assert k.select_one(f"#{del_id} > summary > .del-ikon svg"), del_id
        assert k.select_one(f"#{del_id} > summary > .kort-om").get_text(strip=True), del_id
    # Ärendets uppgifter i rutor, handlingarna i ett kort med ikon.
    assert [dt.get_text(strip=True) for dt in s.select("dl#a-fakta > div.fakta-ruta > dt")][:4] == [
        "Typ", "Status", "Öppnat", "Bevaras till"]
    assert s.select_one("#handlingar-kort > h2#handlingar > .del-ikon svg")


def test_revisorn_ser_tidslinjen_utan_lankar(env):
    """T3: revisorn ser stegen men kan inte göra något: ingen länk i steget som är nu."""
    from test_klagomal import _klagomal
    client, _ = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client)
    logga_in(client, "REVISOR")
    s = _sida(client, f"/arenden/{aid}")
    nu = s.select_one("#klagomal ol.steg-tidslinje > li.nu")
    assert nu is not None and not nu.select("a")


def test_faktarutorna_ar_lika_hoga():
    """Rutorna med ärendets och begärans uppgifter är lika höga på en rad (användaren 2026-11-14). dl.uppgifter har
    align-items: baseline; fakta-rad måste sätta stretch, annars blir en ruta med en extra rad högre."""
    regler = re.findall(r"dl\.uppgifter\.fakta-rad \{([^}]*)\}", CSS)
    assert regler and "align-items: stretch" in regler[-1]              # den sista regeln gäller


def test_ansiktet_i_den_oppna_chatten_ar_stort(env):
    """Användaren 2026-11-19: "make her face icon bigger in the header in the chat window across the board". Samma
    regel för alla chattar (diariet, EHT och Lämna in använder #chatt): i den öppna rubriken minst 3rem, på mobilen
    minst 2.5rem. Ansiktet finns i rubriken både för inloggade och på Lämna in (test_porten)."""
    def rem(regel, prop):
        m = re.search(re.escape(regel) + r"\s*\{([^}]*)\}", CSS)
        assert m, regel
        return float(re.search(prop + r":\s*([\d.]+)rem", m.group(1)).group(1))
    assert rem("#chatt[open] .chatt-ansikte", "width") >= 3 and rem("#chatt[open] .chatt-ansikte", "height") >= 3
    mobil = re.search(r"@media \(max-width: 640px\) \{\s*#chatt\[open\] \.chatt-ansikte\s*\{([^}]*)\}", CSS)
    assert mobil and float(re.search(r"width:\s*([\d.]+)rem", mobil.group(1)).group(1)) >= 2.5
    # Ingen ram som en skärmbild (main img:not(.sida)): på Lämna in ligger chatten i main.
    nollst = re.search(r"#chatt \.chatt-ansikte\s*\{([^}]*)\}", CSS)
    assert nollst and "border: 0" in nollst.group(1) and "box-shadow: none" in nollst.group(1)
    client, _ = env
    logga_in(client, "ADMIN")
    s = _sida(client, "/")
    assert s.select_one("details#chatt > summary img.chatt-ansikte")


def test_chattens_knappar_skicka_till_hoger_och_hjalpen_i_rubriken(env):
    """Användaren 2026-11-19: "move the Skicka button to the right side in the chat window and align the Rensa samtalet
    to the left and place the ? button in the header where it says Fråga AI". ?-knappen ligger i fönstret bredvid
    rubriken, inte i <summary> (en knapp där skulle också fälla ihop chatten), och inte bland knapparna under rutan."""
    m = re.search(r"\.chatt-knappar > button\[type=submit\]\s*\{([^}]*)\}", CSS)
    assert m and "margin-left: auto" in m.group(1) and "order: 2" in m.group(1)
    # Ändrat medvetet (G53, användaren 2026-12-06): rubriken har flera ikoner (lås, i och ?), så de ligger i en
    # grupp i stället för som enskilda knappar direkt i fönstret.
    m = re.search(r"#chatt > \.chatt-rubrik-knappar\s*\{([^}]*)\}", CSS)
    assert m and "position: absolute" in m.group(1)
    client, _ = env
    for roll in ("ADMIN", "EHT"):
        logga_in(client, roll)
        s = _sida(client, "/" if roll == "ADMIN" else "/eht")
        chatt = s.select_one("details#chatt")
        hj = chatt.select_one(":scope > .chatt-rubrik-knappar > button#chatt-sidhjalp.chatt-rubrik-knapp")
        assert hj and hj["aria-label"] == "Hjälp med den här sidan", roll
        assert not chatt.select_one("summary #chatt-sidhjalp") and not chatt.select_one(".chatt-knappar #chatt-sidhjalp")
        knappar = chatt.select_one(".chatt-knappar")
        assert knappar.select_one("button#chatt-rensa") and knappar.select_one("button[type=submit]"), roll
        client.post("/loggut", headers={"X-CSRF": client.cookies.get("csrf", "")})
        client.cookies.clear()


def test_inloggade_chatten_ar_som_man_lamnade_den(env):
    """Användaren 2026-11-20: chatten ska vara som man lämnade den, på nästa sida och alltid. Servern minns valet för
    personen (data-minns, samma som de hopfällda delarna), så sidan kommer redan öppen eller stängd."""
    client, _ = env
    logga_in(client, "ADMIN")
    d = _sida(client, "/").find("details", id="chatt")
    assert d["data-minns"] == "chatt" and not d.has_attr("open"), "stängd från början"
    h = {"X-CSRF": client.cookies.get("csrf", "")}
    assert client.post("/api/konto/oppna-delar", data={"nyckel": "chatt", "oppen": "1"}, headers=h).status_code == 204
    for url in ("/", "/sok", "/installningar"):
        assert _sida(client, url).find("details", id="chatt").has_attr("open"), url
    assert client.post("/api/konto/oppna-delar", data={"nyckel": "chatt", "oppen": "0"}, headers=h).status_code == 204
    assert not _sida(client, "/sok").find("details", id="chatt").has_attr("open")
    # Lämna in har sin egen chatt utan inloggning: den minns läget i fliken (test_porten).


def test_handlingssidan_och_eht_arendet_foljer_formspraket(env):
    """docs/plan/2026-11-14_utseende.md: handlingssidan och EHT-ärendet i samma formspråk som ärendesidan (U11):
    fakta i rutor på EHT-ärendet, ikoner i kortrubriker och utfällbara delar, utan att ändra behörighet (T3)."""
    import sqlite3
    client, db = env
    # Handlingssidan: kort för Ärende och åtgärder med ikon, och Ändra uppgifter har rad-ikon när den är granskad.
    logga_in(client, "ADMIN")
    hid_granskad = sqlite3.connect(db).execute(
        "SELECT id FROM handling WHERE granskad_av IS NOT NULL AND gallrad_at IS NULL ORDER BY id LIMIT 1"
    ).fetchone()[0]
    s = _sida(client, f"/handlingar/{hid_granskad}")
    mer = s.select_one("section.kort.handling-mer")
    assert mer is not None and mer.select_one(":scope > h2 > .del-ikon svg"), "handling-mer ska vara ett kort med ikon"
    assert s.select_one("details#andra > summary > .rad-ikon svg"), "Ändra uppgifter ska ha ikon"
    # EHT-ärendet: skapa via HTTP (T1), fakta i rutor (dl.uppgifter.fakta-rad), ikon i Avsluta/Resultat och i utfällbara delar.
    from test_elevarende_p0 import skapa_elevarende
    logga_in(client, "EHT")
    eht_aid = skapa_elevarende(client, "KRANKNING")
    es = _sida(client, f"/eht/arenden/{eht_aid}")
    assert [dt.get_text(strip=True) for dt in es.select("dl#a-fakta.fakta-rad > div.fakta-ruta > dt")][:3] == [
        "Typ", "Inkom", "Ansvarig"]
    assert es.select_one("#avsluta > h2 > .del-ikon svg"), "Avsluta-kortet ska ha ikon"
    assert es.select_one("#handlingar details.lagg-till-del > summary > .rad-ikon svg"), "utfällbara delar ska ha rad-ikon"
    # T3: revisorn ser inte #andra på handlingssidan och kommer inte åt /eht/arenden/{id}.
    logga_in(client, "REVISOR")
    rs = _sida(client, f"/handlingar/{hid_granskad}")
    assert not rs.select_one("details#andra")
    assert client.get(f"/eht/arenden/{eht_aid}", follow_redirects=False).status_code in (303, 403, 404)


def test_knappar_har_enhetliga_horn_utan_pillerform():
    """Beslut av användaren 2026-12-03: åtgärdsknappar (Sök, Använd filter, Rensa allt m.fl.) ska ha samma
    enhetliga hörn (--radie-kontroll), inte 999px pillerform, och chattens tänkar-indikator ska döljas av [hidden]."""
    assert ".bladdra-sok button { border-radius: 999px" not in CSS
    assert ".sok-panel .knapprad button[type=submit]" not in CSS
    assert ".sok-panel > .form-row > .knapprad button[type=submit]" in CSS
    for rad in CSS.splitlines():
        if "button" in rad and "999px" in rad:
            # Bara små valchips (klassknapp) är pillerformade – aldrig vanliga formulärknappar.
            assert "klassknapp" in rad, f"Oväntad pillerformad knappregel: {rad}"
    assert ".chatt-tanker[hidden] { display: none; }" in CSS


