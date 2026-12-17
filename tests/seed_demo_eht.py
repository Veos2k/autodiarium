"""Elevärenden i demon, gjorda med dagens arbetsgång (användaren 2026-10-25: "Du borde ta bort allt och fylla på med
relevanta handlingar i systemet. det är omgjort så mycket att det börjar bli besvärligt med gamla handlingar.").

Allt går via HTTP som en människa gör det (Eva Elevhälsa, Bo Beslutsfattare), så att reglerna i dag gäller: notiser bara
när lagen kräver det (skollagen 6 kap. 10 §), larm vid registreringen, ett ärende per elev, steget Anmäl till
huvudmannen bara när det behövs. Inget AI-anrop här: det som AI-stödet gör (sortera webbanmälan, föreslå utredningen,
anonymisera avslutade ärenden) gör demons agent när den är igång.

Personerna finns i skolregistret i seed_demo.py. Alla personer och händelser är påhittade.
Körs av seed_demo.py när demon återställs (inte i testerna).
"""
import os
import sys
from datetime import date, timedelta


def _dag(n):
    return (date.today() - timedelta(days=n)).isoformat()


def _ta_bort_gamla_kranknings_arendet(db):
    """Det gamla ärendet "Kränkande behandling – åk 4B" i diariet (från tiden innan elevärendena) tas bort ur demon,
    med sina två handlingar. En kränkning är ett elevärende nu. Bara i en nyss seedad demodatabas."""
    import sqlite3
    c = sqlite3.connect(db)
    c.execute("PRAGMA foreign_keys = ON")
    a = c.execute("SELECT id FROM arende WHERE rubrik = 'Kränkande behandling – åk 4B' AND typ = 'ARENDE'").fetchone()
    if not a:
        c.close()
        return 0
    aid = a[0]
    hids = [r[0] for r in c.execute("SELECT id FROM handling WHERE arende_id = ?", (aid,))]
    q = ",".join("?" * len(hids)) or "0"
    trigger = c.execute("SELECT sql FROM sqlite_master WHERE name = 'tg_fil_no_delete'").fetchone()
    with c:
        if trigger:
            c.execute("DROP TRIGGER tg_fil_no_delete")
        for tabell in [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]:
            kol = [r[1] for r in c.execute(f"PRAGMA table_info('{tabell}')")]
            if tabell in ("handling", "fil", "audit_logg") or tabell.startswith("fts_"):
                continue
            if "handling_id" in kol:
                c.execute(f"DELETE FROM {tabell} WHERE handling_id IN ({q})", hids)
        fids = [r[0] for r in c.execute(f"SELECT id FROM fil WHERE handling_id IN ({q})", hids)]
        fq = ",".join("?" * len(fids)) or "0"
        for tabell in [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]:
            for fk in c.execute(f"PRAGMA foreign_key_list('{tabell}')").fetchall():
                if fk[2] == "fil" and tabell != "fil":
                    c.execute(f"DELETE FROM {tabell} WHERE {fk[3]} IN ({fq})", fids)
        c.execute(f"DELETE FROM fil WHERE harledd_fran IN ({fq})", fids)
        c.execute(f"DELETE FROM fil WHERE handling_id IN ({q})", hids)
        c.execute(f"DELETE FROM fts_handling WHERE rowid IN ({q})", hids)
        c.execute(f"DELETE FROM handling WHERE id IN ({q})", hids)
        for tabell in [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]:
            kol = [r[1] for r in c.execute(f"PRAGMA table_info('{tabell}')")]
            if tabell != "audit_logg" and "arende_id" in kol and tabell != "handling":
                c.execute(f"DELETE FROM {tabell} WHERE arende_id = ?", (aid,))
        c.execute("DELETE FROM arende WHERE id = ?", (aid,))
        if trigger:
            c.execute(trigger[0])
    c.close()
    return len(hids)


