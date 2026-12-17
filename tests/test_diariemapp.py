"""Diariemappen på filservern: skrivaren mot en påhittad filserver (03-spec §14, punkt 1–16)."""
import csv
import hashlib
import io
import json
import os
import sys
import unicodedata
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from diariemapp_fake import FakeMal  # noqa: E402
from test_ui_flows import env, logga_in  # noqa: E402,F401

from diarium import diariemapp, diariemapp_mal  # noqa: E402
from diarium.db import connect  # noqa: E402
from diarium.diariemapp_mal import Otillganglig  # noqa: E402
from diarium.store import Store  # noqa: E402


@pytest.fixture
def dm(env, monkeypatch):  # noqa: F811
    client, db = env
    conn = connect(db)
    mal = FakeMal()
    monkeypatch.setattr(diariemapp_mal, "mal_fran_installningar", lambda c: mal)
    monkeypatch.setattr(diariemapp, "_START", datetime(2020, 1, 1, tzinfo=timezone.utc))  # processen startade för länge sedan
    diariemapp._MAPPAR.clear()
    with conn:
        for k, v in (("filserver_url", "https://moln.example"), ("filserver_anvandare", "diarium-spegel"),
                     ("filserver_losenord", "hemligt-app-losen")):
            conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES (?, ?)", (k, v))
    yield SimpleNamespace(client=client, db=db, conn=conn, store=Store(os.environ["DIARIUM_STORE"]), mal=mal)
    conn.close()


def lage(conn, v):
    with conn:
        conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('diariemapp', ?)", (v,))


def synka(d, **kw):
    return diariemapp.synka(d.conn, d.store, d.mal, **kw)


def manifest(d):
    return {r["sokvag"]: dict(r) for r in d.conn.execute("SELECT * FROM diariemapp_fil")}


def fil_for(d, hid):
    """Sökvägen i mappen för handlingens första fil."""
    fid = d.conn.execute("SELECT id FROM fil WHERE handling_id = ? AND roll = 'ORIGINAL' ORDER BY id", (hid,)).fetchone()[0]
    return next(s for s, r in manifest(d).items() if r["nyckel"] == f"fil:{fid}" and r["status"] == "OK")


def dnr(d, hid):
    from diarium.service import diarienummer
    r = d.conn.execute("SELECT h.lopnr, a.arende_nr FROM handling h LEFT JOIN arende a ON a.id = h.arende_id "
                       "WHERE h.id = ?", (hid,)).fetchone()
    return diarienummer(r[0], r[1])


def arende_md(d, aid):
    return next(s for s, r in manifest(d).items() if r["nyckel"] == f"arende:{aid}")


# 1
def test_av_ger_inga_anrop_ingen_punkt_och_ingen_halsa(dm):
    assert diariemapp.synka(dm.conn, dm.store, dm.mal) == {"hoppade": "av"}
    assert diariemapp.kontroll(dm.conn, dm.store, dm.mal) == {"hoppade": "av"}
    assert dm.mal.anrop == []
    assert diariemapp.schema_tick(dm.db, dm.store) is None
    assert diariemapp.system_punkter(dm.conn) == []
    r = dm.client.get("/halsa")
    assert "diariemapp" not in r.json()["delar"]
    logga_in(dm.client, "SYSADMIN")
    assert "diariemapp" not in dm.client.get("/").text.lower().replace("/installningar#diariemapp", "")


