"""Fyll en demodatabas med syntetiska data (påhittade personer).

Användning: uv run python tests/seed_demo.py <katalog> [--tom]
Skapar <katalog>/d.db och <katalog>/obj. Inga LLM-anrop.
--tom: bara huvudmannens uppgifter och de tre användarna, inga handlingar (för att fylla på med egna testfiler).
"""
import hashlib
import os
import sys
from email.message import EmailMessage

ANVANDARE = [  # (namn, roll, kod, delegation_ref)
    ("Rita Registrator", "ADMIN", "admin-token", "Delegationsordning 2027 p. 1"),  # lämnar ut utan sekretess  # ADMIN = registratorsrollen
    ("Bo Beslutsfattare", "BESLUTSFATTARE", "beslutsfattare-token", None),
    ("Rut Revisor", "REVISOR", "revisor-token", None),
    ("Sam Systemadministratör", "SYSADMIN", "sysadmin-token", None),  # användare, roller, säkerhetskopior (2026-10-03)
]

# Syntetiska handlingar (påhittade personer och händelser). Senior skriver texterna.
# (avsändare, ämne, brödtext, process, beskrivning, sekretess_lagrum, sekretess_falt, taggar)
HANDLINGAR = [
    ("Karin Svensson <karin.s@example.se>", "Anmälan om kränkande behandling",
     "Hej rektor. Min dotter i åk 4B har blivit knuffad och kallad fula saker på rasterna i tre veckor. Jag vill anmäla det som kränkande behandling.",
     "3.3", "Anmälan – kränkande behandling – åk 4B", ["OSL 23:2 st.2"], ["avsandare"],
     ["e-postmeddelande", "anmalan", "krankande-behandling", "larm-krankning", "vardnadshavare", "grundskola-4-6", "via-e-post"]),
    ("Skolinspektionen <registrator@skolinspektionen.example>", "Begäran om yttrande, dnr 2027:1234",
     "Skolinspektionen har tagit emot ett klagomål och begär att huvudmannen yttrar sig senast 2027-03-15.",
     "3.2", "Begäran om yttrande – klagomål – grundskola", [], [],
     ["skolinspektionen", "yttrande", "frist", "tillsyn-och-granskning", "larm-tillsyn", "via-e-post"]),
    ("Lärmedel AB <faktura@larmedel.example>", "Faktura 88412",
     "Faktura för läroböcker i matematik, åk 7–9. Förfallodag 2027-03-01. Belopp 18 400 kr.",
     "3.5", "Faktura – läromedel matematik", [], [],
     ["faktura", "leverantor", "laromedel", "ekonomi", "ihp-3-5-ekonomi", "via-e-post"]),
    ("Ahmed Karimi <ahmed.k@example.se>", "Frånvaro",
     "Min son i åk 8 är sjuk i dag och i morgon.",
     "3.1", "Frånvaroanmälan – åk 8", ["OSL 23:2"], ["avsandare"],
     ["franvaro", "vardnadshavare", "grundskola-7-9", "via-e-post"]),
    ("Elevhälsan <elevhalsan@skolan.example>", "Remiss till BUP",
     "Skolsköterskan har efter samtal med eleven och vårdnadshavarna skickat remiss till BUP.",
     "3.3", "Elevhälsa – remiss – åk 6", ["OSL 25:1"], [],
     ["elevhalsan", "ihp-3-3-elevhalsa", "sekretess-osl-25-1", "grundskola-4-6"]),
    ("Journalist <nyhet@lokaltidningen.example>", "Begäran om handlingar",
     "Jag begär att få ta del av skolans senaste kvalitetsrapport och protokollen från styrelsens möten i januari.",
     "9.9", "Begäran om allmän handling – kvalitetsrapport och protokoll", [], [],
     ["begaran-om-allman-handling", "media", "svar-kravs", "via-e-post"]),
    ("Fastighets AB Kvarnen <drift@kvarnen.example>", "Ventilation hus B",
     "Service av ventilationen i hus B görs 2027-02-20. Salarna B1–B4 kan inte användas den dagen.",
     "9.9", "Information – service ventilation hus B", [], [],
     ["lokaler", "arbetsmiljo", "endast-for-kannedom", "via-e-post"]),
    ("Lina Berg <lina.b@example.se>", "Klagomål på skolskjutsen",
     "Bussen har kommit 20 minuter för sent fyra gånger denna månad. Barnen står ute i kylan.",
     "9.9", "Klagomål – skolskjuts", [], [],
     ["klagomal", "skolskjuts", "vardnadshavare", "svar-kravs", "via-e-post"]),
    ("Kommunen, socialtjänsten <soc@kommunen.example>", "Begäran om uppgifter",
     "Socialtjänsten utreder ett ärende och begär uppgifter om en elevs närvaro och skolsituation.",
     "3.3", "Begäran om uppgifter från socialtjänsten – elev", ["OSL 23:1"], [],
     ["socialtjansten", "behover-sekretessprovning", "svar-kravs", "via-e-post"]),
    ("Facket <ombud@facket.example>", "MBL-förhandling",
     "Vi begär förhandling om den planerade omorganisationen av fritidshemmet.",
     "3.4", "Begäran om förhandling – omorganisation fritidshem", [], [],
     ["fackforbund", "personal-och-anstallning", "fritidshem", "ihp-3-4-personal", "svar-kravs"]),
    ("Förskolan Solen <solen@skolan.example>", "Tillbud på gården",
     "Ett barn klämde fingret i grinden till gården. Förälder informerad. Grinden behöver lagas.",
     "3.2", "Tillbudsrapport – förskolegård", ["OSL 23:1"], [],
     ["olycka-och-tillbud", "forskola", "arbetsmiljo", "rapport"]),
    ("Skolverket <info@skolverket.example>", "Nya kursplaner",
     "Information om ändrade kursplaner i grundskolan från hösten 2027.",
     "3.1", "Information – ändrade kursplaner", [], [],
     ["skolverket", "endast-for-kannedom", "ihp-3-1-undervisning", "via-e-post"]),
]

