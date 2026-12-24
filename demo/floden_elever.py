"""Elevärendena: kränkning, frånvaro, stöd, förskola, och anmälan på webben. Eva Elevhälsa och Bo Beslutsfattare arbetar."""
from motor import om, steg


def _nytt(d, vem, typ, rubrik, **extra):
    return d.som(vem).post("/api/arenden", {"typ": typ, "rubrik": rubrik, **extra}).json()["id"]


def _dok(d, aid, borjan):
    return d.rad("SELECT id FROM handling WHERE arende_id = ? AND beskrivning LIKE ? ORDER BY id DESC", aid, borjan + "%")


def _handelse(d, aid, namn, allvar, plats, former, vad, direkt, dagar=0):
    d.uppgift(aid, "INFORMERA_REKTOR", {"datum": om(-dagar), "allvar": allvar, "plats": plats, "former": former, "inblandade": namn, "vad": vad, "direkt": direkt})


# --- Tilde, 6A: hela vägen. Tre personer begär utredningen (floden_begaran.py). ---------------------------------------
@steg(24, "13:20")
def tilde_anmals(d):
    aid = d.v["tilde"] = _nytt(d, "Eva", "KRANKNING", "Kränkande behandling, åk 6, omklädningsrummet", allvar="Upprepad kränkning")
    tilde = d.med(aid, "Tilde Hammar", del_roll="UTSATT")
    klara, axel = d.med(aid, "Klara Mattsson", del_roll="UTOVARE"), d.med(aid, "Axel Berg", del_roll="UTOVARE")
    farida = d.med(aid, "Farida Rahimi", "PERSONAL")
    _handelse(d, aid, [tilde, klara, axel, farida], "Upprepad kränkning", "Omklädningsrummet", ["Ord (verbalt)", "Utfrysning"],
              "Tilde Hammar berättade för mentorn Farida Rahimi att Klara Mattsson och Axel Berg har kallat henne för råttan sedan höstlovet. "
              "I går gömde Klara hennes kläder efter idrotten. Tilde fick gå hem i gympakläder.",
              "Farida pratade med Tilde samma dag och ringde hennes pappa. Hon såg till att Tilde fick byta om i ett eget rum.", 1)
    d.som("Bo").post(f"/api/eht/arenden/{aid}/huvudman", {"granskad": "1"})


@steg(17, "14:30")
def tilde_utreds(d):
    aid = d.v["tilde"]
    d.som("Eva")
    d.uppgift(aid, "UTRED", {
        "samtal-0-med": "Tilde Hammar och hennes pappa", "samtal-0-datum": om(-6), "samtal-0-satt": "Möte",
        "samtal-0-text": "Tilde säger att det har pågått sedan höstlovet. Hon har slutat duscha efter idrotten och äter lunch på toaletten. Hon vill att det slutar men är rädd att bli kallad skvallerbytta.",
        "samtal-1-med": "Klara Mattsson", "samtal-1-datum": om(-5), "samtal-1-satt": "Samtal",
        "samtal-1-text": "Klara säger att alla kallar Tilde för det och att kläderna var ett skämt. När hon får höra hur Tilde mår blir hon tyst.",
        "samtal-2-med": "Axel Berg", "samtal-2-datum": om(-5), "samtal-2-satt": "Samtal",
        "samtal-2-text": "Axel erkänner att han har sagt råttan. Han säger att han inte rörde kläderna.",
        "plats": "Omklädningsrummet", "former": ["Ord (verbalt)", "Utfrysning"], "grund": "Nej, ingen diskrimineringsgrund",
        "vad": "Klara Mattsson och Axel Berg har kallat Tilde Hammar för råttan i flera veckor. Klara Mattsson gömde hennes kläder efter en idrottslektion.",
        "bedomning": "Ja, eleven har blivit kränkt",
        "motivering": "Det som talar för:\nAlla tre beskriver samma sak. Det har hänt många gånger.\n\nDet som talar emot:\nAxel säger att han inte gömde kläderna.\n\nSkolans slutsats:\nTilde har blivit utsatt för kränkande behandling av två elever.",
        "vardnadshavare": "Ja"})
    d.v["utredning_tilde"] = _dok(d, aid, "Utredning")
    d.uppgift(aid, "ATGARDER", {
        "atgarder-0-atgard": "Ökad vuxennärvaro på platsen", "atgarder-0-vem": "Stefan Brink", "atgarder-0-senast": om(3),
        "atgarder-1-atgard": "Samtal med vårdnadshavare", "atgarder-1-vem": "Farida Rahimi", "atgarder-1-senast": om(5),
        "atgarder-2-atgard": "Uppföljningssamtal med den utsatta eleven", "atgarder-2-vem": "Eva Elevhälsa", "atgarder-2-senast": om(35)})
    from diarium import service as s
    s.sekretess_forslag_spara(d.conn, d.v["utredning_tilde"], ["OSL 23:2 st.2"], [], "Utredning om kränkande behandling med elevernas namn.", aktor=("AI", None))


