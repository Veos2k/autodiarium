"""Nyare funktioner i live-demon (2026-12-07):
- Omhändertaget föremål (5 kap. 22–24 §§ skollagen, OF1–OF9 + PU2): SKOLDAGENS_SLUT och VARDNADSHAVARE hos lärare,
  samt ett redan återlämnat och auto-avslutat föremål i historiken.
- Personaluppgifter i ärenden (PU1–PU6): öppna och klarmarkerade uppgifter till lärare i kränknings- och skadeärende.
- GDPR art. 17 raderingsbegäran (GDPR_RADERING, GR1–GR6): färdig att besvara med 1 klick.
- Klagomål via Personalingången (KLAGOMAL_SKOLA och KLAGOMAL, KP1–KP4).
- Tjänstebegäran (TJ1–TJ12): en väntande och en utlämnad (visas som bild på /lamna-in/mina i 7 dagar).
- Filinlämning via Personalingången (L1–L11): en fil som väntar i /inlamningar och syns på /lamna-in/mina.

Allt skapas genom riktiga rutter och service-funktioner (T1) med påhittade personer och händelser.
Körs av seed_demo.py när demon återställs (inte i enhetstesterna).
"""
import json
import os
import sqlite3
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(__file__))


def fyll(katalog):
    os.environ["DIARIUM_DB"] = os.path.join(katalog, "d.db")
    os.environ["DIARIUM_STORE"] = os.path.join(katalog, "obj")
    os.environ["DIARIUM_DEMO"] = "1"
    os.environ["LOCAL_LLM_URL"] = "http://127.0.0.1:9"  # snabb deterministisk fallback vid seeding

    from fastapi.testclient import TestClient
    from diarium import gdpr_radering, inlamning, personal_uppgift, service as s, tjanst
    from diarium.api import app
    from diarium.db import connect
    from diarium.store import Store
    from anmal_hjalp import porten

    c_http = TestClient(app)
    conn = connect(os.environ["DIARIUM_DB"])
    store = Store(os.environ["DIARIUM_STORE"])

    rita = dict(conn.execute("SELECT * FROM anvandare WHERE roll = 'ADMIN' ORDER BY id LIMIT 1").fetchone())
    bo = dict(conn.execute("SELECT * FROM anvandare WHERE roll = 'BESLUTSFATTARE' ORDER BY id LIMIT 1").fetchone())
    eva = dict(conn.execute("SELECT * FROM anvandare WHERE roll = 'EHT' ORDER BY id LIMIT 1").fetchone())
    ola = dict(conn.execute("SELECT id, namn, epost FROM person WHERE typ = 'PERSONAL' AND namn = 'Ola Idrott' LIMIT 1").fetchone())
    maja = dict(conn.execute("SELECT id, namn, epost FROM person WHERE typ = 'PERSONAL' AND namn = 'Maja Mentorsson' LIMIT 1").fetchone())
    elever = [dict(r) for r in conn.execute(
        "SELECT id, namn, klass FROM person WHERE typ = 'ELEV' AND aktiv = 1 AND COALESCE(skydd, 0) = 0 "
        "AND (klass LIKE '7%' OR klass LIKE '8%' OR klass LIKE '9%') ORDER BY id LIMIT 4"
    ).fetchall()]
    if len(elever) < 3:
        elever = [dict(r) for r in conn.execute(
            "SELECT id, namn, klass FROM person WHERE typ = 'ELEV' AND aktiv = 1 AND COALESCE(skydd, 0) = 0 ORDER BY id DESC LIMIT 4"
        ).fetchall()]
    idag = date.today()
    skapade = 0

    # Ge historiska EHT-steghandlingar (och de redan pågående begärandenas källhandlingar) korrekt IHP-handlingstyp
    # och granskningsstatus så Ritas inkorg bara innehåller färska handlingar (ej gamla avslutade ärenden).
    for h in conn.execute(
        "SELECT h.id, h.beskrivning, h.process_kod, h.upprattad_at, h.inkom_at, a.typ AS arende_typ "
        "FROM handling h LEFT JOIN arende a ON a.id = h.arende_id "
        "WHERE h.granskad_av IS NULL AND h.allman_status = 'ALLMAN' "
        "  AND (h.id IN (16, 17) OR (a.typ IN ('KRANKNING', 'FRANVARO') AND h.beskrivning != 'Anmälan till elevhälsan'))"
    ).fetchall():
        d_str = h["upprattad_at"] or h["inkom_at"] or idag.isoformat()
        if h["arende_typ"] == "KRANKNING":
            htyp = "Kränkande behandling och trakasserier – anmälan, utredning och åtgärder (6 kap. skollagen)"
            proc = "3.3"
        elif h["arende_typ"] == "FRANVARO":
            htyp = "Närvaro- och frånvarouppgifter"
            proc = "3.1"
        else:
            htyp = None
            proc = h["process_kod"]
        if htyp and proc:
            bev = s.berakna_bevaras_till(conn, proc, d_str, htyp)
            conn.execute(
                "UPDATE handling SET process_kod = ?, handlingstyp = ?, bevaras_till = ?, "
                "ai_sakerhet = 'GRON', ai_sakerhet_skal = ? WHERE id = ?",
                (proc, htyp, bev, json.dumps(["Upprättad i skolans handläggning."], ensure_ascii=False), h["id"]),
            )
        s.granska(conn, [h["id"]], rita["namn"])
    conn.commit()

    def _klassa_foremal_arende(arende_nr, granska=True):
        """Ge seedade föremålshandlingar komplett IHP-klassning (3.2, 7 år, OSL 23:2 st.2) så demon är prydlig."""
        row = conn.execute("SELECT id FROM arende WHERE arende_nr = ?", (arende_nr,)).fetchone()
        if not row:
            return
        for h in conn.execute("SELECT id, upprattad_at FROM handling WHERE arende_id = ?", (row["id"],)).fetchall():
            htyp = "Omhändertagande av föremål och enklare ordningsåtgärder (5 kap. skollagen)"
            bev = s.berakna_bevaras_till(conn, "3.2", h["upprattad_at"], htyp)
            conn.execute(
                "UPDATE handling SET process_kod = '3.2', handlingstyp = ?, bevaras_till = ?, "
                "ai_sakerhet = 'GRON', ai_sakerhet_skal = ? WHERE id = ?",
                (htyp, bev, json.dumps(["Tydlig dokumentation enligt 5 kap. 22–24 §§ skollagen."], ensure_ascii=False), h["id"]),
            )
            s.tagg_satt(conn, h["id"], ["trygghet-och-studiero", "ihp-3-2-vaxande-och-larande"])
            if granska:
                s.granska(conn, [h["id"]], rita["namn"])
        conn.commit()

    # 1. Omhändertaget föremål — SKOLDAGENS_SLUT (öppen hos Ola Idrott på /lamna-in/mina, ej hos Bo).
    porten(c_http, ola["epost"])
    r_f1 = c_http.post("/lamna-in/foremal", data={
        "person_id": str(elever[0]["id"]),
        "foremal": "Mobiltelefon",
        "beskrivning": "Under idrottslektionen störde eleven undervisningen med en mobiltelefon trots två tillsägelser. Mobiltelefonen omhändertogs och förvaras inlåst i idrottslärarnas arbetsrum för återlämnande vid skoldagens slut.",
        "grund": "STORANDE",
        "aterlamnande": "SKOLDAGENS_SLUT",
    })
    assert r_f1.status_code == 200, r_f1.text[:300]
    import re
    nr_f1 = re.search(r'id="foremal-nr">([^<]+)<', r_f1.text).group(1)
    _klassa_foremal_arende(nr_f1, granska=False)  # ligger i Ritas inkorg som färsk grön handling
    skapade += 1

    # 2. Omhändertaget föremål — återlämnat och auto-avslutat (visas i Olas Historik på /lamna-in/mina).
    r_f2 = c_http.post("/lamna-in/foremal", data={
        "person_id": str(elever[1]["id"]),
        "foremal": "Snus",
        "beskrivning": "Eleven använde en snusdosa på rasterna inne i skolbyggnaden. Föremålet omhändertogs enligt ordningsreglerna och lades inlåst tills skoldagens slut.",
        "grund": "STORANDE",
        "aterlamnande": "SKOLDAGENS_SLUT",
        "datum": (idag - timedelta(days=1)).isoformat(),
    })
    assert r_f2.status_code == 200, r_f2.text[:300]
    nr_f2 = re.search(r'id="foremal-nr">([^<]+)<', r_f2.text).group(1)
    u_f2 = conn.execute(
        "SELECT u.id FROM arende_uppgift u JOIN arende a ON a.id = u.arende_id WHERE a.arende_nr = ? AND u.mall = 'FOREMAL_ATERLAMNA'",
        (nr_f2,),
    ).fetchone()["id"]
    personal_uppgift.klarmarkera(
        conn, store, u_f2, ola["epost"],
        svar_text="Återlämnat till eleven efter sista lektionen kl. 15.10.",
    )
    _klassa_foremal_arende(nr_f2, granska=True)
    skapade += 1

    # 3. Omhändertaget föremål — VARDNADSHAVARE (4 dagar, öppen hos Maja Mentorsson på /lamna-in/mina).
    porten(c_http, maja["epost"])
    r_f3 = c_http.post("/lamna-in/foremal", data={
        "person_id": str(elever[2]["id"]),
        "foremal": "Vape",
        "beskrivning": "Efter lunchrasten använde eleven en engångsvape i korridoren vid skåpen. Föremålet omhändertogs och förvaras låst på expeditionen i väntan på kontakt med vårdnadshavare.",
        "grund": "STORANDE",
        "aterlamnande": "VARDNADSHAVARE",
    })
    assert r_f3.status_code == 200, r_f3.text[:300]
    nr_f3 = re.search(r'id="foremal-nr">([^<]+)<', r_f3.text).group(1)
    _klassa_foremal_arende(nr_f3, granska=True)
    skapade += 1

    # 4. Personaluppgifter i befintliga ärenden (PU3):
    #    - Maja Mentorsson får en uppgift i kränkningsärendet (Vera Vaskadotter, åk 7).
    kr_a = conn.execute(
        "SELECT id FROM arende WHERE typ = 'KRANKNING' AND status = 'OPPEN' AND rubrik LIKE '%rasterna%' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    if kr_a:
        personal_uppgift.uppgift_lagg_till_personal(
            conn, kr_a["id"],
            "Stäm av med vårdnadshavare hur rasterna fungerat under veckan",
            maja["epost"], (idag + timedelta(days=2)).isoformat(),
            person_id=maja["id"], namn=maja["namn"],
            instruktion="Fråga särskilt hur förmiddagsrasten vid fotbollsplanen fungerat efter extra rastvakt.",
            aktor=("ANVANDARE", str(eva["id"])), skicka_mejl=False,
        )
        skapade += 1

    #    - Ola Idrott får en öppen och en redan gjord uppgift i halkolycksärendet (idrottshallen).
    halk_a = conn.execute(
        "SELECT id FROM arende WHERE rubrik LIKE 'Halkolycka i idrottshallen%' AND status = 'OPPEN' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    if halk_a:
        personal_uppgift.uppgift_lagg_till_personal(
            conn, halk_a["id"],
            "Kontrollera golvet i idrottshallen efter den nya städordningen och återkoppla",
            ola["epost"], (idag + timedelta(days=1)).isoformat(),
            person_id=ola["id"], namn=ola["namn"],
            instruktion="Bekräfta att golvet är torrt före kl. 08.30 måndag–fredag denna vecka.",
            aktor=("ANVANDARE", str(rita["id"])), skicka_mejl=False,
        )
        u_done = personal_uppgift.uppgift_lagg_till_personal(
            conn, halk_a["id"],
            "Sätt upp halkvarningsskylt vid ingången till stora salen",
            ola["epost"], (idag - timedelta(days=2)).isoformat(),
            person_id=ola["id"], namn=ola["namn"],
            aktor=("ANVANDARE", str(rita["id"])), skicka_mejl=False,
        )
        personal_uppgift.klarmarkera(
            conn, store, u_done, ola["epost"],
            svar_text="Skylt uppsatt vid båda entréerna och städbolaget har bekräftat ny tid efter kl. 15.",
        )
        # Klassa och granska Olas återkopplingshandling snyggt.
        hid_svar = conn.execute("SELECT svar_handling_id FROM arende_uppgift WHERE id = ?", (u_done,)).fetchone()["svar_handling_id"]
        if hid_svar:
            htyp = "Tillbuds- och olycksfallsrapporter i skola och fritidshem – enklare"
            bev = s.berakna_bevaras_till(conn, "3.2", idag.isoformat(), htyp)
            conn.execute(
                "UPDATE handling SET process_kod = '3.2', handlingstyp = ?, bevaras_till = ?, "
                "ai_sakerhet = 'GRON', ai_sakerhet_skal = ? WHERE id = ?",
                (htyp, bev, json.dumps(["Återkoppling från personal i pågående ärende."], ensure_ascii=False), hid_svar),
            )
            s.granska(conn, [hid_svar], rita["namn"])
            conn.commit()
        skapade += 2

    # 5. GDPR art. 17 raderingsbegäran (GR1–GR6): redo för 1-klickssvar på Ritas Idag och på ärendesidan.
    aid_gdpr = s.arende_skapa(conn, gdpr_radering.STANDARD_RUBRIK, typ="GDPR_RADERING", aktor=("ANVANDARE", str(rita["id"])))
    gdpr_radering.registrera_begaran(
        conn, store, aid_gdpr, rita,
        vad="Jag begär att skolan raderar alla mejl och handlingar där mina personuppgifter förekommer sedan mitt barn slutade på skolan.",
        kontakt="henrik.holm@example.se",
        kanal="MEJL",
    )
    skapade += 1

    # 6. Klagomål via Personalingången (KP1–KP4): ett till skolan (Bo) och ett till huvudman (Hugo).
    porten(c_http, maja["epost"])
    r_k1 = c_http.post("/lamna-in/klagomal", data={
        "mottagare": "SKOLA",
        "enhet": "Exempelskolan F–9",
        "omrade": "TRYGGHET",
        "text": "Under de senaste veckorna har det saknats tillräckligt med vuxna i korridoren mellan lektionerna på plan 2. Det skapar oro och stök innan lektionsstart och behöver ses över i schemaläggningen.",
    })
    assert r_k1.status_code == 200, r_k1.text[:300]
    r_k2 = c_http.post("/lamna-in/klagomal", data={
        "mottagare": "HUVUDMAN",
        "enhet": "Exempelskolan F–9",
        "omrade": "LOKALER",
        "text": "Belysningen på gångvägen från busshållplatsen till huvudentrén har varit ur funktion i över en månad trots felanmälan. Under mörka morgnar innebär det en konkret säkerhetsrisk för elever och personal.",
    })
    assert r_k2.status_code == 200, r_k2.text[:300]
    # Klassa de nyskapade klagomålshandlingarna med korrekt IHP-process/handlingstyp (3.2).
    for h in conn.execute(
        "SELECT h.id, h.upprattad_at FROM handling h JOIN arende a ON a.id = h.arende_id "
        "WHERE a.typ IN ('KLAGOMAL_SKOLA', 'KLAGOMAL') AND h.handlingstyp IS NULL"
    ).fetchall():
        htyp = "Klagomål och synpunkter – rutinmässiga (4 kap. 8 §)"
        bev = s.berakna_bevaras_till(conn, "3.2", h["upprattad_at"], htyp)
        conn.execute(
            "UPDATE handling SET process_kod = '3.2', handlingstyp = ?, bevaras_till = ?, "
            "ai_sakerhet = 'GRON', ai_sakerhet_skal = ? WHERE id = ?",
            (htyp, bev, json.dumps(["Klagomål inlämnat via Personalingången."], ensure_ascii=False), h["id"]),
        )
        s.granska(conn, [h["id"]], rita["namn"])
    conn.commit()
    skapade += 2

    # 7. Tjänstebegäranden (TJ1–TJ12): en ny väntande för Maja + en godkänd för Ola (visas som bild i 7 dagar).
    tjanst.skapa(conn, maja["epost"], {
        "uppdrag": "MENTOR",
        "vad": "Behöver se tidigare åtgärdsunderlag inför utvecklingssamtal i klass 7A.",
        "varfor": "För att följa upp extra anpassningar som mentor för klassen.",
        "arende_nr": "",
    })
    tid_ola = tjanst.skapa(conn, ola["epost"], {
        "uppdrag": "LARARE",
        "vad": "Kvalitetsrapporten för 2026 inför arbetslagets planeringsdag om studiero i åk 7–9.",
        "varfor": "Planering av gemensamma ordningsregler i arbetslaget.",
        "arende_nr": "",
    })
    kval_h = conn.execute(
        "SELECT id FROM handling WHERE beskrivning LIKE 'Kvalitetsrapport%' AND gallrad_at IS NULL ORDER BY id LIMIT 1"
    ).fetchone()
    if kval_h:
        tjanst.besluta(conn, tid_ola, bo, "lamna", [kval_h["id"]], behov=False, skal="")
    skapade += 2

    # 8. En inlämnad fil via Personalingången som väntar på registratorn i /inlamningar (och syns på Olas Min sida).
    _, tok_fil = inlamning.skapa_utkast(
        conn,
        {
            "epost": ola["epost"],
            "vad": "Protokoll från idrottslärarnas samverkansmöte om säkerhet i redskapsgymnastiken.",
            "riktning": "UPPRATTAD",
            "kanal": "EGEN",
            "datum": idag.isoformat(),
        },
        [("samverkansmote_idrott.pdf", s.pdf_fran_markdown(
            "# Mötesanteckningar – idrottslaget\n\n"
            f"Datum: {idag.isoformat()}\nDeltagare: Ola Idrott, Nils Nordin\n\n"
            "Genomgång av rutin för golvkontroll och säker förvaring av redskap i stora salen.\n"
        ), "application/pdf")],
        mejla=False,
    )
    inlamning.bekrafta(conn, tok_fil)
    skapade += 1

    # 9. Markera godkända offentliga styrdokument som sekretessprövade i demon så /oppet och /granskning visar
    #    både publicerade handlingar och dolda handlingar med skilda, exakta anledningar.
    conn.execute(
        "UPDATE handling SET sekretess_ai_at = COALESCE(granskad_at, upprattad_at) "
        "WHERE granskad_av IS NOT NULL AND auto_godkand_at IS NULL AND allman_status = 'ALLMAN' "
        "AND process_kod IN ('1.1', '1.2', '2.1') "
        "AND (sekretess_lagrum IS NULL OR sekretess_lagrum IN ('[]', '')) "
        "AND (sekretess_falt IS NULL OR sekretess_falt IN ('[]', '')) "
        "AND sekretess_ai_at IS NULL"
    )
    conn.commit()
    # Godkänn de svärtade kopiorna för flertalet publika handlingar (pass 03, del C) så /oppet direkt visar
    # läsbara PDF:er, medan 3 lämnas kvar för registratorns godkännandekö på Idag.
    from diarium import bladdra
    kand_pub = bladdra.att_godkanna(conn)
    for hid in kand_pub[:-3]:
        summa = bladdra.publik_summa(conn, hid)
        if summa:
            bladdra.godkann_publik(conn, hid, rita, summa)

    conn.commit()
    conn.close()
    return skapade


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Användning: seed_demo_nytt.py <katalog>")
        sys.exit(1)
    print(f"{fyll(sys.argv[1])} nya demoflöden skapade i {sys.argv[1]}")
