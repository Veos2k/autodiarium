"""Diariemappen: den manuella diarieförteckningen och inläsningen av det som förts in för hand (03-spec §11, §14 punkt 17)."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_diariemapp import dm, lage, manifest  # noqa: E402,F401
from test_ui_flows import env  # noqa: E402,F401

from diarium import diariemapp  # noqa: E402
from diarium.service import pdf_fran_markdown  # noqa: E402

MALL = diariemapp.MALL
NY_MAPP = "Ärenden/2027/M-2027-001 Nytt ärende om lokaler"


def sysadmin(conn):
    return dict(conn.execute("SELECT id, namn FROM anvandare WHERE roll = 'SYSADMIN' ORDER BY id LIMIT 1").fetchone())


def rad(m, datum="2027-01-05", riktning="Inkommen", kanal="Brev med post", avs="Fastighetsbolaget", arende="",
        fil="", beskr="Brev om lokaler"):
    return {"Diarienummer": m, "Datum": datum, "Riktning": riktning, "Kanal": kanal, "Avsändare": avs, "Mottagare": "",
            "Beskrivning": beskr, "Ärendenummer": arende, "Sekretess (lagrum)": "", "Handlingstyp": "Inkommande brev",
            "Fil": fil, "Registrerad av": "Rita", "Registrerad": "2027-01-05", "Inläst som": ""}


def lagg_hand(d):
    """Två veckor för hand: ett nytt ärende, en handling i ett befintligt ärende, en utan fil, en med två filer,
    en med fel datum och en som redan finns i diariet."""
    befintlig_mapp = next(s for s in d.mal.mappar if s.startswith("Ärenden/2026/2026-0005 "))
    dubblett = d.store.read(d.conn.execute("SELECT sha256 FROM fil WHERE handling_id = 3 AND roll = 'ORIGINAL'").fetchone()[0])
    filer = {
        f"{NY_MAPP}/M-2027-0001 2027-01-05 Brev om lokaler.pdf": pdf_fran_markdown("# Brev\n\nOm lokalerna."),
        f"{befintlig_mapp}M-2027-0002 2027-01-06 Svar.pdf": pdf_fran_markdown("# Svar\n\nVi har tagit emot."),
        "Ärenden/2027/M-2027-0004 2027-01-08 A.pdf": pdf_fran_markdown("# A"),
        "Ärenden/2027/M-2027-0004 2027-01-08 B.pdf": pdf_fran_markdown("# B"),
        "Ärenden/2027/M-2027-0005 2027-01-09 Fel datum.pdf": pdf_fran_markdown("# Fel datum"),
        f"{NY_MAPP}/M-2027-0006 2027-01-10 Dubblett.eml": dubblett,
    }
    for s, data in filer.items():
        d.mal.lagg(s, data)
    forteckning = {"Handlingar": [
        {"Diarienummer": "", "Datum": "2027-01-05", "Beskrivning": "Manuell diarieföring startad", "Registrerad av": "Rita"},
        rad("M-2027-0001", arende="M-2027-001"),
        rad("M-2027-0002", datum="46393", riktning="Upprättad", kanal="", avs="", arende="2026-0005",
            fil=f"{befintlig_mapp}M-2027-0002 2027-01-06 Svar.pdf", beskr="Svar till vårdnadshavare"),
        rad("M-2027-0003", datum="2027-01-07", kanal="Telefon", avs="Vårdnadshavare", beskr="Samtal om skolskjuts"),
        rad("M-2027-0004", datum="2027-01-08"),
        rad("M-2027-0005", datum="8 jan"),
        rad("M-2027-0006", datum="2027-01-10", arende="M-2027-001"),
    ], "Ärenden": [{"Ärendenummer": "M-2027-001", "Rubrik": "Nytt ärende om lokaler", "Sort": "Allmän",
                    "Öppnat": "2027-01-05", "Registrerad av": "Rita"}]}
    d.mal.lagg(MALL, diariemapp.skriv_forteckning(forteckning))
    return filer


def handling(conn, m):
    return conn.execute("SELECT * FROM handling WHERE kalla_ref = ?", (f"manuell:{m}",)).fetchone()


def test_mallen_skrivs_en_gang_och_skrivs_aldrig_over(dm):
    lage(dm.conn, "pa")
    diariemapp.synka(dm.conn, dm.store, dm.mal)
    f = diariemapp.las_forteckning(dm.mal.data(MALL))
    assert f == {"Handlingar": [], "Ärenden": []}
    from diarium.infomentor import _las_xlsx
    assert _las_xlsx(dm.mal.data(MALL), blad="Handlingar")[0] == diariemapp.HANDLING_KOLUMNER
    assert MALL not in manifest(dm)  # personalens fil: följs inte
    egen = diariemapp.skriv_forteckning({"Handlingar": [{"Diarienummer": "", "Beskrivning": "Manuell diarieföring startad"}]})
    dm.mal.lagg(MALL, egen)
    dm.mal.anrop.clear()
    diariemapp.synka(dm.conn, dm.store, dm.mal)
    assert dm.mal.data(MALL) == egen and dm.mal.skrivningar == []
    assert diariemapp.status(dm.conn)["varningar"] == [] and diariemapp.vakt_status(dm.conn) == "ok"


def test_inlasning_hela_vagen(dm):
    lage(dm.conn, "pa")
    diariemapp.synka(dm.conn, dm.store, dm.mal)
    lage(dm.conn, "manuell")
    filer = lagg_hand(dm)
    diariemapp.kontroll(dm.conn, dm.store, dm.mal)
    s = diariemapp.status(dm.conn)
    assert s["vantar"] >= 6 and diariemapp.vakt_status(dm.conn) == "manuell"
    lage(dm.conn, "pa")
    diariemapp.synka(dm.conn, dm.store, dm.mal)
    assert diariemapp.vakt_status(dm.conn) == "manuell"  # tills allt är inläst

    forhand = {r["m"]: r for r in diariemapp.forhandsvisning(dm.conn, dm.mal)}
    assert set(forhand) == {"M-2027-0001", "M-2027-0002", "M-2027-0003", "M-2027-0004", "M-2027-0005", "M-2027-0006"}
    assert forhand["M-2027-0003"]["fil"] is None and not forhand["M-2027-0003"]["problem"]
    assert "Flera filer" in forhand["M-2027-0004"]["problem"][0]
    assert "ÅÅÅÅ-MM-DD" in forhand["M-2027-0005"]["problem"][0]

    antal_fore = dm.conn.execute("SELECT COUNT(*) FROM handling").fetchone()[0]
    rapport = diariemapp.las_in(dm.conn, dm.store, dm.mal, sysadmin(dm.conn))
    assert [m for m, _ in rapport["lasta"]] == ["M-2027-0001", "M-2027-0002", "M-2027-0003"]
    assert [m for m, _ in rapport["fanns"]] == ["M-2027-0006"]
    assert {m for m, _ in rapport["problem"]} == {"M-2027-0004", "M-2027-0005"} and not rapport["klar"]
    assert dm.conn.execute("SELECT COUNT(*) FROM handling").fetchone()[0] == antal_fore + 3

    h1 = handling(dm.conn, "M-2027-0001")
    assert h1["riktning"] == "INKOMMEN" and h1["inkom_at"].startswith("2027-01-05") and h1["kanal"] == "BREV"
    assert h1["avsandare"] == "Fastighetsbolaget"
    assert "Registrerad för hand som M-2027-0001" in h1["inlamning"] and "Nytt ärende om lokaler" in h1["inlamning"]
    assert h1["arende_id"] is None and h1["granskad_av"] is None  # AI-stödet föreslår, registratorn granskar
    h2 = handling(dm.conn, "M-2027-0002")
    assert h2["riktning"] == "UPPRATTAD" and h2["upprattad_at"].startswith("2027-01-06")  # Excel-datum 46393
    h3 = handling(dm.conn, "M-2027-0003")
    f3 = dm.conn.execute("SELECT mime FROM fil WHERE handling_id = ? AND roll = 'ORIGINAL'", (h3["id"],)).fetchone()
    assert f3["mime"] == "application/pdf" and h3["kanal"] == "TELEFON"
    # Filerna är borta först när de finns i diariet; de med problem ligger kvar
    for s in filer:
        borta = "M-2027-0001" in s or "M-2027-0002" in s or "M-2027-0006" in s
        assert (s not in dm.mal.filer) == borta, s
        if borta:
            sha = __import__("hashlib").sha256(filer[s]).hexdigest()
            assert dm.conn.execute("SELECT 1 FROM fil WHERE sha256 = ?", (sha,)).fetchone()
    # Förteckningen är märkt
    f = diariemapp.las_forteckning(dm.mal.data(MALL))
    inlast = {r["Diarienummer"]: r["Inläst som"] for r in f["Handlingar"]}
    assert inlast["M-2027-0001"].startswith("inläst som 2026-0000-") or inlast["M-2027-0001"].startswith("inläst som 20")
    assert inlast["M-2027-0006"].startswith("fanns redan som 2026-0000-00003")
    assert inlast["M-2027-0004"] == "" and inlast[""] == ""
    # Loggen: en rad med M-numren, inga namn
    import json
    logg = json.loads(dm.conn.execute("SELECT efter FROM audit_logg WHERE tabell = 'diariemapp' AND atgard = 'IMPORT' "
                                      "ORDER BY id DESC").fetchone()[0])
    assert logg["inlasta"] == ["M-2027-0001", "M-2027-0002", "M-2027-0003"] and "Fastighetsbolaget" not in str(logg)

    # Samma inläsning igen: inget nytt och inga skrivningar (L5)
    dm.mal.anrop.clear()
    rapport2 = diariemapp.las_in(dm.conn, dm.store, dm.mal, sysadmin(dm.conn))
    assert rapport2["lasta"] == [] and dm.conn.execute("SELECT COUNT(*) FROM handling").fetchone()[0] == antal_fore + 3
    assert dm.mal.skrivningar == []

    # Personalen rättar de två raderna: allt läses in, förteckningen registreras och flyttas till Kontroll/
    del dm.mal.filer["Ärenden/2027/M-2027-0004 2027-01-08 B.pdf"]
    f["Handlingar"][5]["Datum"] = "2027-01-09"
    dm.mal.lagg(MALL, diariemapp.skriv_forteckning(f))
    rapport3 = diariemapp.las_in(dm.conn, dm.store, dm.mal, sysadmin(dm.conn))
    assert [m for m, _ in rapport3["lasta"]] == ["M-2027-0004", "M-2027-0005"] and rapport3["klar"], rapport3
    assert MALL not in dm.mal.filer
    arkiv = [s for s in dm.mal.filer if s.startswith("Kontroll/Manuell diarieförteckning ")]
    assert arkiv == ["Kontroll/Manuell diarieförteckning 2027-01-05–2027-01-10.xlsx"]
    assert dm.conn.execute("SELECT COUNT(*) FROM handling WHERE riktning = 'UPPRATTAD' AND id IN "
                           "(SELECT handling_id FROM fil WHERE ursprungsnamn LIKE 'Manuell diarieförteckning%')").fetchone()[0] == 1
    assert not [m for m in dm.mal.mappar if "M-2027-001 " in m]  # den tomma handgjorda mappen är borta
    diariemapp.synka(dm.conn, dm.store, dm.mal)
    assert diariemapp.las_forteckning(dm.mal.data(MALL)) == {"Handlingar": [], "Ärenden": []}  # ny mall
    assert diariemapp.status(dm.conn)["varningar"] == [] and diariemapp.vakt_status(dm.conn) == "ok"
    # Arenden-bladet märktes
    a = diariemapp.las_forteckning(dm.mal.data(arkiv[0]))["Ärenden"][0]
    assert a["Inläst som"] == "handlingarna är inlästa"


def test_forteckningen_andras_samtidigt_inget_tas_bort(dm, monkeypatch):
    lage(dm.conn, "pa")
    diariemapp.synka(dm.conn, dm.store, dm.mal)
    filer = lagg_hand(dm)
    put = dm.mal.put

    def put_med_konflikt(sokvag, *a, **k):
        if sokvag == MALL:
            raise diariemapp.Konflikt("någon sparade")
        return put(sokvag, *a, **k)
    monkeypatch.setattr(dm.mal, "put", put_med_konflikt)
    rapport = diariemapp.las_in(dm.conn, dm.store, dm.mal, sysadmin(dm.conn))
    assert "Försök igen" in rapport["fel"]
    assert all(s in dm.mal.filer for s in filer)
    monkeypatch.setattr(dm.mal, "put", put)
    antal = dm.conn.execute("SELECT COUNT(*) FROM handling").fetchone()[0]
    rapport = diariemapp.las_in(dm.conn, dm.store, dm.mal, sysadmin(dm.conn))
    assert len(rapport["lasta"]) == 3 and dm.conn.execute("SELECT COUNT(*) FROM handling").fetchone()[0] == antal


def test_inlasning_retar_borttagning_efter_otillganglig(dm, monkeypatch):
    """En fil som inte kunde tas bort sparas och tas bort vid nästa inläsning; rapporten försvinner inte (H4)."""
    lage(dm.conn, "pa")
    diariemapp.synka(dm.conn, dm.store, dm.mal)
    filer = lagg_hand(dm)
    mal_fil = next(s for s in filer if "M-2027-0001" in s)
    original = dm.mal.delete

    def delete_med_fel(sokvag, if_match=None):
        if sokvag == mal_fil:
            raise diariemapp.Otillganglig("Filservern svarar inte (ConnectError).")
        return original(sokvag, if_match=if_match)

    monkeypatch.setattr(dm.mal, "delete", delete_med_fel)
    rapport = diariemapp.las_in(dm.conn, dm.store, dm.mal, sysadmin(dm.conn))
    assert "M-2027-0001" in [m for m, _ in rapport["lasta"]]
    assert not rapport.get("fel")
    assert any(m == "M-2027-0001" and "kunde inte tas bort" in t for m, t in rapport["problem"])
    assert mal_fil in dm.mal.filer
    vantar = json.loads(dm.conn.execute("SELECT varde FROM installning WHERE nyckel = 'diariemapp_ta_bort'").fetchone()[0])
    assert [p["sokvag"] for p in vantar] == [mal_fil]
    monkeypatch.setattr(dm.mal, "delete", original)
    rapport2 = diariemapp.las_in(dm.conn, dm.store, dm.mal, sysadmin(dm.conn))
    assert mal_fil not in dm.mal.filer
    assert dm.conn.execute("SELECT 1 FROM installning WHERE nyckel = 'diariemapp_ta_bort'").fetchone() is None
    assert not rapport2.get("fel")


def test_trasig_forteckning_wedgar_inte_synken_och_ger_tydligt_fel(dm):
    lage(dm.conn, "pa")
    diariemapp.synka(dm.conn, dm.store, dm.mal)
    dm.mal.lagg(MALL, b"inte en xlsx-fil")
    res = diariemapp.synka(dm.conn, dm.store, dm.mal)
    assert res["klar"] and diariemapp.status(dm.conn)["vantar"] >= 1
    with pytest.raises(ValueError) as fel:
        diariemapp.las_forteckning(b"inte en xlsx-fil")
    assert "inte att läsa" in str(fel.value)
    rapport = diariemapp.las_in(dm.conn, dm.store, dm.mal, sysadmin(dm.conn))
    assert "inte att läsa" in rapport["fel"] and not rapport["lasta"]


def test_arende_rad_utan_handlingar_star_kvar_som_vantande(dm):
    """En handgjord ärenderad med M-nummer men utan handlingar får inte stängas som 'inga handlingar' (L4)."""
    lage(dm.conn, "pa")
    diariemapp.synka(dm.conn, dm.store, dm.mal)
    f = {"Handlingar": [], "Ärenden": [{"Ärendenummer": "M-2027-001", "Rubrik": "Nytt ärende", "Sort": "Allmän",
                                        "Öppnat": "2027-01-05", "Registrerad av": "Rita"}]}
    dm.mal.lagg(MALL, diariemapp.skriv_forteckning(f))
    diariemapp.synka(dm.conn, dm.store, dm.mal)
    assert diariemapp.status(dm.conn)["vantar"] == 1
    rapport = diariemapp.las_in(dm.conn, dm.store, dm.mal, sysadmin(dm.conn))
    assert not rapport["lasta"] and not rapport["klar"]
    kvar = diariemapp.las_forteckning(dm.mal.data(MALL))["Ärenden"][0]
    assert not kvar.get("Inläst som")


def test_arkivering_skapar_kontroll_och_unikt_namn(dm):
    """Förteckningen kan flyttas även när Kontroll/ saknas, och en andra likadan får ett eget namn (L6)."""
    lage(dm.conn, "manuell")
    for i, m in enumerate(("M-2027-0001", "M-2027-0002"), 1):
        s = f"Ärenden/2027/M-2027-00{i} Nytt/M-2027-000{i} 2027-01-05 Brev.pdf"
        dm.mal.lagg(s, pdf_fran_markdown(f"# Brev {i}"))
        r = rad(m, fil=s)
        dm.mal.lagg(MALL, diariemapp.skriv_forteckning({"Handlingar": [r], "Ärenden": []}))
        rapport = diariemapp.las_in(dm.conn, dm.store, dm.mal, sysadmin(dm.conn))
        assert rapport["klar"], rapport
        assert s not in dm.mal.filer
    arkiv = sorted(s for s in dm.mal.filer if s.startswith("Kontroll/Manuell diarieförteckning "))
    assert arkiv == ["Kontroll/Manuell diarieförteckning 2027-01-05–2027-01-05 (2).xlsx",
                     "Kontroll/Manuell diarieförteckning 2027-01-05–2027-01-05.xlsx"]


def test_inlasning_arkiverar_inte_forran_borttagningen_lyckats(dm, monkeypatch):
    """Väntar en borttagning får förteckningen stå kvar så att nästa inläsning kan prova igen (H4)."""
    lage(dm.conn, "manuell")
    s = "Ärenden/2027/M-2027-001 Nytt/M-2027-0001 2027-01-05 Brev.pdf"
    dm.mal.lagg(s, pdf_fran_markdown("# Brev"))
    dm.mal.lagg(MALL, diariemapp.skriv_forteckning({"Handlingar": [rad("M-2027-0001", fil=s)], "Ärenden": []}))
    original = dm.mal.delete

    def delete_med_fel(sokvag, if_match=None):
        raise diariemapp.Otillganglig("Filservern svarar inte (ConnectError).")

    monkeypatch.setattr(dm.mal, "delete", delete_med_fel)
    rapport = diariemapp.las_in(dm.conn, dm.store, dm.mal, sysadmin(dm.conn))
    assert not rapport["klar"] and MALL in dm.mal.filer and s in dm.mal.filer
    monkeypatch.setattr(dm.mal, "delete", original)
    rapport2 = diariemapp.las_in(dm.conn, dm.store, dm.mal, sysadmin(dm.conn))
    assert rapport2["klar"] and MALL not in dm.mal.filer and s not in dm.mal.filer
