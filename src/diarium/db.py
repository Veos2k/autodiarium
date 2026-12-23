"""SQLite schema, triggers och hashkedja för audit_logg.

ponytail: sqlite via stdlib sqlite3. Flytta till PostgreSQL när >1
simultan skribent eller >100k dokument.
"""
import contextlib
import contextvars
import fcntl
import os
import sqlite3
import json
import hashlib
import time


SCHEMA = """
CREATE TABLE IF NOT EXISTS installning (
    nyckel TEXT PRIMARY KEY,
    varde TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS arende (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    arende_nr TEXT UNIQUE NOT NULL,
    rubrik TEXT NOT NULL,
    typ TEXT NOT NULL DEFAULT 'ARENDE',
    process_kod TEXT,
    status TEXT NOT NULL DEFAULT 'OPPEN',
    oppnad_at TEXT NOT NULL,
    avslutad_at TEXT,
    tilldelad_id INTEGER REFERENCES anvandare(id),
    tidsmal_at TEXT,
    sekretess_lagrum TEXT,
    bevaras_till TEXT,
    avslut_anteckning TEXT,
    gallringsstopp_at TEXT,
    gallringsstopp_av INTEGER,
    gallringsstopp_typ TEXT,
    gallringsstopp_skal TEXT,
    ersatt_av INTEGER REFERENCES arende(id)  -- felregistrerat: handlingarna flyttade dit (service.arende_ersatt)
);

CREATE TABLE IF NOT EXISTS handling (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    arende_id INTEGER REFERENCES arende(id),
    lopnr TEXT,
    riktning TEXT,
    allman_status TEXT NOT NULL DEFAULT 'ALLMAN',
    inkom_at TEXT,
    upprattad_at TEXT,
    kanal TEXT,
    avsandare TEXT,
    mottagare TEXT,
    beskrivning TEXT,
    sekretess_lagrum TEXT,
    sekretess_falt TEXT,
    process_kod TEXT,
    kalla_ref TEXT,
    granskad_av TEXT,
    granskad_at TEXT,
    bevaras_till TEXT,
    gallrad_at TEXT,
    fts TEXT,
    embedding TEXT,
    datum_osaker INTEGER DEFAULT 0,
    ai_vantar INTEGER NOT NULL DEFAULT 0,
    gallringsstopp_at TEXT,
    gallringsstopp_av INTEGER,
    gallringsstopp_typ TEXT,
    gallringsstopp_skal TEXT
);

CREATE TABLE IF NOT EXISTS fil (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    handling_id INTEGER REFERENCES handling(id),
    sha256 TEXT NOT NULL,
    mime TEXT,
    storlek INTEGER,
    ursprungsnamn TEXT,
    roll TEXT NOT NULL DEFAULT 'ORIGINAL',
    harledd_fran INTEGER REFERENCES fil(id),
    extraherad_text TEXT,
    ocr_konfidens REAL,
    skapad_at TEXT NOT NULL,
    UNIQUE(handling_id, sha256)
);

CREATE TABLE IF NOT EXISTS process (
    kod TEXT PRIMARY KEY,
    namn TEXT NOT NULL,
    hantering TEXT NOT NULL,
    sekretess_standard TEXT,
    bevarandetid_ar INTEGER,
    forfattningskrav TEXT,
    gallringsbeslut_ref TEXT
);

CREATE TABLE IF NOT EXISTS begaran (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    arende_id INTEGER REFERENCES arende(id),
    mottagen_at TEXT NOT NULL,
    kanal TEXT,
    begaran_text TEXT,
    kalla_handling_id INTEGER,
    sokande TEXT,
    sokande_kontakt TEXT,
    onskad_form TEXT,
    tidsmal_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'NY',
    expedierad_at TEXT,
    avgift_kr REAL,
    identitet_verifierad INTEGER DEFAULT 0,
    lamnad_at TEXT,
    kontroll_notering TEXT,
    sokord TEXT,
    kommentar TEXT,
    ai_forslag_at TEXT,
    ai_sokord TEXT,
    ai_fel TEXT,
    ai_sokplatser TEXT,
    -- P1-EXT-07: myndighetsbegäran med extern referens och åberopat lagstöd
    myndighet INTEGER NOT NULL DEFAULT 0,
    extern_ref TEXT,
    lagstod TEXT,
    -- P2-EXT-06 (spår 8): bokföringsnotering för avgift (spärrar aldrig utlämnande)
    avgift_betald_at TEXT,
    avgift_betald_av INTEGER REFERENCES anvandare(id)
);

-- Utlämning med länk: personen hämtar handlingarna på en egen sida, högst max_antal gånger.
CREATE TABLE IF NOT EXISTS utlamning_lank (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    begaran_id INTEGER NOT NULL REFERENCES begaran(id),
    beslut_id INTEGER NOT NULL REFERENCES beslut(id),
    token TEXT NOT NULL UNIQUE,           -- sha256 av länkens kod, aldrig koden själv (pass 03, punkt 95)
    max_antal INTEGER NOT NULL DEFAULT 3,
    antal INTEGER NOT NULL DEFAULT 0,
    skapad_at TEXT NOT NULL,
    skapad_av TEXT,
    giltig_till TEXT NOT NULL,
    senast_hamtad_at TEXT,
    aterkallad_at TEXT
);

CREATE TABLE IF NOT EXISTS beslut (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    arende_id INTEGER REFERENCES arende(id),
    typ TEXT NOT NULL,
    omfattning TEXT,
    lagrum TEXT,
    motivering TEXT,
    beslutsfattare TEXT NOT NULL,
    webauthn_assertion TEXT,
    beslutat_at TEXT NOT NULL,
    dokument_fil_id INTEGER REFERENCES fil(id)
);

CREATE TABLE IF NOT EXISTS maskning (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fil_id INTEGER REFERENCES fil(id),
    sida INTEGER,
    x0 REAL, y0 REAL, x1 REAL, y1 REAL,
    lagrum TEXT,
    kalla TEXT NOT NULL DEFAULT 'AI',
    status TEXT NOT NULL DEFAULT 'FORSLAG',
    beslut_id INTEGER REFERENCES beslut(id),
    publik INTEGER NOT NULL DEFAULT 0
);

-- Filer som diarium-watch har läst i inlämningsmapparna: samma fil registreras aldrig två gånger (2026-10-19).
CREATE TABLE IF NOT EXISTS mapp_fil (
    sokvag TEXT NOT NULL,
    storlek INTEGER,
    mtime REAL,
    sha256 TEXT NOT NULL,
    handling_id INTEGER,
    hamtad_at TEXT NOT NULL,
    PRIMARY KEY (sokvag)
);
CREATE INDEX IF NOT EXISTS idx_mapp_fil_sha ON mapp_fil(sha256);

CREATE TABLE IF NOT EXISTS anvandare (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    namn TEXT NOT NULL,
    epost TEXT,
    roll TEXT NOT NULL CHECK(roll IN ('SYSADMIN','ADMIN','BESLUTSFATTARE','REVISOR','EHT','HUVUDMAN')),
    aktiv INTEGER NOT NULL DEFAULT 1,
    delegation_ref TEXT,
    token_hash TEXT,
    far_besluta INTEGER NOT NULL DEFAULT 0,
    guide TEXT,
    tema TEXT,
    rorelse TEXT,
    datumformat TEXT,
    tur_klar_at TEXT,
    dag1_dold INTEGER NOT NULL DEFAULT 0,
    idag_visa_alla INTEGER NOT NULL DEFAULT 0,
    epost_ny INTEGER NOT NULL DEFAULT 0,
    epost_paminn INTEGER NOT NULL DEFAULT 0,
    epost_paminn_at TEXT,
    epost_vecka INTEGER NOT NULL DEFAULT 0,
    epost_vecka_at TEXT,
    epost_valt INTEGER NOT NULL DEFAULT 0,
    epost_sorter TEXT,
    notiser_lasta_at TEXT,
    -- inloggning med e-post + lösenord (användarens regelverk 2026-10-12). Lösenordet sparas bara som hash.
    losen_hash TEXT,
    aterhall_epost TEXT,
    epost_verifierad_at TEXT,
    aterhall_verifierad_at TEXT,
    aktiverad_at TEXT,
    forsta_inlogg_utan_kod_till TEXT,
    forsta_inlogg_hash TEXT,
    -- P2-EXT-01: semesterläge och ställföreträdare
    franvarande_till TEXT,
    ersattare_id INTEGER REFERENCES anvandare(id),
    -- Uppdraget i styrelsen, till exempel Ordförande (docs/plan/2026-12-14_styrelsens_rum.md S1). Visas vid underskrifter.
    uppdrag TEXT
);

-- Extra roller för en användare som har flera roller (beslut av användaren 2026-12-16).
-- Primärrollen står kvar i anvandare.roll; användarens alla roller är unionen av båda.
CREATE TABLE IF NOT EXISTS anvandare_roll (
    anvandare_id INTEGER NOT NULL REFERENCES anvandare(id) ON DELETE CASCADE,
    roll TEXT NOT NULL CHECK(roll IN ('SYSADMIN','ADMIN','BESLUTSFATTARE','REVISOR','EHT','HUVUDMAN')),
    PRIMARY KEY (anvandare_id, roll)
);

-- Inloggade sessioner (bara hash av sessions-id; se auth.py)
CREATE TABLE IF NOT EXISTS session (
    id_hash TEXT PRIMARY KEY,
    anvandare_id INTEGER NOT NULL REFERENCES anvandare(id),
    skapad_at TEXT NOT NULL,
    senast_at TEXT NOT NULL,
    visa_som INTEGER REFERENCES anvandare(id),
    aktiv_roll TEXT,
    utgar_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_session_anvandare ON session(anvandare_id);

-- Betrodda webbläsare för 2FA (bara hash av kakan betrodd_webb; beslut av användaren 2026-12-17).
CREATE TABLE IF NOT EXISTS betrodd_webblasare (
    id_hash TEXT PRIMARY KEY,
    anvandare_id INTEGER NOT NULL REFERENCES anvandare(id),
    skapad_at TEXT NOT NULL,
    senast_anvand_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_betrodd_webblasare_anv ON betrodd_webblasare(anvandare_id);

-- Engångslänkar och engångskoder för inloggning och återställning (användaren 2026-10-12).
-- Värdet (länk eller kod) sparas bara som hash, aldrig rakt.
CREATE TABLE IF NOT EXISTS aktivering (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    anvandare_id INTEGER NOT NULL REFERENCES anvandare(id),
    typ TEXT NOT NULL CHECK(typ IN ('LANK','KOD')),
    epost TEXT NOT NULL,
    hash TEXT NOT NULL,
    gjord_for TEXT NOT NULL CHECK(gjord_for IN ('LOSEN','INLOGGNING','ATERHALL')),
    skapad_at TEXT NOT NULL,
    foresl_at TEXT NOT NULL,
    forbrukad_at TEXT,
    forsoek INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_aktivering_anvandare ON aktivering(anvandare_id, typ);
CREATE INDEX IF NOT EXISTS idx_aktivering_hash ON aktivering(hash);
-- Tvåfaktor: varje inloggning med lösenord väntar på en kod eller länk ur mejlet (IMY, användaren 2026-10-15).
-- webblasare_hash binder steget till webbläsaren där lösenordet skrevs. Bara hashar sparas.
CREATE TABLE IF NOT EXISTS inlogg_steg2 (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    anvandare_id INTEGER NOT NULL REFERENCES anvandare(id),
    webblasare_hash TEXT NOT NULL,
    kod_hash TEXT NOT NULL,
    lank_hash TEXT NOT NULL,
    skapad_at TEXT NOT NULL,
    forbrukad_at TEXT,
    forsoek INTEGER NOT NULL DEFAULT 0,
    kom_ihag INTEGER NOT NULL DEFAULT 0,
    lita_pa INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_inlogg_steg2_webb ON inlogg_steg2(webblasare_hash);


CREATE TABLE IF NOT EXISTS audit_logg (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    aktor_typ TEXT NOT NULL,
    aktor_id TEXT,
    kanal TEXT,
    atgard TEXT NOT NULL,
    tabell TEXT,
    rad_id TEXT,
    fore TEXT,
    efter TEXT,
    orsak TEXT,
    modell TEXT,
    manual_version TEXT,
    prev_hash TEXT,
    hash TEXT NOT NULL
);

-- FTS5 tabell för fulltextsökning (manuellt underhållen)
CREATE VIRTUAL TABLE IF NOT EXISTS fts_handling USING fts5(
    beskrivning,
    extraherad_text
);
-- Orden i sökindexet, för sökning i sammansatta ord (S5d, docs/plan/2026-11-13_sex_beslut.md). Ingen egen data.
CREATE VIRTUAL TABLE IF NOT EXISTS fts_handling_ord USING fts5vocab(fts_handling, 'row');

-- Notis tabell (inre larm)
CREATE TABLE IF NOT EXISTS notis (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    roll TEXT NOT NULL,
    handling_id INTEGER,
    skal TEXT,
    lank TEXT,
    lest INTEGER DEFAULT 0
);

-- Delegationsbeslut: vem som får besluta om maskning och avslag (UTKAST, GALLER, UPPHORD, BORTTAGET).
-- typ ATERKALLELSE är ett beslut om att ta bort rätten för vissa personer (UTKAST, REGISTRERAD, BORTTAGET)
CREATE TABLE IF NOT EXISTS delegation (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    typ TEXT NOT NULL DEFAULT 'DELEGATION',
    status TEXT NOT NULL DEFAULT 'UTKAST',
    personer TEXT NOT NULL,
    galler_fran TEXT,
    skapad_av TEXT,
    skapad_at TEXT NOT NULL,
    utkast_sha TEXT,
    handling_id INTEGER REFERENCES handling(id),
    registrerad_av TEXT,
    registrerad_at TEXT,
    borttagen_at TEXT,
    ersatt_i_arende TEXT  -- ärendenumret för beslutet som gjorde ett utkast inaktuellt (utkastet togs bort av diariet)
);

-- Korshänvisning mellan ärenden (overklagande.py). typ OVERKLAGANDE_AV: från_id är överklagandets ärende och till_id
-- ärendet med beslutet. typ RELATERAT: gäller åt båda hållen.
CREATE TABLE IF NOT EXISTS arende_lank (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    from_id INTEGER NOT NULL REFERENCES arende(id),
    till_id INTEGER NOT NULL REFERENCES arende(id),
    typ TEXT NOT NULL,
    skapad_at TEXT NOT NULL,
    skapad_av TEXT,
    UNIQUE(from_id, till_id, typ)
);
CREATE INDEX IF NOT EXISTS idx_arende_lank_till ON arende_lank(till_id);

-- Deltagare i ett ärende: eleven, vårdnadshavaren, personalen, motparten, enheten eller klassen.
-- Regler för elevärendemodulen (de gäller även när andra delar av systemet skriver till tabellen):
--   - Elevens namn får bara finnas i den här deltagartabellen, aldrig i en annan strukturerad kolumn. Fritexten som
--     människan skriver i ärendets formulär (arende_uppgift.data, arende.anmalan_data) är ärendets dokumentation,
--     som anteckningarna, och kan nämna namn; den syns bara för elevhälsan och rektorn.
--   - Beskrivningen av ärendet och handlingen är offentlig (den syns i diariet) och får inte innehålla namn.
--   - skyddad_identitet används inte (alltid 0): en elev med skyddad identitet har redan nytt namn och
--     personnummer och märks inte ut (beslut av användaren 2026-10-21).
--   - person_id kopplar deltagaren till skolregistret (person), om hen finns där. AI-stödet får lägga till deltagare
--     (beslut av användaren 2026-10-21: AI:n gör så mycket som går, en människa granskar).
-- Datum och tider är ISO-stämplar som i de andra tabellerna: tillagd_at är en tidsstämpel (ÅÅÅÅ-MM-DDTHH:MM:SS).
CREATE TABLE IF NOT EXISTS arende_deltagare (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    arende_id INTEGER REFERENCES arende(id),
    roll TEXT NOT NULL CHECK(roll IN ('ELEV','VARDNADSHAVARE','PERSONAL','MOTPART','ENHET','KLASS')),
    namn TEXT,
    enhet TEXT,
    skyddad_identitet INTEGER NOT NULL DEFAULT 0,
    tillagd_av INTEGER,
    tillagd_at TEXT,
    person_id INTEGER REFERENCES person(id),
    -- enhet är elevens klass när hen lades till, och klass_enhet skolregistrets enhet då (utlösarna i _nya_kolumner).
    -- Ärendet behåller dem när eleven byter klass (beslut av användaren 2026-12-23, LA1).
    klass_enhet TEXT,
    -- del_roll: elevens del i händelsen (användaren 2026-11-02): UTSATT (den det gäller; tomt betyder samma sak),
    -- UTOVARE (utsatte någon), ANNAN (såg det eller var med) eller MED (med i händelsen, delen är inte känd än).
    -- Bara den utsatta eleven får ett eget ärende.
    del_roll TEXT CHECK(del_roll IN ('UTSATT','UTOVARE','ANNAN','MED'))
);
CREATE INDEX IF NOT EXISTS idx_arende_deltagare_arende ON arende_deltagare(arende_id);
-- ui_minne: vilka hopfällbara rutor användaren har öppna (användaren 2026-11-02: "systemet ska komma ihåg om man har
-- det utfällt eller ihopfällt nästa gång man loggar in"). nyckel: rutans namn, till exempel eht-vantar.
CREATE TABLE IF NOT EXISTS ui_minne (
    anvandare_id INTEGER NOT NULL REFERENCES anvandare(id),
    nyckel TEXT NOT NULL,
    oppen INTEGER NOT NULL,
    PRIMARY KEY (anvandare_id, nyckel)
);

-- Skolregistret (användaren 2026-10-21, skolregister.py): elever, lärare och mentorer hämtade från Google Workspace,
-- och vårdnadshavare (finns inte i Google: importeras från InfoMentor eller läggs till för hand, användaren 2026-10-22).
-- kalla: GOOGLE (hämtad), INFOMENTOR (importerad), DEMO (demoskolan) eller MANUELL. extern_id: id i källan. klass bara
-- för elever, titel bara för personal. fornamn och efternamn kan ha flera ord (Googles givenName och familyName); de
-- används när ett namn i en anmälan ska kopplas till en person. aktiv = 0 när personen inte längre finns i källan:
-- raden behålls för ärendenas historik.
CREATE TABLE IF NOT EXISTS person (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    typ TEXT NOT NULL CHECK(typ IN ('ELEV','PERSONAL','VARDNADSHAVARE')),
    kalla TEXT NOT NULL DEFAULT 'GOOGLE',
    extern_id TEXT,
    epost TEXT,
    namn TEXT NOT NULL,
    fornamn TEXT,
    efternamn TEXT,
    telefon TEXT,
    klass TEXT,
    titel TEXT,
    enhet TEXT,
    aktiv INTEGER NOT NULL DEFAULT 1,
    synkad_at TEXT,
    -- Skyddade personuppgifter (sekretessmarkering eller skyddad folkbokföring), bara ja eller nej: varken sorten,
    -- skälet eller adressen sparas (användaren 2026-10-23). Fingerade personuppgifter märks aldrig ut (2026-10-21).
    skydd INTEGER NOT NULL DEFAULT 0,
    -- Elevens kön för statistiken: FLICKA, POJKE eller ANNAT; tomt: uppgift saknas (användaren 2026-10-24).
    kon TEXT,
    -- Dagen personen blev inaktiv (utlösarna i _nya_kolumner). Tiden till gallring räknas från den.
    slutade_at TEXT,
    UNIQUE(kalla, extern_id)
);
CREATE INDEX IF NOT EXISTS idx_person_namn ON person(namn);
CREATE INDEX IF NOT EXISTS idx_person_epost ON person(epost);
-- Elevens vårdnadshavare. kalla: INFOMENTOR (importen byggs om varje gång) eller MANUELL (läggs till på Elevkortet).
CREATE TABLE IF NOT EXISTS person_vardnadshavare (
    elev_id INTEGER NOT NULL REFERENCES person(id),
    vh_id INTEGER NOT NULL REFERENCES person(id),
    kalla TEXT NOT NULL DEFAULT 'MANUELL',
    PRIMARY KEY (elev_id, vh_id)
);
-- Elevens mentor(er). En elev kan ha flera mentorer och en mentor många elever.
CREATE TABLE IF NOT EXISTS person_mentor (
    elev_id INTEGER NOT NULL REFERENCES person(id),
    mentor_id INTEGER NOT NULL REFERENCES person(id),
    kalla TEXT NOT NULL DEFAULT 'GOOGLE',
    PRIMARY KEY (elev_id, mentor_id)
);

-- En uppgift i ärendet: vad som ska göras, vem som ansvarar för den och när den ska vara klar.
-- Datum och tider är ISO-stämplar som i de andra tabellerna: tidsmal_at är ett datum (ÅÅÅÅ-MM-DD),
-- klar_at och skapad_at är tidsstämplar (ÅÅÅÅ-MM-DDTHH:MM:SS). mall: vilket formulär uppgiften har (eht_mallar.py),
-- data: det som fylldes i (JSON), sparat när uppgiften blev gjord.
CREATE TABLE IF NOT EXISTS arende_uppgift (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    arende_id INTEGER REFERENCES arende(id),
    text TEXT NOT NULL,
    ansvarig INTEGER REFERENCES anvandare(id),
    tidsmal_at TEXT,
    klar_av INTEGER,
    klar_at TEXT,
    skapad_av INTEGER,
    skapad_at TEXT,
    mall TEXT,
    data TEXT,
    -- Personaluppgifter bakom Porten (PU1–PU6, beslut av användaren 2026-12-07).
    ansvarig_epost TEXT,
    ansvarig_person_id INTEGER REFERENCES person(id),
    ansvarig_namn TEXT,
    instruktion TEXT,
    klar_av_epost TEXT,
    svar_text TEXT,
    svar_handling_id INTEGER REFERENCES handling(id),
    ny_notis_at TEXT,
    paminnelse_at TEXT,
    eskalerad_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_arende_uppgift_ansvarig ON arende_uppgift(ansvarig);
CREATE INDEX IF NOT EXISTS idx_arende_uppgift_arende ON arende_uppgift(arende_id);
CREATE INDEX IF NOT EXISTS idx_arende_uppgift_epost ON arende_uppgift(ansvarig_epost);

-- Rektorn bjuder in någon i elevhälsan till ett ärende som inte är ett elevärende (användaren 2026-11-03). Den
-- inbjudna ser just det ärendet i EHT, läser handlingarna och lägger till anteckningar och filer.
CREATE TABLE IF NOT EXISTS arende_inbjudan (
    arende_id INTEGER NOT NULL REFERENCES arende(id),
    anvandare_id INTEGER NOT NULL REFERENCES anvandare(id),
    inbjuden_av INTEGER REFERENCES anvandare(id),
    inbjuden_at TEXT NOT NULL,
    PRIMARY KEY (arende_id, anvandare_id)
);

-- Klagomål till huvudman (användaren 2026-11-10, skollagen 4 kap. 7-8 §§). Ett klagomål är ett ärende av typen
-- KLAGOMAL, och den här raden håller processen: vad klagomålet gäller, vem som bereder det, jäv, rektors yttrande och
-- beslutet. Handlingarna i klagomålet ligger som vanliga handlingar i ärendet.
CREATE TABLE IF NOT EXISTS klagomal (
    arende_id INTEGER PRIMARY KEY REFERENCES arende(id),
    vad TEXT NOT NULL DEFAULT '',          -- vad klagomålet gäller, till exempel ämnet eller enheten
    enhet TEXT NOT NULL DEFAULT '',        -- skolenhet
    arskurs TEXT NOT NULL DEFAULT '',
    kanal TEXT NOT NULL DEFAULT '',        -- hur klagomålet kom in (mejl, brev, webb, telefon)
    kontakt TEXT NOT NULL DEFAULT '',      -- hur klaganden nås. Aldrig namn i det öppna diariet
    inkom_at TEXT,                         -- när klagomålet kom till huvudman
    bekraftad_at TEXT,                     -- när klaganden fick kvitto (4 kap. 8 §)
    beredare_id INTEGER REFERENCES anvandare(id),
    jav TEXT,                              -- JSON: [{"namn": ..., "skal": ...}] ledamöter som inte deltar
    jav_kontrollerat_at TEXT,              -- när jävet kontrollerades (också när svaret blev "inget jäv")
    underlag_handling_id INTEGER REFERENCES handling(id),  -- underlaget till styrelsen, som handling
    yttrande_begart_at TEXT,               -- när rektors yttrande begärdes
    yttrande_senast TEXT,                  -- sista dag för yttrandet
    yttrande_at TEXT,                      -- när yttrandet kom in
    beslut_typ TEXT,                       -- INGA_BRISTER eller BRIST
    beslut_at TEXT,
    beslut_motivering TEXT,
    aterkoppling_at TEXT,                  -- när klaganden fick det skriftliga beskedet
    atgardad_at TEXT,                      -- när rektorn har åtgärdat och återrapporterat
    skapad_at TEXT NOT NULL,
    -- Den tvättade texten som huvudman ser (2026-11-12, docs/plan/2026-11-12_huvudmannen_anonymt.md, regel H5):
    -- JSON {nyckel: {"h": kontrollsumma av originalet och namnkartan, "t": tvättad text}}. Originalet ändras aldrig.
    anonym TEXT,
    anonym_at TEXT,
    underlag_anonymt INTEGER NOT NULL DEFAULT 0,  -- 1: underlaget är byggt av den tvättade texten (huvudman får öppna det)
    beslut_handling_id INTEGER REFERENCES handling(id),  -- styrelsens beslut som handling, skapad vid beskedet (2026-11-15)
    atgard_bedomd_at TEXT,                 -- när styrelsen bedömde att bristen är åtgärdad (4 kap. 7 §, 2026-11-15)
    -- K1–K4 i docs/plan/2026-11-15_huvudmannens_ansvar.md: texterna styrelsen läser (tvättade) och hur beslutet fattades.
    yttrande_text TEXT,                    -- rektors yttrande till styrelsen
    atgard_text TEXT,                      -- rektors återrapport: vad skolan har gjort
    atgard_kommentar TEXT,                 -- styrelsens skäl när åtgärden inte räcker
    atgard_senast TEXT,                    -- sista dag för återrapporten när styrelsen har konstaterat en brist
    beslutsform TEXT CHECK(beslutsform IN ('SAMMANTRADE','DELEGATION')),
    beslut_protokoll TEXT,                 -- protokollet eller paragrafen, valfritt
    beslut_av INTEGER REFERENCES anvandare(id),  -- den som förde in beslutet ("Införd av" när det inte är styrelsen)
    inkom_satt_av INTEGER REFERENCES anvandare(id),  -- den som satte inkom_at för hand: datumet följer då inte handlingarna (D4)
    yttrande_muntligt INTEGER NOT NULL DEFAULT 0,    -- 1: rektorns yttrande lämnades muntligt (beslut av användaren 2026-12-15)
    yttrande_antecknat_av INTEGER REFERENCES anvandare(id),  -- den som antecknade det muntliga yttrandet
    besked_text TEXT,                      -- det skriftliga beskedet till klaganden (beslut av användaren 2026-12-16)
    besked_satt TEXT                       -- EPOST, REGISTRATOR eller MANUELL
);

-- De numrerade frågorna till rektor (a, b, c ... som i underlaget till styrelsen), med rektors svar.
CREATE TABLE IF NOT EXISTS klagomal_fraga (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    arende_id INTEGER NOT NULL REFERENCES arende(id),
    nr TEXT NOT NULL,                      -- a, b, c ...
    text TEXT NOT NULL,
    svar TEXT,
    svar_at TEXT
);

-- Kronologin i ärendet utöver handlingarna: vad som hände och när. handling_id när händelsen är en handling i diariet.
CREATE TABLE IF NOT EXISTS klagomal_handelse (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    arende_id INTEGER NOT NULL REFERENCES arende(id),
    datum TEXT NOT NULL,                   -- ÅÅÅÅ-MM-DD
    text TEXT NOT NULL,
    handling_id INTEGER REFERENCES handling(id),
    skapad_at TEXT NOT NULL
);

-- Borttagna ärenden (beslut B3 2026-11-11): numret används aldrig igen. Raden säger att ärendet har funnits, när det
-- togs bort och vilken roll som gjorde det. Ingen rubrik och inget namn.
CREATE TABLE IF NOT EXISTS arende_borttaget (
    arende_nr TEXT PRIMARY KEY,
    arende_id INTEGER NOT NULL,
    typ TEXT NOT NULL,
    borttagen_at TEXT NOT NULL,
    roll TEXT
);

-- Personens alias för huvudman (användaren 2026-11-12, docs/plan/2026-11-12_huvudmannen_anonymt.md, regel H2):
-- Elev 17, Personal 4. Huvudman ser aldrig namn, men känner igen samma person i flera ärenden. Numret sätts när
-- personen första gången läggs i ett ärende (utlösarna nedan) och ändras aldrig. typ är personens typ i registret.
CREATE TABLE IF NOT EXISTS huvudman_alias (
    person_id INTEGER PRIMARY KEY REFERENCES person(id),
    typ TEXT NOT NULL,
    nr INTEGER NOT NULL,
    UNIQUE(typ, nr)
);
CREATE TRIGGER IF NOT EXISTS huvudman_alias_ny AFTER INSERT ON arende_deltagare
WHEN NEW.person_id IS NOT NULL
BEGIN
    INSERT OR IGNORE INTO huvudman_alias (person_id, typ, nr)
    SELECT p.id, p.typ, (SELECT COALESCE(MAX(nr), 0) + 1 FROM huvudman_alias WHERE typ = p.typ)
    FROM person p WHERE p.id = NEW.person_id;
END;
CREATE TRIGGER IF NOT EXISTS huvudman_alias_kopplad AFTER UPDATE OF person_id ON arende_deltagare
WHEN NEW.person_id IS NOT NULL
BEGIN
    INSERT OR IGNORE INTO huvudman_alias (person_id, typ, nr)
    SELECT p.id, p.typ, (SELECT COALESCE(MAX(nr), 0) + 1 FROM huvudman_alias WHERE typ = p.typ)
    FROM person p WHERE p.id = NEW.person_id;
END;

-- Anmälningar och larm till huvudman (användaren 2026-10-24 kväll, docs/plan/2026-10-24_natt_huvudman_larm.md).
-- sort: KRANKNING (rektorns anmälan, skollagen 6 kap. 10 §), FRANVARO (7 kap. 19 a §) eller LARM (elevhälsan eller
-- rektorn larmar om ett allvarligt elevärende; skal är skälet ur eht.LARM_SKAL). Huvudman (roll HUVUDMAN) ser bara
-- de här raderna och ärendets läge, aldrig namn. data har två korta texter som rektorn har godkänt (AH1). handling_id: anmälan som handling i ärendet.
-- sedd_at/sedd_av: huvudman har läst den.
CREATE TABLE IF NOT EXISTS huvudman_anmalan (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    arende_id INTEGER NOT NULL REFERENCES arende(id),
    sort TEXT NOT NULL CHECK(sort IN ('KRANKNING','FRANVARO','LARM')),
    skal TEXT,
    data TEXT,
    skickad_at TEXT NOT NULL,
    skickad_av INTEGER REFERENCES anvandare(id),
    handling_id INTEGER REFERENCES handling(id),
    sedd_at TEXT,
    sedd_av INTEGER REFERENCES anvandare(id),
    -- Styrelsens uppföljning är klar: bedömningen Räcker (huvudman_ansvar.py, 2026-11-15).
    avslutad_at TEXT,
    avslutad_av INTEGER REFERENCES anvandare(id)
);
CREATE INDEX IF NOT EXISTS idx_huvudman_anmalan_arende ON huvudman_anmalan(arende_id);

-- Det styrelsen gör med en anmälan (docs/plan/2026-11-15_huvudmannens_ansvar.md): BEGARAN = en begäran om redovisning
-- till rektorn (uppgift_id är rektorns uppgift SVAR_HUVUDMAN, svar_at när rektorn svarade); BEDOMNING = styrelsens
-- bedömning (RACKER, RACKER_INTE, BRIST). text: styrelsens text som styrelsen skrev den (alias, aldrig namn för
-- styrelsen). handling_id: styrelsens handling i ärendet. anonym: rektorns svar tvättat för styrelsen, JSON
-- {nyckel: {"h": kontrollsumma, "t": text}} som klagomal.anonym (regel H5).
CREATE TABLE IF NOT EXISTS huvudman_steg (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    anmalan_id INTEGER NOT NULL REFERENCES huvudman_anmalan(id),
    arende_id INTEGER NOT NULL REFERENCES arende(id),
    sort TEXT NOT NULL CHECK(sort IN ('BEGARAN','BEDOMNING')),
    text TEXT NOT NULL DEFAULT '',
    bedomning TEXT CHECK(bedomning IN ('RACKER','RACKER_INTE','BRIST')),
    senast TEXT,
    beslutsform TEXT CHECK(beslutsform IN ('SAMMANTRADE','DELEGATION')),
    protokoll TEXT,
    uppgift_id INTEGER REFERENCES arende_uppgift(id),
    handling_id INTEGER REFERENCES handling(id),
    svar_at TEXT,
    svar_handling_id INTEGER REFERENCES handling(id),
    anonym TEXT,
    skapad_at TEXT NOT NULL,
    skapad_av INTEGER REFERENCES anvandare(id)
);
CREATE INDEX IF NOT EXISTS idx_huvudman_steg_anmalan ON huvudman_steg(anmalan_id);

-- Komplettering av en anmälan från personal via en säker länk (eht_komplettera.py, användaren 2026-10-26).
-- token_hash: SHA-256 av länkens kod (koden själv sparas aldrig). fragor: JSON-lista utan namn. skapad_av: AI eller
-- användarens id. status: VANTAR, BESVARAD (svaret är handling_id), AVBOJD (inget mer att lägga till) eller STANGD
-- (ärendet avslutades, eller mejlet gick inte att skicka). Länken gäller till giltig_till och bara en gång.
-- sort: KOMPLETTERING (frågor till anmälaren) eller UPPFOLJNING (anmälaren följer upp planerad dag om kränkningen har
-- upphört, användaren 2026-10-26). paminnelse_fore_at/_efter_at: påminnelsen dagen före och dagen efter planerad.
CREATE TABLE IF NOT EXISTS anmal_komplettering (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    arende_id INTEGER NOT NULL REFERENCES arende(id),
    token_hash TEXT NOT NULL UNIQUE,
    fragor TEXT NOT NULL,
    skapad_at TEXT NOT NULL,
    skapad_av TEXT NOT NULL,
    giltig_till TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('VANTAR','BESVARAD','AVBOJD','STANGD')),
    besvarad_at TEXT,
    handling_id INTEGER REFERENCES handling(id),
    sort TEXT NOT NULL DEFAULT 'KOMPLETTERING',
    planerad TEXT,
    paminnelse_fore_at TEXT,
    paminnelse_efter_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_anmal_komplettering_arende ON anmal_komplettering(arende_id);

-- Anmälan som väntar på att anmälaren verifierar sin e-post (eht_utkast.py, användaren 2026-11-01). Arbetsmaterial,
-- inte en handling: raden tas bort när anmälan skickas eller efter 24 timmar. Bara kodens SHA-256 sparas.
CREATE TABLE IF NOT EXISTS anmal_utkast (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    token_hash TEXT NOT NULL UNIQUE,
    epost TEXT NOT NULL,
    data TEXT NOT NULL,
    skapad_at TEXT NOT NULL,
    giltig_till TEXT NOT NULL
);
-- Filer i elevvägen på Lämna in (E2, docs/plan/2026-11-19_en_sida_samtal_notiser.md): sparas med utkastet tills
-- anmälan skickas från länken, och blir då inkomna handlingar i elevens ärende. Arbetsmaterial, inte allmänna handlingar.
CREATE TABLE IF NOT EXISTS anmal_fil (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    utkast_id INTEGER NOT NULL,
    filnamn TEXT NOT NULL,
    mime TEXT,
    storlek INTEGER NOT NULL,
    data BLOB NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_anmal_fil_utkast ON anmal_fil(utkast_id);


-- Filer som personalen lämnar in på /lamna-in (inlamning.py, docs/plan/2026-11-19_lamna_in.md). Arbetsmaterial, inte en
-- handling: filen (data) ligger här tills den är bedömd. Diarieförs den blir den en handling (handling_id) och data
-- töms; sparas den inte töms data och vad. Raden tas bort 90 dagar efter beslutet, ett utkast efter 24 timmar.
-- status: UTKAST (väntar på att personen bekräftar från länken), VANTAR_AI, BEDOMD (registratorn bestämmer),
-- REGISTRERAD, FANNS (filen fanns redan i diariet) eller AVVISAD. ai_forslag: SPARA, SPARA_INTE eller OSAKER.
-- kanal och datum: hur och när filen kom till skolan, som i Skapa → Filer (tomt datum: i dag).
CREATE TABLE IF NOT EXISTS inlamning (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    token_hash TEXT,
    status TEXT NOT NULL,
    epost TEXT NOT NULL,
    namn TEXT,
    vad TEXT,
    riktning TEXT NOT NULL,
    kanal TEXT,
    datum TEXT,
    filnamn TEXT NOT NULL,
    mime TEXT,
    storlek INTEGER,
    sha256 TEXT,
    data BLOB,
    skapad_at TEXT NOT NULL,
    giltig_till TEXT,
    inlamnad_at TEXT,
    ai_forslag TEXT,
    ai_skal TEXT,
    ai_at TEXT,
    beslut_av TEXT,
    beslut_at TEXT,
    beslut_skal TEXT,
    mejl_fel TEXT,
    handling_id INTEGER REFERENCES handling(id),
    ai_elev INTEGER NOT NULL DEFAULT 0,
    samtal_id INTEGER
);
CREATE INDEX IF NOT EXISTS idx_inlamning_status ON inlamning(status);
CREATE INDEX IF NOT EXISTS idx_inlamning_token ON inlamning(token_hash);

-- Samtal med AI-assistenten (E5, docs/plan/2026-11-19_en_sida_samtal_notiser.md): i stället för frågeformulär. sort
-- ANMALAN: en fråga om en anmälan (komplettering_id; länken är frågans, anmal_komplettering.token_hash). sort FIL:
-- frågor om filer som lämnades in (inlamning.samtal_id; länkens kod som SHA-256 i token_hash). status: OPPET, KLART.
-- svar: hur många meddelanden personen har skrivit (högst samtal.MAX_SVAR).
-- Porten till Lämna in (P1–P7, docs/plan/2026-11-19_porten.md). En rad per länk: lank_hash tills länken används
-- (30 minuter), sedan sess_hash för webbläsarens session (12 timmar). Bara hash av koderna. dator: början av ett hash av
-- datorns adress, för gränsen för länkar i timmen. val: vägen personen var på väg till. Raderna tas bort när de går ut.
CREATE TABLE IF NOT EXISTS porten (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    epost TEXT NOT NULL,
    dator TEXT,
    lank_hash TEXT,
    lank_till TEXT,
    sess_hash TEXT,
    sess_till TEXT,
    val TEXT,
    skapad_at TEXT NOT NULL,
    kom_ihag INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_porten_lank ON porten(lank_hash);
CREATE INDEX IF NOT EXISTS idx_porten_sess ON porten(sess_hash);
CREATE INDEX IF NOT EXISTS idx_porten_epost ON porten(epost, skapad_at);
-- Hjälpen på Lämna in (P6, P7): personens frågor (namn som [namn]) och assistentens svar. Tas bort med sessionen.
CREATE TABLE IF NOT EXISTS porten_rad (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    porten_id INTEGER NOT NULL,
    fran TEXT NOT NULL CHECK (fran IN ('AI','PERSON')),
    text TEXT NOT NULL,
    skapad_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_porten_rad ON porten_rad(porten_id);
-- Uppgifter ur diariet för arbetet (TJ1–TJ12, docs/plan/2026-11-19_tjanstebehov.md). Ingen begäran enligt TF och inget
-- ärende. epost: personens bekräftade adress (porten). status: NY, ELEVHALSAN, KLAR, AVSLAGEN. oppen_till: till när
-- handlingarna går att öppna. Raderna tas bort ett år efter beslutet (tjanst.rensa); loggen finns kvar.
CREATE TABLE IF NOT EXISTS tjanstebegaran (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    epost TEXT NOT NULL,
    uppdrag TEXT NOT NULL,
    vad TEXT NOT NULL,
    varfor TEXT NOT NULL,
    arende_nr TEXT,
    status TEXT NOT NULL DEFAULT 'NY' CHECK (status IN ('NY','ELEVHALSAN','KLAR','AVSLAGEN')),
    skapad_at TEXT NOT NULL,
    beslut_av INTEGER,
    beslut_at TEXT,
    skal TEXT,
    oppen_till TEXT
);
CREATE INDEX IF NOT EXISTS idx_tjanst_epost ON tjanstebegaran(epost, skapad_at);
-- En handling i en tjänstebegäran. niva: OPPEN, BEHOV, ELEVHALSAN (tjanst.niva). status: VANTAR (på elevhälsan),
-- UTLAMNAD, NEJ. grund: OPPEN, BEHOV (rektorn), MEN eller SAMTYCKE eller NEJ (elevhälsan). oppnad_at: första öppningen.
CREATE TABLE IF NOT EXISTS tjanstebegaran_handling (
    tjanstebegaran_id INTEGER NOT NULL REFERENCES tjanstebegaran(id),
    handling_id INTEGER NOT NULL REFERENCES handling(id),
    niva TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('VANTAR','UTLAMNAD','NEJ')),
    grund TEXT,
    beslut_av INTEGER,
    beslut_at TEXT,
    oppnad_at TEXT,
    PRIMARY KEY (tjanstebegaran_id, handling_id)
);
-- AI-stödets genomgång av en tjänstebegäran (TJ13–TJ26): en rad när det är klart. sokord: JSON-lista. fel: varför det
-- inte blev något förslag. notering: det den som prövar behöver veta, t.ex. att ett namn är tvetydigt (TJ26).
-- kommentar: AI-stödets egen korta kommentar till den som prövar (TJ28). avsla: 1 när AI-stödet föreslår nej (TJ29).
CREATE TABLE IF NOT EXISTS tjanstebegaran_ai (
    tjanstebegaran_id INTEGER PRIMARY KEY REFERENCES tjanstebegaran(id),
    klar_at TEXT NOT NULL,
    sokord TEXT,
    fel TEXT,
    notering TEXT,
    kommentar TEXT,
    avsla INTEGER NOT NULL DEFAULT 0
);
-- Urvalet på /tjanst/{id} (TJ15): en rad per handling. kalla: AI (förslaget) eller MANNISKA (lagd till från
-- sökningen). ai_lamna och ai_skal: AI-stödets förslag (NULL om AI-stödet inte bedömde handlingen). vald: ikryssad.
CREATE TABLE IF NOT EXISTS tjanstebegaran_urval (
    tjanstebegaran_id INTEGER NOT NULL REFERENCES tjanstebegaran(id),
    handling_id INTEGER NOT NULL REFERENCES handling(id),
    kalla TEXT NOT NULL CHECK (kalla IN ('AI','MANNISKA')),
    ai_lamna INTEGER,
    ai_skal TEXT,
    vald INTEGER NOT NULL DEFAULT 0,
    andrad_at TEXT NOT NULL,
    PRIMARY KEY (tjanstebegaran_id, handling_id)
);
CREATE TABLE IF NOT EXISTS samtal (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sort TEXT NOT NULL CHECK (sort IN ('ANMALAN','FIL')),
    komplettering_id INTEGER,
    token_hash TEXT,
    epost TEXT,
    status TEXT NOT NULL DEFAULT 'OPPET',
    svar INTEGER NOT NULL DEFAULT 0,
    skapad_at TEXT NOT NULL,
    giltig_till TEXT,
    klart_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_samtal_token ON samtal(token_hash);
CREATE INDEX IF NOT EXISTS idx_samtal_kompl ON samtal(komplettering_id);
-- Samtalets meddelanden. fran: AI (assistenten), PERSON (den som lämnade in) eller SKOLAN (elevhälsans fråga).
CREATE TABLE IF NOT EXISTS samtal_rad (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    samtal_id INTEGER NOT NULL,
    fran TEXT NOT NULL CHECK (fran IN ('AI','PERSON','SKOLAN')),
    text TEXT NOT NULL,
    skapad_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_samtal_rad ON samtal_rad(samtal_id);


-- Överklagande av ett beslut om avslag eller maskning (overklagande.py). status: OVERKLAGAD (rättidsprövas, yttrande
-- och paket), OVERLAMNAD (till kammarrätten), AVVISAD, FORFALLEN (skolan ändrade beslutet och lämnade ut allt) eller
-- AVGJORD (kammarrätten har dömt). Datum är ÅÅÅÅ-MM-DD. hanvisning_fel och kr_inkom är de två undantagen i 45 § andra
-- stycket FL: då avvisas inte ett överklagande som kom in för sent. omprovning_pagar: skolan prövar beslutet på nytt.
CREATE TABLE IF NOT EXISTS overklagande (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    begaran_id INTEGER NOT NULL REFERENCES begaran(id),
    beslut_id INTEGER NOT NULL REFERENCES beslut(id),
    arende_id INTEGER NOT NULL REFERENCES arende(id),
    handling_id INTEGER REFERENCES handling(id),
    inkom_at TEXT NOT NULL,
    fick_del_at TEXT NOT NULL,
    hanvisning_fel INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'OVERKLAGAD',
    yttrande_beslutet TEXT,
    yttrande_asikt TEXT,
    yttrande_skal TEXT,
    yttrande_handling_id INTEGER REFERENCES handling(id),
    paket_handling_id INTEGER REFERENCES handling(id),
    kammarratt TEXT,
    overlamnad_at TEXT,
    avvisning_handling_id INTEGER REFERENCES handling(id),
    avvisad_at TEXT,
    dom_handling_id INTEGER REFERENCES handling(id),
    dom_utfall TEXT,
    dom_at TEXT,
    dom_atgardad_at TEXT,
    skapad_at TEXT NOT NULL,
    skapad_av TEXT,
    kr_inkom INTEGER NOT NULL DEFAULT 0,
    kr_inkom_at TEXT,
    omprovning_pagar INTEGER NOT NULL DEFAULT 0,
    omprovning_beslut_id INTEGER,
    omprovning_at TEXT,
    forfallen_at TEXT,
    forfallen_handling_id INTEGER,
    kr_ska_underrattas INTEGER NOT NULL DEFAULT 0,
    kr_underrattad_at TEXT,
    malnummer TEXT
);
CREATE INDEX IF NOT EXISTS idx_overklagande_begaran ON overklagande(begaran_id);
CREATE INDEX IF NOT EXISTS idx_overklagande_arende ON overklagande(arende_id);

-- Rättelse tabell
CREATE TABLE IF NOT EXISTS rattelse (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    handling_id INTEGER NOT NULL,
    falt TEXT NOT NULL,
    nytt_varde TEXT NOT NULL,
    orsak TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'FORSLAG'
);

-- Tagg tabell
CREATE TABLE IF NOT EXISTS tagg (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT UNIQUE,
    namn TEXT UNIQUE NOT NULL,
    facett TEXT NOT NULL,
    beskrivning TEXT,
    skapad_av TEXT,
    godkand INTEGER NOT NULL DEFAULT 0,
    aktiv INTEGER NOT NULL DEFAULT 1
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_tagg_slug ON tagg(slug);

-- Koppling tabell: handling -> tagg
CREATE TABLE IF NOT EXISTS handling_tagg (
    handling_id INTEGER NOT NULL,
    tagg_id INTEGER NOT NULL,
    UNIQUE(handling_id, tagg_id)
);

-- Handlingarna som AI-stödet föreslog en ny tagg för. När registratorn godkänner taggen sätts den på dem, och raderna
-- tas bort (användaren 2026-10-22). Avslås taggen tas raderna bort.
CREATE TABLE IF NOT EXISTS tagg_kalla (
    tagg_id INTEGER NOT NULL,
    handling_id INTEGER NOT NULL,
    UNIQUE(tagg_id, handling_id)
);

CREATE TABLE IF NOT EXISTS begaran_handling (
    begaran_id INTEGER NOT NULL,
    handling_id INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'OFFENTLIG',
    lagrum TEXT,
    motivering TEXT,
    kalla TEXT NOT NULL DEFAULT 'AI',
    skal TEXT,
    tillagd_av TEXT,
    tillagd_at TEXT,
    ai_granskad_at TEXT,
    ai_passar TEXT,
    ai_kommentar TEXT,
    PRIMARY KEY (begaran_id, handling_id)
);

CREATE TABLE IF NOT EXISTS begaran_kommentar (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    begaran_id INTEGER NOT NULL REFERENCES begaran(id),
    anvandare_id INTEGER REFERENCES anvandare(id),
    skapad_at TEXT NOT NULL,
    text TEXT,
    tilldelad_id INTEGER
);

-- v_diarium: maskar sekretessfält, exkluderar EJ_ALLMAN
CREATE VIEW IF NOT EXISTS v_diarium AS
SELECT
    h.id,
    h.lopnr,
    h.riktning,
    h.allman_status,
    CASE WHEN h.inkom_at IS NOT NULL THEN h.inkom_at ELSE h.upprattad_at END AS datum,
    h.kanal,
    CASE
        WHEN EXISTS (SELECT 1 FROM json_each(h.sekretess_falt) WHERE value = 'avsandare')
        THEN '[sekretess]'
        ELSE COALESCE(h.avsandare, '')
    END AS avsandare,
    CASE
        WHEN EXISTS (SELECT 1 FROM json_each(h.sekretess_falt) WHERE value = 'mottagare')
        THEN '[sekretess]'
        ELSE COALESCE(h.mottagare, '')
    END AS mottagare,
    CASE
        WHEN EXISTS (SELECT 1 FROM json_each(h.sekretess_falt) WHERE value = 'beskrivning')
        THEN '[sekretess]'
        ELSE COALESCE(h.beskrivning, '')
    END AS beskrivning,
    h.sekretess_lagrum,
    h.granskad_av
FROM handling h
WHERE h.allman_status != 'EJ_ALLMAN';

-- Index för listor och uppslag (diariet växer med åren)
CREATE INDEX IF NOT EXISTS idx_handling_arende ON handling(arende_id);
CREATE INDEX IF NOT EXISTS idx_handling_datum ON handling(julianday(COALESCE(inkom_at, upprattad_at))) WHERE gallrad_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_arende_status ON arende(status);
CREATE INDEX IF NOT EXISTS idx_handling_ogranskad ON handling(inkom_at) WHERE granskad_av IS NULL;
CREATE INDEX IF NOT EXISTS idx_handling_tagg_tagg ON handling_tagg(tagg_id);
CREATE INDEX IF NOT EXISTS idx_begaran_handling_h ON begaran_handling(handling_id);
CREATE INDEX IF NOT EXISTS idx_audit_rad ON audit_logg(tabell, rad_id);
CREATE INDEX IF NOT EXISTS idx_maskning_fil ON maskning(fil_id);
CREATE INDEX IF NOT EXISTS idx_rattelse_handling ON rattelse(handling_id);

CREATE TABLE IF NOT EXISTS jobb (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    typ TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'VANTAR',
    skapad_at TEXT NOT NULL,
    startad_at TEXT,
    klar_at TEXT,
    startad_av TEXT,
    args TEXT,
    steg TEXT,
    resultat TEXT,
    fel TEXT
);


CREATE TABLE IF NOT EXISTS arende_forslag (
    handling_id INTEGER PRIMARY KEY REFERENCES handling(id),
    arende_id INTEGER REFERENCES arende(id),
    ny_rubrik TEXT,
    motivering TEXT,
    skapad_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS godkannande (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    typ TEXT NOT NULL,
    args TEXT,
    beskrivning TEXT NOT NULL,
    skal TEXT,
    status TEXT NOT NULL DEFAULT 'VANTAR',
    skapad_at TEXT NOT NULL,
    skapad_av TEXT,
    beslutad_at TEXT,
    beslutad_av TEXT,
    orsak TEXT,
    resultat TEXT,
    fel TEXT
);
CREATE TABLE IF NOT EXISTS sekretess_kontroll (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    handling_id INTEGER NOT NULL,
    anvandare_id INTEGER NOT NULL,
    fore TEXT,
    efter TEXT,
    skal TEXT NOT NULL,
    ai_instammer INTEGER,
    ai_kommentar TEXT,
    skapad_at TEXT NOT NULL,
    anvand_at TEXT
);

-- Det som redan är mejlat till en person om att det väntar på hen (epostnotis.py, användaren 2026-10-24).
-- punkt är id:t från guide.att_gora, till exempel b12-prova eller u7.
CREATE TABLE IF NOT EXISTS epost_notis (
    anvandare_id INTEGER NOT NULL,
    punkt TEXT NOT NULL,
    skickad_at TEXT NOT NULL,
    PRIMARY KEY (anvandare_id, punkt)
);

-- En inkommen handling (anmälan, mejlet som larmade) som gäller fler elevärenden i samma händelse än det den hör till
-- (handling.arende_id). Användaren 2026-10-24: "samma handling länkas in i varje enskild ärende".
CREATE TABLE IF NOT EXISTS handling_lank (
    handling_id INTEGER NOT NULL REFERENCES handling(id),
    arende_id INTEGER NOT NULL REFERENCES arende(id),
    lankad_at TEXT NOT NULL,
    PRIMARY KEY (handling_id, arende_id)
);

-- Ytterligare skalningsindex (2026-11-22): förhindrar fullskanning när diariet och loggen växer.
CREATE INDEX IF NOT EXISTS idx_audit_kanal ON audit_logg(kanal, id);
CREATE INDEX IF NOT EXISTS idx_audit_aktor_ts ON audit_logg(aktor_typ, ts);
CREATE INDEX IF NOT EXISTS idx_fil_harledd ON fil(harledd_fran);
CREATE INDEX IF NOT EXISTS idx_handling_lank_arende ON handling_lank(arende_id);
CREATE INDEX IF NOT EXISTS idx_begaran_arende ON begaran(arende_id);
CREATE INDEX IF NOT EXISTS idx_begaran_status ON begaran(status);
CREATE INDEX IF NOT EXISTS idx_jobb_typ_status ON jobb(typ, status, id);
CREATE INDEX IF NOT EXISTS idx_tjanst_status ON tjanstebegaran(status);
CREATE INDEX IF NOT EXISTS idx_handling_lopnr_text ON handling(lopnr);
CREATE INDEX IF NOT EXISTS idx_arende_typ_status ON arende(typ, status);

-- Per-användare självanmält jäv för styrelseledamöter (HUVUDMAN, P3-EXT-03):
-- döljer klagomål eller huvudmansanmälan enbart för den jäviga ledamoten, utan elev-PII i loggen.
CREATE TABLE IF NOT EXISTS huvudman_jav (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    anvandare_id INTEGER NOT NULL REFERENCES anvandare(id),
    sort TEXT NOT NULL CHECK(sort IN ('KLAGOMAL','ANMALAN')),
    objekt_id INTEGER NOT NULL,
    skapad_at TEXT NOT NULL,
    UNIQUE(anvandare_id, sort, objekt_id)
);
CREATE INDEX IF NOT EXISTS idx_huvudman_jav_anv ON huvudman_jav(anvandare_id, sort);

-- Skolans behandlingar av personuppgifter och om var och en kräver en konsekvensbedömning (dpia.py,
-- docs/plan/2026-12-09_konsekvensbedomningar.md). kriterier: JSON-lista med IMY:s kriterier 1–9.
CREATE TABLE IF NOT EXISTS behandling (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    namn TEXT NOT NULL,
    system TEXT NOT NULL DEFAULT '',
    beskrivning TEXT NOT NULL DEFAULT '',
    kriterier TEXT NOT NULL DEFAULT '[]',
    dpia INTEGER NOT NULL CHECK(dpia IN (0, 1)),
    motivering TEXT NOT NULL,
    forslag TEXT,
    ai_text TEXT,
    ai_status TEXT CHECK(ai_status IN ('KOR','KLAR','FEL')),
    ai_fel TEXT,
    ai_at TEXT,
    skapad_at TEXT NOT NULL,
    andrad_at TEXT,
    borttagen_at TEXT
);

-- Styrdokument som styrelsen eller rektorn fastställer (styrdokument.py, plan 2026-12-14 P4-1).
CREATE TABLE IF NOT EXISTS styrdokument (
    id INTEGER PRIMARY KEY,
    nyckel TEXT NOT NULL,
    status TEXT NOT NULL,
    text_md TEXT NOT NULL,
    ref_id INTEGER,
    skapad_at TEXT,
    skapad_av TEXT,
    utkast_sha TEXT,
    handling_id INTEGER,
    signering TEXT,
    registrerad_at TEXT,
    registrerad_av TEXT,
    val TEXT,
    -- Styrelsens rum S6: versionen som är klar för beslut, och serverns Ed25519-signatur av PDF:en som styrelsen
    -- skrev under i diariet ("ed25519 <publik nyckel> <signatur>", signatur.signera_data).
    version_nr INTEGER,
    server_signatur TEXT,
    -- SK4 (beslut av användaren 2026-12-16): fastställt via signerat styrelseprotokoll (handling) eller ärende.
    beslut_handling_id INTEGER,
    beslut_arende_id INTEGER,
    beslut_paragraf TEXT
);
CREATE INDEX IF NOT EXISTS idx_styrdokument_nyckel ON styrdokument(nyckel, status, id);

-- Styrelsens rum (styrdok_arbete.py, docs/plan/2026-12-14_styrelsens_rum.md). Versionerna av ett styrdokument: en per
-- incheckning med ändringar. fore_md: bara version 1, texten den utgick från (mallen eller det gällande dokumentet).
CREATE TABLE IF NOT EXISTS styrdok_version (
    id INTEGER PRIMARY KEY,
    nyckel TEXT NOT NULL,
    nr INTEGER NOT NULL,
    text_md TEXT NOT NULL,
    fore_md TEXT,
    andring TEXT NOT NULL,
    skapad_at TEXT NOT NULL,
    skapad_av INTEGER NOT NULL REFERENCES anvandare(id),
    -- S4: originalfilen när versionen laddades upp (docx, odt, pdf, md eller txt), i filförrådet.
    fil_sha256 TEXT,
    fil_namn TEXT,
    fil_mime TEXT,
    UNIQUE (nyckel, nr)
);
-- Låset: vem som har checkat ut dokumentet och till när. En rad som har löpt ut är ett ledigt dokument.
CREATE TABLE IF NOT EXISTS styrdok_las (
    nyckel TEXT PRIMARY KEY,
    anvandare_id INTEGER NOT NULL REFERENCES anvandare(id),
    sedan TEXT NOT NULL,
    till TEXT NOT NULL
);
-- "Be om att få dokumentet" (S3): vem som bad och när. Ger raden på redigeringssidan och spärren en gång per kvart.
CREATE TABLE IF NOT EXISTS styrdok_be_om (
    id INTEGER PRIMARY KEY,
    nyckel TEXT NOT NULL,
    av INTEGER NOT NULL REFERENCES anvandare(id),
    at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_styrdok_be_om ON styrdok_be_om(nyckel, at);
-- Kommentarer (S5): en tråd per dokument. version_nr: den senaste versionen när kommentaren skrevs (NULL: ingen än).
CREATE TABLE IF NOT EXISTS styrdok_kommentar (
    id INTEGER PRIMARY KEY,
    nyckel TEXT NOT NULL,
    version_nr INTEGER,
    text TEXT NOT NULL,
    skapad_at TEXT NOT NULL,
    skapad_av INTEGER NOT NULL REFERENCES anvandare(id),
    klar_at TEXT,
    klar_av INTEGER REFERENCES anvandare(id)
);
CREATE INDEX IF NOT EXISTS idx_styrdok_kommentar ON styrdok_kommentar(nyckel, id);
-- När personen senast öppnade dokumentets sida (S7): kommentarer från andra efter det är nya.
CREATE TABLE IF NOT EXISTS styrdok_sett (
    anvandare_id INTEGER NOT NULL REFERENCES anvandare(id),
    nyckel TEXT NOT NULL,
    sett_at TEXT NOT NULL,
    PRIMARY KEY (anvandare_id, nyckel)
);
-- Styrelsens protokoll (S9, styrelse_protokoll.py): det underskrivna protokollet som handling, och paragraferna som
-- kopplas till styrdokumentens beslut.
CREATE TABLE IF NOT EXISTS styrelse_protokoll (
    id INTEGER PRIMARY KEY,
    sammantrade TEXT NOT NULL,
    handling_id INTEGER NOT NULL REFERENCES handling(id),
    skapad_at TEXT NOT NULL,
    skapad_av INTEGER NOT NULL REFERENCES anvandare(id)
);
CREATE TABLE IF NOT EXISTS styrelse_protokoll_beslut (
    protokoll_id INTEGER NOT NULL REFERENCES styrelse_protokoll(id),
    styrdokument_id INTEGER NOT NULL REFERENCES styrdokument(id),
    paragraf TEXT NOT NULL,
    PRIMARY KEY (protokoll_id, styrdokument_id)
);
-- Underskrift i appen (S6): en rad per ledamot och utkast (styrdokument.id med status UTKAST). namn och uppdrag som de
-- var när hen skrev under; text_sha256: SHA-256 av beslutsversionens text.
CREATE TABLE IF NOT EXISTS styrdok_underskrift (
    id INTEGER PRIMARY KEY,
    styrdokument_id INTEGER NOT NULL REFERENCES styrdokument(id),
    anvandare_id INTEGER NOT NULL REFERENCES anvandare(id),
    namn TEXT NOT NULL,
    uppdrag TEXT,
    sammantrade TEXT NOT NULL,
    paragraf TEXT NOT NULL,
    skapad_at TEXT NOT NULL,
    text_sha256 TEXT NOT NULL,
    UNIQUE (styrdokument_id, anvandare_id)
);
-- Karantän för automatiska mejl och massutskick innan de får diarienummer (beslut av användaren 2026-12-16,
-- docs/plan/2026-12-16_epost_filter.md).
CREATE TABLE IF NOT EXISTS epost_karantan (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    message_id TEXT,
    avsandare TEXT NOT NULL,
    mottagare TEXT,
    amne TEXT,
    utdrag TEXT,
    orsak TEXT NOT NULL,
    inkom_at TEXT,
    skapad_at TEXT NOT NULL,
    fil_sha256 TEXT NOT NULL,
    fil_storlek INTEGER NOT NULL
);
-- Diariemappen på filservern (diariemapp.py): filerna som Autodiarium själv har skrivit där. Bara de ändras eller tas
-- bort. Tas inte bort vid nollställningen av övningsläget: skrivaren måste veta vilka filer som är dess.
CREATE TABLE IF NOT EXISTS diariemapp_fil (
    sokvag TEXT PRIMARY KEY,
    nyckel TEXT NOT NULL,
    sha256 TEXT,
    kalla_hash TEXT,
    etag TEXT,
    status TEXT NOT NULL DEFAULT 'OK',
    andrad_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_diariemapp_fil_nyckel ON diariemapp_fil(nyckel);
CREATE INDEX IF NOT EXISTS idx_beslut_arende ON beslut(arende_id);


"""