@steg(2, "13:40")
def ludvig(d):
    """Våld: larmet gick till rektorn och styrelsen direkt. Bo ska skicka anmälan till huvudmannen."""
    aid = d.v["ludvig"] = _nytt(d, "Eva", "KRANKNING", "Kränkande behandling, åk 8, skolgården", allvar="Allvarlig kränkning", larm="Våld, hot eller brott")
    l, o = d.med(aid, "Ludvig Ström", del_roll="UTSATT"), d.med(aid, "Oliver Lundgren", del_roll="UTOVARE")
    m = d.med(aid, "Marie Dahlgren", "PERSONAL")
    _handelse(d, aid, [l, o, m], "Allvarlig kränkning", "Skolgården", ["Fysiskt (slag, sparkar, knuffar)", "Hot"],
              "Oliver Lundgren i 9A tog stryptag på Ludvig Ström i 8A på lunchrasten och sa att han skulle vänta på honom efter skolan. Två elever filmade.",
              "Marie Dahlgren gick emellan. Skolsköterskan såg röda märken på halsen. Ludvigs mamma hämtade honom. Rektorn ringde Olivers pappa.")


@steg(21, "10:10")
def amira(d):
    """Kränkning från någon i personalen: utredd och åtgärdad, uppföljningen är kvar."""
    aid = d.v["amira"] = _nytt(d, "Bo", "KRANKNING", "Kränkande behandling, åk 9, lektion", allvar="Kränkning av någon i personalen")
    a = d.med(aid, "Amira Haddad", del_roll="UTSATT")
    d.med(aid, "Rana Haddad", "VARDNADSHAVARE")
    _handelse(d, aid, [a], "Kränkning av någon i personalen", "Klassrummet", ["Ord (verbalt)"],
              "Amira Haddad berättar att en vikarie sa inför klassen att hon borde ta av sig sjalen om hon vill ha ett sommarjobb.", "Rektorn pratade med Amira och hennes mamma samma dag. Vikarien fick inte fler pass den veckan.", 1)
    d.post(f"/api/eht/arenden/{aid}/huvudman", {"granskad": "1"})
    d.uppgift(aid, "UTRED", {"samtal-0-med": "Amira Haddad", "samtal-0-datum": om(0), "samtal-0-satt": "Samtal", "samtal-0-text": "Amira är arg och ledsen. Hon vill att vikarien ber om ursäkt.",
              "samtal-1-med": "Vikarien", "samtal-1-datum": om(0), "samtal-1-satt": "Möte", "samtal-1-text": "Vikarien bekräftar vad hon sa och säger att det var välment.",
              "plats": "Klassrummet", "former": ["Ord (verbalt)"], "grund": "Religion eller annan trosuppfattning", "vad": "En vikarie kommenterade elevens sjal inför klassen.",
              "bedomning": "Ja, eleven har blivit trakasserad (diskrimineringslagen)", "motivering": "Uttalandet gällde elevens religion och gjordes inför klassen. Vikarien bekräftar det.", "vardnadshavare": "Ja"})
    d.uppgift(aid, "ATGARDER", {"atgarder-0-atgard": "Egen åtgärd", "atgarder-0-egen": "Vikarien ber eleven om ursäkt, och anlitas inte mer", "atgarder-0-vem": "Bo Beslutsfattare", "atgarder-0-gjord": "Redan gjord", "atgarder-0-senast": om(0)})


