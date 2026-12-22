"""Tester för fällbara sektioner, fasstyrt fokus och ?-ikoner (beslut av användaren 2026-12-15).

Se plan: docs/plan/2026-12-15_fallbart_och_hjalpikoner.md.
"""
import glob
import re

from bs4 import BeautifulSoup
from test_ui_flows import env, logga_in, rader  # noqa: F401


def _soup(client, url):
    r = client.get(url)
    assert r.status_code == 200, (url, r.status_code)
    return BeautifulSoup(r.text, "html.parser")


def test_inga_details_eller_hjalp_inuti_summary():
    """HTML5-spärr: ingen mall får nästla <details>/hjalp() i <summary> eller <p>, och alla ikon()-namn ska finnas."""
    fel_summary = []
    fel_p = []
    fel_ikon = []
    ik_src = open("src/diarium/templates/_ikoner.html", encoding="utf-8").read()
    giltiga_ikoner = {x for pair in re.findall(r'namn\s*==\s*"([a-z0-9_]+)"|"([a-z0-9_]+)"\s*:', ik_src) for x in pair if x}
    for path in sorted(glob.glob("src/diarium/templates/*.html")):
        txt = open(path, encoding="utf-8").read()
        for m in re.finditer(r"<summary[^>]*>(.*?)</summary>", txt, re.S):
            inre = m.group(1)
            if "hjalp(" in inre or "<details" in inre:
                fel_summary.append(f"{path}: {inre.strip()[:80]}")
        for m in re.finditer(r"<p\b[^>]*>(.*?)</p>", txt, re.S):
            if "hjalp(" in m.group(1) or "<details" in m.group(1):
                fel_p.append(f"{path}: {m.group(0).strip()[:80]}")
        for m in re.finditer(r'ikon\(\s*"([a-z0-9_]+)"', txt):
            if m.group(1) not in giltiga_ikoner:
                fel_ikon.append(f"{path}: okänd ikon {m.group(1)!r}")
    assert not fel_summary, "Nästlad <details>/hjalp() i <summary>:\n" + "\n".join(fel_summary)
    assert not fel_p, "Ogiltig <details>/hjalp() inuti <p> (använd <div>):\n" + "\n".join(fel_p)
    assert not fel_ikon, "Okända ikon()-namn:\n" + "\n".join(fel_ikon)


