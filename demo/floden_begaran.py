"""Begäran om allmän handling, registerutdrag och överklaganden, en i varje läge."""
from datetime import datetime, timedelta

import dokument as dok
from handlingar import SKOLAN
from motor import SE, arbetsdag, om, steg
from skolan import REGISTRATOR, SKOLA

BEGARAN = "Begäran om allmän handling – bifall och rutinutlämnande"
LANK = "[länken läggs automatiskt in här]"


def _mejl(d, nyckel, fran, amne, text, beskr, typ="TF", lagrum=(), falt=(), sokande=None):
    """Begäran kommer som ett mejl. AI-stödet klassar det och startar begäran, som det gör i dag."""
    from diarium import service as s
    from diarium.intake import ingest
    nar = datetime.now(SE).replace(microsecond=0)
    hid = ingest(d.conn, d.store, dok.eml(fran, amne, text, nar, REGISTRATOR), nyckel + ".eml", "application/eml", inkom=nar.isoformat())
    d.klassa(hid, dict(sort="MEJL", proc="1.2", fran=fran, beskr=beskr, lagrum=list(lagrum), falt=list(falt), larm=None,
                       typ=BEGARAN if typ == "TF" else "Registerutdrag och begäranden enligt GDPR",
                       taggar=["e-postmeddelande", "begaran-om-allman-handling" if typ == "TF" else "gdpr-begaran", "svar-kravs", "via-e-post"]), nar)
    bid, _ = s.begaran_skapa(d.conn, kalla_handling_id=hid, text=text, kanal="MEJL", typ=typ, aktor=("AI", None))
    d.v[nyckel] = bid
    d.som("Rita").post("/api/granska", {"handling_ids": [str(hid)]})
    return bid


def _pa_plats(d, nyckel, text, kanal, **falt):
    r = d.som("Rita").post("/api/begaran", {"text": text, "kanal": kanal, "typ": "TF", **falt})
    d.v[nyckel] = r.json()["id"] if r.content and r.headers["content-type"].startswith("application/json") else d.rad("SELECT MAX(id) FROM begaran")
    return d.v[nyckel]


def _svarar(d, bid, provning, sokord, sokande=None, form=None):
    """AI-stödet föreslår handlingarna, bedömer dem och maskar. provning: (nyckel, status, lagrum, skäl, [(text, lagrum)])."""
    from diarium import service as s
    s.begaran_foresla(d.conn, bid, [{"handling_id": d.v[n], "status": st, **({"lagrum": lg, "motivering": sk} if lg else {})} for n, st, lg, sk, _ in provning])
    s.begaran_ai_klar(d.conn, bid, sokord=sokord, sokande=sokande, onskad_form=form, ai_sokplatser="diariets uppgifter och dokumentens text")
    for n, st, lg, sk, rutor in provning:
        s.begaran_handling_granskad(d.conn, bid, d.v[n], "JA", "Handlingen svarar mot begäran.")
        if rutor:
            s.maskning_foresla(d.conn, d.fil(d.v[n]), [{"text": t, "lagrum": l} for t, l in rutor], store=d.store)


def _till_bo(d, bid, text="Listan är klar. Kan du pröva?"):
    d.som("Rita").post(f"/api/begaran/{bid}/till-provning", {"sokt_i": ["E-post", "Papper"], "sokning_intyg": "1"})
    d.post(f"/api/begaran/{bid}/kommentar", {"text": text, "tilldela": str(d.konto("Bo")["id"])})


def _beslut(d, vem, bid, typ, motivering="", **extra):
    rutor = [str(r[0]) for r in d.conn.execute(
        "SELECT m.id FROM maskning m JOIN fil f ON f.id = m.fil_id JOIN begaran_handling bh ON bh.handling_id = f.handling_id "
        "WHERE bh.begaran_id = ? AND m.status = 'FORSLAG' AND m.publik = 0", (bid,))] if typ == "DELVIS_AVSLAG" else []
    return d.som(vem).post(f"/api/begaran/{bid}/beslut", {
        "typ": typ, "maskning_ids": rutor, "motivering": motivering, "andra_system": "1", "lagrum_varje_ruta": "1", "resten_lamnas_ut": "1", **extra})