@steg(33, "09:45")
def liam(d):
    """Löst på plats och avslutat. AI-stödet i demon gör den anonyma kopian till styrelsen och revisorn."""
    aid = _nytt(d, "Eva", "KRANKNING", "Kränkande behandling, åk 7, matsalen", allvar="Eleven upplever sig kränkt")
    l, h, p = d.med(aid, "Liam Sandberg", del_roll="UTSATT"), d.med(aid, "Hamza Aziz", del_roll="UTOVARE"), d.med(aid, "Patrik Holst", "PERSONAL")
    _handelse(d, aid, [l, h, p], "Eleven upplever sig kränkt", "Matsalen", ["Ord (verbalt)"], "Liam Sandberg och Hamza Aziz bråkade om en plats. Hamza kallade Liam för tjockis.", "Patrik Holst tog med dem ut och pratade med båda.")
    d.uppgift(aid, "UTRED", {"samtal-0-med": "Liam Sandberg och Hamza Aziz", "samtal-0-datum": om(0), "samtal-0-satt": "Samtal", "samtal-0-text": "Hamza bad om ursäkt. Liam säger att de är vänner och att det är okej nu.",
              "plats": "Matsalen", "former": ["Ord (verbalt)"], "grund": "Nej, ingen diskrimineringsgrund", "vad": "Två vänner bråkade om en plats i matkön.", "bedomning": "Nej, det var inte en kränkning",
              "motivering": "Det var en enda gång, eleven bad om ursäkt direkt och ingen av dem vill gå vidare.", "vardnadshavare": "Ja"})
    d.uppgift(aid, "ATGARDER", {"inga": "Läraren löste det direkt. Inget tyder på att det fortsätter."})
    d.uppgift(aid, "FOLJ_UPP", {"fungerar": "Ja, det har slutat", "eleven": "Liam säger att allt är bra.", "nasta": "Avsluta ärendet"})
    d.post(f"/api/arenden/{aid}/avsluta", {"anteckning": "Ett enstaka bråk mellan två vänner. Läraren löste det direkt."})


@steg(13, "08:40")
def casper(d):
    """Frånvaro: utredningen är klar. Bo ska anmäla till huvudmannen och underrätta hemkommunen."""
    aid = d.v["casper"] = _nytt(d, "Eva", "FRANVARO", "Frånvaro, åk 8")
    d.med(aid, "Casper Nyqvist")
    d.med(aid, "Marie Nyqvist", "VARDNADSHAVARE")
    d.uppgift(aid, "UTRED_FRANVARO", {"omfattning": "Över 20 procent", "orsaker": ["Hälsa"], "samtal-0-med": "Casper Nyqvist och hans mamma", "samtal-0-datum": om(0), "samtal-0-satt": "Möte",
              "samtal-0-text": "Casper sover dåligt och spelar på nätterna. Han säger att det är jobbigt att komma tillbaka när han har varit borta. Mamma arbetar natt.",
              "plan": "Casper börjar klockan 10 i två veckor. Kuratorn möter honom vid entrén. Skolsköterskan pratar med honom om sömn."})
    d.v["utredning_casper"] = _dok(d, aid, "Utredning")


