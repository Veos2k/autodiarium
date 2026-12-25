"""Intake: mottag bytes/.eml -> filer + oklassificerad handling i inkorg."""
import email
import email.message
import email.utils
import email.policy
import io
import os
import re
import sqlite3
import sys
import json
import zipfile
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from html import unescape

from .db import logg
from .store import get_store

# Tillåtna filtyper med svenska display-namn (visas på Registrera-sidan)
FILTYPER = {
    ".pdf": "PDF",
    ".eml": "E-post",
    ".docx": "Word-dokument",
    ".xlsx": "Excel-ark",
    ".pptx": "PowerPoint-presentation",
    ".odt": "OpenDocument-text",
    ".ods": "OpenDocument-kalkylark",
    ".odp": "OpenDocument-presentation",
    ".rtf": "RTF-dokument",
    ".txt": "Textfil",
    ".md": "Markdown-text",
    ".csv": "CSV-tabell",
    ".html": "Webbsida",
    ".htm": "Webbsida",
    ".json": "JSON-data",
    ".xml": "XML-data",
    ".jpg": "Bild (JPEG)",
    ".jpeg": "Bild (JPEG)",
    ".png": "Bild (PNG)",
    ".tif": "Skannad bild (TIFF)",
    ".tiff": "Skannad bild (TIFF)",
    ".gif": "Bild (GIF)",
    ".bmp": "Bild (BMP)",
}

# Filändelse -> MIME-typ (för gissa_mime)
MIME_FRA_ANDELSA = {
    ".pdf": "application/pdf",
    ".eml": "application/eml",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".odt": "application/vnd.oasis.opendocument.text",
    ".ods": "application/vnd.oasis.opendocument.spreadsheet",
    ".odp": "application/vnd.oasis.opendocument.presentation",
    ".rtf": "application/rtf",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".csv": "text/csv",
    ".html": "text/html",
    ".htm": "text/html",
    ".json": "application/json",
    ".xml": "application/xml",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
    ".gif": "image/gif",
    ".bmp": "image/bmp",
}

# Max 50 MB totalt okomprimerat innehåll från zip-filer (zipbomb-skydd)
ZIP_MAX_OKOMPRIMERAT = 50 * 1024 * 1024
# Största fil eller mejl som tas emot. Samma gräns som för uppladdning (DIARIUM_MAX_FIL).
MAX_MEJL = int(os.environ.get("DIARIUM_MAX_FIL", 50_000_000))
# Max 2 miljoner tecken i extraherad text
TEXT_MAX_LANGD = 2_000_000



