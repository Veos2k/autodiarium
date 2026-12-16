"""FakeMal: en filserver i minnet för diariemappens tester (03-spec §14). Etags, villkor (Konflikt), purge-anrop
och en strömbrytare för Otillganglig. Mappens etag ändras när något under den ändras, som i Nextcloud."""
import hashlib
import itertools

from diarium.diariemapp_mal import Konflikt, Mal, Otillganglig, Post

_NR = itertools.count(1)


class FakeMal(Mal):
    def __init__(self, namn="fake"):
        self.namn = namn
        self.filer = {}      # sökväg -> (bytes, etag)
        self.mappar = {"": "e0"}  # sökväg med / på slutet -> etag ("" = roten)
        self.anrop = []      # (metod, sökväg)
        self.purgade = []
        self.nere = False
        self.nere_efter = None  # så många skrivningar till, sedan Otillganglig
        self.kontrollsumma = False  # sant: listningen har sha256 (som Nextcloud med OC-Checksum)

    # --- hjälp ---
    def _etag(self):
        return f"e{next(_NR)}"

    def _rord(self, sokvag):
        delar = sokvag.rstrip("/").split("/")
        for i in range(len(delar)):
            self.mappar["/".join(delar[:i]) + "/" if i else ""] = self._etag()

    def _kolla(self, metod, sokvag, skriv=False):
        if self.nere:
            raise Otillganglig("Filservern svarar inte (ConnectError).")
        if skriv and self.nere_efter is not None:
            if self.nere_efter <= 0:
                self.nere = True
                raise Otillganglig("Filservern svarar inte (ConnectError).")
            self.nere_efter -= 1
        self.anrop.append((metod, sokvag))

    @property
    def skrivningar(self):
        return [a for a in self.anrop if a[0] in ("PUT", "MOVE", "DELETE", "MKCOL")]

    def foralder(self, sokvag):
        s = sokvag.rstrip("/")
        return s.rsplit("/", 1)[0] + "/" if "/" in s else ""

    # --- för testerna: en människa gör något i mappen ---
    def lagg(self, sokvag, data):
        for i, _ in enumerate(sokvag.split("/")[:-1]):
            m = "/".join(sokvag.split("/")[:i + 1]) + "/"
            self.mappar.setdefault(m, self._etag())
        self.filer[sokvag] = (data, self._etag())
        self._rord(sokvag)

    def data(self, sokvag):
        return self.filer[sokvag][0]

    # --- Mal ---
    def list(self, sokvag=""):
        self._kolla("PROPFIND", sokvag)
        if sokvag and sokvag not in self.mappar:
            return []
        ut = []
        for s, (d, e) in self.filer.items():
            if self.foralder(s) == sokvag:
                ut.append(Post(s, False, e, len(d), hashlib.sha256(d).hexdigest() if self.kontrollsumma else None))
        for m, e in self.mappar.items():
            if m and self.foralder(m) == sokvag:
                ut.append(Post(m, True, e, 0, None))
        return ut

    def stat(self, sokvag):
        self._kolla("PROPFIND0", sokvag)
        if sokvag in self.filer:
            d, e = self.filer[sokvag]
            return Post(sokvag, False, e, len(d), None)
        if sokvag in self.mappar:
            return Post(sokvag, True, self.mappar[sokvag])
        return None

    def get(self, sokvag):
        self._kolla("GET", sokvag)
        if sokvag not in self.filer:
            raise Konflikt("finns inte")
        return self.filer[sokvag]

    def put(self, sokvag, fil, sha256, if_match=None, if_none_match=False):
        self._kolla("PUT", sokvag, skriv=True)
        if not isinstance(fil, (bytes, bytearray)):
            with open(fil, "rb") as f:
                fil = f.read()
        assert hashlib.sha256(fil).hexdigest() == sha256, "fel kontrollsumma"
        if self.foralder(sokvag) not in self.mappar:
            raise Konflikt("mappen saknas")
        if if_none_match and sokvag in self.filer:
            raise Konflikt("finns redan")
        if if_match and (sokvag not in self.filer or self.filer[sokvag][1] != if_match):
            raise Konflikt("etag")
        e = self._etag()
        self.filer[sokvag] = (bytes(fil), e)
        self._rord(sokvag)
        return e

    def move(self, fran, till, if_match):
        self._kolla("MOVE", fran, skriv=True)
        if fran not in self.filer or (if_match and self.filer[fran][1] != if_match):
            raise Konflikt("etag")
        if till in self.filer or self.foralder(till) not in self.mappar:
            raise Konflikt("upptaget")
        self.filer[till] = self.filer.pop(fran)
        self._rord(fran)
        self._rord(till)
        return self.filer[till][1]

    def delete(self, sokvag, if_match=None):
        self._kolla("DELETE", sokvag, skriv=True)
        if sokvag in self.filer:
            if if_match and self.filer[sokvag][1] != if_match:
                raise Konflikt("etag")
            del self.filer[sokvag]
            self._rord(sokvag)
        elif sokvag in self.mappar:
            for s in [s for s in self.filer if s.startswith(sokvag)]:
                del self.filer[s]
            for m in [m for m in self.mappar if m.startswith(sokvag)]:
                del self.mappar[m]
            self._rord(self.foralder(sokvag) + "x")

    def mkdir(self, sokvag):
        self._kolla("MKCOL", sokvag, skriv=True)
        if sokvag in self.mappar:
            return False
        if self.foralder(sokvag) not in self.mappar:
            raise Konflikt("föräldern saknas")
        self.mappar[sokvag] = self._etag()
        self._rord(sokvag)
        return True

    def purge(self, sokvagar):
        self.purgade.extend(sokvagar)
        return []

    def testa(self):
        return ["Filservern svarar inte"] if self.nere else []
