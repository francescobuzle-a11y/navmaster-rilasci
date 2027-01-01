#!/usr/bin/env python3
"""I lettori dei Paesi con i dati aperti: Olanda, Belgio (Fiandre), Francia, Norvegia, Estonia, Lettonia, Lituania, Germania
(Renania-Vestfalia), Spagna. Stesse righe e stesse regole di raccogli.py, più i cartelli:

{punto: [lon, lat], rotta: gradi del verso di marcia a cui il cartello parla} al posto di «linee». Un cartello dice dove il
divieto comincia, non dove finisce: fin dove arriva lo decide chi mappa, sulla rete delle strade.

«non detto» sui tratti lunghi: queste fonti danno il limite ma quasi mai le eccezioni, e un tratto di strada abitato senza
eccezione scritta è quasi sempre «eccetto residenti e consegne». I tratti corti (ponti, strettoie) restano divieti pieni.
"""
import csv, html, io, json, math, os, re, struct
import geo
from cartelli import rotta, scarto
from concurrent.futures import ThreadPoolExecutor
from base import CAMION_T, Illeggibile, Vuota, piatto, riga

LUNGO_M = 300             # oltre, un limite di peso senza eccezioni scritte lascia passare chi consegna
MISURA = {"altezza": 4.2, "lunghezza": 18.8, "larghezza": 2.6}


def lunga(linee): return sum(map(geo.lunga, linee))


def limite(tipo, v):
    """{tipo, t|m} se il limite tocca il camion di riferimento, None se è più alto o senza senso."""
    if v is None or v <= 0: return None
    if tipo in MISURA: return {"tipo": tipo, "m": v} if 1.5 <= v < MISURA[tipo] else None
    if tipo == "asse": return {"tipo": tipo, "t": v} if .5 <= v < 11.5 else None
    return {"tipo": tipo, "t": v} if 1 <= v < CAMION_T else None


def eccezione(lim, linee, detto=None):
    if detto or lim["tipo"] in MISURA: return detto
    return "non detto" if lim["tipo"] == "camion" or lunga(linee) > LUNGO_M else None


def piatta(g):
    """Le linee di una geometria GeoJSON, senza quote."""
    if not g: return []
    c = [g["coordinates"]] if g["type"] == "LineString" else g["coordinates"] if g["type"] == "MultiLineString" else []
    return [[[round(p[0], 6), round(p[1], 6)] for p in l] for l in c if len(l) > 1]


def cifra(s):
    """Il primo numero di un testo scritto a mano: «3,5t», «+3.5», «10 t»."""
    m = re.search(r"\d+(?:\s*[.,]\s*\d+)?", s or ""); return float(re.sub(r"\s", "", m[0]).replace(",", ".")) if m else None


# ---------------------------------------------------------------- Olanda

WKD = ("https://geo.rijkswaterstaat.nl/services/ogc/gdr/wkd_wegkenmerkendatabase/ows?service=WFS&version=2.0.0&request=GetFeature"
       "&outputFormat=application/json&srsName=EPSG:4326&typeNames=wkd_wegkenmerkendatabase:")
NDW = "https://data.ndw.nu/api/rest/static-road-data/traffic-signs/v5/current-state?rvvCode="


def olanda(leggi):
    """I tratti della banca dati delle strade di Rijkswaterstaat; le eccezioni e gli orari dai cartelli NDW sullo stesso tratto."""
    detti = {}
    def cartelli(codice):
        try: d = json.loads(leggi(f"nl-cartelli-{codice}.json", NDW + codice))["features"]
        except (Illeggibile, ValueError, KeyError): return           # senza cartelli restano i tratti, con l'eccezione «non detto»
        for x in d:
            p = x["properties"]; w = p.get("roadSectionId"); t = piatto(" ".join(s.get("text") or "" for s in p["supplementarySigns"])); c = p.get("conditions") or {}
            if not w: continue
            # FORTH: il cartello parla a chi va nel verso della linea del tratto, BACK all'altro senso
            for senso in {0, {"FORTH": 1, "BACK": -1}.get(p.get("drivingDirection"), 0)}:
                z = detti.setdefault((codice[:3], int(w), senso), {"ecc": False, "ore": set(), "n": 0, "t": set()}); z["n"] += 1; z["t"].add(t[:80])
                z["ecc"] |= bool(re.search(r"bestemm|laden|lossen|aanwonend|ontheffing", t)) or any(set(e.get("category") or ()) & {"loading", "localTraffic"} for e in c.get("exemptions") or [])
                o = (c.get("restrictions") or {}).get("timeValidity")
                z["ore"].add(o or "")
    def detto(codice, w, senso=0):
        z = detti.get((codice, w, senso)); return ("destinazione" if z["ecc"] else None, next(iter(z["ore"])) if len(z["ore"]) == 1 else None) if z else (None, None)
    def parole(codice, w, senso=0): return " ".join(sorted(detti.get((codice, w, senso), {}).get("t", ())))[:160]
    for c in ("C7", "C7B", "C17", "C21"): cartelli(c)
    out, scarti = {}, {}
    for strato, codice, tipo in (("lastbeperkingen", "C21", "massa"), ("aslastbeperkingen", "C20", "asse"), ("hoogtebeperkingen", "C19", "altezza"), ("lengtebeperkingen", "C17", "lunghezza")):
        f = "nl-" + strato; rr, ss = [], []
        for x in json.loads(leggi(f + ".json", WKD + strato))["features"]:
            p = x["properties"]; v = cifra(p["bep_waarde"]); lim = limite(tipo, v); l = piatta(x["geometry"])
            if v is None or not l: ss.append(str(p["wvk_id"])); continue
            if not lim: continue
            e, o = detto(codice, p["wvk_id"])
            rr.append(riga(f, f"{p['wvk_id']}-{p['van']}-{p['tot']}", linee=l, eccetto=eccezione(lim, l, e), orari=o, dal=(p.get("v_vrksbrd") or "")[:10], testo=parole(codice, p["wvk_id"]), **{k: v for k, v in lim.items()}))
        out[f] = (rr, ss)
    d = json.loads(leggi("nl-verkeerstypen.json", WKD + "verkeerstypen", "cql_filter=(auto_h='J' AND vrchtt_h='N') OR (auto_t='J' AND vrchtt_t='N')")); rr = []
    for x in d["features"]:
        p = x["properties"]; l = piatta(x["geometry"]); h, t = (p[f"auto_{k}"] == "J" and p[f"vrchtt_{k}"] == "N" for k in "ht")
        if not l: continue
        # vietato in un verso solo: l'altro è libero, o non c'è (una carreggiata della N314 a Zutphen, con la gemella aperta ai camion: 4625 tratti così)
        verso = h - t; e, o = detto("C7", p["wvk_id"], verso); e7, o7 = detto("C7B", p["wvk_id"], verso)
        rr.append(riga("nl-verkeerstypen", str(p["wvk_id"]), linee=l, verso=verso, eccetto=e or e7 or "non detto", orari=o or o7, testo=parole("C7" if e or not e7 else "C7B", p["wvk_id"], verso), tipo="camion", t=3.5))
    out["nl-verkeerstypen"] = (rr, []); return out


# ---------------------------------------------------------------- Belgio: Fiandre

