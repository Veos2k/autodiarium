"""Det anonyma elevärendet för huvudmannen och revisorn, i samma formspråk som resten av webbplatsen (U13 i
docs/plan/2026-11-14_utseende.md; användaren 2026-11-15: "very bland and mostly rows of text").

Fakta i rutor överst, resultatet först, skolans steg som en tidslinje, och varje steg i ett eget kort i stegets färg (F1):
korta svar i små rutor, långa svar som text, och numrerade rader (Samtal 1, Åtgärd 2) samlade i en ruta var."""
import os
import sys

from bs4 import BeautifulSoup

sys.path.insert(0, os.path.dirname(__file__))
from test_anonyma_elevarenden import _avslutat_elevarende, ai, html  # noqa: E402,F401
from test_elevarende_p0 import env, logga_in  # noqa: E402,F401
from conftest import godkann_anonym  # noqa: E402

LANG = ("Elev 4 berättade för kuratorn att en lärare skämtade om hennes resultat på provet inför klassen. Hon skämdes "
        "och vill inte gå på lektionerna.")
KOPIA = {
    "arende_nr": "2026-0012", "typ": "Kränkande behandling", "rubrik": "Kränkande behandling, åk 8, lektion",
    "inkom": "2026-11-12", "avslutad": "2026-11-12", "anmalan": [], "deltagare": ["1 elev", "1 personal"],
    "handlingar": 5, "avslut": "Utredningen visade att eleven blev kränkt av en lärare.",
    "steg": [
        {"titel": "Dokumentera vad som hände", "klar": "2026-11-12",
         "falt": [["När hände det?", "2026-10-03"], ["Var hände det?", "Klassrummet"], ["Vad har hänt?", LANG]]},
        {"titel": "Utred vad som har hänt", "klar": "2026-11-12",
         "falt": [["Samtal 1: Med vem", "Elev 4"], ["Samtal 1: Datum", "2026-10-04"], ["Samtal 1: Vad sades", LANG],
                  ["Samtal 2: Med vem", "Läraren"], ["Skolans bedömning", "Ja, eleven har blivit kränkt"]]},
        {"titel": "Uppgift", "klar": "2026-11-12", "falt": []},
        {"titel": "Uppgift", "klar": "2026-11-12", "falt": []},
    ]}


def test_visning_grupperar_falten_och_ger_stegen_farg():
    from diarium.eht_anonym import visning
    v = visning(KOPIA)
    steg = v["steg"]
    # Ändrat medvetet (U15, användaren 2026-11-15): uppgifter utan text står inte i tidslinjen ("2 uppgifter" sade
    # inget och var ingen länk) utan räknas i en kort rad under den.
    assert [s["titel"] for s in steg] == ["Dokumentera vad som hände", "Utred vad som har hänt"]
    assert [s["fas"] for s in steg] == ["in", "prova"], "F1: händelsen är Ta emot, utredningen Pröva"
    assert v["utan_text"] == {"antal": 2, "gjorda": 2}
    d0 = steg[0]["delar"]
    assert d0 == [{"rubrik": None, "korta": [("När hände det?", "2026-10-03"), ("Var hände det?", "Klassrummet")],
                   "langa": [("Vad har hänt?", LANG)]}]
    rubriker = [d["rubrik"] for d in steg[1]["delar"]]
    assert rubriker == ["Samtal 1", "Samtal 2", None]
    assert steg[1]["delar"][0]["korta"] == [("Med vem", "Elev 4"), ("Datum", "2026-10-04")]
    assert steg[1]["delar"][0]["langa"] == [("Vad sades", LANG)]


