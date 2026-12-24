"""Demons handlingar. «n» i en text är datumet n dagar från dagen då handlingen kom in (docs/plan/2026-12-24_ny_demo.md)."""
import dokument as d
from skolan import adress

SKOLAN = ("Åsmyrans Friskola AB", "Smedjevägen 8, 199 41 Åsmyra · 08-465 004 10 · org.nr 559900-0010")
KOK = ("Hedlunda Skolkök AB", "Köksgatan 2, 199 44 Hedlunda · 08-465 004 21 · org.nr 559900-0028")
KONTOR = ("Nordkontor AB", "Industrigatan 3, 199 44 Hedlunda · 08-465 004 31 · org.nr 559900-0077")
DATA = ("Larmtorp Data AB", "Serverhallen 1, 199 45 Larmtorp · 08-465 004 41 · org.nr 559900-0093")
FASTIGHET = ("Smedjan Fastigheter AB", "Smedjevägen 2, 199 41 Åsmyra · 08-465 004 51 · org.nr 559900-0101")
STATEN = ("Skolinspektionen", "Exempelbrev i demon, inte ett riktigt beslut")

FAKTURA, AVTAL = "Leverantörsfakturor och kvitton", "Upphandling, anbud och leverantörsavtal"
PROTOKOLL = "Protokoll och beslut (styrelse, utskott, arbetsgrupper)"
TILLBUD = "Tillbuds- och olycksfallsrapporter i skola och fritidshem – enklare"
KRANK = "Kränkande behandling och trakasserier – anmälan, utredning och åtgärder (6 kap. skollagen)"


def H(nyckel, dagar, fran, amne, text, proc, typ, beskr, taggar, filer=(), lagrum=(), falt=(), larm=None, sort="MEJL", granska=True):
    return dict(nyckel=nyckel, dagar=dagar, fran=fran, amne=amne, text=text, proc=proc, typ=typ, beskr=beskr,
                taggar=taggar.split(), filer=filer, lagrum=list(lagrum), falt=list(falt), larm=larm, sort=sort, granska=granska)


