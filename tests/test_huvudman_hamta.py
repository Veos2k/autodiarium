"""Hämta huvudmannens uppgifter (användaren 2026-10-23). Skolverkets API och webben ersätts med påhittade svar."""
# Ändrat medvetet (2026-11-18, användaren: "it should say huvudman everywhere"): testerna läser "huvudman" i stället för "huvudmannen".
import os
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, logga_in  # noqa: E402,F401

HM = {"Huvudman": {"PeOrgNr": "2120000142", "Namn": "PROVSTADS KOMMUN", "Utdelningsadress": {"Postnr": "10535", "Ort": "Provstad"},
                   "Huvudman_Epost": "registrator@prov.se", "Huvudman_Telefon": "08-50833000", "Webbadress": "prov.se",
                   "Kommuner": [{"Namn": "Provstad"}],
                   "Skolor": [{"SkolaNamn": "Björkskolan", "Skolenheter": [{"Skolenhetskod": "11112222"}]},
                              {"SkolaNamn": "Askskolan", "Skolenheter": [{"Skolenhetskod": "33334444"}]}]}}
ENHET = {"SkolenhetInfo": {"Namn": "Björkskolan", "Epost": "bjork@prov.se", "Telefon": "+46850803800",
                           "Webbadress": "https://bjork.prov.se", "Besoksadress": {"Adress": "Skolvägen 1", "Postnr": "16367", "Ort": "Spånga"},
                           "Huvudman": {"PeOrgNr": "2120000142"}}}


def _falska(monkeypatch, sida="Expedition. Telefontid måndag–fredag 8.00–16.00. Telefon 08-508 03 800."):
    from diarium import agent, huvudman_hamta as H
    hamtat = []

    async def json_(url, params=None, headers=None):
        hamtat.append(url)
        if url.endswith("/huvudman/2120000142"):
            return HM
        if url.endswith("/skolenhet/11112222"):
            return ENHET
        return None

    async def sidtext(url):
        hamtat.append(url)
        return sida

    async def ask_llm(prompt, system, schema, tank=False):
        return {"oppettider": "Telefontid måndag–fredag 8.00–16.00", "telefon": "08-508 03 800", "kalla": "bjork.prov.se"}
    monkeypatch.setattr(H, "_json", json_)
    monkeypatch.setattr(H, "_sidtext", sidtext)
    monkeypatch.setattr(agent, "ask_llm", ask_llm)
    return hamtat


def test_hamta_huvudmannen_och_skolan(env, monkeypatch):
    client, db = env
    hamtat = _falska(monkeypatch)
    logga_in(client, "ADMIN")
    s = BeautifulSoup(client.get("/installningar").text, "html.parser")
    assert s.select_one('form.hamta-huvudman[hx-get="/api/installningar/huvudman/hamta"] input[name=orgnr]')
    r = client.get("/api/installningar/huvudman/hamta", params={"orgnr": "212000-0142"})
    f = BeautifulSoup(r.text, "html.parser")
    # Skolan väljs först: ingen tabell med rutor än (2026-10-24: att välja skola sedan bockade i allt igen).
    assert not f.select("[data-hamta-falt]")
    assert [o.get_text() for o in f.select("#hamta-skolenhet option")] == [
        "Askskolan", "Björkskolan", "Ingen skola: bara huvudmans uppgifter"]
    assert f.select_one("form.hamta-skola input[name=hela][value='1']")
    r = client.get("/api/installningar/huvudman/hamta", params={"orgnr": "212000-0142", "hela": "1", "skolenhet": ""})
    f = BeautifulSoup(r.text, "html.parser")
    val = {c["data-hamta-falt"]: c["value"] for c in f.select("[data-hamta-falt]")}
    assert val["huvudman_namn"] == "Provstads kommun" and val["huvudman_orgnr"] == "212000-0142"
    assert val["huvudman_postadress"] == "105 35 Provstad" and val["huvudman_epost"] == "registrator@prov.se"
    assert not f.select("#hamta-skolenhet"), "valet av skola visas inte bredvid tabellen"
    r = client.get("/api/installningar/huvudman/hamta", params={"orgnr": "212000-0142", "skolenhet": "11112222"})
    f = BeautifulSoup(r.text, "html.parser")
    val = {c["data-hamta-falt"]: c["value"] for c in f.select("[data-hamta-falt]")}
    assert val["huvudman_besoksadress"] == "Skolvägen 1, 163 67 Spånga" and val["huvudman_telefon"] == "08-50803800"
    assert val["huvudman_oppettider"] == "Telefontid måndag–fredag 8.00–16.00"
    assert "https://bjork.prov.se" in hamtat
    # Inget är sparat: förslagen fylls i av människan.
    import sqlite3
    assert sqlite3.connect(db).execute("SELECT varde FROM installning WHERE nyckel = 'huvudman_besoksadress'").fetchone() != \
        ("Skolvägen 1, 163 67 Spånga",)


