"""Gate (senior): E-ARK-paket (FGS Paketstruktur 2.0 = E-ARK CSIP/SIP 2.1.0) med ärendeinformation enligt
FGS Ärendehantering 2.0 (= CITS ERMS 2.1.2). Nivå 2 i docs/research/standarder_export.md, beslut av användaren 2026-09-27.
Paketet valideras mot de officiella schemana som följer med i paketet (mappen schemas/)."""
import hashlib
import os
import re
import shutil
import sqlite3

import pytest

from test_ui_flows import env, rader  # noqa: F401

etree = pytest.importorskip("lxml.etree")
from lxml import isoschematron  # noqa: E402

FIX = os.path.join(os.path.dirname(__file__), "fixtures", "earkiv")
NS = {"m": "http://www.loc.gov/METS/", "x": "http://www.w3.org/1999/xlink",
      "csip": "https://DILCIS.eu/XML/METS/CSIPExtensionMETS", "e": "https://DILCIS.eu/XML/ERMS",
      "p": "http://www.loc.gov/premis/v3"}


def _validerare(paket, tmp_path):
    """Scheman från paketet, med importerna pekade på lokala filer (validering utan nät)."""
    d = tmp_path / "val"
    shutil.copytree(os.path.join(paket, "schemas"), d)
    shutil.copy(os.path.join(FIX, "xml.xsd"), d / "xml.xsd")
    m = (d / "mets.xsd").read_text(encoding="utf-8")
    (d / "mets.xsd").write_text(re.sub(r'schemaLocation="http://www.loc.gov/standards/xlink/xlink.xsd"',
                                       'schemaLocation="xlink.xsd"', m), encoding="utf-8")
    x = (d / "xlink.xsd").read_text(encoding="utf-8")
    (d / "xlink.xsd").write_text(re.sub(r'schemaLocation="http://www.w3.org/2001/(03/)?xml.xsd"',
                                        'schemaLocation="xml.xsd"', x), encoding="utf-8")
    (d / "alla.xsd").write_text("""<?xml version="1.0" encoding="UTF-8"?>
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema" targetNamespace="urn:test" elementFormDefault="qualified">
  <xs:import namespace="http://www.w3.org/1999/xlink" schemaLocation="xlink.xsd"/>
  <xs:import namespace="http://www.loc.gov/METS/" schemaLocation="mets.xsd"/>
  <xs:import namespace="https://DILCIS.eu/XML/METS/CSIPExtensionMETS" schemaLocation="DILCISExtensionMETS.xsd"/>
  <xs:import namespace="https://DILCIS.eu/XML/METS/SIPExtensionMETS" schemaLocation="DILCISExtensionSIPMETS.xsd"/>
</xs:schema>""", encoding="utf-8")

    def val(xml, xsd):
        s = etree.XMLSchema(etree.parse(str(d / xsd)))
        ok = s.validate(etree.parse(xml))
        assert ok, [str(e) for e in s.error_log][:5]
    return val, d


def _schematron(d):
    sch = (d / "erms.sch").read_text(encoding="utf-8").replace('queryBinding="xslt2"', 'queryBinding="xslt1"')
    return isoschematron.Schematron(etree.fromstring(sch.encode()))


def _sip(db, tmp_path, **kw):
    from diarium.earkiv import skapa_sip
    return skapa_sip(db, os.environ["DIARIUM_STORE"], str(tmp_path / "ut"), **kw)


@pytest.fixture(scope="module")
def _demo_sip(tmp_path_factory, seedmall):
    """Ett färdigbyggt oförändrat SIP-paket (inkl. PDF/A) delat mellan läsande verifieringstester (SP6)."""
    from seed_demo import seed_kopia
    rot = tmp_path_factory.mktemp("earkiv_sip")
    db = seed_kopia(str(rot / "db"), seedmall)
    paket = _sip(db, rot)
    return paket, db