PDFER = [
    ("Protokoll styrelsemöte 2027-01-20", "Protokoll – styrelsemöte januari", "9.9",
     ["protokoll", "styrelsen", "styrelse-och-ledning"]),
    ("Utredning kränkande behandling åk 4B. Elevens namn: Elsa Svensson. Den andra eleven: Noah Berg. Åtgärder: samtal, rastvakt.",
     "Utredning – kränkande behandling – åk 4B", "3.3", ["utredning", "krankande-behandling", "grundskola-4-6"]),
    ("Kvalitetsrapport 2026. Måluppfyllelse, trygghet och studiero.", "Kvalitetsrapport 2026", "3.1",
     ["kvalitet-och-uppfoljning", "rapport"]),
]


def _motivering(lagrum, falt):
    """AI:ns skäl i demon, som registratorn ser på sidan för handlingen."""
    if not lagrum:
        return "Inga känsliga uppgifter. Inget döljs i diariet."
    t = f"Innehållet kan omfattas av {', '.join(lagrum)}. Markeringen är inget beslut."
    if "avsandare" in falt:
        t += " Avsändarens namn tillsammans med beskrivningen visar vem det gäller, så avsändaren döljs i diariet."
    return t + (" Beskrivningen är neutral och kan synas." if "beskrivning" not in falt else "")


def _eml(i, fran, amne, text):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = fran, "arkiv@skolan.example", amne
    m["Date"] = f"Mon, {1 + i:02d} Feb 2027 08:{10 + i:02d}:00 +0100"
    m["Message-ID"] = f"<demo-{i}@example.se>"
    m.set_content(text)
    return m.as_bytes()


