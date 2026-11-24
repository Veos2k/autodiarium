"""Tester för P2-EXT-04 (e-posttrådning med [Begäran YYYY-NNNN]) och P2-EXT-06 (målnummer + avgift betald)."""
import sqlite3
from datetime import date

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401
from diarium import intake, utlamning
from diarium.db import connect
from diarium.store import get_store


def _csrf(client):
    return {"X-CSRF": client.cookies.get("csrf", ""), "HX-Request": "true"}


def _val(db, sql, params=()):
    c = sqlite3.connect(db)
    try:
        r = c.execute(sql, params).fetchone()
        return r[0] if r else None
    finally:
        c.close()


def _minsta_pdf():
    import pymupdf as fitz
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Testdokument för överklagande och utlämning")
    data = doc.tobytes()
    doc.close()
    return data


def test_utgaende_epost_har_begaran_ref_och_inkommande_foreslar_koppling(env):
    client, db = env
    logga_in(client, "ADMIN")

    # Skapa en begäran via HTTP så vi har ett riktigt ärendenummer.
    r_b = client.post(
        "/api/begaran",
        data={
            "text": "Önskar protokoll från styrelsemöte",
            "kanal": "MEJL",
            "typ": "TF",
            "sokande_kontakt": "sokande@exempel.se",
            "onskad_form": "EPOST",
        },
        headers=_csrf(client),
    )
    assert r_b.status_code in (200, 201), r_b.text
    bid = r_b.json()["id"]
    aid = _val(db, "SELECT arende_id FROM begaran WHERE id = ?", (bid,))
    arende_nr = _val(db, "SELECT arende_nr FROM arende WHERE id = ?", (aid,))
    assert arende_nr

    # Utgående svarsutkast innehåller [Begäran YYYY-NNNN] i ämnesraden.
    conn = connect(db)
    try:
        b = dict(conn.execute("SELECT b.*, a.arende_nr FROM begaran b JOIN arende a ON a.id = b.arende_id WHERE b.id = ?", (bid,)).fetchone())
        utkast = utlamning.svar_utkast(conn, b, None, [])
        assert f"[Begäran {arende_nr}]" in utkast["amne"], utkast["amne"]
        assert utlamning.amne_med_ref("Svar på din begäran", arende_nr) == f"Svar på din begäran [Begäran {arende_nr}]"

        # Inkommande svar med [Begäran YYYY-NNNN] i ämnesraden skapar ett ärendeförslag (kopplar inte blint).
        eml = (
            f"From: sokande@exempel.se\r\n"
            f"To: diarium@exempelskolan.se\r\n"
            f"Subject: Re: Svar på din begäran [Begäran {arende_nr}]\r\n"
            f"Message-ID: <svar-trad-1@exempel.se>\r\n"
            f"Date: Tue, 24 Nov 2026 10:00:00 +0100\r\n"
            f"Content-Type: text/plain; charset=utf-8\r\n\r\n"
            f"Tack, jag kompletterar min begäran.\r\n"
        ).encode("utf-8")
        hid = intake.ingest(conn, get_store(), eml, "svar.eml", "application/eml")
        assert conn.execute("SELECT arende_id FROM handling WHERE id = ?", (hid,)).fetchone()[0] is None
        forslag = conn.execute("SELECT arende_id, motivering FROM arende_forslag WHERE handling_id = ?", (hid,)).fetchone()
        assert forslag is not None and forslag["arende_id"] == aid
        assert f"[Begäran {arende_nr}]" in (forslag["motivering"] or "")

        # Inkommande mejl med [Ärende YYYY-NNNN] till ett elevärende ska INTE skapa förslag.
        elev = conn.execute("SELECT arende_nr FROM arende WHERE typ = 'KRANKNING' LIMIT 1").fetchone()
        if elev:
            eml_elev = (
                f"From: utomstaende@exempel.se\r\n"
                f"To: diarium@exempelskolan.se\r\n"
                f"Subject: Hej [Ärende {elev['arende_nr']}]\r\n"
                f"Message-ID: <svar-trad-elev@exempel.se>\r\n\r\n"
                f"Test\r\n"
            ).encode("utf-8")
            hid_e = intake.ingest(conn, get_store(), eml_elev, "elev.eml", "application/eml")
            assert conn.execute("SELECT 1 FROM arende_forslag WHERE handling_id = ?", (hid_e,)).fetchone() is None
    finally:
        conn.close()

    # Registratorn ser förslaget på /handlingar/{hid} och bekräftar med ett klick.
    sida = BeautifulSoup(client.get(f"/handlingar/{hid}").text, "html.parser")
    ruta = sida.find(id="arende-forslag")
    assert ruta is not None and arende_nr in ruta.get_text(" ", strip=True)
    r_koppla = client.post(
        f"/api/handlingar/{hid}/arende",
        data={"arende_nr": arende_nr},
        headers=_csrf(client),
    )
    assert r_koppla.status_code == 200, r_koppla.text
    assert _val(db, "SELECT arende_id FROM handling WHERE id = ?", (hid,)) == aid