@steg(16, "11:00")
def ibrahim(d):
    """Särskilt stöd: utredningen är klar och rektorn ska besluta om åtgärdsprogram."""
    aid = _nytt(d, "Eva", "ELEVHALSA", "Särskilt stöd, åk 4", stod_steg="1")
    d.med(aid, "Ibrahim Osman")
    d.med(aid, "Fatima Osman", "VARDNADSHAVARE")
    d.uppgift(aid, "KARTLAGG_STOD", {"utredning_datum": om(-10), "samtal-0-med": "Fatima Osman", "samtal-0-datum": om(-7), "samtal-0-satt": "Möte", "samtal-0-text": "Mamman säger att läxorna tar tre timmar och slutar i gråt.",
              "kartlaggning": "Ibrahim läser säkert men når inte målen i matematik. Han har svårt att hålla flera steg i huvudet. Extra anpassningar sedan augusti har inte räckt.",
              "pedagogisk_bedomning": "Behov av särskilt stöd finns", "motivering": "Anpassningarna har prövats i fyra månader utan tillräcklig effekt."})


@steg(6, "10:20")
def forskolebarnet(d):
    """Ett barn i förskolan behöver stöd: egna steg enligt 8 kap. skollagen."""
    aid = _nytt(d, "Eva", "ELEVHALSA", "Särskilt stöd, förskolan", stod_steg="1", person_id=d.person("Omar Farah"))
    d.post(f"/api/eht/arenden/{aid}/anteckning", {"rubrik": "Samtal med personalen på Ekorren", "text": "Omar har svårt med byten mellan aktiviteter. Bildstöd fungerar bra på morgonen. Personalen vill prova det hela dagen.", "typ": "MOTE", "datum": om(0), "med_vem": "Yusuf Demir"})


@steg(9, "13:00")
def nora(d):
    """En elev med skyddade personuppgifter. Allt om var hon bor eller går är hemligt (OSL 21:3)."""
    aid = _nytt(d, "Eva", "ELEVHALSA", "Trygg skolgång, åk 4")
    d.med(aid, "Nora Wikander")
    d.post(f"/api/eht/arenden/{aid}/anteckning", {"rubrik": "Rutin för skyddade uppgifter", "text": "Bara rektorn, kuratorn och mentorn känner till familjens läge. Ingen klasslista, inget skolfoto och ingen adress i systemen. Alla samtal om eleven går till rektorn.", "typ": "MOTE", "datum": om(0), "med_vem": "Helena Wikander"})


# --- Anmälan på webben (Personalingången) ------------------------------------------------------------------------------
def _anmal(d, vem, **v):
    from anmal_hjalp import skicka_anmalan
    from skolan import adress
    d.personal(vem)
    r = skicka_anmalan(d.c, {"epost": adress(vem), **v})
    assert r.status_code == 200, r.text[:300]
    return d.rad("SELECT MAX(id) FROM arende")


@steg(4, "14:50")
def ronja_och_isak(d):
    """Eva har bett anmälaren svara på frågor. Svaret väntar på Maries sida i Personalingången."""
    aid = _anmal(d, "Marie Dahlgren", lost="Nej, det behöver följas upp", uppfoljning=om(6), allvar="ENSTAKA",
                 vad="Ronja Eklöf skrev äcklig på Isak Westers skåp med tuschpenna. Isak visade mig det efter lunch. Jag bad Ronja torka bort det och ringde hennes pappa.")
    d.som("Eva").post(f"/api/eht/arenden/{aid}/ta")
    d.post(f"/api/eht/arenden/{aid}/komplettering", {"fragor": "Har det hänt förut?\nVar Isak rädd för att gå på nästa lektion?"})


@steg(0, "07:55")
def ny_anmalan(d):
    """Kom i morse. AI-stödet i demon sorterar den: vad det gäller, vilka eleverna är och hur allvarligt det är."""
    _anmal(d, "Stefan Brink", lost="Nej, det behöver följas upp", uppfoljning=om(7), allvar="ENSTAKA",
           vad="Smilla och Meja i 7A vägrade välja Hamza till laget och sa att han luktar. Han gick och satte sig på bänken och ville inte vara med mer. Jag sa åt dem och bytte lag. Jag tror inte att det är första gången.")
