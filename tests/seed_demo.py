"""Fyll en demodatabas med syntetiska data (påhittade personer).

Användning: uv run python tests/seed_demo.py <katalog> [--tom]
Skapar <katalog>/d.db och <katalog>/obj. Inga LLM-anrop.
--tom: bara huvudmannens uppgifter och de tre användarna, inga handlingar (för att fylla på med egna testfiler).
"""
import hashlib
import json
import os
import shutil
import sys
from email.message import EmailMessage

ANVANDARE = [  # (namn, roll, kod, delegation_ref)
    ("Rita Registrator", "ADMIN", "admin-token", "Delegationsordning 2027 p. 1"),  # lämnar ut utan sekretess  # ADMIN = registratorsrollen
    ("Bo Beslutsfattare", "BESLUTSFATTARE", "beslutsfattare-token", None),
    ("Rut Revisor", "REVISOR", "revisor-token", None),
    ("Sam Systemadmin", "SYSADMIN", "sysadmin-token", None),  # användare, roller, säkerhetskopior (2026-10-03)
    ("Eva Elevhälsa", "EHT", "eht-token", None),  # elevhälsoteamet: bara EHT-portalen (2026-10-21)
    ("Hugo Huvudman", "HUVUDMAN", "huvudman-token", None),  # huvudmannen: bara anmälningarna (2026-10-24 kväll)
]
# Styrelsens andra konto, ledamoten (B1, beslut av användaren 2026-12-14, docs/plan/2026-12-14_styrelsens_rum.md). Inte i
# ANVANDARE: testerna slår upp ett konto per roll där.
LEDAMOT = ("Lena Ledamot", "HUVUDMAN", "ledamot-token", None)
UPPDRAG = {"Hugo Huvudman": "Ordförande", "Lena Ledamot": "Ledamot, ansvarig för regelefterlevnad"}

