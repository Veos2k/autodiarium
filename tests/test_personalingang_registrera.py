"""Personalingång: ny uppdelning (Registrera uppgifter: Kränkning, Olycksfall, Handling; Hämta uppgifter),
borttagen 112-box och "Sidan är för skolans..."-text, samt upplysning + ?-lathund om enklare kränkningar
(beslut av användaren 2026-11-23). Allt via HTTP (AGENTS.md T1, T3, T4)."""
import json
import os
import re
import sqlite3
import sys

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from anmal_hjalp import falsk_post, porten  # noqa: E402
from test_eht_anmal import ANMALAN, nollstall  # noqa: E402,F401
from test_elevarende_p0 import env  # noqa: E402,F401
from test_en_sida import _utan_ai  # noqa: E402


@pytest.fixture
def mejl(monkeypatch):
    from diarium import eht
    eht._ANMAL_SENASTE.clear()
    return falsk_post(monkeypatch)


def _db(db):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    return c


def test_personalingang_utan_112_och_med_registrera_uppgifter(env, mejl):
    client, _ = env
    # Före porten: ingen 112-box och ingen "Sidan är för skolans"-text
    s_port = BeautifulSoup(client.get("/lamna-in").text, "html.parser")
    assert not s_port.select_one(".anmal-fara")
    assert "112" not in s_port.get_text()
    assert "Sidan är för skolans" not in s_port.get_text()

    # Bakom porten: Registrera uppgifter (Kränkning, Olycksfall, Handling) + Hämta uppgifter
    porten(client, ANMALAN["epost"])
    s = BeautifulSoup(client.get("/lamna-in").text, "html.parser")
    assert not s.select_one(".anmal-fara")
    assert "112" not in s.get_text()
    assert "Sidan är för skolans" not in s.get_text()
    assert _utan_ai(s)

    reg = s.select_one("#li-lamna")
    hamta = s.select_one("#li-hamta")
    assert reg.select_one("h2").get_text(strip=True) == "Registrera uppgifter"
    assert hamta.select_one("h2").get_text(strip=True) == "Hämta uppgifter"

    # Ändrat medvetet (P1-IMP-01): Registrera uppgifter har nu fyra val inkl. Oro för barn eller elev (?val=oro).
    # Ändrat medvetet (beslut av användaren 2026-12-04, KP1): femte kortet Klagomål (?val=klagomal) enbart för verifierad personal bakom Porten.
    # Ändrat medvetet (beslut av användaren 2026-12-06, OF1): sjätte kortet Omhändertaget föremål (?val=foremal, 5 kap. 22–24 §§ skollagen).
    # Ändrat medvetet (beslut av användaren 2026-12-07, TA1): sjunde kortet Tjänsteanteckning (?val=anteckning).
    reg_kort = [(a["id"], a["href"], a.select_one("strong").get_text(strip=True)) for a in reg.select("a.li-val-ruta")]
    assert reg_kort == [
        ("li-val-elev", "/lamna-in?val=elev", "Kränkning"),
        ("li-val-oro", "/lamna-in?val=oro", "Oro för barn eller elev"),
        ("li-val-olycka", "/lamna-in?val=olycka", "Olycksfall"),
        ("li-val-fil", "/lamna-in?val=fil", "Handling"),
        ("li-val-klagomal", "/lamna-in?val=klagomal", "Klagomål"),
        ("li-val-foremal", "/lamna-in?val=foremal", "Omhändertaget föremål"),
        ("li-val-anteckning", "/lamna-in?val=anteckning", "Tjänsteanteckning"),
    ], reg_kort
    assert [a["href"] for a in hamta.select("a.li-val-ruta")] == ["/lamna-in?val=tjanst", "/lamna-in?val=mina"]


