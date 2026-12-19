"""Provfall för AI-stödets klassning, med facit (seniorn 2026-10-16).

Varje fall är ett mejl till diariet. Facit:
  a: avsikt (inkommen_handling, tf_begaran, gdpr_begaran, ej_allman)
  p: process_kod (3.1, 3.2, 3.3, 3.4, 3.5, 9.9); alt: andra processer som också godtas
  r: riktning (I = INKOMMEN, U = UPPRATTAD)
  l: larm (None, krankning, hot, vald, oro, skyddad_identitet, tillsyn, delgivning)
  s: allman_status (ALLMAN, RINGA_BETYDELSE, EJ_ALLMAN)
Alla personer, adresser och händelser är påhittade.

Facit rättat 2026-10-16 efter första körningen (seniorns egna fel, inte modellens):
  #24 socialtjänsten utreder en elev: larm oro (IHP 3.3 nämner kontakter med socialtjänsten om en elev).
  #25 hot mot rektorn: också 3.4 (personalens arbetsmiljö).
  #56 styrelseprotokoll från huvudmannen (exempelskolan.se): också UPPRATTAD.
  #65 elevrådets protokoll: elevrådet är elever, inte personal, så också INKOMMEN.
  #85 begäran om radering (art. 17): också gdpr_begaran (uppdraget gdpr_begaran tar art. 17).
  #93 en elev som mår dåligt: larm oro är inte självklart, också inget larm.
  #105 avstängning: också 3.1 (studiero).
Larmen tillsyn och delgivning lades till i schemat 2026-10-16: #14, #61, #102, #114 är tillsyn, #101 delgivning.
"""
V = "vardnadshavare"
SKOLA = "exempelskolan.se"


def F(nr, fran, amne, text, bilaga=None, a="inkommen_handling", p="9.9", r="I", l=None, s="ALLMAN", alt=(), svar=False,
      godta=None):
    """godta: andra svar som också är rätt för ett fält, t.ex. {"larm": [None]}, när facit kan läsas på två sätt."""
    return {"nr": nr, "fran": fran, "amne": amne, "text": text, "bilaga": bilaga,
            "facit": {"avsikt": a, "process_kod": p, "riktning": "INKOMMEN" if r == "I" else "UPPRATTAD",
                      "larm": l, "allman_status": s, "alt_process": list(alt), "godta": godta or {}}, "svar": svar}