def _xml(raw):
    """XML ur en fil utifrån. En DOCTYPE behövs aldrig i ett kontorsdokument och kan definiera entiteter som växer till
    gigabyte, så den läses inte (säkerhetsgranskningen pass 03). Avkoda efter teckenkodning först: annars går DOCTYPE
    förbi i UTF-16/UTF-32 (granskningen 2026-12-17)."""
    if isinstance(raw, (bytes, bytearray)):
        b = bytes(raw)
        if b[:4] in (b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff"):
            text = b.decode("utf-32", errors="replace")
        elif b[:2] in (b"\xff\xfe", b"\xfe\xff"):
            text = b.decode("utf-16", errors="replace")
        elif b[:4] == b"<\x00\x00\x00":
            text = b.decode("utf-32-le", errors="replace")
        elif b[:4] == b"\x00\x00\x00<":
            text = b.decode("utf-32-be", errors="replace")
        elif b[:2] == b"<\x00":
            text = b.decode("utf-16-le", errors="replace")
        elif b[:2] == b"\x00<":
            text = b.decode("utf-16-be", errors="replace")
        else:
            text = b.decode("utf-8", errors="replace")
    else:
        text = str(raw)
    if re.search(r"<!\s*(DOCTYPE|ENTITY)", text, re.IGNORECASE):
        raise ValueError("XML med DOCTYPE läses inte")
    return ET.fromstring(raw)

def sokbar(namn):
    """True endast för filer med tillåten ändelse (case-insensitive)."""
    if not namn:
        return False
    _, _, ext = namn.lower().rpartition(".")
    if not ext:
        return False
    return "." + ext in FILTYPER


def _extension(namn):
    """Returnera litenändelse (case-insensitive) eller tom sträng."""
    if not namn:
        return ""
    _, _, ext = namn.lower().rpartition(".")
    if not ext or "." in ext:
        return ""
    return "." + ext


def _varna(namn, e):
    """Skriv till stderr när ett fel gör att text försvinner.

    Utan spåret ser en trasig fil ut precis som en bild utan text: handlingen går inte att söka och
    AI:n ser inget att maskera. Returvärdet ändras inte.
    """
    print(f"intake: {namn} kunde inte läsa texten: {type(e).__name__}: {e}", file=sys.stderr)


def _logga_fel(conn, handling_id, e):
    """Logga ett fel på handlingen i audit_logg (fel som rör sekretess eller sökbarhet får inte försvinna).

    Orsaken i loggen har bara undantagets typ: meddelandet är fri text som kan innehålla ett namn, och loggen
    läses och exporteras av revisorn. Hela meddelandet går till stderr.
    """
    orsak = f"PDF-kopian för maskning gick inte att göra: {type(e).__name__}"[:200]
    print(f"intake: PDF-kopian för handling {handling_id} gick inte att göra: {type(e).__name__}: {e}", file=sys.stderr)
    try:
        with conn:
            logg(conn, "SYSTEM", "FEL", "handling", handling_id, orsak=orsak)
    except Exception as fel:
        # Även loggen kan faila: då ska felet ändå synas någonstans.
        print(f"intake: kunde inte logga felet för handling {handling_id}: {fel}", file=sys.stderr)


def gissa_mime(namn, data):
    """Gissa MIME-typ från ändelse och/eller magiska bytes.
    
    Browsers skickar ofta application/octet-stream; här bestämmer vi rätt typ.
    """
    ext = _extension(namn)
    if ext and ext in MIME_FRA_ANDELSA:
        return MIME_FRA_ANDELSA[ext]

    # Ingen/känd ändelse -> titta på magiska bytes
    if not data:
        return "application/octet-stream"

    # PDF
    if data[:4] == b"%PDF":
        return "application/pdf"

    # PNG
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"

    # JPEG
    if data[:2] == b"\xff\xd8":
        return "image/jpeg"

    # GIF
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"

    # TIFF
    if data[:2] in (b"II", b"MM") and len(data) > 4:
        if data[2:4] == b"\x2a\x00" or data[2:4] == b"\x00\x2a":
            return "image/tiff"

    # BMP
    if data[:2] == b"BM":
        return "image/bmp"

    # ZIP-baserade format (docx, xlsx, pptx, odt, etc.)
    if data[:2] == b"PK":
        try:
            with zipfile.ZipFile(io.BytesIO(data), "r") as z:
                names = z.namelist()
                # Office Open XML
                if any(n.startswith("word/") for n in names):
                    return "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                if any(n.startswith("xl/") for n in names):
                    return "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                if any(n.startswith("ppt/") for n in names):
                    return "application/vnd.openxmlformats-officedocument.presentationml.presentation"
                # OpenDocument via mimetype-fil
                if "mimetype" in names and z.getinfo("mimetype").file_size < 200:  # ingen zipbomb (pass 03)
                    try:
                        mt = z.read("mimetype").decode("ascii", errors="ignore").strip()
                        if "spreadsheet" in mt:
                            return "application/vnd.oasis.opendocument.spreadsheet"
                        if "presentation" in mt:
                            return "application/vnd.oasis.opendocument.presentation"
                        return "application/vnd.oasis.opendocument.text"
                    except Exception:
                        pass
        except Exception:
            pass

    return "application/octet-stream"


class _HtmlTextParser(HTMLParser):
    """Extrahera text från HTML, hoppa över script och style."""
    def __init__(self):
        super().__init__()
        self.text = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip += 1
        # Nya rad för blockelement
        if tag in ("p", "div", "br", "h1", "h2", "h3", "h4", "h5", "h6", "li", "tr", "table"):
            if self.text and self.text[-1] != "\n":
                self.text.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._skip = max(0, self._skip - 1)
        # Nya rad efter blockelement
        if tag in ("p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "tr", "table"):
            self.text.append("\n")

    def handle_data(self, data):
        if self._skip == 0:
            self.text.append(data)

    def get_text(self):
        return unescape("".join(self.text))


def _decode_text(data):
    """Decodea bytes till text; prova utf-8-sig först, sedan cp1252."""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")
    # Ta bort BOM och ersättningstecken
    text = text.replace("\ufeff", "").replace("\ufffd", "")
    return text


def _zip_safe_read(data, namn_masteha):
    """Läs zip-säkrat. Returnerar ZipFile eller None (trasig/zipbomb).
    
    namn_masteha: lista med namn som måste finnas.
    """
    try:
        z = zipfile.ZipFile(io.BytesIO(data), "r")
    except Exception as e:
        _varna("_zip_safe_read", e)
        return None
    try:
        # Kontrollera att väntade filer finns
        for forvantad in namn_masteha:
            if forvantad not in z.namelist():
                z.close()
                return None
        # Zipbomb-skydd: summera okomprimerad storlek för alla filer i paketet (slutgranskningen M17)
        if sum(info.file_size for info in z.infolist()) > ZIP_MAX_OKOMPRIMERAT:
            z.close()
            return None
        return z
    except Exception as e:
        _varna("_zip_safe_read", e)
        z.close()
        return None


def _docx_text(data):
    """Extrahera text från .docx (word/document.xml)."""
    z = _zip_safe_read(data, ["word/document.xml"])
    if z is None:
        return ""
    try:
        raw = z.read("word/document.xml")
        root = _xml(raw)
        ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        paragrafer = root.findall(".//w:p", ns)
        rader = []
        for p in paragrafer:
            delar = []
            for run in p.findall(".//w:r", ns):
                for t in run.findall("w:t", ns):
                    if t.text:
                        delar.append(t.text)
            rad = "".join(delar)
            if rad:
                rader.append(rad)
        return "\n".join(rader)
    except Exception as e:
        _varna("_docx_text", e)
        return ""
    finally:
        z.close()


def _xlsx_text(data):
    """Extrahera text från .xlsx (sharedStrings + worksheets)."""
    z = _zip_safe_read(data, ["xl/worksheets/sheet1.xml"])
    if z is None:
        return ""
    try:
        # Läs shared strings
        shared = []
        try:
            raw = z.read("xl/sharedStrings.xml")
            root = _xml(raw)
            ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
            for si in root.findall(f".//{{{ns}}}si"):
                delar = []
                for t in si.findall(f".//{{{ns}}}t"):
                    if t.text:
                        delar.append(t.text)
                shared.append("".join(delar))
        except Exception as e:
            # Celltexterna (shared strings) försvinner: utan dem blir arket sökbart på inget.
            _varna("_xlsx_text (shared strings)", e)

        # Läs alla worksheets
        result = []
        for name in z.namelist():
            if not name.startswith("xl/worksheets/sheet"):
                continue
            try:
                raw = z.read(name)
                root = _xml(raw)
                ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
                for row in root.findall(f".//{{{ns}}}row"):
                    celler = []
                    for cell in row.findall(f"{{{ns}}}c"):
                        t_attr = cell.get("t")
                        if t_attr == "s":
                            v = cell.find(f"{{{ns}}}v")
                            if v is not None and v.text is not None:
                                idx = int(v.text)
                                if 0 <= idx < len(shared):
                                    celler.append(shared[idx])
                        elif t_attr == "inlineStr":
                            is_el = cell.find(f"{{{ns}}}is")
                            if is_el is not None:
                                delar = [t.text for t in is_el.findall(f".//{{{ns}}}t") if t.text]
                                if delar:
                                    celler.append("".join(delar))
                        else:
                            v = cell.find(f"{{{ns}}}v")
                            if v is not None and v.text is not None:
                                celler.append(v.text)
                    if celler:
                        result.append("\t".join(celler))
            except Exception as e:
                _varna("_xlsx_text", e)
                continue
        return "\n".join(result)
    except Exception as e:
        _varna("_xlsx_text", e)
        return ""
    finally:
        z.close()


def _pptx_text(data):
    """Extrahera text från .pptx (ppt/slides/*.xml)."""
    z = _zip_safe_read(data, [])
    if z is None:
        return ""
    try:
        ns = "http://schemas.openxmlformats.org/drawingml/2006/main"
        result = []
        for name in z.namelist():
            if not name.startswith("ppt/slides/") or not name.endswith(".xml"):
                continue
            try:
                raw = z.read(name)
                root = _xml(raw)
                for t in root.findall(f".//{{{ns}}}t"):
                    if t.text:
                        result.append(t.text)
            except Exception as e:
                _varna("_pptx_text", e)
                continue
        return " ".join(result)
    except Exception as e:
        _varna("_pptx_text", e)
        return ""
    finally:
        z.close()


def _odf_text(data):
    """Extrahera text från .odt/.ods/.odp (content.xml)."""
    z = _zip_safe_read(data, ["content.xml"])
    if z is None:
        return ""
    try:
        raw = z.read("content.xml")
        root = _xml(raw)
        ns = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
        rader = []
        for el in root.iter():
            if el.tag == f"{{{ns}}}p" or el.tag == f"{{{ns}}}h":
                delar = []
                if el.text:
                    delar.append(el.text)
                for child in el:
                    if child.tail:
                        delar.append(child.tail)
                rad = "".join(delar)
                if rad.strip():
                    rader.append(rad.strip())
        return "\n".join(rader)
    except Exception as e:
        _varna("_odf_text", e)
        return ""
    finally:
        z.close()


def _rtf_text(data):
    """Extrahera text från RTF. Strippar control words/grupper."""
    try:
        raw = data.decode("latin-1", errors="ignore")
    except Exception as e:
        _varna("_rtf_text", e)
        return ""
    
    result = []
    i = 0
    n = len(raw)
    skip_depth = 0
    skip_words = {"fonttbl", "colortbl", "stylesheet", "info", "fhdr", "header", "footer",
                  "headerl", "headerr", "headerf", "footerl", "footerr", "footerf"}
    
    while i < n:
        ch = raw[i]
        if ch == '\\':
            # Control sequence or escape
            j = i + 1
            if j >= n:
                break
            nxt = raw[j]
            # Special escapes: \'hh and \uN?
            if nxt == "'":
                # Hex byte in cp1252
                if j + 2 < n:
                    try:
                        hexdigits = raw[j+1:j+3]
                        byte_val = int(hexdigits, 16)
                        result.append(bytes([byte_val]).decode("cp1252"))
                    except Exception:
                        result.append("?")
                    i = j + 3
                    continue
            elif nxt == "u":
                # Unicode char \uN?
                k = j + 1
                if k < n and raw[k] == "-":
                    k += 1
                while k < n and raw[k].isdecimal():
                    k += 1
                try:
                    num_str = raw[j+1:k]
                    code = int(num_str)
                    if code < 0:
                        code = -(code + 1)
                    result.append(chr(code))
                except Exception:
                    result.append("?")
                # Skip optional replacement char
                if k < n and raw[k] == "?":
                    k += 1
                i = k
                continue
            # Regular control word
            k = j
            while k < n and (raw[k].isalnum() or raw[k] == "-"):
                k += 1
            word = raw[j:k]
            if word:
                # Check for space delimiter
                if k < n and raw[k] == " ":
                    k += 1
                if word == "n" or word == "par":
                    result.append("\n")
                elif word == "tab":
                    result.append("\t")
                elif word in skip_words:
                    skip_depth = 1
                i = k
                continue
            else:
                # Single-char escape: \{ \} \\ etc
                result.append(nxt)
                i = j + 1
                continue
        elif ch == "{":
            if skip_depth > 0:
                skip_depth += 1
            i += 1
            continue
        elif ch == "}":
            if skip_depth > 0:
                skip_depth -= 1
                if skip_depth > 0:
                    i += 1
                    continue
            i += 1
            continue
        else:
            if skip_depth == 0:
                result.append(ch)
            i += 1
            continue
    
    text = "".join(result)
    # Sammanfogar flera nya rader
    text = re.sub("\n{3,}", "\n\n", text)
    return text.strip()
def _html_text(data):
    """Extrahera text från HTML."""
    try:
        html_str = _decode_text(data)
    except Exception as e:
        _varna("_html_text", e)
        return ""
    try:
        parser = _HtmlTextParser()
        parser.feed(html_str)
        return parser.get_text()
    except Exception as e:
        _varna("_html_text", e)
        return ""


def _xml_text(data):
    """Extrahera all text från XML (alla text-noder, inga taggar)."""
    try:
        raw_str = _decode_text(data)
        root = _xml(raw_str)
        delar = []
        for el in root.iter():
            if el.text:
                delar.append(el.text)
            if el.tail:
                delar.append(el.tail)
        return " ".join(delar)
    except Exception as e:
        _varna("_xml_text", e)
        return ""


def filtext(data, mime, namn=""):
    """Sökbar text ur uppladdad fil. Bestämmer format efter ändelse först, sedan MIME."""
    try:
        ext = _extension(namn)
        
        # Bilder ger ingen text (ingen OCR här)
        bild_ext = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".gif", ".bmp"}
        if ext in bild_ext:
            return ""
        
        # PDF
        if ext == ".pdf" or mime == "application/pdf":
            try:
                import pymupdf
                with pymupdf.open(stream=data, filetype="pdf") as doc:
                    text = "".join(page.get_text() for page in doc)
                    return text[:TEXT_MAX_LANGD]
            except Exception as e:
                _varna("filtext (PDF)", e)
                return ""
        
        # ZIP-baserade Office-format
        if ext == ".docx" or (mime == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"):
            return _docx_text(data)
        if ext == ".xlsx" or (mime == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"):
            return _xlsx_text(data)
        if ext == ".pptx" or (mime == "application/vnd.openxmlformats-officedocument.presentationml.presentation"):
            return _pptx_text(data)
        
        # ZIP-baserade OpenDocument-format
        if ext == ".odt" or (mime == "application/vnd.oasis.opendocument.text"):
            return _odf_text(data)
        if ext == ".ods" or (mime == "application/vnd.oasis.opendocument.spreadsheet"):
            return _odf_text(data)
        if ext == ".odp" or (mime == "application/vnd.oasis.opendocument.presentation"):
            return _odf_text(data)
        
        # RTF
        if ext == ".rtf" or mime == "application/rtf":
            return _rtf_text(data)
        
        # HTML
        if ext in (".html", ".htm") or mime == "text/html":
            return _html_text(data)
        
        # XML
        if ext == ".xml" or mime == "application/xml":
            return _xml_text(data)
        
        # Enkla textformat: txt, md, csv, json
        if ext in (".txt", ".md", ".csv", ".json"):
            return _decode_text(data)
        
        # Fallback: försök decodea som text
        if (mime or "").startswith("text/"):
            return _decode_text(data)
        
        return ""
    except Exception as e:
        _varna("filtext", e)
        return ""


def handling_text(conn, handling_id):
    """All sökbar text i en handlings filer. Äldre uppladdningar saknar sparad text (fil är append-only),
    så den läses då ur filen i lagret. Makulerade och gallrade handlingars filer är borttagna och hoppas över."""
    h = conn.execute("SELECT makulerad_at, gallrad_at FROM handling WHERE id = ?", (handling_id,)).fetchone()
    if h and (h[0] or h[1]):
        return ""
    delar = []
    # PDF-kopian har samma text som originalet: den räknas inte två gånger.
    for f in conn.execute("SELECT sha256, mime, ursprungsnamn, extraherad_text FROM fil WHERE handling_id = ? "
                          "AND COALESCE(roll, '') != 'PDF' ORDER BY id", (handling_id,)):
        text = f[3] or ""
        if not text and f[0]:
            try:
                text = filtext(get_store().read(f[0]), f[1], f[2] or "")
            except Exception as e:
                _varna("handling_text", e)
                text = ""
        delar.append(text)
    return " ".join(d for d in delar if d)


def _rubrik(msg, namn):
    """Ett huvud i mejlet som text, till exempel From: "Lisa Holm <lisa.holm@example.se>". None om det saknas."""
    try:
        v = msg.get(namn)
        return (str(v).strip()[:300] or None) if v else None
    except Exception as e:
        _varna("_rubrik", e)
        return None


# Vidarebefordrade mejl (docs/plan/2026-11-15_huvudmannens_ansvar.md, D1 och D2, användaren 2026-11-15). En handling är
# inkommen när den kom till en behörig befattningshavare (TF 2 kap. 9 §): datumet är originalets, inte vidarebefordrans.
_VB_AMNE = re.compile(r"^\s*(fwd?|vb|vs|wg|tr|enc)\s*:", re.I)
_VB_MARKOR = re.compile(r"(forwarded message|vidarebefordrat (meddelande|brev|e-?postmeddelande)|begin forwarded|"
                        r"ursprungligt meddelande|original message)", re.I)
_FRAN_RAD = re.compile(r"^[\s>*]*(från|from|fra)\s*:", re.I)
_DATUM_RAD = re.compile(r"^[\s>*]*(skickat|datum|sent|date)\s*:\**\s*(.+?)\s*$", re.I)
_MANADER = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "maj": 5, "may": 5, "jun": 6, "jul": 7, "aug": 8, "sep": 9,
            "okt": 10, "oct": 10, "nov": 11, "dec": 12}


def _datum_ur_text(text):
    """Ett datum ur raden Skickat/Datum/Sent/Date i ett citerat mejlhuvud, på svenska eller engelska, eller None.
    Utan tidszon gäller svensk tid."""
    from zoneinfo import ZoneInfo
    try:
        d = email.utils.parsedate_to_datetime(text)
        if d:
            return d if d.tzinfo else d.replace(tzinfo=ZoneInfo("Europe/Stockholm"))
    except (TypeError, ValueError, IndexError):
        pass
    t = text.lower()
    tid = lambda rest: re.search(r"(\d{1,2})[:.](\d{2})(?:[:.]\d{2})?\s*(am|pm|fm|em)?", rest)
    m = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", t)
    if m:
        ar, man, dag, rest = int(m[1]), int(m[2]), int(m[3]), t[m.end():]
    else:
        m = (re.search(r"(\d{1,2})\.?\s+([a-zåäö]{3,})\.?,?\s+(\d{4})", t)
             or re.search(r"([a-zåäö]{3,})\.?\s+(\d{1,2}),?\s+(\d{4})", t))
        if not m:
            return None
        dag_forst = m[1].isdigit()
        manad = _MANADER.get((m[2] if dag_forst else m[1])[:3])
        if not manad:
            return None
        ar, man, dag, rest = int(m[3]), manad, int(m[1] if dag_forst else m[2]), t[m.end():]
    k = tid(rest)
    tim, minut = (int(k[1]), int(k[2])) if k else (12, 0)
    if k and k[3] in ("pm", "em") and tim < 12:
        tim += 12
    if k and k[3] in ("am", "fm") and tim == 12:
        tim = 0
    try:
        return datetime(ar, man, dag, tim, minut, tzinfo=ZoneInfo("Europe/Stockholm"))
    except ValueError:
        return None


def epost_bilagor(msg):
    """Mejlets bilagor som [(namn, del)]. Apple Mail skickar en bifogad PDF eller bild som "inline" i stället för
    "attachment": den är en bilaga om den har ett namn och inte visas i mejlets HTML-text (cid:), som en logotyp gör."""
    html = b"".join(p.get_payload(decode=True) or b"" for p in msg.walk() if p.get_content_type() == "text/html")

    def ar_bilaga(p):
        if p.get_content_disposition() == "attachment":
            return True
        cid = (p.get("Content-ID") or "").strip(" <>")
        return bool(p.get_filename()) and not p.is_multipart() and not (cid and f"cid:{cid}".encode() in html)
    return [(p.get_filename() or ("bifogat-mejl.eml" if p.get_content_type() == "message/rfc822" else "bilaga"), p)
            for p in msg.walk() if ar_bilaga(p)]


def originalets_datum(msg, data):
    """(datum, vidarebefordrat) för ett mejl. vidarebefordrat är sant för ett bifogat mejl (message/rfc822), eller när
    ämnet börjar med VB:/Fwd: eller texten har en markör för vidarebefordran. datum är originalets Date, eller None när
    det inte går att läsa. Ett svar (Sv:/Re:) med citerad historik räknas inte: det nya i svaret kom in nu."""
    for part in msg.walk():
        if part.get_content_type() == "message/rfc822":
            try:
                inre = part.get_content()
                d = inre.get("Date") if hasattr(inre, "get") else None
                return (email.utils.parsedate_to_datetime(str(d)) if d else None), True
            except (TypeError, ValueError, IndexError, KeyError) as e:
                _varna("originalets_datum", e)
                return None, True
    text = ""
    for part in msg.walk():
        if part.get_content_type() == "text/plain" and not part.get_filename():
            try:
                text = part.get_content()
                break
            except Exception as e:
                _varna("originalets_datum (text)", e)
    if not text:
        try:
            from .ui import las_epost
            text = las_epost(data)["text"] or ""
        except Exception as e:
            _varna("originalets_datum (html)", e)
    marker = _VB_MARKOR.search(text)
    if not (_VB_AMNE.match(str(msg.get("Subject") or "")) or marker):
        return None, False
    rader = text[marker.start() if marker else 0:].splitlines()
    for i, rad in enumerate(rader):
        if _FRAN_RAD.match(rad):
            for nasta in rader[i + 1:i + 6]:
                m = _DATUM_RAD.match(nasta)
                if m:
                    return _datum_ur_text(m[2]), True
            break
    return None, True


def _kand_avsandare(conn, msg):
    """Den som vidarebefordrade är en aktiv användare med den adressen. Samma domän som mottagaren räcker inte:
    avsändaren skriver både From och To själv (säkerhetsgranskningen pass 03, punkt 17)."""
    fran = (email.utils.parseaddr(str(msg.get("From") or ""))[1] or "").lower()
    return "@" in fran and bool(conn.execute("SELECT 1 FROM anvandare WHERE lower(epost) = ? AND aktiv = 1",
                                             (fran,)).fetchone())


# Svarstrådning (P2-EXT-04): känner igen [Begäran YYYY-NNNN] och [Ärende YYYY-NNNN] i inkommande ämnesrad
# och föreslår ärendekoppling i arende_forslag för registratorn att bekräfta (kopplar aldrig blint utifrån).
_AMNE_ARENDE_REF = re.compile(r"\[(Begäran|Begaran|Ärende|Arende)\s+(\d{4}-\d{4,6})\]", re.IGNORECASE)


def _foresla_arende_fran_amne(conn, handling_id, amne, aktor=("SYSTEM", None)):
    """Lägg in ett ärendeförslag i arende_forslag om ämnesraden innehåller [Begäran YYYY-NNNN] eller [Ärende YYYY-NNNN].
    Returnerar föreslaget arende_id eller None."""
    if not amne:
        return None
    m = _AMNE_ARENDE_REF.search(str(amne))
    if not m:
        return None
    etikett, nr = m.group(1), m.group(2)
    a = conn.execute("SELECT id, arende_nr, typ, status FROM arende WHERE arende_nr = ?", (nr,)).fetchone()
    if not a:
        return None
    from .service import ELEVARENDE_TYPER
    if a["typ"] in ELEVARENDE_TYPER:
        # Föreslå aldrig automatiskt koppling till ett elevärende utifrån en extern ämnesrad.
        return None
    motivering = f"Ämnesraden innehåller [{etikett} {nr}]"
    conn.execute(
        "INSERT OR IGNORE INTO arende_forslag (handling_id, arende_id, ny_rubrik, motivering, skapad_at) "
        "VALUES (?, ?, NULL, ?, ?)",
        (handling_id, a["id"], motivering, datetime.now(timezone.utc).isoformat()),
    )
    logg(
        conn,
        aktor[0],
        "CREATE",
        "arende_forslag",
        handling_id,
        efter=json.dumps({"arende_id": a["id"], "arende_nr": a["arende_nr"], "kalla": "amnesrad"}, ensure_ascii=False),
        aktor_id=aktor[1],
    )
    return a["id"]


def ingest(conn, store, data, ursprungsnamn="handling.eml", mime="application/eml",
           aktor=("SYSTEM", None), kanal=None, inkom=None):
    """Motta rådata, skapa filer och en oklassificerad handling.

    kanal: hur handlingen kom in (MEJL, SKANNER, UPLOAD ...). Utan värde: MEJL för ett mejl, annars UPLOAD.
    inkom: när handlingen kom in till skolan (ISO), om den är känd. För mejl från IMAP är det när skolans
    e-postserver tog emot mejlet. Utan värde gäller mejlets Date-rubrik (avsändarens klocka), annars nu.
    Idempotent på Message-ID. Returnerar handling_id.
    """
    if not kanal:
        kanal = "MEJL" if (mime == "application/eml" or ursprungsnamn.lower().endswith(".eml")) else "UPLOAD"
    datum_osaker = 0

    # Om det är .eml, parsea
    message_id = None
    msg = None
    if mime == "application/eml" or ursprungsnamn.lower().endswith(".eml"):
        msg = email.message_from_bytes(data, policy=email.policy.default)
        message_id = msg.get("Message-ID")

        # Kontrollera om vi redan har behandlat detta mejl
        if message_id:
            existing = conn.execute(
                "SELECT id FROM handling WHERE kalla_ref = ?", (message_id,)
            ).fetchone()
            if existing:
                return existing["id"]

        # Använd Date-header som inkom_at
        date_hdr = msg.get("Date")
        if date_hdr:
            try:
                # RFC 2822 (fromisoformat klarar inte mejldatum)
                inkom_at = email.utils.parsedate_to_datetime(str(date_hdr)).isoformat()
            except (ValueError, TypeError):
                inkom_at = datetime.now(timezone.utc).isoformat()
                datum_osaker = 1
        else:
            inkom_at = datetime.now(timezone.utc).isoformat()
            datum_osaker = 1
    else:
        inkom_at = datetime.now(timezone.utc).isoformat()
        date_hdr = None
    if inkom:
        inkom_at, datum_osaker = inkom, 0
    if msg is not None:
        orig, vidare = originalets_datum(msg, data)
        if vidare:
            try:
                bas = datetime.fromisoformat(inkom_at)
                bas = bas if bas.tzinfo else bas.replace(tzinfo=timezone.utc)
            except (TypeError, ValueError):
                bas = datetime.now(timezone.utc)
            if orig is not None and orig.tzinfo is None:
                orig = orig.replace(tzinfo=timezone.utc)
            if orig is not None and bas - timedelta(days=365) <= orig <= bas + timedelta(minutes=5):
                inkom_at = orig.isoformat()
                datum_osaker = 0 if _kand_avsandare(conn, msg) else 1
            else:
                datum_osaker = 1  # D2: vidarebefordrat, men originalets datum går inte att lita på

    if len(data) > MAX_MEJL:  # inget tak gav minnesbrist på stora mejl (slutgranskningen 2026-10-17)
        raise ValueError(f"Filen är för stor ({len(data) // 1_000_000} MB). Högst {MAX_MEJL // 1_000_000} MB.")
    with conn:
        # Skapa oklassificerad handling i inkorg (process_kod NULL)
        try:
            conn.execute("""
                INSERT INTO handling (
                    riktning, allman_status, kanal, inkom_at, beskrivning,
                    kalla_ref, datum_osaker, avsandare, mottagare
                ) VALUES (?, 'ALLMAN', ?, ?, '', ?, ?, ?, ?)
            """, ("INKOMMEN", kanal, inkom_at, message_id, datum_osaker,
                  _rubrik(msg, "From") if msg is not None else None,
                  _rubrik(msg, "To") if msg is not None else None))
        except sqlite3.IntegrityError:
            # Samma Message-ID kom in samtidigt från en annan vakt: det är samma mejl.
            return conn.execute("SELECT id FROM handling WHERE kalla_ref = ?", (message_id,)).fetchone()[0]
        handling_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]

        # Om det är .eml, parsea och spara bilagor
        if mime == "application/eml" or ursprungsnamn.lower().endswith(".eml"):
            # Spara huvudfilen
            sha = store.write(data)
            # Extrahera text
            body_text = ""
            for part in msg.walk():
                if part.get_content_type() == "text/plain" and not part.get_filename():
                    try:
                        body_text = part.get_content()
                        break
                    except Exception as e:
                        # Mejltexten kunde inte läsas: HTML-texten används i stället, men felet ska synas.
                        _varna("ingest (mejltext)", e)
            if not body_text:
                # Mejl med bara HTML-text: gör den läsbar och sökbar.
                from .ui import las_epost
                body_text = las_epost(data)["text"]

            conn.execute("""
                INSERT INTO fil (handling_id, sha256, mime, storlek, ursprungsnamn, roll, extraherad_text, skapad_at)
                VALUES (?, ?, ?, ?, ?, 'ORIGINAL', ?, ?)
            """, (handling_id, sha, "application/eml", len(data), ursprungsnamn, body_text, inkom_at))

            # Parsea bilagor
            for bilaga_namn, part in epost_bilagor(msg):
                bilaga_data = part.get_content()
                if isinstance(bilaga_data, email.message.Message):
                    # Ett bifogat mejl (vidarebefordrat som bilaga) är ett Message, inte byte: spara det som .eml.
                    bilaga_data = bilaga_data.as_bytes()
                if isinstance(bilaga_data, str):
                    bilaga_data = bilaga_data.encode("utf-8")
                bilaga_sha = store.write(bilaga_data)

                # Extrahera text från bilaga (nu med fullt filtext-stöd)
                bilaga_mine = part.get_content_type()
                if not bilaga_mine or bilaga_mine == "application/octet-stream":
                    bilaga_mine = gissa_mime(bilaga_namn, bilaga_data)
                bilaga_text = filtext(bilaga_data, bilaga_mine, bilaga_namn)

                conn.execute("""
                    INSERT INTO fil (handling_id, sha256, mime, storlek,
                        ursprungsnamn, roll, extraherad_text, skapad_at)
                    VALUES (?, ?, ?, ?, ?, 'BILAGA', ?, ?)
                """, (
                    handling_id, bilaga_sha,
                    bilaga_mine, len(bilaga_data),
                    bilaga_namn,
                    bilaga_text, inkom_at
                ))
        else:
            # Enskild fil
            # Om mime är tom eller okänd, gissa rätt mime
            if not mime or mime == "application/octet-stream":
                mime = gissa_mime(ursprungsnamn, data)
            sha = store.write(data)
            body_text = filtext(data, mime, ursprungsnamn)
            conn.execute("""
                INSERT INTO fil (handling_id, sha256, mime, storlek, ursprungsnamn, roll, extraherad_text, skapad_at)
                VALUES (?, ?, ?, ?, ?, 'ORIGINAL', ?, ?)
            """, (handling_id, sha, mime, len(data), ursprungsnamn, body_text, inkom_at))

        logg(conn, aktor[0], "CREATE", "handling", handling_id,
             efter=json.dumps({"riktning": "INKOMMEN"}),
             aktor_id=aktor[1])

        if msg is not None:
            _foresla_arende_fran_amne(conn, handling_id, _rubrik(msg, "Subject"), aktor=aktor)

        # Uppdatera FTS-index
        conn.execute(
            "INSERT INTO fts_handling(rowid, beskrivning, extraherad_text) VALUES (?, ?, ?)",
            (handling_id, "", body_text)
        )
    # PDF-kopia av det som inte är PDF, så att handlingen kan maskas om den begärs ut. Originalet ändras aldrig.
    try:
        from .pdfkopia import pdf_kopior_for_handling
        pdf_kopior_for_handling(conn, store, handling_id, ny=True)
    except Exception as e:
        # Utan PDF-kopia kan handlingen inte maskas: felet ska inte försvinna tyst (sekretessrisk).
        # Intaget stoppas inte: handlingen finns ändå.
        _logga_fel(conn, handling_id, e)
    return handling_id


def inkorg_lista(conn):
    """Listar obearbetade intag (process_kod NULL)."""
    rows = conn.execute("""
        SELECT h.id, h.inkom_at, h.beskrivning
        FROM handling h
        WHERE h.process_kod IS NULL
        ORDER BY h.inkom_at DESC
    """).fetchall()
    return rows