# 2
def test_forsta_korningen_ger_hela_tradet_med_ratt_byte(dm):
    from diarium.utdrag import HANDLING_KOL, urval
    lage(dm.conn, "pa")
    res = synka(dm)
    assert res["klar"] and res["nya"] > 20 and not res["varningar"]
    f = dm.mal.filer
    for s in ("LÄS MIG FÖRST.md", "LÄS MIG FÖRST.pdf", "Diarieförteckning.xlsx", "Kontroll/MANIFEST.sha256",
              "Kontroll/Spegellogg.csv", "Kontroll/handlingar.csv", "Kontroll/arenden.csv", "Kontroll/filer.csv",
              "Kontroll/diarium.json", "Diarieföring för hand/Rutin.md", "Diarieföring för hand/Rutin.pdf",
              "Diarieföring för hand/Ärende-mall.md", diariemapp.MALL, "Styrdokument/Förteckning.md"):
        assert s in f, s
    assert f["Diarieförteckning.xlsx"][0][:2] == b"PK" and f["LÄS MIG FÖRST.pdf"][0][:4] == b"%PDF"
    # Varje handlingsfil: samma byte som i filförrådet
    for fil in dm.conn.execute("SELECT f.id, f.sha256, f.handling_id FROM fil f JOIN handling h ON h.id = f.handling_id "
                               "WHERE f.roll IN ('ORIGINAL', 'BILAGA') AND h.gallrad_at IS NULL"):
        s = next(s for s, r in manifest(dm).items() if r["nyckel"] == f"fil:{fil['id']}")
        assert hashlib.sha256(dm.mal.data(s)).hexdigest() == fil["sha256"]
        assert s.split("/")[-1].startswith(dnr(dm, fil["handling_id"]) + " ")
    # MANIFEST.sha256 i sha256sum-format stämmer med filerna
    rader = dm.mal.data("Kontroll/MANIFEST.sha256").decode().splitlines()
    assert len(rader) > 20
    for rad in rader:
        sha, s = rad.split("  ", 1)
        assert hashlib.sha256(dm.mal.data(s)).hexdigest() == sha, s
    # Registret är Utdrag ur diariet utan maskning
    _, handlingar = urval(dm.conn, "0000-01-01", "9999-12-31", maskning=False)
    tabell = list(csv.reader(io.StringIO(dm.mal.data("Kontroll/handlingar.csv").decode("utf-8-sig")), delimiter=";"))
    assert tabell[0] == [r for _, r in HANDLING_KOL]
    i_dnr, i_avs = tabell[0].index("Diarienummer"), tabell[0].index("Avsändare")
    assert [(r[i_dnr], r[i_avs]) for r in tabell[1:]] == [(h["diarienummer"], h["avsandare"] or "") for h in handlingar]
    from diarium.infomentor import _las_xlsx
    rubrik, xrader = _las_xlsx(dm.mal.data("Diarieförteckning.xlsx"), blad="Handlingar")
    assert len(xrader) == len(handlingar) and rubrik[0] == "Diarienummer"
    # LÄS MIG FÖRST: räknar som diariet
    las = dm.mal.data("LÄS MIG FÖRST.md").decode()
    n = dm.conn.execute("SELECT COUNT(*) FROM handling").fetchone()[0]
    assert f"Handlingar: {n}." in las and "Läge: På" in las and "diarium-spegel" in las
    # Loggen: en rad med antal, inga sökvägar
    logg = dm.conn.execute("SELECT efter FROM audit_logg WHERE kanal = 'diariemapp' ORDER BY id DESC").fetchone()[0]
    assert json.loads(logg)["nya"] == res["nya"] and "Ärenden" not in logg
    assert diariemapp.vakt_status(dm.conn) == "ok"


# 3
def test_andra_korningen_skriver_ingenting(dm):
    lage(dm.conn, "pa")
    synka(dm)
    dm.mal.anrop.clear()
    res = synka(dm)
    assert dm.mal.skrivningar == [] and res["klar"]
    # och en mapp vars etag inte har ändrats sedan förra listningen listas inte igen: bara roten
    dm.mal.anrop.clear()
    synka(dm)
    assert [a for a in dm.mal.anrop if a[0] == "PROPFIND"] == [("PROPFIND", "")] and dm.mal.skrivningar == []


