"""NextcloudMal mot en liten påhittad WebDAV-server (httpx.MockTransport): listning, put, move, delete, etag och
villkor, purge av papperskorg och versioner, och att lösenordet aldrig står i ett fel (03-spec §6, §14)."""
import base64
import hashlib
import itertools
from urllib.parse import quote, unquote, urlsplit

import httpx
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
from test_ui_flows import env  # noqa: E402,F401

from diarium.diariemapp_mal import Konflikt, NextcloudMal, Otillganglig

LOSEN = "app-losen-hemligt"
ROT = "/remote.php/dav/files/diarium-spegel/"


class FakeDav:
    def __init__(self):
        self.filer = {"Diarium/Ärenden/": None}  # relativ sökväg under användarens rot -> (data, etag, fileid) eller None (mapp)
        self.filer["Diarium/"] = None
        self.nr = itertools.count(100)
        self.papperskorg = {}  # namn -> ursprunglig plats
        self.versioner = {}    # fileid -> [namn]
        self.anrop = []
        self.nere = False

    def etag(self):
        return f"et{next(self.nr)}"

    def svar_xml(self, poster):
        delar = []
        for href, mapp, etag, langd, fid, summa in poster:
            delar.append(
                f"<d:response><d:href>{quote(href)}</d:href><d:propstat><d:prop><d:getetag>\"{etag}\"</d:getetag>"
                + (f"<d:getcontentlength>{langd}</d:getcontentlength>" if not mapp else "")
                + ("<d:resourcetype><d:collection/></d:resourcetype>" if mapp else "<d:resourcetype/>")
                + f"<oc:fileid>{fid}</oc:fileid><oc:checksums><oc:checksum>{summa}</oc:checksum></oc:checksums>"
                + "</d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>")
        return ('<?xml version="1.0"?><d:multistatus xmlns:d="DAV:" xmlns:oc="http://owncloud.org/ns" '
                'xmlns:nc="http://nextcloud.org/ns">' + "".join(delar) + "</d:multistatus>").encode()

    def post(self, rel):
        v = self.filer[rel]
        if v is None:  # en mappens etag ändras när något under den ändras, som i Nextcloud
            under = sorted((s, (w or (None, ""))[1]) for s, w in self.filer.items() if s.startswith(rel) and s != rel)
            return (ROT + rel, True, hashlib.sha256(repr(under).encode()).hexdigest()[:12], 0, 1, "")
        data, etag, fid, summa = v
        return (ROT + rel, False, etag, len(data), fid, summa)

    def __call__(self, req: httpx.Request):
        self.anrop.append((req.method, unquote(req.url.path)))
        if self.nere:
            raise httpx.ConnectError("nere", request=req)
        auth = req.headers.get("authorization", "")
        if auth != "Basic " + base64.b64encode(f"diarium-spegel:{LOSEN}".encode()).decode():
            return httpx.Response(401)
        path = unquote(req.url.path)
        if path.startswith("/remote.php/dav/trashbin/"):
            if req.method == "PROPFIND":
                poster = "".join(f"<d:response><d:href>{quote('/remote.php/dav/trashbin/diarium-spegel/trash/' + n)}</d:href>"
                                 f"<d:propstat><d:prop><nc:trashbin-original-location>{plats}</nc:trashbin-original-location>"
                                 "</d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>"
                                 for n, plats in self.papperskorg.items())
                return httpx.Response(207, content=('<?xml version="1.0"?><d:multistatus xmlns:d="DAV:" '
                                                    'xmlns:nc="http://nextcloud.org/ns">' + poster + "</d:multistatus>").encode())
            namn = path.rsplit("/", 1)[-1]
            self.papperskorg.pop(namn, None)
            return httpx.Response(204)
        if path.startswith("/remote.php/dav/versions/"):
            fid = path.split("/versions/", 2)[2].split("/")[0]
            if req.method == "PROPFIND":
                bas = f"/remote.php/dav/versions/diarium-spegel/versions/{fid}"
                poster = [f"<d:response><d:href>{bas}/</d:href><d:propstat><d:prop/><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>"]
                poster += [f"<d:response><d:href>{bas}/{v}</d:href><d:propstat><d:prop/><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>"
                           for v in self.versioner.get(fid, [])]
                return httpx.Response(207, content=('<?xml version="1.0"?><d:multistatus xmlns:d="DAV:">' + "".join(poster)
                                                    + "</d:multistatus>").encode())
            self.versioner.get(fid, []).remove(path.rsplit("/", 1)[-1])
            return httpx.Response(204)
        assert path.startswith(ROT), path
        rel = path[len(ROT):]
        if req.method == "PROPFIND":
            if rel not in self.filer:
                return httpx.Response(404)
            poster = [self.post(rel)]
            if req.headers.get("depth") == "1" and self.filer[rel] is None:
                assert req.headers["depth"] != "infinity"
                for s in sorted(self.filer):
                    if s != rel and s.startswith(rel) and "/" not in s[len(rel):].rstrip("/"):
                        poster.append(self.post(s))
            return httpx.Response(207, content=self.svar_xml(poster))
        if req.method == "GET":
            if rel not in self.filer:
                return httpx.Response(404)
            data, etag, *_ = self.filer[rel]
            return httpx.Response(200, content=data, headers={"ETag": f'"{etag}"'})
        if req.method == "PUT":
            data = req.read()
            summa = req.headers.get("oc-checksum", "")
            assert summa == "SHA256:" + hashlib.sha256(data).hexdigest()
            finns = self.filer.get(rel)
            if req.headers.get("if-none-match") == "*" and finns:
                return httpx.Response(412)
            if "if-match" in req.headers and (not finns or f'"{finns[1]}"' != req.headers["if-match"]):
                return httpx.Response(412)
            fid = str(finns[2]) if finns else str(next(self.nr))
            if finns:
                self.versioner.setdefault(fid, []).append(f"v{next(self.nr)}")
            etag = self.etag()
            self.filer[rel] = (data, etag, fid, summa)
            return httpx.Response(204 if finns else 201, headers={"OC-ETag": f'"{etag}"', "ETag": f'"{etag}"'})
        if req.method == "MOVE":
            till = unquote(urlsplit(req.headers["destination"]).path)[len(ROT):]
            finns = self.filer.get(rel)
            if not finns:
                return httpx.Response(404)
            if f'"{finns[1]}"' != req.headers.get("if-match", f'"{finns[1]}"'):
                return httpx.Response(412)
            if till in self.filer and req.headers.get("overwrite") == "F":
                return httpx.Response(412)
            self.filer[till] = self.filer.pop(rel)
            return httpx.Response(201)
        if req.method == "DELETE":
            finns = self.filer.get(rel)
            if rel not in self.filer:
                return httpx.Response(404)
            if finns and "if-match" in req.headers and f'"{finns[1]}"' != req.headers["if-match"]:
                return httpx.Response(412)
            del self.filer[rel]
            self.papperskorg[f"{rel.rsplit('/', 1)[-1]}.d{next(self.nr)}"] = rel
            return httpx.Response(204)
        if req.method == "MKCOL":
            if rel in self.filer:
                return httpx.Response(405)
            self.filer[rel] = None
            return httpx.Response(201)
        return httpx.Response(400)