def test_overklagande_malnummer_och_avgift_betald_sparrar_aldrig(env, monkeypatch):
    client, db = env
    # 1. Avgift betald på en avgiftsbelagd begäran — får ALDRIG spärra utlämnande/skickning.
    logga_in(client, "BESLUTSFATTARE")
    bid = _val(
        db,
        "SELECT b.id FROM begaran b JOIN begaran_handling bh ON bh.begaran_id = b.id "
        "WHERE b.status = 'NY' AND (bh.status != 'OFFENTLIG' OR COALESCE(bh.lagrum, '') != '') ORDER BY b.id LIMIT 1",
    )
    assert bid is not None
    # Fatta beslut om avslag (med lagrum) via HTTP och sätt sedan fastställd avgift (t.ex. 50 kr för kopior).
    c = sqlite3.connect(db)
    c.execute("UPDATE begaran SET onskad_form = 'EPOST', sokande_kontakt = 'test@exempel.se' WHERE id = ?", (bid,))
    c.commit()
    c.close()

    r_bes = client.post(
        f"/api/begaran/{bid}/beslut",
        data={"typ": "AVSLAG", "motivering": "Sekretess enligt 23 kap. 2 § OSL", "andra_system": "1",
              "lagrum_varje_ruta": "1", "resten_lamnas_ut": "1"},
        headers=_csrf(client),
    )
    assert r_bes.status_code == 200, r_bes.text

    c = sqlite3.connect(db)
    c.execute("UPDATE begaran SET avgift_kr = 50.0 WHERE id = ?", (bid,))
    c.commit()
    c.close()

    # Sidan visar #avgift-betald med obetald kryssruta.
    s_beg = BeautifulSoup(client.get(f"/begaran/{bid}").text, "html.parser")
    assert s_beg.find(id="avgift-betald") is not None
    assert _val(db, "SELECT avgift_betald_at FROM begaran WHERE id = ?", (bid,)) is None

    # Trots att avgiften INTE är betald måste utlämnande/skicka gå igenom obehindrat!
    r_skicka = client.post(
        f"/api/begaran/{bid}/skicka",
        data={"text": "Här kommer beslutet. [länken läggs automatiskt in här]", "max_antal": "3"},
        headers=_csrf(client),
    )
    assert r_skicka.status_code == 200, f"Obetald avgift fick inte blockera utlämnande: {r_skicka.text}"
    assert _val(db, "SELECT status FROM begaran WHERE id = ?", (bid,)) == "EXPEDIERAD"

    # Markera nu avgiften som betald (och testa avmarkering + 403 för REVISOR).
    r_bet = client.post(
        f"/api/begaran/{bid}/avgift-betald",
        data={"betald": ["0", "1"]},
        headers=_csrf(client),
    )
    assert r_bet.status_code == 200, r_bet.text
    assert r_bet.json()["avgift_betald_at"] is not None
    assert _val(db, "SELECT avgift_betald_at FROM begaran WHERE id = ?", (bid,)) is not None

    # 2. Domstolens målnummer på överklagande.
    logga_in(client, "ADMIN")
    idag = date.today().isoformat()
    r_ov = client.post(
        f"/api/begaran/{bid}/overklagande",
        data={"kom_in": idag, "fick_del": idag, "kanal": "BREV"},
        files={"fil": ("overklagande.pdf", _minsta_pdf(), "application/pdf")},
        headers=_csrf(client),
    )
    assert r_ov.status_code == 200, r_ov.text
    oid = r_ov.json()["overklagande_id"]
    ov_aid = r_ov.json()["arende_id"]

    r_mn = client.post(
        f"/api/overklaganden/{oid}/malnummer",
        data={"malnummer": "4321-27"},
        headers=_csrf(client),
    )
    assert r_mn.status_code == 200, r_mn.text
    assert _val(db, "SELECT malnummer FROM overklagande WHERE id = ?", (oid,)) == "4321-27"
    s_ar = BeautifulSoup(client.get(f"/arenden/{ov_aid}").text, "html.parser")
    assert "4321-27" in s_ar.get_text(" ", strip=True)

    # REVISOR får 403 på både målnummer och avgift-betald.
    logga_in(client, "REVISOR")
    assert client.post(f"/api/overklaganden/{oid}/malnummer", data={"malnummer": "1-27"}, headers=_csrf(client)).status_code == 403
    assert client.post(f"/api/begaran/{bid}/avgift-betald", data={"betald": "1"}, headers=_csrf(client)).status_code == 403
