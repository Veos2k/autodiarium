"""Klagomål, övriga ärenden, Personalingången, styrelsen, det öppna diariet och revisorn."""
import json
import re
from datetime import datetime

import dokument as dok
from handlingar import SKOLAN
from motor import SE, om, steg
from skolan import REGISTRATOR


def _arende(d, vem, typ, rubrik, *handlingar, **extra):
    aid = d.som(vem).post("/api/arenden", {"typ": typ, "rubrik": rubrik, **extra}).json()["id"]
    nr = d.rad("SELECT arende_nr FROM arende WHERE id = ?", aid)
    d.som("Rita")
    for h in handlingar:
        d.post(f"/api/handlingar/{d.v[h]}/arende", {"arende_nr": nr})
    return aid


def _uppgift(d, aid, text, dagar, vem=None, person=None, instruktion=""):
    ansvarig = f"person:{d.person(person)}" if person else str(d.konto(vem)["id"])
    d.post(f"/api/arenden/{aid}/uppgift", {"text": text, "ansvarig": ansvarig, "tidsmal_at": om(dagar), "instruktion": instruktion})


# --- Klagomål till styrelsen, ett i varje steg --------------------------------------------------------------------------
def _klagomal(d, nyckel, rubrik, namn, omrade, text, kontakt, enhet="Åsmyraskolan F–9", mottagare="HUVUDMAN"):
    """Föräldern mejlar styrelsen eller skolan. Rita registrerar klagomålet med mejlet som handling."""
    nu = datetime.now(SE).replace(microsecond=0)
    mejl = dok.eml(f"{namn} <{kontakt}>", f"Klagomål: {rubrik}", text + f"\n\nMed vänlig hälsning\n{namn}", nu, REGISTRATOR)
    d.som("Rita")
    if mottagare == "HUVUDMAN":
        aid = d.post("/api/klagomal", {"rubrik": rubrik, "omrade": omrade, "kanal": "E-post", "inkom_at": om(0), "vad": rubrik, "kontakt": f"{namn}, {kontakt}"},
                     {"filer": (f"{nyckel}.eml", mejl, "application/eml")}).json()["id"]
        d.post(f"/api/klagomal/{aid}/falt", {"enhet": enhet})
    else:
        from diarium import service as s
        from diarium.intake import ingest
        hid = ingest(d.conn, d.store, mejl, f"{nyckel}.eml", "application/eml", kanal="MEJL")
        s.klassa(d.conn, hid, "inkommen_handling", "ALLMAN", "3.2", "INKOMMEN", nu.isoformat(), f"{namn} <{kontakt}>", "Skolan",
                 f"Klagomål: {rubrik}", [], [], "Inga känsliga uppgifter.", aktor=("AI", None), sakerhet={"niva": "GRON", "skal": ["Tydlig handling."]})
        d.post("/api/granska", {"handling_ids": [str(hid)]})
        d.v[nyckel + "_mejl"] = hid
        aid = _arende(d, "Rita", "KLAGOMAL_SKOLA", rubrik, nyckel + "_mejl", omrade=omrade)
    d.v[nyckel] = aid


def _tvatta(d, aid):
    """AI-stödet tar bort namnen, och registratorn godkänner texten som styrelsen får se."""
    import asyncio
    from diarium import klagomal
    assert asyncio.run(klagomal.anonymisera(d.conn, aid)), "tvätten gick inte (kräver språkmodellen, DEMO_AI_URL)"
    rader = klagomal.att_godkanna(d.conn, aid)
    if rader:
        d.som("Rita").post(f"/api/klagomal/{aid}/tvatt", {"summa": klagomal.godkann_summa(rader)})


def _steg(d, vem, aid, namn, **data):
    d.som(vem).post(f"/api/klagomal/{aid}/steg", {"steg": namn, **data})


