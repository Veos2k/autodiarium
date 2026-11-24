"""HTTP-tester för samlat nav /lamna-in/mina, personalingångens förskola/fritids-texter,
avduplicerad steg 2, mobil-CSS och Kort på lätt svenska (P1-EXT-02, P1-SLIM-06, P1-IMP-01,
P1-IMP-04, P1-EXT-04, P1-SLIM-03, P1-IMP-07, P1-EXT-06). Allt via HTTP (AGENTS.md T1, T3, T4)."""
import os
import sqlite3
import sys

import pytest
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(__file__))
from anmal_hjalp import falsk_post, porten  # noqa: E402
from test_eht_anmal import ANMALAN  # noqa: E402
from test_elevarende_p0 import env, logga_in  # noqa: E402,F401
from test_en_sida import _utan_ai  # noqa: E402

LISA = "lisa.larare@skolan.se"
ANNAN = "olle.annan@skolan.se"


@pytest.fixture
def mejl(monkeypatch):
    from diarium import eht, samtal
    eht._ANMAL_SENASTE.clear()
    eht._KOMPL_SENASTE.clear()
    samtal._SENASTE.clear()
    return falsk_post(monkeypatch)


def _db(db):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    return c


def test_lamna_in_hubb_filer_filsamtal_och_eht_fragor(env, mejl):
    """P1-EXT-02 + P1-SLIM-06: /lamna-in/mina visar inlämnade filer, öppna filsamtal och EHT-frågor utan elevnamn,
    och kan besvaras direkt bakom porten (hash-only säkerhet, isolering per adress, avslut stänger även mejllänken)."""
    client, db = env
    porten(client, LISA)

    # 1. Lämna in en fil genom riktiga HTTP-flödet
    r1 = client.post(
        "/lamna-in",
        data={"vad": "Protokoll från avdelningsmöte på Ekorren", "riktning": "UPPRATTAD"},
        files=[("filer", ("ekorren_protokoll.txt", b"Anteckningar fran mote.", "text/plain"))],
        follow_redirects=False,
    )
    assert r1.status_code == 303
    r2 = client.post(r1.headers["location"])
    assert r2.status_code == 200

    c = _db(db)
    iid = c.execute("SELECT id FROM inlamning WHERE lower(epost) = ? ORDER BY id DESC LIMIT 1", (LISA,)).fetchone()["id"]
    c.close()

    # Öppna ett filsamtal via samtal.fragor_om_fil (som AI-bedömningen gör vid osäker fil)
    from diarium import samtal
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    try:
        samtal.fragor_om_fil(conn, iid, "Är detta ett beslut eller ett utkast?", False)
        sid = conn.execute("SELECT samtal_id FROM inlamning WHERE id = ?", (iid,)).fetchone()["samtal_id"]
        assert sid is not None
    finally:
        conn.close()
    fil_mejl_lank = [m[2] for m in mejl if "/samtal/" in m[2]][-1]
    import re
    fil_kod = re.search(r"/samtal/([\w-]+)", fil_mejl_lank).group(1)

    # 2. Skicka en kränkningsanmälan med ett elevnamn (Alma Asp) och låt EHT be om komplettering
    from datetime import timedelta
    from diarium.service import stockholm_now
    uppf_dag = (stockholm_now() + timedelta(days=14)).strftime("%Y-%m-%d")
    anm_payload = {
        "vad": "Alma Asp blev knuffad upprepade gånger på gården vid Ekorren.",
        "allvar": "UPPREPAD",
        "lost": "Nej, det behöver följas upp",
        "uppfoljning": uppf_dag,
    }
    r_anm1 = client.post("/anmal", data=anm_payload, follow_redirects=False)
    assert r_anm1.status_code == 303, r_anm1.text[:300]
    r_anm2 = client.post(r_anm1.headers["location"], data=anm_payload)
    assert r_anm2.status_code == 200
    arende_nr = BeautifulSoup(r_anm2.text, "html.parser").find(id="anmal-nr").get_text(strip=True)

    c = _db(db)
    aid = c.execute("SELECT id FROM arende WHERE arende_nr = ?", (arende_nr,)).fetchone()["id"]
    uppf_kid = c.execute("SELECT id FROM anmal_komplettering WHERE arende_id = ? AND sort = 'UPPFOLJNING'", (aid,)).fetchone()["id"]
    c.close()

    # EHT ber också om en skriftlig komplettering via HTTP
    eht_client = TestClient(client.app)
    logga_in(eht_client, "EHT")
    r_kompl_req = eht_client.post(
        f"/api/eht/arenden/{aid}/komplettering",
        data={"fragor": "Vilken tid på dagen hände det?"},
        headers={"X-CSRF": eht_client.cookies.get("csrf", "")},
    )
    assert r_kompl_req.status_code == 204
    c = _db(db)
    kompl_kid = c.execute(
        "SELECT id FROM anmal_komplettering WHERE arende_id = ? AND sort = 'KOMPLETTERING' ORDER BY id DESC LIMIT 1",
        (aid,),
    ).fetchone()["id"]
    c.close()

    # 3. /lamna-in startkortet #li-val-mina börjar fortfarande med "Dina begäranden", har live-räknare och noll "AI"
    s_start = BeautifulSoup(client.get("/lamna-in").text, "html.parser")
    assert _utan_ai(s_start)
    mina_kort = s_start.select_one('a#li-val-mina[href="/lamna-in?val=mina"]')
    assert mina_kort is not None
    kort_text = mina_kort.get_text(" ", strip=True)
    assert kort_text.startswith("Dina begäranden")
    assert "frågor väntar" in kort_text or "fråga väntar" in kort_text
    assert "inlämnad fil" in kort_text

    # 4. /lamna-in/mina visar öppna frågor (filsamtal + EHT-frågor), inlämnade filer med status (utan "AI") och inga elevnamn!
    r_mina = client.get("/lamna-in/mina")
    assert r_mina.status_code == 200
    s_mina = BeautifulSoup(r_mina.text, "html.parser")
    assert _utan_ai(s_mina)
    assert "Alma" not in s_mina.select_one("main").get_text()
    assert "Asp" not in s_mina.select_one("main").get_text()
    assert s_mina.select_one(f'#mina-fil-{iid}') is not None
    assert "Mottagen – väntar på registrator" in s_mina.select_one(f'#mina-fil-{iid}').get_text()
    assert s_mina.select_one(f'a[href="/lamna-in/mina/samtal/{sid}"]') is not None
    assert s_mina.select_one(f'a[href="/lamna-in/mina/komplettera/{kompl_kid}"]') is not None
    assert s_mina.select_one(f'a[href="/lamna-in/mina/komplettera/{uppf_kid}"]') is not None
    assert s_mina.select_one("#tjanst-mina") is not None

    # 5. Negativt (T3): utan porten -> 403; annan e-post -> 404
    utan = TestClient(client.app)
    assert utan.get(f"/lamna-in/mina/samtal/{sid}").status_code == 403
    assert utan.post(f"/lamna-in/mina/samtal/{sid}", data={"val": "klar"}).status_code == 403
    assert utan.get(f"/lamna-in/mina/komplettera/{kompl_kid}").status_code == 403
    assert utan.post(f"/lamna-in/mina/komplettera/{kompl_kid}", data={"val": "klar"}).status_code == 403

    annan = TestClient(client.app)
    porten(annan, ANNAN)
    assert annan.get(f"/lamna-in/mina/samtal/{sid}").status_code == 404
    assert annan.post(f"/lamna-in/mina/samtal/{sid}", data={"val": "klar"}).status_code == 404
    assert annan.get(f"/lamna-in/mina/komplettera/{kompl_kid}").status_code == 404
    assert annan.post(f"/lamna-in/mina/komplettera/{uppf_kid}", data={"fungerar": "Ja, det har slutat"}).status_code == 404

    # 6. Svara på filsamtal via sessionsrutt -> stänger samtalet OCH ogiltigförklarar mejllänken!
    r_s_get = client.get(f"/lamna-in/mina/samtal/{sid}")
    assert r_s_get.status_code == 200
    assert f'action="/lamna-in/mina/samtal/{sid}"' in r_s_get.text
    r_s_post = client.post(f"/lamna-in/mina/samtal/{sid}", data={"meddelande": "Det var ett beslutat protokoll.", "val": "klar"})
    assert r_s_post.status_code == 200
    assert client.get(f"/samtal/{fil_kod}").status_code == 404
    assert client.get(f"/lamna-in/mina/samtal/{sid}").status_code == 404

    # 7. Svara på EHT-uppföljning och komplettering via sessionsrutt -> sparas och stänger även mejllänken
    from diarium import eht_mallar
    r_k_get = client.get(f"/lamna-in/mina/komplettera/{uppf_kid}")
    assert r_k_get.status_code == 200
    assert f'action="/lamna-in/mina/komplettera/{uppf_kid}"' in r_k_get.text
    r_k_post = client.post(f"/lamna-in/mina/komplettera/{uppf_kid}", data={"fungerar": eht_mallar.FUNGERAR[0], "ovrigt": "Lugnt nu."})
    assert r_k_post.status_code == 200
    assert client.get(f"/lamna-in/mina/komplettera/{uppf_kid}").status_code == 404

    r_c_get = client.get(f"/lamna-in/mina/komplettera/{kompl_kid}")
    assert r_c_get.status_code == 200
    assert f'action="/lamna-in/mina/komplettera/{kompl_kid}"' in r_c_get.text
    r_c_post = client.post(f"/lamna-in/mina/komplettera/{kompl_kid}", data={"meddelande": "Det hände vid tiotiden.", "val": "klar"})
    assert r_c_post.status_code == 200
    assert client.get(f"/lamna-in/mina/komplettera/{kompl_kid}").status_code == 404