def test_mallarna_i_testet_ar_giltiga(tmp_path):
    """Senior-kontroll av själva valideringen: exempelfilerna i tests/fixtures/earkiv är giltiga.
    De är mallar för hur paketets filer ska se ut."""
    falsk = tmp_path / "paket"
    shutil.copytree(os.path.join(os.path.dirname(__file__), "..", "src", "diarium", "content", "earkiv", "schemas"),
                    falsk / "schemas")
    val, d = _validerare(str(falsk), tmp_path)
    val(os.path.join(FIX, "METS_exempel.xml"), "alla.xsd")
    val(os.path.join(FIX, "ERMS_exempel.xml"), "ERMS.xsd")
    assert _schematron(d).validate(etree.parse(os.path.join(FIX, "ERMS_exempel.xml")))
    val(os.path.join(FIX, "premis_exempel.xml"), "premis-v3-0.xsd")
    val(os.path.join(FIX, "additionalPackageInfo_exempel.xml"), "SNAadditionalPackageInfo.xsd")


def test_paketet_ar_giltigt_mot_schemana(_demo_sip, tmp_path):
    paket, _ = _demo_sip
    val, d = _validerare(paket, tmp_path)
    val(os.path.join(paket, "METS.xml"), "alla.xsd")
    erms = os.path.join(paket, "representations", "rep_1", "data", "ERMS.xml")
    val(erms, "ERMS.xsd")
    st = _schematron(d)
    assert st.validate(etree.parse(erms)), st.error_log
    val(os.path.join(paket, "metadata", "preservation", "premis.xml"), "premis-v3-0.xsd")
    val(os.path.join(paket, "documentation", "additionalPackageInfo.xml"), "SNAadditionalPackageInfo.xsd")


def test_mets_listar_alla_filer_med_ratt_kontrollsumma(_demo_sip):
    paket, _ = _demo_sip
    mets = etree.parse(os.path.join(paket, "METS.xml")).getroot()
    assert mets.get("PROFILE") == "https://earksip.dilcis.eu/profile/E-ARK-SIP-v2-1-0.xml"
    assert mets.get("{%s}CONTENTINFORMATIONTYPE" % NS["csip"]) == "citserms_v2_1"
    assert mets.get("OBJID") == os.path.basename(paket)
    assert mets.find("m:metsHdr", NS).get("{%s}OAISPACKAGETYPE" % NS["csip"]) == "SIP"
    assert {g.get("USE") for g in mets.iterfind(".//m:fileGrp", NS)} == {"Documentation", "Schemas", "Representations"}
    sm = mets.find("m:structMap", NS)
    assert sm.get("TYPE") == "PHYSICAL" and sm.get("LABEL") == "CSIP"
    listade = {}
    for f in mets.iterfind(".//m:file", NS):
        href = f.find("m:FLocat", NS).get("{%s}href" % NS["x"])
        assert "\\" not in href and not href.startswith("/")
        listade[href] = f
    for md in mets.iterfind(".//m:mdRef", NS):
        listade[md.get("{%s}href" % NS["x"])] = md
    alla = set()
    for rot, _, filer in os.walk(paket):
        for n in filer:
            rel = os.path.relpath(os.path.join(rot, n), paket).replace(os.sep, "/")
            if rel != "METS.xml":
                alla.add(rel)
    assert set(listade) == alla
    for href, el in listade.items():
        data = open(os.path.join(paket, href), "rb").read()
        assert el.get("CHECKSUMTYPE") == "SHA-256"
        assert el.get("CHECKSUM").lower() == hashlib.sha256(data).hexdigest(), href
        assert int(el.get("SIZE")) == len(data), href