class Demo:
    def __init__(self, katalog):
        os.environ["DIARIUM_DB"] = os.path.join(katalog, "d.db")
        os.environ["DIARIUM_STORE"] = os.path.join(katalog, "obj")
        os.environ["DIARIUM_DEMO"] = "1"
        os.environ["LOCAL_LLM_URL"] = "http://127.0.0.1:9"  # inget AI-anrop när demon seedas
        from fastapi.testclient import TestClient
        from diarium.api import app
        self.c = TestClient(app)
        from datetime import date, timedelta
        self.uppf_dag = (date.today() + timedelta(days=7)).isoformat()  # anmälarens uppföljning (2026-10-26)
        import sqlite3
        self.db = sqlite3.connect(os.environ["DIARIUM_DB"])

    def som(self, namn, kod):
        self.c.cookies.clear()
        r = self.c.post("/inlogg", data={"namn": namn, "token": kod}, follow_redirects=False)
        assert r.status_code == 303, r.text[:200]

    def post(self, url, data=None, ok=(200, 204)):
        r = self.c.post(url, data=data or {}, headers={"X-CSRF": self.c.cookies.get("csrf", "")})
        assert r.status_code in ok, (url, r.status_code, r.text[:300])
        return r

    def person(self, namn):
        return self.db.execute("SELECT id FROM person WHERE namn = ?", (namn,)).fetchone()[0]

    def nytt(self, typ, rubrik, **extra):
        return self.post("/api/arenden", {"typ": typ, "rubrik": rubrik, **extra}).json()["id"]

    def med(self, aid, namn, roll=None):
        """Personen ur skolregistret som deltagare. Returnerar deltagarens id."""
        r = self.post(f"/api/eht/arenden/{aid}/deltagare-person",
                      {"person_id": str(self.person(namn)), **({"roll": roll} if roll else {})})
        return r.json()["id"]

    def steg(self, aid, mall):
        self.db.commit()
        r = self.db.execute("SELECT id FROM arende_uppgift WHERE arende_id = ? AND mall = ? AND klar_at IS NULL "
                            "ORDER BY id", (aid, mall)).fetchone()
        return r[0] if r else None

    def gor(self, aid, mall, data):
        uid = self.steg(aid, mall)
        assert uid, (aid, mall)
        self.post(f"/api/eht/arenden/{aid}/uppgifter/{uid}", data)

    def atgarder_klara(self, aid):
        self.db.commit()
        for (uid,) in self.db.execute("SELECT id FROM arende_uppgift WHERE arende_id = ? AND mall IS NULL "
                                      "AND klar_at IS NULL", (aid,)).fetchall():
            self.post(f"/api/arenden/{aid}/uppgift/{uid}/klar")


EVA = ("Eva Elevhälsa", "eht-token")
BO = ("Bo Beslutsfattare", "beslutsfattare-token")


