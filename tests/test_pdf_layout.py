"""PDF av markdown (pdf_fran_markdown): avsnitt och block bryts inte mitt itu när de ryms på en sida,
och en rubrik lämnas aldrig ensam sist på en sida. Underskriftsblocket i styrelsens beslut ska sitta ihop."""
import re

import pymupdf as fitz
import pytest
from bs4 import BeautifulSoup

from diarium.service import pdf_fran_markdown
from test_delegation import _avregistrera, _utkast  # noqa: F401
from test_ui_flows import env  # noqa: F401
from test_begaran_ko import _klient, _id

UNDERSKRIFT = """## Underskrift av styrelsen
Ort och datum: ______________________________

______________________________
Ordförande

______________________________
Ledamot

## Så registreras beslutet
Skanna det underskrivna beslutet."""
RUBRIKER = ("Lagstöd", "Underskrift av styrelsen", "Så registreras beslutet", "Bakgrund")


def _sidor(pdf):
    return [p.get_text() for p in fitz.open(stream=pdf)]


def _sida_med(sidor, text):
    return [i for i, t in enumerate(sidor) if text in t]


def _kolla_underskrift(sidor):
    assert _sida_med(sidor, "Ordförande") == _sida_med(sidor, "Ledamot") == _sida_med(sidor, "Ort och datum") \
        and len(_sida_med(sidor, "Ordförande")) == 1, "underskriftsblocket ska sitta ihop på en sida"
    assert all(t.strip() for t in sidor), "ingen tom sida"


def _inga_rubriker_sist(sidor, rubriker=RUBRIKER):
    for t in sidor:
        rader = [r for r in t.strip().split("\n") if r and "Kontrollkod " not in r]  # sidfoten räknas inte
        assert rader[-1] not in rubriker


def _text(antal):
    stycken = "\n\n".join(f"Stycke {i} " + "ord " * 12 for i in range(antal))
    return f"# Titel\n\n{stycken}\n\n## Lagstöd\n" + "lagtext " * 30 + f"\n\n{UNDERSKRIFT}\n"


def test_underskriften_delas_aldrig_oavsett_var_sidbrytningen_hamnar():
    flyttad = 0
    for antal in range(0, 60):  # ett steg i taget flyttar sidbrytningen genom hela underskriftsblocket
        sidor = _sidor(pdf_fran_markdown(_text(antal)))
        _kolla_underskrift(sidor)
        _inga_rubriker_sist(sidor)
        flyttad += _sida_med(sidor, "Underskrift av styrelsen")[0] > _sida_med(sidor, "Lagstöd")[0]
    assert flyttad, "testet ska ha en text där underskriften flyttas till nästa sida"


def test_avsnittet_flyttas_hela_till_ny_sida():
    sidor = _sidor(pdf_fran_markdown(_text(22)))
    assert len(sidor) == 2 and "Underskrift av styrelsen" not in sidor[0] and "Ordförande" in sidor[1]
    assert sidor[1].lstrip().startswith("Underskrift av styrelsen"), "rubriken överst på sidan, inget kvar på föregående"


def test_ratt_text_bara_en_sida_ar_oforandrad():
    sidor = _sidor(pdf_fran_markdown(_text(3)))
    assert len(sidor) == 1 and sidor[0].lstrip().startswith("Titel") and "Ledamot" in sidor[0]


def test_rubrik_hamnar_inte_ensam_sist_i_ett_langt_avsnitt():
    for antal in range(0, 40):  # avsnittet är längre än en sida
        text = "# Titel\n\n" + "\n\n".join(f"Intro {i} " + "ord " * 12 for i in range(antal)) \
            + "\n\n## Bakgrund\n" + "\n\n".join(f"Stycke {i} " + "ord " * 80 for i in range(12))
        sidor = _sidor(pdf_fran_markdown(text))
        _inga_rubriker_sist(sidor, ("Bakgrund",))
        assert sidor[0].lstrip().startswith("Titel") and all(t.strip() for t in sidor)


def test_block_som_ryms_pa_en_sida_delas_inte():
    langt = "Delas " + "ord " * 300  # ca en halv sida
    flyttat = False
    for antal in range(0, 30):
        text = "# Titel\n\n" + "\n\n".join(f"Fyll {i} " + "ord " * 12 for i in range(antal)) + f"\n\n{langt}"
        sidor = _sidor(pdf_fran_markdown(text))
        sida = _sida_med(sidor, "Delas")
        assert len(sida) == 1 and sidor[sida[0]].split("Delas", 1)[1].count("ord") == 300, "blocket ligger helt på en sida"
        flyttat |= sida[0] == 1
    assert flyttat


def test_block_langre_an_en_sida_delas_fortfarande_och_ingen_sida_blir_tom():
    sidor = _sidor(pdf_fran_markdown("# Titel\n\nFyll\n\n" + "ord " * 1500))
    assert len(sidor) >= 2 and all(t.strip() for t in sidor) and sum(t.count("ord") for t in sidor) == 1500