def test_krankningsanmalan_upplyser_om_enklare_krankningar_med_fratecken_lathund(env, mejl):
    client, _ = env
    porten(client, ANMALAN["epost"])
    s = BeautifulSoup(client.get("/lamna-in?val=elev").text, "html.parser")
    assert not s.select_one(".anmal-fara")
    assert "112" not in s.get_text()
    assert _utan_ai(s)

    info = s.select_one('[data-steg="vad"] #anmal-enklare-info')
    assert info is not None, "upplysningen ska bara visas på första steget (data-steg=vad)"
    assert len(s.select("#anmal-enklare-info")) == 1
    info_text = info.get_text(" ", strip=True).lower()
    # Både vad som MÅSTE anmälas och vad som INTE ska anmälas framgår tydligt på första sidan
    assert "måste anmäla" in info_text
    # Ändrat medvetet (D1 och P3, docs/plan/2026-12-22_granskning_design.md): en enstaka händelse behöver inte anmälas, men kan sparas.
    assert "behöver inte anmäla" in info_text and "spara dem gärna ändå" in info_text
    assert "enklare" in info_text
    assert info.select_one('a[href="/lamna-in?val=olycka"]') is not None

    # ?-knapp direkt till höger om "Vad ska anmälas här?" i en div (inte <p>, som stänger sig före <details>)
    rubrik = info.select_one("div.anmal-regler-rubrik")
    assert rubrik is not None, "div.anmal-regler-rubrik saknas"
    assert rubrik.find("strong", recursive=False).get_text(strip=True) == "Vad ska anmälas här?"
    hjalp = rubrik.find("details", class_="hjalp", recursive=False)
    assert hjalp is not None, "?-lathund ska ligga direkt bredvid rubriken i div.anmal-regler-rubrik"
    lathund_text = hjalp.get_text(" ", strip=True)
    for ord_ in ("Allvarlig", "Upprepad", "personal", "trakasserier", "exempel"):
        assert ord_.lower() in lathund_text.lower(), ord_

    # Under "Vad är det? *" finns ENDAST de lagstadgade alternativen i 6 kap. 10 § 2–3 st. skollagen
    radios = s.select("fieldset#anmal-allvar input[type=radio][name=allvar]")
    assert [r["value"] for r in radios] == ["ALLVARLIG", "UPPREPAD", "PERSONAL", "ENSTAKA"]
    for r in radios:
        lab = r.find_parent("label")
        assert lab is not None
        assert "6 kap. 10 §" in lab.get_text(" ", strip=True)
        assert lab.select_one(".urval-besk") and len(lab.select_one(".urval-besk").get_text(strip=True)) > 20