KLAGOMAL = {
    "k_mat": ("Specialkosten når inte köket", "Åsa Kjellberg", "MALTIDER", "Min dotter Tuva Kjellberg i 9A har celiaki. Tre gånger i oktober fick hon mat med vetemjöl och blev sjuk. Köket säger att de inte har fått hennes intyg, men jag har lämnat det två gånger.", "asa.kjellberg@post.example"),
    "k_hall": ("Kallt vatten i idrottshallens duschar", "Mikael Sundin", "LOKALER", "Vattnet i duscharna i idrottshallen har varit iskallt sedan september. Lova i 3A vill inte vara med på idrotten längre. Jag har pratat med vaktmästaren två gånger.", "mikael.sundin@post.example"),
    "k_vikarie": ("Många vikarier i matematik i åk 8", "Lisbeth Wester", "UNDERVISNING", "Åttorna har haft nio olika vikarier i matematik den här terminen. Isak har inte fått något prov rättat sedan augusti. Hur ska han kunna få betyg?", "lisbeth.wester@post.example"),
    "k_ny": ("Rektorns bemötande i telefon", "Gustaf Norén", "BEMOTANDE", "Rektorn Bo Beslutsfattare lade på luren när jag ringde om min dotter Smilla. Jag har mejlat tre gånger utan svar. Så får man inte bemöta föräldrar.", "gustaf.noren@post.example"),
}


@steg(39, "18:20", ai=True)
def klagomal_mat(d):
    """Styrelsen hittade en brist, rektorn åtgärdade den och styrelsen ska bedöma åtgärden."""
    _klagomal(d, "k_mat", *KLAGOMAL["k_mat"])
    _tvatta(d, d.v["k_mat"])


@steg(35, "10:00", ai=True)
def klagomal_mat_yttrande(d):
    aid = d.v["k_mat"]
    _steg(d, "Hugo", aid, "kvittera")
    _steg(d, "Hugo", aid, "jav_kontrollera")
    _steg(d, "Hugo", aid, "begar_yttrande", yttrande_senast=om(10))
    _steg(d, "Bo", aid, "yttrande", yttrande_text="Intyget fanns på expeditionen men skickades aldrig till köket. Det är skolans fel. Köket har nu fått alla intyg.")
    _tvatta(d, aid)


@steg(29, "17:30", ai=True)
def klagomal_mat_beslut(d):
    aid = d.v["k_mat"]
    _steg(d, "Hugo", aid, "underlag")
    _steg(d, "Hugo", aid, "beslut", beslut_typ="BRIST", beslut_motivering="Skolan saknar en rutin för hur intyg om specialkost når köket. Rektorn ska ta fram en skriftlig rutin.",
          beslutsform="SAMMANTRADE", protokoll="Styrelsemöte nr 7, § 5", atgard_senast=om(30))
    _steg(d, "Hugo", aid, "aterkoppling", besked_text="Hej! Styrelsen har prövat ditt klagomål. Skolan har brustit och ska ta fram en rutin för specialkost.", besked_satt="REGISTRATOR")


@steg(5, "11:10", ai=True)
def klagomal_mat_atgardat(d):
    _steg(d, "Bo", d.v["k_mat"], "atgardad", atgard_text="Expeditionen skickar intyget till köket samma dag och köket kvitterar. Rutinen gäller sedan i måndags. Alla 14 intyg är kontrollerade.")
    _tvatta(d, d.v["k_mat"])


@steg(14, "20:10", ai=True)
def klagomal_hall(d):
    """Yttrandet har kommit. Styrelsen ska besluta."""
    _klagomal(d, "k_hall", *KLAGOMAL["k_hall"])
    aid = d.v["k_hall"]
    _tvatta(d, aid)
    _steg(d, "Hugo", aid, "kvittera")
    _steg(d, "Hugo", aid, "jav_kontrollera")
    d.som("Hugo").post(f"/api/klagomal/{aid}/fraga", {"text": "När gjordes den första felanmälan?"})
    _steg(d, "Hugo", aid, "begar_yttrande", yttrande_senast=om(12))


