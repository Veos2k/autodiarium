"""Skolregistret från Google Workspace (användaren 2026-10-21): elever med klass och mentor, personal.

Google nås aldrig i testerna: httpx.MockTransport svarar som Directory API gör (samma fält och sidbrytning).
Tjänstekontots nyckel skapas i testet (en riktig RSA-nyckel), och JWT:t kontrolleras med den publika nyckeln.
"""
import base64
import json
import os
import sqlite3
import sys

import httpx
import pytest

from diarium import db, skolregister

sys.path.insert(0, os.path.dirname(__file__))


@pytest.fixture
def conn(tmp_path):
    c = sqlite3.connect(tmp_path / "d.db")
    c.row_factory = sqlite3.Row
    db.init_db(c)
    return c


@pytest.fixture(scope="module")
def nyckel():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    k = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    return {"type": "service_account", "client_email": "diarium@projekt.iam.gserviceaccount.com", "private_key": pem}, k.public_key()


def anv(id_, namn, ou, epost=None, **extra):
    fornamn, efternamn = namn.split(" ", 1)
    return {"id": id_, "primaryEmail": epost or f"{fornamn.lower()}@skola.se", "orgUnitPath": ou,
            "name": {"givenName": fornamn, "familyName": efternamn, "fullName": namn}, **extra}


GOOGLE = {
    "/Elever": [anv("e1", "Vera Vaskadotter", "/Elever/7A"), anv("e2", "Adam Ahlberg", "/Elever/7A"),
                anv("e3", "Hanna Holm", "/Elever/Åk 7/7B"), anv("e4", "Utan Klass", "/Elever",
                                                              organizations=[{"department": "9C"}]),
                anv("e5", "Slutat Redan", "/Elever/7A", suspended=True)],
    "/Personal": [anv("p1", "Maja Mentorsson", "/Personal", organizations=[{"title": "Lärare"}]),
                  anv("p2", "Nils Nordin", "/Personal")],
}
GRUPPER = [{"id": "g1", "email": "mentor-7a@skola.se", "name": "Mentor 7A"},
           {"id": "g2", "email": "alla@skola.se", "name": "Alla"},
           {"id": "g3", "email": "x@skola.se", "name": "Mentorsgrupp 7B"}]
MEDLEMMAR = {"g1": [{"id": "p1", "type": "USER"}, {"id": "e1", "type": "USER"}, {"id": "e2", "type": "USER"},
                    {"id": "g2", "type": "GROUP"}],
             "g3": [{"id": "p2", "type": "USER"}, {"id": "e3", "type": "USER"}]}


def transport(anrop, google=GOOGLE, token_status=200):
    def svara(req):
        anrop.append(req)
        if req.url.host == "oauth2.googleapis.com":
            if token_status != 200:
                return httpx.Response(token_status, json={"error": "unauthorized_client",
                                                          "error_description": "Client is unauthorized"})
            return httpx.Response(200, json={"access_token": "tok", "expires_in": 3600})
        assert req.headers["authorization"] == "Bearer tok"
        vag = req.url.path.split("/directory/v1/")[1]
        if vag == "users":
            ou = req.url.params["query"].split("'")[1]
            lista = google[ou]
            # Sidbrytning: en användare per sida, som Google gör med nextPageToken.
            i = int(req.url.params.get("pageToken", 0))
            svar = {"users": lista[i:i + 1]}
            if i + 1 < len(lista):
                svar["nextPageToken"] = str(i + 1)
            return httpx.Response(200, json=svar)
        if vag == "groups":
            return httpx.Response(200, json={"groups": GRUPPER})
        if vag.startswith("groups/"):
            return httpx.Response(200, json={"members": MEDLEMMAR.get(vag.split("/")[1], [])})
        return httpx.Response(404)
    return httpx.MockTransport(svara)


def g(nyckel, anrop, **kw):
    return skolregister.Google(nyckel[0], "admin@skola.se", klient=httpx.Client(transport=transport(anrop, **kw)))


