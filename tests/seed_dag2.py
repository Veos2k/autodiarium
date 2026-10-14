"""Fyll demodiariet med 50 mer realistiska handlingar med innehåll.

Användning: uv run python tests/seed_dag2.py <katalog>
Förutsätter att katalogen redan har ett demodiarium (d.db och obj).
Alla handlingar är OKLASSADE och ligger i inkorgen.
Deterministiskt med random.Random(20261013). Inga LLM-anrop.

(användaren 2026-10-12)
"""
import os
import sys
import random
import hashlib
import io
import zipfile
from datetime import datetime, timedelta

SEED = 20261013


def stockholm_now():
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("Europe/Stockholm"))
    except Exception:
        return datetime.now()


def _pdf(text, img_mode=False):
    import pymupdf
    doc = pymupdf.open()
    page = doc.new_page()
    if img_mode:
        from PIL import Image, ImageDraw
        img = Image.new("RGB", (1200, 1600), "white")
        draw = ImageDraw.Draw(img)
        y = 50
        for line in text.split("\n"):
            if y > 1500:
                break
            draw.text((50, y), line, fill="black")
            y += 30
        buf = io.BytesIO()
        img.save(buf, format="JPEG")
        img_bytes = buf.getvalue()
        doc.close()
        doc = pymupdf.open()
        page = doc.new_page()
        page.insert_image(pymupdf.Rect(30, 30, 555, 770), stream=img_bytes)
    else:
        page.insert_textbox(pymupdf.Rect(50, 50, 545, 792), text, fontsize=11)
    return doc.tobytes()


def _eml(fran, till, amne, text):
    return (f"From: {fran}\n"
            f"To: {till}\n"
            f"Subject: {amne}\n"
            f"Date: {stockholm_now().isoformat()}\n"
            f"MIME-Version: 1.0\n"
            f"Content-Type: text/plain; charset=utf-8\n\n"
            f"{text}")


def _docx(text):
    paras = "".join(f"<w:p><w:r><w:t>{line}</w:t></w:r></w:p>" for line in text.split("\n"))
    doc_xml = (
        "<w:document xmlns:w=\"http://schemas.openxmlformats.org/"
        "wordprocessingml/2006/main\"><w:body>" + paras + "</w:body></w:document>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(
            "[Content_Types].xml",
            "<Types xmlns=\"http://schemas.openxmlformats.org/"
            "package/2006/content-types\">"
            "<Default Extension=\"xml\" ContentType=\"application/xml\"/>"
            "<Override PartName=\"/word/document.xml\" "
            "ContentType=\"application/vnd.openxmlformats-officedocument."
            "wordprocessingml.document.main+xml\"/></Types>",
        )
        z.writestr(
            "word/_rels/document.xml.rels",
            "<Relationships xmlns=\"http://schemas.openxmlformats.org/"
            "package/2006/relationships\"></Relationships>",
        )
        z.writestr("word/document.xml", doc_xml)
    return buf.getvalue()