def _sida_kontroll(pdf):
    sidor = _sidor(pdf)
    _kolla_underskrift(sidor)
    _inga_rubriker_sist(sidor, RUBRIKER + ("Beslut", "Villkor", "Personer som får besluta", "Underskrift av personerna som får besluta"))


def test_delegationsbeslutet_har_underskriften_ihop(env):
    client, db = env
    rita = _klient(client, "ADMIN")
    # Många personer gör avsnitten längre och flyttar sidbrytningen.
    for roller in (("BESLUTSFATTARE",), ("BESLUTSFATTARE", "ADMIN")):
        did = _utkast(rita, [_id(db, r) for r in roller]).json()["id"]
        pdf = rita.get(f"/api/delegation/{did}/pdf")
        assert pdf.status_code == 200
        _sida_kontroll(pdf.content)


def test_aterkallelsebeslutet_har_underskriften_ihop(env):
    client, db = env
    rita = _klient(client, "ADMIN")
    did = _avregistrera(rita, _id(db, "BESLUTSFATTARE")).json()["id"]
    pdf = rita.get(f"/api/delegation/aterkallelse/{did}/pdf")
    assert pdf.status_code == 200
    _sida_kontroll(pdf.content)


def test_sidfot_pa_varje_sida_och_aldrig_over_brodtexten():
    fot = "Beslutet · Kontrollkod D7-ABC123"
    for antal in (0, 5, 30, 60, 90):
        pdf = pdf_fran_markdown(_text(antal), sidfot=fot)
        doc = fitz.open(stream=pdf)
        for i, sida in enumerate(doc, 1):
            assert f"{fot} · Sida {i} av {len(doc)}" in " ".join(sida.get_text().split())
            ord_ = sida.get_text("words")
            nere = [w for w in ord_ if w[1] > 790]
            kropp = [w for w in ord_ if w[1] <= 790]
            assert nere and kropp and max(w[3] for w in kropp) < min(w[1] for w in nere)
        sidor = _sidor(pdf)
        _kolla_underskrift(sidor)
        _inga_rubriker_sist(sidor)
    assert len(doc) > 1


def test_utan_sidfot_ar_allt_som_forut():
    text = _text(30)
    assert all("Sida" not in t and "Kontrollkod" not in t for t in _sidor(pdf_fran_markdown(text)))
    assert pdf_fran_markdown(text) == pdf_fran_markdown(text), "samma text ger samma bytes"


def test_langt_stycke_tar_inte_orimligt_lang_tid_och_ingen_text_tappas():
    """fill_textbox bryter rader i en tid som växer snabbt med textens längd. Ett stycke på 10 000 tecken tog 1,4 s (och 4 s
    när varje block också mättes för att hållas ihop); ett på 20 000 tecken 12 s. Nu mäts och läggs bara så mycket ut som
    ryms på en sida åt gången. Gränsen är generös, så testet bara fångar att tiden växer snabbt igen."""
    import time
    text = "# Svar\n\n" + ("lorem ipsum dolor sit amet " * 400)[:10000]
    t = time.perf_counter()
    pdf = pdf_fran_markdown(text, sidfot="Svar · Kontrollkod D1-ABCDEF")
    forlopp = time.perf_counter() - t
    sidor = _sidor(pdf)
    assert forlopp < 3, f"{forlopp:.1f} s för 10 000 tecken"
    assert len(sidor) >= 3 and all(t.strip() for t in sidor)
    assert sum(t.count("lorem") for t in sidor) == text.count("lorem"), "ingen text tappas mellan sidorna"
    for p in fitz.open(stream=pdf):
        assert max(b[3] for b in p.get_text("blocks") if "Sida" not in b[4]) <= 842 - 60 - 10 + 8, "brödtexten når inte sidfoten"


def _tabellrader(pdf):
    """Alla rader i de ritade tabellerna, sida för sida, med texten i varje cell."""
    return [[" ".join((c or "").split()) for c in rad] for p in fitz.open(stream=pdf) for t in p.find_tables() for rad in t.extract()]


def _over_sidfoten(pdf):
    return all(max(b[3] for b in p.get_text("blocks") if "Sida" not in b[4]) <= 842 - 60 - 10 + 8 for p in fitz.open(stream=pdf))


def test_tabell_ritas_som_tabell():
    pdf = pdf_fran_markdown("""# Titel

Text före.

| Nr | Risk | Åtgärder |
|---|---|---|
| 1 | Fel person ser en handling | Roller; varje visning loggas |
| 2 | En kopia stjäls | Kopian är krypterad |

Text efter.""")
    assert _tabellrader(pdf) == [["Nr", "Risk", "Åtgärder"],
                                 ["1", "Fel person ser en handling", "Roller; varje visning loggas"],
                                 ["2", "En kopia stjäls", "Kopian är krypterad"]]
    text = "".join(_sidor(pdf))
    assert "|" not in text and "---" not in text
    assert text.index("Text före") < text.index("Risk") < text.index("krypterad") < text.index("Text efter")


