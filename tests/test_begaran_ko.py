"""Gate (senior): en gemensam kö för begäran. Tilldela, kommentera, behörighet att besluta, fyra ögon och "Sedan sist".
Rör inte denna fil – gör koden rätt i stället.
"""
from test_ui_flows import env, logga_in, rader  # noqa: F401
from fastapi.testclient import TestClient
from bs4 import BeautifulSoup


def _post(client, url, data=None):
    return client.post(url, data=data or {}, headers={"X-CSRF": client.cookies.get("csrf"), "HX-Request": "true"},
                       follow_redirects=False)


def _klient(client, roll):
    c = TestClient(client.app)
    logga_in(c, roll)
    return c


def _karins_begaran(db):
    return rader(db, "SELECT b.id FROM begaran b JOIN handling h ON h.id = b.kalla_handling_id "
                     "WHERE h.avsandare LIKE '%karin.s@%' ORDER BY b.id LIMIT 1")


def _id(db, roll):
    return rader(db, f"SELECT id FROM anvandare WHERE roll = '{roll}' ORDER BY id LIMIT 1")


def _utredning_fil(db):
    return rader(db, "SELECT id FROM fil WHERE ursprungsnamn = 'dokument_1.pdf'")


def _beslut(client, bid, typ, maskning_ids, kod):
    data = [("typ", typ), ("andra_system", "1"), ("lagrum_varje_ruta", "1"), ("resten_lamnas_ut", "1"),
            ("motivering", "Elevens namn är maskat."), ("step_up", kod)] + [("maskning_ids", str(m)) for m in maskning_ids]
    from urllib.parse import urlencode
    return client.post(f"/api/begaran/{bid}/beslut", content=urlencode(data), follow_redirects=False,
                       headers={"X-CSRF": client.cookies.get("csrf"), "HX-Request": "true",
                                "Content-Type": "application/x-www-form-urlencoded"})


def test_demo_har_inga_overlamnade_och_koen_visar_oppna(env):
    client, db = env
    assert rader(db, "SELECT COUNT(*) FROM begaran WHERE status = 'FORSLAG_KLART'") == 0
    bid = _karins_begaran(db)
    for roll in ("BESLUTSFATTARE", "ADMIN"):
        soup = BeautifulSoup(_klient(client, roll).get("/beslut").text, "html.parser")
        assert soup.select_one(f"#b{bid}"), f"{roll} ska se Karins begäran i kön"


def test_kommentera_och_tilldela(env):
    client, db = env
    rita, bo = _klient(client, "ADMIN"), _klient(client, "BESLUTSFATTARE")
    bid, bo_id = _karins_begaran(db), _id(db, "BESLUTSFATTARE")
    r = _post(rita, f"/api/begaran/{bid}/kommentar", {"text": "Kan du titta på maskningen?", "tilldela": str(bo_id)})
    assert r.status_code == 200, r.text
    assert r.headers.get("HX-Refresh") == "true"
    assert rader(db, f"SELECT tilldelad_id FROM begaran WHERE id = {bid}") == bo_id
    assert rader(db, f"SELECT text FROM begaran_kommentar WHERE begaran_id = {bid} ORDER BY id DESC LIMIT 1") \
        == "Kan du titta på maskningen?"
    assert rader(db, f"SELECT COUNT(*) FROM notis WHERE anvandare_id = {bo_id} AND lest = 0") >= 1
    assert rader(db, f"SELECT COUNT(*) FROM audit_logg WHERE tabell = 'begaran_kommentar'") >= 1
    # Fel som ska nekas.
    assert _post(rita, f"/api/begaran/{bid}/kommentar", {"text": "  "}).status_code == 400
    assert _post(rita, f"/api/begaran/{bid}/kommentar", {"text": "x" * 2001}).status_code == 400
    assert _post(rita, f"/api/begaran/{bid}/kommentar", {"text": "Hej", "tilldela": str(_id(db, "REVISOR"))}).status_code == 400
    assert _post(rita, f"/api/begaran/{bid}/kommentar", {"text": "Hej", "tilldela": "99999"}).status_code == 400
    assert _post(rita, "/api/begaran/99999/kommentar", {"text": "Hej"}).status_code == 404
    assert _post(_klient(client, "REVISOR"), f"/api/begaran/{bid}/kommentar", {"text": "Hej"}).status_code == 403
    # Bo tar den själv, utan text.
    assert _post(bo, f"/api/begaran/{bid}/kommentar", {"tilldela": str(bo_id)}).status_code == 200
    # Sidorna visar kommentaren och vem som har begäran.
    sida = BeautifulSoup(rita.get(f"/begaran/{bid}").text, "html.parser")
    k = sida.select_one("#kommentarer")
    assert k and "Kan du titta på maskningen?" in k.get_text() and "Rita" in k.get_text()
    assert "Bo" in sida.select_one("#tilldelad").get_text()
    beslut = BeautifulSoup(bo.get("/beslut").text, "html.parser")
    kort = beslut.select(".begaran")
    assert kort and kort[0].select_one(f"#b{bid}"), "det som är tilldelat mig står först"
    assert "Kan du titta på maskningen?" in kort[0].get_text()