def test_frontline_forskola_copy_dedupe_och_chips(env, mejl):
    """P1-IMP-01 (länk till oro under 3 radios), P1-SLIM-03 (ingen _allvar_hjalp på steg 2),
    P1-IMP-04/P1-EXT-04 (förskola/fritids-copy, chips på olycka, lugn småbarnsnotis), P1-IMP-07 (mobil-CSS)."""
    client, _ = env
    porten(client, ANMALAN["epost"])

    # /lamna-in?val=elev
    s_elev = BeautifulSoup(client.get("/lamna-in?val=elev").text, "html.parser")
    assert _utan_ai(s_elev)
    radios = s_elev.select("fieldset#anmal-allvar input[type=radio][name=allvar]")
    assert [r["value"] for r in radios] == ["ALLVARLIG", "UPPREPAD", "PERSONAL"]
    assert s_elev.select_one('fieldset#anmal-allvar a[href="/lamna-in?val=oro"]') is not None
    assert s_elev.select_one("fieldset#anmal-allvar details#allvar-hjalp") is None
    forskola_not = s_elev.select_one("#anmal-forskola-not")
    assert forskola_not is not None and "förskola" in forskola_not.get_text().lower()
    assert "Ekorren" in s_elev.select_one("textarea#anmal-vad")["placeholder"]

    # /lamna-in?val=olycka har snabbvalschips för plats
    s_olycka = BeautifulSoup(client.get("/lamna-in?val=olycka").text, "html.parser")
    assert _utan_ai(s_olycka)
    chips = [b.get_text(strip=True) for b in s_olycka.select("#olycka-chips button.chip")]
    assert "Förskolegård / avdelning" in chips and "Fritidshem" in chips and "Rast / skolgård" in chips

    # Mobil-CSS för #chatt + förskola-exempel i snabbkollen
    rot = os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "static")
    css = open(os.path.join(rot, "app.css"), encoding="utf-8").read()
    assert "main .chatt:not([open])" in css and "body:has(> .chatt) main.container" in css
    js = open(os.path.join(rot, "app.js"), encoding="utf-8").read()
    assert "förskola/fritids" in js and "data-fyll-text" in js

    # _allvar_hjalp.html finns kvar för komplettera.html
    kompl_tpl = open(os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "templates", "komplettera.html"),
                     encoding="utf-8").read()
    assert '_allvar_hjalp.html' in kompl_tpl


def test_externa_hjalpsidor_har_kort_pa_latt_svenska(env):
    """P1-EXT-06: alla fem publika /hjalp/externa-guider har en 'Kort på lätt svenska'-sammanfattning."""
    client, _ = env
    anonym = TestClient(client.app)
    for namn in ("begara_handlingar", "vardnadshavare", "klagomal_och_synpunkter", "personuppgifter", "myndigheter"):
        r = anonym.get(f"/hjalp/externa/{namn}")
        assert r.status_code == 200, namn
        s = BeautifulSoup(r.text, "html.parser")
        bq = s.select_one("main blockquote")
        assert bq is not None and "Kort på lätt svenska" in bq.get_text(), namn
