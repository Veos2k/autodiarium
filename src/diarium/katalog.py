"""Sekretesskatalog, informationshanteringsplan, manual och mallar som data.

ponytail: in-memory dict, ladda från JSON-fil om katalogen växer eller
behöver ändras utan code-deploy.
"""
from pathlib import Path
import os
import json
import re

CONTENT_DIR = os.path.join(os.path.dirname(__file__), "content")

MANUAL_VERSION = "v2.1.0"

# Manualens 9 punkter (manual://handbok). Kort: detaljerna står i handböckerna (content/uppdrag).
MANUAL_TEXT = f"""# Autodiarium AI-manual {MANUAL_VERSION}

## 1. Roll och gränser
Du förbereder och föreslår. En människa granskar och beslutar. Du beslutar aldrig om utlämnande, maskning, avslag
eller gallring. Är du osäker: välj det försiktiga alternativet och skriv varför i motiveringen.

## 2. Allmän handling eller inte
En handling som har kommit in till skolan eller skickats ut är allmän (ALLMAN). Utkast och minnesanteckningar som
inte har skickats är inte allmänna (EJ_ALLMAN), liksom rent privata mejl. Handlingar av ringa betydelse (RINGA_BETYDELSE)
är till exempel ett kort meddelande om vem som hämtar ett barn eller en bokningsbekräftelse. Handlingar som kom in
före 2027-01-01 är FORE_2027 (systemet sätter det efter datumet).

## 3. Beskrivning
Mönstret "[Typ] – [ämne] – [enhet eller årskurs]", högst 80 tecken, på korrekt svenska. Sammansatta ord skrivs
ihop och stavas rätt: skolmåltid, skolmåltider, skolmat, fritidshem, förskoleklass, vårdnadshavare, elevhälsa. Aldrig namn, diagnoser,
hälsa eller händelsedetaljer: beskrivningen syns för allmänheten. Rätt: "Anmälan – kränkande behandling – årskurs 5".
Fel: "Anna anmäler att Elias mobbas".

## 4. Sekretess
Följ handboken Sekretessmarkering: tabellen uppgift → lagrum, listan med det som inte är sekretess, och reglerna för
vad som döljs i diariet. Markera hellre en gång för mycket än en gång för lite. Dölj ett fält bara med ett lagrum.

## 5. Ärenden
Handlingar om samma sak hör till samma ärende: samma elev och samma händelse, samma avtal, samma begäran. Föreslå ett
öppet ärende när det finns ett som passar, annars en rubrik för ett nytt. Rubriken följer samma regler som beskrivningen.

## 6. Begäran
En begäran behandlas skyndsamt. Du efterforskar aldrig vem som begär eller varför. En vårdnadshavare har i regel rätt
till uppgifter om sitt eget barn (12 kap. 3 § OSL), och en person till uppgifter om sig själv (12 kap. 1 § OSL), men
beslutsfattaren prövar.

## 7. Maskning
Maska så lite som möjligt: bara den uppgift som är sekretess, med lagrum på varje ruta. Maska aldrig bara för att
något är obekvämt.

## 8. Larm
Kränkande behandling (krankning), hot, våld, oro för att ett barn far illa (oro) och skyddade personuppgifter
(skyddad_identitet). Ett larm kräver ett lagrum i markeringen.

## 9. Förbjudet
Spåra källor, efterforska den som begär, använda uppgifter för något annat syfte, kontakta någon utanför diariet.
"""