# Syntetiska handlingar (påhittade personer och händelser). Senior skriver texterna.
# (avsändare, ämne, brödtext, process, beskrivning, sekretess_lagrum, sekretess_falt, taggar)
HANDLINGAR = [
    ("Karin Svensson <karin.s@example.se>", "Anmälan om kränkande behandling",
     "Hej rektor,\n\nMin dotter i åk 4B har blivit knuffad och kallad fula saker på rasterna i tre veckor. Det händer mest vid fotbollsplanen på förmiddagsrasten. Hon har börjat säga att hon har ont i magen på morgnarna och vill inte gå till skolan.\n\nJag vill anmäla det som kränkande behandling. Jag har pratat med mentorn, men jag vill att skolan utreder det ordentligt.\n\nRing mig gärna på 070-214 55 18.\n\nVänliga hälsningar\nKarin Svensson",
     "3.3", "Anmälan – kränkande behandling – åk 4B", ["OSL 23:2 st.2"], ["avsandare"],
     ["e-postmeddelande", "anmalan", "krankande-behandling", "larm-krankning", "vardnadshavare", "grundskola-4-6", "via-e-post"]),
    ("Skolinspektionen <registrator@skolinspektionen.example>", "Begäran om yttrande, dnr 2027:1234",
     "Till huvudmannen för Exempelskolan F–9\n\nSkolinspektionen har tagit emot ett klagomål som gäller en elevs rätt till särskilt stöd i åk 6 (dnr 2027:1234). Klagomålet bifogas i en separat försändelse.\n\nSkolinspektionen begär att huvudmannen yttrar sig senast 2027-03-15. Yttrandet ska beskriva vad skolan har gjort för att utreda elevens behov av särskilt stöd och vilka åtgärder som har satts in.\n\nSvara via Skolinspektionens e-tjänst eller till registrator@skolinspektionen.example. Ange diarienumret.\n\nMed vänlig hälsning\nSofia Wiklund, utredare\nSkolinspektionen, avdelningen i Göteborg",
     "3.2", "Begäran om yttrande – klagomål – grundskola", [], [],
     ["skolinspektionen", "yttrande", "frist", "tillsyn-och-granskning", "larm-tillsyn", "via-e-post"]),
    ("Lärmedel AB <faktura@larmedel.example>", "Faktura 88412",
     "Hej!\n\nHär kommer faktura 88412 för läroböcker i matematik, åk 7–9, enligt er beställning 2027-01-12.\n\n40 st Matematik Origo 7, 460 kr/st: 18 400 kr (momsfritt, böcker 6 % ingår)\nFörfallodag 2027-03-01. Belopp 18 400 kr.\nBankgiro 5432-1098. Ange fakturanumret som referens.\n\nMed vänlig hälsning\nKundtjänst, Lärmedel AB",
     "3.5", "Faktura – läromedel matematik", [], [],
     ["faktura", "leverantor", "laromedel", "ekonomi", "ihp-3-5-ekonomi", "via-e-post"]),
    ("Ahmed Karimi <ahmed.k@example.se>", "Frånvaro",
     "Hej,\n\nMin son i åk 8 är sjuk i dag och i morgon. Han har feber. Kan mentorn lägga ut läxorna på lärplattformen?\n\nMvh\nAhmed Karimi",
     "3.1", "Frånvaroanmälan – åk 8", [], [],
     ["franvaro", "vardnadshavare", "grundskola-7-9", "via-e-post"]),
    ("Elevhälsan <elevhalsan@skolan.example>", "Remiss till BUP",
     "Till rektorn för kännedom.\n\nSkolsköterskan har efter samtal med eleven och vårdnadshavarna skickat remiss till BUP. Vårdnadshavarna har gett sitt samtycke. Elevhälsoteamet följer upp på mötet 2027-02-24. Journalanteckningen finns i elevhälsans journalsystem.\n\nElevhälsan\nExempelskolan F–9",
     "3.3", "Elevhälsa – remiss – åk 6", [], [],
     ["elevhalsan", "ihp-3-3-elevhalsa", "grundskola-4-6"]),
    ("Journalist <nyhet@lokaltidningen.example>", "Begäran om handlingar",
     "Hej,\n\nJag begär att få ta del av skolans senaste kvalitetsrapport och protokollen från styrelsens möten i januari. Jag vill gärna få dem som PDF via e-post.\n\nJag skriver en artikel om de fristående skolorna i kommunen.\n\nVänliga hälsningar\nJohanna Ek\nreporter, Lokaltidningen",
     "9.9", "Begäran om allmän handling – kvalitetsrapport och protokoll", [], [],
     ["begaran-om-allman-handling", "media", "svar-kravs", "via-e-post"]),
    ("Fastighets AB Kvarnen <drift@kvarnen.example>", "Ventilation hus B",
     "Hej!\n\nService av ventilationen i hus B görs 2027-02-20. Salarna B1–B4 kan inte användas den dagen. Arbetet pågår kl. 07–16. Aggregaten stängs av, så dörrarna till B-korridoren hålls stängda.\n\nHör av er om dagen inte passar.\n\nMed vänlig hälsning\nTomas Strand, driftansvarig\nFastighets AB Kvarnen",
     "9.9", "Information – service ventilation hus B", [], [],
     ["lokaler", "arbetsmiljo", "endast-for-kannedom", "via-e-post"]),
    ("Lina Berg <lina.b@example.se>", "Klagomål på skolskjutsen",
     "Hej,\n\nSkolbussen från Grankulla (linje 412) har kommit 20 minuter för sent fyra gånger denna månad. Barnen står ute i kylan, och min son i åk 2 har kommit för sent till första lektionen.\n\nÄr det skolan eller kommunen som ansvarar för bussen? Jag vill att någon tar upp det med bussbolaget.\n\nLina Berg",
     "9.9", "Klagomål – skolskjuts", [], [],
     ["klagomal", "skolskjuts", "vardnadshavare", "svar-kravs", "via-e-post"]),
    ("Kommunen, socialtjänsten <soc@kommunen.example>", "Begäran om uppgifter",
     "Till rektorn\n\nSocialtjänsten utreder ett ärende enligt 11 kap. 1 § socialtjänstlagen och begär uppgifter om en elevs närvaro och skolsituation. Uppgifterna begärs med stöd av 14 kap. 1 § socialtjänstlagen.\n\nVi vill veta närvaron under höstterminen 2026, hur eleven fungerar i gruppen och om skolan har sett något som oroar. Elevens namn och personnummer lämnas per telefon. Ring mig på 010-123 40 56.\n\nSvara senast 2027-02-26.\n\nLinda Ahlström, socialsekreterare\nExempelstads kommun, barn och unga",
     "3.3", "Begäran om uppgifter från socialtjänsten – elev", [], [],
     ["socialtjansten", "behover-sekretessprovning", "svar-kravs", "via-e-post"]),
    ("Facket <ombud@facket.example>", "MBL-förhandling",
     "Till Exempelskolan AB\n\nVi begär förhandling enligt 11 § MBL om den planerade omorganisationen av fritidshemmet. Vi har fått veta att de två avdelningarna ska slås ihop till hösten. Beslutet får inte fattas innan förhandlingen är avslutad.\n\nFöreslå gärna tider vecka 8 eller 9.\n\nMed vänlig hälsning\nHans Möller, ombudsman\nFacket, avdelning Exempelstad",
     "3.4", "Begäran om förhandling – omorganisation fritidshem", [], [],
     ["fackforbund", "personal-och-anstallning", "fritidshem", "ihp-3-4-personal", "svar-kravs"]),
    ("Förskolan Solen <solen@skolan.example>", "Tillbud på gården",
     "Tillbud på förskolegården 2027-02-03 kl. 10.40.\n\nEtt barn klämde fingret i grinden till gården. Personalen kylde fingret, och det fanns ingen synlig skada. Förälder informerad vid hämtningen. Grinden stänger för hårt eftersom fjädern är trasig. Grinden behöver lagas. Vi har satt upp en lapp och håller grinden under uppsikt tills den är lagad.\n\nFelanmälan är gjord till fastighetsägaren.\n\nLena Ström, förskollärare\nFörskolan Solen",
     "3.2", "Tillbudsrapport – förskolegård", [], [],
     ["olycka-och-tillbud", "forskola", "arbetsmiljo", "rapport"]),
    ("Skolverket <info@skolverket.example>", "Nya kursplaner",
     "Till huvudmän och rektorer i grundskolan\n\nInformation om ändrade kursplaner i grundskolan från hösten 2027. Regeringen har beslutat om nya kursplaner som börjar gälla den 1 juli 2027. Stödmaterial och webbinarier för lärare finns på skolverket.se från mars.\n\nDet här är ett informationsutskick. Ni behöver inte svara.\n\nSkolverket",
     "3.1", "Information – ändrade kursplaner", [], [],
     ["skolverket", "endast-for-kannedom", "ihp-3-1-undervisning", "via-e-post"]),
]

