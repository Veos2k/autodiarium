"""Tester för Decision #2 (övningsläge före 2027, ren nollställning, styrdokumenttal, kalendariumclamp)
samt Spår 4 (--parallel 1 AI-unblocking, sekretesskontroll timeout, chatt-default, ai_aktivitet)."""
import asyncio
import json
import os
from datetime import date

from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in, rader  # noqa: F401


def _csrf(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf", "")}


def test_ovningslage_och_fore_2027(env):
    """Övningsläge tillåter 2026-datum som ALLMAN vid klassning/ändring; skarpt läge fortsätter märka FORE_2027."""
    from diarium.db import connect, verifiera_kedja
    from diarium.intake import ingest
    from diarium.service import klassa
    from diarium.store import get_store

    client, db = env
    # Endast SYSADMIN får slå på övningsläge och PUT /api/installningar blockerar nyckeln.
    logga_in(client, "ADMIN")
    assert client.post("/api/installningar/ovningslage", data={"ovningslage": "pa"}, headers=_csrf(client)).status_code == 403
    logga_in(client, "SYSADMIN")
    assert client.put("/api/installningar", json={"ovningslage": "pa"}, headers=_csrf(client)).status_code == 400
    assert client.post("/api/installningar/ovningslage", data={"ovningslage": "pa"}, headers=_csrf(client)).status_code == 200

    # Bannern syns i HTML och på /installningar.
    sida = BeautifulSoup(client.get("/").text, "html.parser")
    assert sida.select_one("#ovningslage-banner") is not None
    inst = BeautifulSoup(client.get("/installningar").text, "html.parser")
    assert inst.select_one("#ovningslage") is not None

    # En handling daterad 2026 får behålla status ALLMAN när övningsläget är på.
    c = connect(db)
    try:
        hid = ingest(c, get_store(), b"%PDF-1.4\n%test", "ovning_2026.pdf", "application/pdf",
                     inkom="2026-11-15T10:00:00+01:00")
        klassa(c, hid, "test", "ALLMAN", "9.9", "INKOMMEN", "2026-11-15T10:00:00+01:00", "Avsändare", "Rektor",
               "Övningshandling från 2026")
        assert c.execute("SELECT allman_status FROM handling WHERE id = ?", (hid,)).fetchone()[0] == "ALLMAN"
        assert verifiera_kedja(c)[0]
    finally:
        c.close()


def test_nollstall_ovningslage_bevarar_styrdokument_och_rensar_ovning(env):
    """Nollställning kräver övningsläge=pa och NOLLSTÄLL, tar bort övningshandlingar/ärenden och rensar orfanfiler."""
    from diarium.db import connect, verifiera_kedja
    from diarium.intake import ingest
    from diarium.store import get_store
    from diarium import styrdokument

    client, db = env
    logga_in(client, "SYSADMIN")

    # Försök utan övningsläge -> 400.
    assert client.post("/api/installningar/ovningslage/nollstall", data={"bekraftelse": "NOLLSTÄLL"},
                       headers=_csrf(client)).status_code == 400
    # Slå på övningsläget och lägg in både övningsärende/handling och ett fastställt styrdokument.
    assert client.post("/api/installningar/ovningslage", data={"ovningslage": "pa"}, headers=_csrf(client)).status_code == 200
    r_ar = client.post("/api/arenden", data={"typ": "ARENDE", "rubrik": "Övningsärende"}, headers=_csrf(client))
    assert r_ar.status_code == 200

    store = get_store()
    c = connect(db)
    try:
        ovning_sha = store.write(b"%PDF-1.4\novningsdata-unik")
        assert store.exists(ovning_sha)
        # Registrera ett fastställt styrdokument (plan_krankande GALLER).
        admin = c.execute("SELECT id, namn FROM anvandare WHERE roll = 'ADMIN' LIMIT 1").fetchone()
        utk_id = styrdokument.skapa_utkast(c, "plan_krankande", "# Plan mot kränkande behandling", {"id": admin["id"]})
        galler_hid = styrdokument.registrera(c, store, utk_id, b"%PDF-1.4\nfaststalld-plan", "plan.pdf",
                                             "application/pdf", {"id": admin["id"], "namn": admin["namn"]}, bekraftar=True)
        galler_sha = c.execute("SELECT sha256 FROM fil WHERE handling_id = ? LIMIT 1", (galler_hid,)).fetchone()[0]
        ovning_hid = ingest(c, store, b"%PDF-1.4\novningsdata-unik", "ovning.pdf", "application/pdf")
        # Skapa ett klagomål och en begäran också.
        c.execute("INSERT INTO tjanstebegaran (epost, uppdrag, vad, varfor, status, skapad_at) "
                  "VALUES ('p@skola.se', 'MENTOR', 'Test', 'Arbete med elev', 'NY', '2026-11-24T10:00:00')")
        c.commit()
    finally:
        c.close()

    # Fel bekräftelse -> 400 med X-Fel-Falt.
    fel = client.post("/api/installningar/ovningslage/nollstall", data={"bekraftelse": "fel"}, headers=_csrf(client))
    assert fel.status_code == 400 and fel.headers.get("X-Fel-Falt") == "bekraftelse"

    # Rätt nollställning + avsluta övningsläge.
    ok = client.post("/api/installningar/ovningslage/nollstall",
                     data={"bekraftelse": "NOLLSTÄLL", "avsluta_ovning": "1"}, headers=_csrf(client))
    assert ok.status_code == 200, ok.text
    d = ok.json()
    assert d["ovningslage"] == "av" and d["bevarade_handlingar"] >= 1

    c = connect(db)
    try:
        assert c.execute("SELECT COUNT(*) FROM arende").fetchone()[0] == 0
        assert c.execute("SELECT COUNT(*) FROM tjanstebegaran").fetchone()[0] == 0
        kvar_hids = {r[0] for r in c.execute("SELECT id FROM handling").fetchall()}
        assert galler_hid in kvar_hids and ovning_hid not in kvar_hids
        assert len(kvar_hids) == d["bevarade_handlingar"]
        assert c.execute("SELECT COUNT(*) FROM styrdokument WHERE status = 'GALLER'").fetchone()[0] == 1
        assert not store.exists(ovning_sha)
        assert store.exists(galler_sha)
        assert c.execute("PRAGMA foreign_key_check").fetchall() == []
        ok_kedja, brott = verifiera_kedja(c)
        assert ok_kedja and not brott
        assert c.execute("SELECT COUNT(*) FROM audit_logg").fetchone()[0] == 1
    finally:
        c.close()


def test_styrdokument_och_kalendarium_overensstammer(env):
    """Idag och Inställningar räknar enbart aktuella styrdokument (<= max(år, 2027)); kalendarium klämmer SAKNAS till idag."""
    from diarium import kalendarium, styrdokument
    from diarium.db import connect

    client, db = env
    c = connect(db)
    try:
        akt, fram = styrdokument.aktuella(c, ar=2026)
        # 17 (2026-12-09): bedömningen av vilka behandlingar som kräver en konsekvensbedömning och styrelsens beslut
        # om dataskyddsombud är nya dokument (docs/plan/2026-12-09_konsekvensbedomningar.md).
        assert len(akt) == 17 and len(fram) == 2
        # Ändrat (2026-12-03, regel T2): villkorliga dokument (vid_behov, P4-SLIM-03) räknas inte som saknade
        # på /installningar/styrdokument, Idag, Inställningar eller Revisor.
        antal_saknas = sum(1 for d in akt if d["kod"] == "SAKNAS" and not d.get("vid_behov"))
        idag = date(2026, 11, 24)
        for h in kalendarium.handelser(c, idag=idag):
            if h.get("kalla") == "Styrdokument":
                assert h["datum"] >= idag, h
    finally:
        c.close()

    logga_in(client, "SYSADMIN")
    idag_sida = BeautifulSoup(client.get("/").text, "html.parser")
    assert f"{antal_saknas} saknas" in idag_sida.select_one("#styrdokument-att-gora").get_text(" ")
    inst = BeautifulSoup(client.get("/installningar").text, "html.parser")
    assert f"{antal_saknas} saknas" in inst.select_one("#styrdokument").get_text(" ")
    assert "+ 2 från 2029" in inst.select_one("#styrdokument").get_text(" ")


def test_diarium_init_nollstall_ovning_cli(tmp_path, monkeypatch):
    """CLI `diarium-init --nollstall-ovning --bekrafta --avsluta-ovning` nollställer och avslutar övningsläget."""
    from diarium import init as init_cli
    from diarium.db import connect

    db_file = str(tmp_path / "cli.db")
    store_dir = str(tmp_path / "objects")
    monkeypatch.setenv("DIARIUM_DB", db_file)
    monkeypatch.setenv("DIARIUM_STORE", store_dir)
    assert init_cli.main([]) == 0
    # Utan övningsläge på -> 1
    assert init_cli.main(["--nollstall-ovning", "--bekrafta"]) == 1
    c = connect(db_file)
    with c:
        c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('ovningslage', 'pa')")
    c.close()
    # Utan --bekrafta -> 1
    assert init_cli.main(["--nollstall-ovning"]) == 1
    assert init_cli.main(["--nollstall-ovning", "--bekrafta", "--avsluta-ovning"]) == 0
    c = connect(db_file)
    try:
        assert c.execute("SELECT varde FROM installning WHERE nyckel = 'ovningslage'").fetchone()[0] == "av"
    finally:
        c.close()


def test_granskning_och_aktivitet_vid_enkelt_gpu(env, monkeypatch):
    """granska_sekretessandring timeoutar snällt när GPU:n är upptagen och ai_aktivitet visas på Idag."""
    from diarium import agent, guide
    from diarium.db import connect

    async def seg_llm(*args, **kwargs):
        raise TimeoutError("GPU upptagen")

    monkeypatch.setattr(agent, "ask_llm", seg_llm)
    svar = asyncio.run(agent._granska_sekretessandring_riktig("text", {}, {}, "skäl", "katalog"))
    assert svar["instammer"] is None and "kunde inte kontrollera" in svar["kommentar"]

    client, db = env
    c = connect(db)
    try:
        with c:
            c.execute("INSERT INTO handling (riktning, allman_status, kanal, inkom_at, beskrivning) "
                      "VALUES ('INKOMMEN', 'ALLMAN', 'MEJL', '2027-03-01T10:00:00+01:00', 'Kö-test')")
            c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('ai_aktivitet', ?)",
                      (json.dumps({"steg": "OCR av handlingar", "sedan": "2099-01-01T00:00:00+00:00"}),))
        assert guide.ai_aktivitet(c)["steg"] == "OCR av handlingar"
    finally:
        c.close()
    logga_in(client, "ADMIN")
    ko = BeautifulSoup(client.get("/").text, "html.parser").select_one("#ai-ko").get_text(" ", strip=True)
    assert "en sak i taget (OCR av handlingar)" in ko