def test_erms_innehaller_arenden_och_handlingar(env, tmp_path):
    _, db = env
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    c.execute("UPDATE handling SET allman_status = 'EJ_ALLMAN' WHERE id = (SELECT MAX(id) FROM handling WHERE arende_id IS NULL)")
    c.commit()
    paket = _sip(db, tmp_path)
    erms = etree.parse(os.path.join(paket, "representations", "rep_1", "data", "ERMS.xml")).getroot()
    arenden = {a.findtext("e:objectId", namespaces=NS): a for a in erms.iterfind(".//e:aggregation[@aggregationType='caseFile']", NS)}
    assert set(arenden) == {r["arende_nr"] for r in c.execute("SELECT arende_nr FROM arende")}
    records = {r.get("systemIdentifier"): r for r in erms.iterfind(".//e:record", NS)}
    # Ändrat (2026-11-21, regel T2): handlingar med allman_status='FORE_2027' omfattas inte av offentlighetsprincipen
    # eller arkivlagen för enskilda huvudmän (SFS 2026:715) och ska inte levereras i E-ARK-paketet.
    hs = c.execute("SELECT * FROM handling WHERE COALESCE(allman_status, 'ALLMAN') NOT IN ('EJ_ALLMAN', 'FORE_2027')").fetchall()
    assert set(records) == {f"autodiarium:handling:{h['id']}" for h in hs}
    for h in hs:
        r = records[f"autodiarium:handling:{h['id']}"]
        # rätt ärende
        if h["arende_id"]:
            nr = c.execute("SELECT arende_nr FROM arende WHERE id = ?", (h["arende_id"],)).fetchone()[0]
            assert r.getparent() is arenden[nr]
        assert r.findtext("e:title", namespaces=NS) == (h["beskrivning"] or "")
        riktning = r.find("e:direction", NS).get("directionDefinition")
        assert riktning == ("incoming" if h["riktning"] == "INKOMMEN" else riktning)
        assert riktning in ("incoming", "outgoing", "internal_memo_without_follow-up")
        # sekretessen följer med som begränsning
        if h["sekretess_lagrum"]:
            regler = [x.findtext("e:regulation", namespaces=NS) for x in r.iterfind("e:restriction[@restrictionType='confidential']", NS)]
            import json
            assert regler == json.loads(h["sekretess_lagrum"])
        # varje originalfil finns i paketet och är samma fil (PDF-kopian för utlämning följer inte med)
        for f in c.execute("SELECT sha256 FROM fil WHERE handling_id = ? AND roll != 'PDF'", (h["id"],)):
            vag = [a.get("path") for a in r.iterfind(".//e:appendix", NS) if f[0] in a.get("path") and "/pdfa/" not in a.get("path")]
            assert len(vag) == 1, (h["id"], vag)
            data = open(os.path.join(paket, "representations", "rep_1", vag[0]), "rb").read()
            assert hashlib.sha256(data).hexdigest() == f[0]
    c.close()


def test_gallrad_handling_star_kvar_som_uppgift_utan_fil(env, tmp_path):
    _, db = env
    c = sqlite3.connect(db)
    hid = c.execute("SELECT MIN(id) FROM handling WHERE arende_id IS NOT NULL").fetchone()[0]
    c.execute("UPDATE handling SET gallrad_at = '2034-03-01T10:00:00+01:00', avsandare = NULL, mottagare = NULL WHERE id = ?", (hid,))
    c.commit()
    c.close()
    paket = _sip(db, tmp_path)
    erms = etree.parse(os.path.join(paket, "representations", "rep_1", "data", "ERMS.xml")).getroot()
    r = erms.find(f".//e:record[@systemIdentifier='autodiarium:handling:{hid}']", NS)
    assert r.find("e:status", NS).get("value") == "obliterated"
    assert r.find(".//e:date[@dateType='destroyed']", NS) is not None
    assert r.find(".//e:appendix", NS) is None


@pytest.mark.skipif(not shutil.which("gs"), reason="Ghostscript saknas")
def test_pdf_far_en_pdfa_bredvid_originalet(_demo_sip, tmp_path):
    paket, db = _demo_sip
    # Ändrat (2026-11-21, regel T2): FORE_2027 utesluts ur E-ARK-paketet (SFS 2026:715).
    antal_pdf = rader(db, "SELECT COUNT(DISTINCT f.sha256) FROM fil f JOIN handling h ON h.id = f.handling_id "
                          "WHERE f.mime = 'application/pdf' AND f.roll != 'PDF' "
                          "AND COALESCE(h.allman_status, 'ALLMAN') NOT IN ('EJ_ALLMAN', 'FORE_2027') AND h.gallrad_at IS NULL")
    assert antal_pdf > 0
    pdfa = os.path.join(paket, "representations", "rep_1", "data", "pdfa")
    filer = os.listdir(pdfa)
    assert len(filer) == antal_pdf
    for n in filer:
        data = open(os.path.join(pdfa, n), "rb").read()
        assert data.startswith(b"%PDF") and b"pdfaid" in data and b"OutputIntent" in data
    # Utan PDF/A: inga renderingar
    os.environ["DIARIUM_STORE"] = os.path.join(os.path.dirname(db), "obj")
    paket2 = _sip(db, tmp_path / "b", pdfa=False)
    assert not os.path.exists(os.path.join(paket2, "representations", "rep_1", "data", "pdfa"))