# Sekretesskatalog – kontrollerad mot lagtext i docs/lagkallor/utdrag (hämtad 2026-09-23).
# "galler_inte" säger när paragrafen INTE passar. Den texten finns med för att AI:n ska välja rätt
# paragraf och inte ta en granne: 23:1 är förskola, 23:2 är elevhälsan, 25:1 är skolsköterskan.
# Arbetsversion, med i docs/juridik/kontrollista.md. rakt = "om det kan antas att ... lider men",
# omvänt = "om det inte står klart att ... kan röjas utan men".
LAGRUM = {
    "OSL 23:1": {"skyddar": "förskola: enskildas personliga förhållanden", "skaderekvit": "omvänt", "galler_inte": "Gäller BARA förskola (och pedagogisk omsorg). Använd den ALDRIG för grundskola, gymnasium eller fritidshem. Handlar texten om en elev, en klass, en årskurs eller undervisning är det inte 23:1."},
    "OSL 23:2": {"skyddar": "skola: elevhälsans psykologiska, psykosociala och specialpedagogiska insatser", "skaderekvit": "omvänt", "galler_inte": "Gäller BARA elevhälsans psykologiska, psykosociala och specialpedagogiska insatser. Vanlig skolgång, närvaro, betyg eller kontakt med vårdnadshavare är inte 23:2. Elevhälsans medicinska del är 25:1. Annat elevstöd är 23:2 st.2."},
    "OSL 23:2 st.2": {"skyddar": "skola: särskild elevstödjande verksamhet i övrigt, ärenden om tillrättaförande eller skiljande av elev (inte beslut)", "skaderekvit": "rakt", "galler_inte": "Gäller annat särskilt elevstöd och ärenden om tillrättaförande eller skiljande av elev. Gäller inte själva beslutet i ett sådant ärende: beslutet är offentligt."},
    # 23 kap. 2 § tredje stycket OSL (L3, användaren 2026-11-15): ett namn i en vanlig handling är offentligt.
    "OSL 23:2 st.3": {"skyddar": "skola i övrigt: en elevs identitet, adress och liknande uppgifter, bara när det av särskild anledning kan antas att eleven eller en närstående lider men (till exempel skyddad identitet eller hot)", "skaderekvit": "rakt", "galler_inte": "Gäller inte elevhälsan (23:2) eller annat särskilt elevstöd, kränkning och disciplin (23:2 st.2). Ett namn i en vanlig handling (protokoll, faktura, mejl om en utflykt) är offentligt: använd 23:2 st.3 bara när det finns en särskild anledning, till exempel skyddad identitet eller hot."},
    "OSL 23:3": {"skyddar": "fritidshem: elevstödjande insatser (st. 1 omvänt) och andra personliga förhållanden (st. 2 rakt)", "skaderekvit": "omvänt", "galler_inte": "Gäller BARA fritidshem. Inte förskola (23:1) och inte skola (23:2)."},
    "OSL 25:1": {"skyddar": "elevhälsans medicinska insats (hälso- och sjukvård): hälsotillstånd och personliga förhållanden", "skaderekvit": "omvänt", "galler_inte": "Gäller BARA elevhälsans medicinska insats: skolsköterska, skolläkare, journaler. Skolpsykolog och kurator är 23:2."},
    # 21:1 kräver att betydande men MÅSTE antas (användaren 2026-10-23: en stukning efter en halkolycka markerades).
    "OSL 21:1": {"skyddar": "hälsa och sexualliv (diagnos, psykisk ohälsa, missbruk, allvarlig eller långvarig sjukdom, funktionsnedsättning), om betydande men måste antas", "skaderekvit": "rakt", "galler_inte": "Kräver att betydande men MÅSTE antas: tröskeln är hög. Använd för en identifierbar persons diagnos, psykiska ohälsa, missbruk, allvarliga eller långvariga sjukdom, funktionsnedsättning eller svåra allergi när ingen mer precis paragraf passar: ett läkarintyg med en diagnos till rektor, en ansökan som bygger på en diagnos. INTE för en vanlig skada eller sjukdom som läker (feber, förkylning, ett klämt finger, en stukning, ett brutet ben) eller ett tillbud eller en olycka utan allvarlig skada. Inte för skolsköterskans journal (25:1) eller elevhälsans kurator och psykolog (23:2)."},
    "OSL 21:3": {"skyddar": "adress, telefon, e-post m.m. när hot, våld eller allvarligt men kan antas (skyddade uppgifter)", "skaderekvit": "rakt", "galler_inte": "Gäller kontaktuppgifter när det finns hot, våld eller skyddade personuppgifter. Inte vanliga adresser utan hot."},
    # 21 kap. 3 a § OSL (lag 2020:277, lydelsen kontrollerad mot riksdagen.se 2026-10-22). Granskningen N6.
    "OSL 21:3 a": {"skyddar": "var en part med skyddad folkbokföring bor, i ett ärende (bostadsadress och uppgifter som tillsammans visar var hen bor)", "skaderekvit": "omvänt", "galler_inte": "Gäller BARA när en part i ärendet har skyddad folkbokföring (16 § folkbokföringslagen), och bara uppgifter som visar var personen bor, också tillsammans med andra uppgifter (till exempel skola nära hemmet och ort). Telefon, e-post, och hot eller skyddade uppgifter utan skyddad folkbokföring: 21:3. Markera båda om båda passar."},
    "OSL 21:7": {"skyddar": "personuppgift som efter utlämnande kan antas behandlas i strid med GDPR", "skaderekvit": "rakt", "galler_inte": "Gäller bara när mottagaren kan antas behandla uppgiften i strid med GDPR, till exempel massuttag av personuppgifter. Inte vanliga enstaka utlämnanden."},
    "OSL 39:1": {"skyddar": "personalsocial verksamhet: psykolog, personalkonsulent o.d.", "skaderekvit": "omvänt", "galler_inte": "Gäller personalsocial verksamhet (företagshälsa, personalkonsulent). Inte vanliga personalärenden."},
    "OSL 39:2": {"skyddar": "övrig personaladministration: anställds hälsotillstånd (t.ex. sjukskrivning, rehabilitering), omplacering, pensionering (inte anställning, disciplinansvar eller beslut)", "skaderekvit": "rakt", "galler_inte": "Gäller anställds hälsa, omplacering och pension. Inte anställning, lön, disciplinärende eller beslut."},
    "OSL 39:3": {"skyddar": "personaladministration: personliga förhållanden vid risk för våld/allvarligt men; personalens adress, telefon m.m.", "skaderekvit": "rakt", "galler_inte": "Gäller personalens kontaktuppgifter vid risk för våld eller allvarligt men. Inte vanliga tjänstekontaktuppgifter."},
    "OSL 19:1": {"skyddar": "huvudmannens affärs- eller driftförhållanden (undantag enligt 19:1 a: antagning i avslutade ärenden, anställning, lön, antal elever, grupper, betyg/resultat, lärartäthet, enskilda elever/vårdnadshavare)", "skaderekvit": "rakt", "galler_inte": "Gäller huvudmannens affärs- och driftförhållanden. Undantagen i 19:1 a är offentliga: antagning i avslutade ärenden, anställning, lön, antal elever, grupper, betyg och resultat, lärartäthet."},
    # 31 kap. 16 § OSL (användaren 2026-12-24). Huvudmannen jämställs med en myndighet (2 kap. 3 a § OSL).
    "OSL 31:16": {"skyddar": "affärs- eller driftförhållanden hos ett företag som gör affärer med huvudmannen, om det av särskild anledning kan antas att företaget lider skada (villkoren i ett avtal: högst två år från att avtalet slöts)", "skaderekvit": "rakt", "galler_inte": "Tröskeln är hög: det krävs en särskild anledning i det enskilda fallet. En vanlig offert, faktura eller ett vanligt avtal är offentligt, liksom totalpris, företagets namn och kontaktpersoner. Huvudmannens egna affärer är 19:1."},
}


