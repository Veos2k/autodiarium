"""Filservern som diariemappen skrivs till (docs/how-to/diarium-folder.md, spec 03-spec-autodiarium.md §6).

Gränssnittet Mal är det enda som diariemapp.py ser av filservern. Sökvägarna är relativa till den inställda mappen,
NFC och med '/' mellan delarna; en mapp slutar på '/'. Bara Nextcloud (WebDAV) finns nu. Ett annat mål (en monterad
mapp, SMB, SFTP) skulle få samma gränssnitt: för en monterad mapp blir etag "mtime-storlek-inode", villkoren prövas
före os.replace och purge gör ingenting.

Lösenordet står aldrig i ett fel, en loggrad eller på en sida: det skickas bara i Authorization-huvudet.
"""
import hashlib
import re
import unicodedata
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from urllib.parse import quote, unquote, urlsplit


class Konflikt(Exception):
    """Villkoret höll inte: filen är ändrad, eller något annat står i vägen."""


class Otillganglig(Exception):
    """Nätet, inloggningen eller servern: avbryt körningen och försök igen nästa gång."""


def _xml(raw):
    """WebDAV-XML från filservern. Samma avkodade DOCTYPE-skydd som intake._xml (även UTF-16)."""
    from .intake import _xml as las_xml
    try:
        return las_xml(raw)
    except ValueError as e:
        raise ET.ParseError(str(e)) from None


@dataclass
class Post:
    """En rad i en listning."""
    sokvag: str
    mapp: bool
    etag: str
    storlek: int = 0
    sha256: str | None = None  # bara när servern vet den


class Mal:
    """Filservern. Alla sökvägar är relativa till mappen."""

    def list(self, sokvag):  # en nivå
        raise NotImplementedError

    def stat(self, sokvag):
        raise NotImplementedError

    def get(self, sokvag):  # (data, etag)
        raise NotImplementedError

    def put(self, sokvag, fil, sha256, if_match=None, if_none_match=False):  # fil: bytes eller en sökväg; ny etag
        raise NotImplementedError

    def move(self, fran, till, if_match):
        raise NotImplementedError

    def delete(self, sokvag, if_match=None):  # finns den inte: inget fel
        raise NotImplementedError

    def mkdir(self, sokvag):  # True om mappen skapades nu
        raise NotImplementedError

    def purge(self, sokvagar):  # rester på servern (papperskorg, gamla versioner); returnerar det som inte gick
        return []

    def testa(self):  # stegen som misslyckades, [] = allt fungerar
        raise NotImplementedError


def nfc(text):
    return unicodedata.normalize("NFC", text)


def _etag(v):
    """Etag utan citattecken och W/ (servern skickar "abc" i huvudet och i listningen)."""
    v = (v or "").strip()
    if v.startswith("W/"):
        v = v[2:]
    return v.strip('"')


_D, _OC, _NC = "{DAV:}", "{http://owncloud.org/ns}", "{http://nextcloud.org/ns}"
_PROPFIND = ('<?xml version="1.0"?><d:propfind xmlns:d="DAV:" xmlns:oc="http://owncloud.org/ns">'
             "<d:prop><d:getetag/><d:getcontentlength/><d:resourcetype/><oc:fileid/><oc:checksums/></d:prop>"
             "</d:propfind>")
_PROPFIND_PAPPERSKORG = ('<?xml version="1.0"?><d:propfind xmlns:d="DAV:" xmlns:nc="http://nextcloud.org/ns">'
                         "<d:prop><nc:trashbin-original-location/><nc:trashbin-filename/></d:prop></d:propfind>")
FELTEXT = {"login": "Inloggningen misslyckades", "mapp": "Mappen finns inte", "skriva": "Får inte skriva",
           "ta_bort": "Får inte ta bort", "rensa": "Papperskorgen och gamla versioner gick inte att rensa",
           "nat": "Filservern svarar inte"}


