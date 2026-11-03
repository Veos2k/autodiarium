"""Rektorn får en kort notis om kränkning, automatiskt (användaren 2026-10-24): "Det ska helst inte finnas någon annan
information i själva notismailet än att en kränkning skett och länken till ärendet. Steget att skicka manuellt till
rektor tas bort. ... Notis via e-post till rektor ska skickas enbart vid kränkningsärende antingen via /anmal eller om
det skapas av någon som är inloggad." Allt via HTTP (AGENTS.md T1)."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import cid, env, id_for_roll, logga_in, rader, skapa_elevarende  # noqa: E402,F401
from test_eht_anmal import ANMALAN, FORMULAR, KLOTTER, _skicka, falsk_ai, nollstall  # noqa: E402,F401


@pytest.fixture
def mejl(env, monkeypatch):
    """Mejlen som skickas: (till, ämne, text, avsändare). Rektorn och elevhälsan har e-postadresser."""
    import sqlite3
    c = sqlite3.connect(env[1])
    with c:
        c.execute("UPDATE anvandare SET epost = lower(roll) || id || '@skola.se' WHERE roll IN ('BESLUTSFATTARE', 'EHT') "
                  "AND (epost IS NULL OR epost = '')")
    c.close()
    skickat = []
    monkeypatch.setattr("diarium.epost.installd", lambda: True)
    monkeypatch.setattr("diarium.epost.skicka", lambda till, amne, text, avsandare=None: skickat.append((till, amne, text, avsandare)))
    return skickat


def _rektorns(db, mejl):
    adr = rader(db, "SELECT epost FROM anvandare WHERE id = ?", (id_for_roll(db, "BESLUTSFATTARE"),))
    assert adr
    return [m for m in mejl if m[0] == adr]


def test_inloggad_skapar_krankning_rektorn_far_bara_notisen_och_lanken(env, mejl):
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client, "KRANKNING")
    rek = _rektorns(db, mejl)
    assert len(rek) == 1
    _, amne, text, avsandare = rek[0]
    assert amne == "En kränkning har anmälts" and avsandare == "Kränkning"
    # Bara att en kränkning har anmälts och länken: inget nummer, ingen rubrik, inga namn, ingen klass.
    rader_ = [r for r in text.splitlines() if r.strip()]
    assert rader_ == ["En kränkning har anmälts.", rader_[1]] and rader_[1].endswith(f"/eht/arenden/{aid}")
    nr = rader(db, "SELECT arende_nr FROM arende WHERE id = ?", (aid,))
    assert nr not in text and "4B" not in text and nr not in amne
    bo = id_for_roll(db, "BESLUTSFATTARE")
    assert rader(db, "SELECT COUNT(*) FROM notis WHERE anvandare_id = ? AND skal = 'eht_krankning' AND lank = ?",
                 (bo, f"/eht/arenden/{aid}")) == 1, "och en notis i diariet"
    # Rektorn måste logga in för att se ärendet.
    client.cookies.clear()
    r = client.get(f"/eht/arenden/{aid}", follow_redirects=False)
    assert r.status_code in (302, 303, 307) and "inlogg" in r.headers["location"]
    # Efter inloggningen kommer rektorn till ärendet, inte till startsidan.
    r = logga_in(client, "BESLUTSFATTARE")
    assert client.get(f"/eht/arenden/{aid}").status_code == 200


def test_efter_inloggningen_tillbaka_till_lanken(env):
    """Länken i mejlet: utloggad -> inloggningen -> ärendet. Bara en sökväg på samma webbplats."""
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client, "KRANKNING")
    client.cookies.clear()
    r = client.get(f"/eht/arenden/{aid}", follow_redirects=False)
    assert r.headers["location"] == "/inlogg" and client.cookies.get("efter_inlogg") == f"/eht/arenden/{aid}"
    from test_elevarende_p0 import KOD
    namn, kod = KOD["BESLUTSFATTARE"]
    r = client.post("/inlogg", data={"namn": namn, "token": kod}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/eht/arenden/{aid}"
    assert not client.cookies.get("efter_inlogg"), "kakan används en gång"
    # En adress till en annan webbplats eller med // följs aldrig.
    for ond in ("//evil.example/x", "/inlogg", "/x?y=1", "https://evil.example"):
        client.cookies.clear()
        client.cookies.set("efter_inlogg", ond)
        r = client.post("/inlogg", data={"namn": namn, "token": kod}, follow_redirects=False)
        assert r.headers["location"] == "/", ond


def test_bara_kranknings_arenden(env, mejl):
    client, db = env
    logga_in(client, "EHT")
    skapa_elevarende(client, "ELEVHALSA")
    skapa_elevarende(client, "FRANVARO")  # förut SKADEGORELSE (2026-10-24 kväll) och OLYCKA. Ändrat medvetet (användaren 2026-11-03): klagomål och olycka är diariets ärenden, inte elevhälsans.
    assert _rektorns(db, mejl) == []


def test_rektorn_som_skapar_far_inget_mejl_om_sig_sjalv(env, mejl):
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    skapa_elevarende(client, "KRANKNING")
    assert _rektorns(db, mejl) == []


def test_anmal_som_sorteras_som_krankning(env, monkeypatch, mejl):
    """En anmälan om kränkning: rektorn får notisen en gång, också när två elever har var sitt ärende, och inte igen
    när någon sorterar om. Rektorn får inget mejl Ny anmälan (det får elevhälsan)."""
    client, db = env
    # Upprepad: lagen kräver att rektorn får veta (6 kap. 10 §, användaren 2026-10-25). Annars ingen notis
    # (test_eht_lagkrav.py).
    falsk_ai(monkeypatch, formular={**FORMULAR, "allvar": "Upprepad kränkning"},
             personer=[{"namn": "Adam A", "roll": "ELEV", "klass": "7A"}, {"namn": "Bella", "roll": "ELEV", "klass": "7A"}])
    aid = _skicka(client, db, dict(KLOTTER, vad="Adam A i klass 7A och Bella i 7A blev kallade fula ord i matsalen."))
    assert rader(db, "SELECT COUNT(*) FROM arende WHERE handelse_id = ?", (aid,)) == 2
    rek = _rektorns(db, mejl)
    assert [m[1] for m in rek] == ["En kränkning har anmälts"], rek
    eva = rader(db, "SELECT epost FROM anvandare WHERE id = ?", (id_for_roll(db, "EHT"),))
    assert any(m[0] == eva and m[1].startswith("Ny anmälan") for m in mejl), "elevhälsan får Ny anmälan"
    logga_in(client, "EHT")
    assert client.post(f"/api/eht/arenden/{aid}/sortera", headers=cid(client)).status_code == 204
    assert len(_rektorns(db, mejl)) == 1, "en gång per händelse"


def test_anmal_om_annat_an_krankning_mejlar_inte_rektorn(env, monkeypatch, mejl):
    client, db = env
    falsk_ai(monkeypatch, sort="SKADEGORELSE", formular={})
    _skicka(client, db, KLOTTER)
    assert _rektorns(db, mejl) == []


def test_steget_informera_rektorn_ar_borta(env, mejl):
    """Kränkningens första steg dokumenterar och skickar inget."""
    client, db = env
    logga_in(client, "EHT")
    aid = skapa_elevarende(client, "KRANKNING")
    forsta = rader(db, "SELECT text FROM arende_uppgift WHERE arende_id = ? ORDER BY id", (aid,))
    assert forsta.startswith("Dokumentera vad som hände") and "Informera rektorn" not in forsta
    from diarium import eht_mallar
    assert "INFORMERA_REKTOR" not in eht_mallar.VERKAN and eht_mallar.MALLAR["INFORMERA_REKTOR"]["knapp"] == "Spara"