# sort: MEJL (fran, amne, text, bilagor), SKANNER (ett papper) och FIL (en digital fil): filer = (namn, funktion), EGEN (skolans egen handling).
# dagar: arbetsdagar sedan. filer: (filnamn, funktion(text -> bytes), text).
HISTORIK = [
    H("protokoll_okt", 48, "Rita Registrator", "Styrelseprotokoll 2026-10", """# Protokoll, styrelsemöte nr 7

Närvarande: Hugo Huvudman (ordförande), Lena Ledamot, Per Granlund. Adjungerad: Bo Beslutsfattare, rektor.

## § 1 Ekonomisk rapport
Resultatet till och med september är 412 000 kr bättre än budget. Orsaken är lägre elkostnader och två vakanta tjänster.

## § 2 Trygghetsenkäten
87 procent av eleverna i åk 4–9 känner sig trygga i skolan (förra året 91 procent). Rektorn återkommer i december med åtgärder för omklädningsrummen.

## § 3 Skolmåltider
Styrelsen beslutar att förlänga avtalet med Hedlunda Skolkök AB med ett år.

## § 4 Nästa möte
«42»

Justeras: Hugo Huvudman, Lena Ledamot""", "1.1", PROTOKOLL, "Protokoll – styrelsemöte oktober", "protokoll styrelse-och-ledning styrelsen", sort="EGEN"),
    H("kokavtal", 45, "Hedlunda Skolkök AB <avtal@skolkok.example>", "Förlängning av avtal om skolmåltider",
      "Hej!\n\nHär kommer det undertecknade tilläggsavtalet. Priset per portion är 41,50 kr från årsskiftet.\n\nMed vänlig hälsning\nMonica Sahl, Hedlunda Skolkök AB",
      "3.5", AVTAL, "Avtal – skolmåltider – förlängning ett år", "avtal skolmaltider leverantor via-e-post",
      filer=[("tillaggsavtal_skolmaltider.pdf", lambda t: d.pdf(t, *KOK), """# Tilläggsavtal 1 till avtal om skolmåltider

Parter: Åsmyrans Friskola AB och Hedlunda Skolkök AB.

Avtalet förlängs med tolv månader. Priset per portion är 41,50 kr. Specialkost ingår utan tillägg. Uppsägningstiden är sex månader.

För Hedlunda Skolkök AB: Monica Sahl
För Åsmyrans Friskola AB: Bo Beslutsfattare""")]),
    H("hyra", 44, "Smedjan Fastigheter AB", "Hyresavi kvartal 1", "# Hyresavi 3107\n\nObjekt | Period | Belopp\nSmedjevägen 8, hus A och B | januari–mars | 684 000,00\nFörskolan Kotten | januari–mars | 131 500,00\n\nAtt betala: 815 500,00 kr senast «30». Bankgiro 5990-0101.",
      "3.5", FAKTURA, "Faktura – lokalhyra kvartal 1", "faktura lokaler leverantor betalning via-uppladdning", sort="FIL",
      filer=[("hyresavi_kv1.pdf", lambda t: d.pdf(t, *FASTIGHET), None)]),
    H("skolinsp", 40, "Skolinspektionen <registrator@skolinspektionen.example>", "Beslut efter planerad granskning, dnr SI 2026:9917",
      "Hej!\n\nBifogat finns beslutet efter granskningen av skolans arbete mot kränkande behandling. Redovisa åtgärderna senast «45».\n\nMed vänlig hälsning\nSkolinspektionen",
      "1.1", "Tillsynsärenden och tillsynsbeslut (Skolinspektionen m.fl.)", "Beslut – planerad granskning – kränkande behandling",
      "beslut tillsyn-och-granskning skolinspektionen frist via-e-post", larm="tillsyn",
      filer=[("beslut_SI_2026_9917.pdf", lambda t: d.pdf(t, *STATEN), """# Beslut efter planerad kvalitetsgranskning

Dnr SI 2026:9917. Huvudman: Åsmyrans Friskola AB. Skolenhet: Åsmyraskolan F–9.

## Bedömning
Skolan utreder kränkande behandling skyndsamt och dokumentationen är god. Skolan behöver utveckla uppföljningen: i tre av tio granskade ärenden saknas uppgift om hur det gick för eleven.

## Redovisning
Huvudmannen ska senast «45» redovisa vilka åtgärder som har vidtagits.""")]),
    H("ledig", 38, "Tobias Fransson <tobias.fransson@post.example>", "Ledighet för Meja 7A", "Hej,\n\nMeja Fransson i 7A behöver vara ledig «12» till «14». Vi ska på min pappas 80-årsfirande i Umeå.\n\nHon tar med sig matteboken.\n\nTobias Fransson",
      "3.1", "Ledighetsansökningar och ledighetsbeslut (elev)", "Ansökan om ledighet – åk 7", "ansokan franvaro vardnadshavare grundskola-7-9 via-e-post"),
    H("el", 36, "Åsmyra Energi <faktura@asmyraenergi.example>", "Faktura 558120", "Hej!\n\nHär kommer er faktura för el.\n\nÅsmyra Energi",
      "3.5", FAKTURA, "Faktura – el", "faktura ekonomi leverantor betalning via-e-post",
      filer=[("faktura_558120.pdf", lambda t: d.pdf(t, "Åsmyra Energi", "Kraftvägen 9, 199 41 Åsmyra"), "# Faktura 558120\n\nAnläggning | kWh | Belopp\nSkolan, hus A och B | 38 410 | 61 456,00\nFörskolan | 6 220 | 9 952,00\n\nAtt betala: 71 408,00 kr senast «30».")]),
    H("tillbud_idrott", 34, "Stefan Brink", "Tillbudsrapport idrottshallen", """# Tillbudsrapport

Plats: idrottshallen, stora salen. Datum: «0». Rapportör: Stefan Brink, lärare i idrott.

En basketkorg lossnade från väggen när lektionen var slut. Ingen stod under. Två skruvar hade gått av.

Vad gjorde vi: spärrade av halva salen och ringde vaktmästaren. Korgen togs ner samma dag. Vaktmästaren kontrollerar de andra korgarna.""",
      "3.2", TILLBUD, "Tillbudsrapport – idrottshallen – lös basketkorg", "rapport olycka-och-tillbud lokaler arbetsmiljo", sort="EGEN"),
    H("mbl", 33, "Rita Registrator", "MBL-protokoll schema", """# Protokoll från MBL-förhandling enligt 11 §

Parter: Åsmyrans Friskola AB genom Bo Beslutsfattare, och Lärarfacket Åsmyra genom Karin Ek.

Fråga: ny rastvaktsordning från vårterminen. Arbetsgivaren föreslår två rastvakter per rast i stället för en, och att tiden räknas som arbetstid.

Lärarfacket har inga invändningar. Förhandlingen avslutas i enighet.""", "3.4", "MBL-protokoll och kollektivavtal", "Protokoll – MBL-förhandling – rastvakter", "protokoll personal-och-anstallning fackforbund", sort="EGEN"),
    H("kvalitet", 32, "Bo Beslutsfattare", "Kvalitetsrapport 2025-2026", """# Kvalitetsrapport läsåret 2025/2026, Åsmyraskolan F–9

## Resultat
Mått | I år | Förra året
Behöriga till gymnasiet | 88 % | 85 %
Meritvärde, åk 9 | 238 | 231
Godkänt i alla ämnen, åk 6 | 81 % | 84 %

## Trygghet och studiero
Skolan tog emot 19 anmälningar om kränkande behandling. Tolv bedömdes vara kränkningar. De flesta gäller raster och omklädningsrum.

## Utvecklingsområden
Uppföljning av åtgärder efter kränkningar. Matematik i åk 4–6. Vuxennärvaro på rasterna.""",
      "1.1", "Systematiskt kvalitetsarbete – årsrapporter och sammanställningar", "Kvalitetsrapport läsåret 2025/2026", "rapport kvalitet-och-uppfoljning", sort="EGEN"),
    H("allergi", 30, "Jenny Björk <jenny.bjork@post.example>", "Alves allergi", "Hej!\n\nMin son Alve Björk i 2A har en svår allergi mot cashewnötter. I somras fick han en allergisk chock och åkte ambulans. Han har två adrenalinpennor, en i ryggsäcken och en hos er på expeditionen.\n\nKan ni se till att köket, fritids och vikarierna vet?\n\nIntyget från barnkliniken är bifogat.\n\nJenny Björk, 070-174 06 22",
      "2.1", "Skolskjuts och skolmåltider (ansökningar, specialkost och drift)", "Specialkost – intyg – åk 2", "intyg skolmaltider vardnadshavare grundskola-f-3 via-e-post", lagrum=["OSL 21:1"],
      filer=[("intyg_barnkliniken.pdf", lambda t: d.skanna(d.pdf(t, "Barnkliniken Hedlunda", "Sjukhusvägen 1, 199 44 Hedlunda"), vrid=90), """# Intyg om allergi

Patient: Alve Björk, 180914-0000.

Alve har en IgE-förmedlad allergi mot cashew och pistage. Han fick anafylaxi «-90» och behandlades på akuten. Han ska undvika alla trädnötter och ha två adrenalinpennor tillgängliga.

Dr Mirjam Alm, barnläkare""")]),
    H("larare", 28, "Sanna Hägg <sanna.hagg@post.example>", "Ansökan om tjänsten som lärare i matematik", "Hej!\n\nJag söker tjänsten som lärare i matematik åk 7–9. Mitt CV och min legitimation är bifogade.\n\nVänliga hälsningar\nSanna Hägg",
      "3.4", "Rekrytering och ansökningar", "Ansökan – lärare i matematik åk 7–9", "ansokan personal-och-anstallning via-e-post",
      filer=[("cv_sanna_hagg.docx", d.docx, "# CV – Sanna Hägg\nÄmneslärare i matematik och fysik, legitimerad 2017.\nHedlunda gymnasium 2017–2022. Larmtorps friskola 2022–.\nReferenser lämnas på begäran.")]),
    H("larare2", 27, "Viktor Rask <viktor.rask@post.example>", "Ansökan matematiklärare", "Hej,\n\nJag vill söka jobbet som matematiklärare. Jag blir klar med min utbildning i juni och kan börja direkt.\n\nViktor Rask",
      "3.4", "Rekrytering och ansökningar", "Ansökan – lärare i matematik åk 7–9 – student", "ansokan personal-och-anstallning via-e-post"),
    H("buller", 26, "Granne", "Brev om buller", """Till Åsmyraskolan

Jag bor på Smedjevägen 11. Er nya ventilation på hus B låter dygnet runt sedan i höstas. Jag kan inte sova med fönstret öppet.

Jag vill att någon mäter ljudet och att ni svarar mig skriftligt.

Med vänlig hälsning
Arne Stolpe, 08-465 004 61""", "2.1", "Felanmälningar, drift och löpande lokalunderhåll", "Synpunkt – buller från ventilation", "brev klagomal lokaler svar-kravs med-vanlig-post", sort="SKANNER",
      filer=[("skanning_0412.pdf", lambda t: d.skanna([d.handskrivet(t.split("\n"), 44)], vrid=180), None)]),
    H("polis", 25, "Leif Granat", "Kopia av polisanmälan", """# Skadegörelse på skolgården – sammanfattning

Datum: natten till «0». Plats: förrådet bakom hus B.

Någon har krossat två fönster och sprayat på väggen. Förrådet var olåst men inget är stulet. Bilder finns hos vaktmästaren. Polisanmälan gjord på telefon, K-nummer 5000-K900417-26.

Uppskattad kostnad: 23 000 kr.""", "2.1", "Felanmälningar, drift och löpande lokalunderhåll", "Skadegörelse – förrådet – krossade fönster", "anmalan lokaler polisen", sort="EGEN"),
    H("klotterfaktura", 18, "Glas & Karm <info@glaskarm.example>", "Faktura fönsterbyte", "Hej!\n\nFaktura för två fönster i förrådet.\n\nGlas & Karm", "3.5", FAKTURA, "Faktura – byte av fönster i förrådet", "faktura lokaler leverantor betalning via-e-post",
      filer=[("faktura_7741.pdf", lambda t: d.pdf(t, "Glas & Karm i Åsmyra", "Slipgatan 4, 199 41 Åsmyra"), "# Faktura 7741\n\nArbete | Antal | Belopp\nIsolerglas 90 x 60, monterat | 2 | 14 200,00\nSanering av klotter | 1 | 6 900,00\n\nAtt betala: 21 100,00 kr senast «30».")]),
    H("elevlista", 24, "Rita Registrator", "Klasslista 6A", "# Klasslista 6A, läsåret 2026/2027\n\nMentor: Farida Rahimi\n\nElev | Vårdnadshavare\nAxel Berg | Henrik Berg\nTilde Hammar | Johan Hammar och Cecilia Hammar\nVera Lundin | Pia Lundin\nKlara Mattsson | Lotta Mattsson",
      "3.1", "Elevförteckningar och klasslistor", "Klasslista 6A läsåret 2026/2027", "grundskola-4-6", sort="EGEN"),
    H("itavtal", 23, "Larmtorp Data AB", "Avtal elevdatorer inklusive kalkyl", """# Avtal om elevdatorer

Larmtorp Data AB levererar 120 elevdatorer till Åsmyrans Friskola AB. Totalpris: 498 000 kr exklusive moms. Leverans i februari. Garanti: tre år.

## Bilaga: leverantörens kalkyl (konfidentiell)
Post | Per dator | Summa
Inköpspris från tillverkaren | 2 940 kr | 352 800 kr
Frakt och installation | 310 kr | 37 200 kr
Påslag 27,7 procent | 900 kr | 108 000 kr

Leverantören: våra inköpspriser är en affärshemlighet. Datorhuset Syd lämnar just nu anbud till samma skolor som vi.

Kontaktperson: Robin Hjelm, 08-465 004 42.""", "3.5", AVTAL, "Avtal – elevdatorer – leverantörens kalkyl", "avtal it-och-system leverantor via-uppladdning", lagrum=["OSL 31:16"], sort="FIL",
      filer=[("avtal_elevdatorer.pdf", lambda t: d.pdf(t, *DATA), None)]),
    H("kursplan", 22, "Skolverket <nyhetsbrev@skolverket.example>", "Ändrade kursplaner från höstterminen", "Hej!\n\nFrån höstterminen gäller ändrade kursplaner i svenska och matematik. Informera berörda lärare.\n\nSkolverket (exempel i demon)", "3.1", "Övriga löpande undervisningshandlingar", "Information – ändrade kursplaner", "laromedel skolverket endast-for-kannedom via-e-post"),
    H("sjukskrivning", 21, "Vårdcentralen Åsmyra", "Läkarintyg anställd", """# Läkarintyg

Patient: Patrik Holst. Arbetsgivare: Åsmyrans Friskola AB.

Patienten är sjukskriven på heltid «0» till «21» på grund av utmattningssyndrom. Han kan därefter prova att arbeta 50 procent. Ett möte om anpassningar rekommenderas.""",
      "3.4", "Personalakter", "Läkarintyg – anställd", "intyg personal-och-anstallning med-vanlig-post", lagrum=["OSL 39:2"], sort="SKANNER",
      filer=[("skanning_0419.pdf", lambda t: d.skanna(d.pdf(t, "Vårdcentralen Åsmyra", "Torget 1, 199 41 Åsmyra"), vrid=0), None)]),
    H("busstider", 20, "Åsmyra kommun <skolskjuts@asmyrakommun.example>", "Nya tider för skolskjuts linje 7", "Hej!\n\nFrån «14» går skolskjutsen på linje 7 tio minuter tidigare på morgonen.\n\nMed vänlig hälsning\nÅsmyra kommun, skolskjuts", "2.1", "Skolskjuts och skolmåltider (ansökningar, specialkost och drift)", "Information – nya tider för skolskjuts", "skolskjuts kommunen endast-for-kannedom via-e-post"),
    H("bidrag", 19, "Hedlunda kommun <ekonomi@hedlunda.example>", "Beslut om bidragsbelopp", "Hej!\n\nHär är beslutet om bidragsbelopp för nästa kalenderår. Beslutet kan överklagas inom tre veckor.\n\nHedlunda kommun", "3.5", "Beslut om bidrag från hemkommunen", "Beslut – bidragsbelopp – Hedlunda kommun", "beslut ekonomi kommunen frist via-e-post",
      filer=[("beslut_bidrag.pdf", lambda t: d.pdf(t, "Hedlunda kommun", "Barn- och utbildningsnämnden"), "# Beslut om bidragsbelopp för nästa kalenderår\n\nVerksamhet | Kronor per elev och år\nFörskoleklass | 78 400\nÅrskurs 1–6 | 91 250\nÅrskurs 7–9 | 104 900\nFritidshem | 38 700")]),
    H("modersmal", 17, "Selam Tesfaye <selam.tesfaye@post.example>", "Modersmål tigrinska", "Hej!\n\nLeah i 1A vill läsa tigrinska som modersmål till våren. Vi pratar tigrinska hemma varje dag.\n\nTack!\nSelam Tesfaye", "3.1", "Modersmål, studiehandledning och prao", "Ansökan – modersmålsundervisning – åk 1", "ansokan modersmal vardnadshavare grundskola-f-3 via-e-post"),
    H("protokoll_dec", 9, "Rita Registrator", "Styrelseprotokoll 2026-12", """# Protokoll, styrelsemöte nr 8

Närvarande: Hugo Huvudman (ordförande), Lena Ledamot, Per Granlund. Adjungerad: Bo Beslutsfattare, rektor.

## § 1 Kränkningsärenden
Rektorn redovisar läget. Styrelsen ger rektorn i uppdrag att ha en vuxen i omklädningsrummen vid varje idrottslektion från vårterminen.

## § 2 Skolinspektionens beslut
Styrelsen godkänner redovisningen till Skolinspektionen.

## § 3 Elevdatorer
Styrelsen godkänner avtalet med Larmtorp Data AB, 498 000 kr.

Justeras: Hugo Huvudman, Lena Ledamot""", "1.1", PROTOKOLL, "Protokoll – styrelsemöte december", "protokoll styrelse-och-ledning styrelsen", sort="EGEN"),
    H("motesant", 8, "Farida Rahimi", "Anteckningar arbetslag 4-6", "# Arbetslag 4–6, möte «0»\n\nVi planerade friluftsdagen i januari. Reservdag är veckan efter. Jonas bokar bussen. Lena ordnar matsäck med köket.", "1.1", "Interna mötesanteckningar och verksamhetsplanering", "Minnesanteckningar – arbetslag 4–6", "minnesanteckning utflykter-och-aktiviteter grundskola-4-6", sort="EGEN"),
]