def db_sokvag():
    """Databasen: DIARIUM_DB, standard data/diarium.db. En relativ sökväg gäller från mappen där kommandot startas,
    likadant för webbservern och alla kommandon (förut räknade webbservern från src/ och kommandona från mappen)."""
    return os.path.abspath(os.environ.get("DIARIUM_DB", "data/diarium.db"))

# Databaser som redan har schemat i den här processen: (sökväg, inode, schema_version). init_db körde förut vid varje
# anslutning, ungefär 350 frågor, och en sida öppnar flera anslutningar (mätningen 2026-10-23: 1 700-3 000 frågor per
# sidvisning). schema_version ändras när schemat ändras, så en återställd eller utbytt databas får schemat igen.
_KLARA = set()
# Sätts till True enbart i tests/conftest.py för snabbare temporära testdatabaser (aldrig i drift).
FAST_TEST_DB = False
# Systemadministratören som ser Autodiarium som en annan användare i den här förfrågan (auth.visa_som_grind), eller None.
VISA_SOM_AV = contextvars.ContextVar("visa_som_av", default=None)


def _schema_nyckel(conn, path):
    if not path or str(path) == ":memory:" or str(path).startswith("file:"):
        return None
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (os.path.realpath(path), st.st_ino, conn.execute("PRAGMA schema_version").fetchone()[0])