def test_synk_hamtar_elever_klass_mentor_och_personal(conn, nyckel):
    anrop = []
    antal = skolregister.synka(conn, g(nyckel, anrop))
    elever = {r["namn"]: dict(r) for r in conn.execute("SELECT * FROM person WHERE typ = 'ELEV'")}
    assert set(elever) == {"Vera Vaskadotter", "Adam Ahlberg", "Hanna Holm", "Utan Klass"}, "Avstängda hoppas över"
    assert elever["Vera Vaskadotter"]["klass"] == "7A"
    assert elever["Hanna Holm"]["klass"] == "7B", "Klassen är den innersta organisationsenheten"
    assert elever["Utan Klass"]["klass"] == "9C", "Utan underenhet: fältet Avdelning"
    pers = {r["namn"]: dict(r) for r in conn.execute("SELECT * FROM person WHERE typ = 'PERSONAL'")}
    assert pers["Maja Mentorsson"]["titel"] == "Lärare"
    mentor = {(r[0], r[1]) for r in conn.execute(
        "SELECT e.namn, m.namn FROM person_mentor pm JOIN person e ON e.id = pm.elev_id JOIN person m ON m.id = pm.mentor_id")}
    assert mentor == {("Vera Vaskadotter", "Maja Mentorsson"), ("Adam Ahlberg", "Maja Mentorsson"),
                      ("Hanna Holm", "Nils Nordin")}, "Mentorsgrupperna (adress eller namn börjar med mentor)"
    assert antal["elever"] == 4 and antal["personal"] == 2 and antal["mentorspar"] == 3
    assert any(r.url.params.get("pageToken") for r in anrop), "Alla sidor hämtas"


def test_jwt_ar_signerat_och_agerar_som_administratoren(conn, nyckel):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding
    anrop = []
    skolregister.synka(conn, g(nyckel, anrop))
    jwt = dict(x.split("=", 1) for x in anrop[0].content.decode().split("&"))["assertion"]
    huvud, krav, sig = jwt.split(".")
    pad = lambda s: base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))
    nyckel[1].verify(pad(sig), f"{huvud}.{krav}".encode(), padding.PKCS1v15(), hashes.SHA256())
    k = json.loads(pad(krav))
    assert k["sub"] == "admin@skola.se" and k["iss"] == nyckel[0]["client_email"]
    assert "readonly" in k["scope"] and "admin.directory.user" in k["scope"], "Bara läsrätt"


def test_omsynk_uppdaterar_och_inaktiverar_den_som_slutat(conn, nyckel):
    skolregister.synka(conn, g(nyckel, []))
    vera = conn.execute("SELECT id FROM person WHERE namn = 'Vera Vaskadotter'").fetchone()["id"]
    andrad = {**GOOGLE, "/Elever": [anv("e1", "Vera Vaskadotter", "/Elever/8A")] + GOOGLE["/Elever"][2:4]}
    antal = skolregister.synka(conn, g(nyckel, [], google=andrad))
    rad = conn.execute("SELECT * FROM person WHERE id = ?", (vera,)).fetchone()
    assert rad["klass"] == "8A", "Samma rad (samma id) får den nya klassen"
    adam = conn.execute("SELECT aktiv FROM person WHERE namn = 'Adam Ahlberg'").fetchone()
    assert adam["aktiv"] == 0, "Den som inte finns i Google längre blir inaktiv men finns kvar"
    assert antal["inaktiva"] == 1


def test_fel_fran_google_andrar_ingenting(conn, nyckel):
    skolregister.synka(conn, g(nyckel, []))
    fore = conn.execute("SELECT COUNT(*) FROM person WHERE aktiv = 1").fetchone()[0]
    with pytest.raises(skolregister.RegisterFel, match="domänomfattande delegering"):
        skolregister.synka(conn, g(nyckel, [], token_status=401))
    assert conn.execute("SELECT COUNT(*) FROM person WHERE aktiv = 1").fetchone()[0] == fore


def test_loggen_har_antal_men_inga_namn(conn, nyckel):
    skolregister.synka(conn, g(nyckel, []))
    rad = conn.execute("SELECT * FROM audit_logg WHERE atgard = 'SYNK' ORDER BY id DESC").fetchone()
    assert json.loads(rad["efter"])["elever"] == 4
    alla = " ".join(str(v) for r in conn.execute("SELECT * FROM audit_logg") for v in tuple(r))
    assert "Vera" not in alla and "Mentorsson" not in alla