AWV = "https://opendata.apps.mow.vlaanderen.be/opendata-geoserver/awv/wfs?service=WFS&version=2.0.0&request=GetFeature&outputFormat=csv&typeNames=awv:Verkeersborden.Vlaanderen_"
FIANDRE = {"C21": "massa", "C23": "camion", "C25": "lunghezza", "C27": "larghezza", "C29": "altezza"}


def pannello(testo):
    """(metri, tonnellate) da un pannello fiammingo, scritto a pezzi: «m,200», «1.,2,km», «+3,t,5», «+,5t,3.»."""
    s = piatto(testo).replace(" ", "").replace("meter", "m").replace("max.", ""); n = re.sub(r"[^\d.,]", "", s); cifre = re.sub(r"\D", "", s)
    if not cifre or len(re.sub(r"[\d.,+]|km|ton|t|m|op|stop", "", s)) > 0: return None, None
    if "t" in s.replace("stop", "") or "m" not in s: return None, {"35": 3.5, "53": 3.5, "75": 7.5, "57": 7.5, "55": 5.5}.get(cifre) or (float(cifre) if len(cifre) < 3 else None)
    v = cifra(re.sub(r"[.,]+", ".", n).strip(".")); return (v * 1000 if "km" in s else v), None


def fiandre(leggi):
    """I cartelli della Regione fiamminga, con i pannelli aggiuntivi e il verso dello stesso sostegno."""
    csv.field_size_limit(10 ** 8)
    def tavola(nome, strato, *f): return list(csv.DictReader(io.StringIO(leggi(nome, AWV + strato, *f).decode("utf8", "replace"))))
    segni = tavola("be-cartelli.csv", "Borden", "CQL_FILTER=bordcode IN ('" + "','".join(FIANDRE) + "')")
    sotto = {}
    for x in tavola("be-eccetto.csv", "Borden", "propertyName=id_aanzicht,parameters", "CQL_FILTER=parameters ILIKE '%uitgez%' OR parameters ILIKE '%plaatselijk%' OR parameters ILIKE '%laden%' OR parameters ILIKE '%doorgaand%'"):
        sotto.setdefault(x["id_aanzicht"], []).append(piatto(x["parameters"]))
    lontano, soglia = set(), {}
    for x in tavola("be-pannelli.csv", "Borden", "propertyName=id_aanzicht,bordcode,parameters", "CQL_FILTER=bordcode IN ('GIa','GIb','Gib','GII','GII ','GVIIa')"):
        m, t = pannello(x["parameters"])
        if m and m >= 20: lontano.add(x["id_aanzicht"])                  # «200m»: è il preavviso, il divieto comincia più avanti
        elif t: soglia[x["id_aanzicht"]] = t
    versi = {}; ids = sorted({x["id_aanzicht"] for x in segni if x["id_aanzicht"]})
    for i in range(0, len(ids), 3000):
        for x in tavola(f"be-versi-{i // 3000}.csv", "OpstellingenAanzichten", "propertyName=id_aanzicht,hoek,status,type,ident8,ident8_aanzicht", "CQL_FILTER=id_aanzicht IN (" + ",".join(ids[i:i + 3000]) + ")"): versi[x["id_aanzicht"]] = x
    out, scarti = [], []
    for x in segni:
        a = versi.get(x["id_aanzicht"]) or {}; tipo = FIANDRE[x["bordcode"]]
        try: lon, lat = geo.LAMBERT_BELGA(float(x["locatie_x"]), float(x["locatie_y"]))
        except (ValueError, TypeError): scarti.append(f"{x['UUID']}: senza posto"); continue
        if a.get("status") not in (None, "", "ACTUEEL"): continue
        if x["id_aanzicht"] in lontano: scarti.append(f"{x['UUID']} {x['bordcode']}: preavviso"); continue
        v = max(3.5, soglia.get(x["id_aanzicht"], 3.5)) if tipo == "camion" else cifra(x["parameters"])
        if tipo in MISURA and v and v > 25: v /= 100 if v > 100 else 10       # «350» cm, «38» dm
        lim = limite(tipo, v)
        if v is None: scarti.append(f"{x['UUID']} {x['bordcode']}: {x['parameters'][:40]!r}")
        if not lim: continue
        s = " ".join(sotto.get(x["id_aanzicht"], ()))
        e = "destinazione" if re.search(r"plaatselijk|laden|lossen|leveren|levering|bestemm|aangeland|bewoner|doorgaand", s) else None
        # l'angolo è in radianti e gira al contrario della bussola: controllato sui sensi unici di OSM (34 giusti, 2 contrari)
        try: r = round(-math.degrees(float(a["hoek"]))) % 360
        except (KeyError, ValueError): r = None
        # per chi sta su una strada regionale il registro dice quale (N0580001 = N58); gli altri cartelli non parlano mai di quella
        via = re.fullmatch(r"([A-Z])0*(\d+?)(\d)\d{3}", (a.get("ident8_aanzicht") or a.get("ident8") or "") if a.get("type") != "VOOR_NIET_GEWESTWEG_GEBRUIKERS" else "")
        out.append(riga("fiandre", x["UUID"], strada=via and via[1] + via[2] + ("" if via[3] == "0" else chr(96 + int(via[3]))), minore=a.get("type") == "VOOR_NIET_GEWESTWEG_GEBRUIKERS", punto=[round(lon, 6), round(lat, 6)], rotta=r, eccetto=e, testo=s[:80], **lim))
    return {"fiandre": (out, scarti)}


# ---------------------------------------------------------------- Francia

DIALOG = "https://dialog.beta.gouv.fr/api/regulations/datex"
IGN = ("https://data.geopf.fr/wfs/ows?service=WFS&version=2.0.0&request=GetFeature&typeNames=BDTOPO_V3:troncon_de_route&outputFormat=application/json"
       "&srsName=EPSG:4326&propertyName=cleabs,geometrie,restriction_de_poids_total,sens_de_circulation&sortBy=cleabs&count=5000&startIndex=")
GIORNI = dict(monday="Mo", tuesday="Tu", wednesday="We", thursday="Th", friday="Fr", saturday="Sa", sunday="Su")


def francia(leggi):
    out = {}
    try: out["dialog"] = dialog(leggi("fr-dialog.xml", DIALOG).decode("utf8"))
    except Illeggibile as e: out["dialog"] = e
    try:
        filtro = "CQL_FILTER=restriction_de_poids_total < 40"; rr = []
        n = int(re.search(r'numberMatched="(\d+)"', leggi("fr-bdtopo-quanti.xml", IGN.split("&outputFormat")[0] + "&resultType=hits", filtro).decode())[1])
        with ThreadPoolExecutor(4) as e:
            for f in e.map(lambda i: json.loads(leggi(f"fr-bdtopo-{i}.json", IGN + str(i * 5000), filtro))["features"], range(math.ceil(n / 5000))):
                for x in f:
                    p = x["properties"]; l = piatta(x["geometry"]); lim = limite("massa", p["restriction_de_poids_total"])
                    if l and lim: rr.append(riga("bdtopo", p["cleabs"], linee=l, verso={"Sens direct": 1, "Sens inverse": -1}.get(p.get("sens_de_circulation"), 0), eccetto="non detto", **lim))      # ogni carreggiata è un tratto a sé
        out["bdtopo"] = (rr, [])
    except (Illeggibile, ValueError, KeyError, TypeError) as e: out["bdtopo"] = Illeggibile(str(e)[:160])
    return out


