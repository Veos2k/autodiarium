"""Tysta fel ska synas: fel som rör sekretess eller sökbarhet får inte försvinna.

Ett fel som rör sekretess eller sökbarhet ska antingen loggas i databasen
(logg(conn, "SYSTEM", "FEL", <tabell>, <rad_id>, orsak=...)) eller skrivas till stderr
(print(f"...", file=sys.stderr)) när ingen databas finns till hands. Ett fel ska fortfarande inte stoppa intaget.
"""
import asyncio
import sqlite3

import pytest

from diarium.db import init_db, verifiera_kedja
from diarium.store import Store
from diarium.intake import ingest
from diarium import intake, ocr, pdfkopia, service


@pytest.fixture
def env(tmp_path, monkeypatch):
    """En egen databas och ett eget filförråd (som i tests/test_ocr.py: ingen seed, inga HTTP-anrop)."""
    monkeypatch.setenv("DIARIUM_STORE", str(tmp_path / "obj"))
    conn = sqlite3.connect(str(tmp_path / "d.db"))
    conn.row_factory = sqlite3.Row
    init_db(conn)
    return conn, Store(str(tmp_path / "obj"))


def _trasig_pdfkopia(*a, **kw):
    raise RuntimeError("konverteringen gick inte att göra")


def _felrader(conn, handling_id):
    return conn.execute(
        "SELECT * FROM audit_logg WHERE atgard = 'FEL' AND tabell = 'handling' AND rad_id = ?",
        (str(handling_id),)).fetchall()


# --- 1. Intaget: PDF-kopian som krävs för maskning ---------------------------------------------

def test_pdfkopia_fel_loggas_pa_handlingen_och_intaget_stoppas_inte(env, monkeypatch):
    """intake.ingest: går PDF-kopian inte att göra ska det finnas en FEL-rad på handlingen, och handlingen
    ska finnas ändå (felet får inte stoppa intaget)."""
    conn, store = env
    monkeypatch.setattr(pdfkopia, "pdf_kopior_for_handling", _trasig_pdfkopia)

    hid = ingest(conn, store, "Texten i handlingen om ett ärende".encode("utf-8"),
                 "anteckning.txt", "text/plain")

    assert conn.execute("SELECT id FROM handling WHERE id = ?", (hid,)).fetchone() is not None, \
        "handlingen finns ändå"
    rader = _felrader(conn, hid)
    assert len(rader) == 1, "en FEL-rad på handlingen"
    rad = rader[0]
    assert rad["aktor_typ"] == "SYSTEM"
    assert rad["orsak"].startswith("PDF-kopian för maskning gick inte att göra: ")
    assert "RuntimeError" in rad["orsak"], "undantagets typ ska finnas i orsaken"
    assert len(rad["orsak"]) <= 200, "orsaken ska vara kort"
    assert "Texten i handlingen" not in rad["orsak"], "inget filinnehåll i orsaken"

    # Loggkedjan ska fortfarande hålla: den nya FEL-raden får inte bryta den.
    ok, brott = verifiera_kedja(conn)
    assert ok, f"loggkedjan är trasig: {brott}"


def test_orsaken_innehallar_bara_undantagets_typ(env, monkeypatch, capsys):
    """I loggens orsak står bara undantagets typ: meddelandet är fri text som kan innehålla ett namn, och revisorn
    läser och exporterar loggen (senior 2026-10-21). Hela meddelandet går till stderr."""
    conn, store = env

    def kastar_med_text(*a, **kw):
        raise ValueError("konverteringen gick inte")

    monkeypatch.setattr(pdfkopia, "pdf_kopior_for_handling", kastar_med_text)
    hid = ingest(conn, store, b"innehall", "a.txt", "text/plain")
    rad = _felrader(conn, hid)[0]
    assert rad["orsak"] == "PDF-kopian för maskning gick inte att göra: ValueError"
    assert "konverteringen gick inte" in capsys.readouterr().err, "hela meddelandet ska stå på stderr"
    assert "a.txt" not in rad["orsak"], "inget filnamn i orsaken"
    assert "innehall" not in rad["orsak"], "inget filinnehåll i orsaken"


# --- 2. Hämtaningen: samma fel i service.handling_hamta -----------------------------------------

