#!/usr/bin/env python3
"""Scrive at-gip.json.gz: i divieti per i camion dell'archivio stradale austriaco (GIP, data.gv.at, CC BY 4.0).

L'archivio intero (IDF) pesa parecchi GB; qui se ne leggono solo le tabelle che servono, a pezzi, dal mezzo dello zip. È
fermo all'edizione 26.04 fino al 2027: si rifà a mano quando esce la prossima, non a ogni mappa. Uso: gip.py [cartella]
(la cartella tiene le tabelle piccole e link.json fra una prova e l'altra)."""
import csv, gzip, io, json, os, re, struct, subprocess, sys, time, zipfile, zlib

URL = "https://open.gip.gv.at/ogd/A_routingexport_OGD_split.zip"
AGENTE = "road-restriction-check/1.0"


class Remoto(io.RawIOBase):
    """Un file lontano letto a pezzi, quanto basta a zipfile per trovarne l'indice."""

    def __init__(self, url):
        self.url, self.p = url, 0
        t = subprocess.run(["curl", "-sIfL", "-A", AGENTE, url], capture_output=True, text=True, check=True).stdout
        self.n = int(re.findall(r"(?i)content-length:\s*(\d+)", t)[-1])

    def seekable(self): return True
    def readable(self): return True
    def tell(self): return self.p
    def seek(self, o, w=0): self.p = o if w == 0 else self.p + o if w == 1 else self.n + o; return self.p

    def pezzo(self, a, b):
        for _ in range(4):
            r = subprocess.run(["curl", "-sf", "-m", "300", "-A", AGENTE, "-r", f"{a}-{b - 1}", self.url], capture_output=True).stdout
            if len(r) == b - a: return r
            time.sleep(3)
        raise SystemExit("scarico interrotto")

    def read(self, n=-1):
        b = self.n if n is None or n < 0 else min(self.n, self.p + n)
        if b <= self.p: return b""
        r = self.pezzo(self.p, b); self.p = b; return r

    def readinto(self, buf):
        r = self.read(len(buf)); buf[:len(r)] = r; return len(r)


def righe(f, z, nome):
    """Le righe di una tabella dello zip, a gruppi, senza tenerla né sul disco né in memoria."""
    i = z.getinfo(nome); f.seek(i.header_offset); h = f.read(30); a, b = struct.unpack("<HH", h[26:30])
    o = i.header_offset + 30 + a + b; fine = o + i.compress_size; d = zlib.decompressobj(-15); resto = b""
    while o < fine:
        q = min(48 << 20, fine - o); resto += d.decompress(f.pezzo(o, o + q)); o += q
        gruppo = resto.split(b"\n"); resto = gruppo.pop(); yield gruppo
        print(nome, round((fine - o) / 1e6), "MB restano", flush=True)
    if resto: yield [resto]


def tabella(testo):
    k = None
    for r in csv.reader(io.StringIO(testo.lstrip("﻿")), delimiter=";"):
        if r and r[0] == "atr": k = r
        elif r and r[0] == "rec": yield dict(zip(k, r))


def tratti(f, z, voluti):
    """Le linee dei tratti voluti: {link: {nome, breve, linea}}."""
    link, nodi, punti = {}, {}, {}
    for g in righe(f, z, "idf_LINK.txt"):
        for l in g:
            if l[5:41] in voluti and l.startswith(b"rec;"):
                c = next(csv.reader([l.decode("utf8", "replace").strip()], delimiter=";"))
                link[c[1]] = {"a": c[3], "b": c[5], "nome": c[9], "breve": c[10]}; nodi[c[3].encode()] = nodi[c[5].encode()] = None
    for g in righe(f, z, "idf_NODE.txt"):
        for l in g:
            if l[5:41] in nodi: c = l.split(b";"); nodi[l[5:41]] = (round(float(c[4]), 6), round(float(c[5]), 6))
    for g in righe(f, z, "idf_LINK_COORDINATE.txt"):
        for l in g:
            c = l.split(b";", 9)
            if len(c) > 8 and c[3][1:37] in voluti: punti.setdefault(c[3][1:37].decode(), []).append((int(c[8]), float(c[5]), float(c[6])))
    for k, v in link.items(): v["linea"] = [nodi[v["a"].encode()]] + [(x, y) for _, x, y in sorted(punti.get(k, []))] + [nodi[v["b"].encode()]]
    return link


def sensi(divieto, legame):
    """I sensi vietati su un tratto. TRUCK_RESTRICTION_DIRECTION usa LUT_DIRECTION del manuale GIP (0 contro, 1 nel verso, 2 tutti e due): l'Alta Austria
    e parte di Vienna scrivono 2 e nominano ogni tratto una volta sola; il 28/12/2026 la B156 era vietata solo verso nord."""
    return (1, -1) if divieto["TRUCK_RESTRICTION_DIRECTION"] == "2" else (1,) if legame["EDGE_DIRECTION"] == "1" else (-1,)


def main():
    q = sys.argv[1] if len(sys.argv) > 1 else None; f = z = None
    def testo(n):
        nonlocal f, z
        p = q and os.path.join(q, n)
        if p and os.path.exists(p): return open(p, encoding="utf8").read()
        if z is None: f = Remoto(URL); z = zipfile.ZipFile(f)
        t = z.read(n).decode("utf8")
        if p: open(p, "w", encoding="utf8").write(t)
        return t
    divieti = {r["OBJECT_ID"]: r for r in tabella(testo("idf_TRUCK_RESTRICTION.txt"))}
    legami = list(tabella(testo("idf_LINK_2_TRUCK_RESTRICTION.txt")))
    p = q and os.path.join(q, "link.json")
    if p and os.path.exists(p): link = json.load(open(p, encoding="utf8"))
    else:
        if z is None: f = Remoto(URL); z = zipfile.ZipFile(f)
        link = tratti(f, z, {l["LINK_ID"].encode() for l in legami})
        if p: json.dump(link, open(p, "w", encoding="utf8"), ensure_ascii=False)
    versi = {}
    for l in legami: versi.setdefault((l["REFERENCE_OBJECT_ID"], l["LINK_ID"]), set()).update(sensi(divieti[l["REFERENCE_OBJECT_ID"]], l))
    out = {}
    for (d, k), v in versi.items():
        if k in link and None not in link[k]["linea"]:
            out.setdefault((d, 0 if len(v) == 2 else min(v), link[k]["breve"]), []).append([[round(x, 5), round(y, 5)] for x, y in link[k]["linea"]])
    dati = [{"id": f"{d}{'+' if v > 0 else '-' if v < 0 else ''} {b}".strip(), "codice": divieti[d]["TRUCK_RESTRICTION_ID"], "nome": divieti[d]["NAME_TEXT"], "classe": int(divieti[d]["TRUCK_TYPE"] or 0),
             "strada": b, "verso": v, "linee": l} for (d, v, b), l in sorted(out.items())]
    fuori = os.path.join(os.path.dirname(os.path.abspath(__file__)), "at-gip.json.gz")
    with open(fuori, "wb") as g, gzip.GzipFile(fileobj=g, mode="wb", mtime=0) as h: h.write(json.dumps({"fonte": "GIP Österreich 26.04, data.gv.at, CC BY 4.0", "divieti": dati}, ensure_ascii=False, separators=(",", ":")).encode())
    print(len(divieti), "divieti,", len(dati), "righe,", len(link), "tratti,", os.path.getsize(fuori), "byte")


if __name__ == "__main__":
    main()