def katalog_text():
    """Sekretesskatalogen som text till AI-stödet. Svenska rubriker i stället för fältnamnen: modellen skrev annars av
    dem i sina skäl ("23:2 st.2:s galler_inte", demovideon 2026-12-07)."""
    return "\n".join(f"- {k} ({v['skaderekvit']} skaderekvisit): {v['skyddar']}. Avgränsning: {v['galler_inte']}"
                     for k, v in LAGRUM.items())


# AI-stödets kategorier av känsliga uppgifter (agent.KANSLIGA_KATEGORIER) med svenska namn. Modellen skriver ibland
# koderna i sitt skäl, och skälet visas för användaren (demovideon 2026-12-07).
KATEGORI_NAMN = {
    "KRANKNING_DISCIPLIN_ELEVSTOD": "Kränkning, disciplin eller särskilt elevstöd",
    "SOCIALTJANST_ORO_FOR_BARN": "Socialtjänsten eller oro för ett barn",
    "ELEVHALSA_KURATOR_PSYKOLOG_SPECIALPEDAGOG": "Elevhälsan: kurator, psykolog eller specialpedagog",
    "ELEVHALSA_SKOLSKOTERSKA_SKOLLAKARE": "Elevhälsan: skolsköterska eller skolläkare",
    "HALSA": "Hälsa",
    "FORSKOLEBARN_PERSONLIGT": "Personliga förhållanden för ett barn i förskolan",
    "FRITIDSHEM_PERSONLIGT": "Personliga förhållanden i fritidshemmet",
    "HOT_VALD_SKYDDADE_UPPGIFTER": "Hot, våld eller skyddade uppgifter",
    "SKYDDAD_FOLKBOKFORING_BOSTAD": "Skyddad folkbokföring: var någon bor",
    "ANSTALLDS_HALSA_REHAB_OMPLACERING": "En anställds hälsa, rehabilitering eller omplacering",
    "PERSONALSOCIAL_VERKSAMHET": "Personalsocial verksamhet",
    "ANSTALLDS_KONTAKTUPPGIFTER_VID_RISK": "En anställds kontaktuppgifter vid risk",
    "HUVUDMANNENS_AFFARER_PAGAENDE_UPPHANDLING": "Huvudmannens affärer eller en pågående upphandling",
}
_KODER_I_SKAL = re.compile(r"\b(" + "|".join(sorted(KATEGORI_NAMN, key=len, reverse=True)) + r")\b")
_MEN_I_SKAL = {"(STORT)": "(stort men)", "(VISST)": "(visst men)", "(INGET)": "(inget men)"}