def fyll(katalog):
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
    borta = _ta_bort_gamla_kranknings_arendet(os.path.join(katalog, "d.db"))
    d = Demo(katalog)
    antal = 0

    # 1. Löst på plats (det vanligaste): läraren sa till direkt och pratade med eleverna. Ingen notis till rektorn,
    #    inget steg Anmäl till huvudmannen. Avslutat; demons agent anonymiserar det åt huvudmannen och revisorn.
    d.som(*EVA)
    aid = d.nytt("KRANKNING", "Kränkande behandling, åk 7, korridoren", allvar="Eleven upplever sig kränkt")
    gustav = d.med(aid, "Gustav Gran")
    nils = d.med(aid, "Nils Nordin", "PERSONAL")
    d.gor(aid, "INFORMERA_REKTOR", {
        "datum": _dag(12), "allvar": "Eleven upplever sig kränkt", "plats": "Korridoren", "former": ["Ord (verbalt)"],
        "inblandade": [str(gustav), str(nils)],
        "vad": "Gustav Gran och en klasskamrat bråkade om en plats vid skåpen före lektionen. Klasskamraten kallade "
               "Gustav ett öknamn. Gustav blev ledsen och gick in i klassrummet.",
        "direkt": "Nils Nordin (lärare) sa till eleverna direkt och pratade med dem var för sig efter lektionen."})
    d.gor(aid, "UTRED", {
        "samtal-0-med": "Gustav Gran", "samtal-0-datum": _dag(12), "samtal-0-satt": "Samtal",
        "samtal-0-text": "Nils Nordin pratade med Gustav efter lektionen. Gustav berättade att de bråkade om skåpet och "
                         "att han blev ledsen över öknamnet, men att det inte har hänt förut.",
        "samtal-1-med": "Klasskamraten", "samtal-1-datum": _dag(12), "samtal-1-satt": "Samtal",
        "samtal-1-text": "Klasskamraten sa att det var dumt sagt och bad Gustav om ursäkt. De kom överens om skåpen.",
        "plats": "Korridoren", "former": ["Ord (verbalt)"], "grund": "Nej, ingen diskrimineringsgrund",
        "vad": "Två elever bråkade om en plats vid skåpen. Den ena kallade Gustav ett öknamn. Läraren sa till direkt och "
               "pratade med båda efter lektionen. Klasskamraten bad om ursäkt.",
        "bedomning": "Nej, det var inte en kränkning",
        "motivering": "Det som talar för:\nGustav blev ledsen över öknamnet.\n\nDet som talar emot:\nDet var ett "
                      "enstaka bråk som löstes direkt. Båda säger att det inte har hänt förut.\n\nSkolans slutsats:\n"
                      "Läraren utredde händelsen direkt med samtal. Ingen ytterligare utredning behövs.",
        "vardnadshavare": "Ja"})
    # Det läraren gjorde direkt står som en åtgärd som redan är gjord (användaren 2026-10-26).
    d.gor(aid, "ATGARDER", {"atgarder-0-atgard": "Egen åtgärd", "atgarder-0-egen": "Tillsägelse och samtal med eleverna "
                            "direkt", "atgarder-0-vem": "Nils Nordin", "atgarder-0-gjord": "Redan gjord",
                            "atgarder-0-senast": _dag(12),
                            "inga": "Ingen ytterligare åtgärd behövs. Läraren sa till direkt och eleverna kom överens. "
                                    "Inget tyder på att det fortsätter."})
    d.gor(aid, "FOLJ_UPP", {"fungerar": "Ja, det har slutat", "eleven": "Gustav säger att det är bra nu och att de "
                            "har pratat som vanligt sedan dess.", "nasta": "Avsluta ärendet"})
    d.post(f"/api/arenden/{aid}/avsluta", {"anteckning": "Ett enstaka bråk som läraren löste direkt med samtal. Ingen "
                                                         "kränkning. Inga fler åtgärder behövdes."})
    antal += 1

    # 2. Upprepad kränkning: rektorn får en notis och ska anmäla till huvudmannen (väntar på Bo). Utredningen är nästa
    #    steg; demons AI-stöd föreslår den.
    aid = d.nytt("KRANKNING", "Kränkande behandling, åk 7, rasterna", allvar="Upprepad kränkning")
    vera = d.med(aid, "Vera Vaskadotter")
    d.med(aid, "Karin Vaskadotter", "VARDNADSHAVARE")
    maja = d.med(aid, "Maja Mentorsson", "PERSONAL")
    d.gor(aid, "INFORMERA_REKTOR", {
        "datum": _dag(3), "allvar": "Upprepad kränkning", "plats": "Skolgården", "former": ["Ord (verbalt)", "Utfrysning"],
        "inblandade": [str(vera), str(maja)],
        "vad": "Vera Vaskadotter berättade för mentorn Maja Mentorsson att några elever i klassen har kallat henne fula "
               "saker och inte låtit henne vara med på rasterna i ungefär två veckor. Vera säger att hon inte vill gå "
               "ut på rasten längre.",
        "direkt": "Maja Mentorsson pratade med Vera samma dag och ringde hennes mamma Karin Vaskadotter. Rastvakterna "
                  "har fått veta och håller extra koll på skolgården."})
    antal += 1

    # 3. Larm vid registreringen: allvarlig kränkning med våld. Rektorn och huvudmannen fick larmet; rektorn har
    #    anmält till huvudmannen.
    aid = d.nytt("KRANKNING", "Kränkande behandling, åk 8, omklädningsrummet", allvar="Allvarlig kränkning",
                 larm="Våld, hot eller brott")
    rasmus = d.med(aid, "Rasmus Rask")
    ola = d.med(aid, "Ola Idrott", "PERSONAL")
    d.gor(aid, "INFORMERA_REKTOR", {
        "datum": _dag(1), "allvar": "Allvarlig kränkning", "plats": "Omklädningsrummet",
        "former": ["Fysiskt (slag, sparkar, knuffar)", "Hot"], "inblandade": [str(rasmus), str(ola)],
        "vad": "Efter idrottslektionen blev Rasmus Rask slagen och hotad av två äldre elever i omklädningsrummet. "
               "Ola Idrott hörde bråk och gick in.",
        "direkt": "Ola Idrott skilde eleverna åt, stannade hos Rasmus och kontaktade skolsköterskan och rektorn. "
                  "Vårdnadshavarna ringdes samma dag."})
    d.som(*BO)
    d.post(f"/api/eht/arenden/{aid}/huvudman", data={"granskad": "1"})
    d.som(*EVA)
    antal += 1

    # 4. Kränkning från någon i personalen: hela vägen, med en åtgärd. Avslutat (anonymiseras av agenten).
    aid = d.nytt("KRANKNING", "Kränkande behandling, åk 8, lektion", allvar="Kränkning av någon i personalen")
    wilma = d.med(aid, "Wilma Wall")
    d.med(aid, "Karl Kurator", "PERSONAL")
    d.gor(aid, "INFORMERA_REKTOR", {
        "datum": _dag(40), "allvar": "Kränkning av någon i personalen", "plats": "Klassrummet",
        "former": ["Ord (verbalt)"], "inblandade": [str(wilma)],
        "vad": "Wilma Wall berättade för kuratorn att en lärare skämtade om hennes resultat på provet inför klassen. "
               "Hon skämdes och vill inte gå på lektionerna.",
        "direkt": "Kuratorn Karl Kurator pratade med Wilma samma dag och informerade rektorn."})
    d.som(*BO)
    d.post(f"/api/eht/arenden/{aid}/huvudman", data={"granskad": "1"})
    d.som(*EVA)
    d.gor(aid, "UTRED", {
        "samtal-0-med": "Wilma Wall", "samtal-0-datum": _dag(39), "samtal-0-satt": "Samtal",
        "samtal-0-text": "Wilma berättade vad läraren sa och att flera i klassen skrattade.",
        "samtal-1-med": "Läraren", "samtal-1-datum": _dag(38), "samtal-1-satt": "Möte",
        "samtal-1-text": "Rektorn och läraren gick igenom vad som hände. Läraren bekräftade skämtet och ska be Wilma om ursäkt.",
        "plats": "Klassrummet", "former": ["Ord (verbalt)"], "grund": "Nej, ingen diskrimineringsgrund",
        "vad": "En lärare skämtade om Wilmas provresultat inför klassen. Läraren bekräftar det.",
        "bedomning": "Ja, eleven har blivit kränkt",
        "motivering": "Det som talar för:\nWilma och läraren beskriver samma sak, och Wilma tog illa vid sig.\n\n"
                      "Det som talar emot:\nInget.\n\nSkolans slutsats:\nEleven har blivit kränkt av en lärare.",
        "vardnadshavare": "Ja"})
    d.gor(aid, "ATGARDER", {"atgarder-0-atgard": "Egen åtgärd", "atgarder-0-egen": "Läraren ber Wilma om ursäkt",
                            "atgarder-0-vem": "Rektorn", "atgarder-0-senast": _dag(30),
                            "atgarder-1-atgard": "Uppföljningssamtal med den utsatta eleven",
                            "atgarder-1-vem": "Karl Kurator", "atgarder-1-senast": _dag(20)})
    d.atgarder_klara(aid)
    d.gor(aid, "FOLJ_UPP", {"samtal-0-med": "Wilma Wall", "samtal-0-datum": _dag(15), "samtal-0-satt": "Samtal",
                            "samtal-0-text": "Wilma säger att läraren har bett om ursäkt och att det känns bättre.",
                            "fungerar": "Ja, det har slutat", "eleven": "Wilma går på lektionerna igen och säger att "
                            "det känns bra.", "nasta": "Avsluta ärendet"})
    d.post(f"/api/arenden/{aid}/avsluta", {"anteckning": "Utredningen visade att eleven blev kränkt av en lärare. "
                                                         "Läraren bad om ursäkt och kuratorn följde upp."})
    antal += 1

    # 5. Frånvaro: utredningen har börjat, rektorn ska anmäla det till huvudmannen (skollagen 7 kap. 19 a §).
    aid = d.nytt("FRANVARO", "Frånvaro, åk 8")
    d.med(aid, "Selma Sjö")
    d.gor(aid, "UTRED_FRANVARO", {
        "omfattning": "10–20 procent", "orsaker": ["Relationer med andra elever", "Hälsa"],
        "samtal-0-med": "Selma Sjö", "samtal-0-datum": _dag(4), "samtal-0-satt": "Samtal",
        "samtal-0-text": "Selma säger att hon har ont i magen på morgnarna och att det är jobbigt i gruppen på idrotten.",
        "plan": "Mentorn och skolsköterskan träffar Selma och hennes vårdnadshavare nästa vecka. Selma får byta grupp "
                "på idrotten under tiden."})
    antal += 1

    # 6. En anmälan på webben från personal som demons AI-stöd sorterar (/anmal): användarens exempel 2026-10-25.
    #    Från 2026-11-01 i två steg (länken i mejlet fångas, inget mejl skickas), och en enstaka kränkning som
    #    anmälaren hanterar själv (eht_vanlig).
    from anmal_hjalp import skicka_anmalan
    d.c.cookies.clear()
    r = skicka_anmalan(d.c, {"epost": "ola.idrott@exempelskolan.se", "lost": "Nej, det behöver följas upp", "uppfoljning": d.uppf_dag,
                                 "allvar": "ENSTAKA",
                                 "vad": "Kevin och Liv i 7B kastade mat i matsalen och levde om. Jag sa till dem att "
                                        "lugna ner sig, sätta sig och städa upp efter sig, och frågade vad som hänt. "
                                        "Kevin sa att Liv började, men Liv sa att Kevin kallade henne för miffo först. "
                                        "De städade upp och satte sig."})
    assert r.status_code == 200, r.text[:300]
    antal += 1
    # Demon: ta bort den enskilda frånvaroanmälan från Öppet diarium så inget barns feberanteckning syns publikt (P1-IMP-08).
    with d.db:
        d.db.execute(
            "UPDATE handling SET allman_status = 'RINGA_BETYDELSE' "
            "WHERE beskrivning LIKE 'Frånvaroanmälan%' AND allman_status = 'ALLMAN'"
        )
    d.db.close()
    _koppla_demo_begaran_3(katalog)
    return antal, borta


