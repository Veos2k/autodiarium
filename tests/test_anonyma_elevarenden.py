"""Anonyma elevärenden för huvudmannen och revisorn (användaren 2026-10-25):

- "Huvudmannen som användare i diariesystemet ska ha möjlighet att se alla elevärenden helt anonymiserade."
- "Både revisor och huvudmannen ska kunna se ärenden som finns inlagda men som inte är anonymiserade än, men då enbart med
  ärendenummer och rubrik och relevanta datum, inte något innehåll. De ska finnas i en egen lista och det ska inte gå att
  lista ut vem som finns i ärende genom att till exempel söka efter en elev och se att handlingen/ärendet dyker upp,
  eller bläddra fram det under en klass."
- "När elevärendet är klart och anonymiserat kan huvudmannen klicka in och se hela ärendet."

Allt via HTTP (AGENTS.md T1), med fel roll (T3), avgränsat till sin del av sidan (T4). AI-stödet är falskt: testerna
når aldrig modellen."""
import os
import sys

import pytest
from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import DELTAGARE_VAG, cid, env, logga_in, rader  # noqa: E402,F401

AVSLUT = "Vera Vaskadotter i 7A fick stöd av kuratorn Kalle Kurator. Mamman ringde från 070-123 45 67. Klart."
ANTECKNING = "Samtal med Vera Vaskadotter om rasterna. Hon berättade att Kalle Kurator hjälpte henne."


def html(client, vag):
    r = client.get(vag)
    assert r.status_code == 200, (vag, r.status_code)
    return BeautifulSoup(r.text, "html.parser")


@pytest.fixture
def ai(monkeypatch):
    """AI-stödet hittar kuratorns namn (som inte är deltagare): koden byter ut det."""
    from diarium import agent
    anrop = []

    async def ask_llm(prompt, system, schema, tank=False):
        anrop.append(prompt)
        if "strangar" in schema["properties"]:
            return {"strangar": ["Kalle Kurator", "Elev A"]}  # Elev A är redan en pseudonym och står kvar
        return {}
    monkeypatch.setattr(agent, "ask_llm", ask_llm)
    return anrop