def ren_motivering(text):
    """AI-stödets skäl utan interna koder: kategorierna får sina svenska namn, katalogens fältnamn blir ord."""
    if not text:
        return text
    text = _KODER_I_SKAL.sub(lambda m: KATEGORI_NAMN[m.group(1)], text)
    for kod, ord_ in _MEN_I_SKAL.items():
        text = text.replace(kod, ord_)
    return text.replace("galler_inte", "avgränsning")

# Informationshanteringsplan: processer enligt SKR KlaSSa med bevarandetider (år).
# Beslut av användaren 2026-12-06 (docs/plan/2026-12-06_komplett_ihp_klassa.md): 9 processer (1.1, 1.2, 2.1 nya;
# 3.1–3.5 och 9.9 bakåtkompatibla).
IHP = {
    "1.1": {"namn": "Ledning och styrning", "hantering": "REGISTRERAS", "bevarandetid_ar": 7,
            "beskrivning": "Huvudmannens och skolans ledning och styrning: styrelseprotokoll och styrelsebeslut, "
                           "styrdokument och policyer, delegationsordning, systematiskt kvalitetsarbete, tillsyn "
                           "(Skolinspektionen m.fl.), arkivbeskrivning och informationshanteringsplan.",
            "exempel": ["styrelseprotokoll", "delegationsbeslut", "tillsynsbeslut från Skolinspektionen",
                        "kvalitetsrapport", "informationshanteringsplan"]},
    "1.2": {"namn": "Offentlighet och dataskydd", "hantering": "REGISTRERAS", "bevarandetid_ar": 7,
            "beskrivning": "Begäran om allmän handling, utlämnande-, masknings- och avslagsbeslut, överklaganden "
                           "till kammarrätten, registerutdrag och begäranden enligt GDPR, personuppgiftsincidenter "
                           "(IMY) och personuppgiftsbiträdesavtal (PUB).",
            "exempel": ["begäran om allmän handling", "överklagande av avslagsbeslut",
                        "begäran om registerutdrag enligt GDPR", "personuppgiftsincident", "PUB-avtal"]},
    "2.1": {"namn": "Lokaler och service", "hantering": "ORDNAS", "bevarandetid_ar": 7,
            "beskrivning": "Skolans lokaler, fastighet, IT och service: hyresavtal, ritningar, brandskydd (SBA), "
                           "felanmälningar och underhåll, IT-system, behörigheter och drift samt skolskjuts och skolmåltider.",
            "exempel": ["service eller felanmälan i lokalerna", "brandskyddskontroll (SBA)",
                        "IT-behörigheter och drift", "skolskjuts", "specialkost och skolmåltider"]},
    "3.1": {"namn": "Undervisning", "hantering": "REGISTRERAS", "bevarandetid_ar": 7,
            "beskrivning": "Undervisningen och elevernas studier: kursplaner, betyg och bedömning, prov, närvaro och "
                           "frånvaro, ledighetsansökningar, modersmål, prao och läromedel.",
            "exempel": ["frånvaroanmälan", "ledighetsansökan", "information om kursplaner", "betygsfrågor", "modersmål"]},
    "3.2": {"namn": "Trygghet och elevmiljö", "hantering": "REGISTRERAS", "bevarandetid_ar": 7,
            "beskrivning": "Trygghet, studiero och vardagsmiljö: disciplinära åtgärder och omhändertagande av föremål "
                           "(5 kap. skollagen), klagomål mot utbildningen (4 kap. 8 §), tillbud och olycksfall i skola, "
                           "förskola och fritidshem, förskole- och fritidshemsplacering, utflykter och pedagogisk dokumentation.",
            "exempel": ["omhändertagande av föremål (5 kap. skollagen)", "skriftlig varning eller avstängning",
                        "klagomål mot utbildningen (4 kap. 8 §)", "tillbudsrapport i skola eller förskola",
                        "plats på förskola eller fritidshem"]},
    "3.3": {"namn": "Elevhälsa", "hantering": "REGISTRERAS", "bevarandetid_ar": 10,
            "beskrivning": "Skydd och stöd för en enskild elev: kränkande behandling och trakasserier (6 kap. skollagen), "
                           "elevhälsans insatser och journaler, remisser, särskilt stöd och åtgärdsprogram, oro för "
                           "ett barn och kontakter med socialtjänsten om en elev.",
            "exempel": ["anmälan om kränkande behandling", "utredning om kränkande behandling", "remiss till BUP",
                        "begäran om uppgifter från socialtjänsten om en elev", "åtgärdsprogram"]},
    "3.4": {"namn": "Personal", "hantering": "REGISTRERAS", "bevarandetid_ar": 7,
            "beskrivning": "Anställda: rekrytering och ansökningar, anställning, lön, sjukfrånvaro och rehabilitering, "
                           "arbetsmiljö, APT och förhandlingar med facket (MBL).",
            "exempel": ["begäran om MBL-förhandling", "ansökan till en tjänst", "anställningsavtal", "APT-anteckningar"]},
    "3.5": {"namn": "Ekonomi", "hantering": "REGISTRERAS", "bevarandetid_ar": 10,
            "beskrivning": "Pengar, inköp och avtal: bokföring, budget och bokslut, fakturor, skolpeng och statsbidrag, "
                           "upphandling, anbud och leverantörsavtal.",
            "exempel": ["faktura för läromedel", "upphandling och anbud", "leverantörsavtal", "beslut om statsbidrag"]},
    "9.9": {"namn": "Övrigt", "hantering": "ORDNAS", "bevarandetid_ar": 7,
            "beskrivning": "Endast det som inte hör till någon annan process: allmän korrespondens, fotografier av "
                           "betydelse och handlingar av ringa betydelse.",
            "exempel": ["allmän korrespondens för kännedom", "inbjudan av tillfällig betydelse", "reklam (ringa betydelse)"]},
}