@pytest.fixture
def dav():
    return FakeDav()


def mal(dav, losen=LOSEN):
    return NextcloudMal("https://moln.example", "diarium-spegel", losen, "Diarium", transport=httpx.MockTransport(dav))


def test_list_put_get_move_delete_och_etag(dav):
    m = mal(dav)
    data = "Ärende för åk 4".encode()
    sha = hashlib.sha256(data).hexdigest()
    etag = m.put("Ärenden/Ärende.md", data, sha, if_none_match=True)
    assert etag and dav.filer["Diarium/Ärenden/Ärende.md"][0] == data
    with pytest.raises(Konflikt):
        m.put("Ärenden/Ärende.md", data, sha, if_none_match=True)  # finns redan
    with pytest.raises(Konflikt):
        m.put("Ärenden/Ärende.md", b"nytt", hashlib.sha256(b"nytt").hexdigest(), if_match="fel-etag")
    etag2 = m.put("Ärenden/Ärende.md", b"nytt", hashlib.sha256(b"nytt").hexdigest(), if_match=etag)
    assert etag2 != etag
    poster = m.list("Ärenden/")
    assert [(p.sokvag, p.mapp, p.etag, p.storlek) for p in poster] == [("Ärenden/Ärende.md", False, etag2, 4)]
    assert poster[0].sha256 == hashlib.sha256(b"nytt").hexdigest()  # servern känner kontrollsumman
    rot = m.list("")
    assert [(p.sokvag, p.mapp) for p in rot] == [("Ärenden/", True)]
    assert m.get("Ärenden/Ärende.md") == (b"nytt", etag2)
    assert m.stat("Ärenden/finns-inte.md") is None
    assert m.mkdir("Ärenden/2027/") is True and m.mkdir("Ärenden/2027/") is False
    with pytest.raises(Konflikt):
        m.move("Ärenden/Ärende.md", "Ärenden/2027/Ärende.md", "fel-etag")
    m.move("Ärenden/Ärende.md", "Ärenden/2027/Ärende.md", etag2)
    assert "Diarium/Ärenden/2027/Ärende.md" in dav.filer
    m.put("Ärenden/annan.md", b"x", hashlib.sha256(b"x").hexdigest())
    with pytest.raises(Konflikt):  # Overwrite: F
        m.move("Ärenden/annan.md", "Ärenden/2027/Ärende.md", None)
    with pytest.raises(Konflikt):
        m.delete("Ärenden/2027/Ärende.md", if_match="fel-etag")
    m.delete("Ärenden/2027/Ärende.md", if_match=etag2)
    m.delete("Ärenden/2027/Ärende.md")  # finns inte: inget fel
    assert all(a[0] != "PROPFIND" or "infinity" not in a[1] for a in dav.anrop)


