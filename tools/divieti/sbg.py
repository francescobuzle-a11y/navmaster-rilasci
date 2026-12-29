#!/usr/bin/env python3
"""Scrive at-sbg.json: i divieti del Land Salisburgo che l'archivio stradale (GIP, fermo all'edizione 26.04) non ha.

Le ordinanze dicono «dal km … al km …». Dove cade un km lo dicono i cippi del GIP (pacchetto C, CC BY 4.0), la forma della strada OpenStreetMap: il
tratto si taglia qui una volta sola, perché in Austria la stessa sigla (L102, L242) è di strade diverse in Länder diversi. L'elenco del Land è in
ELENCO; quando cambia si corregge DIVIETI a mano e si rifà:
    python3 sbg.py austria-latest.osm.pbf gip_reference_ogd.gpkg        (da https://open.gip.gv.at/ogd/C_gip_reference_ogd.zip)"""
import json, os, re, sqlite3, struct, sys

import colloca, geo

ELENCO = "https://www.salzburg.gv.at/fileadmin/Dateien/Verkehr/Verkehrsrecht-KFZPruefstelle/lkw-fahrverbote.pdf"
ZQ = "ausgenommen Ziel- und Quellverkehr "
BH_JO, AT_FUORI = "BH St. Johann im Pongau 29.03.2011, 30406-367/2864/27-2011", "B320: gilt für Fahrten mit Quelle und Ziel außerhalb des Bundesgebietes"
# asse: l'edge_sequence_short_id della strada fra i cippi del GIP. Tutti nei due sensi: L102 e L242 «in beiden Fahrtrichtungen» (LGBl., § 1); per
# B159 e B320 l'elenco del Land non nomina un senso, e un divieto in un senso solo lo direbbe
DIVIETI = [
    {"id": "L102", "strada": "L102", "t": 7.5, "km": [0.1, 17.38], "asse": 244675, "ordinanza": "LGBl. Nr. 21/2026", "testo": "L102: " + ZQ + "Land Salzburg, Bezirke Braunau, Vöcklabruck, Ried, acht bayerische Gemeinden"},
    {"id": "L242", "strada": "L242", "t": 7.5, "km": [0.0, 1.628], "asse": 244620, "ordinanza": "LGBl. Nr. 22/2026", "testo": "L242: " + ZQ + "Land Salzburg, Bezirke Braunau, Vöcklabruck, Ried, acht bayerische Gemeinden"},
    {"id": "B159", "strada": "B159", "t": 3.5, "km": [14.72, 21.25], "asse": 194181, "ordinanza": "BH Hallein 01.06.2004, 367/5130/38-2010", "testo": "B159: " + ZQ + "Kuchl, Golling, St. Koloman"},
    # da Altenmarkt a Radstadt la mappa la chiama B99, che fa la stessa strada: con un numero solo quei 4,7 km restavano fuori
    {"id": "B320 ovest", "strada": "B99", "t": 3.5, "km": [0.045, 4.75], "asse": 229341, "ordinanza": BH_JO, "testo": AT_FUORI, "solo_zona": True},
    {"id": "B320 est", "strada": "B320", "t": 3.5, "km": [4.75, 13.088], "asse": 229341, "ordinanza": BH_JO, "testo": AT_FUORI, "solo_zona": True},
]


def cippi(gpkg, asse):
    """I cippi di una strada: (km scritto sul cippo, lon, lat). Quelli con una barra («1/2,6») sono punti di servizio, non cippi."""
    out = []
    for g, n in sqlite3.connect(f"file:{gpkg}?mode=ro", uri=True).execute('SELECT geom, feature_name FROM "REFERENCE_POINT" WHERE edge_sequence_short_id=? ORDER BY outgoing_meter', (asse,)):
        if re.fullmatch(r"\d+,\d+", n or ""): out.append((float(n.replace(",", ".")), *struct.unpack("<dd", g[8 + (0, 32, 48, 48, 64)[g[3] >> 1 & 7] + 5:][:16])))
    return out


def main():
    pbf, gpkg = sys.argv[1:]; righe = []
    pietre = {d["id"]: cippi(gpkg, d["asse"]) for d in DIVIETI}
    vie = colloca.leggi(pbf, None, [{"strada": d["strada"]} for d in DIVIETI], [])[0]
    for d in DIVIETI:
        c = pietre[d["id"]]; g = geo.Griglia()
        for p, q in zip(c, c[1:]): g.metti(p[1:], q[1:], None)
        # solo le vie lungo i cippi: le omonime degli altri Länder no
        qui = [v for v in vie if d["strada"] in v.sigle and not v.tag["highway"].endswith("_link") and any(True for _ in g.vicini(v.punti[len(v.punti) // 2], 150))]
        r = colloca.Righello(qui); punti = [(s, k, 80, 1.0) for k, *p in c for s in [r.dove(p, 40)] if s is not None]
        if r.altri or not r.tara(punti) or len(r.buoni) < .9 * sum(d["km"][0] <= x[0] <= d["km"][1] for x in c): raise SystemExit(f"{d['id']}: la strada della mappa e i cippi non tornano ({len(r.buoni)} su {len(c)}, {len(r.altri)} pezzi staccati)")
        x = {}; l = colloca.linea_dai_km(x, r, qui, *d["km"])
        if len(l) != 1 or abs(geo.lunga(l[0]) / 1000 - d["km"][1] + d["km"][0]) > .2: raise SystemExit(f"{d['id']}: il tratto tagliato non è lungo quanto dice l'ordinanza")
        # dove la strada si divide, un senso per parte (la piazza di Golling, le rotonde), il righello segue un ramo solo: il divieto è anche dell'altro
        sotto = geo.Griglia(); [sotto.metti(p, q, None) for p, q in zip(l[0], l[0][1:])]; da, a = sorted(r.metro(k)[0] for k in d["km"])
        rami = []
        for v in qui:
            s = r.dove(v.punti[len(v.punti) // 2], 400)
            if s is not None and da < s < a and all(any(True for _ in g.vicini(p, 90)) for p in v.punti) and any(not any(True for _ in sotto.vicini(p, 8)) for p in [((p[0] + q[0]) / 2, (p[1] + q[1]) / 2) for p, q in zip(v.punti, v.punti[1:])]): l.append(v.punti); rami.append(v.id)
        righe.append({**{k: x for k, x in d.items() if k != "asse"}, "linee": [[[round(a, 6), round(b, 6)] for a, b in x] for x in l]})
        print(f"{d['id']}: {geo.lunga(l[0]):.0f} m e {sum(map(geo.lunga, l[1:])):.0f} degli altri rami {rami}, {len(r.buoni)} cippi buoni su {len(c)}, il più vicino a un capo sta a {x['_lontano']} m; da {l[0][0][1]:.5f},{l[0][0][0]:.5f} a {l[0][-1][1]:.5f},{l[0][-1][0]:.5f}")
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "at-sbg.json"), "w", encoding="utf8") as f:
        f.write(json.dumps({"fonte": "Land Salzburg, LKW-Fahrverbote, 28.07.2026", "indirizzo": ELENCO, "km": "GIP, Geoland.at, CC BY 4.0", "divieti": "@"}, ensure_ascii=False).replace('"@"', "[\n" + ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in righe) + "\n]") + "\n")


if __name__ == "__main__":
    main()
