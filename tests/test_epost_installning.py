"""Gate (senior): e-postservern ställs in på webben, under Inställningar → E-post (användaren 2026-10-14).

Registratorn och systemadminen får ställa in den. Lösenordet visas aldrig igen och hamnar aldrig i loggen.
En miljövariabel på servern vinner över inställningen.
"""
# Ändrat medvetet (2026-11-18, användaren: "it should say huvudman everywhere"): testerna läser "huvudman" i stället för "huvudmannen".
import os
import sqlite3
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env, logga_in  # noqa: E402,F401

HEMLIGT = "abcd-efgh-ijkl-mnop"


@pytest.fixture(autouse=True)
def _ingen_smtp_i_miljon(monkeypatch):
    for n in ("HOST", "PORT", "USER", "PASS", "FROM"):
        monkeypatch.delenv(f"DIARIUM_SMTP_{n}", raising=False)
    monkeypatch.delenv("DIARIUM_PUBLIK_URL", raising=False)


def _spara(client, **falt):
    return client.post("/api/installningar/epost", data=falt, headers={"X-CSRF": client.cookies.get("csrf")})


def test_registratorn_staller_in_google_och_losenordet_syns_aldrig(env):
    client, db = env
    logga_in(client, "ADMIN")
    r = _spara(client, smtp_host="smtp.gmail.com", smtp_port="587", smtp_user="diarium@skola.se",
               smtp_pass=HEMLIGT, smtp_from="diarium@skola.se", publik_url="https://diarium.skola.se")
    assert r.status_code < 300, r.text
    from diarium import epost
    assert epost.installd() and epost.varde("host") == "smtp.gmail.com" and epost.varde("pass") == HEMLIGT
    assert epost.publik_url() == "https://diarium.skola.se"
    sida = client.get("/installningar").text
    assert 'id="epost"' in sida and "smtp.gmail.com" in sida and HEMLIGT not in sida
    # tomt lösenordsfält = behåll det sparade
    assert _spara(client, smtp_host="smtp.gmail.com", smtp_port="587", smtp_user="diarium@skola.se",
                  smtp_pass="", smtp_from="", publik_url="https://diarium.skola.se").status_code < 300
    assert epost.varde("pass") == HEMLIGT
    # Google visar applösenordet i grupper med mellanslag
    _spara(client, smtp_host="smtp.gmail.com", smtp_port="587", smtp_pass="abcd efgh ijkl mnop")
    assert epost.varde("pass") == "abcdefghijklmnop"
    c = sqlite3.connect(db)
    for row in c.execute("SELECT * FROM audit_logg"):
        assert HEMLIGT not in str(row), "lösenordet får aldrig stå i loggen"


def test_felaktiga_varden_nekas(env):
    client, _ = env
    logga_in(client, "ADMIN")
    assert _spara(client, smtp_host="smtp.gmail.com", smtp_port="99999").status_code == 400
    assert _spara(client, smtp_host="smtp.gmail.com", smtp_port="587",
                  publik_url="http://diarium.skola.se").status_code == 400          # bara https utåt


@pytest.mark.parametrize("roll", ["BESLUTSFATTARE", "REVISOR"])
def test_andra_roller_far_inte(env, roll):
    client, _ = env
    logga_in(client, roll)
    assert _spara(client, smtp_host="smtp.evil", smtp_port="587").status_code == 403
    assert 'id="epost"' not in client.get("/installningar").text


def test_provmejl_gar_till_den_inloggade(env, monkeypatch):
    client, db = env
    logga_in(client, "ADMIN")
    h = {"X-CSRF": client.cookies.get("csrf")}
    assert client.post("/api/installningar/epost/prov", headers=h).status_code == 409   # ingen server än
    c = sqlite3.connect(db)
    with c:
        c.execute("UPDATE anvandare SET epost = 'rita@skola.se' WHERE roll = 'ADMIN'")
    _spara(client, smtp_host="smtp.gmail.com", smtp_port="587", smtp_user="u@skola.se", smtp_pass=HEMLIGT)
    skickat = []
    monkeypatch.setattr("diarium.epost.skicka", lambda till, amne, text, **k: skickat.append((till, amne)))
    r = client.post("/api/installningar/epost/prov", headers=h)
    assert r.status_code == 200, r.text
    assert skickat == [("rita@skola.se", "Provmejl från Autodiarium")]
    assert client.post("/api/installningar/epost/prov", data={"till": "annan@hemma.se"}, headers=h).status_code == 200
    assert skickat[-1][0] == "annan@hemma.se"

    def fel(*a, **k):
        raise OSError("535 Username and Password not accepted")
    monkeypatch.setattr("diarium.epost.skicka", fel)
    r = client.post("/api/installningar/epost/prov", headers=h)
    assert r.status_code == 502 and HEMLIGT not in r.text


