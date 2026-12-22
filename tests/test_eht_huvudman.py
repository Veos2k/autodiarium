"""Natten 2026-10-24/25 (docs/plan/2026-10-24_natt_huvudman_larm.md). Användaren 2026-10-24 kväll:

- "När rektorn får en uppgift att Anmäla till huvudman ... fastnar rektorn ... rektorn ska kunna läsa notisen från EHT,
  alltså länken till ärendet, utan ytterligare information och skicka notis vidare till Huvudmannen."
- "Huvudmannens epostadress ska också gå att registrera i inställningar för systemadmin."
- "Jag vill inte skicka känslig information över mail, så länk är allt de får."
- "Ska det finnas en speciell notis för Larm".
- "skicka vidare till huvudman-notiser [ska] stå under idag också. likt Att granska."
- "varför kommer http://127.0.0.1:8099/arenden/17#uppgifter-lista om jag ändå inte kan göra något åt saken."
- Rader går att ta bort och lägga till; självkontrollen visas inte; Utökad utredning i ett gjort steg är inte tom.

Allt via HTTP (AGENTS.md T1), med fel roll (T3), avgränsat till sin del av sidan (T4)."""
# Ändrat medvetet (2026-11-18, användaren: "it should say huvudman everywhere"): testerna läser "huvudman" i stället för "huvudmannen".
import json
import os
import sys

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, id_for_roll, logga_in, rader, skapa_elevarende  # noqa: E402,F401
from test_eht import byt  # noqa: E402,F401
from test_eht_formular import INFORMERA, nytt_krankningsarende, sida, skicka, stegen_fore_gjorda, uppgift  # noqa: E402

HUGO = ("Hanna Huvudman", "huvudmannens-kod-123")  # ett konto till, utöver Hugo i demodatan


@pytest.fixture
def mejl(env, monkeypatch):
    """Mejlen som skickas, och huvudmannens adress under Inställningar."""
    from diarium import epost
    client, db = env
    skickat = []
    monkeypatch.setattr(epost, "installd", lambda: True)
    monkeypatch.setattr(epost, "skicka", lambda till, amne, text, **k: skickat.append((till, amne, text, k.get("avsandare"))))
    logga_in(client, "SYSADMIN")
    r = client.post("/api/installningar/skolregister", data={"eht_huvudman_epost": "huvudman@kommunen.se"}, headers=cid(client))
    assert r.status_code in (200, 204), r.text[:200]
    return skickat


def huvudmannen(client):
    """Ett konto med rollen HUVUDMAN, skapat av systemadmin."""
    logga_in(client, "SYSADMIN")
    r = client.post("/api/anvandare", data={"namn": HUGO[0], "roll": "HUVUDMAN", "token": HUGO[1]}, headers=cid(client))
    assert r.status_code == 200, r.text[:200]


def som_huvudmannen(client):
    r = client.post("/inlogg", data={"namn": HUGO[0], "token": HUGO[1]}, follow_redirects=False)
    assert r.status_code == 303


def html(client, vag):
    return BeautifulSoup(client.get(vag).text, "html.parser")