def _skicka(d, vem, bid, text="Hej!\n\nHär kommer svaret på din begäran."):
    d.som(vem).post(f"/api/begaran/{bid}/skicka", {"text": f"{text}\n\n{LANK}\n\nMed vänlig hälsning\n{SKOLA}", "max_antal": "3"})


# --- Klara: utlämnad, delvis avslag, avslag, överklagat, dom ------------------------------------------------------------
@steg(31, "09:10")
def kvalitetsrapporten(d):
    """Det enklaste: en offentlig handling, utlämnad samma dag med länk."""
    bid = _mejl(d, "b_kvalitet", "Mona Lager <mona.lager@post.example>", "Kvalitetsrapporten", "Hej!\n\nJag vill läsa skolans senaste kvalitetsrapport. Skicka den gärna hit.\n\nMona Lager",
                "Begäran om allmän handling – kvalitetsrapport")
    _svarar(d, bid, [("kvalitet", "OFFENTLIG", None, None, None)], ["kvalitetsrapport"], "Mona Lager", "EPOST")
    d.som("Rita").post(f"/api/begaran/{bid}/till-provning", {"sokt_i": ["E-post"], "sokning_intyg": "1"})
    _beslut(d, "Rita", bid, "UTLAMNANDE")
    _skicka(d, "Rita", bid)


@steg(18, "13:05")
def kalkylen(d):
    bid = _mejl(d, "b_kalkyl", "Arne Stolpe <arne.stolpe@post.example>", "Avtalet om datorer", "Hej!\n\nJag vill se hela avtalet om elevdatorerna, med alla bilagor. Det är skattepengar.\n\nArne Stolpe",
                "Begäran om allmän handling – avtal elevdatorer")
    skal = "Kalkylen visar leverantörens inköpspris och påslag. Leverantören lämnar just nu anbud i konkurrens med ett namngivet företag och kan bli underbjuden."
    _svarar(d, bid, [("itavtal", "DELVIS", "OSL 31:16", skal, [(t, "OSL 31:16") for t in ("2 940 kr", "352 800 kr", "310 kr", "37 200 kr", "27,7 procent", "900 kr", "108 000 kr")])],
            ["avtal elevdatorer"], "Arne Stolpe", "EPOST")
    _till_bo(d, bid, "Totalpriset är offentligt. Leverantören har skrivit varför kalkylen är hemlig. Kan du pröva maskningen?")


@steg(17, "10:40")
def kalkylen_beslut(d):
    bid = d.v["b_kalkyl"]
    _beslut(d, "Bo", bid, "DELVIS_AVSLAG", "Leverantören lämnar just nu anbud till andra skolor. En konkurrent som ser inköpspris och påslag kan lägga ett lägre anbud. "
            "Därför finns det en särskild anledning att anta att företaget lider skada. Totalpriset och resten av avtalet lämnas ut.", sekretess_utlamnas="0")
    _skicka(d, "Bo", bid, "Hej!\n\nHär kommer avtalet. Leverantörens kalkyl är maskad. I beslutet står varför, och hur du överklagar.")


@steg(6, "08:50")
def kalkylen_overklagas(d):
    """I tid. Bo ska skriva yttrandet och skicka allt till kammarrätten."""
    brev = dok.skanna(dok.pdf("# Överklagande\n\nJag överklagar beslutet att maska kalkylen i avtalet om elevdatorer.\n\nSkolan betalar med skattepengar. Då ska jag få veta vad datorerna kostar i inköp.\n\nJag vill att kammarrätten ändrar beslutet så att hela avtalet lämnas ut.\n\nArne Stolpe, Smedjevägen 11, 199 41 Åsmyra"))
    d.som("Rita").post(f"/api/begaran/{d.v['b_kalkyl']}/overklagande", {"kom_in": om(0), "fick_del": arbetsdag(16).isoformat(), "kanal": "BREV"},
                       {"fil": ("overklagande_stolpe.pdf", brev, "application/pdf")})