# 4
def test_ny_rubrik_flyttar_och_skriver_om_arende_md(dm):
    lage(dm.conn, "pa")
    synka(dm)
    fore_md = arende_md(dm, 5)
    fore_fil = fil_for(dm, 4)
    with dm.conn:
        dm.conn.execute("UPDATE arende SET rubrik = 'Frånvaro – åk 9' WHERE id = 5")
    dm.mal.anrop.clear()
    dm.mal.purgade.clear()
    res = synka(dm)
    assert res["flyttade"] == 2 and res["nya"] == 0, res
    nya_md, ny_fil = arende_md(dm, 5), fil_for(dm, 4)
    assert "Frånvaro – åk 9" in nya_md and nya_md not in (fore_md,) and fore_md not in dm.mal.filer
    assert ny_fil.startswith("Ärenden/2026/2026-0005 Frånvaro – åk 9/") and fore_fil not in dm.mal.filer
    assert ("PUT", fore_fil) not in dm.mal.anrop and not any(a == ("PUT", ny_fil) for a in dm.mal.anrop)
    assert "# 2026-0005 Frånvaro – åk 9" in dm.mal.data(nya_md).decode()
    assert nya_md in dm.mal.purgade  # gamla versioner av Ärende.md


# 5
def test_handling_till_annat_arende_flyttas(dm):
    lage(dm.conn, "pa")
    synka(dm)
    fore = fil_for(dm, 3)
    with dm.conn:
        dm.conn.execute("UPDATE handling SET arende_id = 5 WHERE id = 3")
    dm.mal.anrop.clear()
    synka(dm)
    efter = fil_for(dm, 3)
    assert fore.startswith("Handlingar utan ärende/") and efter.startswith("Ärenden/2026/2026-0005 ")
    assert efter.split("/")[-1].startswith("2026-0005-00003 ")
    assert ("MOVE", fore) in dm.mal.anrop and ("PUT", efter) not in dm.mal.anrop


# 6
@pytest.mark.parametrize("hur", ["gallra", "makulera"])
def test_gallring_och_makulering_tar_bort_filen_och_rensar(dm, hur):
    from diarium import service
    lage(dm.conn, "pa")
    synka(dm)
    s = fil_for(dm, 4)
    avsandare = dm.conn.execute("SELECT avsandare FROM handling WHERE id = 4").fetchone()[0]
    assert avsandare and avsandare.encode() in dm.mal.data("Kontroll/handlingar.csv")
    if hur == "gallra":
        service._verkstall_gallring(dm.conn, [4], "gallring enligt planen", ("SYSTEM", None), dm.store)
    else:
        service.makulera(dm.conn, 4, "FEL_FIL", "Fel fil registrerades av misstag", store=dm.store)
    dm.mal.purgade.clear()
    res = synka(dm)
    assert res["borttagna"] == 1 and s not in dm.mal.filer and s in dm.mal.purgade
    assert manifest(dm)[s]["status"] == "BORTTAGEN"
    md = dm.mal.data(arende_md(dm, 5)).decode()
    assert "2026-0005-00004" in md and ("Makulerad" if hur == "makulera" else "Gallrad") in md
    for g in ("Kontroll/handlingar.csv", "Kontroll/diarium.json", arende_md(dm, 5)):
        assert avsandare.split("<")[0].strip().encode() not in dm.mal.data(g), g
        assert g in dm.mal.purgade
    assert "Diarieförteckning.xlsx" in dm.mal.purgade


# 7
def test_nollstallning_av_ovningslaget_tar_bort_ovningsfilerna(dm):
    from diarium.ovningslage import nollstall_ovningslage
    lage(dm.conn, "pa")
    synka(dm)
    with dm.conn:
        dm.conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('ovningslage', 'pa')")
    nollstall_ovningslage(dm.conn, dm.store)
    assert dm.conn.execute("SELECT COUNT(*) FROM diariemapp_fil").fetchone()[0] > 0  # manifestet finns kvar
    synka(dm)
    kvar = [s for s in dm.mal.filer if s.startswith("Ärenden/")]
    assert kvar == [] and not any(m.startswith("Ärenden/2026/") for m in dm.mal.mappar)
    kvar_handlingar = dm.conn.execute("SELECT COUNT(*) FROM handling").fetchone()[0]
    assert len([s for s in dm.mal.filer if s.startswith("Handlingar utan ärende/")]) == kvar_handlingar