@steg(8, "09:50", ai=True)
def klagomal_hall_yttrande(d):
    aid = d.v["k_hall"]
    d.som("Bo").post(f"/api/klagomal/{aid}/fraga/{d.rad('SELECT id FROM klagomal_fraga WHERE arende_id = ?', aid)}/svar", {"svar": "Den 14 september. Fastighetsägaren beställde en ny ventil i oktober."})
    _steg(d, "Bo", aid, "yttrande", yttrande_text="Varmvattnet har varit trasigt sedan september. Hyresvärden har beställt en ventil som kommer i januari. Eleverna får duscha i hus B under tiden.")
    _tvatta(d, aid)


@steg(6, "21:00", ai=True)
def klagomal_vikarie(d):
    """Väntar på rektorns yttrande. En ledamot har anmält jäv."""
    _klagomal(d, "k_vikarie", *KLAGOMAL["k_vikarie"])
    aid = d.v["k_vikarie"]
    _tvatta(d, aid)
    _steg(d, "Hugo", aid, "kvittera")
    d.som("Hugo").post(f"/api/klagomal/{aid}/jav", {"namn": "Lena Ledamot", "skal": "Hennes son går i samma klass."})
    _steg(d, "Hugo", aid, "begar_yttrande", yttrande_senast=om(9))


@steg(1, "20:40", ai=True)
def klagomal_nytt(d):
    """Nytt. AI-stödet har tagit bort namnen, och Rita ska läsa texten innan styrelsen ser den."""
    import asyncio
    from diarium import klagomal
    _klagomal(d, "k_ny", *KLAGOMAL["k_ny"])
    asyncio.run(klagomal.anonymisera(d.conn, d.v["k_ny"]))


@steg(3, "08:15")
def klagomal_till_skolan(d):
    """Till skolan, inte styrelsen: Bo bekräftar och svarar själv."""
    _klagomal(d, "k_skola", "Förskolan stängde tidigare utan besked", "Emma Sjölund", "ORGANISATION", "Förskolan stängde klockan 16 i fredags utan att säga till i förväg. Jag fick lämna ett viktigt möte. Hur ska vi få veta sådant?", "emma.sjolund@post.example", "Förskolan Kotten", "SKOLA")


# --- Övriga ärenden -----------------------------------------------------------------------------------------------------
@steg(33, "15:00")
def olyckan(d):
    aid = _arende(d, "Rita", "OLYCKA", "Lös basketkorg i idrottshallen", "tillbud_idrott")
    _uppgift(d, aid, "Kontrollera fästena på alla basketkorgar", 5, person="Leif Granat", instruktion="Skriv vad du såg och ta en bild på varje fäste.")
    uid = d.rad("SELECT MAX(id) FROM arende_uppgift WHERE arende_id = ?", aid)
    d.personal("Leif Granat").post(f"/lamna-in/mina/uppgift/{uid}/klar", {"svar_text": "Alla sex korgarna är kontrollerade. Två fick nya skruvar."})
    d.som("Rita")
    _uppgift(d, aid, "Skriv in kontroll av korgarna i skyddsronden", 85, vem="Bo")


@steg(24, "10:20")
def skadegorelsen(d):
    aid = _arende(d, "Rita", "SKADEGORELSE", "Krossade fönster i förrådet", "polis")
    d.post(f"/api/arenden/{aid}/uppgift", {"text": "Skicka fakturan till försäkringsbolaget", "ansvarig": str(d.konto("Rita")["id"]), "tidsmal_at": om(45)})
    d.v["skada"] = aid


@steg(17, "11:15")
def skadegorelsen_faktura(d):
    d.som("Rita").post(f"/api/handlingar/{d.v['klotterfaktura']}/arende", {"arende_nr": d.rad("SELECT arende_nr FROM arende WHERE id = ?", d.v["skada"])})


@steg(39, "09:00")
def tillsynen(d):
    """Skolinspektionen väntar på svar. Handlingarna i en tillsyn får inte gallras."""
    aid = _arende(d, "Rita", "TILLSYN", "Skolinspektionens granskning – kränkande behandling", "skolinsp")
    _uppgift(d, aid, "Skriv redovisningen till Skolinspektionen", 77, vem="Bo")