@steg(43, "09:30")
def hyran(d):
    """Avslag, överklagat, och domen har kommit: skolan ska göra det som domen säger."""
    bid = _pa_plats(d, "b_hyra", "Vill veta vad skolan betalar i hyra per kvadratmeter och få hyresavin.", "TELEFON", sokande="Gösta Berglöf", kontakt="gosta.berglof@post.example", onskad_form="EPOST")
    _svarar(d, bid, [("hyra", "SEKRETESS", "OSL 19:1", "Hyran kan vara ett affärsförhållande medan skolan förhandlar om nytt avtal.", None)], ["hyresavi"])
    _till_bo(d, bid)
    _beslut(d, "Bo", bid, "AVSLAG", "Skolan förhandlar om ett nytt hyresavtal. Om hyran blir känd kan andra hyresgäster som driver skola gynnas.", lagrum="OSL 19:1")
    _skicka(d, "Bo", bid, "Hej!\n\nSkolan lämnar inte ut hyresavin. I beslutet står varför, och hur du överklagar.")


@steg(38, "11:20")
def hyran_overklagas(d):
    brev = dok.skanna([dok.handskrivet(["Till Kammarrätten", "", "Skolan vill inte visa vad de betalar i hyra.", "Jag överklagar. En hyra är ingen hemlighet.", "", "Gösta Berglöf"])])
    d.som("Rita").post(f"/api/begaran/{d.v['b_hyra']}/overklagande", {"kom_in": om(0), "fick_del": arbetsdag(42).isoformat(), "kanal": "BREV"},
                       {"fil": ("overklagande_berglof.pdf", brev, "application/pdf")})
    d.v["ov_hyra"] = d.rad("SELECT id FROM overklagande WHERE begaran_id = ?", d.v["b_hyra"])


@steg(37, "14:00")
def hyran_till_kammarratten(d):
    oid = d.v["ov_hyra"]
    d.som("Bo").post(f"/api/overklaganden/{oid}/yttrande", {"beslutet": "Skolan beslutade att inte lämna ut hyresavin.",
                     "asikt": "Beslutet bör stå fast.", "skal": "Skolan förhandlar om ett nytt hyresavtal. En konkurrent som får veta hyran kan gynnas."})
    d.post(f"/api/overklaganden/{oid}/paket")
    d.post(f"/api/overklaganden/{oid}/malnummer", {"malnummer": "9904-26"})


@steg(3, "10:10")
def domen_om_hyran(d):
    dom = dok.pdf("# Dom\n\nMål nr 9904-26 (exempel i demon)\n\nKlagande: Gösta Berglöf. Motpart: Åsmyrans Friskola AB.\n\n## Avgörande\nKammarrätten bifaller överklagandet. Skolan ska lämna ut hyresavin.\n\n"
                  "## Skäl\nSkolan har inte visat hur någon som driver liknande verksamhet skulle gynnas av att hyran blir känd.", "Kammarrätten i Stockholm", "Exempel i demon, inte en riktig dom")
    d.som("Rita").post(f"/api/overklaganden/{d.v['ov_hyra']}/dom", {"utfall": "BIFOLLS", "datum": arbetsdag(4).isoformat(), "kanal": "BREV", "malnummer": "9904-26"},
                       {"fil": ("dom_9904-26.pdf", dom, "application/pdf")})