# 8
def test_frammande_fil_rors_inte_och_ger_varning(dm):
    lage(dm.conn, "pa")
    synka(dm)
    mapp = arende_md(dm, 4).rsplit("/", 1)[0]
    dm.mal.lagg(f"{mapp}/anteckning.txt", b"skrivet av en person")
    dm.mal.anrop.clear()
    synka(dm)
    assert dm.mal.data(f"{mapp}/anteckning.txt") == b"skrivet av en person"
    assert not [a for a in dm.mal.skrivningar if "anteckning" in a[1]]
    s = diariemapp.status(dm.conn)
    assert s["att_se_over"] == 1 and s["varningar"][0] == {"typ": "FRAMMANDE", "sokvag": f"{mapp}/anteckning.txt",
                                                           "sedan": s["varningar"][0]["sedan"]}
    assert diariemapp.vakt_status(dm.conn) == "manuell"
    # Ärendet försvinner: Autodiarium tar bort sina filer men mappen står kvar med den främmande filen
    with dm.conn:
        dm.conn.execute("UPDATE handling SET arende_id = NULL WHERE arende_id = 4")
        dm.conn.execute("UPDATE arende SET arende_nr = '2026-0099' WHERE id = 4")
    synka(dm)
    assert f"{mapp}/anteckning.txt" in dm.mal.filer and mapp + "/" in dm.mal.mappar


# 9
def test_egen_fil_andrad_for_hand_skrivs_inte_over_forran_den_flyttats(dm):
    lage(dm.conn, "pa")
    synka(dm)
    s = arende_md(dm, 5)
    dm.mal.lagg(s, "ändrad av en person".encode())
    with dm.conn:
        dm.conn.execute("UPDATE handling SET beskrivning = 'Frånvaroanmälan – åk 8 (rättad)' WHERE id = 4")
    synka(dm)
    assert dm.mal.data(s) == "ändrad av en person".encode()
    assert manifest(dm)[s]["status"] == "KONFLIKT"
    assert {"typ": "ANDRAD", "sokvag": s} == {k: v for k, v in diariemapp.status(dm.conn)["varningar"][0].items() if k != "sedan"}
    del dm.mal.filer[s]  # en person flyttar bort filen
    synka(dm)
    assert b"Fr\xc3\xa5nvaroanm\xc3\xa4lan" in dm.mal.data(s) and manifest(dm)[s]["status"] == "OK"
    assert diariemapp.status(dm.conn)["varningar"] == []


# 10
def test_filservern_forsvinner_mitt_i_och_nasta_korning_blir_klar(dm):
    lage(dm.conn, "pa")
    dm.mal.nere_efter = 12
    res = synka(dm)
    assert "svarar inte" in res["fel"]
    assert "svarar inte" in diariemapp.status(dm.conn)["fel"]
    assert diariemapp.vakt_status(dm.conn) == "fel"
    m = manifest(dm)
    for s, r in m.items():  # manifestet stämmer med det som finns
        assert (s in dm.mal.mappar) if r["nyckel"] == "mapp" else dm.mal.filer[s][1] == r["etag"]
    assert dm.client.get("/").status_code in (200, 303)
    dm.mal.nere, dm.mal.nere_efter = False, None
    res = synka(dm)
    assert res["klar"] and diariemapp.status(dm.conn)["fel"] == "" and diariemapp.vakt_status(dm.conn) == "ok"
    assert "Kontroll/MANIFEST.sha256" in dm.mal.filer