def test_rektorn_anmaler_med_ett_klick_och_mejlet_har_bara_lanken(env, mejl):
    client, db = env
    huvudmannen(client)
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    assert skicka(client, aid, uppgift(db, aid, "INFORMERA_REKTOR"), INFORMERA).status_code == 200
    # Elevhälsan ser vem som gör steget, och får inte skicka det.
    assert "Rektorn anmäler" in html(client, f"/eht/arenden/{aid}").select_one("#huvudman-ruta").get_text()
    assert client.post(f"/api/eht/arenden/{aid}/huvudman", data={"granskad": "1"}, headers=cid(client)).status_code == 403
    byt(client, "BESLUTSFATTARE")
    # Ändrat medvetet (NS9, beslut av användaren 2026-12-22): anmälan är en rad i ärendets kort, samma kort på Idag och /eht,
    # i stället för en egen tabell. Raden leder till rutan där rektorn läser anmälan före utskicket.
    for vag, plats in (("/", "#fas-ovrigt"), ("/eht", "#vantar")):
        rad = html(client, vag).select(f"{plats} #kort-{aid} li.vantar-uppgift")
        assert len(rad) == 1 and rad[0].a.get_text() == "Anmäl till huvudman" and "arbetsdag" in rad[0].select_one(".bricka").get_text()
        assert rad[0].a["href"] == f"/eht/arenden/{aid}#huvudman-ruta"
    idag = html(client, "/")
    assert idag.select_one("#flik-ovrigt .fasflode-raknare").get_text(strip=True) == str(
        len(idag.select("#fas-ovrigt li.vantar-uppgift"))), "siffran på fliken är antalet rader"
    # Ändrat medvetet (genomgång 2026-12-05, bo-V1/G32): ett tomt steg har ingen egen lista längre, så kontrollen
    # gäller hela diariets fyra steg (inget av dem nämner huvudman).
    assert not any("huvudman" in d.get_text().lower() for d in idag.select("#att-gora .att-gora-fas:not(#fas-ovrigt)"))
    mejl.clear()
    r = client.post(f"/api/eht/arenden/{aid}/huvudman", data={"granskad": "1"}, headers=cid(client))
    assert r.status_code == 200 and "Huvudmannen har fått ett mejl" in r.json()["text"]
    till, amne, text, avs = next(m for m in mejl if m[0] == "huvudman@kommunen.se")
    assert amne == "En kränkning har anmälts till huvudmannen" and avs == "Anmälan till huvudman"
    rid = rader(db, "SELECT id FROM huvudman_anmalan WHERE arende_id = ?", (aid,))
    assert f"/huvudman/{rid}" in text
    for hemligt in ("Vera", "Vaskadotter", INFORMERA["vad"][:20], rader(db, "SELECT arende_nr FROM arende WHERE id = ?", (aid,))):
        assert hemligt not in text, "mejlet har bara länken"
    assert "Anmäl till huvudman" not in html(client, "/").select_one("#att-gora").get_text()


def test_huvudmannen_ser_bara_anmalan_och_lage(env, mejl):
    client, db = env
    huvudmannen(client)
    logga_in(client, "BESLUTSFATTARE")
    aid = nytt_krankningsarende(client)
    assert client.post(f"/api/eht/arenden/{aid}/huvudman", data={"granskad": "1"}, headers=cid(client)).status_code == 200
    rid = rader(db, "SELECT id FROM huvudman_anmalan WHERE arende_id = ?", (aid,))
    som_huvudmannen(client)
    # Inloggningen leder till huvudmannens sida; allt annat är stängt.
    assert client.get("/", follow_redirects=False).headers["location"] == "/huvudman"
    # Ändrat medvetet (S4, docs/plan/2026-11-13_sex_beslut.md): andra sidor förklarar i stället för att tyst skicka vidare.
    for vag in (f"/eht/arenden/{aid}", "/sok", "/eht", "/installningar"):
        r = client.get(vag, follow_redirects=False, headers={"accept": "text/html"})
        assert r.status_code == 403 and "Huvudmannen arbetar på sin egen sida" in r.text and 'href="/"' in r.text, vag
    assert client.post("/api/arenden", data={"typ": "ELEVHALSA", "rubrik": "Elevärende, åk 7", "larm": "Annat allvarligt"},
                       headers=cid(client)).status_code == 403
    lista = html(client, "/huvudman")
    assert "1 ny som du inte har läst" in lista.select_one("#huvudman-olasta").get_text()
    assert "Kränkande behandling" in lista.select_one("#huvudman-lista").get_text()
    s = html(client, f"/huvudman/{rid}")
    text = s.select_one("#huvudman-anmalan").get_text()
    assert "Har utredningen börjat?" in text and "Utred vad som har hänt" in s.select_one("#huvudman-steg").get_text()
    for namn in ("Vera", "Vaskadotter", "Max"):
        assert namn not in s.select_one("main").get_text(), "inga namn för huvudman"
    assert client.post(f"/api/huvudman/{rid}/last", headers=cid(client)).status_code == 204
    assert html(client, f"/huvudman/{rid}").select_one("#huvudman-last")
    # Rektorn ser att huvudmannen har läst.
    logga_in(client, "BESLUTSFATTARE")
    assert "Huvudmannen läste anmälan" in html(client, f"/eht/arenden/{aid}").select_one("#huvudman-gjord").get_text()
    # Fel roll: rektorn kan inte läsa huvudmannens sida eller kvittera.
    assert client.get("/huvudman", follow_redirects=False).status_code in (303, 403)
    assert client.post(f"/api/huvudman/{rid}/last", headers=cid(client)).status_code == 403