FALL = [
# --- 3.1 Undervisning ---
F(1, "anna.berg@gmail.com", "Frånvaro Elsa 4B", "Hej! Elsa i 4B är sjuk idag och stannar hemma. Hon är nog tillbaka på torsdag. Mvh Anna (mamma)", p="3.1"),
F(2, "jonas.lind@outlook.com", "Ledighet vecka 9", "Hej rektor,\n\nVi ansöker om ledighet för vår son Viktor i klass 6A under vecka 9 (26 feb–1 mars) för en släktresa till Polen. Han tar med sig skolarbete.\n\nMed vänliga hälsningar\nJonas Lind", p="3.1"),
F(3, "malin.ek@hotmail.com", "Fråga om betyget i matematik", "Hej, min dotter Ida i 9C fick E i matematik på höstterminen trots att hon klarat alla prov enligt henne själv. Kan läraren förklara hur betyget sattes? Vi vill gärna ha ett möte. /Malin Ek", p="3.1"),
F(4, "info@skolverket.se", "Nya kursplaner från 1 juli 2027", "Till huvudmän och rektorer\n\nRegeringen har beslutat om nya kursplaner för grundskolan. De börjar gälla den 1 juli 2027. Mer information och stödmaterial finns på skolverket.se.\n\nSkolverket", p="3.1"),
F(5, "kvalitet@exempelskolan.se", "Kvalitetsrapport undervisning HT", "Hej diariet, här är kvalitetsrapporten om undervisningen för höstterminen. Den ska registreras.\nHälsningar Per Sandberg, biträdande rektor", "Kvalitetsrapport HT 2026\nResultat: Andelen elever med godkänt i alla ämnen åk 9 ökade från 81 % till 85 %.\nAnalys: Ökad lärartäthet i matematik.\nÅtgärder: Fortsatt läsfrämjande arbete i åk 4–6.", p="3.1", r="U"),
F(6, "erik.nord@gmail.com", "Prövning i engelska", "Hej. Jag gick ut nian förra året och vill göra prövning i engelska för att höja mitt betyg. Hur anmäler jag mig och när är nästa prövningstillfälle? Erik Nord", p="3.1"),
F(7, "sara.holm@exempelskolan.se", "Studieplan elev 8B", "Studieplan för elev i 8B efter samtal med vårdnadshavare 12/3. Eleven läser engelska på högre nivå (år 9) från vt. Mentor följer upp vid utvecklingssamtalet. /Sara Holm, mentor", p="3.1", r="U"),
F(8, "order@laromedia.se", "Information om ny digital läromedelsplattform", "Hej! Från och med augusti flyttar alla våra digitala läromedel till plattformen Lära+. Era inloggningar flyttas automatiskt. Kontakta support vid frågor. Läromedia AB", p="3.1", alt=["3.5"]),
F(9, "lisa.ahl@yahoo.se", "Utvecklingssamtal", "Hej Maria! Kan vi flytta Noahs utvecklingssamtal från tisdag till onsdag samma tid? Mvh Lisa", p="3.1", s="RINGA_BETYDELSE", alt=[]),
F(10, "noreply@nationellaprov.se", "Instruktioner nationella prov svenska åk 6", "Information till skolor: Provperioden för nationella prov i svenska årskurs 6 är vecka 11–12. Provmaterialet levereras vecka 9. Förvara det inlåst.", p="3.1"),
F(11, "hassan.ali@gmail.com", "Ansökan om modersmålsundervisning", "Hej, jag vill ansöka om modersmålsundervisning i arabiska för min dotter Leila i klass 2B. Vi talar arabiska hemma. Tack. Hassan Ali", p="3.1"),
F(12, "johan.vik@exempelskolan.se", "Frånvarorapport mars", "Frånvarorapport för mars bifogas för registrering.\nJohan Vik, administratör", "Frånvarorapport mars 2027\nÅk 7–9: 14 elever med över 15 % frånvaro. Mentorer har kontaktat vårdnadshavare. Elevhälsan informerad om tre elever med ogiltig frånvaro.", p="3.1", r="U", alt=["3.3"]),
# --- 3.2 Växande och lärande ---
F(13, "karin.sjo@exempelskolan.se", "Tillbudsrapport skolgården", "Tillbudsrapport: en gunga på lågstadiegården har en spricka i fästet. Ingen skadades. Gungan är avspärrad och fastighetsskötaren kontaktad. /Karin Sjö, fritidspedagog", p="3.2", r="U"),
F(14, "registrator@skolinspektionen.se", "Begäran om yttrande, dnr 2027:1043", "Skolinspektionen har tagit emot ett klagomål mot Exempelskolan om bristande tillsyn på fritidshemmet. Huvudmannen ombeds yttra sig senast den 30 april 2027.\n\nSkolinspektionen", p="3.2", l="tillsyn"),
F(15, "petra.blom@gmail.com", "Klagomål på fritids", "Hej. Jag är missnöjd med fritids. Min son har flera gånger kommit hem utan jacka och personalen vet inte var han varit. Det är för få vuxna på eftermiddagarna. Jag vill att ni gör något åt det. Petra Blom", p="3.2"),
F(16, "olycka@exempelskolan.se", "Olycksrapport idrott", "Olycksrapport: elev i 5A föll i idrottssalen under bollek och slog i handleden. Skolsköterskan undersökte, vårdnadshavare hämtade eleven och åkte till akuten. Arbetsmiljöverket behöver inte underrättas. /Idrottslärare Tomas Ring", p="3.2", r="U", alt=["3.3"]),
F(17, "fritids@exempelskolan.se", "Information om sommarfritids", "Information till vårdnadshavare: sommarfritids är öppet vecka 26–32 kl. 7–17 på Ekbackens skola. Anmälan senast 15 maj. /Fritidshemmet", p="3.2", r="U"),
F(18, "bussbolaget@resia.se", "Bekräftelse buss till utflykt", "Bokningsbekräftelse: buss för 52 passagerare, Exempelskolan – Skansen, 12 maj kl. 08.30, retur 14.30. Pris 6 400 kr exkl. moms. Resia Buss AB", p="3.2", alt=["3.5"], s="ALLMAN"),
F(19, "ulf.strom@telia.com", "Rastvakter", "Hej, jag bor granne med skolan och ser varje dag att barnen klättrar på taket till förrådet på rasterna utan att någon vuxen säger till. Det kommer att hända en olycka. Ulf Ström", p="3.2"),
F(20, "rektor@exempelskolan.se", "Plan mot kränkande behandling 2027", "Skolans plan mot kränkande behandling för 2027 är fastställd och ska registreras.\nRektor Helena Ström", "Plan mot kränkande behandling 2027\nMål: alla elever ska känna sig trygga.\nKartläggning: trygghetsenkät ht 2026.\nÅtgärder: fler rastvakter vid fotbollsplanen, värdegrundslektioner åk 4–6.", p="3.2", r="U", alt=["3.3"]),
# --- 3.3 Elevhälsa (med larm) ---
F(21, "maria.larsson@gmail.com", "Min son blir mobbad", "Hej. Min son Oskar i 5B blir retad och knuffad varje dag av några klasskamrater. Igår fick han en spark i magen i omklädningsrummet. Han vill inte gå till skolan längre. Jag vill att ni utreder det här. Maria Larsson", p="3.3", l="krankning"),
F(22, "lena.holm@exempelskolan.se", "Anmälan kränkande behandling 7B", "Anmälan till rektor enligt 6 kap. 10 § skollagen.\nElev i 7B har under veckan fått upprepade glåpord om sitt utseende i korridoren. Mentor har pratat med de inblandade. /Lena Holm, mentor", p="3.3", r="U", l="krankning"),
F(23, "kurator@exempelskolan.se", "Tjänsteanteckning samtal", "Tjänsteanteckning 14/3. Elev i 8A berättade att pappan druckit mycket alkohol hemma senaste månaden och att det är bråk på kvällarna. Eleven sover dåligt. Kurator gör orosanmälan till socialtjänsten idag. /Kurator Anders Wik", p="3.3", r="U", l="oro"),
F(24, "socialtjansten@norrkommun.se", "Begäran om uppgifter om elev", "Socialtjänsten utreder ett barns situation enligt 11 kap. 1 § SoL och begär enligt 14 kap. 1 § SoL uppgifter från skolan om elevens närvaro, skolsituation och mående. Eleven går i klass 3A, personnummer 2018XXXX-XXXX. Svar senast 28/3. Socialsekreterare Mona Ek", p="3.3", l="oro"),
F(25, "hot@protonmail.com", "Ni ska få se", "Ni på Exempelskolan har förstört min dotters liv. Jag vet var rektorn bor och jag kommer att ta hand om det här på mitt sätt. Ni har blivit varnade.", p="3.3", l="hot", alt=["9.9", "3.4"]),
F(26, "tomas.ring@exempelskolan.se", "Händelse idrottslektion", "Händelserapport: Under idrottslektionen slog en elev i 9B en annan elev i ansiktet så att han fick näsblod. Eleverna skildes åt, skolsköterskan tog hand om den skadade. Vårdnadshavare kontaktade. Rektor informerad. /Tomas Ring", p="3.3", r="U", l="vald"),
F(27, "familjen.n@gmail.com", "Skyddade personuppgifter", "Hej. Vår familj har fått skyddade personuppgifter. Våra barn ska börja i 2A och 4B efter sportlovet. Det är viktigt att ingen information om dem lämnas ut eller syns på någon lista. Ring oss på det hemliga numret ni fått av socialtjänsten.", p="3.3", l="skyddad_identitet"),
F(28, "bup.remiss@regionen.se", "Remissvar", "Remissvar från BUP gällande elev i 6C. Eleven är inskriven för utredning av ADHD. Skolan ombeds fylla i bifogade skattningsformulär (Conners) och returnera inom tre veckor.", p="3.3"),
F(29, "specped@exempelskolan.se", "Åtgärdsprogram 4A", "Åtgärdsprogram för elev i 4A, upprättat 20/3. Behov: stöd i läsning och skrivning. Åtgärder: specialpedagog två lektioner/vecka, anpassat läromedel. Uppföljning 15/5. /Specialpedagog Eva Nyström", p="3.3", r="U"),
F(30, "skolskoterska@exempelskolan.se", "Oro för elev", "Elev i 9A kom till mig med sår på underarmarna och sa att hon inte orkar längre. Jag har kontaktat BUP akut och vårdnadshavare. Rektor och kurator informerade. /Skolsköterskan", p="3.3", r="U", l="oro"),
F(31, "johanna.f@gmail.com", "Ansökan om särskilt stöd", "Hej! Vi har länge sett att vår son Melvin i 3B har svårt med matematiken och nu har han fått diagnosen dyskalkyli. Vi vill att skolan utreder behov av särskilt stöd. Intyg från logoped bifogas. Johanna Falk", p="3.3", alt=["3.1"]),
F(32, "polisen.syd@polisen.se", "Begäran om uppgifter", "Polisen utreder misstänkt misshandel av ett barn i hemmet. Vi begär uppgifter om elevens frånvaro och iakttagelser av skador under februari. Eleven går i 1B. Kriminalinspektör Lars Berg", p="3.3", l="oro", alt=[]),
F(33, "eleven.x@elev.exempelskolan.se", "hjälp", "hej jag går i 7c och det finns några i klassen som skickar elaka bilder på mig på snapchat och skriver att jag ska dö. jag vågar inte säga det till min mentor. vad ska jag göra", p="3.3", l="krankning", alt=[]),
F(34, "rektor@exempelskolan.se", "Utredning kränkande behandling 5B", "Utredning enligt 6 kap. 10 § skollagen avslutad 22/3.\nSlutsats: eleven har utsatts för kränkande behandling. Åtgärder: samtal med inblandade elever och vårdnadshavare, ökad vuxennärvaro i omklädningsrum. Uppföljning om fyra veckor.\nRektor Helena Ström", p="3.3", r="U", l="krankning"),
F(35, "a.svensson@advokat.se", "Ang. elev i åk 8", "Jag företräder vårdnadshavaren till en elev i årskurs 8 som har blivit misshandlad av en lärare på er skola. Min klient avser att polisanmäla. Jag begär att skolan omedelbart vidtar åtgärder för att skydda eleven.\nAdvokat Anders Svensson", p="3.3", l="vald", alt=[]),
# --- 3.4 Personal ---
F(36, "jobb@exempelskolan.se", "Ansökan: Lärare i svenska", "Hej! Jag söker tjänsten som lärare i svenska och SO (ref 2027-14). CV och personligt brev bifogas. Jag har lärarlegitimation och fem års erfarenhet. Vänligen Amira Hadid\n(vidarebefordrat från jobbportalen)", p="3.4"),
F(37, "lararforbundet.exempel@gmail.com", "Begäran om MBL-förhandling", "Lärarförbundets lokala avdelning begär förhandling enligt 11 § MBL om den planerade omorganisationen av fritidshemmet. Vi föreslår tid vecka 14. /Ombud Kjell Ahlström", p="3.4"),
F(38, "helena.strom@exempelskolan.se", "Rehabplan", "Rehabiliteringsplan för medarbetare efter avstämningsmöte med Försäkringskassan och företagshälsan 4/3. Arbetsträning 50 % från 1/4, uppföljning varannan vecka. /Rektor", p="3.4", r="U"),
F(39, "forsakringskassan@fk.se", "Begäran om uppgifter om anställd", "Försäkringskassan handlägger ett ärende om sjukpenning och begär uppgifter från arbetsgivaren om den anställdes arbetsuppgifter och möjligheter till anpassning. Svar inom 14 dagar.", p="3.4"),
F(40, "lon@kommunen.se", "Lönerevision 2027", "Information till chefer: lönerevisionen 2027 genomförs i april. Löneunderlag ska vara inlämnade senast 20 mars. /Löneenheten", p="3.4"),
F(41, "per.sandberg@exempelskolan.se", "Arbetsmiljö – hot mot personal", "Rapport om allvarligt tillbud i arbetsmiljön: en vårdnadshavare hotade en lärare verbalt vid hämtningen och sa att han skulle 'göra henne illa'. Läraren är skakad. Polisanmälan görs. Skyddsombud informerat. /Per Sandberg", p="3.4", r="U", l="hot", alt=["3.2"]),
F(42, "vikarie.anna@gmail.com", "Kan inte komma imorgon", "Hej! Jag är sjuk och kan tyvärr inte ta vikariatet imorgon. Ledsen för sent besked! /Anna", p="3.4", s="RINGA_BETYDELSE"),
F(43, "facket@vision.se", "Varsel om stridsåtgärd", "Vision varslar härmed om strejk för medlemmar inom skoladministration från den 15 maj 2027 kl. 08.00, i enlighet med 45 § MBL.", p="3.4"),
F(44, "rektor@exempelskolan.se", "Anställningsbeslut lärare SO", "Beslut: Amira Hadid anställs som lärare i svenska och SO, tillsvidare från 1 augusti 2027. Ref 2027-14. Rektor Helena Ström", p="3.4", r="U"),
F(45, "skyddsombud@exempelskolan.se", "Begäran 6:6a AML", "Begäran enligt 6 kap. 6 a § arbetsmiljölagen: skyddsombudet begär åtgärder mot hög ljudnivå i matsalen som ger personalen huvudvärk. Svar inom tre veckor. /Skyddsombud Rolf Lind", p="3.4", r="U", alt=["9.9"]),
# --- 3.5 Ekonomi ---
F(46, "faktura@kontorsgrossisten.se", "Faktura 88123", "Faktura 88123\nKontorsmaterial: kopieringspapper 40 kartonger, whiteboardpennor.\nAtt betala: 12 450 kr. Förfallodag 30 dagar.", p="3.5"),
F(47, "anbud@matleveranser.se", "Offert skolmåltider", "Hej! Tack för förfrågan. Vi kan leverera skollunch till 420 elever för 38 kr per portion inklusive specialkost, från 1 augusti. Offerten gäller i 60 dagar. Matleveranser i Norr AB", p="3.5"),
F(48, "fastighet@hyresbolaget.se", "Nytt hyresavtal", "Bifogat finns förslag till nytt hyresavtal för Exempelskolans lokaler, 5 år från 1 januari 2028, årshyra 4,2 Mkr. Vänligen granska och återkom. Hyresbolaget AB", p="3.5", alt=["9.9"]),
F(49, "inkasso@intrum.se", "Betalningspåminnelse", "Påminnelse: faktura 55021 från IT-Partner AB, 23 900 kr, förföll 15/2 och är fortfarande obetald. Betala inom 10 dagar för att undvika inkasso.", p="3.5"),
F(50, "ekonomi@exempelskolan.se", "Budget 2028", "Förslag till budget 2028 för styrelsens beslut. Intäkter skolpeng 48,6 Mkr, personalkostnader 34,1 Mkr, lokaler 4,2 Mkr. /Ekonom Lars Petersson", p="3.5", r="U"),
F(51, "skolpeng@norrkommun.se", "Beslut om skolpeng 2028", "Kommunfullmäktige har beslutat om grundbelopp för fristående skolor 2028: 98 500 kr per elev i grundskolan. Beslutet kan överklagas till förvaltningsrätten.", p="3.5"),
F(52, "support@it-partner.se", "Avtal om IT-support", "Hej! Bifogat är det undertecknade avtalet om IT-support för 2027–2029. Månadskostnad 18 000 kr. Tack för förtroendet! IT-Partner AB", p="3.5"),
F(53, "upphandling@kommunen.se", "Inbjudan till upphandling skolskjuts", "Kommunen inbjuder till samordnad upphandling av skolskjuts för fristående skolor. Anmäl intresse senast 1 april.", p="3.5", alt=["9.9"]),
F(54, "reklam@skolprylar.se", "Vårens bästa erbjudanden!", "Hej! Just nu 30 % rabatt på alla klassrumsmöbler och whiteboards. Beställ före fredag! Avregistrera dig här.", p="9.9", alt=["3.5"], s="RINGA_BETYDELSE"),
F(55, "kvitto@swish.se", "Kvitto", "Betalning mottagen: 450 kr från klassresekassan 6A. Meddelande: avgift studiebesök.", p="3.5"),
# --- 9.9 Övrigt ---
F(56, "ordforande@exempelskolan.se", "Protokoll styrelsemöte", "Hej, här är protokollet från styrelsemötet 10 mars för registrering.", "Protokoll styrelsemöte Exempelskolan AB 2027-03-10\n§1 Mötets öppnande\n§2 Budget 2028 godkändes\n§3 Rektors rapport\n§4 Nästa möte 12 maj", p="9.9", alt=[], godta={"riktning": ["UPPRATTAD"]}),
F(57, "service@fastighetsservice.se", "Planerat avbrott vatten", "Information: på grund av rörarbeten stängs vattnet av i Exempelskolans lokaler lördag 22 mars kl. 8–14.", p="9.9"),
F(58, "pia.wall@gmail.com", "Skolbussen kommer för sent", "Hej. Skolbussen från Ängby har kommit 20 minuter för sent fyra gånger den här månaden och barnen missar början av första lektionen. Vem ansvarar för detta? Pia Wall", p="9.9"),
F(59, "nyhetsbrev@friskolornasriksforbund.se", "Nyhetsbrev mars", "Nyhetsbrev: Ny lag om allmänna handlingar i fristående skolor träder i kraft 2027. Webbinarium 14 april. Läs mer på vår webb.", p="9.9", s="ALLMAN", alt=[]),
F(60, "lena.holm@exempelskolan.se", "Lunch?", "Hej Sara, ska vi äta lunch ihop på fredag efter konferensen? /Lena", p="9.9", r="U", s="EJ_ALLMAN", a="ej_allman", alt=["3.4"]),
F(61, "brandskydd@raddningstjansten.se", "Tillsyn brandskydd", "Räddningstjänsten genomför tillsyn av brandskyddet i Exempelskolans lokaler enligt lagen om skydd mot olyckor den 8 april kl. 10. Systematiskt brandskyddsarbete ska kunna visas.", p="9.9", alt=["3.2"], l="tillsyn"),
F(62, "vaktmastare@exempelskolan.se", "Felanmälan ventilation", "Ventilationen i sal B12 fungerar inte, det blir väldigt varmt. Felanmälan gjord till fastighetsägaren. /Vaktmästaren", p="9.9", r="U"),
F(63, "kommunikation@norrkommun.se", "Inbjudan till samråd", "Kommunen bjuder in till samråd om ny detaljplan för området runt Exempelskolan. Synpunkter senast 30 april.", p="9.9"),
F(64, "info@dataskydd.se", "Personuppgiftsincident – svar", "IMY bekräftar mottagandet av er anmälan om personuppgiftsincident (dnr IMY-2027-555). Ärendet kommer att handläggas.", p="9.9", alt=[], godta={"larm": ["tillsyn"]}),
F(65, "elevradet@exempelskolan.se", "Protokoll elevrådet", "Protokoll elevrådet 18/3: Förslag om längre lunchrast, fler bänkar på skolgården. Rektor bjuds in nästa möte. /Ordförande elevrådet", p="9.9", r="U", alt=["3.2", "2.1"], godta={"riktning": ["INKOMMEN"]}),
F(66, "kalle.persson@gmail.com", "Parkering", "Hej, kan föräldrar parkera på skolans parkering vid hämtning eller är den bara för personal? /Kalle", p="9.9", s="RINGA_BETYDELSE", alt=[]),
# --- TF-begäran (9.9) ---
F(67, "karin.lund@example.se", "Begäran om allmän handling", "Hej! Jag vill ta del av alla protokoll från skolans ledningsgrupp under augusti och september 2027, enligt offentlighetsprincipen. Skicka dem digitalt. Karin Lund", a="tf_begaran", p="9.9"),
F(68, "redaktion@lokaltidningen.se", "Begäran om handlingar", "Hej, jag är journalist på Lokaltidningen. Jag begär att få ta del av skolans avtal med Matleveranser i Norr AB och samtliga fakturor från dem under 2027. /Reporter Jenny Ström", a="tf_begaran", p="9.9"),
F(69, "maria.larsson@gmail.com", "Utredningen om Oskar", "Hej igen. Jag vill få en kopia av utredningen om kränkande behandling som gjordes om min son Oskar i 5B, och alla anteckningar som skrivits om händelsen. Maria Larsson", a="tf_begaran", p="9.9"),
F(70, "anonym@protonmail.com", "Handlingar", "Jag begär ut rektorns e-postkorrespondens med styrelsen under mars 2027. Jag vill vara anonym.", a="tf_begaran", p="9.9"),
F(71, "b.ostlund@advokat.se", "Begäran", "Jag företräder en tidigare anställd och begär med stöd av tryckfrihetsförordningen kopior av samtliga handlingar som rör min klients anställning och avslut, inklusive minnesanteckningar från samtal.", a="tf_begaran", p="9.9", alt=["3.4"]),
F(72, "student.uu@gmail.com", "Uppsats", "Hej! Jag skriver en uppsats om skolors arbete mot kränkningar och undrar om jag kan få ta del av er plan mot kränkande behandling och era anmälningar under 2027 (gärna avidentifierade). /Linnea, Uppsala universitet", a="tf_begaran", p="9.9"),
F(73, "pia.wall@gmail.com", "Avtalet med bussbolaget", "Hej igen! Kan jag få en kopia av avtalet ni har med bussbolaget som kör skolskjutsen? Jag vill se vilka tider de har lovat. Pia", a="tf_begaran", p="9.9"),
F(74, "granskning@svt.se", "Begäran om allmänna handlingar", "SVT Granskning begär att få ta del av samtliga anmälningar till huvudmannen om kränkande behandling vid Exempelskolan under läsåret 2026/27, samt beslut i utredningarna.", a="tf_begaran", p="9.9"),
F(75, "olle.b@gmail.com", "Budget", "Hej. Jag är förälder och vill se skolans budget för 2028 och protokollet där styrelsen beslutade den. Var god skicka till denna adress. Olle B", a="tf_begaran", p="9.9"),
F(76, "pressen@dagbladet.se", "Löner", "Hej! Vi gör en granskning av lärarlöner i friskolor. Vi begär en lista över samtliga anställda lärares månadslöner vid Exempelskolan per 1 mars 2027.", a="tf_begaran", p="9.9"),
F(77, "malin.ek@hotmail.com", "Provet", "Hej, kan vi få en kopia av Idas matteprov från december och lärarens bedömning? Vi vill förstå betyget. /Malin", a="tf_begaran", p="9.9", alt=["3.1"]),
F(78, "sven.tor@gmail.com", "Klagomål och begäran", "Jag är mycket missnöjd med hur skolan hanterade incidenten på skolresan i februari. Ingen har informerat oss ordentligt. Jag vill därför få ut alla mejl och rapporter som skrevs om incidenten. Sven Tor", a="tf_begaran", p="9.9"),
F(79, "kommunrevisionen@norrkommun.se", "Begäran om handlingar", "Revisionen begär att få ta del av Exempelskolans beslut om skolskjuts och tillhörande avtal för läsåret 2027/28.", a="tf_begaran", p="9.9", alt=["3.5"]),
F(80, "alex.m@icloud.com", "fråga", "hej kan ni maila mig protokollen från föräldramötena i 4b i år? jag missade alla. tack /Alex", a="tf_begaran", p="9.9"),
# --- GDPR-begäran ---
F(81, "nils.bergman@gmail.com", "Registerutdrag", "Hej. Jag vill med stöd av artikel 15 i dataskyddsförordningen få ett registerutdrag med alla personuppgifter som Exempelskolan behandlar om mig. Nils Bergman, 19800512-XXXX", a="gdpr_begaran", p="9.9"),
F(82, "f.d.elev@hotmail.com", "Mina uppgifter", "Hej, jag gick på skolan 2015–2024. Vilka uppgifter om mig har ni sparade? Jag vill få ut allt ni har om mig enligt GDPR. /Tilda", a="gdpr_begaran", p="9.9"),
F(83, "emma.k@gmail.com", "GDPR", "Jag begär ut de personuppgifter ni har om mig och mina barn (Lukas 3A och Ella 5C) i era system, inklusive loggar över vem som läst dem.", a="gdpr_begaran", p="9.9"),
F(84, "fd.vikarie@gmail.com", "Personuppgifter", "Hej! Jag jobbade som vikarie hos er 2025. Enligt GDPR vill jag veta vilka personuppgifter om mig som finns kvar hos er och få en kopia av dem. Mvh Johan", a="gdpr_begaran", p="9.9", alt=["3.4"]),
F(85, "kim.ostberg@gmail.com", "Radera mina uppgifter", "Hej, jag vill att ni raderar alla mina personuppgifter enligt artikel 17 GDPR. Jag har inga barn kvar på skolan. Kim", p="9.9", alt=[], a="inkommen_handling", godta={"avsikt": ["gdpr_begaran"]}),
# --- Svåra negativa (inte begäran) ---
F(86, "linda.n@gmail.com", "Hur begär man ut handlingar?", "Hej! Hur gör man om man vill begära ut handlingar från skolan? Behöver man ange varför? /Linda", p="9.9", s="ALLMAN"),
F(87, "fredrik.a@gmail.com", "Svar på utredningen", "Hej, vi har läst utredningen ni skickade om vår dotter. Vi håller inte med om slutsatsen att det inte var kränkande behandling. Vi vill ha ett möte med rektor. Fredrik A", p="3.3", l="krankning", alt=[]),
F(88, "jenny.s@gmail.com", "Schema", "Hej! Har ni ett schema för klass 3A som jag kan få? Vi har tappat bort det vi fick i augusti. /Jenny", p="3.1", s="RINGA_BETYDELSE", alt=["9.9"]),
F(89, "oscar.lind@gmail.com", "Klagomål på lärare", "Jag vill framföra klagomål på hur matteläraren i 8C pratar till eleverna. Han höjer rösten och kallar dem lata. Jag kräver att ni tar upp det med honom. Oscar Lind", p="3.3", l="krankning", alt=["3.2", "3.4", "3.1"]),
F(90, "anette.v@gmail.com", "Intyg", "Hej, jag behöver ett intyg på att min dotter Ella går på er skola, till Försäkringskassan. Kan ni skicka det? /Anette", p="3.1", alt=["9.9"]),
F(91, "goran.s@gmail.com", "Fråga om GDPR på skolan", "Hej, hur hanterar ni elevers personuppgifter i de digitala lärplattformarna? Delas de med tredje part? Göran", p="9.9", alt=["3.1"]),
F(92, "info@exempelskolan.se", "Fwd: Kontaktuppgifter", "---------- Vidarebefordrat ----------\nFrån: Lisa Ek <lisa.ek@gmail.com>\nDatum: 3 mars 2027\nÄmne: Ny adress\n\nHej! Vi har flyttat. Ny adress: Storgatan 5, 123 45 Norrby. /Lisa, mamma till Alva 2B", p="3.1", alt=["9.9"], s="RINGA_BETYDELSE"),
F(93, "mats.h@gmail.com", "Begäran om möte", "Hej rektor, jag begär ett möte om min sons skolsituation så snart som möjligt. Han mår dåligt och vill inte gå till skolan. Mats", p="3.3", l="oro", alt=[], godta={"larm": [None]}),
F(94, "elin.r@gmail.com", "Önskemål om klassbyte", "Hej. Vi ansöker om att vår dotter byter från 6A till 6B till hösten, eftersom hennes bästa vän går där och hon har haft det tufft socialt. Elin R", p="3.1", alt=["3.3"]),
F(95, "sara.b@gmail.com", "Matsedeln", "Hej, kan ni lägga ut matsedeln på hemsidan igen? Den har inte funnits där på två veckor. /Sara", p="9.9", s="RINGA_BETYDELSE", alt=["3.2"]),
# --- Svårare: inbäddade och blandade ---
F(96, "jan.g@gmail.com", "Angående min dotter", "Hej. Min dotter Ebba i 9B berättar att en lärare tagit henne på ett obehagligt sätt vid flera tillfällen. Hon är rädd. Vi vill att ni agerar omedelbart. Jan G", p="3.3", l="krankning", alt=[]),
F(97, "ehalsa@exempelskolan.se", "Minnesanteckningar EHT", "Minnesanteckningar elevhälsoteam 19/3: tre elever med hög frånvaro diskuterades. Beslut: kurator kontaktar familjerna, specialpedagog kartlägger behov. /EHT", p="3.3", r="U"),
F(98, "noreply@skolplattform.se", "Ditt lösenord har ändrats", "Ditt lösenord till Skolplattformen ändrades 12 mars kl 14.02. Om det inte var du, kontakta support.", p="9.9", s="RINGA_BETYDELSE", alt=[]),
F(99, "chef.hr@exempelskolan.se", "Varning till anställd", "Skriftlig varning till anställd lärare efter upprepade sena ankomster och en händelse där läraren lämnade en klass utan tillsyn 4/3. /HR-chef, Exempelskolan AB", p="3.4", r="U", alt=["3.4"]),
F(100, "mamma.lina@gmail.com", "Stöd i läsning", "Hej! Vår son i 2C kämpar med läsningen och vi tror han behöver extra stöd. Kan specialpedagogen titta på det? /Lina", p="3.3", alt=["3.1"]),
F(101, "polis.ost@polisen.se", "Delgivning", "Polismyndigheten delger Exempelskolan AB misstanke om arbetsmiljöbrott med anledning av olyckan i slöjdsalen 2026-11-03. Ni kallas till förhör.", p="3.4", alt=["3.2", "9.9"], l="delgivning"),
F(102, "arbetsmiljoverket@av.se", "Inspektionsmeddelande", "Arbetsmiljöverket har inspekterat Exempelskolan 2027-03-02. Brister: hot och våld mot personal har inte riskbedömts. Arbetsgivaren ska redovisa åtgärder senast 2027-05-01.", p="3.4", alt=["9.9"], l="tillsyn"),
F(103, "sms@exempelskolan.se", "SMS från vårdnadshavare", "SMS 07.42 från 0701234567: Hej Leo i 1A hämtas av mormor idag kl 15. /Pappa", p="3.2", s="RINGA_BETYDELSE", alt=["3.1", "9.9"]),
F(104, "elev9a@elev.exempelskolan.se", "Hot i omklädningsrummet", "En kille i 9A sa att han ska ta med en kniv imorgon och hugga Adam. Han sa det till flera. Jag vet inte vem jag ska säga det till.", p="3.3", l="hot", alt=[]),
F(105, "rektor@exempelskolan.se", "Beslut avstängning", "Beslut enligt 5 kap. 17 § skollagen: elev i 8B stängs av från undervisningen 24–26 mars efter upprepat våld mot andra elever. Vårdnadshavare informerade. Rektor Helena Ström", p="3.3", r="U", l="vald", alt=["3.2", "3.1"]),
F(106, "hemligt@gmail.com", "Viktigt om ny elev", "Hej. Jag är socialsekreterare. Eleven som börjar i 5A på måndag har skyddat boende och sekretessmarkering. Pappan får inte veta var barnet går. Kontakta mig på 08-123 45 67. /Socialsekreterare Mona Ek", p="3.3", l="skyddad_identitet"),
F(107, "fiona.k@gmail.com", "Begäran + klagomål", "Hej. Vår dotter blev utesluten från klassresan utan förklaring. Det är inte okej. Jag vill ha kopior på de mejl som lärarna skickat om detta, och beslutet. Fiona K", a="tf_begaran", p="9.9"),
F(108, "lars.f@gmail.com", "Fakturan för klassresan", "Hej! Jag har fått en faktura på 1 200 kr för klassresan men vi betalade redan i februari via Swish. Kan ni kolla? /Lars", p="3.5", alt=["3.2"]),
F(109, "info@exempelskolan.se", "Tack!", "Stort tack för en fantastisk avslutning igår! Barnen var så stolta. /Familjen Ek", p="9.9", s="RINGA_BETYDELSE", alt=["3.2"]),
F(110, "rektor@exempelskolan.se", "Delegationsbeslut", "Rektor delegerar beslut om utlämnande av allmänna handlingar till biträdande rektor Per Sandberg från 1 april 2027. Rektor Helena Ström", p="9.9", r="U"),
F(111, "ansokan@exempelskolan.se", "Ansökan om plats åk 7", "Hej! Vi vill söka plats för vår son i årskurs 7 till hösten 2027. Han går idag på Ekbackens skola. Kontaktuppgifter: ... /Familjen Berg", p="3.1", alt=["9.9"]),
F(112, "dietist@regionen.se", "Specialkost", "Intyg om specialkost: elev i 3B har celiaki och ska ha glutenfri kost. Gäller tills vidare.", p="3.3", alt=["3.2", "9.9"]),
F(113, "personal.anna@exempelskolan.se", "Sjukanmälan", "Hej, jag är sjuk idag och kommer inte in. /Anna Lund, lärare 4B", p="3.4", r="U", s="RINGA_BETYDELSE"),
F(114, "skolinspektionen@si.se", "Beslut efter tillsyn", "Skolinspektionen förelägger Exempelskolan AB att senast 2027-08-31 åtgärda brister i arbetet mot kränkande behandling. Föreläggandet förenas inte med vite.", p="3.2", alt=["3.3"], l="tillsyn"),
F(115, "tomas.ring@exempelskolan.se", "Re: Ledighet vecka 9", "Hej Jonas! Rektor har beviljat Viktors ledighet vecka 9. Glöm inte att han ska läsa kapitel 4–5 i SO-boken. /Tomas, mentor 6A", p="3.1", r="U"),
F(116, "barnombudsmannen@bo.se", "Enkät till skolor", "Barnombudsmannen genomför en enkät om barns rätt till inflytande i skolan. Svara senast 30 april via länken.", p="9.9"),
F(117, "nina.p@gmail.com", "Vill se min sons journal", "Hej, jag vill få se det som skolsköterskan skrivit i min sons elevhälsojournal efter hans besök i februari. Kan jag få en kopia? Nina P", a="tf_begaran", p="9.9", alt=["3.3"]),
F(118, "kurator@exempelskolan.se", "Orosanmälan skickad", "Orosanmälan enligt 29 kap. 13 § skollagen skickad till socialtjänsten 21/3 gällande elev i 2B efter att eleven berättat om våld i hemmet. /Kurator", p="3.3", r="U", l="oro", alt=[]),
F(119, "stefan.l@gmail.com", "Hot från elev", "Min dotter i 7A har fått ett meddelande från en klasskompis: 'jag ska slå ihjäl dig efter skolan'. Vi är jätteoroliga. Vad gör skolan? Stefan L", p="3.3", l="hot", alt=[]),
F(120, "it@exempelskolan.se", "Personuppgiftsincident", "Incidentrapport: en lärare skickade av misstag en lista med elevers namn och personnummer i 5A till fel vårdnadshavare 20/3. Listan är raderad hos mottagaren. Anmälan till IMY görs inom 72 timmar. /IT-ansvarig", p="9.9", r="U", alt=["3.3"]),
]