def test_olycksfall_genom_porten_och_hela_flodet_via_http(env, mejl):
    """T1 + T3: /lamna-in?val=olycka går genom porten, skapar OLYCKA-ärende med UPPRATTAD/PERSONALPORTAL utan tvångssekretess."""
    client, db = env

    # Utan port-session: porten visas, inte formuläret
    r_utan = client.get("/lamna-in?val=olycka")
    assert r_utan.status_code == 200
    assert BeautifulSoup(r_utan.text, "html.parser").select_one("form#porten input[name=val][value=olycka]")

    # Gå genom porten med val=olycka -> landar på /lamna-in?val=olycka
    assert client.post("/lamna-in/porten", data={"epost": ANMALAN["epost"], "val": "olycka"}).status_code == 200
    lank = re.search(r"/lamna-in/oppna/[\w-]+", mejl[-1][2]).group(0)
    r_oppna = client.post(lank, follow_redirects=False)
    assert r_oppna.status_code == 303 and r_oppna.headers["location"] == "/lamna-in?val=olycka"

    s = BeautifulSoup(client.get("/lamna-in?val=olycka").text, "html.parser")
    assert s.select_one("#anmal-vag").get_text(strip=True) == "Olycksfall"
    assert not s.select_one(".anmal-fara")
    assert not s.select_one("#anmal-enklare-info")
    assert s.select_one('input[type=hidden][name=sort_forval][value="OLYCKA"]')
    assert _utan_ai(s)

    # Skicka steg 1 -> redirect till /anmal/bekrafta/{token} -> skicka steg 2
    form_data = {
        "vad": "På lunchrasten snubblade en elev i 4B vid gungorna och fick ett skrubbsår på knät.",
        "allvar": "ANNAT",
        "sort_forval": "OLYCKA",
        "lost": "Ja, det har upphört",
    }
    r1 = client.post("/anmal", data=form_data, follow_redirects=False)
    assert r1.status_code == 303, r1.text[:300]
    bekrafta_url = r1.headers["location"]
    s2 = BeautifulSoup(client.get(bekrafta_url).text, "html.parser")
    assert s2.select_one("#anmal-vag").get_text(strip=True) == "Olycksfall"
    assert s2.select_one('input[type=hidden][name=sort_forval][value="OLYCKA"]')

    r2 = client.post(bekrafta_url, data=form_data)
    assert r2.status_code == 200, r2.text[:300]
    assert "x-klart" not in {k.lower() for k in r2.headers}, "kvittosidan visar inte dubbel toast ovanför rubriken"
    s_klar = BeautifulSoup(r2.text, "html.parser")
    nr = s_klar.find(id="anmal-nr").get_text(strip=True)
    assert "diariet" in s_klar.find(id="anmal-spar").get_text().lower()
    assert _utan_ai(s_klar)

    c = _db(db)
    a = c.execute("SELECT id, typ, rubrik FROM arende WHERE arende_nr = ?", (nr,)).fetchone()
    assert a["typ"] == "OLYCKA"
    assert a["rubrik"].startswith("Anmälan om olycka eller tillbud")
    h = c.execute("SELECT riktning, kanal, upprattad_av, avsandare, sekretess_lagrum, beskrivning FROM handling WHERE arende_id = ?",
                  (a["id"],)).fetchone()
    assert (h["riktning"], h["kanal"], h["upprattad_av"], h["avsandare"]) == ("UPPRATTAD", "PERSONALPORTAL", "Ola Idrott", None)
    assert h["beskrivning"] == "Anmälan om olycka eller tillbud"
    assert json.loads(h["sekretess_lagrum"] or "[]") == []
    assert c.execute("SELECT COUNT(*) FROM notis WHERE skal = 'eht_ny_anmalan' AND lank = ?",
                     (f"/eht/arenden/{a['id']}",)).fetchone()[0] == 0
    c.close()