# Riktiga dokument, en sida var (_pdf skriver bara en sida). Användaren 2026-10-17: inga handlingar som bara är en rubrik.
PDFER = [
    ("""PROTOKOLL
Styrelsemöte i Exempelskolan AB (org.nr 556000-0000)
Datum: 2027-01-20, kl. 17.30–19.15. Plats: Skolans konferensrum, Skolvägen 1, Exempelstad.
Närvarande ledamöter: Anna Ordförande (ordförande), Lars Ledamot, Bo Beslutsfattare.
Övriga: Rita Registrator (sekreterare), Maria Holm (rektor, punkt 4–7).

§ 1 Mötets öppnande
Ordföranden öppnade mötet och konstaterade att styrelsen är beslutsför.

§ 2 Val av justerare och godkännande av dagordningen
Lars Ledamot valdes att justera protokollet. Dagordningen godkändes.

§ 3 Föregående protokoll
Protokollet från mötet 2026-12-01 lades till handlingarna.

§ 4 Ekonomisk rapport
Rektorn redovisade utfallet för 2026. Intäkterna blev 41,2 mnkr och resultatet före bokslutsdispositioner
0,9 mnkr. Budgeten för 2027 bygger på 412 elever och grundbeloppen från Exempelstad och Grannby kommun.
Beslut: Styrelsen godkänner budgeten för 2027.

§ 5 Rektorns rapport
Elevantalet är 409 i förskoleklass till åk 9 och 38 barn i förskolan. Fem anmälningar om kränkande
behandling kom in under hösten. Alla är utredda och åtgärdade. Frånvaron i åk 7–9 har ökat något.
Elevhälsan har en plan för uppföljningen.

§ 6 Skolinspektionens begäran om yttrande (dnr 2027:1234)
Skolinspektionen har tagit emot ett klagomål och vill ha huvudmannens yttrande senast 2027-03-15.
Beslut: Rektorn får i uppdrag att ta fram ett förslag till yttrande till nästa möte.

§ 7 Fritidshemmets organisation
Rektorn presenterade förslaget att slå ihop fritidshemmets två avdelningar från höstterminen 2027.
Facket har begärt förhandling enligt 11 § MBL. Beslut: Frågan bordläggs tills förhandlingen är klar.

§ 8 Lokaler
Fastighetsägaren servar ventilationen i hus B den 20 februari. Salarna B1–B4 används inte den dagen.
Informationen noterades.

§ 9 Delegationsordning
Styrelsens beslut från 2026-12-01 om delegation att besluta om utlämnande av allmänna handlingar gäller.
Ingen ändring.

§ 10 Nästa möte och avslutning
Nästa möte är 2027-03-10 kl. 17.30. Ordföranden avslutade mötet.

Vid protokollet: Rita Registrator
Justeras: Anna Ordförande, ordförande          Lars Ledamot, justerare""",
     "Protokoll – styrelsemöte januari", "9.9", ["protokoll", "styrelsen", "styrelse-och-ledning"]),
    ("""UTREDNING AV KRÄNKANDE BEHANDLING (6 kap. 10 § skollagen)
Exempelskolan F–9, åk 4B. Utredningen påbörjad 2027-02-02, avslutad 2027-02-09.
Utredare: Maria Holm, rektor, och Per Lund, kurator.

Anmälan
Vårdnadshavare anmälde 2027-02-01 att Elsa Svensson, åk 4B, under tre veckor har blivit
knuffad och kallad fula saker på rasterna. Mentorn anmälde samma dag till rektorn, som anmälde till huvudmannen.

Vad utredningen har gjort
- Samtal med eleven (2027-02-02) tillsammans med kuratorn.
- Samtal med den andra eleven i klassen, Noah
  Berg, åk 4B (2027-02-03), och med hans vårdnadshavare per telefon.
- Samtal med rastvärdarna och mentorn (2027-02-04).
- Genomgång av rastvaktsschemat för vecka 3–5.

Vad som har hänt
Eleverna och rastvärdarna beskriver samma sak. Vid fotbollsplanen har eleven vid flera tillfällen blivit
knuffad och fått öknamn. Det har skett när ingen vuxen fanns nära planen. Den andra eleven har berättat
vad som har hänt och säger att han förstår att det var fel.

Bedömning
Skolan bedömer att eleven har blivit utsatt för kränkande behandling enligt 6 kap. 3 § skollagen.

Åtgärder
1. Samtal med båda eleverna och deras vårdnadshavare. Klart 2027-02-05.
2. En extra rastvakt vid fotbollsplanen på förmiddagsrasten från vecka 6.
3. Mentorn följer upp med eleven varje vecka i fyra veckor.
4. Klassen arbetar med värdegrundsfrågor på mentorstiden under februari.

Uppföljning
Kuratorn och mentorn följer upp 2027-03-05. Ärendet avslutas när åtgärderna har haft effekt.

Exempelstad 2027-02-09
Maria Holm, rektor                    Per Lund, kurator""",
     "Utredning – kränkande behandling – åk 4B", "3.3", ["utredning", "krankande-behandling", "grundskola-4-6"]),
    ("""KVALITETSRAPPORT 2026
Exempelskolan AB – Förskolan Solen och Exempelskolan F–9
Fastställd av styrelsen 2027-01-20. Underlag för huvudmannens systematiska kvalitetsarbete (4 kap. skollagen).

1. Sammanfattning
Måluppfyllelsen har ökat i åk 9. Trygghet och studiero är fortsatt goda i F–6 men har försämrats något i åk 7–9.
Huvudmannen prioriterar studiero och närvaro i åk 7–9 under 2027.

2. Måluppfyllelse
Andel elever i åk 9 med godkänt betyg i alla ämnen: 84 % (2025: 79 %).
Genomsnittligt meritvärde i åk 9: 236 (2025: 229).
Andel elever i åk 3 som klarade de nationella proven i svenska: 91 %. I matematik: 87 %.

3. Trygghet och studiero
Elevenkäten (svarsfrekvens 88 %): 92 % i åk 4–6 och 81 % i åk 7–9 känner sig trygga i skolan.
Andelen i åk 7–9 som upplever studiero på lektionerna minskade från 74 % till 69 %.
Skolan tog emot 14 anmälningar om kränkande behandling. Alla utreddes inom två veckor.

4. Närvaro
Den genomsnittliga frånvaron var 6,8 % (2025: 6,1 %). Ökningen finns främst i åk 7–9.

5. Förskolan
Föräldraenkäten visar att 95 % är nöjda med verksamheten. Barngrupperna har i snitt 15 barn.

6. Analys
Fler behöriga lärare i matematik har gett bättre resultat. Den minskade studieron i åk 7–9 hänger
enligt lärarna ihop med stora grupper och många byten av lärare under vårterminen.

7. Åtgärder 2027
- Två lärare i åk 7–9 i stället för en på lektioner med stora grupper i matematik och svenska.
- Gemensamma ordningsregler som eleverna har varit med och tagit fram.
- Elevhälsan följer upp frånvaron varje månad och kontaktar hemmet efter tre dagars ogiltig frånvaro.

Maria Holm, rektor""",
     "Kvalitetsrapport 2026", "3.1", ["kvalitet-och-uppfoljning", "rapport"]),
]