def test_miljovariabeln_vinner(env, monkeypatch):
    client, _ = env
    logga_in(client, "ADMIN")
    _spara(client, smtp_host="smtp.gmail.com", smtp_port="587")
    monkeypatch.setenv("DIARIUM_SMTP_HOST", "smtp.server.lokal")
    from diarium import epost
    assert epost.varde("host") == "smtp.server.lokal"
    assert "satt på servern" in client.get("/installningar").text


def test_avsandaren_sager_vad_mejlet_galler(monkeypatch):
    """Namnet i inkorgen är Diarium [vad mejlet gäller]. Användaren 2026-10-24: "Det står nu alltid Diarium [logga in]
    ... Det borde vara olika beroende på vad för typ av mail som skickas." Förut (2026-10-15) var det alltid
    [logga in], så det testet är ersatt av det här."""
    monkeypatch.setenv("DIARIUM_SMTP_HOST", "smtp.example")
    monkeypatch.setenv("DIARIUM_SMTP_FROM", "diarium@skola.se")
    skickat = []

    class Falsk:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def ehlo(self): pass
        def has_extn(self, x): return True
        def starttls(self, **k): pass
        def send_message(self, msg): skickat.append(msg)
    monkeypatch.setattr("smtplib.SMTP", Falsk)
    from diarium import epost
    epost.skicka("a@b.se", "Ämne", "Text", avsandare="Kvitto på anmälan")
    epost.skicka("a@b.se", "Ämne", "Text")
    assert skickat[0]["From"] == "\"Diarium [Kvitto på anmälan]\" <diarium@skola.se>"
    assert skickat[1]["From"] == "Diarium <diarium@skola.se>"
    assert all("logga in" not in str(m["From"]) for m in skickat)


def test_varje_slags_mejl_har_sin_avsandare():
    """Varje ställe som skickar mejl sätter sin egen avsändare (användaren 2026-10-24). Läser källkoden: ett nytt
    anrop utan avsändare får bara "Diarium", och då syns det här."""
    import pathlib
    import diarium
    src = {p.name: p.read_text(encoding="utf-8") for p in pathlib.Path(diarium.__file__).parent.glob("*.py")}
    for fil, etikett in [("konto.py", '"Ditt konto"'), ("konto.py", '"Nytt lösenord"'), ("konto.py", '"Inloggningskod"'),
                         ("konto.py", '"Bekräfta e-post"'), ("api.py", '"Provmejl"'),
                         # Ändrat medvetet (2026-11-19, E8 i docs/plan/2026-11-19_en_sida_samtal_notiser.md): notiserna
                         # och påminnelserna kommer från AI-assistenten, med dess namn som avsändare.
                         ("epostnotis.py", "avs = assistent.avsandare(conn)"), ("epostnotis.py", "avsandare=avs"),
                         ("kalendarium.py", 'avsandare="Kalendariet"'), ("utlamning.py", 'avsandare="Svar på begäran"'),
                         ("utlamning.py", 'avsandare="Rättelse av svar"'), ("eht.py", '"Ny anmälan")'),
                         ("eht.py", '"Kvitto på anmälan")'), ("eht.py", '"Anmälan till huvudman",'), ("eht.py", '"LARM": "Larm"'),
                         ("eht.py", '"Kränkning")')]:  # förut "Information till rektorn", borttaget 2026-10-24
        assert etikett in src[fil], (fil, etikett)
    assert all("logga in]" not in t for t in src.values())