def test_utan_installningar_ett_begripligt_fel(conn):
    with pytest.raises(ValueError, match="Skolregister"):
        skolregister.synka(conn)


def test_nyckeln_kontrolleras(nyckel):
    assert skolregister.las_nyckel(json.dumps(nyckel[0]))["client_email"]
    for fel in ("inte json", json.dumps({"type": "authorized_user"}), json.dumps({"type": "service_account"})):
        with pytest.raises(ValueError):
            skolregister.las_nyckel(fel)


def test_demoskolan(conn):
    skolregister.demo_seed(conn)
    skolregister.demo_seed(conn)
    assert conn.execute("SELECT COUNT(*) FROM person WHERE typ = 'ELEV'").fetchone()[0] == 64, "Bara en gång"  # Ändrat medvetet (användaren 2026-11-01): förskolan till åk 9
    m = conn.execute("SELECT m.namn FROM person e JOIN person_mentor pm ON pm.elev_id = e.id JOIN person m ON m.id = pm.mentor_id "
                     "WHERE e.namn = 'Vera Vaskadotter'").fetchone()
    assert m["namn"] == "Maja Mentorsson"


def test_aldre_deltagare_kopplas_bara_vid_ett_entydigt_namn(tmp_path):
    from diarium import skolregister
    from diarium.db import connect, init_db
    c = connect(str(tmp_path / "d.db"))
    init_db(c)
    c.execute("INSERT INTO arende (arende_nr, rubrik, typ, status, oppnad_at) VALUES ('2026-0001', 'x', 'KRANKNING', 'OPPEN', '2026-10-21')")
    for namn in ("Vera Vaskadotter", "Okänd Person", "Maja Mentorsson"):
        c.execute("INSERT INTO arende_deltagare (arende_id, roll, namn) VALUES (1, ?, ?)",
                  ("PERSONAL" if namn.startswith("Maja") else "ELEV", namn))
    c.commit()
    skolregister.demo_seed(c)
    kopplade = dict(c.execute("SELECT namn, person_id IS NOT NULL FROM arende_deltagare").fetchall())
    assert kopplade == {"Vera Vaskadotter": 1, "Okänd Person": 0, "Maja Mentorsson": 1}
    c.execute("INSERT INTO person (typ, kalla, extern_id, namn) VALUES ('ELEV', 'GOOGLE', 'x', 'Okänd Person')")
    c.execute("INSERT INTO person (typ, kalla, extern_id, namn) VALUES ('ELEV', 'GOOGLE', 'y', 'Okänd Person')")
    assert skolregister.koppla_deltagare(c) == 0, "Två med samma namn: ingen koppling"


def test_google_klient_stangs_aven_vid_fel(conn, nyckel, monkeypatch):
    """L2: Google.close och synka stänger klienten som synka själv skapade, även när hämtningen misslyckas."""
    k = httpx.Client(transport=transport([]))
    g = skolregister.Google(nyckel[0], "admin@skola.se", klient=k)
    g.close()
    assert k.is_closed
    k2 = httpx.Client(transport=transport([]))
    g2 = skolregister.Google(nyckel[0], "admin@skola.se", klient=k2)
    skolregister.synka(conn, g2)
    assert not k2.is_closed, "en klient som anroparen skickade in stängs inte av synka"
    k2.close()

    skapade = []
    fel = {}
    OriginalGoogle = skolregister.Google

    def fabrik(n, a):
        kl = httpx.Client(transport=transport([], **fel))
        gg = OriginalGoogle(n, a, klient=kl)
        skapade.append(kl)
        return gg

    ursprunglig = skolregister.installning

    def installning(c, namn):
        if namn == "google_nyckel":
            return json.dumps(nyckel[0])
        if namn == "google_admin":
            return "admin@skola.se"
        return ursprunglig(c, namn)

    monkeypatch.setattr(skolregister, "Google", fabrik)
    monkeypatch.setattr(skolregister, "installning", installning)
    skolregister.synka(conn)
    assert len(skapade) == 1 and skapade[0].is_closed
    skapade.clear()
    fel["token_status"] = 401
    with pytest.raises(skolregister.RegisterFel):
        skolregister.synka(conn)
    assert len(skapade) == 1 and skapade[0].is_closed