def _avslutat_elevarende(client, db):
    """Elevhälsan registrerar, skriver en anteckning och avslutar. Returnerar (ärendets id, anteckningens id)."""
    logga_in(client, "EHT")
    r = client.post("/api/arenden", data={"typ": "ELEVHALSA", "rubrik": "Elevärende, åk 7A"}, headers=cid(client))
    aid = r.json()["id"]
    assert client.post(DELTAGARE_VAG.format(aid=aid), data={"roll": "ELEV", "namn": "Vera Vaskadotter", "enhet": "7A"},
                       headers=cid(client)).status_code == 200
    r = client.post(f"/api/eht/arenden/{aid}/anteckning", data={"rubrik": "Samtal om rasterna", "text": ANTECKNING,
                                                                "typ": "MOTE", "med_vem": "Eleven"}, headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    hid = rader(db, "SELECT id FROM handling WHERE arende_id = ? ORDER BY id DESC LIMIT 1", (aid,))
    r = client.post(f"/api/arenden/{aid}/avsluta", data={"anteckning": AVSLUT}, headers=cid(client))
    assert r.status_code == 200, r.text[:200]
    return aid, hid


def _godkann_over_http(client, roll="EHT"):
    """Den ansvarige i elevhälsan läser den anonyma kopian och godkänner den, som på sidan (pass 03, punkt 34).
    Ändrat 2026-12-16: ärendet skapades av elevhälsan och är tilldelat dem; enligt planen godkänner den ansvarige
    (rektorn bara när ingen aktiv ansvarig finns). Rektorns 403 prövas i tests/test_anonym_kopia_behorighet.py."""
    def godkann(aid):
        logga_in(client, roll)
        s = html(client, f"/eht/arenden/{aid}/anonym-kopia")
        form = s.select_one("form#anonym-godkann")
        r = client.post(form["hx-post"], data={"summa": form.select_one("input[name=summa]")["value"]},
                        headers=cid(client))
        assert r.status_code == 200 and r.json()["godkand"], r.text[:200]
    return godkann


def test_kopian_syns_forst_nar_en_person_har_godkant_den(env, ai):
    """Säkerhetsgranskningen pass 03, punkt 34: AI-stödets lista kan vara tom eller fel. Huvudmannen och revisorn ser
    kopian först när rektorn eller elevhälsan har läst den. Fler ord kan tas bort, och då ska kopian läsas igen."""
    client, db = env
    aid, _ = _avslutat_elevarende(client, db)
    assert rader(db, "SELECT anonymiserad_at FROM arende WHERE id = ?", (aid,))
    for roll in ("REVISOR", "HUVUDMAN"):
        logga_in(client, roll)
        s = html(client, "/elevarenden")
        assert not s.select_one(f'#anonyma-lista a[href="/elevarenden/{aid}"]'), roll
        assert "kopian granskas" in s.select_one("#ovriga-lista").get_text(" "), roll
        assert client.get(f"/elevarenden/{aid}").status_code == 404, roll
        assert client.get(f"/eht/arenden/{aid}/anonym-kopia").status_code == 403, roll
        assert client.post(f"/api/eht/arenden/{aid}/anonym-kopia", data={"summa": "x"},
                           headers=cid(client)).status_code == 403, roll
    # Den i elevhälsan som ansvarade för ärendet ser uppgiften på Idag, och rektorn läget på ärendets sida.
    logga_in(client, "EHT")  # elevhälsans startsida är /eht
    assert html(client, "/eht").select_one(f'#anonym-granska-lista a[href="/eht/arenden/{aid}/anonym-kopia"]')
    logga_in(client, "BESLUTSFATTARE")
    lage = html(client, f"/eht/arenden/{aid}").select_one("#anonym-kopia-lage")
    assert "väntar på att någon läser och godkänner den" in lage.get_text(" ")
    # Den ansvarige i elevhälsan läser och godkänner kopian; rektorn får den bara när ingen aktiv ansvarig finns
    # (planen 2026-12-11, punkt 34; fynd 2, 2026-12-16). Rektorns 403 står i tests/test_anonym_kopia_behorighet.py.
    logga_in(client, "EHT")
    s = html(client, f"/eht/arenden/{aid}/anonym-kopia")
    assert "kuratorn" in s.select_one("main").get_text(" ")
    summa = s.select_one("form#anonym-godkann input[name=summa]")["value"]
    # Ta bort ett ord till: kopian ändras och är inte godkänd.
    r = client.post(f"/api/eht/arenden/{aid}/anonym-kopia", data={"summa": summa, "dolj": "kuratorn"}, headers=cid(client))
    assert r.status_code == 200 and r.json()["godkand"] is False, r.text[:200]
    s = html(client, f"/eht/arenden/{aid}/anonym-kopia")
    assert "kuratorn" not in s.select_one("main").get_text(" ") and "[borttaget]" in s.select_one("main").get_text(" ")
    # Den gamla summan gäller inte: personen har inte sett kopian som den ser ut nu.
    r = client.post(f"/api/eht/arenden/{aid}/anonym-kopia", data={"summa": summa}, headers=cid(client))
    assert r.status_code == 409
    assert client.post(f"/api/eht/arenden/{aid}/anonym-kopia", data={"summa": summa, "dolj": " "},
                       headers=cid(client)).status_code == 400
    _godkann_over_http(client)(aid)
    assert "godkändes" in html(client, f"/eht/arenden/{aid}").select_one("#anonym-kopia-lage").get_text(" ")
    logga_in(client, "EHT")
    assert not html(client, "/eht").select_one("#anonym-granska-lista")
    logga_in(client, "REVISOR")
    sida = html(client, f"/elevarenden/{aid}").select_one("main").get_text(" ")
    assert "kuratorn" not in sida and "Vera" not in sida and "fick stöd av" in sida


def test_utan_ai_svar_bara_i_listan_med_nummer_och_rubrik(env):
    client, db = env
    aid, _ = _avslutat_elevarende(client, db)
    assert rader(db, "SELECT anonymiserad_at FROM arende WHERE id = ?", (aid,)) is None, "utan AI-svar väntar den"
    logga_in(client, "REVISOR")
    s = html(client, "/elevarenden")
    rad = s.select_one("#ovriga-lista tbody tr")
    nr = rader(db, "SELECT arende_nr FROM arende WHERE id = ?", (aid,))
    # Ändrat medvetet (genomgång 2026-12-05, G29): "[klass]" i en rubrik visas som "klass dold".
    assert nr in rad.get_text() and "klass dold" in rad.get_text() and "7A" not in rad.get_text()
    assert not rad.select("a"), "inget att klicka på innan ärendet är anonymiserat"
    assert not s.select_one("#anonyma-lista")
    assert client.get(f"/elevarenden/{aid}").status_code == 404


def test_avslutat_anonymiseras_och_huvudmannen_och_revisorn_laser_det(env, ai):
    client, db = env
    aid, _ = _avslutat_elevarende(client, db)
    assert rader(db, "SELECT anonymiserad_at FROM arende WHERE id = ?", (aid,))
    assert "Vera" not in ai[0] and "Elev A" in ai[0], "AI-stödet får bara texten som koden redan har tvättat"
    # Ändrat medvetet (säkerhetsgranskningen pass 03, punkt 34): kopian syns först när en person har godkänt den.
    _godkann_over_http(client)(aid)
    for roll in ("REVISOR", "HUVUDMAN"):
        logga_in(client, roll)
        s = html(client, "/elevarenden")
        assert s.select_one(f'#anonyma-lista a[href="/elevarenden/{aid}"]'), roll
        sida = html(client, f"/elevarenden/{aid}").select_one("main").get_text(" ")
        for hemligt in ("Vera", "Vaskadotter", "Kalle", "Kurator", "070", "7A"):
            assert hemligt not in sida, (roll, hemligt)
        assert "Elev A" in sida and "fick stöd av kuratorn" in sida
        assert "1 elev" in sida
    # Öppnas ärendet igen gäller kopian inte längre.
    # Ändrat medvetet (säkerhetsgranskningen pass 03, 2026-12-10): rektorn öppnar ett elevärende igen, inte registratorn
    # (E4/E5: registratorn arbetar inte i elevärenden). Registratorns 403 prövas i test_sakerhet_pass03.py.
    logga_in(client, "BESLUTSFATTARE")
    assert client.post(f"/api/arenden/{aid}/oppna", headers=cid(client)).status_code == 200
    logga_in(client, "REVISOR")
    assert client.get(f"/elevarenden/{aid}").status_code == 404


def test_revisorn_hittar_inte_elevarendet_i_sok_eller_bladdra(env):
    client, db = env
    aid, hid = _avslutat_elevarende(client, db)
    logga_in(client, "ADMIN")  # kontroll: registratorn hittar anteckningen
    assert f"/handlingar/{hid}" in client.get("/sok?q=Vaskadotter").text
    logga_in(client, "REVISOR")
    for vag in ("/sok?q=Vaskadotter", "/sok?q=Vaskadotter&visa=arenden", "/sok?visa=arenden", "/bladdra?q=Vaskadotter",
                "/sok.csv?q=Vaskadotter"):
        r = client.get(vag)
        assert r.status_code == 200, vag
        assert f"/handlingar/{hid}" not in r.text and "Samtal om rasterna" not in r.text, vag
        assert f"/arenden/{aid}\"" not in r.text, vag
    assert client.get(f"/handlingar/{hid}").status_code == 404
    r = client.get(f"/arenden/{aid}", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/elevarenden"
    assert client.get(f"/api/arenden/{aid}").status_code == 404
    fil = rader(db, "SELECT id FROM fil WHERE handling_id = ? LIMIT 1", (hid,))
    if fil:
        assert client.get(f"/filer/{fil}").status_code == 404


def test_fel_roll_ser_inte_listan(env):
    client, db = env
    for roll in ("ADMIN", "BESLUTSFATTARE", "EHT"):
        logga_in(client, roll)
        assert client.get("/elevarenden", follow_redirects=False).status_code in (303, 403), roll
    logga_in(client, "REVISOR")
    nav = html(client, "/elevarenden").select_one("nav.nav")
    assert nav.select_one('a[href="/elevarenden"][aria-current=page]')


def test_vilka_ar_inblandade_visar_pseudonymer_inte_id(env):
    """Demon 2026-10-25: den anonymiserade kopian visade "Vilka är inblandade? 1, 2" (deltagarnas id)."""
    from test_eht_formular import INFORMERA, nytt_krankningsarende, skicka, uppgift
    from diarium import eht_anonym
    from diarium.db import connect
    client, db = env
    logga_in(client, "EHT")
    aid = nytt_krankningsarende(client)
    did = rader(db, "SELECT id FROM arende_deltagare WHERE arende_id = ?", (aid,))
    assert skicka(client, aid, uppgift(db, aid, "INFORMERA_REKTOR"), {**INFORMERA, "inblandade": str(did)}).status_code == 200
    c = connect(db)
    a = c.execute("SELECT * FROM arende WHERE id = ?", (aid,)).fetchone()
    inbl = [v for _, etikett, v in eht_anonym._texter(c, a) if etikett == "Vilka är inblandade?"]
    c.close()
    assert inbl == ["Elev A"], inbl