def test_put_strommar_fran_en_fil(dav, tmp_path):
    p = tmp_path / "f.pdf"
    p.write_bytes(b"%PDF-1.4 data")
    mal(dav).put("Ärenden/f.pdf", str(p), hashlib.sha256(b"%PDF-1.4 data").hexdigest())
    assert dav.filer["Diarium/Ärenden/f.pdf"][0] == b"%PDF-1.4 data"


def test_purge_tomer_papperskorgen_och_gamla_versioner(dav):
    m = mal(dav)
    e = m.put("Ärenden/a.md", b"1", hashlib.sha256(b"1").hexdigest())
    m.put("Ärenden/a.md", b"2", hashlib.sha256(b"2").hexdigest(), if_match=e)
    fid = dav.filer["Diarium/Ärenden/a.md"][2]
    assert dav.versioner[fid]
    e2 = m.put("Ärenden/b.md", b"b", hashlib.sha256(b"b").hexdigest())
    m.delete("Ärenden/b.md", if_match=e2)
    assert list(dav.papperskorg.values()) == ["Diarium/Ärenden/b.md"]
    assert m.purge(["Ärenden/a.md", "Ärenden/b.md"]) == []
    assert dav.papperskorg == {} and dav.versioner[fid] == []


def test_fel_inloggning_nere_och_lösenordet_syns_inte(dav):
    with pytest.raises(Otillganglig) as e:
        mal(dav, "fel-losen").list("")
    assert "Inloggningen misslyckades" in str(e.value) and "fel-losen" not in str(e.value)
    dav.nere = True
    with pytest.raises(Otillganglig) as e:
        mal(dav).list("")
    assert LOSEN not in str(e.value) and LOSEN not in repr(e.value)
    dav.nere = False
    assert mal(dav, "fel-losen").testa() == ["Inloggningen misslyckades"]
    assert mal(dav).testa() == []
    assert "Diarium/.diariemapp-test" not in dav.filer and not dav.papperskorg
    del dav.filer["Diarium/"]
    assert mal(dav).testa() == ["Mappen finns inte"]


def test_skrivaren_mot_nextcloudmal(dav, env, monkeypatch):  # noqa: F811
    """Hela skrivaren mot WebDAV-servern: allt skrivs med rätt byte, andra körningen skriver inget."""
    import os
    from datetime import datetime, timezone
    from diarium import diariemapp
    from diarium.db import connect
    from diarium.store import Store
    _, db = env
    conn = connect(db)
    with conn:
        conn.execute("INSERT OR REPLACE INTO installning (nyckel, varde) VALUES ('diariemapp', 'pa')")
    monkeypatch.setattr(diariemapp, "_START", datetime(2020, 1, 1, tzinfo=timezone.utc))
    diariemapp._MAPPAR.clear()
    store = Store(os.environ["DIARIUM_STORE"])
    res = diariemapp.synka(conn, store, mal(dav))
    assert res["klar"] and res["nya"] > 20
    for rad in dav.filer["Diarium/Kontroll/MANIFEST.sha256"][0].decode().splitlines():
        sha, s = rad.split("  ", 1)
        assert hashlib.sha256(dav.filer["Diarium/" + s][0]).hexdigest() == sha
    dav.anrop.clear()
    res = diariemapp.synka(conn, store, mal(dav))
    assert res["klar"] and [a for a in dav.anrop if a[0] not in ("PROPFIND", "GET")] == []
    assert diariemapp.vakt_status(conn) == "ok"
    conn.close()


def test_avvisar_xml_med_doctype():
    bomb = (b'<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol">]>'
            b'<d:multistatus xmlns:d="DAV:"><d:response><d:href>/x</d:href></d:response></d:multistatus>')
    m = NextcloudMal("https://nc.test", "diarium-spegel", LOSEN, "Diarium",
                     transport=httpx.MockTransport(lambda req: httpx.Response(207, content=bomb)))
    try:
        with pytest.raises(Otillganglig):
            m.list("")
    finally:
        m.close()