# 11
def test_grans_per_korning_fortsatter_nasta_gang(dm):
    lage(dm.conn, "pa")
    res = synka(dm, max_ops=10)
    assert not res["klar"] and res["skrivningar"] == 10
    assert diariemapp.status(dm.conn)["senast"] is None and "Kontroll/MANIFEST.sha256" not in dm.mal.filer
    for _ in range(10):
        res = synka(dm, max_ops=10)
        if res["klar"]:
            break
    assert res["klar"] and "Kontroll/MANIFEST.sha256" in dm.mal.filer
    dm.mal.anrop.clear()
    synka(dm)
    assert dm.mal.skrivningar == []


# 12
def test_namnen():
    assert diariemapp.sakert_namn('Avtal: städ/lokaler * "B" <ny>?|\x07') == "Avtal – städ-lokaler - -B- -ny-"
    assert diariemapp.sakert_namn("  ..Punkt först.  ") == "Punkt först"
    nfd = unicodedata.normalize("NFD", "Åäö")
    assert diariemapp.sakert_namn(nfd) == unicodedata.normalize("NFC", "Åäö")
    lang = "ord " * 40
    n = diariemapp.sakert_namn(lang)
    assert len(n) <= 60 and not n.endswith(" ") and n.split()[-1] == "ord"
    assert len(diariemapp._segment("å" * 200, ".pdf").encode()) <= 150 and diariemapp._segment("å" * 200, ".pdf").endswith(".pdf")
    assert diariemapp.filandelse("Brev.PDF", "application/pdf") == ".pdf"
    assert diariemapp.filandelse("utan-andelse", "application/pdf") == ".pdf"
    h = {"diarienummer": "2027-0001-00005", "datum": "2027-01-02", "beskrivning": "Brev", "arende_typ": "ARENDE"}
    filer = [{"id": i, "roll": r, "ursprungsnamn": "a.pdf", "mime": "application/pdf", "sha256": "x", "skapad_at": "2027-01-03"}
             for i, r in ((1, "ORIGINAL"), (2, "BILAGA"), (3, "MASKERAD"), (4, "MASKERAD"))]
    store = SimpleNamespace(path=lambda sha: __file__)
    namn = [n for n, _ in diariemapp._handlingens_filer(h, filer, store)]
    assert namn == ["2027-0001-00005 2027-01-02 Brev.pdf", "2027-0001-00005 2027-01-02 Brev – bilaga 1.pdf",
                    "2027-0001-00005 2027-01-02 Brev (maskad 2027-01-03).pdf",
                    "2027-0001-00005 2027-01-02 Brev (maskad 2027-01-03) (2).pdf"]
    assert namn == [n for n, _ in diariemapp._handlingens_filer(h, filer, store)]  # samma varje gång


def test_samma_databas_ger_samma_trad(dm):
    a, _ = diariemapp.onskat_trad(dm.conn, dm.store)
    b, _ = diariemapp.onskat_trad(dm.conn, dm.store)
    assert {s: (d.nyckel, d.sha256, d.kalla_hash) for s, d in a.items()} == {s: (d.nyckel, d.sha256, d.kalla_hash) for s, d in b.items()}
    for s in a:
        assert unicodedata.is_normalized("NFC", s) and len(s.encode()) <= 400
        assert all(len(seg.encode()) <= 150 for seg in s.split("/"))


