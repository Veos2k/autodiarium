"""Content-addressed file store.

ponytail: enkel filesystem-lagring under objects/<sha[0:2]>/<sha>.
chmod 0o444 (read-only) efter skriv för write-once.
"""
import os
import hashlib
import tempfile


class Store:
    def __init__(self, root):
        self.root = root
        os.makedirs(root, exist_ok=True)

    def path(self, sha256):
        return os.path.join(self.root, sha256[:2], sha256)

    def write(self, data):
        """Skriv bytes, returnera sha256. Samma innehåll ger samma sha (och skrivs bara en gång)."""
        sha = hashlib.sha256(data).hexdigest()
        p = self.path(sha)
        if os.path.exists(p):
            # Verify existing content matches
            with open(p, "rb") as f:
                existing = f.read()
            if hashlib.sha256(existing).hexdigest() != sha:
                raise ValueError(f"hash mismatch for {sha}")
            return sha
        # Egen temporär fil per skrivning: två samtidiga skrivningar av samma bytes får inte dela .tmp-namn
        # (granskningen 2026-12-16, fynd 1).
        d = os.path.dirname(p)
        os.makedirs(d, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=sha + ".", suffix=".tmp", dir=d)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            try:
                os.replace(tmp, p)
            except OSError:
                # En annan skrivning kan ha hunnit lägga filen först; samma sha betyder samma innehåll.
                if not os.path.exists(p):
                    raise
                with open(p, "rb") as f:
                    if hashlib.sha256(f.read()).hexdigest() != sha:
                        raise ValueError(f"hash mismatch for {sha}")
            os.chmod(p, 0o444)
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass
        return sha

    def read(self, sha256):
        p = self.path(sha256)
        if not os.path.exists(p):
            raise FileNotFoundError(sha256)
        with open(p, "rb") as f:
            data = f.read()
        # Verify hash
        actual = hashlib.sha256(data).hexdigest()
        if actual != sha256:
            raise ValueError(f"hash mismatch: expected {sha256}, got {actual}")
        return data

    def exists(self, sha256):
        return os.path.exists(self.path(sha256))



def get_store():
    """Hämta Store med rätt root-path."""
    root = os.environ.get("DIARIUM_STORE", "data/objects")
    return Store(root)