def connect(path):
    """Create connection with row_factory and pragmas."""
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=10000")
    conn.execute("PRAGMA foreign_keys=ON")
    if FAST_TEST_DB:
        conn.execute("PRAGMA journal_mode=MEMORY")
        conn.execute("PRAGMA synchronous=OFF")
        conn.execute("PRAGMA temp_store=MEMORY")
    else:
        conn.execute("PRAGMA journal_mode=WAL")
    if _schema_nyckel(conn, path) not in _KLARA:
        # Flera tjänster kan starta mot samma nya databas. Bara en i taget skapar schemat (granskningen pa2, 2026-12-10).
        with _schemalas(path):
            init_db(conn)
        nyckel = _schema_nyckel(conn, path)
        if nyckel:
            _KLARA.add(nyckel)
    return conn


@contextlib.contextmanager
def _schemalas(path):
    if not path or str(path) == ":memory:" or str(path).startswith("file:"):
        yield
        return
    with open(path, "rb") as f:  # flock på databasfilen; SQLite använder egna lås (fcntl), så de stör inte varandra
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def _nya_kolumner(conn):
    """Lägg till kolumner som äldre databaser saknar. Tabeller som inte finns hoppas över."""
    # Äldre databaser saknar tilldelning och tidsmål på ärendet (elevärendemodulen).
    # Samma mönster som begäran: tilldelad_id pekar på en användare, tidsmal_at är en ISO-tidsstämpel.
    ar_cols = [r[1] for r in conn.execute("PRAGMA table_info(arende)")]
    if ar_cols:
        # avslut_anteckning: vad som utreddes och gjordes, skrivet när ärendet avslutades (förut bara i loggen).
        for col in ("tilldelad_id INTEGER REFERENCES anvandare(id)", "tidsmal_at TEXT", "avslut_anteckning TEXT"):
            if col.split()[0] not in ar_cols:
                conn.execute(f"ALTER TABLE arende ADD COLUMN {col}")
        # Ärenden som avslutades före kolumnen: anteckningen hämtas en gång ur loggen (granskningen N4, 2026-10-22).
        # Tom sträng när loggen inte har någon, så att frågan inte görs igen.
        gamla = conn.execute("SELECT id FROM arende WHERE status = 'AVSLUTAD' AND avslut_anteckning IS NULL").fetchall()
        for (aid,) in gamla:
            sista = conn.execute("SELECT efter FROM audit_logg WHERE tabell = 'arende' AND rad_id = ? "
                                 "AND efter LIKE '%AVSLUTAD%' ORDER BY id DESC LIMIT 1", (str(aid),)).fetchone()
            try:
                text = (json.loads(sista[0]).get("motivering") or "") if sista else ""
            except (ValueError, TypeError, AttributeError):
                text = ""
            conn.execute("UPDATE arende SET avslut_anteckning = ? WHERE id = ?", (str(text), aid))
        if gamla:
            conn.commit()
    # Äldre databaser saknar nya begäran-kolumner.
    # Skolregistret och mallarna i elevärenden (användaren 2026-10-21).
    # arende.anmalan_data: det som anmälan på webben sa (eht.anmal_skapa), som förifyller det första formuläret.
    # arende.oklara_namn: namn i anmälan som passar flera personer i registret (JSON: text och kandidaternas id), så
    # att en människa väljer rätt person (användaren 2026-10-22).
    # person.skydd: personen har skyddade personuppgifter (användaren 2026-10-23, service.person_skydd_satt).
    # session.visa_som: systemadministratören ser Autodiarium som en annan användare (auth.fran_session).
    utan_klass_enhet, utan_slutade = (
        "id" in kol and ny not in kol for kol, ny in (
            ([r[1] for r in conn.execute(f"PRAGMA table_info({t})")], k)
            for t, k in (("arende_deltagare", "klass_enhet"), ("person", "slutade_at"))))
    for tabell, kolumner in (("arende_deltagare", ("person_id INTEGER REFERENCES person(id)", "klass_enhet TEXT",
                                                   "del_roll TEXT CHECK(del_roll IN ('UTSATT','UTOVARE','ANNAN','MED'))")),
                             ("arende_uppgift", ("mall TEXT", "data TEXT",
                                                 "ansvarig_epost TEXT", "ansvarig_person_id INTEGER REFERENCES person(id)",
                                                 "ansvarig_namn TEXT", "instruktion TEXT", "klar_av_epost TEXT",
                                                 "svar_text TEXT", "svar_handling_id INTEGER REFERENCES handling(id)",
                                                 "ny_notis_at TEXT", "paminnelse_at TEXT", "eskalerad_at TEXT")),
                             ("porten", ("kom_ihag INTEGER NOT NULL DEFAULT 0",)),
                             # arende.allvar: Vad gäller det? för en kränkning, satt vid registreringen (avgör om lagen
                             # kräver notis till rektorn och anmälan till huvudmannen). arende.anonym och
                             # anonymiserad_at: det avslutade elevärendet utan namn (eht_anonym.py, 2026-10-25).
                             # arende.omrade: vad ett klagomål gäller, för båda sorterna av klagomål (K11,
                             # docs/plan/2026-11-16_styrelsens_sidor.md). arende.allvar_omprovad: kränkningen visade sig
                             # vara allvarlig, upprepad eller av personal efter steget Dokumentera (JSON, eht.omprova_allvar,
                             # genomgång 2026-12-05, G3).
                             ("arende", ("anmalan_data TEXT", "oklara_namn TEXT", "handelse_id INTEGER", "allvar TEXT",
                                         "anonym TEXT", "anonymiserad_at TEXT", "omrade TEXT", "allvar_omprovad TEXT",
                                         "gallringsstopp_at TEXT", "gallringsstopp_av INTEGER",
                                         "gallringsstopp_typ TEXT", "gallringsstopp_skal TEXT",
                                         "ersatt_av INTEGER REFERENCES arende(id)",
                                         # En person har godkänt den anonyma kopian (eht_anonym.godkann, pass 03 punkt 34).
                                         "anonym_godkand_at TEXT", "anonym_godkand_av INTEGER")),
                             ("person", ("fornamn TEXT", "efternamn TEXT", "telefon TEXT",
                                         "skydd INTEGER NOT NULL DEFAULT 0", "kon TEXT", "enhet TEXT", "slutade_at TEXT")),
                             ("session", ("visa_som INTEGER REFERENCES anvandare(id)", "aktiv_roll TEXT", "utgar_at TEXT")),
                             ("inlogg_steg2", ("kom_ihag INTEGER NOT NULL DEFAULT 0", "lita_pa INTEGER NOT NULL DEFAULT 0")),
                             # Styrelsens uppföljning är klar (huvudman_ansvar.py, 2026-11-15).
                             ("huvudman_anmalan", ("avslutad_at TEXT", "avslutad_av INTEGER REFERENCES anvandare(id)")),
                             # Uppföljning med anmälaren (eht_komplettera.py, användaren 2026-10-26).
                             ("anmal_komplettering", ("sort TEXT NOT NULL DEFAULT 'KOMPLETTERING'", "planerad TEXT",
                                                      "paminnelse_fore_at TEXT", "paminnelse_efter_at TEXT"))):
        finns = [r[1] for r in conn.execute(f"PRAGMA table_info({tabell})")]
        for col in kolumner if finns else ():
            if col.split()[0] not in finns:
                conn.execute(f"ALTER TABLE {tabell} ADD COLUMN {col}")
    if conn.execute("PRAGMA table_info(arende_uppgift)").fetchone():
        conn.execute("CREATE INDEX IF NOT EXISTS idx_arende_uppgift_epost ON arende_uppgift(ansvarig_epost)")
    # del_roll fick värdet MED (användaren 2026-11-02, samma dag som kolumnen kom): SQLite ändrar inte en CHECK, så
    # kolumnen tas bort och läggs till igen med värdena kvar.
    sql = (conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'arende_deltagare'").fetchone() or [""])[0]
    if "'ANNAN'))" in (sql or "") and "'MED'" not in sql:
        varden = conn.execute("SELECT id, del_roll FROM arende_deltagare WHERE del_roll IS NOT NULL").fetchall()
        conn.execute("ALTER TABLE arende_deltagare DROP COLUMN del_roll")
        conn.execute("ALTER TABLE arende_deltagare ADD COLUMN del_roll TEXT CHECK(del_roll IN ('UTSATT','UTOVARE','ANNAN','MED'))")
        conn.executemany("UPDATE arende_deltagare SET del_roll = ? WHERE id = ?", [(r[1], r[0]) for r in varden])
    if conn.execute("PRAGMA table_info(arende_deltagare)").fetchone() and conn.execute("PRAGMA table_info(person)").fetchone():
        _utlosare_skolregister(conn, utan_klass_enhet, utan_slutade)
    beg_cols = [r[1] for r in conn.execute("PRAGMA table_info(begaran)")]
    if beg_cols:
        for col in ("kalla_handling_id INTEGER", "sokande TEXT", "lamnad_at TEXT",
                    "kontroll_notering TEXT", "sokord TEXT", "kommentar TEXT",
                    "ai_forslag_at TEXT", "ai_sokord TEXT", "ai_fel TEXT", "ai_sokplatser TEXT",
                    "tilldelad_id INTEGER REFERENCES anvandare(id)",
                    "svar_handling_id INTEGER", "svar_epost_at TEXT",
                    "svar_utkast TEXT", "ingar_av INTEGER REFERENCES anvandare(id)",
                    # Beslutsfattarens val för diarieutdraget: visa avsändare och mottagare i elevärenden (L1, 2026-11-15)
                    "utdrag_visa_parter INTEGER NOT NULL DEFAULT 0",
                    "sokning_intygad_av INTEGER REFERENCES anvandare(id)",
                    "sokning_intygad_at TEXT", "sokning_platser TEXT",
                    # Skickad tillbaka till Samla handlingar från prövningen, med skälet (användaren 2026-10-09)
                    "tillbaka_at TEXT", "tillbaka_av INTEGER", "tillbaka_skal TEXT",
                    # ombud och fullmakt (2026-10-06): ombudet är frivilligt, inget personnummer sparas
                    "ombud_namn TEXT", "ombud_foretrader TEXT", "fullmakt_handling_id INTEGER",
                    "fullmakt_kontrollerad_av INTEGER", "fullmakt_kontrollerad_at TEXT",
                    # säker leverans: adress, rekommenderat brev, mottagningsbevis och legitimation (2026-10-06)
                    "adress_kontrollerad_at TEXT", "leverans_skickad_at TEXT", "mottagningsbevis_at TEXT",
                    "mottagningsbevis_handling_id INTEGER", "legitimation_kontrollerad_av INTEGER",
                    "legitimation_kontrollerad_at TEXT", "postadress TEXT",
                    # GDPR: tiden förlängd med två månader (artikel 12.3), med skälet (användaren 2026-11-04)
                    "forlangd_at TEXT", "forlangd_av INTEGER", "forlangd_skal TEXT"):
            if col.split()[0] not in beg_cols:
                conn.execute(f"ALTER TABLE begaran ADD COLUMN {col}")
    # P1-EXT-07: myndighet/kommun, extern referens och åberopat lagstöd på begäran
    if beg_cols:
        for col in ("myndighet INTEGER NOT NULL DEFAULT 0", "extern_ref TEXT", "lagstod TEXT"):
            if col.split()[0] not in beg_cols:
                conn.execute(f"ALTER TABLE begaran ADD COLUMN {col}")
    # --- P2-EXT-06 (spår 8): begaran-kolumner för avgiftsnotering (spärrar aldrig utlämnande) ---
    if beg_cols:
        for col in ("avgift_betald_at TEXT", "avgift_betald_av INTEGER REFERENCES anvandare(id)"):
            if col.split()[0] not in beg_cols:
                conn.execute(f"ALTER TABLE begaran ADD COLUMN {col}")
    # överklagande: andra undantaget i 45 § FL och omprövning (2026-10-06), samt domstolens målnummer (P2-EXT-06)
    ov_cols = [r[1] for r in conn.execute("PRAGMA table_info(overklagande)")]
    if ov_cols:
        for col in ("kr_inkom INTEGER NOT NULL DEFAULT 0", "kr_inkom_at TEXT", "omprovning_pagar INTEGER NOT NULL DEFAULT 0",
                    "omprovning_beslut_id INTEGER", "omprovning_at TEXT", "forfallen_at TEXT",
                    "forfallen_handling_id INTEGER", "kr_ska_underrattas INTEGER NOT NULL DEFAULT 0",
                    "kr_underrattad_at TEXT", "malnummer TEXT"):
            if col.split()[0] not in ov_cols:
                conn.execute(f"ALTER TABLE overklagande ADD COLUMN {col}")
    # AI-stödets granskning av handlingar som en person lade till i en begäran (användaren 2026-10-09):
    # hör den till begäran (JA/NEJ/OSAKER), och finns känsliga uppgifter som behöver maskas.
    bh_cols = [r[1] for r in conn.execute("PRAGMA table_info(begaran_handling)")]
    if bh_cols:
        for col in ("ai_granskad_at TEXT", "ai_passar TEXT", "ai_kommentar TEXT"):
            if col.split()[0] not in bh_cols:
                conn.execute(f"ALTER TABLE begaran_handling ADD COLUMN {col}")
    # nya kolumner för användare
    anv_cols = [r[1] for r in conn.execute("PRAGMA table_info(anvandare)")]
    if anv_cols and "far_besluta" not in anv_cols:
        conn.execute("ALTER TABLE anvandare ADD COLUMN far_besluta INTEGER NOT NULL DEFAULT 0")
    if anv_cols and "guide" not in anv_cols:
        conn.execute("ALTER TABLE anvandare ADD COLUMN guide TEXT")  # PA, AV eller NULL (fråga)
    if anv_cols and "tema" not in anv_cols:
        conn.execute("ALTER TABLE anvandare ADD COLUMN tema TEXT")  # sparat tema eller NULL (standard)
    for kol, typ in (("epost_ny", "INTEGER NOT NULL DEFAULT 0"), ("epost_paminn", "INTEGER NOT NULL DEFAULT 0"),
                     ("epost_paminn_at", "TEXT"),
                     ("epost_vecka", "INTEGER NOT NULL DEFAULT 0"), ("epost_vecka_at", "TEXT"),
                     # E7 (2026-11-19): har personen själv valt, och vilka sorter (JSON-lista, tomt = alla).
                     ("epost_valt", "INTEGER NOT NULL DEFAULT 0"), ("epost_sorter", "TEXT")):  # e-post när något väntar (användaren 2026-10-24)
        if anv_cols and kol not in anv_cols:
            conn.execute(f"ALTER TABLE anvandare ADD COLUMN {kol} {typ}")
    if anv_cols and "tur_klar_at" not in anv_cols:
        conn.execute("ALTER TABLE anvandare ADD COLUMN tur_klar_at TEXT")  # rundturen klar eller avslutad (NULL: starta)
    if anv_cols and "dag1_dold" not in anv_cols:
        conn.execute("ALTER TABLE anvandare ADD COLUMN dag1_dold INTEGER NOT NULL DEFAULT 0")  # Dag 1-checklistan dold (P4-EXT-01)
    if anv_cols and "idag_visa_alla" not in anv_cols:
        conn.execute("ALTER TABLE anvandare ADD COLUMN idag_visa_alla INTEGER NOT NULL DEFAULT 0")  # Visa alla steg samtidigt på Idag (2026-12-21)
    if anv_cols and "rorelse" not in anv_cols:
        conn.execute("ALTER TABLE anvandare ADD COLUMN rorelse TEXT")  # PA, AV eller NULL (som temat säger)
    if anv_cols and "datumformat" not in anv_cols:
        conn.execute("ALTER TABLE anvandare ADD COLUMN datumformat TEXT")  # AUTO, ISO, EU_PUNKT, EU_SNED, US
    if anv_cols and "uppdrag" not in anv_cols:
        conn.execute("ALTER TABLE anvandare ADD COLUMN uppdrag TEXT")  # uppdraget i styrelsen (styrelsens rum S1)
    # AI-stödets säkerhet för ett förslag: GRON, GUL eller ROD, med skälen (önskemål från användaren 2026-09-30)
    hs_cols = [r[1] for r in conn.execute("PRAGMA table_info(handling)")]
    if hs_cols and "ai_sakerhet" not in hs_cols:
        conn.execute("ALTER TABLE handling ADD COLUMN ai_sakerhet TEXT")
        conn.execute("ALTER TABLE handling ADD COLUMN ai_sakerhet_skal TEXT")
    if anv_cols and "notiser_lasta_at" not in anv_cols:
        # När personen senast klickade Markera som lästa: rollens notiser före dess visas inte (2026-09-30)
        conn.execute("ALTER TABLE anvandare ADD COLUMN notiser_lasta_at TEXT")
    # makulerad felregistrering (2026-09-28)
    h_cols = [r[1] for r in conn.execute("PRAGMA table_info(handling)")]
    if h_cols and "makulerad_at" not in h_cols:
        conn.execute("ALTER TABLE handling ADD COLUMN makulerad_at TEXT")
        conn.execute("ALTER TABLE handling ADD COLUMN makulerad_orsak TEXT")
    # Larmet AI-stödet satte vid intaget (kränkning, hot, oro ...). Sparas på handlingen, så att godkännandet kan kräva
    # ett ställningstagande till sekretessen när AI:n har larmat (användaren 2026-11-09).
    if h_cols and "ai_larm" not in h_cols:
        conn.execute("ALTER TABLE handling ADD COLUMN ai_larm TEXT")
    # AI:ns sekretessförslag görs i AI:ns arbetstid (natten) eller direkt när någon ber om det (användaren 2026-10-08).
    # sekretess_ai_at: när AI:n föreslog sekretess (NULL = inte ännu). sekretess_ai_begard_at: någon bad om det nu.
    # Typ av handling ur informationshanteringsplanen: styr bevarandetiden (användaren 2026-10-18).
    if h_cols and "handlingstyp" not in h_cols:
        conn.execute("ALTER TABLE handling ADD COLUMN handlingstyp TEXT")
    # Inlämningsmappens beskrivning: vad som läggs i mappen, en ledtråd till AI-stödet (användaren 2026-10-19).
    if h_cols and "inlamning" not in h_cols:
        conn.execute("ALTER TABLE handling ADD COLUMN inlamning TEXT")
    # Begränsad behandling (artikel 18 GDPR, användaren 2026-11-04): handlingen bevaras och kan begäras ut, men gallras
    # inte och används inte av AI-stödet så länge begränsningen gäller.
    # Gallringsstopp / legal hold (GS1, beslut av användaren 2026-12-08): stoppar gallring vid tvist, tillsyn m.m.
    # utan att dölja handlingen från sökning eller AI (till skillnad från GDPR art. 18 begransad_at).
    if h_cols and "gallringsstopp_at" not in h_cols:
        for col in ("gallringsstopp_at TEXT", "gallringsstopp_av INTEGER", "gallringsstopp_typ TEXT", "gallringsstopp_skal TEXT"):
            conn.execute(f"ALTER TABLE handling ADD COLUMN {col}")
    if h_cols and "begransad_at" not in h_cols:
        for col in ("begransad_at TEXT", "begransad_av INTEGER", "begransad_skal TEXT"):
            conn.execute(f"ALTER TABLE handling ADD COLUMN {col}")
    if h_cols and "sekretess_ai_at" not in h_cols:
        conn.execute("ALTER TABLE handling ADD COLUMN sekretess_ai_at TEXT")
        conn.execute("ALTER TABLE handling ADD COLUMN sekretess_ai_begard_at TEXT")
    # Vem på skolan som skrev en upprättad handling, till exempel en tjänsteanteckning (användaren 2026-10-10).
    # En upprättad handling har ingen avsändare: det här fältet visas i stället.
    if h_cols and "upprattad_av" not in h_cols:
        conn.execute("ALTER TABLE handling ADD COLUMN upprattad_av TEXT")
    # K5 (beslut av användaren 2026-12-06): 1 när en ogranskad handling redan har en ärvd/förvald process_kod
    # men ändå väntar på AI-klassning (handlingstyp, taggar, larm, ai_sakerhet).
    if h_cols and "ai_vantar" not in h_cols:
        conn.execute("ALTER TABLE handling ADD COLUMN ai_vantar INTEGER NOT NULL DEFAULT 0")
    # Dolda/borttagna taggar (TG2, 2026-12-03): aktiv = 0 döljer taggen i väljare och AI utan att radera historik
    # eller låta inbyggda taggar i taggar.json återuppstå vid omstart.
    tagg_cols = [r[1] for r in conn.execute("PRAGMA table_info(tagg)")]
    if tagg_cols and "aktiv" not in tagg_cols:
        conn.execute("ALTER TABLE tagg ADD COLUMN aktiv INTEGER NOT NULL DEFAULT 1")
    # När AI-stödets förslag godkändes automatiskt (inställningen auto_godkann, användaren 2026-10-22). NULL: en människa
    # godkände, eller handlingen är inte godkänd. En automatiskt godkänd handling syns inte i det öppna diariet.
    if h_cols and "auto_godkand_at" not in h_cols:
        conn.execute("ALTER TABLE handling ADD COLUMN auto_godkand_at TEXT")
    # AI-stödet tror att handlingen är en begäran (TF eller GDPR) och Godkänna automatiskt är av: förslaget väntar på
    # registratorn (docs/plan/2026-12-11_ai_begaran_vantar_pa_registratorn.md). NULL: inget förslag.
    if h_cols and "ai_begaran" not in h_cols:
        conn.execute("ALTER TABLE handling ADD COLUMN ai_begaran TEXT")
    # En person har kontrollerat filerna som det öppna diariet visar (bladdra.publik_summa; säkerhetsgranskningen
    # pass 03, punkt 10). publik_godkand: kontrollsumman för det som godkändes. Ändras något, gäller godkännandet inte.
    # publik_nej: kontrollsumman för det som registratorn har valt att inte visa (användaren 2026-12-23), på samma sätt.
    for col in ("publik_godkand TEXT", "publik_godkand_av INTEGER", "publik_godkand_at TEXT",
                "publik_nej TEXT", "publik_nej_av INTEGER", "publik_nej_at TEXT"):
        if h_cols and col.split()[0] not in h_cols:
            conn.execute(f"ALTER TABLE handling ADD COLUMN {col}")
    # Riktningen heter INKOMMEN; anmälan på webben skrev INKOMMANDE till 2026-11-02.
    if h_cols:
        conn.execute("UPDATE handling SET riktning = 'INKOMMEN' WHERE riktning = 'INKOMMANDE'")
        # Städa JSON-null-skräp som språkmodellen ibland skrivit i strängfält (t.ex. ':null' på 2026-0021-00108, ':null,' på 2026-00073).
        for col in ("avsandare", "mottagare", "upprattad_av"):
            if col in h_cols:
                conn.execute(
                    f"UPDATE handling SET {col} = NULL "
                    f"WHERE COALESCE({col}, '') != '' "
                    f"AND LOWER(TRIM({col}, ' :,\"''[]{{}};.' || CHAR(9) || CHAR(10) || CHAR(13))) "
                    f"IN ('', 'null', 'none', 'nil', 'undefined')"
                )
    # nya kolumner för maskning
    mask_cols = [r[1] for r in conn.execute("PRAGMA table_info(maskning)")]
    if mask_cols and "skapad_av" not in mask_cols:
        conn.execute("ALTER TABLE maskning ADD COLUMN skapad_av TEXT")
    # Allmänhetens version: rutor som görs när handlingen klassas, inte för en begäran
    # (docs/plan/2026-12-23_oppet_diarium_maskning.md, ÖD3).
    if mask_cols and "publik" not in mask_cols:
        conn.execute("ALTER TABLE maskning ADD COLUMN publik INTEGER NOT NULL DEFAULT 0")
    # nya kolumner för notis
    notis_cols = [r[1] for r in conn.execute("PRAGMA table_info(notis)")]
    if notis_cols and "anvandare_id" not in notis_cols:
        conn.execute("ALTER TABLE notis ADD COLUMN anvandare_id INTEGER")
    bh_cols = [r[1] for r in conn.execute("PRAGMA table_info(begaran_handling)")]
    if bh_cols:
        for col in ("kalla TEXT NOT NULL DEFAULT 'AI'", "skal TEXT", "tillagd_av TEXT", "tillagd_at TEXT"):
            if col.split()[0] not in bh_cols:
                conn.execute(f"ALTER TABLE begaran_handling ADD COLUMN {col}")
    # beslut om återkallelse av delegation (2026-10-05)
    d_cols = [r[1] for r in conn.execute("PRAGMA table_info(delegation)")]
    if d_cols and "typ" not in d_cols:
        conn.execute("ALTER TABLE delegation ADD COLUMN typ TEXT NOT NULL DEFAULT 'DELEGATION'")
    # utkast som tas bort av diariet när ett nytt beslut registreras (2026-10-05)
    if d_cols and "ersatt_i_arende" not in d_cols:
        conn.execute("ALTER TABLE delegation ADD COLUMN borttagen_at TEXT")
        conn.execute("ALTER TABLE delegation ADD COLUMN ersatt_i_arende TEXT")
    # inloggning med e-post + lösenord (användarens regelverk 2026-10-12).
    # passkeys kolumnen togs bort ur schemat – den lästes av ingenting; äldre databaser behåller den.
    for col in ("losen_hash TEXT", "aterhall_epost TEXT", "epost_verifierad_at TEXT",
                "aterhall_verifierad_at TEXT", "aktiverad_at TEXT", "forsta_inlogg_utan_kod_till TEXT",
                # forsta_inlogg_hash: genvägen gäller bara i webbläsaren som klickade på länken (konto_spec, 2026-11-18).
                # farg_topp (v2026.11.18.2) togs bort med den färgade toppen; databaser som fick den behåller den.
                "forsta_inlogg_hash TEXT",
                # P2-EXT-01: semesterläge och ställföreträdare
                "franvarande_till TEXT", "ersattare_id INTEGER REFERENCES anvandare(id)"):
        if anv_cols and col.split()[0] not in anv_cols:
            conn.execute(f"ALTER TABLE anvandare ADD COLUMN {col}")
    # Lämna in (2026-11-19): hur filen kom till skolan och när, som i Skapa → Filer. Tabellen fick dem efter v2026.11.19.2.
    li_cols = [r[1] for r in conn.execute("PRAGMA table_info(inlamning)")]
    # E4 och E5 (docs/plan/2026-11-19_en_sida_samtal_notiser.md): skyddsnätet och samtalet.
    for col in ("kanal TEXT", "datum TEXT", "ai_elev INTEGER NOT NULL DEFAULT 0", "samtal_id INTEGER"):
        if li_cols and col.split()[0] not in li_cols:
            conn.execute(f"ALTER TABLE inlamning ADD COLUMN {col}")
    # Noteringen i AI-stödets förslag för en tjänstebegäran (TJ26, 2026-11-20). Tabellen fick den efter v2026.11.20.5.
    tja_cols = [r[1] for r in conn.execute("PRAGMA table_info(tjanstebegaran_ai)")]
    if tja_cols and "notering" not in tja_cols:
        conn.execute("ALTER TABLE tjanstebegaran_ai ADD COLUMN notering TEXT")
    # AI-stödets kommentar och förslag om nej (TJ28, TJ29, 2026-11-21).
    for col in ("kommentar TEXT", "avsla INTEGER NOT NULL DEFAULT 0"):
        if tja_cols and col.split()[0] not in tja_cols:
            conn.execute(f"ALTER TABLE tjanstebegaran_ai ADD COLUMN {col}")
    # Styrelsens val i ett styrdokument med flera möjliga beslut (styrdokument.valen, 2026-12-10).
    sd_cols = [r[1] for r in conn.execute("PRAGMA table_info(styrdokument)")]
    if sd_cols and "val" not in sd_cols:
        conn.execute("ALTER TABLE styrdokument ADD COLUMN val TEXT")
    for col in ("version_nr INTEGER", "server_signatur TEXT",
                "beslut_handling_id INTEGER", "beslut_arende_id INTEGER", "beslut_paragraf TEXT"):
        if sd_cols and col.split()[0] not in sd_cols:
            conn.execute(f"ALTER TABLE styrdokument ADD COLUMN {col}")
    if sd_cols:
        conn.execute("CREATE INDEX IF NOT EXISTS idx_styrdokument_nyckel ON styrdokument(nyckel, status, id)")
    if conn.execute("PRAGMA table_info(beslut)").fetchone():
        conn.execute("CREATE INDEX IF NOT EXISTS idx_beslut_arende ON beslut(arende_id)")
    # Hämtlänkens kod sparas som sha256 (säkerhetsgranskningen pass 03, punkt 95). Äldre länkar räknas om en gång och
    # fungerar som förut.
    if conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'utlamning_lank'").fetchone():
        for lid, kod in conn.execute("SELECT id, token FROM utlamning_lank WHERE length(token) != 64").fetchall():
            conn.execute("UPDATE utlamning_lank SET token = ? WHERE id = ?", (hashlib.sha256(kod.encode()).hexdigest(), lid))


def _roll_sysadmin(conn):
    """Rollerna SYSADMIN (systemadmin, 2026-10-03), EHT (elevhälsoteamet, 2026-10-21) och HUVUDMAN (2026-10-25). Äldre databaser har en
    CHECK utan dem: bygg om tabellen anvandare (SQLite kan inte ändra en CHECK). Saknades SYSADMIN blir den första
    aktiva registratorn systemadmin, så att någon kan sköta användarna och säkerhetskopiorna. Det loggas."""
    rad = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'anvandare'").fetchone()
    if not rad or all(f"'{r}'" in rad[0] for r in ("SYSADMIN", "EHT", "HUVUDMAN")):
        return
    utan_sysadmin = "'SYSADMIN'" not in rad[0]
    import re
    ny = re.sub(r"CHECK\s*\(\s*roll IN \([^)]*\)\s*\)",
                "CHECK(roll IN ('SYSADMIN','ADMIN','BESLUTSFATTARE','REVISOR','EHT','HUVUDMAN'))", rad[0], count=1)
    ny = re.sub(r"^CREATE TABLE (IF NOT EXISTS )?\"?anvandare\"?", "CREATE TABLE anvandare_ny", ny, count=1)
    kol = ", ".join(r[1] for r in conn.execute("PRAGMA table_info(anvandare)"))
    conn.commit()
    conn.execute("PRAGMA foreign_keys=OFF")  # gäller bara utanför en transaktion
    try:
        with conn:
            conn.execute(ny)
            conn.execute(f"INSERT INTO anvandare_ny ({kol}) SELECT {kol} FROM anvandare")
            conn.execute("DROP TABLE anvandare")
            conn.execute("ALTER TABLE anvandare_ny RENAME TO anvandare")
            forsta = conn.execute("SELECT MIN(id) FROM anvandare WHERE roll = 'ADMIN' AND aktiv = 1").fetchone()[0]
            if utan_sysadmin and forsta and conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'audit_logg'").fetchone():
                conn.execute("UPDATE anvandare SET roll = 'SYSADMIN' WHERE id = ?", (forsta,))
                logg(conn, "SYSTEM", "UPDATE", "anvandare", forsta, fore=json.dumps({"roll": "ADMIN"}),
                     efter=json.dumps({"roll": "SYSADMIN"}), orsak="Ny roll systemadmin (uppgradering)")
            if conn.execute("PRAGMA foreign_key_check").fetchall():
                raise sqlite3.IntegrityError("anvandare: främmande nycklar stämmer inte efter ombyggnaden")
    finally:
        conn.execute("PRAGMA foreign_keys=ON")


def _handling_lopnr(conn):
    """Ge varje handling ett löpnummer: triggern för nya, och en gång för äldre handlingar i id-ordning."""
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_handling_lopnr ON handling(CAST(substr(lopnr, 6) AS INTEGER)) "
                 "WHERE lopnr IS NOT NULL")
    conn.execute("""
        CREATE TRIGGER IF NOT EXISTS tg_handling_lopnr
        AFTER INSERT ON handling
        FOR EACH ROW WHEN NEW.lopnr IS NULL
        BEGIN
            UPDATE handling SET lopnr = strftime('%Y', 'now', 'localtime') || '-' || printf('%05d',
                COALESCE((SELECT MAX(CAST(substr(lopnr, 6) AS INTEGER)) FROM handling WHERE lopnr IS NOT NULL), 0) + 1)
            WHERE id = NEW.id;
        END;
    """)
    utan = conn.execute("SELECT id, COALESCE(inkom_at, upprattad_at) FROM handling WHERE lopnr IS NULL ORDER BY id").fetchall()
    if not utan:
        return
    nasta = conn.execute("SELECT COALESCE(MAX(CAST(substr(lopnr, 6) AS INTEGER)), 0) FROM handling "
                         "WHERE lopnr IS NOT NULL").fetchone()[0]
    # Registreringsåret: när handlingen lades in i diariet (audit_logg), annars handlingens datum.
    inlagd = dict(conn.execute("SELECT rad_id, MIN(ts) FROM audit_logg WHERE tabell = 'handling' AND atgard = 'INSERT' "
                               "GROUP BY rad_id").fetchall())
    i_ar = conn.execute("SELECT strftime('%Y', 'now', 'localtime')").fetchone()[0]
    for hid, datum in utan:
        ar = (inlagd.get(str(hid)) or datum or "")[:4]
        nasta += 1
        conn.execute("UPDATE handling SET lopnr = ? WHERE id = ?",
                     (f"{ar if ar.isdecimal() and len(ar) == 4 else i_ar}-{nasta:05d}", hid))