# Så väljer AI:n och chatten process. Visas för AI-agenten (manual://ihp) och i chatten.
PROCESS_REGLER = [
    "Välj processen efter vad handlingen handlar om, inte efter vem som skickade den eller hur den kom in.",
    "Styrelse, styrdokument, delegation, kvalitetsarbete och tillsyn (Skolinspektionen m.fl.) hör till 1.1 Ledning och styrning.",
    "En begäran om allmän handling, ett överklagande och en begäran enligt GDPR hör till 1.2 Offentlighet och dataskydd. Den begärda handlingen behåller sin egen process.",
    "Lokaler, fastighet, brandskydd, IT-drift, skolskjuts och skolmåltider hör till 2.1 Lokaler och service. "
    "Skolskjuts är elevernas dagliga resa till och från skolan. En utflykt, också bussen dit, hör till 3.2.",
    "Disciplinära åtgärder och omhändertagande av föremål (5 kap. skollagen), klagomål mot utbildningen (4 kap. 8 §) samt tillbud och olycksfall hör till 3.2 Trygghet och elevmiljö.",
    "Kränkande behandling, trakasserier och oro för en enskild elev hör alltid till 3.3 Elevhälsa, "
    "också anmälan, utredning och åtgärder. Våld och hot mellan elever är kränkande behandling (3.3), inte ett tillbud. "
    "Skyddade personuppgifter för en elev: 3.3.",
    "Elevrådets protokoll är inte ledning och styrning: välj efter vad mötet handlar om.",
    "Passar två processer: välj den med längst bevarandetid, eller den som skyddar eleven bäst.",
    "Bevarandetiderna följer er informationshanteringsplan. Justera dem där.",
]