def _pdf(text):
    import pymupdf
    d = pymupdf.open()
    d.new_page().insert_textbox(pymupdf.Rect(50, 50, 545, 792), text, fontsize=11)
    return d.tobytes()


def seed(katalog, tom=False):
    os.makedirs(katalog, exist_ok=True)
    db_path = os.path.join(katalog, "d.db")
    os.environ["DIARIUM_DB"] = db_path
    os.environ["DIARIUM_STORE"] = os.path.join(katalog, "obj")
    from diarium.db import connect, init_db
    from diarium.intake import ingest
    from diarium.store import Store
    from diarium import service as s

    conn = connect(db_path)
    init_db(conn)
    for nyckel, varde in (("huvudman_namn", "Exempelskolan AB"), ("huvudman_postadress", "Box 123, 123 45 Exempelstad"),
                          ("huvudman_epost", "registrator@skolan.example"),
                          ("huvudman_orgnr", "556000-0000"), ("huvudman_telefon", "08-123 45 00"),
                          ("huvudman_besoksadress", "Skolvägen 1, Exempelstad"),
                          ("huvudman_oppettider", "vardagar 9–12 och 13–16"),
                          ("huvudman_dso", "Dataskyddsombudet, dso@skolan.example"),
                          ("huvudman_kommuner", "Exempelstad och Grannby kommun"),
                          ("huvudman_enheter", "Förskolan Solen, Exempelskolan F–9"),
                          ("huvudman_storlek", "STOR"),
                          # Demo: avgift per sida från första sidan, så att Swish syns i svaret.
                          ("avgift_kopia_kr_per_sida", "5"), ("avgift_fri_sidor", "0"), ("swish_nummer", "123 456 78 90"),
                          ("kontaktperson", "registratorn Rita Registrator, registrator@skolan.example"),
                          # Demo: AI-agenten ansluter med koden demo-mcp-token (DIARIUM_MCP_TOKEN).
                          ("mcp_token", hashlib.sha256(b"demo-mcp-token").hexdigest())):
        conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES (?, ?)", (nyckel, varde))
    conn.commit()
    store = Store(os.environ["DIARIUM_STORE"])
    for namn, roll, kod, ref in ANVANDARE:
        conn.execute("INSERT INTO anvandare (namn, roll, token_hash, delegation_ref, aktiv) VALUES (?, ?, ?, ?, 1)",
                     (namn, roll, hashlib.sha256(kod.encode()).hexdigest(), ref))
    conn.commit()
    if tom:
        conn.close()
        return db_path

    ids = []
    for i, (fran, amne, text, proc, beskr, lagrum, falt, taggar) in enumerate(HANDLINGAR):
        hid = ingest(conn, store, _eml(i, fran, amne, text), f"mejl_{i}.eml", "application/eml")
        s.klassa(conn, hid, "inkommen_handling", "ALLMAN", proc, "INKOMMEN", "", fran,
                 "arkiv@skolan.example", beskr, lagrum, falt, _motivering(lagrum, falt), aktor=("AI", None))
        # Ett mejl får alltid dokumenttypen e-postmeddelande, och dessutom vad det är (anmälan, faktura ...).
        s.tagg_satt(conn, hid, list(dict.fromkeys(["e-postmeddelande", *taggar])))
        ids.append(hid)
    for i, (text, beskr, proc, taggar) in enumerate(PDFER):
        hid = ingest(conn, store, _pdf(text), f"dokument_{i}.pdf", "application/pdf")
        lagrum, falt = (["OSL 23:2 st.2"], []) if "Utredning" in beskr else ([], [])
        s.klassa(conn, hid, "inkommen_handling", "ALLMAN", proc, "UPPRATTAD", "2027-02-10", "Skolan",
                 "", beskr, lagrum, falt, _motivering(lagrum, falt), aktor=("AI", None))
        s.tagg_satt(conn, hid, taggar)
        ids.append(hid)

    # Hälften granskade, så att Idag visar båda lägena.
    s.granska(conn, ids[1::2], "Rita Registrator")

    s.begaran_skapa(conn, kalla_handling_id=ids[5], text=HANDLINGAR[5][2], kanal="MEJL", typ="TF")
    # Registerutdraget kom som ett mejl. Begäran visar mejlet, så att det syns vad personen begär.
    gdpr_mejl = ingest(conn, store, _eml(21, "Anders Berg <anders.berg@example.se>", "Registerutdrag",
                       "Hej!\n\nJag vill ha ett registerutdrag med alla uppgifter ni har om mig. Jag var vikarie "
                       "hos er hösten 2026. Skicka det gärna till den här adressen.\n\nMed vänlig hälsning\nAnders Berg"),
                       "mejl_registerutdrag.eml", "application/eml")
    s.klassa(conn, gdpr_mejl, "inkommen_handling", "ALLMAN", "9.9", "INKOMMEN", "", "Anders Berg <anders.berg@example.se>",
             "arkiv@skolan.example", "Begäran om registerutdrag enligt GDPR", [], [], "Begäran om registerutdrag.",
             aktor=("AI", None))
    s.tagg_satt(conn, gdpr_mejl, ["e-postmeddelande", "dataskydd", "frist", "via-e-post"])
    s.begaran_skapa(conn, kalla_handling_id=gdpr_mejl, text="Jag vill ha ett registerutdrag med alla uppgifter ni har om mig.",
                    kanal="MEJL", typ="GDPR")
    # AI:ns prövningsförslag: journalistens begäran (protokoll + kvalitetsrapport) och
    # en begäran om utredningen, där den andra elevens namn ska maskeras.
    b1 = 1  # journalistens begäran (skapad först)
    s.begaran_foresla(conn, b1, [
        {"handling_id": ids[12], "status": "OFFENTLIG"},
        {"handling_id": ids[14], "status": "OFFENTLIG"},
    ])
    s.begaran_ai_klar(conn, b1, sokord=["styrelseprotokoll januari", "kvalitetsrapport"])
    s.begaran_ai_klar(conn, 2, sokord=[])
    # Karin Svensson begär utredningen om sin dotter. Begäran kommer som ett vanligt mejl; AI:n sammanfattar det.
    karin = ingest(conn, store, _eml(20, HANDLINGAR[0][0], "Utredningen om Elsa",
                   "Hej!\n\nJag begär att få ta del av utredningen om min dotter Elsa i 4B. Det gäller utredningen "
                   "som skolan gjorde efter min anmälan i februari om att hon blev knuffad på rasterna.\n\n"
                   "Skicka den gärna med e-post.\n\nVänliga hälsningar\nKarin Svensson"),
                   "mejl_karin.eml", "application/eml")
    s.klassa(conn, karin, "inkommen_handling", "ALLMAN", "9.9", "INKOMMEN", "", HANDLINGAR[0][0],
             "arkiv@skolan.example", "Begäran om allmän handling – utredning kränkande behandling – åk 4B",
             ["OSL 23:2 st.2"], ["avsandare"],
             "Brevet nämner elevens namn och att hon blev knuffad på rasterna, en uppgift ur utredningen om kränkande "
             "behandling. Därför markeras brevet med OSL 23:2 st.2. Förälderns namn tillsammans med beskrivningen visar "
             "vilket barn det gäller, så avsändaren döljs i diariet. Beskrivningen är neutral och kan synas.",
             aktor=("AI", None))
    s.tagg_satt(conn, karin, ["e-postmeddelande", "begaran-om-allman-handling", "vardnadshavare", "svar-kravs", "via-e-post"])
    b3, _ = s.begaran_skapa(conn, kalla_handling_id=karin, text="Begär att få ta del av utredningen om min dotter.", kanal="MEJL",
                            typ="TF", aktor=("AI", None))
    s.begaran_foresla(conn, b3, [
        {"handling_id": ids[13], "status": "DELVIS", "lagrum": "OSL 23:2 st.2",
         "motivering": "Den som begär skriver att hon är mamma till Elsa. Sekretessen för Elsa gäller i regel inte mot "
                       "vårdnadshavaren (12 kap. 3 § OSL), så Elsas uppgifter maskas inte. Den andra elevens namn maskas. "
                       "Beslutsfattaren kontrollerar att hon är vårdnadshavare och om Elsa kan lida betydande men."},
    ])
    s.begaran_ai_klar(conn, b3, sokord=["utredning kränkande behandling 4B", "Elsa"])

    utredning = conn.execute("SELECT id FROM fil WHERE ursprungsnamn = 'dokument_1.pdf'").fetchone()[0]
    s.maskning_foresla(conn, utredning, [{"text": "Noah Berg", "lagrum": "OSL 23:2 st.2"}], store=store)
    # Registratorn ber beslutsfattaren pröva maskningen (kommentar och tilldelning).
    rita = dict(conn.execute("SELECT id, namn FROM anvandare WHERE roll = 'ADMIN' ORDER BY id LIMIT 1").fetchone())
    bo = conn.execute("SELECT id FROM anvandare WHERE roll = 'BESLUTSFATTARE' ORDER BY id LIMIT 1").fetchone()[0]
    s.begaran_kommentera(conn, b3, rita, text="Jag har också letat i rektors e-post. Där fanns inget mer. "
                         "Utredningen har en annan elevs namn. Kan du pröva maskningen?", tilldela=bo)
    s.tagg_foresla(conn, "Simundervisning", "amne", "Flera handlingar om simskola saknar ämnestagg.")
    s.tagg_foresla(conn, "Läxhjälp", "amne", "Återkommande frågor om läxhjälp.")
    # Ärenden: anmälan + utredning, och frånvaron (för rättelseflödet på ärendesidan).
    a1 = s.arende_skapa(conn, "Kränkande behandling – åk 4B", process_kod="3.3")
    for hid in (ids[0], ids[13]):
        s.handling_koppla(conn, hid, a1)
    a2 = s.arende_skapa(conn, "Frånvaro – åk 8", process_kod="3.1")
    s.handling_koppla(conn, ids[3], a2)
    s.rattelse_foresla(conn, ids[3], "beskrivning", "Frånvaroanmälan – elev åk 8",
                       "Årskursen ska anges som elev åk 8 enligt mönstret.", aktor=("AI", None))
    # Styrelsens delegationsbeslut: Bo får besluta om maskning och avslag. Rita får det inte (hon kan göra ett nytt beslut).
    from diarium import delegation
    did = delegation.skapa_utkast(conn, [bo], "2027-01-01", rita)
    underskrivet = s.pdf_fran_markdown(delegation.utkast_text(conn, delegation.utkast(conn)) +
                                       "\n\n(Skannad kopia. Underskriven 2026-12-01 av Anna Ordförande, Lars Ledamot och Bo Beslutsfattare.)")
    delegation.registrera(conn, store, did, underskrivet, "delegationsbeslut_2026-12-01.pdf", "application/pdf",
                          rita, bekraftar=True)
    conn.execute("UPDATE notis SET lest = 1 WHERE handling_id = (SELECT handling_id FROM delegation WHERE id = ?)", (did,))
    conn.commit()
    conn.close()
    return db_path


def main(katalog=None):
    argv = [a for a in sys.argv[1:] if a != "--tom"]
    katalog = katalog or (argv[0] if argv else None)
    if not katalog:
        print("Användning: seed_demo.py <katalog> [--tom]")
        return 1
    print("Databas:", seed(katalog, tom="--tom" in sys.argv[1:]))
    for namn, roll, kod, _ in ANVANDARE:
        print(f"  {roll}: namn={namn!r} kod={kod}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