def dialog(t):
    """Le ordinanze pubblicate dai comuni su DiaLog. «≤ 3,5 t» vuol dire vietato SOPRA 3,5 (è il limite del cartello, non chi è escluso)."""
    out, scarti = [], []
    uno = lambda k, s: (re.search(rf"<(?:\w+:)?{k}>\s*([^<]*?)\s*</", s) or [None, None])[1]
    for o in re.finditer(r'<trafficRegulationOrder id="([^"]+)".*?</trafficRegulationOrder>', t, re.S):
        titolo = html.unescape(uno("value", o[0]) or "")
        for n, r in enumerate(re.findall(r"<trafficRegulation>.*?</trafficRegulation>", o[0], re.S)):
            if "<accessRestrictionType>noEntry<" not in r: continue
            si, no = "", ""
            for m in re.finditer(r"<negate>(true|false)</negate>(.*?)</conditions>", r, re.S):
                if m[1] == "false": si += m[2]
                else: no += m[2]
            if not re.search(r"heavyGoodsVehicle|grossVehicleWeight|vehicleHeight|vehicleLength|vehicleWidth", si): continue
            if "loadType" in si: continue                                                   # solo merci pericolose
            # ogni linea dice da sé per chi vale: «both», «aligned» (nel verso in cui è disegnata) o «opposite»
            tutte = []
            for g, s in re.findall(r"<dx:geoJsonGeometry>(.*?)</dx:geoJsonGeometry>\s*(?:<dx:directionRelativeOnLinearSection>\s*(\w+))?", r, re.S):
                for l in piatta(json.loads(html.unescape(g))): tutte.append((int(s in ("aligned", "opposite")), l[::-1] if s == "opposite" else l))
            if not tutte: scarti.append(f"{o[1]}: senza linea"); continue
            ecc = "destinazione" if re.search(r"cityLogistics", no) or re.search(r"desserte|livraison|riverain|local", piatto(html.unescape(no) + " " + titolo)) else None
            ore, dal, fino = "", (uno("overallStartTime", r) or "")[:10], (uno("overallEndTime", r) or "")[:10]
            per = re.findall(r"<com:validPeriod>.*?</com:validPeriod>", r, re.S)
            if len(per) == 1:
                g = [GIORNI[x] for x in re.findall(r"<com:applicableDay>(\w+)<", per[0]) if x in GIORNI]; h = [(uno(k, per[0]) or "")[:5] for k in ("startTimeOfPeriod", "endTimeOfPeriod")]
                ore = ((",".join(g) if g and len(g) < 7 else "") + (" " + "-".join(h) if all(h) and h[0] != h[1] else "")).strip()
            elif per: ore = "PH"; scarti.append(f"{o[1]}: più orari insieme"); continue
            if "exceptionPeriod" in r: continue
            for k, tipo in (("grossVehicleWeight", "massa"), ("vehicleHeight", "altezza"), ("vehicleLength", "lunghezza"), ("vehicleWidth", "larghezza"), ("", "camion")):
                if tipo == "camion":
                    if re.search(r"grossVehicleWeight|vehicleHeight|vehicleLength|vehicleWidth", si): continue
                    lim = limite("camion", 3.5)
                else: lim = limite(tipo, cifra(uno(k, si)))
                for v in (0, 1) if lim else ():
                    linee = [l for w, l in tutte if w == v]
                    if linee: out.append(riga("dialog", f"{o[1]}-{n}-{tipo}{'+' * v}", linee=linee, verso=v, eccetto=eccezione(lim, linee, ecc), orari=ore, dal=dal, fino=fino, solo_camion=tipo == "massa" and "heavyGoodsVehicle" in si, testo=titolo[:120], **lim))
    return out, scarti


# ---------------------------------------------------------------- Norvegia

NVDB = "https://nvdbapiles.atlas.vegvesen.no/vegobjekter/api/v4/vegobjekter/"
VEGNETT = "https://nvdbapiles.atlas.vegvesen.no/vegnett/api/v4/veglenkesekvenser/segmentert?srid=4326&antall=1000&vegsystemreferanse="


def wkt(s, gira=True):
    """Le linee (o il punto) di un WKT; il registro norvegese scrive prima la latitudine."""
    q = [[[float(x) for x in p.split()[:2]] for p in l.split(",")] for l in re.findall(r"\(([^()]+)\)", s or "")]
    return [[[round(p[1], 6), round(p[0], 6)] if gira else [round(p[0], 6), round(p[1], 6)] for p in l] for l in q]


def nvdb_strada(rif):
    """(numero, è una strada senza numero) dai riferimenti del registro: EV16, RV13, FV5402 sono europee, statali e provinciali; KV, PV,
    SV comunali, private e forestali. Un braccio («arm»), uno
    svincolo («KD») o un'area portano il numero della strada grande ma sono quello che se ne stacca."""
    q = {}
    for x in rif:
        n = re.match(r"([ERFKPS])V(\d+)", x.get("kortform", "")); t = x.get("strekning") or {}
        if not n: continue
        k = None if n[1] in "KPS" or t.get("arm") or x.get("sideanlegg") or x.get("kryssystem") or " KD" in x["kortform"] else ("E" if n[1] == "E" else "") + n[2]
        q[k] = q.get(k, 0) + max(1, (t.get("til_meter") or 0) - (t.get("fra_meter") or 0))
    if not q: return None, False
    k = max(q, key=q.get); return (k, k is None) if q[k] > .7 * sum(q.values()) else (None, False)


def nvdb(leggi, tipo, filtro, nome=None, sopra=None):
    """Gli oggetti di un tipo; `sopra`: solo quelli nello stesso posto di altri («96(…)»). "pali": i pali a cui un cartello è appeso."""
    url = NVDB + f"{tipo}?antall=1000&inkluder=egenskaper,geometri,lokasjon,relasjoner&srid=4326&egenskap=" + (filtro + (f"&overlapp={sopra}" if sopra else "")).replace(" ", "%20").replace("<", "%3C"); n = 0; visti = set()
    while url and url not in visti:
        visti.add(url); d = json.loads(leggi(f"no-{nome or tipo}-{n}.json", url)); n += 1
        for o in d["objekter"]:
            strada, minore = nvdb_strada((o.get("lokasjon") or {}).get("vegsystemreferanser", []))
            pali = [v for f in (o.get("relasjoner") or {}).get("foreldre", []) for v in f.get("vegobjekter", [])]
            rif = (o.get("lokasjon") or {}).get("vegsystemreferanser", []); pedoni = {(x.get("strekning") or {}).get("trafikantgruppe") for x in rif} == {"G"}
            yield o["id"], {**{e["id"]: e.get("verdi") for e in o.get("egenskaper", [])}, "dove": {"strada": strada, "minore": minore}, "pali": pali, "pedoni": pedoni, "rif": rif}, wkt((o.get("geometri") or {}).get("wkt"))
        url = (d["metadata"].get("neste") or {}).get("href") if d["metadata"].get("returnert") else None



