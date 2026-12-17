#!/usr/bin/env python3
"""Scarica e decifra un file di un pacchetto dati-<paese> (di norma il grafo nm.tar.gz) per le prove
del motore in CI: i pacchetti sono pubblicati solo cifrati (formato NMENC1, chiave per file derivata
dalla chiave madre DATA_MASTER_KEY, la stessa del server licenze).

  DATA_MASTER_KEY=... python3 grafo_cifrato.py <paese> [<file>] [--dir <cartella>] > nm.tar.gz

Legge manifest-cifrato.json della release dati-<paese> di navmaster-rilasci, scarica i pezzi cifrati
in <cartella> (--dir, di base una cartella temporanea; con --keep restano) e scrive il file in chiaro
su stdout, blocco per blocco (nessuna copia intera in chiaro sul disco: `| tar -xz -C <dir>`).
Con --local <cartella> non scarica: usa i pezzi e manifest-cifrato.json già lì (prove del programma).
"""
import argparse
import base64
import hashlib
import hmac
import json
import os
import struct
import subprocess
import sys
import tempfile
import urllib.request

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

RELEASES = "https://github.com/francescobuzle-a11y/navmaster-rilasci/releases/download"
MAGIC = b"NMENC1"


def chiave(master_b64: str, region: str, key_id: str, file: str) -> bytes:
    ikm = base64.b64decode(master_b64)
    prk = hmac.new(b"navmaster-dati-v1", ikm, hashlib.sha256).digest()
    return hmac.new(prk, f"{region}|{key_id}|{file}".encode() + b"\x01", hashlib.sha256).digest()


def scarica(url: str, dest: str, size: int, sha: str):
    """curl con tentativi (GitHub risponde 5xx ogni tanto); controlla dimensione e sha256."""
    for t in range(1, 5):
        r = subprocess.run(["curl", "-fsSL", "--retry", "6", "--retry-delay", "20", "-o", dest, url])
        if r.returncode == 0 and os.path.getsize(dest) == size and sha256(dest) == sha:
            return
        print(f"scaricamento di {url} fallito (tentativo {t})", file=sys.stderr)
    raise SystemExit(f"{url}: non scaricato o danneggiato")


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


class Pezzi:
    """I pezzi cifrati letti uno dopo l'altro come un solo flusso."""

    def __init__(self, paths):
        self.paths = list(paths)
        self.cur = open(self.paths.pop(0), "rb")

    def read(self, n: int) -> bytes:
        buf = b""
        while len(buf) < n and self.cur is not None:
            b = self.cur.read(n - len(buf))
            if b:
                buf += b
                continue
            self.cur.close()
            self.cur = open(self.paths.pop(0), "rb") if self.paths else None
        return buf


def decifra(paths, key: bytes, out):
    src = Pezzi(paths)
    header = src.read(24)
    if header[:6] != MAGIC or header[6] != 1:
        raise SystemExit("non è un file NMENC1")
    chunk = 1 << header[7]
    size = struct.unpack(">Q", header[8:16])[0]
    prefix = header[16:24]
    aes = AESGCM(key)
    blocks = max(1, (size + chunk - 1) // chunk)
    n = 0
    for i in range(blocks):
        last = i == blocks - 1
        want = min(chunk, size - i * chunk) + 16
        data = aes.decrypt(prefix + struct.pack(">I", i), src.read(want), header + struct.pack(">I", i) + (b"\x01" if last else b"\x00"))
        out.write(data)
        n += len(data)
    if src.read(1):
        raise SystemExit("dati in più dopo l'ultimo blocco")
    if n != size:
        raise SystemExit(f"{n} byte invece di {size}")
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("region")
    ap.add_argument("file", nargs="?", default="nm.tar.gz")
    ap.add_argument("--dir", help="dove scaricare i pezzi cifrati")
    ap.add_argument("--keep", action="store_true", help="non cancellare i pezzi scaricati")
    ap.add_argument("--local", help="cartella con manifest-cifrato.json e i pezzi già scaricati (nessuna rete)")
    a = ap.parse_args()
    master = os.environ.get("DATA_MASTER_KEY") or sys.exit("DATA_MASTER_KEY mancante")
    if a.local:
        d = a.local
        manifest = json.load(open(os.path.join(d, "manifest-cifrato.json")))
    else:
        d = a.dir or tempfile.mkdtemp(prefix="nmenc-")
        os.makedirs(d, exist_ok=True)
        base = f"{RELEASES}/dati-{a.region}"
        with urllib.request.urlopen(f"{base}/manifest-cifrato.json") as r:
            manifest = json.load(r)
    f = next((x for x in manifest["files"] if x["file"] == a.file), None) or sys.exit(f"{a.file} non è nel pacchetto {a.region}")
    if f.get("enc") != "nmenc1":
        raise SystemExit(f"{a.file}: formato {f.get('enc')} non gestito")
    paths = []
    for p in f["parts"]:
        path = os.path.join(d, p["name"])
        if not a.local and not (os.path.exists(path) and os.path.getsize(path) == p["size"] and sha256(path) == p["sha256"]):
            scarica(f"{base}/{p['name']}", path, p["size"], p["sha256"])
        paths.append(path)
    key = chiave(master, a.region, f["key"], a.file)
    n = decifra(paths, key, sys.stdout.buffer)
    sys.stdout.buffer.flush()
    print(f"{a.region}/{a.file}: {n / 1e6:.1f} MB in chiaro da {len(paths)} pezzi (chiave {f['key']})", file=sys.stderr)
    if not a.local and not a.keep:
        for p in paths:
            os.remove(p)


if __name__ == "__main__":
    main()