# 13
def test_ingen_hemlig_text_i_nagon_sokvag(dm):
    with dm.conn:
        dm.conn.execute("UPDATE arende SET typ = 'KRANKNING', rubrik = 'Kränkning av Nils Nilsson 4B' WHERE id = 4")
        dm.conn.execute("UPDATE arende SET typ = 'KLAGOMAL', rubrik = 'Klagomål från Lina Lund' WHERE id = 5")
        dm.conn.execute("UPDATE arende SET typ = 'GDPR_RADERING', rubrik = 'Radera Anders Andersson' WHERE id = 2")
        dm.conn.execute("UPDATE handling SET beskrivning = 'Brev om Pelle Persson', sekretess_falt = '[\"beskrivning\"]', "
                        "handlingstyp = 'Inkommande brev' WHERE id = 7")
        dm.conn.execute("UPDATE handling SET beskrivning = 'Placering av Sara Skyddad', arende_id = 3 WHERE id = 12")
        pid = dm.conn.execute("INSERT INTO person (typ, namn, skydd, aktiv, kalla) VALUES ('ELEV', 'Sara Skyddad', 1, 1, 'MANUELL')").lastrowid
        dm.conn.execute("INSERT INTO arende_deltagare (arende_id, person_id, roll) VALUES (3, ?, 'ELEV')", (pid,))
    lage(dm.conn, "pa")
    synka(dm)
    alla = " ".join(list(dm.mal.filer) + list(dm.mal.mappar))
    for hemligt in ("Nils", "Lina Lund", "Anders Andersson", "Pelle", "Sara", "Anmälan – kränkande", "Frånvaroanmälan",
                    "registerutdrag", "utredning kränkande"):
        assert hemligt not in alla, hemligt
    assert "Ärenden/2026/2026-0004 Kränkande behandling (elevärende)/" in dm.mal.mappar
    assert any(s.endswith("Inkommande brev.eml") for s in dm.mal.filer)
    # Den fullständiga rubriken står bara i Ärende.md och registret
    assert "Kränkning av Nils Nilsson 4B" in dm.mal.data(arende_md(dm, 4)).decode()


# 14
def test_manuellt_skriver_ingenting(dm):
    lage(dm.conn, "manuell")
    assert diariemapp.synka(dm.conn, dm.store, dm.mal) == {"hoppade": "manuell"}
    dm.mal.lagg("Ärenden/2027/M-2027-001 Nytt ärende/M-2027-0001 2027-01-05 Brev.pdf", b"%PDF hand")
    res = diariemapp.kontroll(dm.conn, dm.store, dm.mal)
    assert dm.mal.skrivningar == [] and res["varningar"] == 1
    assert diariemapp.status(dm.conn)["varningar"][0]["typ"] == "VANTAR"
    assert diariemapp.vakt_status(dm.conn) == "manuell"


# 15
def test_befintlig_mapp_tas_over_utan_att_skrivas_om(dm):
    """Efter manifestförlust: samma innehåll tas över, och de genererade filerna med tidsstämpel samt
    MANIFEST/Spegellogg blir egna igen i stället för att stå kvar som främmande (granskningen 2026-12-17 H3)."""
    lage(dm.conn, "pa")
    synka(dm)
    filer = {s: d for s, (d, _) in dm.mal.filer.items()}
    with dm.conn:
        dm.conn.execute("DELETE FROM diariemapp_fil")  # som en databas utan manifest
    ny = FakeMal("ny")
    ny.kontrollsumma = True
    for s, d in filer.items():
        ny.lagg(s, d)
    res = diariemapp.synka(dm.conn, dm.store, ny)
    assert res["adopterade"] > 20 and res["klar"]
    assert diariemapp.status(dm.conn)["varningar"] == []
    skrivna = {s for _, s in ny.skrivningar}
    # Textfiler med samma innehåll skrivs inte om
    assert not [s for s in skrivna if s.endswith((".md", ".eml", ".json"))], skrivna
    for s, d in filer.items():
        if s.endswith((".md", ".eml", ".json")):
            assert ny.data(s) == d, s
    # Tidsstämplade filer och kontrollfilerna är egna igen
    from diarium.infomentor import _las_xlsx
    _las_xlsx(ny.data("Diarieförteckning.xlsx"), blad="Handlingar")
    assert ny.data("LÄS MIG FÖRST.pdf")[:4] == b"%PDF"
    manifest_rader = ny.data("Kontroll/MANIFEST.sha256").decode().splitlines()
    assert manifest_rader and all(hashlib.sha256(ny.data(rad.split("  ", 1)[1])).hexdigest() == rad.split("  ", 1)[0]
                                  for rad in manifest_rader)
    dm.conn.execute("SELECT 1 FROM diariemapp_fil WHERE sokvag = 'Kontroll/MANIFEST.sha256' AND status = 'OK'").fetchone()
    # Nästa körning skriver ingenting
    ny.anrop.clear()
    assert diariemapp.synka(dm.conn, dm.store, ny)["klar"]
    assert ny.skrivningar == []