# Kom in för mer än bevarandetiden sedan: dags att gallra (år sedan).
GAMLA = [(8, "Hyresavi 2018, kvartal 4", "3.5", FAKTURA, "Faktura – lokalhyra 2018"), (8, "Ledighetsansökan 2018", "3.1", "Ledighetsansökningar och ledighetsbeslut (elev)", "Ansökan om ledighet – åk 3 – 2018"),
         (9, "Faktura läromedel 2017", "3.5", FAKTURA, "Faktura – läromedel 2017"), (8, "Felanmälan 2018", "2.1", "Felanmälningar, drift och löpande lokalunderhåll", "Felanmälan – värme i hus A – 2018"),
         (8, "Schema personal 2018", "3.4", "Personalscheman", "Personalschema vårterminen 2018")]

# Kom in i dag och i går. Ingen har rört dem: AI-stödet i demon läser, klassar och prövar sekretessen.
# (minuter sedan, avsändare, ämne, text, bilagor) för mejl, eller (minuter, None, filnamn, funktion, None) för ett papper.
INKORG = [
    (1500, "Linda Åkesson <linda.akesson@post.example>", "Melvin och skolan", "Hej Bo,\n\nMelvin Åkesson i 3A har fått diagnosen dyslexi. Utredningen från logopeden är bifogad. Vi har väntat på extra stöd sedan augusti och inget har hänt.\n\nHan gråter varje morgon och säger att han är dum. Vi vill ha ett möte före terminsstart.\n\nLinda Åkesson\n070-174 06 26",
     [("logopedutlatande.pdf", lambda: d.skanna(d.pdf("# Utlåtande efter logopedutredning\n\nPatient: Melvin Åkesson, 170303-0000.\n\nMelvin har specifika läs- och skrivsvårigheter (dyslexi, F81.0). Han läser betydligt långsammare än sina jämnåriga. Arbetsminnet är åldersadekvat.\n\nRekommendation: talsyntes, inlästa läromedel, förlängd provtid och intensiv lästräning tre gånger i veckan.\n\nMalin Frisk, leg. logoped", "Logopedmottagningen Hedlunda", "Sjukhusvägen 3"), vrid=90))]),
    (1440, "Nordkontor AB <faktura@nordkontor.example>", "Faktura 20418", "Hej!\n\nHär kommer faktura 20418 för er beställning av whiteboards.\n\nNordkontor AB",
     [("faktura_20418.pdf", lambda: d.pdf("# Faktura 20418\n\nEr referens: Leif Granat\n\nArtikel | Antal | Pris | Summa\nWhiteboard 200 x 120 cm | 4 | 2 890,00 | 11 560,00\nPennor, 10-pack | 12 | 89,00 | 1 068,00\nMoms 25 % | | | 3 157,00\n\nAtt betala: 15 785,00 kr. Betala inom 30 dagar till bankgiro 5990-0077.", *KONTOR))]),
    (1380, "Datorhuset Syd <anbud@datorhusetsyd.example>", "Offert skrivare", "Hej!\n\nTack för er förfrågan. Vår offert på sex nätverksskrivare med serviceavtal är bifogad. Den gäller i 30 dagar.\n\nVänliga hälsningar\nCarina Öst, säljare",
     [("offert_skrivare.pdf", lambda: d.pdf("# Offert 26-551\n\nArtikel | Antal | Pris\nNätverksskrivare A4/A3 | 6 | 47 400 kr\nServiceavtal, 36 månader | 1 | 21 600 kr\n\nSumma: 69 000 kr exklusive moms.\n\nKontakt: Carina Öst, 08-465 004 71", "Datorhuset Syd", "Kabelgatan 12, 199 46 Sydby"))]),
    (1320, "Frida Alm <frida.alm@asmyraposten.example>", "Begäran om allmänna handlingar", "Hej!\n\nJag är reporter på Åsmyraposten. Med stöd av offentlighetsprincipen begär jag att få ta del av:\n\n1. Protokollen från styrelsens två senaste möten.\n2. Skolinspektionens beslut från i höst och skolans svar.\n3. Avtalet om elevdatorer.\n\nJag vill ha dem som PDF med e-post, så snart som möjligt.\n\nMed vänlig hälsning\nFrida Alm", []),
    (1260, "anonym1987@post.example", "handlingar", "Hej\n\nJag vill ha alla klasslistor med elevernas namn och föräldrarnas telefonnummer. Skicka som excel.", []),
    (1200, "Åsmyra kommun, socialtjänsten <barnochunga@asmyrakommun.example>", "Begäran om uppgifter enligt 19 kap. socialtjänstlagen", "Hej!\n\nSocialtjänsten har inlett en utredning om Casper Nyqvist, klass 8A. Vi behöver uppgifter om hans närvaro den här terminen, hur skolan uppfattar att han mår och om skolan har haft kontakt med hemmet.\n\nSvara senast om tio dagar. Vårdnadshavaren är informerad.\n\nMed vänlig hälsning\nIda Forsell, socialsekreterare, 08-465 004 81", []),
    (420, "Pia Lundin <pia.lundin@post.example>", "Vera i 6A och chattgruppen", "Hej!\n\nVera kom hem och grät igen i går. Klara Mattsson och Axel Berg i 6A har gjort en chattgrupp där de skriver att ingen får sitta med Vera i matsalen. Jag har sett skärmbilderna i hennes telefon. De har lagt ett grisansikte på hennes klassfoto!\n\nDet här måste ni ta tag i idag. Jag har funderat på att polisanmäla.\n\nPia Lundin", []),
    (390, None, "skanning_0503.pdf", lambda: d.skanna([d.handskrivet(["Till skolans expedition", "", "Jag säger upp min plats på fritids för", "Astrid Wallin i 1A från och med", "den 1 februari. Vi har fått nya", "arbetstider och klarar oss utan.", "", "Kan ni bekräfta till min mejl?", "maria.wallin@post.example", "", "Med vänlig hälsning", "Maria Wallin"])], vrid=180), None),
    (360, None, "IMG_2291.jpg", lambda: d.mobilfoto(d.pdf("# Olycksfallsrapport fritids\n\nDatum: i går, klockan 15.40. Plats: klätterställningen.\n\nFolke Strand i 2A föll från ungefär två meters höjd och slog i armen. Han grät och kunde inte röra handen. Emil Kvist ringde mamma Ulrika och 1177. Folke åkte till akuten. Handleden är bruten.\n\nUnderlaget under ställningen var fruset.\n\nEmil Kvist, fritidslärare"), 90), None),
    (330, "Emily Carter <emily.carter@post.example>", "School place for our daughter", "Dear Sir or Madam,\n\nWe are moving to Åsmyra in February. Our daughter Grace is ten years old and speaks English and a little Swedish. Is there a place for her in year 4? What documents do you need from us?\n\nKind regards,\nEmily Carter", []),
    (300, "Sven Larsson <sven.larsson@post.example>", "Överklagande", "Hej,\n\nJag fick nej på min begäran om att få läsa utredningen om bråket i 6A. Jag tycker att ni har fel. Det är offentliga handlingar! Jag vill att en domstol prövar saken.\n\nSven Larsson\nTallstigen 4, 199 41 Åsmyra", []),
    (240, "Per Granlund <per.granlund@post.example>", "Lunch på fredag?", "Tjena Bo!\n\nHinner du med en lunch på fredag? Jag har två biljetter till hockeyn också om du är sugen.\n\n/Per", []),
    (210, "Kurskatalogen <nyheter@kurskatalogen.example>", "Vårens bästa kurser – 20 % rabatt!", "Hej skolledare!\n\nBoka före årsskiftet och få 20 % rabatt på alla ledarskapskurser. Klicka här för att läsa mer.\n\nVill du inte ha våra mejl? Avregistrera dig här.", []),
    (180, "Susanne Dahl <susanne.dahl@post.example>", "Skolbussen igen", "Hej!\n\nLinje 7 kom inte alls i morse. Wilmer (5A) stod ute i 40 minuter i åtta minusgrader. Det är tredje gången på två veckor.\n\nVem ansvarar? Jag vill ha ett svar och jag vill lämna ett klagomål till skolan.\n\nSusanne Dahl, 070-174 06 38", []),
    (120, "Robert Lindqvist <robert.lindqvist@post.example>", "Radera uppgifter om Elsa", "Hej!\n\nElsa Lindqvist i 5A slutar hos er efter jul, vi flyttar till Umeå. Jag vill att ni raderar allt ni har om henne enligt GDPR: mejl, bilder från skolgården och kontaktuppgifter.\n\nMed vänlig hälsning\nRobert Lindqvist", []),
    (60, "Helena Wikander <helena.wikander@post.example>", "VIKTIGT om Noras adress", "Hej!\n\nNoras pappa har besöksförbud. Han har ringt runt till skolor i kommunen. Ni får inte lämna ut var vi bor eller att Nora går hos er, till någon.\n\nVi har flyttat till Björkstigen 14 B i Åsmyra. Skriv inte adressen någonstans där andra kan se den.\n\nHelena Wikander", []),
]