NO_DIVIETI = " OR ".join(f"egenskap(5530)={n}" for n in (7654, 7660, 7661, 7662, 7663))
# distanza, orario, al centro, solo transito (3), non per chi va a… (6), solo per… , testo libero
NO_SOTTO = " OR ".join(f"egenskap(5530)={n}" for n in (7781, 7783, 12061, 7805, 12083, 16133, 7813, 12044, 12084, 16132, 12082, 12072, 12079, 12077, 9383))


def sotto_cartello(tipo, v, sotto):
    """Un cartello norvegese con quelli che ha sotto: (valore, deroga), o None se lì non chiude niente. Sotto un 32 t sta scritto «Maks 50 t ved sentrisk kjøring»
    (ponte di Kjøkøysund, unica strada per le Hvaler, 28/12/2026); sotto un 3,1 m «200 m», e il sottopasso è più avanti."""
    ecc = None
    for codice, testo in sotto:
        n = codice.split(" ")[0]; s = re.sub(r"[@$\s]+", " ", piatto(testo)).strip()
        if n == "808.341" or re.search(r"sentrisk|midt i veg|middle of", s):
            v = cifra(s)                                              # passando in mezzo alla strada ci sta di più; senza il numero non si sa quanto
            if v is None: return None
            continue
        d = re.search(r"(\d+(?:[.,]\d+)?) ?(km|m)\b", s)
        if n == "802" or d and cifra(d[1]) * (1000 if d[2] == "km" else 1) >= 20: return None                      # preavviso: il divieto comincia più avanti
        if n in ("808.301", "808.303") or "gjennomk" in s: ecc = ecc or ("non detto" if re.search(r"ikk?j?e gjennomk", s) else "destinazione"); continue
        if n in ("808.305", "808.307", "808.519", "808.541", "808.545") or re.search(r"(?:kj|k)[oø]y?ring til|eiendom|eigedom|varele|varetrans|vareta|renovasjon|nytte|tilbringer|adresse", s): ecc = "destinazione"; continue
        if n == "806" or re.search(r"vogntog|over \d+ ?t", s): ecc = ecc or "non detto"; continue                       # a ore, o per i soli autotreni: non chiude del tutto
        if n in ("808.331", "808.333") or re.search(r"\bgjeld(?:er)? (?!ikk|ogs|lastebil|kj[oø]ret)", s): return None    # «Gjelder Carlberg undergang»: vale altrove
    return v, ecc


def nvdb_posto(rif):
    """(tratto, metro) del primo riferimento su una strada: «FV4250 S1D1 m113» → ("FV4250S1D1", 113)."""
    for x in rif:
        m = re.match(r"([A-Z]+\d+) (S\d+D\d+) m(\d+)(?:-(\d+))?$", x.get("kortform") or "")
        if m: return m[1] + m[2], (int(m[3]) + int(m[4] or m[3])) // 2


class Metri:
    """Da che parte crescono i metri di una strada norvegese: cartelli e ordinanze dicono il senso così («i metreringsretning», «mot», corsie dispari e pari)."""
    LOTTO = 60

    def __init__(self, leggi, posti):
        self.t = {}; posti = sorted(set(filter(None, posti)))
        for n in range(0, len(posti), self.LOTTO):
            url = VEGNETT + ",".join(f"{r}m{max(0, m - 15)}-{m + 15}" for r, m in posti[n:n + self.LOTTO]); visti = set()
            while url and url not in visti:
                try: d = json.loads(leggi(f"no-metri-{n // self.LOTTO}{'-%d' % len(visti) if visti else ''}.json", url))
                except (Illeggibile, ValueError): break                                       # senza, quei divieti restano dei due sensi, come prima
                visti.add(url)
                for o in d.get("objekter", []):
                    v = o.get("vegsystemreferanse") or {}; s = v.get("strekning") or {}; l = wkt((o.get("geometri") or {}).get("wkt")); m = re.match(r"([A-Z]+\d+) (S\d+D\d+) m", v.get("kortform") or "")
                    if m and s.get("trafikantgruppe") == "K" and not s.get("arm") and l and len(l[0]) > 1: self.t.setdefault(m[1] + m[2], []).append((s.get("fra_meter") or 0, s.get("til_meter") or 0, l[0] if s.get("retning") != "MOT" else l[0][::-1]))
                url = (d.get("metadata", {}).get("neste") or {}).get("href") if d.get("metadata", {}).get("returnert") else None

    def rotta(self, posto, p):
        """La direzione, in gradi, in cui crescono i metri dove la strada passa più vicino a p; None se non si sa."""
        if not posto: return None
        m = min(((geo.piede(p, a, b)[0], a, b) for da, al, l in self.t.get(posto[0], ()) if da - 20 <= posto[1] <= al + 20 for a, b in zip(l, l[1:]) if a != b), key=lambda x: x[0], default=None)
        return rotta(m[1], m[2]) if m and m[0] < 60 else None


def nvdb_lato(rif):
    """1 se l'oggetto sta sulle sole corsie nel verso dei metri (dispari), -1 sulle sole altre, 0 su tutte."""
    c = {int(n[0]) % 2 for x in rif for f in (x.get("metrertLokasjon") or {}).get("kjørefelt") or [] for n in [re.match(r"\d+", f)] if n}
    return 0 if len(c) != 1 else 1 if c == {1} else -1