def init_db(conn):
    """Skapa schema, triggers och seeda process-tabellen."""
    # Äldre databaser saknar tagg.slug; lägg till kolumnen innan SCHEMA skapar index på den.
    cols = [r[1] for r in conn.execute("PRAGMA table_info(tagg)")]
    if cols and "slug" not in cols:
        conn.execute("ALTER TABLE tagg ADD COLUMN slug TEXT")
    _nya_kolumner(conn)
    conn.executescript(SCHEMA)
    # En ny databas får tabellerna från SCHEMA. Lägg till kolumnerna som bara finns i migreringen.
    _nya_kolumner(conn)
    _roll_sysadmin(conn)
    # Uppgifter från mallarna som skapades innan uppgifterna fick formulär (2026-10-21): koppla dem till sitt formulär.
    from .service import UPPGIFTSMALLAR
    with conn:
        conn.executemany("UPDATE arende_uppgift SET mall = ? WHERE mall IS NULL AND text = ?",
                         [(m[2], m[0]) for steg in UPPGIFTSMALLAR.values() for m in steg])
        # Steget hette Informera rektorn till 2026-10-24, men det skickar inget till rektorn; rektorn får en notis bara
        # när lagen kräver det (användaren 2026-10-25). Äldre ärenden får stegets nya namn.
        conn.execute("UPDATE arende_uppgift SET text = 'Dokumentera vad som hände' WHERE mall = 'INFORMERA_REKTOR' "
                     "AND text <> 'Dokumentera vad som hände'")
    # Ett mejl blir en handling, också när två vakter läser samma mejl samtidigt (slutgranskningen 2026-10-17).
    # En äldre databas kan redan ha dubbletter; då står de kvar och indexet väntar.
    try:
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_handling_kalla_ref ON handling(kalla_ref) "
                     "WHERE kalla_ref IS NOT NULL")
    except sqlite3.IntegrityError:
        pass
    # En process utan bevarandetid bevaras för alltid. Tidigare fick sådana handlingar sju år vid en omräkning
    # (slutgranskningen 2026-10-17): ta bort det felaktiga gallringsdatumet, en gång.
    if not conn.execute("SELECT 1 FROM installning WHERE nyckel = 'bevaras_alltid_rattat'").fetchone():
        with conn:
            conn.execute("UPDATE handling SET bevaras_till = NULL WHERE gallrad_at IS NULL AND bevaras_till IS NOT NULL "
                         "AND process_kod IN (SELECT kod FROM process WHERE bevarandetid_ar IS NULL)")
            conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('bevaras_alltid_rattat', '1')")
    # Avgifter för kopior: statens avgifter (avgiftsförordningen 1992:191 15–16 §§) från början, när skolan inte har
    # satt några (användaren 2026-10-23: "som standard, sätt alltid kommun/stats avgifter"). En gång: tömmer
    # systemadministratören fälten efteråt tas ingen avgift ut.
    if not conn.execute("SELECT 1 FROM installning WHERE nyckel = 'avgift_standard_satt'").fetchone():
        from .service import STATENS_AVGIFTER
        satta = conn.execute("SELECT COUNT(*) FROM installning WHERE nyckel IN ('avgift_fri_sidor', 'avgift_grund_kr', "
                             "'avgift_kopia_kr_per_sida') AND COALESCE(varde, '') <> ''").fetchone()[0]
        with conn:
            if not satta:
                conn.executemany("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES (?, ?)", STATENS_AVGIFTER.items())
            conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('avgift_standard_satt', '1')")
    # Handlingar i elevärenden från före 2026-11-02 saknar elevärendets sekretess (OSL 23 kap. 2 § andra stycket).
    # Ge dem den en gång, loggat som SYSTEM, utom där en människa har bestämt markeringen (analysen 2026-11-02, 1.1).
    if not conn.execute("SELECT 1 FROM installning WHERE nyckel = 'elevarende_sekretess_satt'").fetchone():
        from .service import ELEVARENDE_TYPER, sekretess_golv
        with conn:
            typer = list(ELEVARENDE_TYPER)
            for (hid,) in conn.execute(
                    f"SELECT h.id FROM handling h JOIN arende a ON a.id = h.arende_id WHERE a.typ IN ({','.join('?' * len(typer))}) "
                    "AND h.gallrad_at IS NULL ORDER BY h.id", typer).fetchall():
                sekretess_golv(conn, hid)
            conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('elevarende_sekretess_satt', '1')")
    # Klagomål och olycka/tillbud är diariets ärenden sedan 2026-11-03 (användaren). Den i elevhälsan som redan arbetade
    # i ett öppet sådant ärende (ansvarig eller med en uppgift) bjuds in, så att hen inte tappar ärendet. En gång.
    if not conn.execute("SELECT 1 FROM installning WHERE nyckel = 'klagomal_olycka_ut'").fetchone():
        with conn:
            from datetime import datetime, timezone
            nu = datetime.now(timezone.utc).isoformat(timespec="seconds")
            for aid, uid in conn.execute(
                    "SELECT DISTINCT a.id, u.id FROM arende a JOIN anvandare u ON u.roll = 'EHT' AND u.aktiv = 1 "
                    "AND (u.id = a.tilldelad_id OR u.id IN (SELECT ansvarig FROM arende_uppgift WHERE arende_id = a.id)) "
                    "WHERE a.typ IN ('KLAGOMAL', 'OLYCKA') AND a.status = 'OPPEN' ORDER BY a.id, u.id").fetchall():
                conn.execute("INSERT OR IGNORE INTO arende_inbjudan (arende_id, anvandare_id, inbjuden_at) VALUES (?, ?, ?)",
                             (aid, uid, nu))
                logg(conn, "SYSTEM", "CREATE", "arende_inbjudan", f"{aid}:{uid}", efter=json.dumps({"arende_id": aid,
                     "anvandare_id": uid}), orsak="Klagomål och olyckor sköts i diariet; elevhälsan behåller ärendet")
            conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('klagomal_olycka_ut', '1')")
    # Klagomålets tvättade kopia för huvudmannen (2026-11-12).
    kl_cols = [r[1] for r in conn.execute("PRAGMA table_info(klagomal)")]
    # beslut_handling_id och atgard_bedomd_at: styrelsens beslut som handling, och styrelsens bedömning av åtgärden (2026-11-15).
    for kol, sql in (("anonym", "TEXT"), ("anonym_at", "TEXT"), ("underlag_anonymt", "INTEGER NOT NULL DEFAULT 0"),
                     ("beslut_handling_id", "INTEGER REFERENCES handling(id)"), ("atgard_bedomd_at", "TEXT"),
                     # K1–K4 (2026-11-15 kväll): yttrandet, återrapporten och hur beslutet fattades.
                     ("yttrande_text", "TEXT"), ("atgard_text", "TEXT"), ("atgard_kommentar", "TEXT"),
                     ("atgard_senast", "TEXT"),
                     ("beslutsform", "TEXT CHECK(beslutsform IN ('SAMMANTRADE','DELEGATION'))"),
                     ("beslut_protokoll", "TEXT"), ("beslut_av", "INTEGER REFERENCES anvandare(id)"),
                     # D4 (2026-11-15): datumet som registratorn satte för hand.
                     ("inkom_satt_av", "INTEGER REFERENCES anvandare(id)"),
                     # Muntligt yttrande (beslut av användaren 2026-12-15).
                     ("yttrande_muntligt", "INTEGER NOT NULL DEFAULT 0"),
                     ("yttrande_antecknat_av", "INTEGER REFERENCES anvandare(id)"),
                     # Skriftligt besked till klaganden (beslut av användaren 2026-12-16).
                     ("besked_text", "TEXT"),
                     ("besked_satt", "TEXT")):
        if kl_cols and kol not in kl_cols:
            conn.execute(f"ALTER TABLE klagomal ADD COLUMN {kol} {sql}")
    # Alias för huvudmannen (2026-11-12): de som redan är deltagare i ett ärende får sitt alias här, i den ordning de
    # lades in. Nya deltagare får det av utlösarna i schemat.
    utan_alias = conn.execute(
        "SELECT d.person_id, p.typ FROM arende_deltagare d JOIN person p ON p.id = d.person_id "
        "WHERE d.person_id NOT IN (SELECT person_id FROM huvudman_alias) GROUP BY d.person_id ORDER BY MIN(d.id)").fetchall()
    if utan_alias:
        with conn:
            for pid, typ in utan_alias:
                conn.execute("INSERT OR IGNORE INTO huvudman_alias (person_id, typ, nr) VALUES (?, ?, "
                             "(SELECT COALESCE(MAX(nr), 0) + 1 FROM huvudman_alias WHERE typ = ?))", (pid, typ, typ))
    # Klagomål som skapades innan klagomålsprocessen fanns får sin rad här. Förut skapades den när någon öppnade
    # ärendesidan, så att också en revisor som bara tittade skrev i databasen (granskningen 2026-11-11, F12).
    saknar = conn.execute("SELECT id, oppnad_at FROM arende WHERE typ = 'KLAGOMAL' AND id NOT IN "
                          "(SELECT arende_id FROM klagomal)").fetchall()
    if saknar:
        with conn:
            for aid, oppnad in saknar:
                conn.execute("INSERT INTO klagomal (arende_id, inkom_at, skapad_at) VALUES (?, ?, ?)", (aid, oppnad, oppnad))
                logg(conn, "SYSTEM", "CREATE", "klagomal", aid, orsak="Klagomålet fick sin process (äldre ärende)")
    # Migrera gamla FORSLAG_KLART till NY (överlämningen är borttagen).
    conn.execute("UPDATE begaran SET status = 'NY' WHERE status = 'FORSLAG_KLART'")
    # FTS v2: dokumentets text följer med även efter klassning (äldre versioner tappade den).
    v = conn.execute("SELECT varde FROM installning WHERE nyckel = 'fts_version'").fetchone()
    if not v or v[0] != "2":
        from .intake import handling_text
        with conn:
            conn.execute("DELETE FROM fts_handling")
            for h in conn.execute("SELECT id, beskrivning FROM handling WHERE gallrad_at IS NULL").fetchall():
                conn.execute("INSERT INTO fts_handling(rowid, beskrivning, extraherad_text) VALUES (?, ?, ?)",
                             (h[0], h[1] or "", handling_text(conn, h[0])))
            conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('fts_version', '2')")

    # Seed process-tabellen från IHP
    from .katalog import IHP, ladda_taggar
    for kod, info in IHP.items():
        conn.execute(
            "INSERT OR IGNORE INTO process (kod, namn, hantering, bevarandetid_ar) "
            "VALUES (?, ?, ?, ?)",
            (kod, info["namn"], info["hantering"], info["bevarandetid_ar"])
        )
    # Förtydligat standardnamn för 3.2 (K1, beslut av användaren 2026-12-06); rör inte egna namn.
    conn.execute(
        "UPDATE process SET namn = ? WHERE kod = '3.2' AND namn = 'Växande och lärande'",
        (IHP["3.2"]["namn"],),
    )
    # Migrera ev. historiska rader med den ogiltiga hårdkodade klagomålskoden '1.4' (K5, 2026-12-06).
    conn.execute(
        "UPDATE handling SET process_kod = NULL, ai_vantar = 1 WHERE process_kod = '1.4' AND granskad_av IS NULL"
    )
    conn.execute(
        "UPDATE handling SET process_kod = '3.2' WHERE process_kod = '1.4' AND granskad_av IS NOT NULL"
    )
    # K8 (beslut av användaren 2026-12-06): engångsmigrering som köar äldre ogranskade för-K5 portal-/webbhandlingar
    # utan AI-klassning eller mänsklig ändring (t.ex. hårdkodad 3.1 och handlingstyp NULL) så bakgrunds-AI:n klassar dem direkt.
    k8_done = conn.execute("SELECT varde FROM installning WHERE nyckel = 'k8_portal_ko_v1'").fetchone()
    if not k8_done:
        conn.execute(
            "UPDATE handling SET process_kod = NULL, ai_vantar = 1 "
            "WHERE granskad_av IS NULL AND gallrad_at IS NULL AND makulerad_at IS NULL "
            "AND kanal IN ('PERSONALPORTAL', 'WEBB') AND handlingstyp IS NULL "
            "AND NOT EXISTS ("
            "    SELECT 1 FROM audit_logg l WHERE l.tabell = 'handling' "
            "    AND l.rad_id = CAST(handling.id AS TEXT) AND l.atgard = 'UPDATE' "
            "    AND (l.aktor_typ = 'ANVANDARE' OR (l.aktor_typ = 'AI' AND l.efter LIKE '%\"process\"%'))"
            ")"
        )
        conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('k8_portal_ko_v1', '1')")
    
    # Seed tagg-tabellen från taggar.json (slug är stabilt id; namn/facett/beskrivning följer filen)
    for tagg in ladda_taggar():
        conn.execute("UPDATE tagg SET slug = ? WHERE namn = ? AND slug IS NULL", (tagg["slug"], tagg["namn"]))
        conn.execute(
            "INSERT OR IGNORE INTO tagg (slug, namn, facett, beskrivning, godkand) VALUES (?, ?, ?, ?, 1)",
            (tagg["slug"], tagg["namn"], tagg["facett"], tagg["beskrivning"]),
        )
        conn.execute(
            "UPDATE tagg SET namn = ?, facett = ?, beskrivning = ? WHERE slug = ?",
            (tagg["namn"], tagg["facett"], tagg["beskrivning"], tagg["slug"]),
        )

    # Diarienummer för handlingar (användaren 2026-10-08). lopnr = "ÅÅÅÅ-NNNNN": registreringsåret och ett löpnummer
    # som aldrig börjar om och aldrig ändras. Det visade numret är ärendets nummer (eller ÅÅÅÅ-0000 för en handling
    # utan ärende) följt av löpnumret, till exempel 2026-0004-00017. Se service.diarienummer.
    _handling_lopnr(conn)

    skapa_skyddstriggers(conn)
    # Några vägar (delegationsbeslut, överklagande, dom) sparade användarens nummer i granskad_av i stället för namnet.
    # Byt numret mot namnet (användaren 2026-10-11: "Granskad: Ja 1").
    conn.execute("UPDATE handling SET granskad_av = (SELECT a.namn FROM anvandare a WHERE CAST(a.id AS TEXT) = handling.granskad_av) "
                 "WHERE granskad_av GLOB '[0-9]*' AND EXISTS (SELECT 1 FROM anvandare a WHERE CAST(a.id AS TEXT) = handling.granskad_av)")

    conn.commit()