class NextcloudMal(Mal):
    """Nextcloud via WebDAV: {url}/remote.php/dav/files/{anvandare}/{mapp}/, inloggning med ett applösenord."""

    def __init__(self, url, anvandare, losenord, mapp, transport=None, timeout=60):
        import httpx
        self.url = url.rstrip("/")
        self.anvandare = anvandare
        self.mapp = nfc(mapp.strip("/"))
        self._dav = f"/remote.php/dav/files/{quote(anvandare, safe='')}/"
        self.rot = self._dav + "".join(quote(d, safe="") + "/" for d in self.mapp.split("/") if d)
        self.namn = f"{self.url}|{anvandare}|{self.mapp}"  # för listningens minne (diariemapp._MAPPAR)
        self._klient = httpx.Client(base_url=self.url, auth=(anvandare, losenord), timeout=timeout,
                                    transport=transport, follow_redirects=False)

    def close(self):
        self._klient.close()

    # --- hjälp ---

    def _href(self, sokvag):
        sokvag = nfc(sokvag)
        delar = [quote(d, safe="") for d in sokvag.split("/") if d]
        return self.rot + "/".join(delar) + ("/" if sokvag.endswith("/") and delar else "")

    def _anrop(self, metod, href, ok=(200, 201, 204, 207), **kw):
        import httpx
        try:
            r = self._klient.request(metod, href, **kw)
        except httpx.HTTPError as e:
            # Bara feltypen: texten kan ha adressen, aldrig lösenordet, men den behövs inte.
            raise Otillganglig(f"{FELTEXT['nat']} ({type(e).__name__}).") from None
        if r.status_code in ok:
            return r
        if r.status_code == 412:
            raise Konflikt(f"{metod} {r.status_code}")
        if r.status_code == 401:
            raise Otillganglig(FELTEXT["login"] + ".")
        if r.status_code in (403, 423, 507) or r.status_code >= 500:
            raise Otillganglig(f"Filservern svarade {r.status_code} på {metod}.")
        if r.status_code in (404, 405, 409):
            return r  # den som anropar avgör (409 är Konflikt bara där det är ett villkor)
        raise Otillganglig(f"Filservern svarade {r.status_code} på {metod}.")

    def _poster(self, svar, bas):
        """PROPFIND-svaret som [(relativ sökväg, Post, fileid)]."""
        ut = []
        try:
            rot = _xml(svar.content)
        except ET.ParseError:
            raise Otillganglig("Filservern svarade med något som inte går att läsa.") from None
        for resp in rot.iter(_D + "response"):
            href = unquote(urlsplit(resp.findtext(_D + "href") or "").path)
            if not href.startswith(bas):
                continue
            rel = nfc(href[len(bas):])
            prop = None
            for ps in resp.findall(_D + "propstat"):
                if "200" in (ps.findtext(_D + "status") or ""):
                    prop = ps.find(_D + "prop")
            if prop is None:
                continue
            rt = prop.find(_D + "resourcetype")
            mapp = rt is not None and rt.find(_D + "collection") is not None
            if mapp and rel and not rel.endswith("/"):
                rel += "/"
            m = re.search(r"SHA256:([0-9a-fA-F]{64})", "".join(prop.find(_OC + "checksums").itertext())
                          if prop.find(_OC + "checksums") is not None else "")
            ut.append((rel, Post(rel, mapp, _etag(prop.findtext(_D + "getetag")),
                                 int(prop.findtext(_D + "getcontentlength") or 0),
                                 m.group(1).lower() if m else None), prop.findtext(_OC + "fileid")))
        return ut

    def _propfind(self, sokvag):
        r = self._anrop("PROPFIND", self._href(sokvag), headers={"Depth": "1", "Content-Type": "application/xml"},
                        content=_PROPFIND)
        if r.status_code == 404:
            return None
        if r.status_code != 207:
            raise Otillganglig(f"Filservern svarade {r.status_code} på listningen.")
        return self._poster(r, unquote(self.rot))

    # --- gränssnittet ---

    def list(self, sokvag=""):
        sokvag = nfc(sokvag)
        if sokvag and not sokvag.endswith("/"):
            sokvag += "/"
        poster = self._propfind(sokvag)
        return [p for rel, p, _ in (poster or []) if rel != sokvag]

    def stat(self, sokvag):
        r = self._anrop("PROPFIND", self._href(sokvag), headers={"Depth": "0", "Content-Type": "application/xml"},
                        content=_PROPFIND)
        if r.status_code == 404:
            return None
        if r.status_code != 207:
            raise Otillganglig(f"Filservern svarade {r.status_code} på frågan om en fil.")
        poster = self._poster(r, unquote(self.rot))
        return poster[0][1] if poster else None

    def _fileid(self, sokvag):
        r = self._anrop("PROPFIND", self._href(sokvag), headers={"Depth": "0", "Content-Type": "application/xml"},
                        content=_PROPFIND)
        if r.status_code == 404:
            return None
        if r.status_code != 207:
            raise Otillganglig(f"Filservern svarade {r.status_code} på frågan om filid.")
        poster = self._poster(r, unquote(self.rot))
        return poster[0][2] if poster else None

    def get(self, sokvag):
        r = self._anrop("GET", self._href(sokvag), ok=(200,))
        if r.status_code == 404:
            raise Konflikt("Filen finns inte.")
        if r.status_code != 200:
            raise Otillganglig(f"Filservern svarade {r.status_code} på hämtningen.")
        return r.content, _etag(r.headers.get("OC-ETag") or r.headers.get("ETag"))

    def put(self, sokvag, fil, sha256, if_match=None, if_none_match=False):
        huvud = {"OC-Checksum": f"SHA256:{sha256}", "Content-Type": "application/octet-stream"}
        if if_match:
            huvud["If-Match"] = f'"{if_match}"'
        if if_none_match:
            huvud["If-None-Match"] = "*"
        if isinstance(fil, (bytes, bytearray)):
            r = self._anrop("PUT", self._href(sokvag), headers=huvud, content=bytes(fil))
        else:
            with open(fil, "rb") as f:  # strömmas från filförrådet
                r = self._anrop("PUT", self._href(sokvag), headers=huvud, content=f)
        if r.status_code not in (200, 201, 204):
            raise Otillganglig(f"Filservern svarade {r.status_code} när en fil skrevs.")
        etag = _etag(r.headers.get("OC-ETag") or r.headers.get("ETag"))
        if not etag:
            p = self.stat(sokvag)
            etag = p.etag if p else ""
        return etag

    def move(self, fran, till, if_match):
        huvud = {"Destination": self.url + self._href(till), "Overwrite": "F"}
        if if_match:
            huvud["If-Match"] = f'"{if_match}"'
        r = self._anrop("MOVE", self._href(fran), headers=huvud)
        if r.status_code in (404, 409):
            raise Konflikt(f"MOVE {r.status_code}")
        if r.status_code not in (200, 201, 204, 207):
            raise Otillganglig(f"Filservern svarade {r.status_code} på MOVE.")
        etag = _etag(r.headers.get("OC-ETag") or r.headers.get("ETag"))
        if not etag:
            p = self.stat(till)
            etag = p.etag if p else ""
        return etag

    def delete(self, sokvag, if_match=None):
        huvud = {"If-Match": f'"{if_match}"'} if if_match else {}
        r = self._anrop("DELETE", self._href(sokvag), headers=huvud)
        if r.status_code == 404:
            return  # fanns inte: inget fel
        if r.status_code == 409 or r.status_code not in (200, 204, 207):
            raise Otillganglig(f"Filservern svarade {r.status_code} på DELETE.")

    def mkdir(self, sokvag):
        r = self._anrop("MKCOL", self._href(sokvag.rstrip("/") + "/"), ok=(201,))
        if r.status_code == 201:
            return True
        if r.status_code == 405:  # finns redan
            return False
        raise Konflikt(f"MKCOL {r.status_code}")

    def purge(self, sokvagar):
        """(1) Ta bort filerna ur papperskorgen (det tar också bort deras versioner). (2) För filer som finns kvar: ta
        bort de gamla versionerna. Det som inte gick returneras; nattens kontroll försöker igen."""
        kvar = []
        sokvagar = [nfc(s) for s in sokvagar]
        if not sokvagar:
            return kvar
        anv = quote(self.anvandare, safe="")
        try:
            r = self._anrop("PROPFIND", f"/remote.php/dav/trashbin/{anv}/trash/",
                            headers={"Depth": "1", "Content-Type": "application/xml"}, content=_PROPFIND_PAPPERSKORG)
            if r.status_code != 207:
                return list(sokvagar)
            onskade = {f"{self.mapp}/{s}" for s in sokvagar}
            for resp in _xml(r.content).iter(_D + "response"):
                plats = nfc(resp.findtext(f".//{_NC}trashbin-original-location") or "")
                if plats.lstrip("/") in onskade:
                    href = urlsplit(resp.findtext(_D + "href") or "").path
                    d = self._anrop("DELETE", href)
                    if d.status_code not in (200, 204, 404):
                        kvar.append(plats[len(self.mapp) + 1:])
        except (Otillganglig, Konflikt, ET.ParseError):
            return list(sokvagar)
        for s in sokvagar:
            try:
                fid = self._fileid(s)
                if not fid:
                    continue
                v = self._anrop("PROPFIND", f"/remote.php/dav/versions/{anv}/versions/{fid}/",
                                headers={"Depth": "1", "Content-Type": "application/xml"}, content=_PROPFIND)
                if v.status_code == 404:
                    continue
                if v.status_code != 207:
                    kvar.append(s)
                    continue
                bas = f"/remote.php/dav/versions/{self.anvandare}/versions/{fid}/"
                for resp in _xml(v.content).iter(_D + "response"):
                    href = urlsplit(resp.findtext(_D + "href") or "").path
                    if unquote(href).rstrip("/") == bas.rstrip("/"):
                        continue
                    d = self._anrop("DELETE", href)
                    if d.status_code not in (200, 204, 404):
                        kvar.append(s)
                        break
            except (Otillganglig, Konflikt, ET.ParseError):
                kvar.append(s)
        return sorted(set(kvar))

    def testa(self):
        """Steg för steg: inloggning, mappen, skriva och ta bort en provfil, rensa den."""
        try:
            r = self._anrop("PROPFIND", self.rot, headers={"Depth": "0", "Content-Type": "application/xml"},
                            content=_PROPFIND)
        except Otillganglig as e:
            return [str(e).rstrip(".")]
        if r.status_code == 404:
            return [FELTEXT["mapp"]]
        if r.status_code != 207:
            return [f"Filservern svarade {r.status_code}"]
        fel = []
        prov = b"Provfil fran Autodiarium. Den tas bort direkt.\n"
        try:
            etag = self.put(".diariemapp-test", prov, hashlib.sha256(prov).hexdigest())
        except (Konflikt, Otillganglig):
            return [FELTEXT["skriva"]]
        try:
            self.delete(".diariemapp-test", if_match=etag)
        except (Konflikt, Otillganglig):
            fel.append(FELTEXT["ta_bort"])
        if not fel and self.purge([".diariemapp-test"]):
            fel.append(FELTEXT["rensa"])
        return fel