def norvegia(leggi):
    out = {}
    rr = []; classe = {"Bk8 - 32 tonn": (32, 8), "Bk6 - 28 tonn": (28, 6)}
    for i, e, l in nvdb(leggi, 904, "egenskap(10901)=18188 OR egenskap(10901)=18189 OR egenskap(10901)=18190 OR egenskap(10913)=18254 OR egenskap(10913)=18255 OR egenskap(10913)=18256"):
        t, asse = classe.get(e.get(10901), (None, None))
        if e.get(10901) == "Spesiell begrensning": t, asse = cifra(str(e.get(13252) or "")), cifra(str(e.get(13251) or ""))
        m = cifra(str(e.get(13253) or "")) if e.get(10913) == "Spesiell begrensning" else cifra(str(e.get(10913) or ""))
        l = [x for x in l if len(x) > 1]
        for lim in (limite("massa", t), limite("asse", asse), limite("lunghezza", m)):
            if l and lim: rr.append(riga("no-classe", f"{i}-{lim['tipo']}", linee=l, **e["dove"], eccetto=None if lim["tipo"] == "lunghezza" else "non detto", testo=e.get(10919), **lim))      # spezzate a ogni incrocio: corto non vuol dire ponte
    out["no-classe"] = (rr, []); rr = []; mezzi, parla = [], []
    for i, e, l in nvdb(leggi, 856, "egenskap(9794)=19660 OR egenskap(9794)=19661"):
        l = [x for x in l if len(x) > 1]; h = [e.get(k) for k in (12930, 12931)]
        if l and (w := nvdb_lato(e["rif"])): mezzi.append((len(rr), l, e["rif"], w))
        if l: rr.append(riga("no-ordinanze", str(i), linee=l, **e["dove"], tipo="camion", t=3.5, eccetto="destinazione" if "unntak" in e[9794] else "non detto", orari=f"{h[0][:5]}-{h[1][:5]}" if all(h) else None, testo=e.get(10782)))
    out["no-ordinanze"] = (rr, []); rr = []
    for i, e, l in nvdb(leggi, 913, "egenskap(12563)=21643"):
        # «En retning» contro i metri: 7 cartelli vicini su 9 lo confermano. Nel verso dei metri (7 oggetti) i cartelli non tornano: resta dei due sensi
        if l and e.get(12634) == "En retning" and any((x.get("metrertLokasjon") or {}).get("retning") == "MOT" for x in e["rif"]): parla.append((rr, len(rr), e["rif"], 180))
        if l: rr.append(riga("no-transito", str(i), punto=l[0][0], **e["dove"], tipo="camion", t=3.5, eccetto="destinazione", testo=e.get(11217)))
    out["no-transito"] = (rr, []); rr, ss = [], []
    sotto, centro = {}, []
    for _, e, _ in nvdb(leggi, 96, NO_SOTTO, "96s", f"96({NO_DIVIETI})"):
        for p in e["pali"]: sotto.setdefault(p, []).append((e.get(5530) or "", str(e.get(1910) or "")))
    for i, e, l in nvdb(leggi, 96, NO_DIVIETI):
        c = (e.get(5530) or "")[:5]; tipo = {"306.5": "camion", "314 -": "altezza", "316 -": "lunghezza"}.get(c, "massa"); v = 3.5 if tipo == "camion" else cifra(str(e.get(1910) or ""))
        if v is None or not l: ss.append(f"{i} {c} {e.get(1910)!r}"); continue
        ss_ = [x for p in e["pali"] for x in sotto.get(p, ())]; q = sotto_cartello(tipo, v, ss_)
        if tipo == "altezza":
            m = [cifra(t) for n, t in ss_ if n.startswith("808.341") or "sentrisk" in t.lower()]
            if m: centro.append((l[0][0], v, m[0]))
        if not q: ss.append(f"{i} {c} {e.get(1910)!r} con «{'; '.join(t or n for n, t in ss_)[:80]}»: non vale lì"); continue
        lim = limite(tipo, q[0])
        # a chi parla il cartello: a chi va nel verso dei metri («i metreringsretning») o contro («mot»)
        guarda = str(e.get(1894) or "")
        if lim and guarda.startswith(("Trafikk i ", "Trafikk mot ")): parla.append((rr, len(rr), e["rif"], 180 if "mot " in guarda else 0))
        if lim: rr.append(riga("no-cartelli", str(i), punto=l[0][0], **e["dove"], eccetto=q[1], solo_camion=c == "318.2", testo=str(e.get(1910) or "")[:60], **lim))
    out["no-cartelli"] = (rr, ss); metri = Metri(leggi, [nvdb_posto(x[2]) for x in mezzi + parla])
    for dove, n, rif, g in parla:
        r = metri.rotta(nvdb_posto(rif), dove[n]["punto"])
        if r is not None: dove[n]["rotta"] = round(r + g) % 360
    for n, l, rif, w in mezzi:
        # il verso della linea disegnata: dove le due vanno insieme, i metri crescono come la linea
        a, b = max(zip(l[0], l[0][1:]), key=lambda x: geo.metri(*x)); r = metri.rotta(nvdb_posto(rif), ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)) if len(l) == 1 else None
        if r is not None and abs(scarto(r, rotta(a, b)) - 90) > 30: out["no-ordinanze"][0][n]["verso"] = w if scarto(r, rotta(a, b)) < 90 else -w
    rr, ss = [], []
    # gli ostacoli veri, al loro posto: i cartelli d'altezza con la distanza sotto ne sono solo il preavviso
    for i, e, l in nvdb(leggi, 591, "egenskap(5277)<=4.2"):
        l = [x for x in l if len(x) > 1]; v = e.get(5277); nota = piatto(str(e.get(5285) or ""))
        if not l or e["pedoni"] or re.search(r"sykkel|fortau|ikke skilt|gaml|sentrisk", nota): continue
        q = [a for p, b, a in centro if abs(b - v) < .05 and geo.metri(p, l[0][0]) < 1500]
        if q and q[0] is None: continue
        # la E16 alta 2,7 m non esiste: è la stradina che le passa sopra o sotto
        if e["dove"]["strada"] and not e["dove"]["minore"] and re.match(r"E?\d{1,2}$", e["dove"]["strada"]) and v < 4: ss.append(f"{i} {e['dove']['strada']} {v} m: troppo basso per una strada grande"); continue
        lim = limite("altezza", q[0] if q else v)
        # Sydnes a Bergen (28/12/2026): l'altezza della galleria finiva sulle vie della città che le stanno sopra
        dove = {"Tunnel": "galleria", "Undergang/Bru": "sotto"}.get(e.get(5270))
        if lim: rr.append(riga("no-ostacoli", str(i), linee=l, **e["dove"], livello=dove, testo=str(e.get(5778) or "")[:60], **lim))
    out["no-ostacoli"] = (rr, ss)
    # il cartello d'altezza vicino al suo ostacolo non aggiunge niente, e fra due cartelli lontani chiuderebbe anche le case in mezzo
    noti = [(p, r["m"]) for r in rr for q in r["linee"] for p in (q[0], q[-1])]; celle = {}
    for p, m in noti: celle.setdefault((int(p[0] / .05), int(p[1] / .02)), []).append((p, m))
    def suo(r):
        x, y = int(r["punto"][0] / .05), int(r["punto"][1] / .02)
        return any(abs(m - r["m"]) < .15 and geo.metri(p, r["punto"]) < 1500 for a in (-1, 0, 1) for b in (-1, 0, 1) for p, m in celle.get((x + a, y + b), ()))
    rr, ss = out["no-cartelli"]; via = {r["id"] for r in rr if r["tipo"] == "altezza" and suo(r)}
    out["no-cartelli"] = ([r for r in rr if r["id"] not in via], ss + [f"{i}: lo dice già l'ostacolo" for i in sorted(via)]); return out


# ---------------------------------------------------------------- Estonia, Lettonia, Lituania

TARK = "https://tarktee.transpordiamet.ee/tarktee/rest/services/"
VALE = "/query?where=date_to+IS+NULL+OR+date_to+%3E+CURRENT_TIMESTAMP&outFields=*&outSR=4326&f=json"


def giorno(ms): return None if ms is None else __import__("datetime").datetime.fromtimestamp(ms / 1000, __import__("datetime").timezone.utc).date().isoformat()


def estonia(leggi):
    out = {}
    for f, strato, campo, tipi in (("ee-massa", "restrictions_mass/MapServer/1", "type", {"GROSS_VEHICLE_WEIGHT_LIMIT": "massa", "WEIGHT_LIMIT": "massa", "SEMI_TRAILER_WEIGHT_LIMIT": "massa", "AXLE_LOAD_LIMIT": "asse"}),
                                   ("ee-misure", "restrictions_size/MapServer/0", "restriction_type", {"HEIGHT_LIMIT": "altezza", "WIDTH_LIMIT": "larghezza", "LENGTH_LIMIT": "lunghezza"})):
        d = json.loads(leggi(f + ".json", TARK + strato + VALE))
        if d.get("exceededTransferLimit"): raise Illeggibile(f"{f}: elenco tagliato")
        rr, ss = [], []
        for x in d["features"]:
            a = x["attributes"]; tipo = tipi.get(a[campo]); l = [[[round(p[0], 6), round(p[1], 6)] for p in q] for q in (x.get("geometry") or {}).get("paths", []) if len(q) > 1]
            if tipo is None and "WEIGHT" in a[campo] or a[campo] == "AXLE_LOAD_LIMIT" and tipo is None: continue      # gli stessi di ee-massa
            if not tipo or not l: ss.append(f"{a['objectid']} {a[campo]}"); continue
            lim = limite(tipo, a["restriction_limit"]); s = piatto(a.get("extra_info") or "")
            if lim: rr.append(riga(f, str(a["objectid"]), linee=l, strada=str(a["road_nr"]), eccetto=eccezione(lim, l, "destinazione" if re.search(r"elanik|kohalik|teeninda|sihtkoh", s) else "autorizzati" if re.search(r"\bluba|loal|loata|kooskolast", s) else None),
                                   dal=giorno(a["date_from"]), fino=giorno(a["date_to"]), solo_camion=a[campo].startswith("SEMI"), testo=(a["road_name"] or "") + (": " + a["extra_info"][:100].replace("\n", " ") if a.get("extra_info") else ""), **lim))
        out[f] = (rr, ss)
    return out