@steg(27, "14:00")
def rekryteringen(d):
    aid = _arende(d, "Rita", "PERSONAL", "Rekrytering – lärare i matematik åk 7–9", "larare", "larare2")
    _uppgift(d, aid, "Boka intervjuer", 56, vem="Bo")


@steg(22, "13:00")
def avtalen(d):
    """Två ärenden som hör ihop, och ett som är klart."""
    aid = _arende(d, "Rita", "AVTAL", "Elevdatorer – avtal med Larmtorp Data", "itavtal")
    kok = _arende(d, "Rita", "AVTAL", "Skolmåltider – förlängt avtal", "kokavtal")
    d.post(f"/api/arenden/{aid}/lank", {"arende_nr": d.rad("SELECT arende_nr FROM arende WHERE id = ?", kok)})
    d.post(f"/api/arenden/{kok}/avsluta", {"anteckning": "Avtalet är förlängt ett år."})


@steg(1, "14:30")
def incidenten(d):
    """Klockan går: IMY ska få anmälan inom 72 timmar."""
    aid = d.som("Rita").post("/api/arenden", {"typ": "PU_INCIDENT", "rubrik": "Klasslista skickad till fel mottagare"}).json()["id"]
    d.post("/api/skapa/anteckning", {"rubrik": "Klasslista 6A skickad till fel adress", "typ": "TELEFON", "datum": om(0), "klockslag": "13:10", "arende_id": str(aid), "med_vem": "Farida Rahimi",
           "text": "Farida Rahimi skickade klasslistan för 6A till en förälder i stället för till vikarien. Listan har namn på fyra elever och fem vårdnadshavare. Föräldern har raderat mejlet och bekräftat det skriftligt.", "nasta_steg": "Bedöm om incidenten ska anmälas till IMY."})


@steg(8, "11:30")
def raderingen(d):
    """Begäran om radering: färdig att svara på."""
    from diarium import gdpr_radering, service as s
    rita = d.konto("Rita")
    aid = s.arende_skapa(d.conn, gdpr_radering.STANDARD_RUBRIK, typ="GDPR_RADERING", aktor=("ANVANDARE", str(rita["id"])))
    gdpr_radering.registrera_begaran(d.conn, d.store, aid, rita, vad="Jag vill att skolan raderar min ansökan och mitt CV. Jag fick inte jobbet.", kontakt="viktor.rask@post.example", kanal="MEJL")


# --- Personalingången ---------------------------------------------------------------------------------------------------
@steg(7, "11:40")
def tjanst_utlamnad(d):
    """Farida har fått protokollet. Det syns på hennes sida i sju dagar."""
    d.personal("Farida Rahimi").post("/lamna-in/tjanst", {"uppdrag": "UNDERVISAR", "vad": "Anteckningarna från arbetslagets möte om friluftsdagen.", "varfor": "Jag ska boka bussen."})
    tid = d.rad("SELECT MAX(id) FROM tjanstebegaran")
    d.som("Bo").post(f"/api/tjanst/{tid}/beslut", {"atgard": "lamna", "handling_id": [str(d.v["motesant"])], "behov": "1"})


@steg(2, "15:20")
def tjanst_vantar(d):
    """Mentorn vill läsa en utredning. Behöver han hela? AI-stödet i demon föreslår handlingar."""
    d.personal("Stefan Brink").post("/lamna-in/tjanst", {"uppdrag": "UNDERVISAR", "vad": "Utredningen om det som hände i omklädningsrummet i 6A.", "varfor": "Jag är idrottslärare och ska ha en vuxen i omklädningsrummet varje lektion."})


def _foremal(d, vem, elev, sak, text, ater, **extra):
    d.personal(vem).post("/lamna-in/foremal", {"person_id": d.person(elev), "foremal": sak, "beskrivning": text, "grund": "STORANDE", "aterlamnande": ater, **extra})
    return d.rad("SELECT MAX(id) FROM arende")