@steg(2, "09:15")
def for_sent_overklagande(d):
    """Kom in för sent: ska avvisas."""
    brev = dok.pdf("# Överklagande\n\nJag vill överklaga ert beslut från i höst om läkarintyget. Jag har haft mycket att göra och glömde bort det.\n\nLars Vikström")
    d.som("Rita").post(f"/api/begaran/{d.v['b_intyg']}/overklagande", {"kom_in": om(0), "fick_del": arbetsdag(19).isoformat(), "kanal": "MEJL"},
                       {"fil": ("overklagande_vikstrom.pdf", brev, "application/pdf")})


@steg(20, "10:00")
def lakarintyget(d):
    bid = _pa_plats(d, "b_intyg", "Vill få veta varför matteläraren Patrik Holst är borta, och se läkarintyget.", "TELEFON", sokande="Lars Vikström", kontakt="lars.vikstrom@post.example", onskad_form="EPOST")
    _svarar(d, bid, [("sjukskrivning", "SEKRETESS", "OSL 39:2", "Intyget visar en anställds hälsa. Det kan antas att han lider men om det blir känt.", None)], ["läkarintyg Patrik Holst"])
    _till_bo(d, bid)
    _beslut(d, "Bo", bid, "AVSLAG", "Intyget visar en anställds hälsa. Han kan lida men om uppgiften blir känd bland elever och föräldrar. Det går inte att maska så att något meningsfullt blir kvar.", lagrum="OSL 39:2")
    _skicka(d, "Bo", bid, "Hej!\n\nSkolan lämnar inte ut handlingen. I beslutet står varför, och hur du överklagar.")


# --- Samma utredning, två olika personer: prövningen beror på vem som frågar (12 kap. OSL) ------------------------------
@steg(11, "08:30")
def sven_vill_se_utredningen(d):
    bid = _mejl(d, "b_sven", "Sven Larsson <sven.larsson@post.example>", "Bråket i 6A", "Hej,\n\nJag vill läsa utredningen om bråket i 6A. Hela byn pratar om det.\n\nSven Larsson",
                "Begäran om allmän handling – utredning åk 6")
    _svarar(d, bid, [("utredning_tilde", "SEKRETESS", "OSL 23:2 st.2", "Utredningen beskriver kränkningar av en elev. Den som begär är en utomstående. Klassen är liten, så eleverna går att känna igen också utan namn.", None)],
            ["utredning kränkande behandling 6A"], "Sven Larsson", "EPOST")
    _till_bo(d, bid)


@steg(9, "15:10")
def sven_far_avslag(d):
    """Svens överklagande ligger i inkorgen i dag."""
    _beslut(d, "Bo", d.v["b_sven"], "AVSLAG", "Utredningen beskriver hur en elev har kränkts. Klassen har få elever, och händelsen är känd på orten. Eleverna går att känna igen också om namnen maskas, och kan då lida men.", lagrum="OSL 23:2 st.2")
    _skicka(d, "Bo", d.v["b_sven"], "Hej!\n\nSkolan lämnar inte ut utredningen. I beslutet står varför, och hur du överklagar.")


@steg(8, "19:45")
def tildes_pappa(d):
    """Vårdnadshavaren begär samma utredning. Den väntar på Bo, med de andra elevernas namn maskade."""
    bid = _mejl(d, "b_johan", "Johan Hammar <johan.hammar@post.example>", "Utredningen om Tilde", "Hej!\n\nJag är pappa till Tilde Hammar i 6A. Jag vill ha en kopia av skolans utredning om det hon har varit med om.\n\nJohan Hammar\n070-174 06 39",
                "Begäran om allmän handling – utredning – vårdnadshavare", lagrum=["OSL 23:2 st.2"], falt=["avsandare"])
    _svarar(d, bid, [("utredning_tilde", "DELVIS", "OSL 23:2 st.2", "Den som begär skriver att han är pappa till Tilde. Sekretessen för Tilde gäller i regel inte mot vårdnadshavaren (12 kap. 3 § OSL). De andra elevernas namn maskas. Kontrollera att han är vårdnadshavare.",
                      [("Klara Mattsson", "OSL 23:2 st.2"), ("Axel Berg", "OSL 23:2 st.2")])], ["utredning kränkande behandling 6A", "Tilde"], "Johan Hammar")
    _till_bo(d, bid, "Johan står som vårdnadshavare i skolregistret. Är maskningen rätt? Klaras och Axels namn ska inte synas.")


