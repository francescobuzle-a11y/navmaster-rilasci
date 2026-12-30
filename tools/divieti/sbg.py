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
BH_SL, SOLO_TRANSITO = "BH Salzburg-Umgebung 16.03.2011, 30306-367-10324/18-2011", "gilt für Fahrten mit Quelle und Ziel außerhalb des Bundesgebietes"
# asse: l'edge_sequence_short_id della strada fra i cippi del GIP. Nei due sensi dove non c'è `verso`: L102, L242, L225, L247 e la B99 «in beiden
# Fahrtrichtungen»; per B159, B320 e L267 l'elenco del Land non nomina un senso, e un divieto in un senso solo lo direbbe. `verso` -1: solo verso i km che calano.
# `massa`: vieta i «Fahrzeuge» oltre un peso, e conta quello vero (cartello 9c); per i «Lastkraftfahrzeuge» (7a) conta sempre il massimo ammesso, anche se il
# testo dice solo «Gesamtgewicht» (§ 52 StVO). Quando i cippi di oggi e i posti nominati non coincidono valgono i posti: la strada è stata rimisurata
DIVIETI = [
    {"id": "L102", "strada": "L102", "t": 7.5, "km": [0.1, 17.38], "asse": 244675, "ordinanza": "LGBl. Nr. 21/2026", "testo": "L102: " + ZQ + "Land Salzburg, Bezirke Braunau, Vöcklabruck, Ried, acht bayerische Gemeinden"},
    {"id": "L242", "strada": "L242", "t": 7.5, "km": [0.0, 1.628], "asse": 244620, "ordinanza": "LGBl. Nr. 22/2026", "testo": "L242: " + ZQ + "Land Salzburg, Bezirke Braunau, Vöcklabruck, Ried, acht bayerische Gemeinden"},
    {"id": "B159", "strada": "B159", "t": 3.5, "km": [14.72, 21.25], "asse": 194181, "ordinanza": "BH Hallein 01.06.2004, 367/5130/38-2010", "testo": "B159: " + ZQ + "Kuchl, Golling, St. Koloman"},
    # da Altenmarkt a Radstadt la mappa la chiama B99, che fa la stessa strada: con un numero solo quei 4,7 km restavano fuori
    {"id": "B320 ovest", "strada": "B99", "t": 3.5, "km": [0.045, 4.75], "asse": 229341, "ordinanza": BH_JO, "testo": AT_FUORI, "solo_zona": True},
    {"id": "B320 est", "strada": "B320", "t": 3.5, "km": [4.75, 13.088], "asse": 229341, "ordinanza": BH_JO, "testo": AT_FUORI, "solo_zona": True},
    # quattro cartelli attorno a Hof, Fuschl, St. Gilgen e Strobl, che guardano tutti verso l'interno: fra i due della B158 è vietato nei due sensi. Quello
    # della B154 sta 10 m prima della rotonda di St. Gilgen, dove è permesso girarsi: la B154 resta aperta, il divieto comincia sulla B158. A Hof il cartello è
    # al km 12,092, all'uscita della rotonda: si comincia 70 m dopo, dove le carreggiate si uniscono, o il divieto prende anche la rotonda, che è libera
    {"id": "B158", "strada": "B158", "t": 3.5, "km": [12.16, 44.45], "asse": 194803, "ordinanza": BH_SL, "testo": "B158: " + SOLO_TRANSITO, "solo_zona": True},
    # i cippi della L227 cominciano dal km 2: il km 0 è l'incrocio con la B158 a Fuschl
    {"id": "L227", "strada": "L227", "t": 3.5, "km": [0.0, 0.045], "asse": 244688, "km0": [13.30389, 47.79514], "verso": -1, "ordinanza": BH_SL, "testo": "L227: " + SOLO_TRANSITO, "solo_zona": True},
    # vietato a chi ha un rimorchio di oltre 750 kg e ai bilici, non ai camion soli: il motore non li distingue, e vale per tutti come sulla B99 a Untertauern.
    # Chi va nel Lungau ha la deroga del 7,5 t e finiva sul passo; accanto c'è l'A10. L'ordinanza dice «von der Ortschaft Stranach ab km 71,490», ma quel km
    # oggi è un chilometro prima, a Litzldorf, sulla strada fra il Lungau e lo svincolo dell'A10: si comincia dopo la rotonda con la B96, da lì c'è solo il passo
    {"id": "B99 Katschberg", "strada": "B99", "t": None, "km": [71.9, 77.311], "asse": 229137, "ordinanza": "BH Tamsweg 08.04.2003, 30506/3671280/4-2003",
     "testo": "B99: Kraftfahrzeuge mit Anhänger über 750 kg und Sattelkraftfahrzeuge, ausgenommen Ziel- oder Quellverkehr, der auf anderen Straßen nicht durchgeführt werden kann"},
    {"id": "L225", "strada": "L225", "t": 16, "km": [0.0, 12.697], "asse": 193159, "chi": ["consegne", "locale"], "ordinanza": "BH Tamsweg 07.06.2006, 30506/3671940/1-2006",
     "testo": "L225: ausgenommen Zustell- und regionaler Wirtschaftsverkehr, Milch, leicht verderbliche Lebensmittel, Vieh"},
    {"id": "L247", "strada": "L247", "t": 3.5, "km": [0.33, 7.23], "asse": 222976, "ordinanza": "BH Zell am See 18.05.2015, 30608645/1/8/2-2015", "testo": "L247: ausgenommen Zustelldienste und Anrainer"},
    # fino al confine con la Carinzia, che l'ordinanza mette al km 12,698 e i cippi di oggi al 15,4
    {"id": "L267", "strada": "L267", "t": 26, "km": [0.0, 15.4], "asse": 239724, "massa": True, "eccetto": None, "ordinanza": "BH Tamsweg 02.11.2015, 30506/3671437/15-2015", "testo": "L267: Fahrzeuge über 26 t Gesamtgewicht"},
    # al confine verso Bad Reichenhall, due cartelli a 15 m l'uno dall'altro: uno ferma chi entra in Austria, l'altro chi esce. La riga non nomina eccezioni (la L114,
    # altro valico, sì): chiuso, e l'app dice che la fonte non ne indica. Con la deroga 35 m non avrebbero fermato nessuno
    {"id": "B1 confine", "strada": "B1", "t": 3.5, "km": [312.055, 312.07], "asse": 244676, "eccetto": None, "chi": ["nd"], "ordinanza": "BH Salzburg-Umgebung 18.01.2018, 6/30306-367/3509/66-2018", "testo": "B1: Lastkraftfahrzeuge über 3,5 t Gesamtgewicht"},
    # solo di notte e solo con rimorchio o semirimorchio, che l'app non distingue: il motore non chiude, l'app lo dice. «Von Tamsweg-Litzelsdorf»: la frazione sta al km 74,8. Finisce dove
    # la B96 entra nella B99, che è al km 84,2: poi le due fanno la stessa strada. Con la circonvallazione fra il km 74,8 e il 75,0 ci sono 1,6 km (`salti`)
    {"id": "B96 notte", "strada": "B96", "t": None, "km": [74.8, 84.2], "asse": 229097, "salti": True, "orari": "22:00-06:00", "eccetto": None, "chi": ["residenti"], "ordinanza": "BH Tamsweg 30.06.1989, 6-367/389/1989",
     "testo": "B96: Lastkraftfahrzeuge mit Anhänger und Sattelkraftfahrzeuge, ausgenommen ortsansässige Betriebe"},
    # `togli`: il limite che OpenStreetMap porta fuori dal tratto dell'ordinanza, da togliere lì. Sulla L237 il 7,5 t della mappa va dal km 4,0 al 10,1 e chiude
    # le cave di Fürstenbrunn e il marmificio; prima del km 5,2 vale la zona da 25 t, dopo il cartello di Großgmain niente
    {"id": "L237 Glanegg tolto", "strada": "L237", "t": None, "km": [4.02, 5.22], "asse": 228955, "togli": {"maxweight": "7.5"}, "attesi": 1151, "ordinanza": "BH Salzburg-Umgebung 16.01.2015, 30306-367/-10665/13-2015", "testo": "L237: 7,5 t nur zwischen km 5,220 und km 8,375"},
    {"id": "L237 Großgmain tolto", "strada": "L237", "t": None, "km": [8.375, 10.091], "asse": 228955, "togli": {"maxweight": "7.5"}, "attesi": 1703, "ordinanza": "BH Salzburg-Umgebung 16.01.2015, 30306-367/-10665/13-2015", "testo": "L237: 7,5 t nur zwischen km 5,220 und km 8,375"},
    # il cartello della zona da 25 t sta «nach der Zufahrt Kellerstraße», la mappa la comincia 80 m prima e chiudeva quell'imbocco
    {"id": "L237 Kellerstraße tolto", "strada": "L237", "t": None, "km": [0.24, 0.33], "asse": 228955, "togli": {"maxweight": "25"}, "attesi": 64, "ordinanza": "BH Salzburg-Umgebung 02.05.2016, 30306-367/10665/25-2016", "testo": "L237: Zonenbeschränkung 25 t erst nach der Zufahrt Kellerstraße"},
    {"id": "L237 zona", "strada": "L237", "t": 25, "km": [0.33, 5.172], "asse": 228955, "massa": True, "eccetto": None, "ordinanza": "BH Salzburg-Umgebung 02.05.2016, 30306-367/10665/25-2016", "testo": "L237: Zonenbeschränkung, Fahrzeuge über 25 t Gesamtgewicht"},
    # la stessa ordinanza vieta lì anche i «Kraftfahrzeuge mit Anhängern» di ogni peso, che il motore non distingue: gli autotreni li ferma il 7,5 t, un camion leggero con rimorchio o un'auto con la roulotte no
    {"id": "L237", "strada": "L237", "t": 7.5, "km": [5.22, 8.375], "asse": 228955, "massa": True, "eccetto": None, "chi": ["agricoli"], "ordinanza": "BH Salzburg-Umgebung 16.01.2015, 30306-367/-10665/13-2015", "testo": "L237: Fahrzeuge über 7,5 t Gesamtgewicht, ausgenommen land- und forstwirtschaftliche Fahrzeuge; ebenso Kraftfahrzeuge mit Anhängern"},
    # la L217 comincia sulla B154 a Scharfling e il divieto dall'imbocco del tunnel. Ma al km 0,37, prima del ponte, c'è un portale alto 3,5 m (nodo OSM 9370815974)
    # che il motore non legge: si toglie solo fino al bivio per Kienberg, lì davanti, e il resto resta chiuso. In fondo la mappa si ferma al km 4,06, 236 m prima del confine: forse il cartello è lì
    {"id": "L217 tolto", "strada": "L217", "t": None, "km": [-0.03, 0.365], "asse": 244700, "togli": {"maxweight": "7.5"}, "attesi": 392, "ordinanza": "BH Salzburg-Umgebung 18.04.2005, 6/367-7930/4-2005", "testo": "L217: 7,5 t ab km 0,765"},
    {"id": "L217", "strada": "L217", "t": 7.5, "km": [0.765, 4.05], "asse": 244700, "massa": True, "eccetto": None, "ordinanza": "BH Salzburg-Umgebung 18.04.2005, 6/367-7930/4-2005", "testo": "L217: Kraftfahrzeuge über 7,5 t Gesamtgewicht ab km 0,765"},
    # la L241 non c'è apposta. L'ordinanza (BH Salzburg-Umgebung 30.08.2000) esenta dal 7,5 t dei km 0,0-4,8 solo chi va alle case «Hof», che stanno a Henndorf dal km 2,6. Il GIP
    # dà la deroga dal km 1,9, e i primi due li chiude la mappa: allungarla lì faceva entrare anche chi consegna a Thalgau, che non è esente, per 5 km in meno a 6 case di Hof su 42 (30/12/2026)
    # «Anrainerverkehr» è anche chi porta la merce a chi sta lì, non solo i residenti (così il Land Tirolo e l'ÖAMTC, 30/12/2026)
    # senza un peso: il cartello dei camion (7a). Il GIP la vieta quasi tutta, qui c'è solo il tratto dell'ordinanza
    {"id": "L269", "strada": "L269", "t": None, "km": [1.164, 1.658], "asse": 239720, "chi": ["residenti", "locale"], "ordinanza": "BH St. Johann im Pongau 31.01.2011, 30406-367/7144/11-2010", "testo": "L269: Lastkraftfahrzeuge, ausgenommen Anrainerverkehr Mitterberghütten"},
    # il secondo cartello della stessa ordinanza: dalla B164, solo entrando. La strada non ha un numero e il GIP non la dà: i punti sono quelli della via OSM 30513519, 88 m senza traverse
    {"id": "L269 Zimmerbergsiedlung", "strada": "", "t": None, "km": None, "verso": 1, "chi": ["residenti", "locale"], "ordinanza": "BH St. Johann im Pongau 31.01.2011, 30406-367/7144/11-2010", "testo": "Zimmerbergsiedlung von der B164: Lastkraftfahrzeuge, ausgenommen Anrainerverkehr Mitterberghütten",
     "linee": [[[13.214249, 47.402412], [13.2143, 47.402374], [13.214322, 47.40233], [13.214334, 47.402279], [13.214313, 47.4022], [13.214291, 47.402144], [13.214249, 47.402083], [13.214209, 47.402027], [13.214147, 47.401957], [13.214015, 47.401843], [13.213989, 47.401811], [13.213983, 47.401767], [13.213987, 47.40174], [13.214014, 47.401721], [13.214035, 47.401715]]]},
]