# Mallar (manual://mallar)
MALLAR = {
    "beslut": """Beslut om utlämnande av allmän handling

Sökande: [namn/anonym]
Datum: [datum]
Beslutsfattare: [namn]

Jag har prövat begäran och beslutar att lämna ut följande handlingar:
- [handling 1]
- [handling 2]

Lagrum: [lagrum]
Motivering: [motivering]
""",
    "besvarshanvisning": """Besvärshänvisning: Om du är missnöjd med detta beslut kan du överklaga till kammarrätten inom tre veckor från det att du fick beslutet.
""",
    "kvittens": """Kvittens på mottagen begäran

Din begäran har mottagits och registrerats.
""",
    "fraga_till_sokande": """Fråga till sökande

För att kunna pröva din begäran behöver vi veta mer.
""",
    "gdpr_utdrag": """Registerutdrag enligt GDPR artikel 15

Där föreligger följande personuppgifter om dig:
- [uppgift 1]
- [uppgift 2]
"""
}

# Config (config://lage)
# "lage" beräknas dynamiskt via service.effektivt_lage() -
# MINDRE före 2029-01-01 eller huvudman_storlek=MINDRE, annars FULL.
CONFIG = {
    "tidsmal_enkel_dagar": 1,
    "tidsmal_omfattande_dagar": 5,
    "avgift_kopia_kr": 5,
    "imap_server": "",
    "imap_user": "",
    "local_llm_url": "",
}


def _content_path(name):
    """Sökväg till content-fil."""
    return os.path.join(os.path.dirname(__file__), "content", name)


from functools import lru_cache


@lru_cache(maxsize=1)
def _ladda_taggar_cache():
    with open(_content_path("taggar.json"), "r", encoding="utf-8") as f:
        return tuple(json.load(f)["taggar"])


def ladda_taggar():
    """Ladda taggar från JSON-fil (cachad läsning, färsk kopia till anroparen)."""
    return [dict(t) for t in _ladda_taggar_cache()]


def las_frontmatter(content):
    """Dela 'nyckel: värde'-rader före '---' från brödtexten. Inledande '---' är valfri."""
    head, sep, body = content.lstrip("-\n").partition("\n---\n")
    if not sep:
        return {}, content
    fm = dict(line.split(":", 1) for line in head.splitlines() if ":" in line)
    return {k.strip(): v.strip() for k, v in fm.items()}, body.strip()


@lru_cache(maxsize=1)
def _ladda_mallar_cache():
    mallar = {}
    for p in sorted(Path(_content_path("mallar")).glob("*.md")):
        fm, text = las_frontmatter(p.read_text(encoding="utf-8"))
        titel = next((r[2:].strip() for r in text.splitlines() if r.startswith("# ")), "")
        mallar[fm.get("id", p.stem)] = {
            "id": fm.get("id", p.stem),
            "kategori": fm.get("kategori", ""),
            "taggar": json.loads(fm.get("taggar", "[]")),
            "variabler": json.loads(fm.get("variabler", "[]")),
            "nar_anvands": fm.get("nar_anvands", ""),
            "titel": titel,
            "text": text,
        }
    return mallar


def ladda_mallar():
    """Ladda alla mallar från content/mallar/*.md (cachad läsning, färsk kopia)."""
    return {k: {**v, "taggar": list(v["taggar"]), "variabler": list(v["variabler"])}
            for k, v in _ladda_mallar_cache().items()}


@lru_cache(maxsize=1)
def _ladda_uppdrag_cache():
    uppdrag_dir = _content_path("uppdrag")
    uppdrag = {}
    for fname in os.listdir(uppdrag_dir):
        if not fname.endswith(".md"):
            continue
        with open(os.path.join(uppdrag_dir, fname), "r", encoding="utf-8") as f:
            uppdrag[fname[:-3]] = f.read()
    return uppdrag


def ladda_uppdrag():
    """Ladda alla uppdrag från filer (cachad läsning, färsk kopia)."""
    return dict(_ladda_uppdrag_cache())


# Lagwiki
WIKI_DIR = os.path.join(CONTENT_DIR, "wiki")