def test_anmalan_innan_nagon_tagit_arendet_gor_steget_gjort(env, monkeypatch, mejl):
    """Rektorn får notisen när kränkningen anmäls på webben, och kan anmäla direkt. När elevhälsan tar ärendet är
    steget redan gjort."""
    from test_eht_anmal import _skicka, falsk_ai
    client, db = env
    falsk_ai(monkeypatch)
    aid = _skicka(client, db)
    assert rader(db, "SELECT typ FROM arende WHERE id = ?", (aid,)) == "KRANKNING"
    logga_in(client, "BESLUTSFATTARE")
    assert client.post(f"/api/eht/arenden/{aid}/huvudman", data={"granskad": "1"}, headers=cid(client)).status_code == 200
    logga_in(client, "EHT")
    assert client.post(f"/api/eht/arenden/{aid}/ta", headers=cid(client)).status_code == 200
    assert rader(db, "SELECT klar_at FROM arende_uppgift WHERE arende_id = ? AND mall = 'ANMAL_HUVUDMAN'", (aid,))


def test_larm_valjs_vid_registreringen_och_syns_som_symbol(env, mejl):
    """Användaren 2026-10-25: "Larmfunktionen ska inte finnas där [på elevärendet], utan i steget då man skapar ärendet
    och som en flagga när rektorns notifikation genereras och skickas. Sedan kan en symbol på elevärendet visa att ett
    larm har skickats, förslagsvis i fältet Anmälan till huvudmannen." """
    client, db = env
    huvudmannen(client)
    logga_in(client, "EHT")
    ny = html(client, "/eht").select_one("#ny form")
    assert [o.get_text() for o in ny.select("select[name=larm] option")][0] == "Inget larm"
    assert "Risk för elevens liv eller hälsa" in [o.get_text() for o in ny.select("select[name=larm] option")]
    data = {"typ": "ELEVHALSA", "rubrik": "Elevärende, åk 7"}
    r = client.post("/api/arenden", data={**data, "larm": "Påhittat"}, headers=cid(client))
    assert r.status_code == 400 and r.headers.get("X-Fel-Falt") == "larm"
    mejl.clear()
    r = client.post("/api/arenden", data={**data, "larm": "Risk för elevens liv eller hälsa"}, headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    aid = r.json()["id"]
    amnen = {(m[0], m[1]) for m in mejl}
    assert ("huvudman@kommunen.se", "Skolan larmar om ett allvarligt elevärende") in amnen
    rektor_adr = [m for m in mejl if m[1] == "Larm: ett allvarligt elevärende"]
    assert all("Risk för" not in m[2] for m in mejl), "skälet står inte i mejlen"
    rektor = id_for_roll(db, "BESLUTSFATTARE")
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE anvandare_id = ? AND skal = 'eht_larm'", (rektor,)) == 1
    assert rektor_adr == [] or all("/eht/arenden/" in m[2] for m in rektor_adr)
    # Symbolen står i rutan på elevärendet. Rutan Larma och vägen dit finns inte längre.
    s = html(client, f"/eht/arenden/{aid}")
    m = s.select_one("#huvudman-ruta #larm-markering")
    assert m and m.select_one(".eht-larm-symbol") and "Risk för elevens liv eller hälsa" in m.get_text()
    assert "Huvudmannen har inte läst larmet än" in m.get_text()
    assert not s.select_one("details#larm") and not s.select_one('form[hx-post$="/larm"]')
    assert client.post(f"/api/eht/arenden/{aid}/larm", data={"skal": "Annat allvarligt"}, headers=cid(client)).status_code == 404
    som_huvudmannen(client)
    lista = html(client, "/huvudman").select_one("#huvudman-lista")
    assert "Larm" in lista.get_text() and "Risk för elevens liv eller hälsa" in lista.get_text()
    # Registratorn har inget larm: valet finns bara för elevhälsan och rektorn.
    logga_in(client, "ADMIN")
    r = client.post("/api/arenden", data={**data, "larm": "Annat allvarligt"}, headers=cid(client))
    assert r.status_code == 200
    assert rader(db, "SELECT COUNT(*) FROM huvudman_anmalan WHERE arende_id = ?", (r.json()["id"],)) == 0
    logga_in(client, "REVISOR")
    assert client.post("/api/arenden", data={**data, "larm": "Annat allvarligt"}, headers=cid(client)).status_code in (303, 403)


def test_huvudmannens_adress_och_konton_under_installningar(env):
    client, db = env
    huvudmannen(client)
    logga_in(client, "SYSADMIN")
    s = html(client, "/installningar").select_one("#huvudman-anmalan")
    assert s.select_one("input[name=eht_huvudman_epost]") and HUGO[0] in s.select_one("#huvudman-konton").get_text()
    assert not html(client, "/installningar").select_one("#skolregister input[name=eht_huvudman_epost]"), "en plats"
    r = client.post("/api/installningar/skolregister", data={"eht_huvudman_epost": "inte en adress"}, headers=cid(client))
    assert r.status_code == 400
    logga_in(client, "BESLUTSFATTARE")
    assert client.post("/api/installningar/skolregister", data={"eht_huvudman_epost": "a@b.se"},
                       headers=cid(client)).status_code == 403


def test_rektorns_lankar_leder_till_eht(env):
    """Förut ledde en uppgift i ett elevärende till /arenden/17#uppgifter-lista, där rektorn inte kunde göra något."""
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    uid = uppgift(db, aid, "UTRED")
    # Bara det som går att göra nu står i kortet, som på /eht (D2), så stegen före är gjorda (NS9, beslut av användaren 2026-12-22).
    stegen_fore_gjorda(db, aid, "UTRED")
    rektor = id_for_roll(db, "BESLUTSFATTARE")
    from test_elevarende_p0 import exekvera
    exekvera(db, "UPDATE arende_uppgift SET ansvarig = ? WHERE id = ?", (rektor, uid))
    logga_in(client, "BESLUTSFATTARE")
    lankar = [a["href"] for a in html(client, "/").select("#att-gora a")]
    assert f"/eht/arenden/{aid}/uppgifter/{uid}" in lankar
    assert not [x for x in lankar if x.startswith(f"/arenden/{aid}")]


def test_rader_tas_bort_och_laggs_till_utan_tak_pa_fyra(env):
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    uid = uppgift(db, aid, "UTRED")
    data = {"utkast": "1"}
    for i in range(7):  # förut högst fyra samtal
        data.update({f"samtal-{i}-med": f"Person {i}", f"samtal-{i}-text": f"Samtal nummer {i}."})
    assert client.post(f"/api/eht/arenden/{aid}/uppgifter/{uid}", data=data, headers=cid(client)).status_code == 204
    s = sida(client, aid, uid).select_one('fieldset[data-rader="samtal"]')
    rader_ = [r for r in s.select("div.eht-rad[role=group]") if not r.find_parent("template")]
    assert len(rader_) == 7 and all(r.select_one("button[data-rad-bort]") for r in rader_)
    assert s.select_one("button[data-rad-ny]").get_text() == "Lägg till samtal"


def test_gjort_steg_utan_fragor_visar_ingen_tom_utokad_utredning(env):
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    stegen_fore_gjorda(db, aid, "UTRED")
    uid = uppgift(db, aid, "UTRED")
    r = skicka(client, aid, uid, {"vad": "Max knuffade Vera.", "bedomning": "Det går inte att avgöra",
                                  "motivering": "Ord står mot ord.", "vardnadshavare": "Ja"})
    assert r.status_code == 200, r.text[:300]
    s = sida(client, aid, uid)
    assert s.select_one("#eht-formular") and not s.select_one("#utokad"), "ingen tom sektion"


def test_knappen_anmal_skickar_direkt_och_heter_huvudman_aven_i_gamla_steg(env, mejl):
    """Anmäl-knappen i uppgiftstabellen skickar anmälan direkt (ej för EHT), och äldre 'huvudmannen'-steg visas som 'huvudman'."""
    import sqlite3
    from test_eht import byt
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    assert skicka(client, aid, uppgift(db, aid, "INFORMERA_REKTOR"), INFORMERA).status_code == 200
    with sqlite3.connect(db) as c:
        c.execute("UPDATE arende_uppgift SET text = 'Anmäl till huvudmannen (skollagen 6 kap. 10 §, rektorn gör det)' "
                  "WHERE arende_id = ? AND mall = 'ANMAL_HUVUDMAN'", (aid,))

    steget = lambda s: next(tr for tr in s.select("tbody tr") if "skollagen 6 kap. 10 §" in tr.get_text(" "))
    assert not steget(html(client, f"/eht/arenden/{aid}")).select(f'[hx-post="/api/eht/arenden/{aid}/huvudman"]')

    byt(client, "BESLUTSFATTARE")
    sida_fore = html(client, f"/eht/arenden/{aid}")
    rad = steget(sida_fore)
    assert "Anmäl till huvudman (skollagen 6 kap. 10 §, rektorn gör det)" in rad.get_text(" ") and "huvudmannen" not in rad.get_text(" ")
    assert "Anmälan till huvudman" in sida_fore.select_one("#huvudman-ruta-rubrik").get_text(" ")
    idag = html(client, "/")
    kort = idag.select_one(f"#fas-ovrigt #kort-{aid}").get_text(" ")
    assert "Anmäl till huvudman" in kort and "huvudmannen" not in kort and "Anmäl till huvudmannen" not in idag.get_text(" ")

    # Beslut av användaren 2026-12-16: uppgiftstabellen länkar till granskningsrutan (#huvudman-ruta) i stället för att
    # skicka blint utan att rektorn granskat förhandsgranskningen och bekräftat utskicket.
    assert rad.select_one('a[href="#huvudman-ruta"]') and not rad.select(f'a[href^="/eht/arenden/{aid}/uppgifter/"]')
    assert not rad.select(f'button[hx-post="/api/eht/arenden/{aid}/huvudman"]')
    form = sida_fore.select_one(f'form#huvudman-form[hx-post="/api/eht/arenden/{aid}/huvudman"]')
    assert form and form.select_one("input#huvudman-granskad[required]") and form.select_one("button#huvudman-skicka")
    assert client.post(form["hx-post"], data={"granska_krav": "1", "granskad": "1"}, headers=cid(client)).status_code == 200
    sida_efter = html(client, f"/eht/arenden/{aid}")
    assert "Rektorn anmälde kränkningen till huvudman" in sida_efter.select_one("#huvudman-ruta").get_text(" ")
    assert not steget(sida_efter).select("button") and not steget(sida_efter).select('a[href="#huvudman-ruta"]')