def test_pdfkopia_fel_loggas_i_handling_hamta(env, monkeypatch):
    """service.handling_hamta gör PDF-kopia på äldre handlingar: går det inte ska det loggas på handlingen."""
    conn, store = env
    hid = ingest(conn, store, b"Text i handlingen", "anteckning.txt", "text/plain")
    assert _felrader(conn, hid) == [], "inget fel loggat innan"

    monkeypatch.setattr(pdfkopia, "pdf_kopior_for_handling", _trasig_pdfkopia)
    h = service.handling_hamta(conn, hid)

    assert h["id"] == hid, "hämtningen fungerar ändå"
    rader = _felrader(conn, hid)
    assert len(rader) == 1, "en FEL-rad på handlingen"
    assert rader[0]["orsak"].startswith("PDF-kopian för maskning gick inte att göra: ")
    assert "RuntimeError" in rader[0]["orsak"]
    assert len(rader[0]["orsak"]) <= 200


# --- 3. Agenten: sekretesskatalogen måste gå att läsa --------------------------------------------

class _TrasigSession:
    async def read_resource(self, uri):
        raise RuntimeError("katalogen gick inte att läsa")


class _TomSession:
    async def read_resource(self, uri):
        class Svar:
            contents = []
        return Svar()


class _FungerandeSession:
    async def read_resource(self, uri):
        class Svar:
            contents = [type("Innehall", (), {"text": "OSL 23:2 st.2"})()]
        return Svar()


def test_sekretesskatalog_som_inte_kan_lasas_gor_att_provningen_skippas(capsys, monkeypatch):
    """Katalogen gick inte att läsa: den nattliga sekretessprövningen ska inte köras den gången."""
    from diarium import agent

    anrop = []

    async def falsk_natt(call_tool, llm, sekretess_text="", kontroll_llm=None):
        anrop.append(sekretess_text)

    monkeypatch.setattr(agent, "sekretess_natt_once", falsk_natt)

    assert asyncio.run(agent._las_sekretesskatalog(_TrasigSession())) is None
    assert asyncio.run(agent.sekretess_natt_steg(_TrasigSession())) is False
    assert anrop == [], "sekretessprövningen körs inte när katalogen inte gick att läsa"

    fel = capsys.readouterr().err
    assert "sekretess_natt" in fel
    assert "gick inte att läsa" in fel
    assert "prövningen körs inte i natt" in fel


def test_tom_sekretesskatalog_gor_att_provningen_skippas(capsys, monkeypatch):
    """En tom katalog är inget bättre än ingen katalog: prövningen ska inte köras."""
    from diarium import agent

    anrop = []

    async def falsk_natt(call_tool, llm, sekretess_text="", kontroll_llm=None):
        anrop.append(sekretess_text)

    monkeypatch.setattr(agent, "sekretess_natt_once", falsk_natt)

    assert asyncio.run(agent._las_sekretesskatalog(_TomSession())) is None
    assert asyncio.run(agent.sekretess_natt_steg(_TomSession())) is False
    assert anrop == []

    fel = capsys.readouterr().err
    assert "sekretess_natt" in fel
    assert "tom" in fel


def test_lasing_katalog_gar_att_provningen_kors(monkeypatch):
    """När katalogen går att läsa körs prövningen som vanligt, med katalogens text."""
    from diarium import agent

    anrop = []

    async def falsk_natt(call_tool, llm, sekretess_text="", kontroll_llm=None):
        anrop.append(sekretess_text)

    monkeypatch.setattr(agent, "sekretess_natt_once", falsk_natt)

    assert asyncio.run(agent._las_sekretesskatalog(_FungerandeSession())) == "OSL 23:2 st.2"
    assert asyncio.run(agent.sekretess_natt_steg(_FungerandeSession())) is True
    assert anrop == ["OSL 23:2 st.2"]


# --- 4. Textutdragen i intake: fel ska skrivas till stderr ---------------------------------------

def test_textutdragsfel_skriver_till_stderr(capsys, monkeypatch):
    """filtext: går texten inte att läsa ska det stå på stderr, och returvärdet är som förut (tom text)."""
    def trasig_decode(data):
        raise RuntimeError("avkodningen gick inte")

    monkeypatch.setattr(intake, "_decode_text", trasig_decode)
    text = intake.filtext(b"<html>hej</html>", "text/html", "sida.html")

    assert text == "", "returvärdet är oförändrat"
    fel = capsys.readouterr().err
    assert "_html_text" in fel, "funktionens namn ska stå i raden"
    assert "RuntimeError" in fel
    assert "avkodningen gick inte" in fel


def test_ocr_trasig_fil_skriver_till_stderr(capsys, env):
    """ocr.vantande: en trasig bild hoppas över, men felet ska stå på stderr (annars ser den ut som en bild
    utan text)."""
    conn, store = env
    ingest(conn, store, b"not really a png", "trasig.png", "image/png")
    v = ocr.vantande(conn, store)

    assert v == [], "filen hoppas över"
    fel = capsys.readouterr().err
    assert "ocr:" in fel
    assert "hoppas över" in fel