# 16
def test_gravsten_samma_fil_tillbaka_tas_bort_igen(dm):
    from diarium import service
    lage(dm.conn, "pa")
    synka(dm)
    s = fil_for(dm, 3)
    data = dm.mal.data(s)
    service.makulera(dm.conn, 3, "FEL_FIL", "Fel fil registrerades av misstag", store=dm.store)
    synka(dm)
    assert s not in dm.mal.filer
    dm.mal.lagg(s, data)  # filservern återställs från en säkerhetskopia
    diariemapp.kontroll(dm.conn, dm.store, dm.mal)
    assert s not in dm.mal.filer and s in dm.mal.purgade
    dm.mal.lagg(s, b"en annan fil")  # något annat på samma plats rörs inte
    diariemapp.kontroll(dm.conn, dm.store, dm.mal)
    assert dm.mal.data(s) == b"en annan fil"


def test_nattens_kontroll_stickprov_och_senaste_kontroll(dm):
    lage(dm.conn, "pa")
    synka(dm)
    s = fil_for(dm, 3)
    data, etag = dm.mal.filer[s]
    dm.mal.filer[s] = (b"bytt innehall med samma etag", etag)  # som en trasig disk: etag stämmer, byte inte
    diariemapp.STICKPROV, gammal = 1000, diariemapp.STICKPROV
    try:
        diariemapp.kontroll(dm.conn, dm.store, dm.mal)
    finally:
        diariemapp.STICKPROV = gammal
    assert manifest(dm)[s]["status"] == "KONFLIKT"
    txt = dm.mal.data("Kontroll/Senaste kontroll.txt").decode()
    assert "1 att se över" in txt and "/" not in txt.split("\n", 1)[1].replace("–", "")
    assert diariemapp.status(dm.conn)["kontroll"]


def test_schema_tick_intervall_och_natt(dm, monkeypatch):
    from datetime import datetime, timezone
    lage(dm.conn, "pa")
    startade = []
    monkeypatch.setattr(diariemapp, "starta", lambda fn, *a, **k: startade.append(fn.__name__))
    monkeypatch.setattr(diariemapp, "_SENASTE_START", None)
    nu = datetime(2027, 1, 5, 10, 0, tzinfo=timezone.utc)
    assert diariemapp.schema_tick(dm.db, dm.store, nu=nu) == "kontroll"  # ingen kontroll gjord än
    with dm.conn:
        dm.conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('diariemapp_kontroll', '2027-01-05T01:31:00Z')")
    assert diariemapp.schema_tick(dm.db, dm.store, nu=nu) == "synka"
    monkeypatch.setattr(diariemapp, "_SENASTE_START", nu)
    from datetime import timedelta
    assert diariemapp.schema_tick(dm.db, dm.store, nu=nu + timedelta(minutes=3)) is None
    assert diariemapp.schema_tick(dm.db, dm.store, nu=nu + timedelta(minutes=5)) == "synka"
    # nästa natt, efter 02:30 Stockholm
    assert diariemapp.schema_tick(dm.db, dm.store, nu=datetime(2027, 1, 6, 1, 35, tzinfo=timezone.utc)) == "kontroll"
    assert startade == ["kontroll", "synka", "synka", "kontroll"]


def test_las_mig_forst_visar_tiden_for_andringen_inte_for_korningen(dm):
    from datetime import datetime, timedelta, timezone
    lage(dm.conn, "pa")
    t0 = datetime(2027, 1, 5, 9, 0, tzinfo=timezone.utc)
    synka(dm, nu=t0)
    assert "Senast ändrad: 2027-01-05 10:00" in dm.mal.data("LÄS MIG FÖRST.md").decode()
    synka(dm, nu=t0 + timedelta(hours=2))
    assert "Senast ändrad: 2027-01-05 10:00" in dm.mal.data("LÄS MIG FÖRST.md").decode()