def skapa_skyddstriggers(conn):
    """Skapa append-only-triggarna för audit_logg och fil (anropas av init_db och ovningslage.nollstall_ovningslage)."""
    # Trigger: förbjuda UPDATE på audit_logg
    conn.execute("""
        CREATE TRIGGER IF NOT EXISTS tg_audit_no_update
        BEFORE UPDATE ON audit_logg
        BEGIN
            SELECT RAISE(ABORT, 'audit_logg är append-only');
        END;
    """)
    # Trigger: förbjuda DELETE på audit_logg
    conn.execute("""
        CREATE TRIGGER IF NOT EXISTS tg_audit_no_delete
        BEFORE DELETE ON audit_logg
        BEGIN
            SELECT RAISE(ABORT, 'audit_logg är append-only');
        END;
    """)

    # Trigger: förbjuda DELETE på fil
    conn.execute("""
        CREATE TRIGGER IF NOT EXISTS tg_fil_no_delete
        BEFORE DELETE ON fil
        BEGIN
            SELECT RAISE(ABORT, 'fil är append-only');
        END;
    """)

    # Trigger: fil UPDATE tillåten endast vid gallring (NULL:ing av personuppgifter)
    conn.execute("""
        CREATE TRIGGER IF NOT EXISTS tg_fil_no_update
        BEFORE UPDATE ON fil
        FOR EACH ROW
        WHEN NOT (
            NEW.sha256 IS OLD.sha256 AND
            NEW.handling_id IS OLD.handling_id AND
            NEW.mime IS OLD.mime AND
            NEW.storlek IS OLD.storlek AND
            NEW.roll IS OLD.roll AND
            NEW.harledd_fran IS OLD.harledd_fran AND
            NEW.skapad_at IS OLD.skapad_at AND
            NEW.ocr_konfidens IS OLD.ocr_konfidens AND
            NEW.extraherad_text IS NULL AND
            NEW.ursprungsnamn IS NULL AND
            EXISTS (
                SELECT 1 FROM handling h
                WHERE h.id = OLD.handling_id AND h.gallrad_at IS NOT NULL
            )
        )
        BEGIN
            SELECT RAISE(ABORT, 'fil är append-only');
        END;
    """)