def test_etapp1_idag_handling_arende_begaran_beslut(env):
    """Etapp 1: fasstyrt öppet/stängt och ?-ikoner i de dagliga kärnflödena."""
    client, db = env
    logga_in(client, "ADMIN")

    # Idag (ADMIN): ?-ikoner vid rubriker.
    s_idag = _soup(client, "/")
    assert s_idag.select_one("#att-gora-hjalp") is not None
    assert s_idag.select_one("#taggar-hjalp") is not None

    # Handling: diarieförd + granskad (utan aktiv begäran/stopp) har sekundära kort stängda som standard.
    hid_klar = rader(db, "SELECT h.id FROM handling h WHERE h.arende_id IS NOT NULL AND h.gallrad_at IS NULL "
                         "AND h.granskad_av IS NOT NULL AND h.begransad_at IS NULL AND h.gallringsstopp_at IS NULL "
                         "AND h.id NOT IN (SELECT handling_id FROM begaran_handling) "
                         "AND h.id NOT IN (SELECT COALESCE(kalla_handling_id, 0) FROM begaran) "
                         "ORDER BY h.id LIMIT 1")
    assert hid_klar is not None
    s_h = _soup(client, f"/handlingar/{hid_klar}")
    mer = s_h.select_one("details#arende-atgarder.handling-mer")
    assert mer is not None and not mer.has_attr("open"), hid_klar
    for sel in ("details#handlingslogg.fallbar", "details#andringar-kort.fallbar"):
        el = s_h.select_one(sel)
        if el is not None:
            assert not el.has_attr("open"), (sel, hid_klar)

    # Handling som ingår i öppen begäran: aktiv gallringsstopp-notis håller #arende-atgarder öppen.
    hid_hinder = rader(db, "SELECT h.id FROM handling h JOIN begaran_handling bh ON bh.handling_id = h.id "
                           "JOIN begaran b ON b.id = bh.begaran_id WHERE b.status = 'NY' AND h.arende_id IS NOT NULL LIMIT 1")
    if hid_hinder:
        s_hh = _soup(client, f"/handlingar/{hid_hinder}")
        assert s_hh.select_one("details#arende-atgarder.handling-mer").has_attr("open")

    # Handling utan ärende: #arende-atgarder ska vara öppen så registratorn kan koppla/starta ärende direkt.
    hid_utan = rader(db, "SELECT id FROM handling WHERE arende_id IS NULL AND gallrad_at IS NULL LIMIT 1")
    if hid_utan:
        s_hu = _soup(client, f"/handlingar/{hid_utan}")
        mer = s_hu.select_one("details#arende-atgarder.handling-mer")
        assert mer is not None and mer.has_attr("open")

    # Ärende: #avsluta öppen när inga öppna uppgifter finns; efter ny uppgift via HTTP blir #uppgifter-lista öppen och #avsluta stängd.
    aid = rader(db, "SELECT a.id FROM arende a WHERE a.status = 'OPPEN' AND a.typ = 'ARENDE' "
                    "AND NOT EXISTS (SELECT 1 FROM arende_uppgift u WHERE u.arende_id = a.id AND u.klar_at IS NULL) LIMIT 1")
    assert aid is not None
    s_au = _soup(client, f"/arenden/{aid}")
    avsl = s_au.select_one("details#avsluta.fallbar")
    assert avsl is not None and avsl.has_attr("open")

    csrf = client.cookies.get("csrf", "")
    uid = rader(db, "SELECT id FROM anvandare WHERE roll = 'ADMIN' LIMIT 1")
    r_u = client.post(f"/api/arenden/{aid}/uppgift",
                      data={"text": "Testuppgift för fällbart kort", "ansvarig": uid, "tidsmal_at": "2027-01-15"},
                      headers={"X-CSRF": csrf, "HX-Request": "true"})
    assert r_u.status_code == 200, r_u.text
    s_am = _soup(client, f"/arenden/{aid}")
    upp = s_am.select_one("details#uppgifter-lista")
    avsl2 = s_am.select_one("details#avsluta.fallbar")
    assert upp is not None and upp.has_attr("open")
    assert avsl2 is not None and not avsl2.has_attr("open")

    # Begäran: #valda är fällbar (öppen i samla/prova) och #kommentarer stängd när 0 kommentarer.
    bid = rader(db, "SELECT id FROM begaran WHERE status = 'NY' ORDER BY id LIMIT 1")
    if bid:
        s_b = _soup(client, f"/begaran/{bid}")
        valda = s_b.select_one("details#valda.fallbar")
        komm = s_b.select_one("details#kommentarer.fallbar")
        assert valda is not None and valda.has_attr("open")
        assert komm is not None and not komm.has_attr("open")

    # Beslut + Idag (som BESLUTSFATTARE): #huvudman-kort är fällbart; #steg1 är fällbart kort.
    logga_in(client, "BESLUTSFATTARE")
    s_rektor_idag = _soup(client, "/")
    assert s_rektor_idag.select_one("details#huvudman-kort.fallbar") is not None
    bid_beslut = rader(db, "SELECT b.id FROM begaran b WHERE b.status = 'NY' "
                           "AND EXISTS (SELECT 1 FROM begaran_handling bh WHERE bh.begaran_id = b.id) LIMIT 1")
    if bid_beslut:
        s_bes = _soup(client, f"/beslut/{bid_beslut}")
        assert s_bes.select_one(f"details#steg1-{bid_beslut}.fallbar") is not None


