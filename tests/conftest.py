import atexit
import os
import shutil
import sys
import tempfile

_DELAD_ROT = tempfile.mkdtemp(prefix=f"pytest-delad-rot-{os.getpid()}-")
atexit.register(shutil.rmtree, _DELAD_ROT, ignore_errors=True)

os.environ["DIARIUM_SCHEMA"] = "0"  # schemat i webbservern startar aldrig i testerna
os.environ["DIARIUM_DEMO_INLAMNING"] = _DELAD_ROT  # egen rot per testkörning så parallella pytest-körningar inte krockar
os.environ["DIARIUM_JOBB_SYNKRONT"] = "1"  # jobb som startas från webbsidan körs klart innan svaret (bara i testerna)

sys.path.insert(0, os.path.dirname(__file__))  # så att "import seed_demo" hittar samma fil som testerna importerar

import pytest


@pytest.fixture(scope="session")
def seedmall(tmp_path_factory):
    """En färdigseedad demodatabas, skapad en gång för hela körningen.

    Testerna som vill ha en egen databas kopierar mallen (seed_kopia) i stället för att köra
    seed() igen: seed() tar ~0,6 s, kopieringen ~0,005 s. Mallen ligger i sessionens tmp-katalog
    och rörs inte av testerna.
    """
    katalog = tmp_path_factory.mktemp("seedmall")
    from seed_demo import seed
    seed(str(katalog))
    return str(katalog)


@pytest.fixture(autouse=True)
def _nollstall_inloggningssparr():
    """Spärren mot gissade koder finns i minnet. Varje test börjar utan tidigare fel."""
    from diarium.auth import SPARR
    SPARR._fel.clear()
    yield



@pytest.fixture(autouse=True)
def _ingen_riktig_sprakmodell_for_planen(monkeypatch):
    """Informationshanteringsplanen frågar språkmodellen i bakgrunden. I testerna svarar en påhittad modell direkt,
    så att ingen test väntar på eller belastar den riktiga. Tester som vill något annat byter själva ihp.LLM."""
    from diarium import ihp

    def fejk(system, prompt, schema):
        if "foljer_lagen" in schema.get("properties", {}):
            return {"foljer_lagen": True, "brister": [], "fragor": []}
        import json
        plan = json.loads(prompt.split("Planen:\n", 1)[1])
        return {"plan": plan, "andringar": "Inget ändrat.", "fragor": []}
    monkeypatch.setattr(ihp, "LLM", fejk)
    yield



@pytest.fixture(autouse=True)
def _ingen_riktig_lagtext(monkeypatch):
    """Lagwikins kontroll hämtar lagtext från riksdagen.se och EU. I testerna hämtas inget från nätet: texten är
    baslinjen (oförändrad) och språkmodellen är påhittad. Tester som vill något annat byter själva."""
    from diarium import lagkallor
    monkeypatch.setattr(lagkallor, "HAMTA", lambda url: next(
        (lagkallor.baslinje(k) or "" for k, v in lagkallor.KALLOR.items() if v["url"] == url), ""))
    monkeypatch.setattr(lagkallor, "FRAGA", lambda q: [])  # ingen konsoliderad version: grundakten
    monkeypatch.setattr(lagkallor, "LLM", lambda s, p: {"text": p.split("Sidan:\n", 1)[1].split("\n\nÄndrade paragrafer", 1)[0],
                                                         "sammanfattning": "Inget ändrat."})
    yield


@pytest.fixture(autouse=True)
def _ingen_libreoffice_i_testerna(monkeypatch):
    """PDF-kopian av ett kontorsdokument görs med LibreOffice i drift. I testerna skrivs texten ut i stället (snabbt).
    test_pdfkopia_libreoffice prövar LibreOffice på riktigt."""
    from diarium import pdfkopia
    if not hasattr(pdfkopia, "_kontor_riktig"):
        pdfkopia._kontor_riktig = pdfkopia._kontor_till_pdf
    monkeypatch.setattr(pdfkopia, "_kontor_till_pdf", lambda data, namn: None)


@pytest.fixture(autouse=True)
def _ingen_riktig_sekretesskontroll(monkeypatch):
    """AI-stödets kontroll av en människas sekretessändring (2026-10-08) anropar aldrig den riktiga modellen i testerna."""
    from diarium import agent

    async def fejk(handling_text, fore, efter, skal, sekretess_text, llm=None):
        return {"instammer": True, "kommentar": "Ändringen stämmer med sekretesskatalogen."}
    monkeypatch.setattr(agent, "granska_sekretessandring", fejk)


@pytest.fixture
def klagomal_ai(monkeypatch):
    """AI-stödet som kontrollerar klagomålets text innan huvudmannen ser den (klagomal.anonymisera, användaren
    2026-11-12): det svarar, och hittar inget mer att ta bort. Utan det väntar texten, och underlaget till styrelsen går
    inte att skapa. tests/test_klagomal_anonymt.py har sitt eget AI-stöd och prövar också när det inte svarar."""
    from diarium import agent

    async def ask_llm(prompt, system, schema, tank=False):
        return {"strangar": []} if "strangar" in (schema or {}).get("properties", {}) else {}
    monkeypatch.setattr(agent, "ask_llm", ask_llm)