def _motivering(lagrum, falt):
    """AI:ns skäl i demon, som registratorn ser på sidan för handlingen."""
    if not lagrum:
        return "Inga känsliga uppgifter. Inget döljs i diariet."
    t = f"Innehållet kan omfattas av {', '.join(lagrum)}. Markeringen är inget beslut."
    if "avsandare" in falt:
        t += " Avsändarens namn tillsammans med beskrivningen visar vem det gäller, så avsändaren döljs i diariet."
    return t + " Beskrivningen är neutral och kan synas."


def _eml(i, fran, amne, text):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = fran, "arkiv@skolan.example", amne
    m["Date"] = f"Mon, {1 + i:02d} Feb 2027 08:{10 + i:02d}:00 +0100"
    m["Message-ID"] = f"<demo-{i}@example.se>"
    m.set_content(text)
    return m.as_bytes()


def _pdf(text):
    """Texten som PDF. Får den inte plats på en sida fortsätter den på nästa."""
    import pymupdf
    # Den inbyggda Helvetica har inget tankstreck: det blev "?" i PDF:en (genomgång 2026-12-05, G32).
    d, rader = pymupdf.open(), text.replace("–", "-").split("\n")
    ruta = pymupdf.Rect(50, 50, 545, 792)
    while rader:
        n = len(rader)
        while n > 1 and pymupdf.open().new_page().insert_textbox(ruta, "\n".join(rader[:n]), fontsize=11) < 0:
            n -= 1
        d.new_page().insert_textbox(ruta, "\n".join(rader[:n]), fontsize=11)
        rader = rader[n:]
    return d.tobytes()