@steg(4, "10:50")
def mobilen(d):
    aid = _foremal(d, "Patrik Holst", "Smilla Norén", "Mobiltelefon", "Eleven filmade klasskamrater på lektionen och slutade inte efter två tillsägelser. Telefonen låstes in i lärarrummet.", "SKOLDAGENS_SLUT")
    uid = d.rad("SELECT id FROM arende_uppgift WHERE arende_id = ? AND klar_at IS NULL", aid)
    d.post(f"/lamna-in/mina/uppgift/{uid}/klar", {"svar_text": "Eleven fick tillbaka telefonen klockan 15.10."})


@steg(1, "12:35")
def vejpen(d):
    """Återlämnas till vårdnadshavaren inom fyra dagar. Väntar hos Marie."""
    _foremal(d, "Marie Dahlgren", "Ludvig Ström", "Vejp", "Eleven använde en vejp på toaletten i hus B. Den ligger inlåst på expeditionen.", "VARDNADSHAVARE")


@steg(0, "08:20")
def filen_fran_fritids(d):
    """En fil från personalen. AI-stödet i demon bedömer om den ska in i diariet."""
    d.personal("Emil Kvist")
    r = d.post("/lamna-in", {"vad": "Protokoll från fritidsrådet, skrivet av barnen och mig.", "riktning": "UPPRATTAD", "kanal": "", "datum": om(0)},
               {"filer": ("fritidsrad.docx", dok.docx("# Fritidsrådet\nBarnen vill ha fler legobitar, varm choklad på fredagar och att klätterställningen sandas när det är halt.\nEmil tar upp klätterställningen med vaktmästaren."), dok.MIME["docx"])})
    token = re.search(r"/lamna-in/bekrafta/([\w-]+)", r.headers.get("location", "") + r.text)
    if token:
        d.post(f"/lamna-in/bekrafta/{token.group(1)}", {"vad": "Protokoll från fritidsrådet, skrivet av barnen och mig.", "riktning": "UPPRATTAD", "kanal": "", "datum": om(0)})


@steg(3, "14:15")
def anteckningen(d):
    d.personal("Mattias Rönn").post("/lamna-in/anteckning", {"steg": "2", "rubrik": "Samtal med vårdnadshavare om läsning", "typ": "TELEFON", "datum": om(0), "klockslag": "13:40", "med_vem": "Elif Yilmaz",
        "text": "Elif Yilmaz ringde. Adam i 3A läser inte hemma. Vi kom överens om tio minuter varje kväll och en ny avstämning efter lovet.", "nasta_steg": "Avstämning i januari.", "person_id": d.person("Adam Yilmaz")})


# --- Det öppna diariet, styrelsen och revisorn --------------------------------------------------------------------------
@steg(4, "08:30")
def oppna_diariet(d):
    """Sju kopior är lästa och godkända. Resten ligger i Ritas kö: en fil med sekretess och färdiga maskningar är med."""
    from diarium import bladdra, service as s
    s.maskning_foresla(d.conn, d.fil(d.v["itavtal"]), [{"text": t, "lagrum": "OSL 31:16"} for t in ("2 940 kr", "352 800 kr", "310 kr", "37 200 kr", "27,7 procent", "900 kr", "108 000 kr")], store=d.store, publik=True)
    ko = bladdra.att_godkanna(d.conn)
    d.som("Rita")
    for n in ("kvalitet", "protokoll_okt", "kursplan", "busstider", "mbl", "bidrag"):
        if d.v[n] in ko:
            d.post(f"/api/handlingar/{d.v[n]}/oppet-kopia", {"summa": bladdra.publik_summa(d.conn, d.v[n])})
    if d.v["ledig"] in ko:
        d.post(f"/api/handlingar/{d.v['ledig']}/oppet-kopia/neka", {"summa": bladdra.publik_summa(d.conn, d.v["ledig"])})