def skapa_mal(typ, url, anvandare, losenord, mapp):
    """Ett mål av typen typ. Bara 'nextcloud' finns nu. Kontrollerar värdena även när de kommer från miljövariabler."""
    from urllib.parse import urlsplit
    if typ != "nextcloud":
        raise ValueError("Välj typ av filserver.")
    url = str(url or "").strip().rstrip("/")
    u = urlsplit(url)
    if not u.hostname or u.scheme not in ("https", "http") or (u.scheme == "http" and u.hostname != "127.0.0.1"):
        raise ValueError("Adressen ska börja på https://, till exempel https://moln.skolan.se.")
    mapp = nfc(str(mapp or "").strip()).strip("/")
    if not mapp or "\\" in mapp or any(d in ("", ".", "..") for d in mapp.split("/")):
        raise ValueError("Skriv mappens namn som den syns i filservern, till exempel Diarium.")
    return NextcloudMal(url, anvandare, losenord, mapp)


def mal_fran_installningar(conn):
    """Målet enligt inställningarna, eller None när filservern inte är inställd."""
    from .diariemapp import varde
    url, anv, losen = varde(conn, "filserver_url"), varde(conn, "filserver_anvandare"), varde(conn, "filserver_losenord")
    if not (url and anv and losen):
        return None
    return skapa_mal(varde(conn, "filserver_typ"), url, anv, losen, varde(conn, "filserver_mapp"))
