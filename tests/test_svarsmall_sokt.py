"""Gate (senior): svarsmallen säger var vi har sökt, och dataskyddsombudets namn och e-post (användaren 2026-10-01)."""
import json
import sqlite3


def test_sokta_system_samlar_diariet_sokord_intyg_och_notering():
    from diarium.ui import sokta_system_text
    b = {"ai_sokord": json.dumps(["Mikael Andersson", "vikarie"]), "sokord": json.dumps(["Vikarie", "f-9"]),
         "sokning_platser": json.dumps(["E-post", "Papper", "Unikum", "Intygat vid beslutet"]),
         "kontroll_notering": "Frågade rektorn\n"}
    # Ändrat medvetet (granskningen av utgående texter 2026-11-12): "diariet, både uppgifterna och dokumentens text"
    # blev en lista med kommatecken i en lista med kommatecken. Nu står det som förklaring inom parentes.
    assert sokta_system_text(b, "Arkivskåpet") == ("diariet (uppgifterna om handlingarna och texten i dem, sökord: Mikael Andersson, vikarie, f-9), e-post, papper, "
                                                  "Unikum, Frågade rektorn och Arkivskåpet")
    assert sokta_system_text({}) == "diariet (uppgifterna om handlingarna och texten i dem)"
    # Begäransidan har redan gjort om sökorden till listor (nattestet 2026-10-02: texten blev bara "diariet").
    assert sokta_system_text({"sokord": ["f-9"], "ai_sokord": ["Mikael Andersson"], "sokning_platser": ["Papper"]}) == \
        "diariet (uppgifterna om handlingarna och texten i dem, sökord: Mikael Andersson, f-9) och papper"
    assert sokta_system_text({"sokord": "inte json", "sokning_platser": None}) == "diariet (uppgifterna om handlingarna och texten i dem)"


def test_svarsmall_fyller_i_sokt_och_dso(tmp_path, monkeypatch):
    monkeypatch.setenv("DIARIUM_DB", str(tmp_path / "d.db"))
    from diarium.db import connect, init_db
    from diarium.ui import svarsmall
    c = connect(str(tmp_path / "d.db"))
    init_db(c)
    c.row_factory = sqlite3.Row
    b = {"sokande": "Anna", "ai_sokord": json.dumps(["Anna Lindström"]), "sokning_platser": json.dumps(["Lärplattform"])}
    text = svarsmall(c, "gdpr_inga_uppgifter", "2026-0009", b)
    # Ändrat medvetet (granskning av användaren 2026-11-12): sökorden står inte i det som går till personen. AI-stödets
    # sökord kan innehålla en elevs namn och klass. Platserna står kvar.
    assert "diariet (uppgifterna om handlingarna och texten i dem) och lärplattform" in text and "[skriv var" not in text
    assert "sökord" not in text and "Lindström" not in text
    assert "[dataskyddsombud, namn och e-post]" in text
    with c:
        c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('huvudman_dso', 'Dana Ombud')")
        c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('huvudman_dso_epost', 'dso@skolan.example')")
    assert "Kontakta vårt dataskyddsombud: Dana Ombud, dso@skolan.example." in svarsmall(c, "gdpr_kvittens", "2026-0009", b)
    with c:
        c.execute("UPDATE installning SET varde = 'Ombudet, gammal@skolan.example' WHERE nyckel = 'huvudman_dso'")
        c.execute("DELETE FROM installning WHERE nyckel = 'huvudman_dso_epost'")
    assert "dataskyddsombud: Ombudet, gammal@skolan.example." in svarsmall(c, "gdpr_kvittens", "2026-0009", b), "gamla uppgifter fungerar"