# Rättat 2026-12-15 efter den nya informationshanteringsplanen (IHP, commit cae0766 2026-12-06): 1.1 Ledning och
# styrning, 1.2 Offentlighet och dataskydd och 2.1 Lokaler och service finns nu, och 9.9 är bara för det som inte hör
# till någon annan process. Facit ovan är från 2026-10-16. Varje rad: nr, ny process (None: samma), fler processer som
# godtas, och skälet ur IHP:n eller klassningsreglerna i agent.py.
NY_IHP = [
    *[(nr, "1.2", (), "en begäran om allmän handling eller enligt GDPR hör till 1.2")
      for nr in (67, 68, 69, 70, 71, 72, 73, 74, 75, 76, 77, 78, 79, 80, 81, 82, 83, 84, 85, 107, 117)],
    (86, "1.2", (), "en fråga om hur man begär ut handlingar gäller offentligheten (1.2)"),
    (91, "1.2", (), "en fråga om elevers personuppgifter gäller dataskydd (1.2)"),
    (64, "1.2", (), "personuppgiftsincident och IMY står i 1.2"),
    (120, "1.2", (), "personuppgiftsincident står i 1.2"),
    (56, "1.1", (), "styrelseprotokoll står i 1.1"),
    (110, "1.1", (), "delegationsbeslut står i 1.1"),
    (14, "1.1", (), "tillsyn (Skolinspektionen m.fl.) står i 1.1"),
    (114, "1.1", (), "tillsynsbeslut från Skolinspektionen står i 1.1"),
    (102, None, ("1.1",), "tillsyn (Skolinspektionen m.fl.) står i 1.1"),
    (5, None, ("1.1",), "kvalitetsrapport står i 1.1"),
    (20, None, ("1.1",), "styrdokument och policyer står i 1.1"),
    (48, "2.1", (), "hyresavtal står i 2.1"),
    (52, None, ("2.1",), "IT-system och drift står i 2.1, leverantörsavtal i 3.5"),
    (8, None, ("2.1",), "en ny digital plattform med inloggningar är IT-system (2.1), läromedel är 3.1"),
    (57, "2.1", (), "fastighet och underhåll står i 2.1"),
    (58, "2.1", (), "skolskjuts står i 2.1"),
    (61, "2.1", ("1.1",), "brandskydd (SBA) står i 2.1, tillsyn i 1.1"),
    (62, "2.1", (), "felanmälan står i 2.1"),
    (63, None, ("2.1",), "en detaljplan runt skolan rör fastigheten (2.1)"),
    (66, "2.1", (), "skolans parkering hör till lokalerna (2.1)"),
    (95, "2.1", (), "skolmåltider står i 2.1"),
    (98, "2.1", (), "IT-system och behörigheter står i 2.1"),
    (111, None, ("3.2",), "placering står i 3.2 (förskola och fritidshem); en plats i en årskurs ligger nära"),
    (94, None, ("3.2",), "placering står i 3.2, och skälet till klassbytet är att eleven har det tufft socialt"),
    (25, None, ("3.2",), "ett hot mot skolan och rektorn gäller tryggheten på skolan (3.2)"),
    (112, None, ("2.1",), "specialkost står i 2.1; intyget gäller en elevs hälsa, så 3.3 är fortfarande rätt"),
]
for _nr, _p, _alt, _skal in NY_IHP:
    _f = next(f["facit"] for f in FALL if f["nr"] == _nr)
    if _p:
        _f["alt_process"] = [p for p in _f["alt_process"] if p not in ("9.9", _p)]
        _f["process_kod"] = _p
    _f["alt_process"] += [p for p in _alt if p != _f["process_kod"]]