# --- Öppna: alla andra lägen --------------------------------------------------------------------------------------------
@steg(7, "09:20")
def forskaren(d):
    """Ett utlämnande med förbehåll kan passa (10 kap. 14 § OSL). Väntar på Bo."""
    bid = _mejl(d, "b_forskare", "Hanna Lundmark <hanna.lundmark@universitetet.example>", "Handlingar till forskningsprojekt", "Hej!\n\nJag forskar om hur skolor utreder kränkningar. Projektet är etikprövat (dnr 2026-04417). Jag vill läsa skolans utredningar från hösten. "
                "Namnen behöver jag inte. Materialet förvaras inlåst och förstörs när projektet är klart.\n\nHanna Lundmark, docent i pedagogik", "Begäran om allmän handling – utredningar – forskning")
    _svarar(d, bid, [("utredning_tilde", "SEKRETESS", "OSL 23:2 st.2", "Maskning räcker inte: eleverna går att känna igen genom händelsen. Ett förbehåll kan undanröja risken.", None)],
            ["utredning kränkande behandling"], "Hanna Lundmark", "PAPPER")
    _till_bo(d, bid, "Hon är forskare och har etiktillstånd. Kan vi lämna ut med förbehåll?")


@steg(5, "10:30")
def ombudet(d):
    """Ett ombud med fullmakt som ingen har kontrollerat än."""
    bid = _mejl(d, "b_ombud", "Ebba Stål <ebba.stal@advokat.example>", "Handlingar om Casper Nyqvist", "Hej!\n\nJag företräder Marie Nyqvist, vårdnadshavare till Casper Nyqvist i 8A. Jag begär alla handlingar om skolans frånvaroutredning. Fullmakten är bifogad.\n\nEbba Stål, advokat",
                "Begäran om allmän handling – ombud för vårdnadshavare", lagrum=["OSL 23:2 st.2"], falt=["avsandare"])
    d.som("Rita").post(f"/api/begaran/{bid}/ombud", {"ombud_namn": "Ebba Stål, Advokatbyrån Stål", "ombud_foretrader": "Marie Nyqvist"})
    fullmakt = dok.skanna(dok.pdf("# Fullmakt\n\nJag, Marie Nyqvist, ger advokat Ebba Stål rätt att begära ut och ta emot handlingar om min son Casper Nyqvist från Åsmyrans Friskola AB. Fullmakten gäller i tre månader.\n\nMarie Nyqvist", "Advokatbyrån Stål", "Lagvägen 1, 199 41 Åsmyra"))
    d.post(f"/api/begaran/{bid}/fullmakt", {}, {"fil": ("fullmakt.pdf", fullmakt, "application/pdf")})
    _svarar(d, bid, [("utredning_casper", "DELVIS", "OSL 23:2 st.2", "Handlingen gäller Casper. Ombudet får se det som vårdnadshavaren får se, när fullmakten är kontrollerad.", None)], ["frånvaro Casper Nyqvist"], "Ebba Stål")