def test_ai_stodet_far_inte_hitta_pa_tider(env, monkeypatch):
    client, db = env
    _falska(monkeypatch, sida="Välkommen till Björkskolan. Här finns inga tider.")
    logga_in(client, "ADMIN")
    r = client.get("/api/installningar/huvudman/hamta", params={"orgnr": "11112222"})
    assert "huvudman_oppettider" not in r.text, "siffrorna står inte på sidan"
    assert "Öppettiderna hittades inte" in r.text


def test_fel_nummer_och_fel_roll(env, monkeypatch):
    client, db = env
    _falska(monkeypatch)
    logga_in(client, "ADMIN")
    r = client.get("/api/installningar/huvudman/hamta", params={"orgnr": "abc"})
    assert "tio siffror" in BeautifulSoup(r.text, "html.parser").select_one("p.fel").get_text()
    r = client.get("/api/installningar/huvudman/hamta", params={"orgnr": "5560000000"})
    assert "ingen skolhuvudman" in r.text
    for roll in ("REVISOR", "BESLUTSFATTARE", "EHT"):
        logga_in(client, roll)
        assert client.get("/api/installningar/huvudman/hamta", params={"orgnr": "2120000142"}).status_code == 403


def test_bara_publika_adresser():
    from diarium.huvudman_hamta import _publik
    assert not _publik("http://127.0.0.1:8099/") and not _publik("http://localhost/") and not _publik("file:///etc/passwd")
    assert not _publik("http://192.168.1.1/")


def test_brave_nyckel_bara_systemadmin_och_aldrig_i_klartext(env, monkeypatch):
    client, db = env
    from diarium import huvudman_hamta as H
    import sqlite3
    provat = []

    async def prova(n):
        provat.append(n)
        return "Brave godtog inte nyckeln. Kontrollera att hela nyckeln är kopierad." if n.startswith("FEL") else None
    monkeypatch.setattr(H, "prova_brave", prova)
    for roll in ("ADMIN", "REVISOR", "BESLUTSFATTARE", "EHT"):
        logga_in(client, roll)
        assert client.post("/api/installningar/brave", data={"brave_api_key": "BSA_abcdefghijk"}, headers=cid(client)).status_code == 403
        assert 'id="brave"' not in client.get("/installningar").text if roll == "ADMIN" else True
    logga_in(client, "SYSADMIN")
    r = client.post("/api/installningar/brave", data={"brave_api_key": "FEL_abcdefghijk"}, headers=cid(client))
    assert r.status_code == 400 and "godtog inte" in r.text and r.headers.get("X-Fel-Falt") == "brave_api_key"
    r = client.post("/api/installningar/brave", data={"brave_api_key": "BSA_abcdefghijkWXYZ"}, headers=cid(client))
    assert r.status_code == 204
    c = sqlite3.connect(db)
    assert c.execute("SELECT varde FROM installning WHERE nyckel = 'brave_api_key'").fetchone() == ("BSA_abcdefghijkWXYZ",)
    logg = " ".join(str(x) for x in c.execute("SELECT fore, efter FROM audit_logg WHERE rad_id = 'brave_api_key'").fetchall())
    assert "BSA_" not in logg and "satt" in logg, "nyckeln skrivs aldrig i loggen"
    sida = client.get("/installningar").text
    s = BeautifulSoup(sida, "html.parser").select_one("#brave")
    assert "WXYZ" in s.get_text() and "BSA_abcdefghijkWXYZ" not in sida, "bara de sista tecknen visas"
    with sqlite3.connect(db) as c2:
        assert H.brave_nyckel(c2) == "BSA_abcdefghijkWXYZ"
    r = client.post("/api/installningar/brave", data={"ta_bort": "1"}, headers=cid(client))
    assert r.status_code == 204
    assert not sqlite3.connect(db).execute("SELECT 1 FROM installning WHERE nyckel = 'brave_api_key'").fetchone()


def test_fyll_i_fyller_bara_de_ibockade_och_sparar_en_gang():
    """Motorn i app.js: alla fält fylls först, och formuläret sparar en gång (2026-10-24: en sparning per fält kunde
    skicka gamla värden för fälten som inte var ifyllda än, och komma fram sist)."""
    src = open(os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "static", "app.js"), encoding="utf-8").read()
    i = src.find("e.target.closest('[data-hamta-fyll]')")
    js = src[i:src.find("\n});", i)]
    assert "[data-hamta-falt]:checked" in js
    assert js.count("dispatchEvent") == 1 and "sista.dispatchEvent(new Event('change'" in js
