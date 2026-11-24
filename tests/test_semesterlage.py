"""Tester för P2-EXT-01: semesterläge och ställföreträdare."""
import json
import sqlite3
from datetime import date, timedelta

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401
from diarium import epostnotis, guide, service
from diarium.db import connect


def _csrf(client):
    return {"X-CSRF": client.cookies.get("csrf", ""), "HX-Request": "true"}


def _val(db, sql, params=()):
    c = sqlite3.connect(db)
    try:
        r = c.execute(sql, params).fetchone()
        return r[0] if r else None
    finally:
        c.close()


def _anv_id(db, roll):
    return _val(db, "SELECT id FROM anvandare WHERE roll = ? AND aktiv = 1 ORDER BY id LIMIT 1", (roll,))


def test_semesterlage_mitt_konto_banderoll_och_rensning(env):
    client, db = env
    rektor = _anv_id(db, "BESLUTSFATTARE")
    admin = _anv_id(db, "ADMIN")
    till = (date.today() + timedelta(days=7)).isoformat()

    # Bo (BESLUTSFATTARE) ställer in semesterläge på /mitt-konto med Rita (ADMIN) som ersättare.
    logga_in(client, "BESLUTSFATTARE")
    s = client.get("/mitt-konto")
    assert s.status_code == 200
    assert "Semesterläge och ställföreträdare" in s.text

    # Validering: förflutet datum avvisas med X-Fel-Falt.
    igar = (date.today() - timedelta(days=1)).isoformat()
    r_fel = client.post(
        "/api/konto/franvaro",
        data={"franvarande_till": igar, "ersattare_id": str(admin)},
        headers=_csrf(client),
    )
    assert r_fel.status_code == 400 and r_fel.headers.get("X-Fel-Falt") == "franvarande_till"

    # Validering: saknad ersättare avvisas med X-Fel-Falt.
    r_fel2 = client.post(
        "/api/konto/franvaro",
        data={"franvarande_till": till, "ersattare_id": ""},
        headers=_csrf(client),
    )
    assert r_fel2.status_code == 400 and r_fel2.headers.get("X-Fel-Falt") == "ersattare_id"

    # Validering: kan inte välja sig själv.
    r_fel3 = client.post(
        "/api/konto/franvaro",
        data={"franvarande_till": till, "ersattare_id": str(rektor)},
        headers=_csrf(client),
    )
    assert r_fel3.status_code == 400 and r_fel3.headers.get("X-Fel-Falt") == "ersattare_id"

    # Giltigt val sparas.
    r = client.post(
        "/api/konto/franvaro",
        data={"franvarande_till": till, "ersattare_id": str(admin)},
        headers=_csrf(client),
    )
    assert r.status_code == 200, r.text
    assert r.json()["franvarande_till"] == till
    assert r.json()["ersattare_id"] == admin

    # Banderoll på Idag för den frånvarande.
    idag_bo = BeautifulSoup(client.get("/").text, "html.parser")
    banner_bo = idag_bo.find(id="semesterlage-banner")
    assert banner_bo is not None
    assert "Semesterläge är aktivt" in banner_bo.get_text(" ", strip=True)
    assert "Rita Registrator" in banner_bo.get_text(" ", strip=True)

    # service.rektor_id() styrs till ersättaren.
    conn = connect(db)
    try:
        assert service.rektor_id(conn) == admin
    finally:
        conn.close()

    # Banderoll på Idag för ersättaren (ADMIN).
    logga_in(client, "ADMIN")
    idag_rita = BeautifulSoup(client.get("/").text, "html.parser")
    banner_rita = idag_rita.find(id="semesterlage-banner")
    assert banner_rita is not None
    assert "ställföreträdare" in banner_rita.get_text(" ", strip=True).lower()
    assert "Bo Beslutsfattare" in banner_rita.get_text(" ", strip=True)

    # Loggraden innehåller inte personnamn.
    c = sqlite3.connect(db)
    rad = c.execute(
        "SELECT fore, efter FROM audit_logg WHERE tabell = 'anvandare' AND kanal = 'konto/franvaro' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    c.close()
    assert rad is not None
    assert "Rita" not in (rad[1] or "") and "Bo" not in (rad[1] or "")
    efter = json.loads(rad[1])
    assert efter["franvarande_till"] == till and efter["ersattare_id"] == admin

    # Stäng av semesterläget via admin-rutten.
    r_av = client.post(
        f"/api/anvandare/{rektor}/franvaro",
        data={"franvarande_till": "", "ersattare_id": ""},
        headers=_csrf(client),
    )
    assert r_av.status_code == 200, r_av.text
    assert r_av.json()["franvarande_till"] is None
    conn = connect(db)
    try:
        assert service.rektor_id(conn) == rektor
    finally:
        conn.close()
    assert BeautifulSoup(client.get("/").text, "html.parser").find(id="semesterlage-banner") is None


def test_semesterlage_att_gora_epostnotis_och_ingen_behorighetseskalering(env):
    client, db = env
    rektor = _anv_id(db, "BESLUTSFATTARE")
    admin = _anv_id(db, "ADMIN")
    till = (date.today() + timedelta(days=5)).isoformat()

    # Skapa ett öppet vanligt ärende tilldelat rektorn, och tilldela även en öppen begäran med sekretess till rektorn.
    logga_in(client, "ADMIN")
    r_ar = client.post("/api/arenden", data={"rubrik": "Semestertest ärende"}, headers=_csrf(client))
    assert r_ar.status_code in (200, 201), r_ar.text
    aid = r_ar.json()["id"]
    r_tilld = client.post(
        f"/api/arenden/{aid}/tilldela",
        data={"tilldelad_id": str(rektor)},
        headers=_csrf(client),
    )
    assert r_tilld.status_code in (200, 204), r_tilld.text

    # Hitta en öppen begäran som har sekretessmarkerade handlingar och tilldela rektorn.
    bid = rader(
        db,
        "SELECT b.id FROM begaran b JOIN begaran_handling bh ON bh.begaran_id = b.id "
        "WHERE b.status = 'NY' AND (bh.status != 'OFFENTLIG' OR COALESCE(bh.lagrum, '') != '') LIMIT 1",
    )
    assert bid is not None
    r_k = client.post(
        f"/api/begaran/{bid}/kommentar",
        data={"tilldela": str(rektor)},
        headers=_csrf(client),
    )
    assert r_k.status_code == 200, r_k.text

    # Sätt semesterläge på rektorn med Rita (ADMIN, utan delegation) som ställföreträdare.
    r_set = client.post(
        f"/api/anvandare/{rektor}/franvaro",
        data={"franvarande_till": till, "ersattare_id": str(admin)},
        headers=_csrf(client),
    )
    assert r_set.status_code == 200, r_set.text

    # Rita har INTE far_besluta i demon; säkerställ det och kontrollera att hon INTE kan besluta om avslag.
    assert _val(db, "SELECT far_besluta FROM anvandare WHERE id = ?", (admin,)) == 0
    r_beslut = client.post(
        f"/api/begaran/{bid}/beslut",
        data={"typ": "AVSLAG", "motivering": "Test", "andra_system": "1", "resten_lamnas_ut": "1"},
        headers=_csrf(client),
    )
    assert r_beslut.status_code == 403, f"Ersättare utan delegation ska få 403 på beslut: {r_beslut.status_code}"

    # Kontrollera guide.att_gora och epostnotis: frånvarande rektor får tomt/inga mejl; ersättaren får ärendet.
    conn = connect(db)
    try:
        nu = service.stockholm_now()
        bo_user = dict(conn.execute("SELECT id, namn, epost, roll, far_besluta FROM anvandare WHERE id = ?", (rektor,)).fetchone())
        rita_user = dict(conn.execute("SELECT id, namn, epost, roll, far_besluta FROM anvandare WHERE id = ?", (admin,)).fetchone())
        assert guide.att_gora(conn, bo_user, nu) == []
        rita_punkter = guide.att_gora(conn, rita_user, nu)
        assert any(f"a{aid}" == p["id"] and "ställföreträdare" in p["text"].lower() for p in rita_punkter), rita_punkter
        # Ersättaren (ADMIN) får inte se länkar till /eht/arenden trots att rektorn har elevärenden.
        assert not any(p["url"].startswith("/eht/") for p in rita_punkter)

        # epostnotis: ge båda e-postadresser och epost_ny = 1; bara ersättaren ska mejlas.
        with conn:
            conn.execute("UPDATE anvandare SET epost = 'bo@exempel.se', epost_ny = 1, epost_valt = 1 WHERE id = ?", (rektor,))
            conn.execute("UPDATE anvandare SET epost = 'rita@exempel.se', epost_ny = 1, epost_valt = 1 WHERE id = ?", (admin,))
            conn.execute("DELETE FROM epost_notis")
        skickade = []
        epostnotis.nya(conn, nu, lambda till_ep, amne, text: skickade.append((till_ep, amne, text)))
        mottagare = {m[0] for m in skickade}
        assert "bo@exempel.se" not in mottagare
        assert "rita@exempel.se" in mottagare
        for _ep, _amne, text in skickade:
            assert "Semestertest ärende" not in text  # sekretess: inga rubriker i mejl
    finally:
        conn.close()


def test_semesterlage_negativa_roller(env):
    client, db = env
    rektor = _anv_id(db, "BESLUTSFATTARE")
    admin = _anv_id(db, "ADMIN")
    till = (date.today() + timedelta(days=3)).isoformat()

    for roll in ("REVISOR", "HUVUDMAN"):
        logga_in(client, roll)
        r = client.post(
            "/api/konto/franvaro",
            data={"franvarande_till": till, "ersattare_id": str(admin)},
            headers=_csrf(client),
        )
        assert r.status_code == 403, (roll, r.status_code)
        r2 = client.post(
            f"/api/anvandare/{rektor}/franvaro",
            data={"franvarande_till": till, "ersattare_id": str(admin)},
            headers=_csrf(client),
        )
        assert r2.status_code == 403, (roll, r2.status_code)

    # BESLUTSFATTARE kan inte sätta frånvaro för en annan användare via admin-rutten.
    logga_in(client, "BESLUTSFATTARE")
    r3 = client.post(
        f"/api/anvandare/{admin}/franvaro",
        data={"franvarande_till": till, "ersattare_id": str(rektor)},
        headers=_csrf(client),
    )
    assert r3.status_code == 403