def get_last_hash(conn):
    """Hämta senaste hashen i kedjan."""
    row = conn.execute(
        "SELECT hash FROM audit_logg ORDER BY id DESC LIMIT 1"
    ).fetchone()
    return row[0] if row else None


HEMLIGA_INSTALLNINGAR = ("smtp_pass", "mcp_token", "mcp_token_extern", "google_nyckel", "brave_api_key", "filserver_losenord")


def logg(conn, aktor_typ, atgard, tabell=None, rad_id=None,
         fore=None, efter=None, orsak=None, kanal=None,
         aktor_id=None, modell=None, manual_version=None):
    """Lägg till en rad i audit_logg med hashkedja. Ingen commit (kallelsen ansvarar)."""
    som = VISA_SOM_AV.get()
    if som and aktor_typ in ("ANVANDARE", "GRANSKNING"):  # GRANSKNING: filen som lästes (säkerhetsgranskningen pass 03)
        # Systemadministratören ser Autodiarium som en annan användare: det är hen som läser (auth.visa_som_grind).
        aktor_id = str(som)
        kanal = "visa som" + (f", {kanal}" if kanal else "")
    if tabell == "installning" and str(rad_id) in HEMLIGA_INSTALLNINGAR:
        # Hemliga värden skrivs aldrig i loggen. Revisorn kan exportera loggen (slutgranskningen 2026-10-17).
        fore = "satt" if fore else fore
        efter = "satt" if efter else efter
    # Lås för skrivning innan den sista hashen läses. Annars kan en annan tjänst skriva en rad emellan, och kedjan delar
    # sig (granskningen pa2, 2026-12-10). En öppen transaktion har redan skrivit och har därför redan låset.
    if not conn.in_transaction:
        conn.execute("BEGIN IMMEDIATE")
    prev = get_last_hash(conn)
    rad = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "aktor_typ": aktor_typ,
        "aktor_id": aktor_id,
        "kanal": kanal,
        "atgard": atgard,
        "tabell": tabell,
        "rad_id": str(rad_id) if rad_id is not None else None,
        "fore": fore,
        "efter": efter,
        "orsak": orsak,
        "modell": modell,
        "manual_version": manual_version,
        "prev_hash": prev,
    }
    # Hash beräknas på raden + prev_hash
    payload = json.dumps(rad, sort_keys=True, ensure_ascii=False)
    h = hashlib.sha256(((prev or "") + payload).encode("utf-8")).hexdigest()
    rad["hash"] = h
    conn.execute("""
        INSERT INTO audit_logg (ts, aktor_typ, aktor_id, kanal, atgard,
            tabell, rad_id, fore, efter, orsak, modell, manual_version,
            prev_hash, hash)
        VALUES (:ts, :aktor_typ, :aktor_id, :kanal, :atgard, :tabell,
            :rad_id, :fore, :efter, :orsak, :modell, :manual_version,
            :prev_hash, :hash)
    """, rad)
    return rad