def test_avbryt_knapp_pa_vad_ar_det_och_kasta_utkast(env, mejl):
    """Beslut av användaren 2026-11-23: Avbryt på steget 'Vad är det?' (och på utkast) kastar anmälan och återgår till /lamna-in."""
    client, db = env
    porten(client, ANMALAN["epost"])

    # Steg 2 ('Vad är det?') på /lamna-in?val=elev har Avbryt bredvid Tillbaka och Nästa
    s = BeautifulSoup(client.get("/lamna-in?val=elev").text, "html.parser")
    steg_allvar = s.select_one('[data-steg="allvar"]')
    avbryt = steg_allvar.select_one("a#anmal-avbryt")
    assert avbryt is not None and avbryt["href"] == "/lamna-in" and "Avbryt" in avbryt.get_text()
    assert steg_allvar.select_one("[data-steg-bak]") and steg_allvar.select_one("[data-steg-fram]")

    # Skapa ett riktigt utkast via POST /anmal (med en bilaga) och avbryt det via POST /anmal/avbryt/{token}
    fore_h = _db(db).execute("SELECT COUNT(*) FROM handling").fetchone()[0]
    fore_a = _db(db).execute("SELECT COUNT(*) FROM arende").fetchone()[0]
    r1 = client.post(
        "/anmal",
        data={**ANMALAN, "allvar": "ALLVARLIG"},
        files={"filer": ("skarmbild.png", b"\x89PNG\r\n\x1a\n1234", "image/png")},
        follow_redirects=False,
    )
    assert r1.status_code == 303 and r1.headers["location"].startswith("/anmal/bekrafta/")
    bekrafta_url = r1.headers["location"]
    token = bekrafta_url.rsplit("/", 1)[1]

    s2 = BeautifulSoup(client.get(bekrafta_url).text, "html.parser")
    avbryt_utkast = s2.select_one(f'button[formaction="/anmal/avbryt/{token}"]')
    assert avbryt_utkast is not None and avbryt_utkast.has_attr("formnovalidate")
    assert "skarmbild.png" in s2.select_one("#anmal-granska-filer").get_text()

    c = _db(db)
    assert c.execute("SELECT COUNT(*) FROM anmal_utkast").fetchone()[0] == 1
    assert c.execute("SELECT COUNT(*) FROM anmal_fil").fetchone()[0] == 1
    c.close()

    r_avbryt = client.post(f"/anmal/avbryt/{token}", follow_redirects=False)
    assert r_avbryt.status_code == 303 and r_avbryt.headers["location"] == "/lamna-in"

    c = _db(db)
    assert c.execute("SELECT COUNT(*) FROM anmal_utkast").fetchone()[0] == 0
    assert c.execute("SELECT COUNT(*) FROM anmal_fil").fetchone()[0] == 0
    assert c.execute("SELECT COUNT(*) FROM handling").fetchone()[0] == fore_h
    assert c.execute("SELECT COUNT(*) FROM arende").fetchone()[0] == fore_a
    logg_rad = c.execute(
        "SELECT atgard, tabell, orsak FROM audit_logg WHERE tabell = 'anmal_utkast' AND atgard = 'DELETE' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    assert logg_rad is not None and "avbröts" in (logg_rad["orsak"] or "").lower()
    assert "ola" not in (logg_rad["orsak"] or "").lower()
    c.close()
    assert client.get(bekrafta_url).status_code == 404


def test_alla_rapporteringsvagar_enhetlig_ux(env, mejl):
    """Beslut av användaren 2026-11-23: enhetlig UI/UX (fas-ram, tillbakalänk, ikon i rubrik, Avbryt, inga gamla vägnamn)."""
    client, _ = env
    porten(client, ANMALAN["epost"])

    s_start = BeautifulSoup(client.get("/lamna-in").text, "html.parser")
    assert "oro för en elev" not in s_start.select_one("#li-val-elev").get_text().lower()

    for url in ("/lamna-in?val=elev", "/lamna-in?val=oro", "/lamna-in?val=olycka", "/lamna-in?val=fil", "/lamna-in?val=anteckning", "/lamna-in?val=tjanst"):
        s = BeautifulSoup(client.get(url).text, "html.parser")
        assert _utan_ai(s), url
        assert s.select_one("section.kort.fas-ram.fas-in") is not None, f"saknar fas-ram fas-in på {url}"
        assert s.select_one('a#anmal-byt[href="/lamna-in"]') is not None, f"saknar tillbakalänk på {url}"
        assert s.select_one("section.kort.fas-ram.fas-in h2 .del-ikon") is not None, f"saknar rubrikikon på {url}"
        assert s.select_one('a.anmal-avbryt[href="/lamna-in"]') is not None, f"saknar Avbryt-knapp på {url}"

    s_elev = BeautifulSoup(client.get("/lamna-in?val=elev").text, "html.parser")
    assert [li["data-for"] for li in s_elev.select("ol.stegvis-rad li")] == ["vad", "allvar", "lost", "granska"]
    assert s_elev.select_one('[data-steg="epost"]') is None and s_elev.select_one("input[name=epost]") is None
    assert s_elev.select_one('[data-steg="lost"] button[type=submit]') is not None

    s_olycka = BeautifulSoup(client.get("/lamna-in?val=olycka").text, "html.parser")
    assert s_olycka.select_one("ol.stegvis-rad") is None
    assert s_olycka.select_one('[data-steg="epost"]') is None and s_olycka.select_one("input[name=epost]") is None
    assert s_olycka.select_one('[data-steg="vad"] button[type=submit]') is not None

    s_fil = BeautifulSoup(client.get("/lamna-in?val=fil").text, "html.parser")
    assert s_fil.select_one("#li-rubrik").get_text(strip=True) == "Handling"
    assert "Något har hänt en elev" not in s_fil.select_one("#li-anmal").get_text()
    assert s_fil.select_one("input[name=epost]") is None

    css = open(os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "static", "app.css"), encoding="utf-8").read()
    assert ".anmal-form { max-width: none; }" in css
    assert ".li-form textarea, #tjanst-form textarea" in css


