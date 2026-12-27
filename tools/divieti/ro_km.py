#!/usr/bin/env python3
"""Scrive ro-km.json: punti di km certi sulle strade nazionali rumene, dal rilievo del rumore (END 2022) di CNAIR.

Fonte: data.gov.ro, «majorroadsource299» (GeoPackage, EPSG:3035), CC BY 4.0. È un'edizione chiusa: si rifà solo quando ne
esce un'altra. Uso: ro_km.py majorroadsource299_outsideagg.gpkg"""
import json, math, os, re, sqlite3, struct, sys

a, f = 6378137.0, 1 / 298.257222101
e2 = 2 * f - f * f; e = math.sqrt(e2); la0, lo0 = math.radians(52), math.radians(10)


def q(p):
    s = math.sin(p); return (1 - e2) * (s / (1 - e2 * s * s) - math.log((1 - e * s) / (1 + e * s)) / (2 * e))


qp = q(math.pi / 2); Rq = a * math.sqrt(qp / 2); b0 = math.asin(q(la0) / qp)
D = a * math.cos(la0) / math.sqrt(1 - e2 * math.sin(la0) ** 2) / (Rq * math.cos(b0))


def gradi(E, N):
    """Da EPSG:3035 (Lambert equivalente) a longitudine e latitudine."""
    x, y = E - 4321000, N - 3210000; r = math.hypot(x / D, D * y); C = 2 * math.asin(r / 2 / Rq)
    b = math.asin(math.cos(C) * math.sin(b0) + D * y * math.sin(C) * math.cos(b0) / r)
    lo = lo0 + math.atan2(x * math.sin(C), D * r * math.cos(b0) * math.cos(C) - D * D * y * math.sin(b0) * math.sin(C))
    p = b + (e2 / 3 + 31 * e2 ** 2 / 180 + 517 * e2 ** 3 / 5040) * math.sin(2 * b) + (23 * e2 ** 2 / 360 + 251 * e2 ** 3 / 3780) * math.sin(4 * b)
    return round(math.degrees(lo), 5), round(math.degrees(p + 761 * e2 ** 3 / 45360 * math.sin(6 * b)), 5)


def linee(g):
    out = []; testa = 8 + [0, 32, 48, 48, 64][(g[3] >> 1) & 7]
    def leggi(o):
        en = "<" if g[o] == 1 else ">"; t, n = struct.unpack_from(en + "2I", g, o + 1); o += 9
        if t & 0xff == 2: out.append([struct.unpack_from(en + "2d", g, o + 16 * i) for i in range(n)]); return o + 16 * n
        for _ in range(n): o = leggi(o)
        return o
    leggi(testa); return out


punti = []
for strada, nome, g in sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True).execute(
        "select roadNationalCode, roadName_localName, centrelineGeometry from MajorRoadSource"):
    m = re.search(r"km ([\d.]+) - km ([\d.]+)", nome)
    if not m: continue
    k0, k1 = float(m[1]), float(m[2]); ll = linee(g); tot = sum(math.dist(p, r) for l in ll for p, r in zip(l, l[1:]))
    # la linea dev'essere lunga come i km che dice, in un pezzo solo: se no non è un punto certo
    if len(ll) != 1 or k1 - k0 < .3 or abs(tot / 1000 / (k1 - k0) - 1) > .06: continue
    n = max(1, round((k1 - k0) / 3)); passi = [tot * i / n for i in range(n + 1)]; s = 0.0
    for p, r in zip(ll[0], ll[0][1:]):
        d = math.dist(p, r)
        while passi and passi[0] <= s + d + 1e-6 and d:
            t = (passi[0] - s) / d; punti.append((strada, round(k0 + (k1 - k0) * passi[0] / tot, 3), gradi(p[0] + (r[0] - p[0]) * t, p[1] + (r[1] - p[1]) * t))); passi.pop(0)
        s += d
fuori = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ro-km.json")
json.dump({"fonte": "CNAIR, hărți de zgomot 2022, data.gov.ro, CC BY 4.0", "punti": sorted(set(punti))}, open(fuori, "w"), separators=(",", ":"), ensure_ascii=False)
print(len(set(punti)), "punti,", len({p[0] for p in punti}), "strade")