def _skannad_rapport(c, store):
    """En skannad pappershandling i demon: rastvaktens händelserapport om Elsa (bilden gjord med en bild-AI 2026-12-11,
    allt påhittat). Sidan har ingen text, så servern läser den med Tesseract när den maskas (skanning.py)."""
    from diarium import service as s
    from diarium.intake import ingest
    with open(os.path.join(os.path.dirname(__file__), "fixtures", "demo", "skannad_handelserapport.pdf"), "rb") as f:
        hid = ingest(c, store, f.read(), "skanner_2026-11-19.pdf", "application/pdf", kanal="SKANNER")
    s.klassa(c, hid, "inkommen_handling", "ALLMAN", "3.3", "UPPRATTAD", "2026-11-18", "Skolan", "",
             "Händelserapport från rasten – åk 4B", ["OSL 23:2 st.2"], [],
             "Rapporten beskriver en händelse mellan två elever med namn. Uppgifterna kan omfattas av sekretess "
             "enligt 23 kap. 2 § andra stycket OSL.", aktor=("AI", None))
    htyp = "Kränkande behandling och trakasserier – anmälan, utredning och åtgärder (6 kap. skollagen)"
    bev = s.berakna_bevaras_till(c, "3.3", "2026-11-18", htyp)
    with c:
        c.execute("UPDATE handling SET handlingstyp = ?, bevaras_till = ? WHERE id = ?", (htyp, bev, hid))
    s.tagg_satt(c, hid, ["rapport", "olycka-och-tillbud", "grundskola-4-6", "trygghet-och-studiero", "via-skanner"])
    return hid