LVC = "https://map.transportdata.gov.lv/gis/pg_tileserv/public.mvt_kafkamessages_plannedevent/"


def tessera(b, z, x, y):
    """Gli oggetti di una tessera vettoriale: [(tipo di geometria, attributi, linee in gradi)]."""
    def var(b, i):
        r = s = 0
        while True:
            c = b[i]; i += 1; r |= (c & 127) << s; s += 7
            if c < 128: return r, i
    def campi(b):
        i = 0
        while i < len(b):
            k, i = var(b, i); w = k & 7
            if w == 0: v, i = var(b, i)
            elif w == 2: n, i = var(b, i); v = b[i:i + n]; i += n
            else: n = 4 if w == 5 else 8; v = b[i:i + n]; i += n
            yield k >> 3, v
    def tutti(b):
        i, r = 0, []
        while i < len(b): v, i = var(b, i); r.append(v)
        return r
    def valore(b):
        for k, v in campi(b): return v.decode() if k == 1 else struct.unpack("<f", v)[0] if k == 2 else struct.unpack("<d", v)[0] if k == 3 else (v >> 1) ^ -(v & 1) if k == 6 else v
    out = []
    for f, strato in campi(b):
        if f != 3: continue
        chiavi, valori, oggetti, largo = [], [], [], 4096
        for k, v in campi(strato):
            if k == 2: oggetti.append(v)
            elif k == 3: chiavi.append(v.decode())
            elif k == 4: valori.append(valore(v))
            elif k == 5: largo = v
        def gradi(px, py):
            n = 2 ** z; return [round((x + px / largo) / n * 360 - 180, 6), round(math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (y + py / largo) / n)))), 6)]
        for o in oggetti:
            e, tipo, g = [], 0, []
            for k, v in campi(o):
                if k == 2: e = tutti(v)
                elif k == 3: tipo = v
                elif k == 4: g = tutti(v)
            linee, px, py, i = [], 0, 0, 0
            while i < len(g):
                c, n = g[i] & 7, g[i] >> 3; i += 1
                if c == 7: continue
                for _ in range(n):
                    px += (g[i] >> 1) ^ -(g[i] & 1); py += (g[i + 1] >> 1) ^ -(g[i + 1] & 1); i += 2
                    if c == 1: linee.append([])
                    linee[-1].append(gradi(px, py))
            out.append((tipo, {chiavi[a]: valori[b] for a, b in zip(e[::2], e[1::2])}, linee))
    return out


def lettonia(leggi):
    """La mappa ufficiale delle limitazioni. Quelle «temporary» senza data di fine (disgelo) restano fuori: durano finché gela di nuovo."""
    tutte = {}; pila = [(8, x, y) for x in range(142, 150) for y in range(77, 82)]
    def una(k):
        try: return k, tessera(leggi("lv-%d-%d-%d.pbf" % k, LVC + "%d/%d/%d.pbf" % k), *k)
        except Vuota: return k, []
    with ThreadPoolExecutor(4) as e:
        while pila:
            sotto = []
            for (z, x, y), o in e.map(una, pila):
                if z < 10 and o: sotto += [(z + 1, 2 * x + i, 2 * y + j) for i in (0, 1) for j in (0, 1)]; continue
                for tipo, p, l in o: tutte.setdefault((p.get("id"), p.get("event_enum")), (p, {1: [], 2: []}))[1].setdefault(tipo, []).extend(l)
            pila = sotto
    if not tutte: raise Illeggibile("lettonia: nessuna limitazione")
    out, scarti = [], []
    for (i, ev), (p, l) in sorted(tutte.items(), key=str):
        fino = (p.get("date_to") or "")[:10]
        if p.get("status") != "ACTIVE" or p.get("restriction_type") == "virtual" or p.get("restriction_type") == "temporary" and not fino: continue
        R = [limite("massa", cifra(p.get("mass_restrictions"))), limite("altezza", cifra(p.get("height_restrictions"))), limite("larghezza", cifra(p.get("width_restrictions")))]
        if re.search(r"truck|lorr|heavy|freight", (p.get("restrictions") or "") + ev, re.I) or re.search(r"kravas", piatto(p.get("notes"))) and "aizlieg" in piatto(p.get("notes")): R.append({"tipo": "camion", "t": float((re.search(r"\b(\d+)\s*t\b", p.get("notes") or "") or [0, 3.5])[1])})        # «306. ceļa zīme 10t»
        m = re.match(r"\s*([APV]\d+)\s*\((\d[\d.]*)km(?:-(\d[\d.]*)km)?", p.get("linear_reference") or "")
        linee = [q for q in l[2] if len(q) > 1 and lunga([q]) > 1]; e = "destinazione" if re.search(r"iznemot|apkalpo|piegad", piatto(p.get("notes"))) else None
        for lim in R:
            if not lim: continue
            dove = {"linee": linee} if linee else {"punto": l[1][0][0]} if l[1] else None
            if not dove: scarti.append(f"{i}: senza posto"); continue
            out.append(riga("lettonia", f"{i}-{ev}-{lim['tipo']}", **dove, strada=m and m[1], eccetto=eccezione(lim, linee, e), dal=(p.get("date_from") or "")[:10], fino=fino, testo=" ".join(filter(None, (p.get("linear_reference"), p.get("geographic_name"), p.get("notes"))))[:120], **lim))
    return {"lettonia": (out, scarti)}


EISMO = "https://restrictions.eismoinfo.lt/"
KTVIS = "https://gis.ktvis.lt/arcgis/rest/services/PUB/PUB_KELIO_ELEMENTAI/MapServer/{}/query?where={}&outFields={}&outSR=4326&f=json&orderByFields=objectid&resultOffset="
DESTRA, SINISTRA, SOPRA = "Dešinėje", "Kairėje", "virš"


def ktvis(leggi, nome, strato, dove, campi):
    i, u = 0, KTVIS.format(strato, dove, campi)
    while True:
        d = json.loads(leggi(f"{nome}-{i}.json", u + str(i))); yield from (x for x in d["features"] if x.get("geometry")); i += len(d["features"])
        if not d.get("exceededTransferLimit"): return