def test_tabell_utan_rubriker_far_ingen_tom_rubrikrad():
    pdf = pdf_fran_markdown("| | |\n|---|---|\n| Huvudman | Exempelskolan |\n| Kommun | Grannby |")
    assert _tabellrader(pdf) == [["Huvudman", "Exempelskolan"], ["Kommun", "Grannby"]]


def test_lodstreck_utan_tabell_ar_vanlig_text():
    assert "Telefon 08-123 | e-post a@skolan.example" in _sidor(pdf_fran_markdown("Telefon 08-123 | e-post a@skolan.example\nHälsningar"))[0]


def test_lang_tabell_delas_mellan_raderna_med_rubrikraden_pa_varje_sida():
    rader = "\n".join(f"| R{i}. | {f'o{i}x ' * 40}| Låg |" for i in range(40))
    pdf = pdf_fran_markdown(f"# Titel\n\nInledning.\n\n| Nr | Risk | Efter |\n|---|---|---|\n{rader}", sidfot="Dok · Kontrollkod X")
    sidor = _sidor(pdf)
    assert len(sidor) > 1 and all("Risk" in t and "Efter" in t for t in sidor)
    for i in range(40):
        pa = [t for t in sidor if f"R{i}." in t.split()]
        assert len(pa) == 1 and pa[0].split().count(f"o{i}x") == 40, "raden ligger hel på en sida"
    assert _over_sidfoten(pdf)


def test_ord_som_inte_ryms_bredvid_varandra_delas_i_stallet_for_att_rinna_ut():
    pdf = pdf_fran_markdown("| A | B |\n|---|---|\n" + f"| {'x' * 90} | {'y' * 90} |")
    sida = fitz.open(stream=pdf)[0]
    assert max(w[2] for w in sida.get_text("words")) <= sida.rect.width - 60
    assert [len("".join(c.split())) for c in _tabellrader(pdf)[1]] == [90, 90]


def test_tabellrad_langre_an_en_sida_delas_och_ingen_text_tappas():
    pdf = pdf_fran_markdown(f"# Titel\n\n| Nr | Risk |\n|---|---|\n| 1 | {'lorem ' * 3000}|\n| 2 | Sist |", sidfot="Dok · Kontrollkod X")
    sidor = _sidor(pdf)
    assert sum(t.split().count("lorem") for t in sidor) == 3000 and "Sist" in sidor[-1] and _over_sidfoten(pdf)


def test_konsekvensbedomningen_som_styrelsen_skriver_under_har_riktiga_tabeller(env):
    client, db = env
    rita = _klient(client, "ADMIN")
    sida = BeautifulSoup(rita.get("/installningar/styrdokument/konsekvensbedomning").text, "html.parser")
    text = re.sub(r"\{\{\s*\w+\s*\}\}", "ifyllt", sida.find("textarea", attrs={"name": "text"}).text)
    r = rita.post("/api/styrdokument/konsekvensbedomning/utkast", data={"text": text},
                  headers={"X-CSRF": rita.cookies.get("csrf", "")})
    assert r.status_code == 200, r.text
    pdf = rita.get(f"/api/styrdokument/{r.json()['id']}/pdf").content
    risker = [rad for rad in _tabellrader(pdf) if len(rad) == 6 and rad[0].isdigit()]
    assert [int(rad[0]) for rad in risker] == list(range(1, 15)) and all(all(rad) for rad in risker)
    allt = "".join(_sidor(pdf))
    assert "|" not in allt and "efterforskningsförbudet" in allt, "inga lodstreck, och långa ord delas inte"
    assert "Utan åtgärder\när risken" not in allt, "mallens radbrytningar mitt i en mening följer inte med"
    assert "Ort och datum: ______________________________\n______________________________\nOrdförande\n" in allt


def test_styrdokumentens_stycken_hanger_ihop_som_pa_webbsidan():
    from diarium.styrdokument import _hela_stycken
    text = ("# Rubrik\nEn mening som\nfortsätter här.\n\n- Punkt ett\n  fortsätter\n  - Underpunkt\n1. Första\n2. Andra\n   raden\na) Ett\nb) Två\n"
            "| A | B |\n|---|---|\n| 1 | 2 |\n\nMed två mellanslag  \nblir det en ny rad.\n---\nSlut")
    assert _hela_stycken(text) == (
        "# Rubrik\nEn mening som fortsätter här.\n\n- Punkt ett fortsätter\n  - Underpunkt\n1. Första\n2. Andra raden\na) Ett\nb) Två\n"
        "| A | B |\n|---|---|\n| 1 | 2 |\n\nMed två mellanslag  \nblir det en ny rad.\n---\nSlut")