def _koppla_demo_begaran_3(katalog):
    """Återkoppla demo-begäran 3 till en verklig kränkningsutredning från elevärendena, eftersom
    _ta_bort_gamla_kranknings_arendet tog bort den gamla PDF:en. Då har /beslut/3 ett riktigt
    underlag med maskningsförslag i demon."""
    import sqlite3
    from diarium import service as s
    from diarium.store import Store

    c = sqlite3.connect(os.path.join(katalog, "d.db"))
    c.row_factory = sqlite3.Row
    try:
        if not c.execute("SELECT 1 FROM begaran WHERE id = 3 AND status = 'NY'").fetchone():
            return
        if c.execute("SELECT COUNT(*) FROM begaran_handling WHERE begaran_id = 3").fetchone()[0]:
            return
        utr = c.execute(
            "SELECT h.id AS hid, f.id AS fid FROM handling h "
            "JOIN arende a ON a.id = h.arende_id "
            "JOIN fil f ON f.handling_id = h.id AND f.roll = 'ORIGINAL' AND f.mime = 'application/pdf' "
            "WHERE a.typ = 'KRANKNING' AND h.beskrivning LIKE '%Utredning%' "
            "ORDER BY h.id DESC LIMIT 1"
        ).fetchone()
        if not utr:
            return
        store = Store(os.path.join(katalog, "obj"))
        skannad = _skannad_rapport(c, store)
        s.begaran_foresla(c, 3, [{
            "handling_id": utr["hid"],
            "status": "DELVIS",
            "lagrum": "OSL 23:2 st.2",
            "motivering": "Utredningen innehåller personuppgifter om en elev och inblandade personer. "
                          "Personuppgifter som inte får lämnas ut maskas enligt 23 kap. 2 § andra stycket OSL.",
        }, {
            "handling_id": skannad,
            "status": "DELVIS",
            "lagrum": "OSL 23:2 st.2",
            "motivering": "Rapporten gäller Elsa. Den andra elevens namn maskas enligt 23 kap. 2 § andra stycket OSL. "
                          "Sidan är skannad: texten är maskinläst och kan vara fel, så läs sidan innan du godkänner.",
        }])
        s.maskning_foresla(c, utr["fid"], [{"text": "Wilma Wall", "lagrum": "OSL 23:2 st.2"}], store=store)
        from diarium import pdfkopia, skanning
        if skanning.finns():
            fid = c.execute("SELECT id FROM fil WHERE handling_id = ? AND roll = 'ORIGINAL'", (skannad,)).fetchone()[0]
            s.maskning_foresla(c, pdfkopia.pdf_kopia(c, store, fid), [{"text": "Noah Berg", "lagrum": "OSL 23:2 st.2"}],
                               store=store)
    finally:
        c.close()


if __name__ == "__main__":
    print(fyll(sys.argv[1]))