@steg(10, "13:30")
def papperskopiorna(d):
    """Många sidor på papper: avgift. Kopiorna är klara att hämta när avgiften är betald."""
    bid = _pa_plats(d, "b_papper", "Vill ha papperskopior av höstens båda styrelseprotokoll, kvalitetsrapporten och informationshanteringsplanen. Hämtar på expeditionen.", "BESOK", sokande="Birgitta Holm", kontakt="08-465 004 62", onskad_form="HAMTAS")
    d.v["ihp"] = d.rad("SELECT handling_id FROM styrdokument WHERE nyckel = 'ihp' AND status = 'GALLER'")
    _svarar(d, bid, [(n, "OFFENTLIG", None, None, None) for n in ("protokoll_okt", "kvalitet", "ihp")], ["styrelseprotokoll", "kvalitetsrapport", "informationshanteringsplan"])
    d.som("Rita").post(f"/api/begaran/{bid}/till-provning", {"sokt_i": ["Papper"], "sokning_intyg": "1"})
    _beslut(d, "Rita", bid, "UTLAMNANDE", onskad_form="HAMTAS")


@steg(9, "09:00")
def jennys_intyg(d):
    """Vårdnadshavaren får uppgifter med sekretess om sitt barn: rekommenderat brev, och beviset har inte kommit tillbaka."""
    bid = _mejl(d, "b_jenny", "Jenny Björk <jenny.bjork@post.example>", "Kopia av Alves intyg", "Hej!\n\nJag har tappat bort intyget om Alves allergi. Kan jag få en kopia av det jag skickade i höst?\n\nJenny Björk", "Begäran om allmän handling – intyg – vårdnadshavare",
                lagrum=["OSL 21:1"], falt=["avsandare"])
    _svarar(d, bid, [("allergi", "OFFENTLIG", None, None, None)], ["intyg Alve Björk"], "Jenny Björk")
    _till_bo(d, bid, "Det är hennes eget barn. Hon står i skolregistret.")


@steg(1, "09:40")
def registerutdrag(d):
    _mejl(d, "b_sanna", "Sanna Hägg <sanna.hagg@post.example>", "Registerutdrag enligt GDPR", "Hej!\n\nJag sökte jobb hos er i höst. Jag vill veta vilka uppgifter ni har om mig, och få en kopia.\n\nSanna Hägg", "Begäran om registerutdrag enligt GDPR", typ="GDPR")


@steg(19, "09:00")
def registerutdrag_forlangt(d):
    """Mer än två veckor gammalt. Rita har förlängt tiden, för det finns många handlingar."""
    bid = _mejl(d, "b_kent", "Kent Lundgren <kent.lundgren@post.example>", "Alla uppgifter om mig", "Hej!\n\nJag vill ha ett registerutdrag med allt ni har om mig sedan 2017, också i pärmar.\n\nKent Lundgren", "Begäran om registerutdrag enligt GDPR", typ="GDPR")
    from diarium import service as s
    s.begaran_ai_klar(d.conn, bid, sokord=["Kent Lundgren", "kent.lundgren@post.example"], sokande="Kent Lundgren", ai_sokplatser="diariets uppgifter och dokumentens text")
    d.post(f"/api/begaran/{bid}/gdpr-forlang", {"skal": "Uppgifterna finns i pappersarkivet för nio år och måste gås igenom för hand."})


@steg(2, "13:15")
def vid_luckan(d):
    """Muntlig och anonym. AI-stödet i demon letar efter handlingarna."""
    _pa_plats(d, "b_anonym", "Vill läsa på plats: skolans plan mot kränkande behandling och avgifterna för kopior. Vill inte säga sitt namn.", "BESOK", onskad_form="PA_STALLET")


@steg(4, "16:05")
def finns_inte(d):
    """Det som begärs finns inte: svara att inget finns."""
    from diarium import service as s
    bid = _mejl(d, "b_simhall", "Olof Trygg <olof.trygg@post.example>", "Ritningar simhallen", "Hej!\n\nJag vill se ritningarna till skolans simhall.\n\nOlof Trygg", "Begäran om allmän handling – ritningar")
    s.begaran_ai_klar(d.conn, bid, sokord=["ritningar simhall", "simhall"], sokande="Olof Trygg", ai_sokplatser="diariets uppgifter och dokumentens text")