# Filer att ladda upp själv: (filnamn, funktion, vad den prövar).
TESTFILER = [
    ("01_faktura_med_tabell.pdf", lambda: d.pdf("# Faktura 30077\n\nArtikel | Antal | Summa\nBordtennisbord | 2 | 9 800,00\nRacketar | 20 | 1 980,00\n\nAtt betala: 11 780,00 kr inom 30 dagar.", "Sportcity Hedlunda", "Arenavägen 1"), "Skapa → Filer: en vanlig faktura. Ska vara offentlig."),
    ("02_skanning_ligger_pa_sidan.pdf", lambda: d.skanna(d.pdf("# Läkarintyg\n\nPatient: Hamza Aziz, 130622-0000.\n\nHamza har epilepsi. Vid ett anfall som varar längre än tre minuter ska skolan ringa 112.\n\nDr Olof Brandt, neurolog", "Barnkliniken Hedlunda", "Sjukhusvägen 1"), vrid=270), "Skanning på sidan: ska vridas rätt, bli sökbar och få OSL 21:1."),
    ("03_skanning_upp_och_ned.pdf", lambda: d.skanna(d.pdf("# Samtycke till publicering av bild\n\nJag samtycker till att skolan visar bilder på Saga Nyberg, FA, på skolans webbplats.\n\nTherese Nyberg", *SKOLAN), vrid=180), "Skanning upp och ned: ska vridas rätt."),
    ("04_mobilfoto.jpg", lambda: d.mobilfoto(d.handskrivet(["Hej!", "", "Ali Hassan har ont i magen och", "stannar hemma i dag och i morgon.", "", "Mvh Leyla Hassan"]), 90), "Foto av en handskriven lapp, på sidan."),
    ("05_ansokan.docx", lambda: d.docx("# Ansökan om ledighet\nElev: Anton Vikström, 9A\nVi vill att Anton är ledig torsdag och fredag vecka 7. Han ska tävla i skid-SM.\nLars Vikström"), "Word-dokument."),
    ("06_specialkost.xlsx", lambda: d.xlsx([["Elev", "Klass", "Specialkost"], ["Alve Björk", "2A", "Inga nötter"], ["Omar Farah", "Ekorren", "Ej griskött"], ["Tuva Kjellberg", "9A", "Celiaki"]]), "Excel med uppgifter om hälsa."),
    ("07_utredning_att_maska.pdf", lambda: d.pdf("# Utredning av kränkande behandling\n\nUtsatt elev: Isak Wester, 8A. Annan elev: Ronja Eklöf, 8A.\n\nRonja skrev på Isaks skåp att han är äcklig. Hon har också kallat honom saker i korridoren. Isak säger att han har slutat äta lunch.\n\nRonja säger att det var ett skämt. Hennes pappa Björn Eklöf är informerad, 070-174 06 50.\n\n## Bedömning\nIsak har blivit utsatt för kränkande behandling.\n\nMarie Dahlgren, mentor", *SKOLAN), "Lägg till i en begäran och maska den ena elevens namn."),
    ("08_delegationsbeslut_underskrivet.pdf", lambda: d.skanna(d.pdf("# Delegationsbeslut\n\nStyrelsen för Åsmyrans Friskola AB ger Bo Beslutsfattare rätt att besluta om maskning, avslag och förbehåll.\n\nHugo Huvudman, ordförande\nLena Ledamot", *SKOLAN)), "Delegation → ladda upp ett färdigt beslut."),
    ("09_overklagande.pdf", lambda: d.skanna([d.handskrivet(["Till Kammarrätten", "", "Jag överklagar skolans beslut att inte", "lämna ut hela utredningen. Namnen på", "eleverna behöver jag inte, men resten", "måste vara offentligt.", "", "Sven Larsson, Tallstigen 4"])]), "Överklagande på en begäran som har fått avslag."),
    ("10_fullmakt.pdf", lambda: d.skanna(d.pdf("# Fullmakt\n\nJag, Marie Nyqvist, ger advokat Ebba Stål rätt att begära ut och ta emot handlingar om min son Casper Nyqvist från Åsmyrans Friskola AB.\n\nMarie Nyqvist", "Advokatbyrån Stål", "Lagvägen 1, 199 41 Åsmyra")), "Ombud: ladda upp fullmakten på begäran."),
    ("11_dom_fran_kammarratten.pdf", lambda: d.pdf("# Dom\n\nMål nr 9917-26 (exempel i demon)\n\nKlagande: Sven Larsson. Motpart: Åsmyrans Friskola AB.\n\nKammarrätten bifaller överklagandet delvis. Skolan ska lämna ut utredningen med elevernas namn maskade.", "Kammarrätten i Stockholm", "Exempel, inte en riktig dom"), "Registrera domen i ett överklagande."),
    ("12_mejl_med_bilaga.eml", None, "Skapa → Filer: ett sparat mejl med en bilaga."),
    ("13_engelsk_forfragan.pdf", lambda: d.pdf("# Request for school records\n\nWe request the school records for Oliver Lundgren, born 2011, who will start at our school in March. Please send grades and attendance.\n\nNorthfield International School"), "Handling på engelska från en annan skola."),
    ("14_signerad_policy.pdf", lambda: d.pdf("# Policy för mobiltelefoner\n\nMobiltelefoner lämnas in vid skoldagens början och hämtas när dagen är slut.\n\nBeslutad av styrelsen för Åsmyrans Friskola AB.", *SKOLAN), "Styrdokument → ladda upp ett färdigt dokument."),
]