def seed(katalog, tom=False):
    os.makedirs(katalog, exist_ok=True)
    db_path = os.path.join(katalog, "d.db")
    os.environ["DIARIUM_DB"] = db_path
    os.environ["DIARIUM_STORE"] = os.path.join(katalog, "obj")
    from diarium.db import connect, init_db, logg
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
    # Demo: två inlämningsmappar, så att inlämningen går att testa direkt efter en nollställning (användaren 2026-10-19).
    # Mapparna får inte ligga i databas- eller filmappen; sys.argv[0] är katalogen enligt usage-stigen ovan.
    if not tom:
        # Roten för demo-mapparna: DIARIUM_DEMO_INLAMNING, annars ~/.diarium-demo-inlamning.
        rot = os.environ.get("DIARIUM_DEMO_INLAMNING") or os.path.expanduser("~/.diarium-demo-inlamning")
        inlamningsmappar = []
        for under, beskr, kanal in [("skannat", "Scannade brev och avier till expeditionen", "SKANNER"),
                                    ("mejl", "Sparade mejl och bilder som ska registreras", "UPPLADDNING")]:
            os.makedirs(os.path.join(rot, under), exist_ok=True)
            inlamningsmappar.append({"sokvag": os.path.join(rot, under), "beskrivning": beskr,
                                     "kanal": kanal, "tid": "", "behall": False, "aktiv": True})
        conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('inlamningsmappar', ?)",
                     (json.dumps(inlamningsmappar, ensure_ascii=False),))
        conn.commit()
    store = Store(os.environ["DIARIUM_STORE"])
    for namn, roll, kod, ref in ANVANDARE + [LEDAMOT]:
        conn.execute("INSERT INTO anvandare (namn, roll, token_hash, delegation_ref, aktiv, uppdrag) VALUES (?, ?, ?, ?, 1, ?)",
                     (namn, roll, hashlib.sha256(kod.encode()).hexdigest(), ref, UPPDRAG.get(namn)))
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
    # Som AI-stödet gör vid ett registerutdrag: söker på avsändarens adress och namnet i brevet (BV9). Förut sade
    # demon att AI-stödet inte hade något att söka på, fast mejlet har både namn och adress (G19, genomgång 2026-12-05).
    s.begaran_ai_klar(conn, 2, sokord=["anders.berg@example.se", "Anders Berg"], sokande="Anders Berg",
                      ai_sokplatser="diariets uppgifter, dokumentens text och ärendenas deltagare")
    # Karin Svensson begär utredningen om sin dotter. Begäran kommer som ett vanligt mejl; AI:n sammanfattar det.
    karin = ingest(conn, store, _eml(20, HANDLINGAR[0][0], "Utredningen om Elsa",
                   "Hej!\n\nJag begär att få ta del av utredningen om min dotter Elsa i 4B. Det gäller utredningen "
                   "som skolan gjorde efter min anmälan i november om att hon blev knuffad på rasterna.\n\n"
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
    # En godkänd maskning (analysen 2026-11-02, 1.3): telefonnumret i anmälan om kränkande behandling. Då går det att
    # visa hur en maskad handling ser ut i utlämningen och i det maskade utdraget. Beslutsfattaren har godkänt den.
    anm_pdf = conn.execute("SELECT id FROM fil WHERE handling_id = ? AND mime = 'application/pdf' ORDER BY id DESC LIMIT 1",
                           (ids[0],)).fetchone()
    if anm_pdf:
        s.maskning_foresla(conn, anm_pdf[0], [{"text": "070-214 55 18", "lagrum": "OSL 23:2 st.2"}], store=store)
        with conn:
            for (mid,) in conn.execute("SELECT id FROM maskning WHERE fil_id = ? AND status = 'FORSLAG'", (anm_pdf[0],)).fetchall():
                conn.execute("UPDATE maskning SET status = 'GODKAND' WHERE id = ?", (mid,))
                logg(conn, "ANVANDARE", "UPDATE", "maskning", mid, efter=json.dumps({"status": "GODKAND"}), aktor_id=str(bo))
    # Förslag utan handling visas inte för registratorn (G35, rita-U4). Simundervisning ligger kvar som ett sådant.
    s.tagg_foresla(conn, "Simundervisning", "amne", "Flera handlingar om simskola saknar ämnestagg.")
    s.tagg_foresla(conn, "Läxhjälp", "amne", "Vårdnadshavaren frågar om läxor medan eleven är sjuk.", handling_id=ids[3])
    s.tagg_foresla(conn, "Kursplaner", "amne", "Information om ändrade kursplaner saknar ämnestagg.", handling_id=ids[11])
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
    # Gäller från dagen då det skrevs under. Förut stod 2027-01-01: beslutet hade då väntat till nyår (pass 03, punkt 11).
    did = delegation.skapa_utkast(conn, [bo], "2026-12-01", rita)
    underskrivet = s.pdf_fran_markdown(delegation.utkast_text(conn, delegation.utkast(conn)) +
                                       "\n\n(Skannad kopia. Underskriven 2026-12-01 av Anna Ordförande, Lars Ledamot och Bo Beslutsfattare.)")
    delegation.registrera(conn, store, did, underskrivet, "delegationsbeslut_2026-12-01.pdf", "application/pdf",
                          rita, bekraftar=True)
    conn.execute("UPDATE notis SET lest = 1 WHERE handling_id = (SELECT handling_id FROM delegation WHERE id = ?)", (did,))
    conn.commit()
    # Skolregistret: den påhittade demoskolan (elever, klasser, mentorer), så att Elevkort går att prova utan Google.
    from diarium import skolregister
    skolregister.demo_seed(conn)
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.close()
    return db_path


_MALL_SCHEMA_VER = {}
_MALL_MANIFEST = {}


def _hardlink_eller_kopiera(src, dst):
    try:
        os.link(src, dst)
    except OSError:
        shutil.copyfile(src, dst)


def _mall_manifest(mall):
    """Cachar mapp- och fillistan för en seedmall en gång per worker så seed_kopia slipper os.scandir/copystat."""
    m = _MALL_MANIFEST.get(mall)
    if m is not None:
        return m
    obj_dirs, obj_filer, andra_dirs, andra_filer = [], [], [], []
    for namn in os.listdir(mall):
        if namn == ".ready":
            continue
        src = os.path.join(mall, namn)
        if namn == "obj" and os.path.isdir(src):
            obj_dirs.append("obj")
            for rot, under, filer in os.walk(src, followlinks=True):
                rel_rot = os.path.relpath(rot, mall)
                for u in under:
                    obj_dirs.append(os.path.join(rel_rot, u))
                for f in filer:
                    obj_filer.append((os.path.join(rot, f), os.path.join(rel_rot, f)))
        elif os.path.isdir(src):
            andra_dirs.append(namn)
            for rot, under, filer in os.walk(src, followlinks=True):
                rel_rot = os.path.relpath(rot, mall)
                for u in under:
                    andra_dirs.append(os.path.join(rel_rot, u))
                for f in filer:
                    andra_filer.append((os.path.join(rot, f), os.path.join(rel_rot, f)))
        else:
            andra_filer.append((src, namn))
    m = (obj_dirs, obj_filer, andra_dirs, andra_filer)
    _MALL_MANIFEST[mall] = m
    return m


def seed_kopia(katalog, mall):
    """Kopierar en redan seedad katalog (mallen) till en ny katalog och pekar om miljön dit.

    Samma resultat som seed(): DIARIUM_DB och DIARIUM_STORE pekar på den nya katalogen, och
    db-sökvägen returneras. Innehållsadresserade filer i obj/ hårdlänkas (de ändras aldrig),
    d.db kopieras och förregistreras i db._KLARA så att init_db inte körs i onödan per test.
    """
    os.makedirs(katalog, exist_ok=True)
    obj_dirs, obj_filer, andra_dirs, andra_filer = _mall_manifest(mall)
    for rel in obj_dirs:
        os.makedirs(os.path.join(katalog, rel), exist_ok=True)
    for src, rel in obj_filer:
        _hardlink_eller_kopiera(src, os.path.join(katalog, rel))
    for rel in andra_dirs:
        os.makedirs(os.path.join(katalog, rel), exist_ok=True)
    for src, rel in andra_filer:
        shutil.copyfile(src, os.path.join(katalog, rel))
    db_path = os.path.join(katalog, "d.db")
    os.environ["DIARIUM_DB"] = db_path
    os.environ["DIARIUM_STORE"] = os.path.join(katalog, "obj")
    # Förregistrera den nykopierade databasen i db._KLARA: mallen har redan kört init_db(),
    # och ändrar ett test schemat senare ökar PRAGMA schema_version så init_db() körs igen.
    ver = _MALL_SCHEMA_VER.get(mall)
    if ver is None:
        import sqlite3 as _sq
        _c = _sq.connect(f"file:{os.path.join(mall, 'd.db')}?mode=ro", uri=True)
        try:
            ver = _c.execute("PRAGMA schema_version").fetchone()[0]
        finally:
            _c.close()
        _MALL_SCHEMA_VER[mall] = ver
    from diarium import db as _db_mod
    st = os.stat(db_path)
    _db_mod._KLARA.add((os.path.realpath(db_path), st.st_ino, ver))
    return db_path


def main(katalog=None):
    argv = [a for a in sys.argv[1:] if a != "--tom"]
    katalog = katalog or (argv[0] if argv else None)
    if not katalog:
        print("Användning: seed_demo.py <katalog> [--tom]")
        return 1
    print("Databas:", seed(katalog, tom="--tom" in sys.argv[1:]))
    if "--tom" not in sys.argv[1:]:
        import sqlite3 as _sq
        _c = _sq.connect(os.path.join(katalog, "d.db"))
        with _c:
            # Sätt demodomen och synka demopersonalens adresser FÖRE extra/EHT/nya flöden så allt via Porten matchar.
            _c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('eht_anmal_doman', 'exempelskolan.se')")
            _c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('lamna_in', '1')")
            _c.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('portal', 'pa')")
            _c.execute(
                "UPDATE person SET epost = replace(epost, '@demo.skola.se', '@exempelskolan.se') "
                "WHERE kalla = 'DEMO' AND typ = 'PERSONAL' AND epost LIKE '%@demo.skola.se'"
            )
        _c.close()
        # Styrdokument + fastställd IHP först, så att bevaras_till beräknas mot skolans riktiga IHP.
        from seed_demo_styrdok import fyll as fyll_sd
        print(f"  + {fyll_sd(katalog)} underskrivna styrdokument")
        # Fler aktuella, IHP-korrekta handlingar + normalisering av grundhandlingarna.
        from seed_demo_extra import fyll
        print(f"  + {fyll(katalog)} aktuella IHP-klassade handlingar")
        # Elevärenden med dagens arbetsgång; det gamla kränkningsärendet i diariet tas bort (användaren 2026-10-25).
        from seed_demo_eht import fyll as fyll_eht
        print("  + %d elevärenden (%d gamla handlingar borttagna)" % fyll_eht(katalog))
        # Nyare funktioner: omhändertagna föremål, personaluppgifter, GDPR-radering, klagomål, tjänstebegäran, filinlämning.
        from seed_demo_nytt import fyll as fyll_nytt
        print(f"  + {fyll_nytt(katalog)} nyare funktionsflöden (föremål, personaluppgifter, GDPR-radering, klagomål, tjänst)")
    for namn, roll, kod, _ in ANVANDARE:
        print(f"  {roll}: namn={namn!r} kod={kod}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