def test_handling_bekrafta_avbryt_kastar_utkast(env, mejl):
    """Handling-bekräftelsen har Avbryt som raderar utkastet och återgår till /lamna-in (404 för ogiltig länk)."""
    client, db = env
    porten(client, ANMALAN["epost"])

    r1 = client.post(
        "/lamna-in",
        data={"vad": "Protokoll som jag råkade välja fel fil för.", "riktning": "INKOMMEN", "kanal": "MEJL"},
        files=[("filer", ("fel.txt", b"fel fil", "text/plain"))],
        follow_redirects=False,
    )
    assert r1.status_code == 303 and r1.headers["location"].startswith("/lamna-in/bekrafta/")
    bekrafta_url = r1.headers["location"]
    token = bekrafta_url.rsplit("/", 1)[1]

    s = BeautifulSoup(client.get(bekrafta_url).text, "html.parser")
    assert s.select_one("section.kort.fas-ram.fas-in") is not None
    avbryt = s.select_one(f'button[formaction="/lamna-in/avbryt/{token}"][formnovalidate]')
    assert avbryt is not None and "Avbryt" in avbryt.get_text()

    r_avb = client.post(f"/lamna-in/avbryt/{token}", follow_redirects=False)
    assert r_avb.status_code == 303 and r_avb.headers["location"] == "/lamna-in"
    c = _db(db)
    assert c.execute("SELECT COUNT(*) FROM inlamning WHERE status = 'UTKAST'").fetchone()[0] == 0
    c.close()
    assert client.post(f"/lamna-in/avbryt/{token}", follow_redirects=False).status_code == 404


def test_krankning_minlength_och_gron_bekraftelse_med_atergang(env, mejl):
    """Steg 1 har minlength=10, separat fel för för kort text, säkert Avbryt-formulär och grön bekräftelseruta med återgång till /lamna-in (beslut av användaren 2026-11-23)."""
    client, db = env
    porten(client, ANMALAN["epost"])

    s = BeautifulSoup(client.get("/lamna-in?val=elev").text, "html.parser")
    ta = s.select_one("textarea#anmal-vad")
    assert ta is not None and ta.get("minlength") == "10"

    r_kort = client.post("/anmal", data={"vad": "testar", "allvar": "ALLVARLIG", "lost": "Ja, det har upphört"})
    assert r_kort.status_code == 400
    assert "minst 10 tecken" in BeautifulSoup(r_kort.text, "html.parser").select_one("#fel-vad").get_text()

    r_tom = client.post("/anmal", data={"vad": "   ", "allvar": "ALLVARLIG", "lost": "Ja, det har upphört"})
    assert r_tom.status_code == 400
    assert "Berätta vad som har hänt" in BeautifulSoup(r_tom.text, "html.parser").select_one("#fel-vad").get_text()

    r1 = client.post(
        "/anmal",
        data={
            "vad": "På lunchrasten knuffade två elever en elev i 7A mot ett skåp och hotade hen.",
            "allvar": "ALLVARLIG",
            "lost": "Ja, det har upphört",
        },
        follow_redirects=False,
    )
    assert r1.status_code == 303 and r1.headers["location"].startswith("/anmal/bekrafta/")
    bekrafta_url = r1.headers["location"]
    token = bekrafta_url.rsplit("/", 1)[1]

    s2 = BeautifulSoup(client.get(bekrafta_url).text, "html.parser")
    assert s2.select_one(f'form#anmal-avbryt-form[action="/anmal/avbryt/{token}"]') is not None
    assert s2.select_one(f'button.anmal-avbryt[form="anmal-avbryt-form"][formaction="/anmal/avbryt/{token}"]') is not None

    r2 = client.post(
        bekrafta_url,
        data={
            "vad": "På lunchrasten knuffade två elever en elev i 7A mot ett skåp och hotade hen.",
            "allvar": "ALLVARLIG",
            "lost": "Ja, det har upphört",
        },
    )
    assert r2.status_code == 200
    s_klar = BeautifulSoup(r2.text, "html.parser")
    ruta = s_klar.select_one("#anmal-bekraftelse.notis.klar")
    assert ruta is not None
    assert ruta.get("data-vidare-till") == "/lamna-in"
    assert "Anmälan är inskickad" in ruta.get_text()
    assert s_klar.find(id="anmal-nr") is not None
    assert s_klar.select_one("[data-vidare-raknare]") is not None
    assert s_klar.select_one("[data-vidare-stopp]") is not None