def test_etapp2_huvudman_och_klagomal(env):
    """Etapp 2: Styrelsens rum har fällbara kort; själv-jäv är hopfälld rad."""
    client, db = env
    logga_in(client, "HUVUDMAN")
    s_hm = _soup(client, "/huvudman")
    for cid in ("anmalningar", "klagomal-idag", "incidenter", "styrdokument-styrelsen"):  # Att besluta ingår i Att göra och Styrdokument (D9, 2026-12-22)
        el = s_hm.select_one(f"details#{cid}.fallbar")
        assert el is not None, f"Saknar details#{cid}.fallbar på /huvudman"

    # Skapa ett klagomål via HTTP och kontrollera att själv-jäv är hopfälld rad.
    logga_in(client, "ADMIN")
    csrf = client.cookies.get("csrf", "")
    r = client.post("/api/klagomal", data={"rubrik": "Test klagomål fallbart", "om": "UNDERVISNING"},
                    headers={"X-CSRF": csrf, "HX-Request": "true"})
    assert r.status_code == 200, r.text
    kid = rader(db, "SELECT MAX(id) FROM arende WHERE typ = 'KLAGOMAL'")
    logga_in(client, "HUVUDMAN")
    s_k = _soup(client, f"/klagomal/{kid}")
    jav = s_k.select_one("details#sjalv-jav-ruta.sjalv-jav-rad")
    assert jav is not None and not jav.has_attr("open")


def test_etapp3_eht_arende(env):
    """Etapp 3: EHT-ärendet håller uppgifter öppna och sekundära kort fasstyrda."""
    from test_eht_hjalp import elevareende
    client, db = env
    logga_in(client, "EHT")
    aid = elevareende(client)
    assert aid is not None
    s_e = _soup(client, f"/eht/arenden/{aid}")
    assert s_e.select_one("section#uppgifter") is not None
    assert s_e.select_one("details#deltagare.fallbar") is not None
    avsl = s_e.select_one("details#avsluta.fallbar")
    assert avsl is not None and not avsl.has_attr("open")


def test_etapp4_styrning_drift_och_konto(env):
    """Etapp 4: Gallring, Kalendarium, Inlämningar, Styrdokument, IHP, Mitt konto och Revisor."""
    client, _ = env
    logga_in(client, "ADMIN")

    s_g = _soup(client, "/gallring")
    assert s_g.select_one("#gallring-hjalp") is not None
    assert s_g.select_one("details#gjorda.fallbar") is not None
    assert not s_g.select_one("details#gjorda.fallbar").has_attr("open")

    s_k = _soup(client, "/kalendarium")
    assert s_k.select_one("#kalendarium-hjalp") is not None
    ny_h = s_k.select_one("details#ny-handelse.fallbar")
    assert ny_h is not None and not ny_h.has_attr("open")

    s_i = _soup(client, "/inlamningar")
    assert s_i.select_one("#li-besluta-hjalp") is not None

    s_sd = _soup(client, "/installningar/styrdokument")
    assert s_sd.select_one("#styrdok-hjalp") is not None
    assert s_sd.select_one("details#publicering.fallbar") is not None

    s_ihp = _soup(client, "/installningar/ihp")
    assert s_ihp.select_one("#ihp-hjalp") is not None

    s_mk = _soup(client, "/mitt-konto")
    rt = s_mk.select_one("details#rundtur")
    assert rt is not None and not rt.has_attr("open")
    # Rundtur ligger före Inloggningar (så Logga ut på alla enheter står sist).
    ids = [d.get("id") for d in s_mk.select("main details[id]")]
    assert ids.index("rundtur") < ids.index("inloggningar")

    logga_in(client, "SYSADMIN")
    s_sd_sys = _soup(client, "/installningar/styrdokument")
    us = s_sd_sys.select_one("details#underskrifter-installning.fallbar")
    assert us is not None and not us.has_attr("open")

    logga_in(client, "REVISOR")
    s_rev = _soup(client, "/")
    assert s_rev.select_one("#revisor-hjalp") is not None