@lru_cache(maxsize=4)
def _ladda_wiki_filer(wiki_dir):
    sidor = {}
    if not os.path.isdir(wiki_dir):
        return sidor
    for fn in os.listdir(wiki_dir):
        if not fn.endswith(".md"):
            continue
        path = os.path.join(wiki_dir, fn)
        with open(path, encoding="utf-8") as f:
            content = f.read()
        fm, text = las_frontmatter(content)
        lagrum = tuple(json.loads(fm.get("lagrum", "[]")))
        kalla_fil = tuple(json.loads(fm.get("kalla_fil", "[]")))
        relaterade = tuple(json.loads(fm.get("relaterade", "[]")))
        sidor[fm.get("id", fn[:-3])] = {
            "id": fm.get("id", fn[:-3]),
            "titel": fm.get("titel", fn[:-3]),
            "grupp": fm.get("grupp", ""),
            "lagrum": lagrum,
            "kalla_fil": kalla_fil,
            "kalla_url": fm.get("kalla_url", ""),
            "senast_granskad": fm.get("senast_granskad", ""),
            "relaterade": relaterade,
            "text": text,
        }
    return sidor


@lru_cache(maxsize=4)
def _lagrum_index(wiki_dir):
    idx = {}
    for id_, sida in _ladda_wiki_filer(wiki_dir).items():
        for lr in sida["lagrum"]:
            if lr not in idx:
                paragraf = lr.split(":")[-1].replace(" ", "")
                idx[lr] = f"/wiki/{id_}#p{paragraf}"
    return idx


def ladda_wiki():
    """Ladda alla wikisidor. Returnerar dict id -> sida."""
    sidor = {
        k: {**v, "lagrum": list(v["lagrum"]), "kalla_fil": list(v["kalla_fil"]), "relaterade": list(v["relaterade"])}
        for k, v in _ladda_wiki_filer(WIKI_DIR).items()
    }
    # Sidor som registratorn har uppdaterat efter en lagändring (se lagkallor.py) gäller före programmets sidor.
    for id_, rad in _wiki_uppdateringar().items():
        if id_ in sidor:
            sidor[id_]["text"] = rad["text"]
            sidor[id_]["uppdaterad_at"] = rad["godkand_at"]
            sidor[id_]["uppdaterad_av"] = rad["godkand_av"]
    return sidor


def _wiki_uppdateringar():
    from .db import db_sokvag
    db = db_sokvag()
    if not os.path.exists(db):
        return {}
    import sqlite3
    try:
        c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        c.row_factory = sqlite3.Row
        try:
            return {r["sida"]: dict(r) for r in c.execute("SELECT sida, text, godkand_at, godkand_av FROM wiki_uppdatering")}
        finally:
            c.close()
    except sqlite3.Error:
        return {}


def lagrum_lank(s):
    """Länk till wikisida för ett lagrum. None om inget träffar."""
    if not s:
        return None
    # Ta bort " st.N"
    s2 = re.sub(r" st\.\d+$", "", s.strip())
    return _lagrum_index(WIKI_DIR).get(s2)



def wiki_sok(fraga, sidor=None):
    """Sök i wikisidor. Returnerar list av {id, titel, utdrag, lank}."""
    if sidor is None:
        sidor = ladda_wiki()
    q = fraga.strip().lower()
    if not q:
        return []
    traffar = []
    for id_, sida in sidor.items():
        text = sida["text"].lower()
        titel = sida["titel"].lower()
        if q in titel or q in text:
            # Hitta första matchen för utdrag
            # Utdraget hoppar över sidans rubrik, förbehållet och "Kort sagt".
            brod = "\n".join(r for r in sida["text"].splitlines()
                             if not r.startswith(("# ", ">")) and r.strip() != "## Kort sagt")
            idx = max(brod.lower().find(q), 0)
            start = max(0, idx - 100)
            end = min(len(brod), start + 300)
            utdrag = brod[start:end]
            utdrag = re.sub(r"\{#[^}]*\}|[#>*`|]", "", utdrag)
            utdrag = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", utdrag)
            utdrag = " ".join(utdrag.split())
            # Räkna matchningar
            antal = text.count(q)
            if q in titel:
                ranking = (0, antal)
            else:
                ranking = (1, antal)
            traffar.append({
                "id": id_,
                "titel": sida["titel"],
                "utdrag": utdrag,
                "lank": f"/wiki/{id_}",
                "_ranking": ranking,
            })
    # Sortera: titel-match först, sen flest matchningar
    traffar.sort(key=lambda t: (t["_ranking"][0], -t["_ranking"][1]))
    # Ta bort ranking
    for t in traffar:
        del t["_ranking"]
    return traffar
