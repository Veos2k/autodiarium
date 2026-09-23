"""Content-addressed file store.

ponytail: enkel filesystem-lagring under objects/<sha[0:2]>/<sha>.
chmod 0o444 (read-only) efter skriv för write-once.
"""
import os
import hashlib
import shutil


class Store:
    def __init__(self, root):
        self.root = root
        os.makedirs(root, exist_ok=True)

    def path(self, sha256):
        return os.path.join(self.root, sha256[:2], sha256)

    def write(self, data, ursprungsnamn=None):
        """Skriv bytes, returnera sha256. Fel om filen redan finns."""
        sha = hashlib.sha256(data).hexdigest()
        p = self.path(sha)
        if os.path.exists(p):
            # Verify existing content matches
            with open(p, "rb") as f:
                existing = f.read()
            if hashlib.sha256(existing).hexdigest() != sha:
                raise ValueError(f"hash mismatch for {sha}")
            return sha
        # Write to temp then rename (atomic enough for ponytail)
        d = os.path.dirname(p)
        os.makedirs(d, exist_ok=True)
        tmp = p + ".tmp"
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, p)
        os.chmod(p, 0o444)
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

    def write_once(self, data):
        """Write-once: fails if file already exists."""
        sha = hashlib.sha256(data).hexdigest()
        p = self.path(sha)
        if os.path.exists(p):
            raise FileExistsError(f"file already exists: {sha}")
        d = os.path.dirname(p)
        os.makedirs(d, exist_ok=True)
        with open(p, "wb") as f:
            f.write(data)
        os.chmod(p, 0o444)
        return sha