@steg(8, "16:00")
def styrelsens_protokoll(d):
    d.som("Hugo").post("/api/styrelsen/protokoll", {"sammantrade": om(-1), "bekraftar": "1"},
                       {"file": ("protokoll_styrelsen.pdf", dok.med_skannad_underskrift(dok.pdf("# Protokoll, extra styrelsemöte\n\n## § 1 Styrdokument\nStyrelsen fastställer rutinen för begäran om allmän handling.\n\n## § 2 Delegation\nBo Beslutsfattare får besluta om maskning, avslag och förbehåll.", *SKOLAN)), "application/pdf")})


@steg(20, "17:00")
def styrelsen_foljer_upp(d):
    """Styrelsen vill veta mer om ett ärende. Bo ska svara."""
    rid = d.rad("SELECT id FROM huvudman_anmalan WHERE arende_id = ? ORDER BY id DESC", d.v["amira"])
    d.som("Hugo").post(f"/api/huvudman/{rid}/last")
    d.post(f"/api/huvudman/{rid}/begaran", {"text": "Hur säkerställer skolan att vikarier känner till planen mot kränkande behandling?", "senast": om(35)})


@steg(3, "13:20")
def revisorn(d):
    """Rut har granskat tre handlingar i ett stickprov. En hade en avvikelse."""
    d.som("Rut")
    for i, n in enumerate(("kvalitet", "el", "kursplan")):
        d.post("/granskning/spara", {"handling_id": str(d.v[n]), "seed": "41", "antal": "10", "check_1": "OK", "check_2": "Avvikelse" if i == 1 else "OK", "check_3": "OK",
                                     "kommentar": "Fakturan fanns två gånger i diariet." if i == 1 else ""})


@steg(12, "15:45")
def behandlingarna(d):
    d.som("Rita").post("/api/behandlingar", {"namn": "Kameror vid cykelstället", "system": "Fristående kameror", "beskrivning": "Kameror som spelar in på nätterna efter skadegörelsen. Bilderna raderas efter 72 timmar.",
                                             "kriterier": ["3", "7"], "dpia": "ja", "motivering": "Systematisk övervakning av en plats där barn rör sig."})


# --- Ritas kö: allt utom de senaste dagarna är redan godkänt --------------------------------------------------------------
KLASSNING = (("Rutin", "1.1"), ("Omhändertagande", "3.2"), ("Dokumentation av återlämnat", "3.2"), ("Klasslista", "1.2"), ("Samtal med vårdnadshavare", "3.2"))


@steg(2, "15:40")
def ritas_ko(d):
    from diarium import service as s
    ids = []
    for h in d.conn.execute("SELECT h.*, a.rubrik, a.typ FROM handling h LEFT JOIN arende a ON a.id = h.arende_id "
                            "WHERE h.granskad_at IS NULL AND h.makulerad_at IS NULL").fetchall():
        if not h["process_kod"]:
            klagomal = (h["typ"] or "").startswith("KLAGOMAL") and h["riktning"] == "INKOMMEN"
            beskr = f"Klagomål: {h['rubrik']}" if klagomal else h["beskrivning"]
            s.klassa(d.conn, h["id"], "inkommen_handling" if h["riktning"] == "INKOMMEN" else "egen_handling", "ALLMAN",
                     "3.2" if klagomal else next((p for borjan, p in KLASSNING if beskr.startswith(borjan)), "3.3"), h["riktning"],
                     h["inkom_at"] or h["upprattad_at"], h["avsandare"], h["mottagare"], beskr, json.loads(h["sekretess_lagrum"] or "[]"),
                     json.loads(h["sekretess_falt"] or "[]"), "Prövad när handlingen kom in.", aktor=("AI", None),
                     sakerhet={"niva": "GRON", "skal": ["Tydlig handling."]}, upprattad_av=h["upprattad_av"])
        ids.append(h["id"])
    s.granska(d.conn, ids, "Rita Registrator")