def test_urval_per_ar(env, tmp_path):
    _, db = env
    paket = _sip(db, tmp_path, ar=2027, pdfa=False)
    erms = etree.parse(os.path.join(paket, "representations", "rep_1", "data", "ERMS.xml")).getroot()
    ids = {int(r.get("systemIdentifier").rsplit(":", 1)[1]) for r in erms.iterfind(".//e:record", NS)}
    c = sqlite3.connect(db)
    vantat = {r[0] for r in c.execute("SELECT id FROM handling WHERE allman_status != 'EJ_ALLMAN' "
                                      "AND substr(COALESCE(inkom_at, upprattad_at), 1, 4) = '2027'")}
    c.close()
    assert ids == vantat and ids


def test_kontroll_upptacker_andring_och_paketet_loggas(env, tmp_path):
    _, db = env
    from diarium.earkiv import kontrollera_sip, main
    paket = _sip(db, tmp_path, pdfa=False)
    assert kontrollera_sip(paket)["ok"]
    assert rader(db, "SELECT COUNT(*) FROM audit_logg WHERE kanal = 'earkiv' AND atgard = 'EXPORT'") == 1
    assert main(["--kontrollera", paket]) == 0
    fil = os.path.join(paket, "representations", "rep_1", "data", "ERMS.xml")
    os.chmod(fil, 0o600)
    open(fil, "a").write("<!-- ändrad -->")
    res = kontrollera_sip(paket)
    assert not res["ok"] and any("ERMS.xml" in f for f in res["fel"])
    assert main(["--kontrollera", paket]) == 1
    assert main([str(tmp_path / "cli"), "--utan-pdfa"]) == 0
    assert len(os.listdir(tmp_path / "cli")) == 1


def _verktyg():
    from diarium.earkiv import _hitta_verktyg
    return _hitta_verktyg()


@pytest.mark.skipif(not shutil.which("java"), reason="Java saknas")
def test_officiella_validerare_godkanner_paketet(_demo_sip, monkeypatch):
    """E-ARK:s referensvaliderare (commons-ip, CSIP/SIP 2.1.0) och veraPDF (PDF/A-2b).
    Installerade 2026-09-27: /opt/commons-ip/commons-ip2-cli-2.12.0.jar och /opt/verapdf (1.30.2)."""
    jar, _, vera = _verktyg()
    if not jar:
        pytest.skip("commons-ip saknas")
    paket, _ = _demo_sip
    import diarium.earkiv as ea
    res = ea.officiell_validering(paket)
    assert res["eark"]["ok"], res["eark"]["fel"]
    # Valideraren räknar ett känt fel i sig själv (message/rfc822 saknas i dess MIME-lista). Inga andra fel.
    kanda = [v for v in res["eark"]["varningar"] if "känt fel i valideraren" in v]
    assert res["eark"]["sammanfattning"]["errors"] == len(kanda) <= 1
    if vera and shutil.which("gs"):
        assert res["pdfa"]["ok"] and len(res["pdfa"]["filer"]) > 0, res["pdfa"]
    # CLI-flaggan --officiell återanvänder just verifierat JVM-resultat på samma paket i stället för att starta Java två gånger.
    monkeypatch.setattr(ea, "officiell_validering", lambda p: res if p == paket else None)
    assert ea.main(["--kontrollera", paket, "--officiell"]) == 0
