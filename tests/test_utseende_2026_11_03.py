"""Rättningar av utseendet 2026-11-03 (användaren: "the backup folder fields should open the existing file/directory
picker", "make the powerpoint export template way better looking"). Via HTTP (AGENTS.md T1), med fel roll (T3)."""
import io
import json
import os
import re
import sys

from bs4 import BeautifulSoup
from pptx import Presentation
from pptx.enum.text import PP_ALIGN

sys.path.insert(0, os.path.dirname(__file__))
from test_elevarende_p0 import env, logga_in, skapa_elevarende  # noqa: E402,F401


def test_sakerhetskopians_mappfalt_oppnar_mappvaljaren(env):
    client, db = env
    logga_in(client, "SYSADMIN")
    r = client.get("/sakerhetskopia")
    assert r.status_code == 200
    s = BeautifulSoup(r.text, "html.parser")
    del_ = s.select_one("#backup-installningar")
    knappar = {b["data-valj-mapp"] for b in del_.select("button[data-valj-mapp]")}
    assert knappar == {"backup_mapp", "export_mapp"}
    for falt in knappar:
        assert del_.select_one(f".falt-med-knapp input#{falt}"), falt
    assert len(s.select("dialog#mappvaljare")) == 1, "samma dialog som på Inställningar, en gång"
    assert del_.select_one("input[type=time]#backup_tid"), "klockslaget byggs om till tt:mm av app.js"
    logga_in(client, "SYSADMIN")
    s = BeautifulSoup(client.get("/installningar").text, "html.parser")
    assert len(s.select("dialog#mappvaljare")) == 1
    logga_in(client, "ADMIN")
    r = client.get("/sakerhetskopia", follow_redirects=False)
    assert r.status_code in (303, 403) and "mappvaljare" not in r.text


def test_powerpoint_har_titelbild_sidnummer_och_snygga_tabeller(env):
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    r = client.get("/statistik/export?format=pptx&skala=manad")
    assert r.status_code == 200
    prs = Presentation(io.BytesIO(r.content))
    bilder = list(prs.slides)
    # Titelbilden har mörk bakgrund över hela bilden.
    bak = [sh for sh in bilder[0].shapes if sh.width == prs.slide_width and sh.height == prs.slide_height]
    assert bak and str(bak[0].fill.fore_color.rgb) == "1E3A8A"
    assert "Nyckeltal" in "".join(sh.text_frame.text for sh in bilder[1].shapes if sh.has_text_frame)
    for i, sl in enumerate(bilder[1:], start=2):
        texter = [sh.text_frame.text for sh in sl.shapes if sh.has_text_frame]
        assert str(i) in texter, f"sidnummer på bild {i}"
    tabeller = [sh.table for sl in bilder for sh in sl.shapes if sh.has_table]
    assert tabeller
    for t in tabeller:
        huvud = t.rows[0].cells[0]
        assert str(huvud.fill.fore_color.rgb) == "1D4ED8" and huvud.text_frame.paragraphs[0].runs[0].font.bold
        assert len(t.rows) <= 16, "högst 15 rader per bild"
        for rad in list(t.rows)[1:]:
            for j, c in enumerate(rad.cells):
                if j and re.fullmatch(r"\d+", c.text):
                    assert c.text_frame.paragraphs[0].alignment == PP_ALIGN.RIGHT, "tal står till höger"
    # P2-IMP-03 (T2): ADMIN får nu öppna diariets statistik; EHT/HUVUDMAN får 403.
    logga_in(client, "ADMIN")
    assert client.get("/statistik/export?format=pptx").status_code == 200
    logga_in(client, "HUVUDMAN")
    assert client.get("/statistik/export?format=pptx", follow_redirects=False).status_code in (303, 403)


def test_elevhalsans_perioder_skrivs_som_i_diariet(env):
    client, db = env
    logga_in(client, "EHT")
    skapa_elevarende(client, "KRANKNING")
    data = json.loads(client.get("/eht/statistik/export?format=json&skala=manad").content)
    forsta = [r[0] for d in data["delar"] for t in d["tabeller"] if t["kolumner"][0] == "Period" for r in t["rader"]]
    assert forsta, "tabellen per period finns"
    assert not [p for p in forsta if re.fullmatch(r"\d{4}-\d{2}", str(p))], forsta
    assert all(re.fullmatch(r"[a-zåäö]{3} \d{4}", str(p)) for p in forsta), forsta
    logga_in(client, "ADMIN")  # rektorn (BESLUTSFATTARE) får se elevhälsans statistik, registratorn inte
    assert client.get("/eht/statistik/export?format=json").status_code in (303, 403)


def test_arendet_i_eht_heter_arende_och_inte_elevarende(env):
    """Användaren 2026-11-03: sidan hette Elevärende. Den heter Ärende, som i diariet, och typen står i uppgifterna.
    Ändrat medvetet (användaren 2026-11-03, samma kväll): klagomål är diariets, så testet använder frånvaro;
    klagomålet testas i test_eht_inbjudan.py."""
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    aid = skapa_elevarende(client, "FRANVARO")
    r = client.get(f"/eht/arenden/{aid}")
    assert r.status_code == 200
    s = BeautifulSoup(r.text, "html.parser")
    nr = client.get(f"/api/arenden/{aid}").json()["arende_nr"]
    # Ändrat medvetet (beslut av användaren 2026-12-06, G52): fliken börjar alltid med Autodiarium, sedan sidans namn.
    assert s.title.get_text().startswith(f"Autodiarium - Ärende {nr}")
    assert s.select_one("h1").get_text(" ", strip=True) == f"Ärende {nr}"
    typ = s.select_one("dl.uppgifter")
    assert "Frånvaro" in typ.get_text(" ", strip=True)
    logga_in(client, "ADMIN")
    assert client.get(f"/eht/arenden/{aid}", follow_redirects=False).status_code in (303, 403)


def test_korta_falt_pa_sakerhetskopian_star_bredvid_varandra(env):
    """Användaren 2026-11-03: "Spara i antal dagar" och "Veckodag" var alldeles för breda; de står nu bredvid
    klockslaget."""
    client, db = env
    logga_in(client, "SYSADMIN")
    s = BeautifulSoup(client.get("/sakerhetskopia").text, "html.parser")
    rader = s.select("#backup-installningar .falt-rad")
    falt = [sorted(e["id"] for e in r.select("input, select")) for r in rader]
    assert falt == [["backup_dagar", "backup_tid"], ["provlas_dag", "provlas_tid"]]
    assert "kort-tal" in s.select_one("#backup_dagar")["class"]
    assert "kort-val" in s.select_one("#provlas_dag")["class"]
    hjalp = s.select_one("#backup_dagar")["aria-describedby"]
    assert s.select_one(f"#{hjalp}"), "förklaringen under raden hör till fältet"


def test_installningsrubrikerna_har_egna_runda_horn(env):
    """Användaren 2026-11-03 (två gånger): färgen vid hovring gick ut över rutans runda hörn på Inställningar.
    "border-radius: inherit" ger 0 på summary i Chromium (den ärver från details skuggträd), så värdet ska stå
    utskrivet. Webbläsaren testas inte här (AGENTS.md); regeln i stilmallen gör det."""
    client, db = env
    css = client.get("/static/app.css").text
    regler = re.findall(r"details\.installning > summary \{([^}]*)\}", css)
    radier = [m for r in regler for m in re.findall(r"border-radius:\s*([^;]+);", r)]
    assert radier and "inherit" not in radier and any("var(--radie" in v for v in radier), radier