def lt_cartelli(leggi):
    """I cartelli «divieto ai camion» delle strade statali. A destra parlano a chi va verso i km che crescono, a sinistra agli altri."""
    lati = {c["code"]: c["name"] for f in json.loads(leggi("lt-lati.json", KTVIS.split("/query")[0].format(0) + "?f=json"))["fields"] if f["name"] == "kelio_puse" for c in f["domain"]["codedValues"]}
    pietre = {}
    for x in ktvis(leggi, "lt-pietre", 24, "galiojimopabaiga+IS+NULL", "objectid,kelionr,piketas"): pietre.setdefault(x["attributes"]["kelionr"], []).append((x["attributes"]["piketas"] or 0, (x["geometry"]["x"], x["geometry"]["y"])))
    rr = []
    for x in ktvis(leggi, "lt-cartelli", 0, "ketkodas=%27304%27+AND+galiojimopabaiga+IS+NULL", "objectid,kelionr,vietakm,kelio_puse,kryptis,info"):
        a = x["attributes"]; lato = lati.get(a["kelio_puse"], ""); s = piatto(a.get("info")); r = None; p = [round(x["geometry"][k], 6) for k in "xy"]
        if SOPRA in lato or "kintamos" in s: continue                       # pannelli luminosi e cartelli su una corsia: non sono un divieto fisso
        if a["kryptis"] in (1, 2) and a["vietakm"] is not None:
            v = sorted(pietre.get(a["kelionr"], ()), key=lambda y: abs(y[0] - a["vietakm"])); prima = next((y for y in v if y[0] < a["vietakm"]), None); dopo = next((y for y in v if y[0] >= a["vietakm"]), None)
            # all'inizio e in fondo alla strada, cioè nei paesi, una delle due pietre manca: valgono le due più vicine dalla stessa parte, se la prima è lì accanto
            q = [y for y in ((prima, dopo) if prima and dopo else sorted(v[:2]) if v and abs(v[0][0] - a["vietakm"]) < 1 else ()) if abs(y[0] - a["vietakm"]) < 3]
            if len(q) == 2 and q[0][0] < q[1][0]: r = round(rotta(q[0][1], q[1][1]) + (180 if a["kryptis"] == 2 else 0)) % 360
        m = re.search(r"(\d+)\s*t\b", s)
        rr.append(riga("lt-cartelli", str(a["objectid"]), punto=p, rotta=r, strada=a["kelionr"] if r is not None or a["kryptis"] in (1, 2) else None, minore="Nuova" in lato, cerca=5000, tipo="camion", t=float(m[1]) if m else 3.5,
                       eccetto="destinazione" if re.search(r"aptarna|isskyrus|gyvento", s) else None, testo=" ".join(filter(None, (a["kelionr"], a.get("info"))))))
    return rr, []


def lituania(leggi):
    out = {}; rr = []
    for x in json.loads(leggi("lt-limiti.json", EISMO)):
        l = x["location"]; q = [float(v) for v in (l.get("polyline") or "").split()]; linea = [[lo, la] for la, lo in zip(q[::2], q[1::2])]
        if len(linea) < 2: continue
        tagli = {}
        for r in x.get("restrictions") or []:
            t = {"weightLimit": "massa", "axleWeightLimit": "asse", "heightLimit": "altezza", "widthLimit": "larghezza"}.get(r["restrictionType"])
            if t and r.get("value") and r.get("transportType") in (None, "All"): tagli[t] = min(tagli.get(t, 99), r["value"])
        for t, v in tagli.items():
            lim = limite(t, v)
            if lim: rr.append(riga("lt-limiti", f"{x['_id']}-{t}", linee=[linea], strada=(l.get("street") or "").split(" ")[0], eccetto=eccezione(lim, [linea]),
                                   # «ONE_DIRECTION» non dice quale: la linea segue sempre i km che crescono, e il senso è quello della carreggiata su cui sta (A1 km 230-235)
                                   solo_sotto=l.get("direction") == "ONE_DIRECTION",
                                   dal=(x.get("startTime") or "")[:10], fino=(x.get("endTime") or "")[:10], testo=(l.get("street") or "")[:90], **lim))
    out["lt-limiti"] = (rr, [])
    try: out["lt-cartelli"] = lt_cartelli(leggi)
    except (Illeggibile, ValueError, KeyError) as e: out["lt-cartelli"] = Illeggibile(str(e)[:160])
    return out


# ---------------------------------------------------------------- Germania: Renania-Vestfalia

SEVAS = "https://sevas.nrw.de/osm/sevas?SERVICE=WFS&REQUEST=GetFeature&VERSION=1.1.0&TYPENAME=restriktionen_segmente&OUTPUTFORMAT=csv"


def renania(leggi):
    """SEVAS, il catasto dei divieti per i mezzi pesanti che i comuni della Renania-Vestfalia danno ai navigatori."""
    csv.field_size_limit(10 ** 8); out, scarti = [], []; tipi = {"253": "camion", "262": "massa", "263": "asse", "264": "larghezza", "265": "altezza", "266": "lunghezza"}
    for x in csv.DictReader(io.StringIO(leggi("de-sevas.csv", SEVAS).decode("utf8"))):
        tipo = tipi.get(x["typ"]); si = lambda *k: any(x["vz_" + j] == "true" for j in k)
        if not tipo: continue
        if si("1048_14", "1048_15", "1049_13", "1010_60"): continue        # vale solo per altri mezzi
        l = wkt(x["WKT"], gira=False); v = cifra(x["wert"])
        if tipo == "camion": v = cifra(x["vz_1053_33"]) or 3.5
        if v is None or not l or len(l[0]) < 2: scarti.append(f"{x['segment_id']} {x['typ']} {x['wert']!r}"); continue
        lim = limite(tipo, v)
        if not lim: continue
        ore = []
        for a, b in (("zeit1_von", "zeit1_bis"), ("zeit2_von", "zeit2_bis")):
            if x[a] and x[b]: ore.append(f"{x[a][:5]}-{x[b][:5]}")
        g = x["tage_einzl"]; gg = ",".join(n for n, c in zip(("Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"), g) if c == "1") if len(g) == 7 and g not in ("0000000", "1111111") else ""
        # le targhe «frei»: Anlieger, Lieferverkehr, Durchgangsverkehr (vietato a chi passa soltanto); autobus e mezzi agricoli non aprono a chi consegna
        chi = [n for n, k in (("residenti", ("1020_30", "1020_12")), ("consegne", ("1026_35",)), ("locale", ("1053_36", "1053_37")), ("autobus", ("1024_14",)), ("agricoli", ("1026_36", "1026_37", "1026_38"))) if si(*k)]
        ecc = "destinazione" if set(chi) & {"residenti", "consegne", "locale"} else None
        out.append(riga("sevas", f"{x['segment_id']}-{x['restrkn_id']}", osm=int(x["osm_id"]) if x["osm_id"].isdigit() else None, linee=l, verso={"1": 1, "2": -1}.get(x["fahrtri"], 0), eccetto=eccezione(lim, l, ecc), orari=" ".join(filter(None, (gg, ",".join(ore)))), testo=x["name"], **({"chi": chi} if chi else {}), **lim))
    return out, scarti