def test_sidan_har_rutor_tidslinje_och_kort_i_stegets_farg():
    """Mallen med en kopia som den i demon (ärende 2026-0012)."""
    from diarium.eht_anonym import visning
    from diarium.ui import render_template
    s = BeautifulSoup(render_template("elevarende_anonymt.html", {
        "active": "anonyma", "user": {"roll": "HUVUDMAN", "namn": "Hugo"}, "a": KOPIA, "v": visning(KOPIA),
        "personer": []}), "html.parser")
    fakta = s.select_one("#fakta")
    # Ändrat medvetet (U14, U15, användaren 2026-11-15): datumet för Avslutat står i etiketten för läget, och toppen är
    # tät: fakta på en rad, anonymiseringen en kort rad, ingen extra text i läget.
    assert fakta and {dt.get_text(strip=True) for dt in fakta.select("dt")} >= {"Inkom", "Handlingar"}
    lage = s.select_one("#arende-lage")
    assert "klar" in lage["class"] and lage.get_text(" ", strip=True) == "Avslutat 2026-11-12"
    assert len(s.select_one("#anonymt").get_text(" ", strip=True)) < 130
    main = s.select_one("main")
    ids = [x.get("id") for x in main.select("details[id]")]
    assert ids.index("anonymt-avslut") < ids.index("anonymt-steg"), "resultatet står först"
    # Resultat är grönt som Avslutat, inte grått (användaren 2026-11-15: grått läses som stelt).
    avslut = s.select_one("#anonymt-avslut")
    assert "resultat-ok" in avslut["class"] and "fas-klar" not in avslut["class"]
    linje = s.select("#anonymt-steg ol.steg-tidslinje > li")
    assert all(li.select_one(".visually-hidden").get_text() == "Gjort: " for li in linje), "skärmläsaren hör att steget är gjort"
    for dold in s.select("#anonymt-steg .visually-hidden"):
        dold.decompose()
    assert [li.select_one(".steg-text").get_text(" ", strip=True) for li in linje] == [
        "Dokumentera vad som hände", "Utred vad som har hänt"]
    assert [li.select_one("a")["href"] for li in linje] == ["#steg-1", "#steg-2"], "alla steg i tidslinjen är länkar"
    assert "2026-11-12" in linje[0].get_text()
    utan = s.select_one("#anonymt-utan-text").get_text(" ", strip=True)
    assert "2 uppgifter" in utan and "Alla är gjorda" in utan
    kort = s.select("details.anonymt-del")
    assert [k["id"] for k in kort] == ["steg-1", "steg-2"], "en uppgift utan text får inget eget kort"
    assert "fas-in" in kort[0]["class"] and "fas-prova" in kort[1]["class"]
    # Hopfällda som på ärendesidan; Resultat, Skolans steg och Dokumentera vad som hände är öppna (användaren).
    assert avslut.has_attr("open") and s.select_one("#anonymt-steg").has_attr("open")
    assert kort[0].has_attr("open") and not kort[1].has_attr("open")
    assert kort[1].select_one("summary .kort-om").get_text(strip=True) == "Gjort 2026-11-12"
    assert kort[0].select_one("dl.fakta-rad"), "korta svar i rutor"
    assert LANG in kort[0].select_one(".anonymt-text").get_text(" ", strip=True), "långa svar som text"
    grupper = kort[1].select(".anonymt-grupp")
    assert [g.select_one("h3").get_text(strip=True) for g in grupper] == ["Samtal 1", "Samtal 2"]


def test_huvudmannen_och_revisorn_ser_den_nya_sidan(env, ai):
    client, db = env
    aid, _ = _avslutat_elevarende(client, db)
    # Ändrat medvetet (säkerhetsgranskningen pass 03, punkt 34): kopian syns först när rektorn har godkänt den.
    godkann_anonym(db, aid)
    for roll in ("HUVUDMAN", "REVISOR"):
        client.cookies.clear()
        logga_in(client, roll)
        s = html(client, f"/elevarenden/{aid}")
        assert s.select_one("#fakta") and s.select_one("#anonymt-avslut"), roll
        assert "Vera" not in s.select_one("main").get_text(" "), roll
    # Negativt (T3): rektorn och elevhälsan ser inte den anonyma sidan.
    for roll in ("BESLUTSFATTARE", "EHT"):
        client.cookies.clear()
        logga_in(client, roll)
        assert client.get(f"/elevarenden/{aid}").status_code in (403, 404), roll


def test_gamla_kopior_far_den_nya_etiketten():
    """Kopior gjorda före 2026-11-15 har etiketten "Vem gör det". Sidan visar den nya, Ansvarig (ärende 2026-0012:
    rektorn stod som den som gjorde åtgärden när läraren bad om ursäkt). Kopian själv ändras inte."""
    from diarium.eht_anonym import visning
    kopia = {"steg": [{"titel": "Bestäm åtgärder", "klar": "2026-11-12",
                       "falt": [["Åtgärd 1: Beskriv (vid egen åtgärd)", "Läraren ber Elev 4 om ursäkt"],
                                ["Åtgärd 1: Vem gör det", "Rektorn"]]}]}
    korta = visning(kopia)["steg"][0]["delar"][0]["korta"]
    assert ("Ansvarig", "Rektorn") in korta and kopia["steg"][0]["falt"][1][0] == "Åtgärd 1: Vem gör det"