def test_serverfel_ger_otillganglig_och_412_stannar_konflikt():
    """403/423/507/5xx ska stoppa körningen; 412 är en konflikt (granskningen 2026-12-17 M1)."""
    def ny(status):
        return NextcloudMal("https://moln.example", "anvandare", LOSEN, "Diarium",
                            transport=httpx.MockTransport(lambda req: httpx.Response(status)))
    for status in (403, 423, 507, 500):
        for metod in ("put", "delete", "move"):
            m = ny(status)
            try:
                with pytest.raises(Otillganglig):
                    if metod == "put":
                        m.put("a.md", b"x", hashlib.sha256(b"x").hexdigest())
                    elif metod == "delete":
                        m.delete("a.md")
                    else:
                        m.move("a.md", "b.md", None)
            finally:
                m.close()
    m = ny(412)
    try:
        with pytest.raises(Konflikt):
            m.put("a.md", b"x", hashlib.sha256(b"x").hexdigest())
        with pytest.raises(Konflikt):
            m.delete("a.md")
        with pytest.raises(Konflikt):
            m.move("a.md", "b.md", None)
    finally:
        m.close()
    m = ny(409)
    try:
        with pytest.raises(Otillganglig):
            m.delete("a.md")
    finally:
        m.close()
    m = ny(404)
    try:
        m.delete("a.md")  # redan borta: inget fel
    finally:
        m.close()


def test_purge_lamnar_kvar_nar_filid_nekas(dav):
    mal(dav).put("Ärenden/a.md", b"1", hashlib.sha256(b"1").hexdigest())

    def svar(req):
        if req.method == "PROPFIND" and unquote(req.url.path).endswith("/Ärenden/a.md"):
            return httpx.Response(403)
        return dav(req)
    m = NextcloudMal("https://moln.example", "diarium-spegel", LOSEN, "Diarium",
                     transport=httpx.MockTransport(svar))
    try:
        assert m.purge(["Ärenden/a.md"]) == ["Ärenden/a.md"]
    finally:
        m.close()


def test_utf16_doctype_avvisas_ocksa():
    bomb = ('<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE x [<!ENTITY a "aaaa">]>'
            '<d:multistatus xmlns:d="DAV:"><d:response><d:href>/x</d:href></d:response></d:multistatus>')
    for kodning in ("utf-16", "utf-16-le"):
        data = bomb.encode(kodning) if kodning == "utf-16" else b"\xff\xfe" + bomb.encode("utf-16-le")
        m = NextcloudMal("https://nc.test", "diarium-spegel", LOSEN, "Diarium",
                         transport=httpx.MockTransport(lambda req, d=data: httpx.Response(207, content=d)))
        try:
            with pytest.raises(Otillganglig):
                m.list("")
        finally:
            m.close()


def test_installningar_med_daliga_varden_avvisas(env, monkeypatch):  # noqa: F811
    from diarium import diariemapp_mal
    from diarium.db import connect
    _, db = env
    conn = connect(db)
    try:
        for typ, url, mapp in (("smb", "https://moln.example", "Diarium"),
                               ("nextcloud", "http://moln.example", "Diarium"),
                               ("nextcloud", "https://moln.example", "Diarium/../Annat"),
                               ("nextcloud", "https://moln.example", "Diarium/./Annat"),
                               ("nextcloud", "https://moln.example", "Diarium\\Annat")):
            with pytest.raises(ValueError):
                diariemapp_mal.skapa_mal(typ, url, "anv", "losen", mapp)
        with conn:
            for k in ("filserver_url", "filserver_anvandare", "filserver_losenord", "filserver_mapp", "filserver_typ"):
                conn.execute("DELETE FROM installning WHERE nyckel = ?", (k,))
        monkeypatch.setenv("DIARIUM_FILSERVER_URL", "http://moln.example")
        monkeypatch.setenv("DIARIUM_FILSERVER_ANVANDARE", "anv")
        monkeypatch.setenv("DIARIUM_FILSERVER_LOSENORD", "losen")
        monkeypatch.delenv("DIARIUM_FILSERVER_MAPP", raising=False)
        monkeypatch.delenv("DIARIUM_FILSERVER_TYP", raising=False)
        with pytest.raises(ValueError):
            diariemapp_mal.mal_fran_installningar(conn)
        monkeypatch.setenv("DIARIUM_FILSERVER_URL", "https://moln.example")
        monkeypatch.setenv("DIARIUM_FILSERVER_MAPP", "Diarium/..")
        with pytest.raises(ValueError):
            diariemapp_mal.mal_fran_installningar(conn)
        monkeypatch.setenv("DIARIUM_FILSERVER_MAPP", "Diarium")
        monkeypatch.setenv("DIARIUM_FILSERVER_TYP", "okand")
        with pytest.raises(ValueError):
            diariemapp_mal.mal_fran_installningar(conn)
    finally:
        conn.close()
