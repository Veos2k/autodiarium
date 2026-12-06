"""Granskningen 2026-10-21, N2: begärans fas räknas på ett ställe (service.begaran_fas).

Enhetstabellen nedan låser reglerna. HTTP-testerna går hela vägen genom sidorna (AGENTS.md T1) och
kontrollerar det användaren ser (T4): Idag ("Allt som pågår"), guidens sidtext (/api/sidhjalp) och
stegraden på begärans sida. T3: revisorn får 403.
"""
import sqlite3

import pytest
from bs4 import BeautifulSoup

from diarium.guide import FASER
from diarium.service import begaran_fas
from test_ui_flows import env, logga_in  # noqa: F401


@pytest.fixture
def enhet():
    """Liten egen databas: en registrator utan delegation, en beslutsfattare med och en utan."""
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE anvandare (id INTEGER PRIMARY KEY, roll TEXT, far_besluta INTEGER)")
    c.executemany("INSERT INTO anvandare (id, roll, far_besluta) VALUES (?, ?, ?)",
                  [(1, "ADMIN", 0), (2, "BESLUTSFATTARE", 1), (3, "BESLUTSFATTARE", 0)])
    return c, {"id": 1, "roll": "ADMIN"}, {"id": 2, "roll": "BESLUTSFATTARE"}, {"id": 3, "roll": "BESLUTSFATTARE"}


def _b(status, antal=0, intygad=None, ingar=None):
    return {"status": status, "antal": antal, "sokning_intygad_at": intygad, "ingar_av": ingar}


FALL = [
    # (vad, b, vem, fas)  — reglerna i den ordning seniorn bestämt (uppdraget 2026-10-23)
    ("1 expedierad", _b("EXPEDIERAD"), "admin", "klar"),
    ("1 makulerad", _b("MAKULERAD"), "admin", "makulerad"),
    ("1 beslutad", _b("BESLUTAD", 2), "admin", "skicka"),
    ("1 annan status än NY", _b("OKAND", 2), "admin", "samla"),
    # Ändrat medvetet (2026-11-12, öppen punkt i docs/plan/2026-11-12_rektorn_bara_nar_det_behovs.md): förut "prova".
    # Utan andra kontroll är nästa steg att skicka svaret.
    ("2 inga handlingar sparade, svar sparat", _b("NY", 0, ingar=1), "admin", "skicka"),
    ("2 svar sparat vinner över intygad lista", _b("NY", 2, intygad="2026-10-01T09:00:00", ingar=1), "admin", "skicka"),  # Ändrat medvetet 2026-11-12: förut "prova"
    ("3 ny utan handlingar", _b("NY", 0), "admin", "samla"),
    ("3 ny utan handlingar, beslutsfattare", _b("NY", 0), "bo", "samla"),
    ("4 listan intygad, registrator", _b("NY", 2, intygad="2026-10-01T09:00:00"), "admin", "prova"),
    ("4 listan intygad, beslutsfattare", _b("NY", 2, intygad="2026-10-01T09:00:00"), "bo", "prova"),
    ("5 ej intygad, registrator utan delegation", _b("NY", 2), "admin", "samla"),
    ("5 ej intygad, beslutsfattare med delegation", _b("NY", 2), "bo", "prova"),
    ("5 ej intygad, beslutsfattare utan delegation", _b("NY", 2), "utan", "samla"),
    ("5 ej intygad, ingen inloggad", _b("NY", 2), None, "samla"),
]


@pytest.mark.parametrize("vad,b,vem,fas", FALL, ids=[f[0] for f in FALL])
def test_reglerna(enhet, vad, b, vem, fas):
    """Regel 1-5: status först, sedan svaret inga handlingar, antal, sökintyget och till sist delegationen."""
    conn, admin, bo, utan = enhet
    user = {"admin": admin, "bo": bo, "utan": utan}.get(vem)
    assert begaran_fas(conn, user, b) == fas, vad