def test_manuellt_efter_pa_skriver_en_sista_las_mig(dm):
    lage(dm.conn, "pa")
    synka(dm)
    lage(dm.conn, "manuell")
    with dm.conn:
        dm.conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('diariemapp_lage_sedan', '2027-01-05T09:00:00Z')")
    dm.mal.anrop.clear()
    assert diariemapp.skriv_las_mig(dm.conn, dm.store, dm.mal)
    assert {s for _, s in dm.mal.skrivningar} == {"LÄS MIG FÖRST.md", "LÄS MIG FÖRST.pdf"}
    assert "Läge: Manuellt sedan 2027-01-05 10:00" in dm.mal.data("LÄS MIG FÖRST.md").decode()


def test_saknad_fil_i_filforradet_stoppar_korningen_och_tar_inte_bort_mappen(dm):
    """Om en fil saknas i filförrådet får mappens kopia inte tas bort (granskningen 2026-12-17 H1)."""
    lage(dm.conn, "pa")
    synka(dm)
    s = fil_for(dm, 4)
    sha = manifest(dm)[s]["sha256"]
    fore = dm.mal.data(s)
    os.remove(dm.store.path(sha))
    dm.mal.anrop.clear()
    dm.mal.purgade.clear()
    res = synka(dm)
    assert "fel" in res and "filförrådet" in res["fel"]
    assert diariemapp.status(dm.conn)["fel"] == res["fel"]
    assert dm.mal.data(s) == fore and manifest(dm)[s]["status"] == "OK"
    assert ("DELETE", s) not in dm.mal.anrop and s not in dm.mal.purgade


def test_saknad_fil_for_styrdokument_stoppar_korningen(dm):
    lage(dm.conn, "pa")
    synka(dm)
    s = next((s for s, r in manifest(dm).items() if r["nyckel"].startswith("styrdokument:")), None)
    if s is None:
        pytest.skip("seedningen har inget gällande styrdokument med fil")
    sha = manifest(dm)[s]["sha256"]
    os.remove(dm.store.path(sha))
    res = synka(dm)
    assert "fel" in res and "filförrådet" in res["fel"]
    assert s in dm.mal.filer


def test_laget_lases_om_fore_varje_skrivning(dm, monkeypatch):
    """På→Manuellt mitt i en körning stoppar alla senare skrivningar (granskningen 2026-12-17 H2)."""
    lage(dm.conn, "pa")
    original = dm.mal.put
    puts = []

    def put_och_manuell(sokvag, *a, **k):
        etag = original(sokvag, *a, **k)
        puts.append(sokvag)
        lage(dm.conn, "manuell")
        return etag

    monkeypatch.setattr(dm.mal, "put", put_och_manuell)
    res = synka(dm)
    assert not res["klar"] and len(puts) == 1
    assert diariemapp.status(dm.conn)["senast"] is None
    assert len([a for a in dm.mal.anrop if a[0] == "PUT"]) == 1


def test_laget_manuell_mitt_i_korningen_stoppar_borttagning(dm, monkeypatch):
    from diarium import service
    lage(dm.conn, "pa")
    synka(dm)
    s = fil_for(dm, 4)
    service.makulera(dm.conn, 4, "FEL_FIL", "Fel fil registrerades av misstag", store=dm.store)
    original = diariemapp.onskat_trad

    def onskat_och_manuell(*a, **k):
        D, antal = original(*a, **k)
        lage(dm.conn, "manuell")
        return D, antal

    monkeypatch.setattr(diariemapp, "onskat_trad", onskat_och_manuell)
    dm.mal.anrop.clear()
    res = synka(dm)
    assert not res["klar"] and s in dm.mal.filer
    assert not [a for a in dm.mal.anrop if a[0] in ("PUT", "MOVE", "DELETE", "MKCOL")]