def logg_las(conn, tabell, rad_id, user, kanal="WEBB", efter=None, dedup_sek=60):
    """Logga en läsning (READ) i audit_logg utan personnamn (AL1–AL4, GDPR art. 32).

    dedup_sek > 0 undviker dubblettrader inom ett kort fönster (t.ex. flersidig PDF-förhandsvisning eller HX-Refresh)."""
    if not user or user.get("id") is None:
        return None
    som = VISA_SOM_AV.get()
    eff_aktor = str(som) if som else str(user["id"])
    eff_kanal = ("visa som" + (f", {kanal}" if kanal else "")) if som else kanal
    if dedup_sek > 0:
        grans = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - dedup_sek))
        if conn.execute(
            "SELECT 1 FROM audit_logg WHERE tabell = ? AND rad_id = ? AND atgard = 'READ' "
            "AND aktor_typ = 'ANVANDARE' AND aktor_id = ? AND COALESCE(kanal, '') = COALESCE(?, '') "
            "AND ts >= ? LIMIT 1",
            (tabell, str(rad_id), eff_aktor, eff_kanal, grans),
        ).fetchone():
            return None
    with conn:
        return logg(conn, "ANVANDARE", "READ", tabell, rad_id, kanal=kanal, aktor_id=str(user["id"]), efter=efter)