def test_oro_for_barn_eller_elev_genom_porten_och_kvitto_utan_mejl(env, monkeypatch):
    """P1-IMP-01 + P1-IMP-09: /lamna-in?val=oro skapar elevärende utan kränkningssteg; ingen auto-omdirigering när mejl fallerar."""
    from diarium import eht
    eht._ANMAL_SENASTE.clear()
    monkeypatch.setattr(eht, "_mejla", lambda *a, **k: "Ingen e-postserver")
    client, db = env
    porten(client, ANMALAN["epost"])

    s = BeautifulSoup(client.get("/lamna-in?val=oro").text, "html.parser")
    assert _utan_ai(s)
    assert s.select_one("#anmal-oro-info") is not None
    assert s.select_one("select#anmal-oro-typ") is not None
    assert s.select_one("ol.stegvis-rad") is None
    assert s.select_one("#anmal-plan") is None

    r1 = client.post(
        "/anmal",
        data={
            "sort_forval": "ORO",
            "oro_typ": "PSYKISK",
            "allvar": "ANNAT",
            "lost": "Ja, det har upphört",
            "vad": "Eleven har verkat mycket nedstämd och dragit sig undan hela veckan.",
        },
        follow_redirects=False,
    )
    assert r1.status_code == 303 and r1.headers["location"].startswith("/anmal/bekrafta/")
    bekrafta_url = r1.headers["location"]
    s2 = BeautifulSoup(client.get(bekrafta_url).text, "html.parser")
    assert s2.select_one("button.anmal-avbryt[data-bekrafta]") is not None

    r2 = client.post(
        bekrafta_url,
        data={
            "sort_forval": "ORO",
            "oro_typ": "PSYKISK",
            "allvar": "ANNAT",
            "lost": "Ja, det har upphört",
            "vad": "Eleven har verkat mycket nedstämd och dragit sig undan hela veckan.",
        },
    )
    assert r2.status_code == 200
    s_klar = BeautifulSoup(r2.text, "html.parser")
    ruta = s_klar.select_one("#anmal-bekraftelse")
    assert ruta is not None and "Anmälan om oro är inskickad" in ruta.get_text()
    assert not ruta.has_attr("data-vidare-till"), "ingen automatisk omdirigering när mejl inte kunde skickas"
    assert s_klar.select_one(".vidare-info") is None
    assert "psykisk ohälsa" in str(
        _db(db).execute("SELECT rubrik FROM arende ORDER BY id DESC LIMIT 1").fetchone()["rubrik"]
    ).lower()
