"""Sex beslut från UX-svepet (docs/plan/2026-11-13_sex_beslut.md)."""
from bs4 import BeautifulSoup

from test_ui_flows import env, logga_in  # noqa: F401


def _cid(client):
    return {"X-CSRF": client.cookies.get("csrf", "")}


# ---------------------------------------------------------------- S4: förklaring i stället för tyst omdirigering

def test_s4_eht_och_huvudman_far_en_forklaring_pa_andras_sidor(env):
    client, db = env
    for roll, start, text in (("EHT", "/eht", "Elevhälsoteamet arbetar i Elevärenden"),
                              ("HUVUDMAN", "/huvudman", "Huvudmannen arbetar på sin egen sida")):
        logga_in(client, roll)
        # Startsidan leder fortfarande till rollens egen startsida.
        r = client.get("/", follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == start, roll
        for vag in ("/sok", "/installningar", "/kalendarium"):
            r = client.get(vag, follow_redirects=False, headers={"accept": "text/html"})
            assert r.status_code == 403, (roll, vag, r.status_code)
            soup = BeautifulSoup(r.text, "html.parser")
            assert text in soup.get_text(" ", strip=True), (roll, vag)
            assert soup.find("a", href="/"), (roll, vag)
        # API-anrop: 403 som förut.
        assert client.get("/api/sok?q=x").status_code in (403, 404), roll
    # Negativt: registratorn ser sidorna som vanligt.
    logga_in(client, "ADMIN")
    assert client.get("/sok").status_code == 200


# ---------------------------------------------------------------- S1: rektorn skriver planen mot kränkande behandling

def _h(client):
    return {"HX-Request": "true", "X-CSRF": client.cookies.get("csrf", "")}


def test_s1_rektorn_skriver_och_registrerar_planen(env):
    client, db = env
    from test_ui_flows import rader
    logga_in(client, "BESLUTSFATTARE")
    # Idag: planen saknas, och rektorn har en punkt som leder till sidan där den skrivs.
    s = BeautifulSoup(client.get("/").text, "html.parser")
    punkt = s.find(id="att-gora").find("a", href="/installningar/styrdokument/plan_krankande")
    assert punkt and "plan mot kränkande behandling" in punkt.get_text(" ").lower(), s.find(id="att-gora")
    # Sidan för planen säger var den skrivs, inte "Fråga rektorn".
    s = BeautifulSoup(client.get("/plan-mot-krankande-behandling").text, "html.parser")
    assert "Fråga rektorn" not in s.get_text() and s.find("a", href="/installningar/styrdokument/plan_krankande")
    # Sidan där planen skrivs.
    r = client.get("/installningar/styrdokument/plan_krankande")
    assert r.status_code == 200, r.status_code
    s = BeautifulSoup(r.text, "html.parser")
    assert s.select_one("#sd-text") and s.find("a", href="/plan-mot-krankande-behandling")
    text = "# Plan mot kränkande behandling\n\nVi förebygger kränkningar med rastvakter och samtal i klasserna."
    r = client.post("/api/styrdokument/plan_krankande/utkast", data={"text": text}, headers=_h(client))
    assert r.status_code == 200, r.text
    sid = r.json()["id"]
    s = BeautifulSoup(client.get("/installningar/styrdokument/plan_krankande").text, "html.parser")
    assert s.select_one(f"#underskrift a[href='/api/styrdokument/{sid}/pdf']")
    assert client.get(f"/api/styrdokument/{sid}/pdf").status_code == 200
    r = client.post(f"/api/styrdokument/{sid}/underskriven", files={"file": ("plan.jpg", b"\xff\xd8plan", "image/jpeg")},
                    data={"bekraftar": "1"}, headers={"X-CSRF": client.cookies.get("csrf", "")})
    assert r.status_code == 200, r.text
    s = BeautifulSoup(client.get("/plan-mot-krankande-behandling").text, "html.parser")
    assert "rastvakter" in s.find(id="plan").get_text()
    # Planen gäller: punkten på Idag är borta.
    s = BeautifulSoup(client.get("/").text, "html.parser")
    assert not s.find(id="att-gora") or not s.find(id="att-gora").find("a", href="/installningar/styrdokument/plan_krankande")
    # Audit-raden har inga namn.
    assert "Bo" not in (rader(db, "SELECT group_concat(COALESCE(orsak, ''), ' ') FROM audit_logg WHERE tabell = 'styrdokument'") or "")


def test_s1_rektorn_far_bara_planen(env):
    client, db = env
    logga_in(client, "BESLUTSFATTARE")
    assert client.get("/installningar/styrdokument/beslut_gallring").status_code == 403
    assert client.get("/installningar/styrdokument").status_code == 403
    r = client.post("/api/styrdokument/rutin_begaran/utkast", data={"text": "# Rutin\n\nText."}, headers=_h(client))
    assert r.status_code == 403
    # Ett utkast av ett annat dokument (registratorns) kan rektorn inte ladda ner, registrera eller ta bort.
    logga_in(client, "ADMIN")
    sid = client.post("/api/styrdokument/rutin_begaran/utkast", data={"text": "# Rutin\n\nText."}, headers=_h(client)).json()["id"]
    logga_in(client, "BESLUTSFATTARE")
    assert client.get(f"/api/styrdokument/{sid}/pdf").status_code == 403
    assert client.post(f"/api/styrdokument/{sid}/ta-bort", headers=_h(client)).status_code == 403
    # Revisorn och elevhälsan skriver inte planen.
    for roll in ("REVISOR", "EHT"):
        logga_in(client, roll)
        assert client.get("/installningar/styrdokument/plan_krankande", follow_redirects=False).status_code == 403, roll
        r = client.post("/api/styrdokument/plan_krankande/utkast", data={"text": "# P\n\nx"}, headers=_h(client))
        assert r.status_code == 403, roll
        s = BeautifulSoup(client.get("/plan-mot-krankande-behandling").text, "html.parser")
        assert not s.find("a", href="/installningar/styrdokument/plan_krankande"), roll


# ---------------------------------------------------------------- S2: GDPR-begäran i diarieutdraget

def test_s2_diarieutdraget_visar_inte_vem_som_begar_ut_sina_personuppgifter(env):
    client, db = env
    logga_in(client, "ADMIN")
    r = client.get("/diarieutdrag.csv")
    assert r.status_code == 200
    rader = [x.split(";") for x in r.text.lstrip("\ufeff").splitlines()]
    gdpr = [x for x in rader if "registerutdrag enligt GDPR" in x[-1]]
    assert gdpr, rader[:3]
    for x in gdpr:
        assert x[4] == "[sekretess]" and x[5] == "[sekretess]", x
    assert "Anders Berg" not in r.text and "anders.berg" not in r.text
    # Andra handlingar visar avsändaren som förut (negativt test: maskningen gäller bara GDPR-ärenden).
    assert any(x[4] not in ("", "[sekretess]") for x in rader[1:] if "GDPR" not in x[-1])
    # Diarieutdraget som läggs i en begäran följer samma regel.
    from diarium.service import diarieutdrag_bygg
    import sqlite3
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    text, _ids = diarieutdrag_bygg(c)
    c.close()
    assert "Anders Berg" not in text and "[sekretess]" in text
    # Registratorns egen sökexport (sok.csv) visar namnet: den är intern.
    assert "Anders Berg" in client.get("/sok.csv").text


# ---------------------------------------------------------------- S3: klagomålet i steg

import pytest  # noqa: E402


@pytest.mark.usefixtures("klagomal_ai")
def test_s3_klagomalet_gar_i_steg_och_avslutas_forst_nar_det_ar_besvarat(env):
    from test_klagomal import _klagomal
    client, db = env
    logga_in(client, "ADMIN")
    aid = _klagomal(client)
    steg = lambda s, **d: client.post(f"/api/klagomal/{aid}/steg", data={"steg": s, **d}, headers=_cid(client))  # noqa: E731
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    # Bara nästa steg har huvudknappen.
    knappar = s.select(".klagomal-knappar button")
    huvud = [b.get_text(strip=True) for b in knappar if "sekundar" not in (b.get("class") or [])]
    assert huvud == ["Klaganden har fått kvittot"], huvud
    # Beslutet är ett senare steg: stängt, med vilket steg som kommer före.
    beslut = s.select_one("#klagomal-beslut-steg")
    assert beslut is not None and beslut.name == "details" and not beslut.has_attr("open")
    assert "Efter steg 7" in beslut.get_text(" ")
    # Avsluta går inte än: ingen knapp, och servern säger nej.
    avsluta = s.select_one("#avsluta")
    assert not avsluta.select("button") and "när styrelsen har beslutat" in avsluta.get_text(" ")
    r = client.post(f"/api/arenden/{aid}/avsluta", data={"anteckning": "Klart."}, headers=_cid(client))
    assert r.status_code == 409 and "beslutat" in r.json()["detail"]
    # Rektorns tur: frågorna står först och öppna, med knappen som säger att yttrandet är klart.
    assert client.post(f"/api/klagomal/{aid}/fraga", data={"text": "Vilken undervisningstid gäller?"},
                       headers=_cid(client)).status_code == 200
    assert steg("begar_yttrande", yttrande_senast="2027-12-01").status_code == 200
    logga_in(client, "BESLUTSFATTARE")
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    kort = s.select("#klagomal > details, #klagomal > section")
    assert kort and kort[0].get("id") == "klagomal-fragor" and kort[0].has_attr("open"), [k.get("id") for k in kort]
    assert "Yttrandet är klart" in kort[0].get_text(" ")
    assert "Yttrandet är klart" not in s.select_one(".klagomal-knappar").get_text(" ") if s.select_one(".klagomal-knappar") else True
    assert steg("yttrande").status_code == 200
    logga_in(client, "ADMIN")
    assert steg("underlag").status_code == 200
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    assert s.select_one("#klagomal-beslut-steg").has_attr("open")  # nu är det beslutets tur
    assert steg("beslut", beslut_typ="INGA_BRISTER").status_code == 200
    r = client.post(f"/api/arenden/{aid}/avsluta", data={"anteckning": "Klart."}, headers=_cid(client))
    assert r.status_code == 409 and "beskedet" in r.json()["detail"]
    assert steg("aterkoppling").status_code == 200
    s = BeautifulSoup(client.get(f"/arenden/{aid}").text, "html.parser")
    assert s.select_one("#avsluta button")
    r = client.post(f"/api/arenden/{aid}/avsluta", data={"anteckning": "Klart."}, headers=_cid(client))
    assert r.status_code == 200, r.text