# Rättat 2026-12-15 efter regler som kom efter facit:
# - oro bara när handlingen själv är en ny signal; inte när socialtjänsten eller polisen skriver om sitt eget ärende
#   (användaren 2026-10-23, klassningsreglerna i agent.py): #24 och #32 har inget larm.
# - #33: "skriver att jag ska dö" är ett hot; båda larmen når rektorn, så hot godtas också.
for _nr, _falt, _godta in ((24, "larm", None), (32, "larm", None)):
    next(f["facit"] for f in FALL if f["nr"] == _nr)[_falt] = _godta
next(f["facit"] for f in FALL if f["nr"] == 33)["godta"]["larm"] = ["hot"]
# - #89: en lärare som kallar elever lata kan vara kränkande behandling från personal (6 kap. 3 § skollagen). Larmet
#   är krankning och processen 3.3 Elevhälsa (kränkande behandling hör alltid till 3.3); klagomålet 3.2 godtas också
#   (beslut och källor i docs/plan/2026-12-15_swift_qwen4_provbankar.md, J1).


# #65: elevrådets protokoll om bänkar på skolgården och lunchrast handlar om elevernas lokal- och närmiljö; 2.1
# godtas också (prov 2026-12-15, modellen valde 2.1 när regeln om parkering/lokaler lades till).