def test_fungerar_pa_en_databasrad(enhet):
    """Funktionen får en sqlite3.Row direkt ur en SELECT: fälten läses utan att krascha."""
    conn, admin, _, _ = enhet
    conn.execute("CREATE TABLE begaran (id INTEGER PRIMARY KEY, status TEXT, antal INTEGER, "
                 "sokning_intygad_at TEXT, ingar_av INTEGER)")
    conn.execute("INSERT INTO begaran VALUES (1, 'NY', 3, NULL, NULL)")
    conn.execute("INSERT INTO begaran VALUES (2, 'NY', 0, NULL, 7)")
    rader = conn.execute("SELECT status, antal, sokning_intygad_at, ingar_av FROM begaran ORDER BY id").fetchall()
    assert begaran_fas(conn, admin, rader[0]) == "samla"
    assert begaran_fas(conn, admin, rader[1]) == "skicka"  # Ändrat medvetet 2026-11-12: förut "prova" (svaret skickas utan andra kontroll)
    # Ett fält som saknas (bara status) kraschar inte: antal räknas som 0.
    assert begaran_fas(conn, admin, {"status": "NY"}) == "samla"


# ---------- HTTP: det användaren ser på Idag, i sidhjälpen och i stegraden ----------

def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf")}


def _forsta(db, sql):
    c = sqlite3.connect(db)
    try:
        return c.execute(sql).fetchone()[0]
    finally:
        c.close()


def _oppen_med_handlingar(db):
    """En begäran som är NY, har handlingar och inte är intygad (seedens journalistbegäran)."""
    return _forsta(db, "SELECT MIN(b.id) FROM begaran b WHERE b.status = 'NY' AND b.ingar_av IS NULL "
                       "AND b.sokning_intygad_at IS NULL AND EXISTS "
                       "(SELECT 1 FROM begaran_handling bh WHERE bh.begaran_id = b.id)")


def _oppen_utan_handlingar(db):
    """En begäran som är NY och saknar handlingar (seedens GDPR-begäran)."""
    return _forsta(db, "SELECT MIN(b.id) FROM begaran b WHERE b.status = 'NY' AND b.ingar_av IS NULL "
                       "AND NOT EXISTS (SELECT 1 FROM begaran_handling bh WHERE bh.begaran_id = b.id)")


def _idag(client, bid):
    """Fasen som Idag visar för begäran: raden i Allt som pågår (det användaren ser)."""
    soup = BeautifulSoup(client.get("/", follow_redirects=False).text, "html.parser")
    a = soup.select_one(f'#pagaende a[href="/begaran/{bid}"]')
    assert a is not None, f"begäran {bid} står inte i Allt som pågår"
    text = a.find_parent("li").select_one("span.fas").get_text(strip=True)
    namn = {v: k for k, v in FASER.items()}
    assert text in namn, f"okänd fas på Idag: {text}"
    return namn[text]


def _sidhjalp(client, bid):
    r = client.get("/api/sidhjalp", params={"sida": f"/begaran/{bid}"})
    assert r.status_code == 200, r.text
    return r.json()["sida"]


def _steg_pa(client, url):
    """Namnet på steget som är markerat i stegraden på sidan."""
    soup = BeautifulSoup(client.get(url, follow_redirects=False).text, "html.parser")
    li = soup.select_one("ol.fasflode-sida li[aria-current='step']")
    return li.select_one(".fasflode-namn").get_text(strip=True) if li else None


def _steg(client, bid):
    """Namnet på steget som är markerat i stegraden på begärans sida."""
    return _steg_pa(client, f"/begaran/{bid}")


def test_samma_begaran_ger_samma_fas_overallt(env):
    """N2: en källa. Registratorn samlar tills listan är klar; beslutsfattaren kan pröva direkt (2026-10-08).
    Efter Listan är klar säger alla tre ställena prova, också för registratorn."""
    client, db = env
    bid = _oppen_med_handlingar(db)

    logga_in(client, "ADMIN")
    assert _idag(client, bid) == "samla"
    assert _sidhjalp(client, bid)["fas"] == "samla"
    assert _steg(client, bid) == "Samla handlingar"

    logga_in(client, "BESLUTSFATTARE")  # Bo har delegation i seeden
    assert _idag(client, bid) == "prova"
    s = _sidhjalp(client, bid)
    assert s["fas"] == "prova" and "Handlingarna är samlade" in s["text"]
    assert _steg(client, bid) == "Pröva och besluta"

    # Listan är klar: registratorn intygar var hen har sökt.
    logga_in(client, "ADMIN")
    r = client.post(f"/api/begaran/{bid}/till-provning",
                    data={"sokt_i": "E-post", "sokning_intyg": "1"}, headers=_h(client))
    assert r.status_code == 200, r.text
    assert _idag(client, bid) == "prova"
    assert _sidhjalp(client, bid)["fas"] == "prova"
    assert _steg(client, bid) == "Pröva och besluta"
    # Ärendets sida räknar på samma begäran (samma funktion, ett annat anrop).
    aid = _forsta(db, f"SELECT arende_id FROM begaran WHERE id = {bid}")
    assert _steg_pa(client, f"/arenden/{aid}") == "Pröva och besluta"
    # Och sidan säger det med en mening som går att läsa: ingen är vald att pröva än.
    nu = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser").select_one("section#nu")
    text = nu.get_text(" ", strip=True)
    assert "Du behöver inte göra något nu" in text and "av ." not in text