def cippi(gpkg, asse):
    """I cippi di una strada: (km scritto sul cippo, lon, lat). Quelli con una barra («1/2,6») sono punti di servizio, non cippi."""
    out = []
    for g, n in sqlite3.connect(f"file:{gpkg}?mode=ro", uri=True).execute('SELECT geom, feature_name FROM "REFERENCE_POINT" WHERE edge_sequence_short_id=? ORDER BY outgoing_meter', (asse,)):
        if re.fullmatch(r"\d+,\d+", n or ""): out.append((float(n.replace(",", ".")), *struct.unpack("<dd", g[8 + (0, 32, 48, 48, 64)[g[3] >> 1 & 7] + 5:][:16])))
    return out


def main():
    pbf, gpkg = sys.argv[1:]; righe = []
    pietre = {d["id"]: ([(0.0, *d["km0"])] if "km0" in d else []) + cippi(gpkg, d["asse"]) for d in DIVIETI if "linee" not in d}
    vie = colloca.leggi(pbf, None, [{"strada": d["strada"]} for d in DIVIETI if d["strada"]], [])[0]
    for d in DIVIETI:
        if "linee" in d: righe.append(d); continue
        # solo i cippi attorno al tratto: la B1 e la B96 cambiano numero nelle città, e con tutta la strada il divieto cadeva a 27 km dal suo posto
        c = [x for x in pietre[d["id"]] if d["km"][0] - 2.5 <= x[0] <= d["km"][1] + 2.5]; g = geo.Griglia()
        for p, q in zip(c, c[1:]): g.metti(p[1:], q[1:], None)
        # solo le vie lungo i cippi: le omonime degli altri Länder no
        qui = [v for v in vie if d["strada"] in v.sigle and not v.tag["highway"].endswith("_link") and any(True for _ in g.vicini(v.punti[len(v.punti) // 2], 150))]
        r = colloca.Righello(qui); punti = [(s, k, 80, 1.0) for k, *p in c for s in [r.dove(p, 40)] if s is not None]
        tarata = r.tara(punti)
        if tarata and d.get("salti") and [x[1] for x in sorted(punti)] == sorted((x[1] for x in punti), reverse=not r.cresce): r.buoni = [x[:2] for x in sorted(punti)]
        if r.altri or not tarata or len(r.buoni) < .9 * sum(d["km"][0] <= x[0] <= d["km"][1] for x in c): raise SystemExit(f"{d['id']}: la strada della mappa e i cippi non tornano ({len(r.buoni)} su {len(c)}, {len(r.altri)} pezzi staccati)")
        x = {}; l = colloca.linea_dai_km(x, r, qui, *d["km"])
        if len(l) != 1 or x["_lontano"] > 200 or not d.get("salti") and abs(geo.lunga(l[0]) / 1000 - d["km"][1] + d["km"][0]) > .2: raise SystemExit(f"{d['id']}: il tratto tagliato non è lungo quanto dice l'ordinanza")
        # dove la strada si divide, un senso per parte (la piazza di Golling, le rotonde), il righello segue un ramo solo: il divieto è anche dell'altro
        sotto = geo.Griglia(); [sotto.metti(p, q, None) for p, q in zip(l[0], l[0][1:])]; da, a = sorted(r.metro(k)[0] for k in d["km"])
        rami = []
        for v in qui:
            s = r.dove(v.punti[len(v.punti) // 2], 400)
            if s is not None and da < s < a and all(any(True for _ in g.vicini(p, 90)) for p in v.punti) and any(da < (r.dove(p, 400) or da) < a and not any(True for _ in sotto.vicini(p, 8)) for p in [((p[0] + q[0]) / 2, (p[1] + q[1]) / 2) for p, q in zip(v.punti, v.punti[1:])]):      # non perché sporge oltre il tratto
                capi = [r.dove(p, 400) for p in (v.punti[0], v.punti[-1])]; l.append(v.punti if None in capi or (capi[0] <= capi[1]) == r.cresce else v.punti[::-1]); rami.append(v.id)      # anche i rami nel verso dei km
        righe.append({**{k: x for k, x in d.items() if k not in ("asse", "km0", "salti")}, "linee": [[[round(a, 6), round(b, 6)] for a, b in x] for x in l]})
        print(f"{d['id']}: {geo.lunga(l[0]):.0f} m e {sum(map(geo.lunga, l[1:])):.0f} degli altri rami {rami}, {len(r.buoni)} cippi buoni su {len(c)}, il più vicino a un capo sta a {x['_lontano']} m; da {l[0][0][1]:.5f},{l[0][0][0]:.5f} a {l[0][-1][1]:.5f},{l[0][-1][0]:.5f}")
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "at-sbg.json"), "w", encoding="utf8") as f:
        f.write(json.dumps({"fonte": "Land Salzburg, LKW-Fahrverbote, 28.07.2026", "indirizzo": ELENCO, "km": "GIP, Geoland.at, CC BY 4.0", "divieti": "@"}, ensure_ascii=False).replace('"@"', "[\n" + ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in righe) + "\n]") + "\n")


if __name__ == "__main__":
    main()