def test_sedan_sist_och_lasta_notiser(env):
    client, db = env
    rita, bo = _klient(client, "ADMIN"), _klient(client, "BESLUTSFATTARE")
    bid, bo_id = _karins_begaran(db), _id(db, "BESLUTSFATTARE")
    _post(rita, f"/api/begaran/{bid}/kommentar", {"text": "Brådskande, tidsmålet är i morgon.", "tilldela": str(bo_id)})
    idag = BeautifulSoup(bo.get("/").text, "html.parser")
    ss = idag.select_one("#sedan-sist")
    assert ss, "Idag ska ha en ruta Sedan sist"
    assert ss.find("a", href=f"/begaran/{bid}") and "Rita" in ss.get_text()
    assert _post(bo, "/api/notiser/lasta").status_code == 200
    assert rader(db, f"SELECT COUNT(*) FROM notis WHERE anvandare_id = {bo_id} AND lest = 0") == 0
    # Rita ser inte Bos notiser.
    assert "Brådskande" not in (BeautifulSoup(rita.get("/").text, "html.parser").select_one("#sedan-sist") or "").__str__()


def test_behorighet_att_besluta_for_registrator(env):
    client, db = env
    rita, bo = _klient(client, "ADMIN"), _klient(client, "BESLUTSFATTARE")
    bid, rita_id, fil = _karins_begaran(db), _id(db, "ADMIN"), _utredning_fil(db)
    mask = {"fil_id": str(fil), "text": "Elsa", "lagrum": "OSL 23:2 st.2"}
    assert _post(rita, "/api/maskning", mask).status_code == 403
    assert _beslut(rita, bid, "DELVIS_AVSLAG", [], "admin-token").status_code == 403
    # Bara registratorn ger behörighet, och bara med ett delegationsbeslut.
    url = f"/api/anvandare/{rita_id}/behorighet"
    assert _post(bo, url, {"far_besluta": "1", "delegation_ref": "Styrelsen 2026-12-01 § 4"}).status_code == 403
    assert _post(rita, url, {"far_besluta": "1"}).status_code == 400
    assert _post(rita, f"/api/anvandare/{_id(db, 'REVISOR')}/behorighet",
                 {"far_besluta": "1", "delegation_ref": "x"}).status_code == 400
    r = _post(rita, url, {"far_besluta": "1", "delegation_ref": "Styrelsen 2026-12-01 § 4"})
    assert r.status_code == 200, r.text
    assert rader(db, f"SELECT far_besluta FROM anvandare WHERE id = {rita_id}") == 1
    assert rader(db, f"SELECT delegation_ref FROM anvandare WHERE id = {rita_id}") == "Styrelsen 2026-12-01 § 4"
    assert _post(rita, "/api/maskning", mask).status_code == 200
    ids = [r[0] for r in __import__("sqlite3").connect(db).execute(
        f"SELECT id FROM maskning WHERE fil_id = {fil} AND status = 'FORSLAG'")]
    r = _beslut(rita, bid, "DELVIS_AVSLAG", ids, "admin-token")
    assert r.status_code == 200, r.text
    assert rader(db, f"SELECT status FROM begaran WHERE id = {bid}") == "BESLUTAD"
    # Inställningssidan visar behörigheten.
    inst = BeautifulSoup(rita.get("/installningar").text, "html.parser")
    assert inst.find(attrs={"hx-post": url})


def test_fyra_ogon(env):
    client, db = env
    rita, bo = _klient(client, "ADMIN"), _klient(client, "BESLUTSFATTARE")
    bid, fil = _karins_begaran(db), _utredning_fil(db)
    assert _post(bo, "/api/installningar/fyra-ogon", {"pa": "1"}).status_code == 403
    assert _post(rita, "/api/installningar/fyra-ogon", {"pa": "1"}).status_code == 200
    assert rader(db, "SELECT varde FROM installning WHERE nyckel = 'fyra_ogon'") == "1"
    assert _post(bo, "/api/maskning", {"fil_id": str(fil), "text": "Elsa", "lagrum": "OSL 23:2 st.2"}).status_code == 200
    bo_id = _id(db, "BESLUTSFATTARE")
    assert rader(db, f"SELECT skapad_av FROM maskning WHERE fil_id = {fil} ORDER BY id DESC LIMIT 1") == str(bo_id)
    egna = rader(db, f"SELECT MAX(id) FROM maskning WHERE fil_id = {fil}")
    r = _beslut(bo, bid, "DELVIS_AVSLAG", [egna], "beslutsfattare-token")
    assert r.status_code == 403 and "fyra ögon" in r.json()["detail"].lower()
    ai = rader(db, f"SELECT MIN(id) FROM maskning WHERE fil_id = {fil} AND kalla = 'AI' AND status = 'FORSLAG'")
    r = _beslut(bo, bid, "DELVIS_AVSLAG", [ai], "beslutsfattare-token")
    assert r.status_code == 200, r.text
    inst = BeautifulSoup(rita.get("/installningar").text, "html.parser")
    assert inst.find(attrs={"hx-post": "/api/installningar/fyra-ogon"})