def seed(katalog, tom=False):
    from diarium.db import connect, init_db
    from diarium.store import Store
    from diarium import service as s
    from diarium.intake import ingest

    if tom:
        import shutil
        for f in ("d.db",):
            p = os.path.join(katalog, f)
            if os.path.exists(p):
                os.remove(p)
        obj = os.path.join(katalog, "obj")
        if os.path.exists(obj):
            shutil.rmtree(obj)

    db_path = os.path.join(katalog, "d.db")
    obj_path = os.path.join(katalog, "obj")
    os.makedirs(obj_path, exist_ok=True)

    conn = connect(db_path)
    init_db(conn)
    store = Store(obj_path)

    rng = random.Random(SEED)
    nu = stockholm_now()

    # --- 50 realistiska handlingar ---

    # 1. Protokoll – styrelsemöte
    protokoll_text = """Protokoll
Styrelsemöte för Exempelskolan AB
Datum: 2026-10-15, kl. 18:00–20:30
Plats: Skolans konferensrum, Skolvägen 1

Närvarande:
Anna Ordförande (ordförande)
Lars Ledamot
Bo Beslutsfattare
Karin Karlsson (sekreterare)
Peter Persson (ledamot)

Frånvarande:
Inga

Diarienummer: 2026-XXXX

1. Öppnande
Ordföranden öppnar mötet kl. 18:05 och konstaterar att alla styrelseledamöter är närvarande.
Dagen är öppen.

2. Godkännande av dagordning
Styrelsen godkänner förelagd dagordning.

3. Godkännande av protokoll från föregående möte
Protokollet från mötet 2026-09-15 godkänns utan ändringar.

4. Ekonomi
Ekonomiansvarig Bo Beslutsfattare redogör för läget:
- Budget för Q3 2026: Överskott på 12 000 kr
- Fakturor att betala: 45 000 kr (varav 3 st. över 10 000 kr)
- Fakturor att debitera: 38 000 kr

Styrelsen beslutar att godkänna förelagda betalningar.

5. Personal
Rektor informerar om att en lärare i åk 4 har ansökt om ledighet för föräldraledighet
från och med 2026-11-01. Rekrytering av ersättare påbörjas.

Styrelsen beslutar att godkänna ersättningsrekrytering.

6. Elevhälsa
Elevhälsan har noterat ökad frånvaro i åk 3 och 7. Skolan har kontaktat elevhälsan för
stöd. Ingen kränkande behandling har anmälts under perioden.

7. Övrigt
- Styrelsen diskuterar införande av nytt elevvårdssystem.
- Beslut: Beställ in offerter från tre leverantörer.

8. Nästa möte
Nästa styrelsemöte planeras till 2026-11-12, kl. 18:00.

Stängning
Ordföranden stänger mötet kl. 20:30.

Protokollet fördes av: Karin Karlsson
Kontrollad av: Anna Ordförande"""

    conn.execute("BEGIN")
    # Protokoll som egenhandling
    prot_data = _pdf(protokoll_text)
    prot_hid = ingest(conn, store, prot_data, "protokoll_2026-10-15.pdf",
                      "application/pdf", kanal="EGEN", inkom=nu.isoformat())
    conn.commit()

    # 2. Faktura – el
    faktura_el = """FAKTURA
Fakturanummer: 2026-8842
Datum: 2026-10-14
Förfallodag: 2026-10-28

Till:
Exempelskolan AB
Skolvägen 1
123 45 Exempelstad

Från:
Elnätet AB
Servicevägen 5
123 40 Elstad

Elenergi – september 2026
Förbrukning: 2 450 kWh
Pris per kWh: 1,25 kr
Belopp: 3 062,50 kr

Nätkostnad:
Förbrukning: 2 450 kWh
Pris per kWh: 0,85 kr
Belopp: 2 082,50 kr

Moms (25%): 1 372,50 kr

TOTALT ATT BETALA: 6 517,50 kr

Betala till: Elnätet AB, SE12 3456 7890 1234 5678 9012
Referens: 2026-8842"""
    f_el = _eml("faktura@elnatet.example.se", "ekonomi@skolan.example",
                "Faktura 2026-8842 – elseptember", faktura_el)
    hid = ingest(conn, store, f_el.encode(), "faktura_el.eml", "application/eml",
                   kanal="MEJL", inkom=nu.isoformat())
    conn.commit()

    # 3. Anmälan om kränkande behandling
    kranking = """Hej,

Jag skriver detta med tyngd i magen. Min son, som går i åk 4B, har under
de senaste tre veckorna blivit utstängd från leken på raster av två
kamrater i klassen. De kallar honom smeknamn och har en gång slagit
honom på ryggen hårt.

Min son har börjat vägra att gå till skolan. Han säger att han är rädd
för rasterna. Jag har pratat med honom och han har inte vågat berätta
innan.

Kan ni undersöka saken? Jag vill att det tas på allvar.

Med vänlig hälsning,
Sara Lindqvist
(Mamma till [elev], åk 4B)"""
    k_data = _eml("sara.lindqvist@example.se", "skolledning@skolan.example",
                  "Anmälan – min son blir kränkt", kranking)
    hid = ingest(conn, store, k_data.encode(), "krankande.eml", "application/eml",
                   kanal="MEJL", inkom=nu.isoformat())
    conn.commit()

    # 4. Skrivelse från Skolverket
    skolverket = """SKOLVERKET
Box 271 03, 551 81 Jönköping

Dnr: 2026-4482
Enhet: Utbildningsinspektionen

Exempelskolan AB
c/o Rektor
Skolvägen 1
123 45 Exempelstad

Ärende: Kontroll av elevomsorgsarbete

Enligt 10 kap. 1 § skollagen (2010:800) ska huvudmannen för en skola
se till att det finns en ordning för att förebygga kränkande
behandlande och för att åtgärda kränkande behandling som upptäcks.

Skolverket har med anledning av inkomna uppgifter beslutat att genomföra
en kontroll av elevomsorgsarbetet vid Exempelskolan AB.

Kontrollen kommer att ske den 2026-11-05 klockan 09:00. Skolverket
kommer att beakta:
- Skolans rutiner för anmälan av kränkande behandling
- Dokumentation av genomförda åtgärder
- Elevens möjlighet att delta

Vänligen bekräfta att ni har mottagit detta brev och att ni är beredda
på kontrollen.

Med vänlig hälsning,

// Inspektör
Namn: Erik Sjöberg
Skolverket, Utbildningsinspektionen"""
    sv_data = _pdf(skolverket)
    hid = ingest(conn, store, sv_data, "skolverket_brev.pdf", "application/pdf",
                   kanal="SKANNER", inkom=nu.isoformat())
    conn.commit()

    # 5. Jobbansökan med CV
    cv_text = """Hej,

Jag har sett att ni söker en matematiklärare för åk 7-9. Jag är
intresserad och bifogar mitt CV.

Jag har undervisat i matematik i 8 år, varav de senaste 3 åren på
friskolor. Jag har specialistkompetens i specialpedagogik och har
arbeteat med elever med dyslexi.

Jag är tillgänglig för intervju när som helst nästa vecka.

Med vänlig hälsning,
Erik Lund
Matematiklärare
Telefon: 070-123 45 67
E-post: erik.lund@example.se

--- CV ---

Erik Lund
Född: 1985-03-15
Bor: Exempelstad

Yrkeserfarenhet:
- Matematiklärare, Friskolan AB, 2020–nu
- Matematiklärare, kommunal skola, 2015–2020

Utbildning:
- Lärarexamen matematik, Uppsala universitet, 2015
- Kandidat matematik, 2013

Kompetenser:
- Specialpedagogik
- Digitala verktyg
- Projektledning"""
    cv_data = _docx(cv_text)
    hid = ingest(conn, store, cv_data, "cv_erik_lund.docx",
                   "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                   kanal="MEJL", inkom=nu.isoformat())
    conn.commit()

    # 6. Sjukintyg
    sjukintyg = """SJUKINTYG

Patient: Maria Andersson
Personnummer: 19850412-3456

Läkare: Dr. Lars Svanberg
Klinik: Vårdcentralen Solberg
Datum: 2026-10-14

Jag intygar att Maria Andersson är sjuk från och med 2026-10-13 och
förväntas vara sjukskriven i ca 5 arbetsdagar.

Diagnos: Akut bronkit (J20)
Behandling: Vila, vätska, antibiotika

Läkarens signatur:
[signatur]

Dr. Lars Svanberg, specialist läkare
Legitimationsnummer: L-12345"""
    si_data = _pdf(sjukintyg)
    hid = ingest(conn, store, si_data, "sjukintyg_andersson.pdf", "application/pdf",
                   kanal="UPLOAD", inkom=nu.isoformat())
    conn.commit()

    # 7. Offert – IT-service
    offert = """OFFERT

Offertnummer: O-2026-1042
Datum: 2026-10-13
Giltig till: 2026-11-13

Till: Exempelskolan AB
Från: IT-Hjälp AB, c/o Johan IT, it-hjalp@example.se

Beskrivning av arbete:
Installation och konfiguration av nytt elevvårdssystem
- Installation av programvara på 5 datorer
- Konfiguration och anpassning
- Utbildning av personal (2 st. pass à 3 timmar)
- Support första månad

Arbete: 40 timmar x 750 kr/tim = 30 000 kr
Programlicenser: 8 000 kr

Totalt: 38 000 kr (exkl. moms)
Moms 25%: 9 500 kr
TOTALT: 47 500 kr

Betalvillkor: 14 dagar netto
Leveranstid: 2-3 veckor från beställning

Med vänlig hälsning,
Johan IT
IT-Hjälp AB"""
    of_data = _eml("johan.it@it-hjalp.example.se", "ekonomi@skolan.example",
                   "Offert – nytt elevvårdssystem", offert)
    hid = ingest(conn, store, of_data.encode(), "offert_it.eml", "application/eml",
                   kanal="MEJL", inkom=nu.isoformat())
    conn.commit()

    # 8. Begäran om allmän handling
    begaran_text = """Hej,

Jag begär enligt offentlighetsprincipen (6 kap. offentlighets- och
sekretesslagen) att få ta del av följande handlingar:

1. Protokoll från styrelsemöten för Exempelskolan AB för perioden
   2026-01-01 till och med 2026-10-01
2. Budget för skolan för år 2026
3. Avtal med Skolmatservice AB

Jag vill gärna få handlingarna digitalt, som PDF-filer, via e-post.

Med vänlig hälsning,
Anders Nyberg
anders.nyberg@example.se
070-987 6543"""
    bg_data = _eml("anders.nyberg@example.se", "registrator@skolan.example",
                   "Begäran om allmän handling – protokoll och budget", begaran_text)
    hid = ingest(conn, store, bg_data.encode(), "begaran.eml", "application/eml",
                   kanal="MEJL", inkom=nu.isoformat())
    conn.commit()

    # 9. Rapport – elevhälsa
    elevhalsa = """RAPPORT FRÅN ELEVHÄLSAN

Skola: Exempelskolan AB
Period: September 2026
Datum för rapport: 2026-10-14

Frånvaro:
Totalt antal elever: 245
Dagar med frånvaro (sjuk): 187
Dagar med frånvaro (övrigt): 45
Genomsnittlig frånvaro per elev: 0,95 dagar/månad

Frånvaro per årskurs:
Åk F: 0,8 dagar
Åk 1-3: 0,9 dagar
Åk 4-6: 1,0 dagar
Åk 7-9: 1,2 dagar

Klagomål och anmälningar:
- Anmälningar om kränkande behandling: 0
- Klagomål över mat: 3
- Klagomål över ljud: 1

Rekommendationer:
- Öka rastvakter på eftermiddagen
- Bedöm behovet av stöd i åk 7 (ökad frånvaro)

Elevhälsan:
Elevhälsan bedömer att skolans arbete med elevhälsa är goda.
Frånvaron är inom normala gränser.

// Elevhälsan
Namn: Anna Sjuksköterska"""
    eh_data = _pdf(elevhalsa)
    hid = ingest(conn, store, eh_data, "elevhalsa_sep.pdf", "application/pdf",
                   kanal="UPLOAD", inkom=nu.isoformat())
    conn.commit()

    # 10. Avtal – städning
    avtal = """AVTAL OM STÄDTJÄNSTER

Avtalet ingås mellan:
Kund: Exempelskolan AB, orgnr 556000-0000
Leverantör: Renhållning AB, orgnr 556000-1111

1. Avtalets omfattning
Leverantören utför städning av skolans lokaler enligt följande:
- Daglig städning av klassrum
- Rengöring av toaletter och kök
- Dammsugning av korridor och trappuppgångar

2. Pris
Månadskostnad: 24 500 kr (exkl. moms)

3. Avtalsperiod
Avtalet gäller från 2026-11-01 till 2027-10-31.

4. Sägsignation
Avtalet kan sägas upp med 30 dagars uppsägning.

Underskrifter:

Exempelskolan AB              Renhållning AB
_______________________       _______________________
Namn: Anna Ordförande         Namn: Erik Ren
Datum: 2026-10-13             Datum: 2026-10-13"""
    av_data = _pdf(avtal)
    hid = ingest(conn, store, av_data, "avtal_stadning.pdf", "application/pdf",
                   kanal="UPLOAD", inkom=nu.isoformat())
    conn.commit()

# 11. Faktura – bokhandel
    f11 = """FAKTURA
Fakturanummer: BK-2026-1089
Datum: 2026-10-13
Förfallodag: 2026-10-27

Till: Exempelskolan AB
Från: Bokhandel AB, Bokgatan 3, 123 45 Exempelstad

Artiklar:
- Matematik 7A, lärobok, 30 st x 450 kr = 13 500 kr
- Svenska 5B, övningar, 25 st x 180 kr = 4 500 kr
- Engelska 6A, läsbok, 28 st x 220 kr = 6 160 kr

Subtotal: 24 160 kr
Moms 25%: 6 040 kr
TOTALT: 30 200 kr

Betala till: Bokhandel AB
SE12 3456 7890 1234 5678 0001
Referens: BK-2026-1089"""
    hid = ingest(conn, store, _pdf(f11), "faktura_bokhandel.pdf", "application/pdf",
                   kanal="SKANNER", inkom=nu.isoformat())
    conn.commit()

    # 12. Svar från socialtjänsten
    s12 = """SOCIALTJÄNSTEN
Exempelstads kommun

Dnr: SJ-2026-7842

Exempelskolan AB
c/o Rektor
Skolvägen 1

Ärende: Begäran om uppgifter om elev [elevnamn], personnr 20180315-XXXX

Hej,

Tack för era uppgifter. Jag kan bekräfta att familjen är känd för
socialtjänsten. Vi bedömer att det finns en ökad risk för
fungeringshinder i familjen.

Jag rekommenderar att ni:
- Har en tätt uppföljning av elevens frånvaro
- Kontaktar elevhälsan för stöd
- Informerar vårdnadshavaren om skolans stödinsatser

Med vänlig hälsning,

// Socialarbetare
Namn: Maria Social
Kommunfullmäktige"""
    hid = ingest(conn, store, _pdf(s12), "socialtjansten_svar.pdf", "application/pdf",
                   kanal="SKANNER", inkom=nu.isoformat())
    conn.commit()

    # 13. Meddelande – vårdnadshavare om matallergi
    m13 = """Hej,

Min dotter har en allergi mot jordnötter. Det är en allvarlig
allergi. Skolan får inte ha någon mat som innehåller jordnötter.

Jag bifogar ett intyg från läkare.

Om hon får i sig jordnötter kan hon få anafylaktisk chock.

Kan ni bekräfta att ni har fått detta?

Med vänlig hälsning,
Jenny Ek
(Mamma till [elev], åk 2)"""
    hid = ingest(conn, store, _eml("jenny.ek@example.se", "skolledning@skolan.example",
                  "Min dotter har matallergi – jordnötter", m13).encode(),
                  "allergi.eml", "application/eml", kanal="MEJL", inkom=nu.isoformat())
    conn.commit()

    # 14. Tjänsteanteckning – personal
    ta14 = """TJÄNSTEANTECKNING

Datum: 2026-10-14
Ärende: Lärarbrist i åk 4

Bakgrund:
Läraren i åk 4B har ansökt om föräldraledighet från 2026-11-01.
Vi behöver en ersättare under hela perioden.

Föreslagen lösning:
- Rekrytera en vikarie genom personalbyrå
- Alternativt: omplacera en lärare från åk 5

Kostnad:
- Vikarie: ca 45 000 kr/mån
- Omplacering: ca 5 000 kr extra

Jag föreslår vikarie via personalbyrå.

// Rektor
Namn: Lars Rektor"""
    hid = ingest(conn, store, _pdf(ta14), "tjansteanteckning_lararbrist.pdf",
                   "application/pdf", kanal="EGEN", inkom=nu.isoformat())
    conn.commit()

    # 15. Klagomål – skolbuss
    k15 = """Hej,

Jag vill klagomål på skolbussen. Min son åker med bussen från
Hemvägen 12. Bussen har varit sent minst 3 gånger i veckan den
senaste månaden.

Min son är 7 år och går i åk 1. Han är orolig när bussen inte
kommer.

Kan ni titta på tidsplanen för bussen?

Med vänlig hälsning,
Karl Berg
(Mamma till [elev], åk 1)"""
    hid = ingest(conn, store, _eml("karl.berg@example.se", "skolledning@skolan.example",
                  "Klagomål – skolbussen är sent", k15).encode(),
                  "skolbuss.eml", "application/eml", kanal="MEJL", inkom=nu.isoformat())
    conn.commit()

    # 16. Underskriftslista – föräldrar
    ul16 = """UNDERSKRIFTSLISTA

Ärende: Vi vill ha fler rastvakter på stora rasten

Vi, nedanstående föräldrar, vill ha fler rastvakter på stora rasten
eftermiddagen. Det är farligt för barnen att springa runt utan
tillsyn.

1. Sara Nilsson, åk 5C
2. Johan Andersson, åk 3A
3. Maria Johansson, åk 7A
4. Omar Hassan, åk 4B
5. Eva Berg, åk 2C
6. Peter Svensson, åk 6A
7. Lena Ekström, åk 1B
8. Thomas Lund, åk 8B
9. Anna Karlsson, åk 3B
10. Mikael Sjöberg, åk 5A"""
    hid = ingest(conn, store, _pdf(ul16), "underskriftslista_rastvakter.pdf",
                   "application/pdf", kanal="SKANNER", inkom=nu.isoformat())
    conn.commit()

    # 17. Faktura – tryckeri
    f17 = """FAKTURA
Fakturanummer: TR-2026-3341
Datum: 2026-10-14
Förfallodag: 2026-10-28

Till: Exempelskolan AB
Från: Tryckeriet AB, Tryckvägen 8, 123 40 Tryckstad

Artiklar:
- Föräldrainformation, A4, 200 st x 15 kr = 3 000 kr
- Informationsskrivelse, A4, 100 st x 12 kr = 1 200 kr

Subtotal: 4 200 kr
Moms 25%: 1 050 kr
TOTALT: 5 250 kr

Betala till: Tryckeriet AB
SE12 3456 7890 1234 5678 0003
Referens: TR-2026-3341"""
    hid = ingest(conn, store, _pdf(f17), "faktura_tryckeri.pdf",
                   "application/pdf", kanal="SKANNER", inkom=nu.isoformat())
    conn.commit()

    # 18. Anmälan – olycka
    a18 = """ANMÄLAN OM OLYCKA

Datum: 2026-10-13
Tid: 11:30
Plats: Skolans idrottshall

Elev: [elevnamn], åk 6
Skada: Rivning i knäet
Orsak: Fall på halken mark under idrott

Åtgärder:
- Elev hämtad av vårdnadshavare
- Föräldraintyg skickat

Förebyggande åtgärder:
- Marknadshallen dammsugs nu varje dag
- Skyltning: "Försiktigt – halka"

// Idrottslärare
Namn: Tomas Idrott"""
    hid = ingest(conn, store, _pdf(a18), "olycka_kna.pdf", "application/pdf",
                   kanal="EGEN", inkom=nu.isoformat())
    conn.commit()

    # 19. Offert – fönsterrengöring
    of19 = """OFFERT

Offertnummer: FR-2026-889
Datum: 2026-10-13
Giltig till: 2026-11-13

Till: Exempelskolan AB
Från: Fönsterren AB

Beskrivning:
- Rengöring av alla fönster på skolan
- Inifrån och utanifrån
- 2 gånger per termin

Pris:
- 8 500 kr per gång
- 17 000 kr per termin

Totalt för terminen: 17 000 kr (exkl. moms)
Moms 25%: 4 250 kr
TOTALT: 21 250 kr

Med vänlig hälsning,
Fönsterren AB"""
    hid = ingest(conn, store, _pdf(of19), "offert_fonster.pdf",
                   "application/pdf", kanal="SKANNER", inkom=nu.isoformat())
    conn.commit()

    # 20. Skrivelse – Försäkringskassan
    s20 = """FÖRSÄKRINGSKASSAN
Box 1000, 551 11 Jönköping

Dnr: FK-2026-99821

Exempelskolan AB
c/o HR-chef
Skolvägen 1

Ärende: Sjuklön – Maria Andersson

Hej,

Jag bekräftar att Maria Andersson (personnr 19850412-3456) har rätt
till sjuklön från och med 2026-10-13.

Sjuklönen börjar efter 14 dagars anställning. Skolan betalar
sjuklönen under de första 14 dagarna, därefter betalar
Försäkringskassan.

Med vänlig hälsning,

// Handläggare
Namn: Erik Handläggare
Försäkringskassan"""
    hid = ingest(conn, store, _pdf(s20), "forsakringskassan_sjukslon.pdf",
                   "application/pdf", kanal="SKANNER", inkom=nu.isoformat())
    conn.commit()

    # 21. Begäran – registerutdrag
    b21 = """Hej,

Jag begär enligt 10 § dataskyddsförordningen (GDPR) ett
registerutdrag över alla personuppgifter som ni har om mig.

Mina uppgifter:
Namn: Anders Berg
Personnummer: 19750620-1234
Adress: Bergsgatan 10, Exempelstad

Vänligen skicka utdraget till:
anders.berg@example.se

Med vänlig hälsning,
Anders Berg"""
    hid = ingest(conn, store, _eml("anders.berg@example.se", "dpo@skolan.example",
                  "Begäran om registerutdrag", b21).encode(),
                  "registerutdrag.eml", "application/eml", kanal="MEJL",
                  inkom=nu.isoformat())
    conn.commit()

    # 22. Svar – polisen
    sp22 = """POLISMyndigheten
Exempelstads polisstation

Dnr: PM-2026-4482

Exempelskolan AB
c/o Rektor
Skolvägen 1

Ärende: Skoltrygghetspatroll

Tack för ert samarbete med skoltrygghetspatrollen.

Vi har noterat en ökning av stölder i skolans närhet. Vi
rekommenderar:
- Att skolan har en vaktmästare på plats vid skolstart och
  skolslut
- Att skolan överväger att installera kameror vid entréerna

Vi kommer att ha ökad patrullering i området från och med
2026-11-01.

Med vänlig hälsning,

// Polis
Namn: Erik Polis
Exempelstads polisstation"""
    hid = ingest(conn, store, _pdf(sp22), "polisen_skoltrygghet.pdf",
                   "application/pdf", kanal="SKANNER", inkom=nu.isoformat())
    conn.commit()

    # 23. Tjänsteanteckning – inköp
    ta23 = """TJÄNSTEANTECKNING

Datum: 2026-10-14
Ärende: Inköp av datorer

Bakgrund:
Vi behöver 10 nya bärbara datorer till åk 9. De gamla datorerna
är från 2019 och är långsamma.

Försäljare:
- Dell Latitude 3420: 12 500 kr/st
- HP EliteBook 840: 13 000 kr/st

Jag föreslår Dell. Total kostnad: 125 000 kr.

// IT-chef
Namn: Johan IT"""
    hid = ingest(conn, store, _pdf(ta23), "tjansteanteckning_datorer.pdf",
                   "application/pdf", kanal="EGEN", inkom=nu.isoformat())
    conn.commit()

    # 24. Meddelande – vårdnadshavare om hemarbete
    m24 = """Hej,

Min son har fått hemarbete i matematik. Han säger att han inte
kan göra det. Han har inte förstått vad han ska göra.

Kan ni hjälpa honom?

Med vänlig hälsning,
Bengt Larsson
(Mamma till [elev], åk 6)"""
    hid = ingest(conn, store, _eml("bengt.larsson@example.se",
                  "matematik@skolan.example", "Min son kan inte göra hemarbetet", m24).encode(),
                  "hemarbete.eml", "application/eml", kanal="MEJL",
                  inkom=nu.isoformat())
    conn.commit()

    # 25. Faktura – rengöring
    f25 = """FAKTURA
Fakturanummer: RG-2026-5567
Datum: 2026-10-14
Förfallodag: 2026-10-28

Till: Exempelskolan AB
Från: Renhållning AB

Artiklar:
- Städtjänster, oktober 2026: 24 500 kr

Subtotal: 24 500 kr
Moms 25%: 6 125 kr
TOTALT: 30 625 kr

Betala till: Renhållning AB
SE12 3456 7890 1234 5678 0002
Referens: RG-2026-5567"""
    hid = ingest(conn, store, _pdf(f25), "faktura_rengoring.pdf",
                   "application/pdf", kanal="SKANNER", inkom=nu.isoformat())
    conn.commit()

    # 26. Svar – Skolinspektionen
    s26 = """SKOLINSPEKTIONEN
Box 555, 551 55 Inspektionsstad

Dnr: SI-2026-3344

Exempelskolan AB
c/o Rektor
Skolvägen 1

Ärende: Inspektion av skolans säkerhetsrutiner

Vi har genomfört en inspektion av skolans säkerhetsrutiner den
2026-10-10.

Resultat:
- Skolan har goda säkerhetsrutiner
- Alla nödutgångar är markerade
- Brandlarmet fungerar

En sak som bör förbättras:
- Skolan saknar en rutin för att rapportera kränkande
  behandling till elevhälsan.

Vi bedömer att skolan ska utveckla denna rutin inom
3 månader.

Med vänlig hälsning,

// Inspektör
Namn: Erik Inspektor
Skolinspektionen"""
    hid = ingest(conn, store, _pdf(s26), "skolinspektionen_svar.pdf",
                   "application/pdf", kanal="SKANNER", inkom=nu.isoformat())
    conn.commit()

    # 27. Anmälan – saknad elev
    a27 = """ANMÄLAN OM SAKNAD ELEV

Datum: 2026-10-14
Tid: 08:30

Elev: [elevnamn], åk 3
Klass: 3A

Eleven har inte kommit till skolan i dag. Skolan har inte
kontaktat vårdnadshavaren.

Vi har försökt ringa men fick ingen svar.

// Klasslärare
Namn: Anna Klasslärare"""
    hid = ingest(conn, store, _pdf(a27), "saknad_elev.pdf",
                   "application/pdf", kanal="EGEN", inkom=nu.isoformat())
    conn.commit()

    # 28. Offert – IT-drift
    of28 = """OFFERT

Offertnummer: ITD-2026-778
Datum: 2026-10-13
Giltig till: 2026-11-13

Till: Exempelskolan AB
Från: IT-Hjälp AB

Beskrivning:
- IT-drift och support, 10 timmar/mån
- Pris: 750 kr/tim
- Totalt: 7 500 kr/mån (exkl. moms)

Moms 25%: 1 875 kr
TOTALT PER MÅNAD: 9 375 kr

Med vänlig hälsning,
IT-Hjälp AB"""
    hid = ingest(conn, store, _pdf(of28), "offert_it_drift.pdf",
                   "application/pdf", kanal="SKANNER", inkom=nu.isoformat())
    conn.commit()

    # 29. Meddelande – vårdnadshavare om skolpeng
    m29 = """Hej,

Jag har inte fått någon information om skolpengen. Min dotter
får skolpeng, men jag vet inte varför.

Kan ni förklara?

Med vänlig hälsning,
Gustav Nilsson
(Mamma till [elev], åk 5)"""
    hid = ingest(conn, store, _eml("gustav.nilsson@example.se",
                  "ekonomi@skolan.example", "Fråga om skolpeng", m29).encode(),
                  "skolpeng.eml", "application/eml", kanal="MEJL",
                  inkom=nu.isoformat())
    conn.commit()

    # 30. Svar – kommunen
    s30 = """EXEMPELSTADS KOMMUN
Kommunchefens avdelning

Dnr: EK-2026-8877

Exempelskolan AB
c/o Rektor
Skolvägen 1

Ärende: Ansökan om medel för elevvård

Din ansökan om medel för elevvård har beviljats.

Belopp: 50 000 kr
Period: 2026-11-01 till 2027-10-31

Medlen betalas ut den 2026-11-01.

Med vänlig hälsning,

// Kommunchef
Namn: Erik Kommunchef
Exempelstads kommun"""
    hid = ingest(conn, store, _pdf(s30), "kommunen_medel.pdf",
                   "application/pdf", kanal="SKANNER", inkom=nu.isoformat())
    conn.commit()

    # 31. Tjänsteanteckning – personalfråga
    ta31 = """TJÄNSTEANTECKNING

Datum: 2026-10-14
Ärende: Omdisposition av lärare

Bakgrund:
Vi har en lärare i åk 8 som inte har tillräckligt med undervisning
på grund av sjukfrånvaro.

Föreslagen lösning:
- Omplacera läraren till åk 4B (som har brist)
- Kostnad: ingen extra kostnad

// Rektor
Namn: Lars Rektor"""
    hid = ingest(conn, store, _pdf(ta31), "tjansteanteckning_omplacering.pdf",
                   "application/pdf", kanal="EGEN", inkom=nu.isoformat())
    conn.commit()

    # 32. Meddelande – vårdnadshavare om skolavslutning
    m32 = """Hej,

När är skolavslutningen i år? Jag har inte fått någon
information.

Med vänlig hälsning,
Ingrid Svensson
(Mamma till [elev], åk 9)"""
    hid = ingest(conn, store, _eml("ingrid.svensson@example.se",
                  "skolledning@skolan.example", "När är skolavslutningen?",
                  m32).encode(),
                  "skolavslutning.eml", "application/eml", kanal="MEJL",
                  inkom=nu.isoformat())
    conn.commit()

    # 33. Faktura – elevhälsa
    f33 = """FAKTURA
Fakturanummer: EH-2026-4455
Datum: 2026-10-14
Förfallodag: 2026-10-28

Till: Exempelskolan AB
Från: Elevhälsan AB

Artiklar:
- Psykologkonsultation, 5 timmar x 800 kr = 4 000 kr
- Logoped, 3 timmar x 700 kr = 2 100 kr

Subtotal: 6 100 kr
Moms 25%: 1 525 kr
TOTALT: 7 625 kr

Betala till: Elevhälsan AB
SE12 3456 7890 1234 5678 0004
Referens: EH-2026-4455"""
    hid = ingest(conn, store, _pdf(f33), "faktura_elevhalsa.pdf",
                   "application/pdf", kanal="SKANNER", inkom=nu.isoformat())
    conn.commit()

    # 34. Svar – Skolverket (uppföljning)
    s34 = """SKOLVERKET
Box 271 03, 551 81 Jönköping

Dnr: 2026-4482-2

Exempelskolan AB
c/o Rektor
Skolvägen 1

Ärende: Uppföljning – kontroll av elevomsorgsarbete

Tack för ert svar. Vi bekräftar att kontrollen sker den
2026-11-05.

Vänligen ha följande dokument redo:
- Rutiner för anmälan av kränkande behandling
- Dokumentation av genomförda åtgärder
- Elevens möjlighet att delta

Med vänlig hälsning,

// Inspektör
Namn: Erik Sjöberg
Skolverket"""
    hid = ingest(conn, store, _pdf(s34), "skolverket_uppfoljning.pdf",
                   "application/pdf", kanal="SKANNER", inkom=nu.isoformat())
    conn.commit()

    # 35. Tjänsteanteckning – elevhälsa
    ta35 = """TJÄNSTEANTECKNING

Datum: 2026-10-14
Ärende: Ökad frånvaro i åk 7

Bakgrund:
Frånvaron i åk 7 har ökat från 1,0 dag till 1,5 dagar per elev
de senaste två månaderna.

Möjliga orsaker:
- Kränkande behandling (inga anmälningar)
- Sjukdom
- Bristande motivation

Åtgärder:
- Kontakt med elevhälsan
- Samtal med vårdnadshavare
- Bedömning av behovet av stöd

// Rektor
Namn: Lars Rektor"""
    hid = ingest(conn, store, _pdf(ta35), "tjansteanteckning_franvaro_a7.pdf",
                   "application/pdf", kanal="EGEN", inkom=nu.isoformat())
    conn.commit()

    # 36. Meddelande – vårdnadshavare om skolbuss
    m36 = """Hej,

Min dotter åker med skolbussen från Hemvägen 12. Bussen har
varit sent flera dagar i rad.

Kan ni titta på det?

Med vänlig hälsning,
Omar Hassan
(Mamma till [elev], åk 4)"""
    hid = ingest(conn, store, _eml("omar.hassan@example.se",
                  "skolledning@skolan.example", "Skolbussen är sent",
                  m36).encode(),
                  "skolbuss_sent.eml", "application/eml", kanal="MEJL",
                  inkom=nu.isoformat())
    conn.commit()

    # 37. Offert – tryck
    of37 = """OFFERT

Offertnummer: TR-2026-3342
Datum: 2026-10-13
Giltig till: 2026-11-13

Till: Exempelskolan AB
Från: Tryckeriet AB

Beskrivning:
- Tryck av elevtidning, 500 st, A4, färg
- 12 kr/st

Totalt: 6 000 kr (exkl. moms)
Moms 25%: 1 500 kr
TOTALT: 7 500 kr

Med vänlig hälsning,
Tryckeriet AB"""
    hid = ingest(conn, store, _pdf(of37), "offert_elevtidning.pdf",
                   "application/pdf", kanal="SKANNER", inkom=nu.isoformat())
    conn.commit()

    # 38. Svar – Försäkringskassan (uppföljning)
    s38 = """FÖRSÄKRINGSKASSAN
Box 1000, 551 11 Jönköping

Dnr: FK-2026-99821-2

Exempelskolan AB
c/o HR-chef
Skolvägen 1

Ärende: Uppföljning – sjuklön för Maria Andersson

Tack för ert svar. Vi bekräftar att sjuklönen betalas ut
varannan tisdag.

Med vänlig hälsning,

// Handläggare
Namn: Erik Handläggare
Försäkringskassan"""
    hid = ingest(conn, store, _pdf(s38), "forsakringskassan_uppf.pdf",
                   "application/pdf", kanal="SKANNER", inkom=nu.isoformat())
    conn.commit()

    # 39. Tjänsteanteckning – inköp av material
    ta39 = """TJÄNSTEANTECKNING

Datum: 2026-10-14
Ärende: Inköp av läromedel

Bakgrund:
Vi behöver nya läromedel i matematik för åk 7. De gamla är från
2018 och är föråldrade.

Försäljare:
- Matematik 7A, lärobok: 450 kr/st x 30 st = 13 500 kr
- Matematik 7B, övningar: 180 kr/st x 30 st = 5 400 kr

Totalt: 18 900 kr

// Matematiklärare
Namn: Erik Matematik"""
    hid = ingest(conn, store, _pdf(ta39), "tjansteanteckning_laromedel.pdf",
                   "application/pdf", kanal="EGEN", inkom=nu.isoformat())
    conn.commit()

    # 40. Meddelande – vårdnadshavare om skolkontroll
    m40 = """Hej,

Min son har fått ett varning för skolkontroll. Jag vill veta
vad det innebär.

Med vänlig hälsning,
Sven Eriksson
(Mamma till [elev], åk 8)"""
    hid = ingest(conn, store, _eml("sven.eriksson@example.se",
                  "skolledning@skolan.example", "Varning för skolkontroll",
                  m40).encode(),
                  "skolkontroll.eml", "application/eml", kanal="MEJL",
                  inkom=nu.isoformat())
    conn.commit()

# 41. Faktura – datorer
    f41 = """FAKTURA
Fakturanummer: DT-2026-6677
Datum: 2026-10-14
Förfallodag: 2026-10-28

Till: Exempelskolan AB
Från: IT-Shop AB

Artiklar:
- Dell Latitude 3420, 10 st x 12 500 kr = 125 000 kr

Subtotal: 125 000 kr
Moms 25%: 31 250 kr
TOTALT: 156 250 kr

Betala till: IT-Shop AB
SE12 3456 7890 1234 5678 0005
Referens: DT-2026-6677"""
    hid = ingest(conn, store, _pdf(f41), "faktura_datorer.pdf",
                   "application/pdf", kanal="SKANNER", inkom=nu.isoformat())
    conn.commit()

    # 42. Svar – socialtjänsten (uppföljning)
    s42 = """SOCIALTJÄNSTEN
Exempelstads kommun

Dnr: SJ-2026-7842-2

Exempelskolan AB
c/o Rektor
Skolvägen 1

Ärende: Uppföljning – elev [elevnamn]

Tack för ert svar. Vi har noterat att elevens frånvaro har ökat.

Vi föreslår att vi har ett möte med vårdnadshavaren och skolan
för att diskutera elevens situation.

Vänligen föreslå ett datum.

Med vänlig hälsning,

// Socialarbetare
Namn: Maria Social
Kommunfullmäktige"""
    hid = ingest(conn, store, _pdf(s42), "socialtjansten_uppf.pdf",
                   "application/pdf", kanal="SKANNER", inkom=nu.isoformat())
    conn.commit()

    # 43. Tjänsteanteckning – elevtransport
    ta43 = """TJÄNSTEANTECKNING

Datum: 2026-10-14
Ärende: Skolbuss – sena ankomster

Bakgrund:
Flertalet vårdnadshavare har klagat på att skolbussen är sent.

Åtgärder:
- Kontakta bussföretaget
- Be om en utredning av orsaken
- Överväg att byta bussföretag

// Rektor
Namn: Lars Rektor"""
    hid = ingest(conn, store, _pdf(ta43), "tjansteanteckning_skolbuss.pdf",
                   "application/pdf", kanal="EGEN", inkom=nu.isoformat())
    conn.commit()

    # 44. Meddelande – vårdnadshavare om elevhälsa
    m44 = """Hej,

Min dotter har fått veta att hon har astma. Jag vill att skolan
vet om detta.

Jag bifogar ett intyg från läkare.

Med vänlig hälsning,
Anna Karlsson
(Mamma till [elev], åk 5)"""
    hid = ingest(conn, store, _eml("anna.karlsson@example.se",
                  "skolhalsa@skolan.example", "Min dotter har astma",
                  m44).encode(),
                  "astma.eml", "application/eml", kanal="MEJL",
                  inkom=nu.isoformat())
    conn.commit()

    # 45. Offert – buss
    of45 = """OFFERT

Offertnummer: BS-2026-1122
Datum: 2026-10-13
Giltig till: 2026-11-13

Till: Exempelskolan AB
Från: Bussföretaget AB

Beskrivning:
- Skolbuss, 20 platser
- Pris: 350 kr/körning
- 20 körningar/månad

Totalt: 7 000 kr/mån (exkl. moms)
Moms 25%: 1 750 kr
TOTALT PER MÅNAD: 8 750 kr

Med vänlig hälsning,
Bussföretaget AB"""
    hid = ingest(conn, store, _pdf(of45), "offert_buss.pdf",
                   "application/pdf", kanal="SKANNER", inkom=nu.isoformat())
    conn.commit()

    # 46. Svar – polisen (uppföljning)
    s46 = """POLISMYNDIGHETEN
Exempelstads polisstation

Dnr: PM-2026-4482-2

Exempelskolan AB
c/o Rektor
Skolvägen 1

Ärende: Uppföljning – skoltrygghet

Tack för ert svar. Vi har ökat patrulleringen i området.

Vi kommer att ha en polispatrull vid skolstart och skolslut
under veckan.

Med vänlig hälsning,

// Polis
Namn: Erik Polis
Exempelstads polisstation"""
    hid = ingest(conn, store, _pdf(s46), "polisen_uppf.pdf",
                   "application/pdf", kanal="SKANNER", inkom=nu.isoformat())
    conn.commit()

    # 47. Tjänsteanteckning – personal
    ta47 = """TJÄNSTEANTECKNING

Datum: 2026-10-14
Ärende: Lärarmöte

Bakgrund:
Vi behöver ha ett lärarmöte för att diskutera skolans
eleverna som har hög frånvaro.

Föreslagen tid: Måndag 2026-10-19, kl. 14:00
Plats: Skolans konferensrum

Deltagare: Alla lärare i åk 4-9

// Rektor
Namn: Lars Rektor"""
    hid = ingest(conn, store, _pdf(ta47), "tjansteanteckning_lararmote.pdf",
                   "application/pdf", kanal="EGEN", inkom=nu.isoformat())
    conn.commit()

    # 48. Meddelande – vårdnadshavare om skolavslutning
    m48 = """Hej,

Jag vill tacka alla lärare för att de har tagit så bra hand om
min son under årets gång. Han har lärt sig så mycket.

Tack för allt!

Med vänlig hälsning,
Karin Svensson
(Mamma till [elev], åk 9)"""
    hid = ingest(conn, store, _eml("karin.svensson@example.se",
                  "skolledning@skolan.example", "Tack för året",
                  m48).encode(),
                  "tack_eml.eml", "application/eml", kanal="MEJL",
                  inkom=nu.isoformat())
    conn.commit()

    # 49. Offert – elevhälsa
    of49 = """OFFERT

Offertnummer: EH-2026-3344
Datum: 2026-10-13
Giltig till: 2026-11-13

Till: Exempelskolan AB
Från: Elevhälsan AB

Beskrivning:
- Psykologkonsultation, 10 timmar
- 800 kr/tim

Totalt: 8 000 kr (exkl. moms)
Moms 25%: 2 000 kr
TOTALT: 10 000 kr

Med vänlig hälsning,
Elevhälsan AB"""
    hid = ingest(conn, store, _pdf(of49), "offert_elevhalsa.pdf",
                   "application/pdf", kanal="SKANNER", inkom=nu.isoformat())
    conn.commit()

    # 50. Svar – Skolverket (slutgiltigt)
    s50 = """SKOLVERKET
Box 271 03, 551 81 Jönköping

Dnr: 2026-4482-3

Exempelskolan AB
c/o Rektor
Skolvägen 1

Ärende: Slutmöte – kontroll av elevomsorgsarbete

Vi har genomfört kontrollen den 2026-11-05.

Slutsats:
Skolan har goda rutiner för elevomsorg. Skolan bedöms
uppfylla kraven i 10 kap. skollagen (2010:800).

En sak som bör förbättras:
- Skolan saknar en rutin för att rapportera kränkande
  behandling till elevhälsan.

Vi bedömer att skolan ska utveckla denna rutin inom
3 månader.

Med vänlig hälsning,

// Inspektör
Namn: Erik Sjöberg
Skolverket"""
    hid = ingest(conn, store, _pdf(s50), "skolverket_slut.pdf",
                   "application/pdf", kanal="SKANNER", inkom=nu.isoformat())
    conn.commit()

    conn.commit()
    conn.close()
    print(f"50 handlingar lagda till i {katalog}")


if __name__ == "__main__":
    katalog = sys.argv[1] if len(sys.argv) > 1 else "."
    seed(katalog)