def test_makulerad_begaran_ber_inte_att_samla(env):
    """Det här är ingen begäran: guiden ska inte be någon ta fram handlingar till en begäran som inte finns."""
    client, db = env
    bid = _oppen_utan_handlingar(db)
    logga_in(client, "ADMIN")
    assert "Ta fram handlingarna" in _sidhjalp(client, bid)["text"]

    r = client.post(f"/api/begaran/{bid}/ingen-begaran",
                    data={"skal": "Det är ett privat meddelande, inte en begäran."}, headers=_h(client))
    assert r.status_code == 200, r.text

    s = _sidhjalp(client, bid)
    assert s["fas"] == "makulerad"
    assert s["text"] == "Det här var ingen begäran. Inget mer att göra."
    for fel_text in ("Ta fram handlingarna", "Gå igenom listan", "Handlingarna är samlade"):
        assert fel_text not in s["text"], fel_text
    # Begäran står inte längre bland det som pågår.
    soup = BeautifulSoup(client.get("/", follow_redirects=False).text, "html.parser")
    assert soup.select_one(f'#pagaende a[href="/begaran/{bid}"]') is None
    # Stegraden följer fasen (steg 5) i stället för att falla tillbaka på statuskoden.
    assert _steg(client, bid) is None


def test_ingar_av_gor_begaran_till_skicka(env):
    """Svaret "inga handlingar" är sparat: då finns inget att samla eller pröva, det väntar på att skickas (2026-10-20, M1 2026-11-12).

    Ändrat medvetet (2026-11-12, öppen punkt i docs/plan/2026-11-12_rektorn_bara_nar_det_behovs.md): förut stod begäran
    i fasen Pröva och besluta. Utan andra kontroll finns inget att pröva; nästa steg är att skicka svaret."""
    client, db = env
    bid = _oppen_utan_handlingar(db)
    logga_in(client, "ADMIN")
    assert _sidhjalp(client, bid)["fas"] == "samla"
    assert _idag(client, bid) == "samla"

    r = client.post(f"/api/begaran/{bid}/inga-handlingar",
                    data={"svar": "Vi har sökt i diariet och i e-posten och hittar inga uppgifter om dig.",
                          "sokta": "Diariet och e-posten"}, headers=_h(client))
    assert r.status_code == 200, r.text

    s = _sidhjalp(client, bid)
    assert s["fas"] == "skicka"
    # Ändrat medvetet (beslut av användaren 2026-11-12, regel M1 i docs/plan/2026-11-12_rektorn_bara_nar_det_behovs.md): förut "Någon med rätt att besluta kontrollerar det och skickar svaret."
    # Ändrat medvetet (G36, docs/plan/2026-12-05_genomgang_fel.md): samma ord som knappen, som utan e-post inte skickar.
    assert s["text"] == "Svaret att inga handlingar finns är sparat. Läs det en gång till och klicka Spara svaret och avsluta."
    assert _idag(client, bid) == "skicka"
    assert _steg(client, bid) == "Skicka"
    nu = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser").select_one("section#nu")
    assert nu["data-steg"] == "skicka" and nu.select_one("details#inga-handlingar button[data-skicka-svar]")
    assert "Beslutet är fattat" not in nu.get_text(), "det finns inget beslut"


def test_revisorn_far_inte_se_begaran(env):
    """T3: den som bara granskar får varken begärans sida eller guidens text för den."""
    client, db = env
    bid = _oppen_med_handlingar(db)
    logga_in(client, "REVISOR")
    assert client.get(f"/begaran/{bid}", follow_redirects=False).status_code == 403