def _utlosare_skolregister(conn, fyll_klass, fyll_slutade):
    """Klassen i ett ärende och dagen en person slutade, satta av databasen: raderna skrivs från många ställen."""
    klass = ("UPDATE arende_deltagare SET enhet = COALESCE(enhet, (SELECT klass FROM person WHERE id = person_id)), "
             "klass_enhet = (SELECT enhet FROM person WHERE id = person_id) WHERE ")
    nar = "WHEN NEW.person_id IS NOT NULL AND NEW.roll = 'ELEV'"
    conn.execute(f"CREATE TRIGGER IF NOT EXISTS deltagare_klass_ny AFTER INSERT ON arende_deltagare {nar} "
                 f"BEGIN {klass} id = NEW.id; END")
    conn.execute(f"CREATE TRIGGER IF NOT EXISTS deltagare_klass_kopplad AFTER UPDATE OF person_id ON arende_deltagare "
                 f"{nar} AND NEW.person_id IS NOT OLD.person_id BEGIN {klass} id = NEW.id; END")
    for namn, handelse in (("ny", "INSERT"), ("andrad", "UPDATE OF aktiv")):
        conn.execute(f"CREATE TRIGGER IF NOT EXISTS person_slutade_{namn} AFTER {handelse} ON person "
                     "WHEN (NEW.aktiv = 0) = (NEW.slutade_at IS NULL) BEGIN UPDATE person SET slutade_at = "
                     "CASE WHEN NEW.aktiv = 0 THEN date('now') END WHERE id = NEW.id; END")
    if fyll_klass or fyll_slutade:
        with conn:
            if fyll_klass:
                conn.execute(klass + "roll = 'ELEV' AND person_id IS NOT NULL")
            if fyll_slutade:  # dagen är inte känd: tiden räknas från i dag
                conn.execute("UPDATE person SET slutade_at = date('now') WHERE aktiv = 0")


def verifiera_kedja(conn):
    """Verifiera hashkedjan i audit_logg. Returnerar (ok, brott)."""
    prev = None
    brott = []
    # En fråga för alla rader (prestandagranskningen pa4: en fråga per rad förut).
    for row in conn.execute(
        "SELECT id, prev_hash, hash, ts, aktor_typ, aktor_id, kanal, atgard, tabell, rad_id, "
        "fore, efter, orsak, modell, manual_version FROM audit_logg ORDER BY id ASC"
    ):
        rid, stored_prev, stored_hash = row[0], row[1], row[2]
        full = tuple(row)[3:]
        rad = {
            "ts": full[0], "aktor_typ": full[1], "aktor_id": full[2],
            "kanal": full[3], "atgard": full[4], "tabell": full[5],
            "rad_id": full[6], "fore": full[7], "efter": full[8],
            "orsak": full[9], "modell": full[10], "manual_version": full[11],
            "prev_hash": stored_prev,
        }
        payload = json.dumps(rad, sort_keys=True, ensure_ascii=False)
        expected = hashlib.sha256(((stored_prev or "") + payload).encode("utf-8")).hexdigest()
        if stored_prev != prev:
            brott.append(f"rad {rid}: prev_hash mismatch")
        if expected != stored_hash:
            brott.append(f"rad {rid}: hash mismatch")
        prev = stored_hash
    return (len(brott) == 0, brott)