def note(paese):
    """I divieti che né la mappa né un elenco ufficiale dicono, scritti a mano in <paese>-noti.json: ogni riga porta le sue fonti e il suo dubbio. Oltre quel peso
    non si passa di lì da una parte all'altra; chi carica o consegna sì."""
    q = os.path.join(os.path.dirname(os.path.abspath(__file__)), f"{paese}-noti.json")
    if not os.path.exists(q): raise Illeggibile(f"manca {paese}-noti.json")
    return [riga("noti", r["id"], strada=r["strada"], t=r["t"], linee=r["linee"], solo_camion=True, eccetto="destinazione", testo=r["testo"]) for r in json.load(open(q, encoding="utf8"))["divieti"]], []


def germania(leggi):
    out = {}
    for f, k in (("sevas", lambda: renania(leggi)), ("noti", lambda: note("de"))):
        try: out[f] = k()
        except (Illeggibile, KeyError, ValueError) as e: out[f] = Illeggibile(str(e)[:160])
    return out


# ---------------------------------------------------------------- Spagna

BOE = "https://www.boe.es/datosabiertos/api/legislacion-consolidada/id/{}/texto"
# le risoluzioni annuali: ogni gennaio ne esce una nuova, con un altro numero, e la si cerca per titolo; queste valgono se la ricerca non risponde
BOE_ATTI = {"dgt": "BOE-A-2026-1255", "navarra": "BOE-A-2026-2147", "catalogna": "BOE-A-2026-6095"}
BOE_CHI = {"dgt": "ministerio del interior", "navarra": "navarra", "catalogna": "catalu"}
BOE_CERCA = ("https://www.boe.es/datosabiertos/api/legislacion-consolidada?limit=20&query=%7B%22query%22%3A%7B%22query_string%22%3A%7B%22query%22%3A%22titulo%3A(%5C%22medidas%20especiales%20de%20regulaci%C3%B3n%20de%20tr%C3%A1fico"
             "%5C%22%20OR%20%5C%22restricciones%20a%20la%20circulaci%C3%B3n%5C%22)%22%7D%7D%2C%22sort%22%3A%5B%7B%22fecha_publicacion%22%3A%22desc%22%7D%5D%7D")
KMS = r"(\d+(?:[.,]\d+)?)"


def boe_atti(t):
    """L'ultima risoluzione dell'anno di ogni autorità, dall'elenco del BOE (dalla più nuova)."""
    out = {}
    for x in re.findall(r"<item>.*?</item>", t, re.S):
        chi, tit = (piatto(html.unescape((re.search(rf"<{k}[^>]*>(.*?)</{k}>", x, re.S) or ["", ""])[1])) for k in ("departamento", "titulo"))
        for f, k in BOE_CHI.items():
            if k in chi and re.search(r"durante el ano \d{4}", tit): out.setdefault(f, re.search(r"BOE-A-\d{4}-\d+", x)[0])
    return out


def spagna(leggi):
    out = {}
    try: atti = {**BOE_ATTI, **boe_atti(leggi("es-elenco.xml", BOE_CERCA).decode("utf8"))}
    except Illeggibile: atti = BOE_ATTI
    for f, atto in atti.items():
        try: out[f] = {"dgt": boe_tabelle, "navarra": boe_navarra, "catalogna": boe_catalogna}[f](leggi(f"es-{f}.xml", BOE.format(atto)).decode("utf8"))
        except (Illeggibile, IndexError) as e: out[f] = Illeggibile(str(e)[:160])
    return out


def blocco(t, titolo): return re.search(rf'<bloque id="[^"]+"[^>]*titulo="{titolo}".*?</bloque>', t, re.S)[0]


def celle(t): return [[re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", c))).strip() for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", r, re.S)] for r in re.findall(r"<tr.*?</tr>", t, re.S)]


def boe_tabelle(t):
    out, scarti = [], []
    for c in celle(blocco(t, "ANEXO VII")):
        s = re.sub(r"\W|\(.*", "", c[0]) if c else ""
        if not re.fullmatch(r"[A-Z]{1,3}\d+[A-Z]?", s): continue
        k = [x for x in (re.fullmatch(KMS, y) for y in c[1:]) if x]; lim = {"t": 7.5} if any("7.5" in y or "7,5" in y for y in c if "MMA" in y) else {"t": 26} if any("ejes" in y for y in c) else None
        if len(k) < 2 or not lim: scarti.append(" | ".join(c)[:120]); continue
        a, b = (float(x[1].replace(",", ".")) for x in k[:2]); out.append(riga("dgt", f"{s} {a}-{b}", strada=s, km=sorted((a, b)), solo_camion=True, eccetto="destinazione", testo=" | ".join(c)[:120], **lim))
    if not out: raise Illeggibile("dgt: allegato VII vuoto")
    return out, scarti


def boe_navarra(t):
    out, scarti = [], []
    for c in celle(blocco(t, "ANEXO VIII")):
        s = re.sub(r"\W", "", c[0]) if c else ""
        if not re.fullmatch(r"NA?\d+[A-Z]?", s): continue
        k = [float(x.replace(",", ".")) for y in c[1:] for x in re.findall(KMS, y)][:2]
        if len(k) < 2: scarti.append(" | ".join(c)[:120]); continue
        senso = piatto(" ".join(c)); verso = -1 if "descendente" in senso else 1 if "ascendente" in senso else 0 if "ambos" in senso else 1 if k[1] > k[0] else -1      # la colonna «Sentido»: i km stanno sempre in ordine
        out.append(riga("navarra", f"{s} {k[0]}-{k[1]}", strada=s, km=sorted(k), verso=verso, solo_camion=True, eccetto="destinazione", t=7.5, testo=" | ".join(c)[:120]))
    m = re.search(rf"4 o más ejes.{{0,220}}?carretera N-121-C, entre los P\.K\. {KMS} y {KMS}(,? sentido Tarazona)?", t, re.S)
    if m: out.append(riga("navarra", "N121C", strada="N121C", km=[float(m[1].replace(",", ".")), float(m[2].replace(",", "."))], verso=int(bool(m[3])), t=26, solo_camion=True, eccetto="destinazione"))      # le pietre crescono da Tudela a Tarazona
    return out, scarti


def boe_catalogna(t):
    out, scarti = [], []; p = [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", x))).strip() for x in re.findall(r"<p[^>]*>(.*?)</p>", t, re.S)]; lim = None
    for s in p:
        m = re.match(r"([89])\.1 ", s)
        if m: lim = {"8": 26, "9": 7.5}[m[1]]
        elif re.match(r"(?:\d+\.\d+|[A-Z]?\d+\.|10) ", s): lim = None
        if not lim: continue
        q = re.search(r"\b(AP|C|N|A|B|BV|GI|GIV|L|LV|T|TV)-(\d+[a-z]?|I{1,3})\b", s); k = [float(x.replace(" ", "").replace(",", ".")) for x in re.findall(r"PK (\d+(?: \d{3})?(?:,\d+)?)", s)]
        if q and len(k) >= 2: out.append(riga("catalogna", f"{q[1]}{q[2]} {k[0]}-{k[1]}", strada=q[1] + q[2], km=sorted(k[:2]), t=lim, solo_camion=True, eccetto="destinazione", testo=s[:120]))
        elif q and re.match(r"[–a-z]", s): scarti.append(s[:120])
    return out, scarti


PAESI = {"netherlands": olanda, "belgium": fiandre, "france": francia, "norway": norvegia, "estonia": estonia, "latvia": lettonia, "lithuania": lituania, "germany": germania, "spain": spagna}
