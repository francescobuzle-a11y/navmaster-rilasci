#!/usr/bin/env python3
"""I divieti per i camion letti dagli elenchi ufficiali, uno per Paese, tutti nella stessa forma (divieti-<paese>.json).

Regole, in ordine d'importanza:
- entra solo quello che una fonte ufficiale scrive; una riga che non si capisce si conta fra le scartate, non si indovina;
- una fonte che non risponde, vuota o molto più corta di prima non toglie niente: restano le sue righe di prima, con la
  data dell'ultima lettura (`letto`). Così un divieto sparisce solo perché l'elenco non lo dice più;
- «eccetto»: "destinazione" se la fonte lo scrive, "autorizzati" se passa solo chi ha il permesso, "non detto" dove
  l'elenco non ha posto per le eccezioni e il tratto è lungo (un centro abitato): chi mappa lascia la consegna.

Una riga: {id, fonte, strada, km: [da, a] | linee: [[[lon, lat], …], …], verso: 0 tutti e due, 1 nel verso della linea o
dei km, -1 contrario, tipo: massa | asse | camion (t) | altezza | lunghezza | larghezza (m), eccetto, orari, dal, fino,
solo_camion: il limite vale per i soli camion, testo}. Solo libreria standard.
Uso: raccogli.py <paese>… --fuori cartella [--prima cartella] [--pagine cartella] [--salva cartella]
     raccogli.py italy --fuori cartella --archivia     da un computer che legge ANAS: rifà it-anas.json
"""
import argparse, gzip, html, io, json, os, re, struct, subprocess, sys, time, unicodedata, zipfile
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo, zone
from base import AGENTE, CAMION_T, Illeggibile, Pagine, numero, piatto, pulito, riga

MENO_DI = 0.6            # un elenco più corto di così rispetto a prima non si crede

CESTRIN = "https://www.cestrin.ro/restrictii/"
KOZUT = "https://internet.kozut.hu/tehergepjarmuvekre-vonatkozo-korlatozasok/layers/Korltozstpusa_1.js"
OOE = "https://e-gov.ooe.gv.at/at.gv.ooe.dorisdaten/DORIS_V/LKW_FAHRVERBOTE.zip"
ANAS = "https://www.stradeanas.it/anas_ordinanzeweb/searchordinanze"
BOLZANO = ("https://geoservices1.civis.bz.it/geoserver/p_bz-TransportNetwork/ows?service=WFS&version=2.0.0&request=GetFeature"
           "&typeNames=p_bz-TransportNetwork:UseConditions-Limitations&outputFormat=application/json&srsName=EPSG:4326")
PISA = "https://maps.provincia.pisa.it/metarepo2/api/datasets/limitiportata/download"


# ---------------------------------------------------------------- Romania

def tabella(pagina):
    """Le righe di una tabella HTML, con le celle larghe ripetute vuote."""
    t = pagina.decode("cp1252", "replace"); out = []
    for tr in re.findall(r"<tr.*?</tr>", t, re.S | re.I):
        c = []
        for a, td in re.findall(r"<t[dh]([^>]*)>(.*?)</t[dh]>", tr, re.S | re.I):
            m = re.search(r"colspan=[\"']?(\d+)", a)
            c += [pulito(td)] + [""] * (int(m[1]) - 1 if m else 0)
        if any(c): out.append(c)
    return out


MASSA_RO = re.compile(r"\bmasa\b|tonaj|greutate")
PONTE_RO = re.compile(r"\bpod|supratravers|degrad|cedare|alunecare")


def romania_elenco(righe, fonte, primo):
    """I limiti di massa di un elenco CESTRIN; `primo` = la colonna della massa totala di sinistra."""
    out, scarti = [], []
    for r in righe:
        if len(r) < primo + 2 or not re.fullmatch(r"\d+", r[0]) or r[1] not in ("DN", "A", "AUTOSTRADA"): continue
        j = next((k for k in (13, 12, 14) if k < len(r) and MASSA_RO.search(piatto(r[k]))), None)
        if j is None: continue
        s = j - 13                                      # righe con una cella in più o in meno prima dei valori
        if s == -1 and MASSA_RO.search(piatto(r[13])): s = 0
        v = [numero(r[k]) for k in (primo + s, primo + s + 4) if k < len(r)]
        v = [x for x in v if x]
        ax = numero(r[primo + s + 1]) if primo + s + 1 < len(r) else None
        km = [numero(r[k]) for k in (3, 5, 7, 9)]
        if km[0] is None or km[1] is None or not (v or ax) or (v and min(v) < 1.5):
            scarti.append(" ".join(x for x in r if x)[:140]); continue
        a = km[0] + km[1] / 1000
        b = km[2] + (km[3] or 0) / 1000 if km[2] is not None else a
        if b < a: a, b = b, a
        testo = " ".join(x for x in r[10:14] if x)
        lungo = b - a > 0.6 and not PONTE_RO.search(piatto(" ".join(r[12:14])))
        nome = ("A" if r[1].startswith("A") else "DN") + re.sub(r"^A(?=\d)", "", r[2].replace(" ", ""))
        out.append(riga(fonte, f"{nome} {a:.3f}-{b:.3f} {min(v) if v else ax:g}{'' if v else 'a'}", strada=nome, km=[round(a, 3), round(b, 3)],
                        t=min(v) if v else ax, tipo="massa" if v else "asse", eccetto="non detto" if lungo else None, testo=testo))
    return list({x["id"]: x for x in out}.values()), scarti


def romania(leggi):
    indice = leggi("ro-indice.htm", CESTRIN).decode("cp1252", "replace")
    link = [html.unescape(x) for x in re.findall(r'href="(restrictii/[^"]+)"', indice)]
    def scegli(che):
        x = [y for y in link if che in y]
        if len(x) != 1: raise Illeggibile(f"CESTRIN: elenco {che} non trovato")
        return CESTRIN + x[0].replace(" ", "%20")
    perm = tabella(leggi("ro-perm.htm", scegli("/Permanente/")))
    temp = tabella(leggi("ro-temp.htm", scegli("/Temporare/")))
    if len(perm) < 3000 or not any("permanente" in piatto(" ".join(r)) for r in perm[:3]): raise Illeggibile("CESTRIN: elenco permanente non riconosciuto")
    a, sa = romania_elenco(perm, "cestrin-permanente", 15)
    b, sb = romania_elenco(temp, "cestrin-temporanea", 14)
    c = romania_masse(tabella(leggi("ro-massa.htm", scegli("Masa%20maxima" if any("Masa%20maxima" in y for y in link) else "Masa maxima"))), a + b)
    return {"cestrin-permanente": (a, sa), "cestrin-temporanea": (b, sb), "cestrin-massa": (c, [])}


def romania_masse(righe, precise):
    """L'elenco mensile dà la massa ammessa di ogni tratto di strada, arrotondata: serve solo dove nessuna riga precisa la spiega."""
    out = []
    for r in righe:
        if len(r) < 8: continue
        a, b, t = numero(r[2]), numero(r[3]), numero(r[7])
        if a is None or b is None or not t or t >= CAMION_T: continue
        nome = ("DN" if r[0] == "DN" else "A") + r[1]; t = {8: 7.5, 4: 3.5}.get(t, t)
        if any(p["strada"] == nome and p["tipo"] == "massa" and p["t"] < CAMION_T and p["km"][0] <= b + .05 and p["km"][1] >= a - .05 for p in precise): continue
        out.append(riga("cestrin-massa", f"{nome} {a:.3f}-{b:.3f} {t:g}", strada=nome, km=[a, b], t=t, eccetto="non detto", testo=f"{r[4]} - {r[5]} {r[6]}"))
    return out


def romania_ancore(leggi):
    """Dove cadono i km, per chi li mette sulla mappa: gli incroci, i paesi e i capi di ogni strada scritti nell'elenco
    mensile, e i punti del rilievo del rumore (ro-km.json: DN trafficate, fuori città, CC BY 4.0)."""
    out, capi = [], {}
    link = [html.unescape(x).replace(" ", "%20") for x in re.findall(r'href="(restrictii/[^"]+)"', leggi("ro-indice.htm", CESTRIN).decode("cp1252", "replace"))]
    for r in tabella(leggi("ro-massa.htm", CESTRIN + next(x for x in link if "Masa" in x))):
        if len(r) < 8 or numero(r[2]) is None or numero(r[3]) is None: continue
        mia = ("DN" if r[0] == "DN" else "A") + r[1]; c = capi.setdefault(mia, [1e9, -1])
        for km, p in ((numero(r[2]), r[4].upper()), (numero(r[3]), r[5].upper())):
            c[0], c[1] = min(c[0], km), max(c[1], km)
            if p.startswith("INT") or re.search(r"\bINT\b", p):
                for t, n in re.findall(r"(?<![A-Z])(DN|DJ|A)\s?(\d+[A-Z]{0,2})\b", p.replace("INTDN", "INT DN")):
                    if t + n != mia: out.append((mia, km, "incrocio", t + n))
            else: out.append((mia, km, "posto", p))
    q = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ro-km.json")
    punti = [{"strada": s, "km": k, "punto": p} for s, k, p in json.load(open(q))["punti"]] if os.path.exists(q) else []
    return [{"strada": s, "km": k, c: v} for s, k, c, v in sorted(set(out))] + [{"strada": s, "capi": c} for s, c in capi.items()] + punti


# ---------------------------------------------------------------- Ungheria

def ungheria(leggi):
    t = leggi("hu.js", KOZUT).decode("utf8")
    try: f = json.loads(t[t.index("{"):].strip().rstrip(";"))["features"]
    except ValueError as e: raise Illeggibile(f"Magyar Közút: {e}")
    if len(f) < 1500: raise Illeggibile(f"Magyar Közút: solo {len(f)} tratti")
    out, scarti = [], []
    for x in f:
        p = x["properties"]
        for tipo, t_, ecc in ((p["SULYKTIP_L"], p["SULYKORL"], p["SULYKIEG"]), (p["SULYKTIPP2"], p["SULYKORLP1"], p["SULYKIEGP1"])):
            if not tipo: continue
            m = re.search(r"\((\d+)(/c)?\)", tipo); segno = m[1] if m else ""
            e = piatto(ecc)
            if segno in ("52", "46", "47"): continue                 # merci pericolose, rimorchi: non sono limiti del camion intero
            if segno == "53" and t_ is None: continue                 # zona a traffico limitato senza un peso
            if segno not in ("38", "39", "43", "44", "53") or (t_ is None and segno != "43"): scarti.append(f"{p['KSZAM']} {p['KSZELV']} {tipo} {t_}"); continue
            ore = re.search(r"(\d{1,2})(?::00)?\s*-\s*(\d{1,2})(?::00)?", ecc or "")
            dest = re.search(r"ce?l?forg|aruszall|szallitas|cimzett", e)
            km = [int(a) + int(b) / 1000 for a, b in (re.fullmatch(r"\s*(\d+)\s*\+\s*(\d+)\s*", p[k]).groups() for k in ("KSZELV", "VSZELV"))]
            out.append(riga("kozut", f"{p['KSZAM']} {km[0]:.3f}-{km[1]:.3f} {segno} {t_ or ''} {int(p['PKOD'] or 0)}".strip(), strada=p["KSZAM"], km=km,
                            linee=x["geometry"]["coordinates"], tipo={"39": "asse", "43": "camion"}.get(segno, "massa"), t=t_,
                            eccetto="destinazione" if dest else "autorizzati" if "engedel" in e else None, solo_camion=segno == "44",
                            orari=f"{int(ore[1]):02d}:00-{int(ore[2]) % 24:02d}:00" if ore else None, testo=ecc))
    # il registro scrive i due sensi in due righe uguali, «1» verso i km che crescono e «2» contro: chi non ha la gemella vale in un senso solo (la 84 a
    # Sopron, km 128,8-129,1). Le altre restano dei due sensi, come se fossero una
    out = list({x["id"]: x for x in out}.values()); gemelle = {}; chiave = lambda r: (r["strada"], *r["km"], r["tipo"], r.get("t"), r.get("orari"))
    for r in out: gemelle.setdefault(chiave(r), set()).add(r["id"].rsplit(" ", 1)[1])
    for r in out:
        s = gemelle[chiave(r)]
        if s in ({"1"}, {"2"}): r["verso"] = 1 if s == {"1"} else -1
    return {"kozut": (out, scarti)}


# ---------------------------------------------------------------- Austria

def dbf(b, enc="utf8"):
    n, h, r = struct.unpack("<IHH", b[4:12]); campi, o = [], 32
    while b[o] != 13: campi.append((b[o:o + 11].split(b"\0")[0].decode(), b[o + 16])); o += 32
    for i in range(n):
        q, d = h + i * r + 1, {}
        for k, l in campi: d[k] = b[q:q + l].decode(enc, "replace").strip(); q += l
        yield d


def shp(b):
    """Le linee di uno shapefile (anche con Z o M): per ogni riga le sue parti."""
    o = 100
    while o < len(b):
        l = struct.unpack(">i", b[o + 4:o + 8])[0] * 2; r = b[o + 8:o + 8 + l]; o += 8 + l
        if struct.unpack("<i", r[:4])[0] == 0: yield []; continue
        np, nt = struct.unpack("<2i", r[36:44]); ini = list(struct.unpack(f"<{np}i", r[44:44 + 4 * np])) + [nt]; q = 44 + 4 * np
        p = [struct.unpack("<2d", r[q + 16 * i:q + 16 * i + 16]) for i in range(nt)]
        yield [p[a:c] for a, c in zip(ini, ini[1:])]


DEST_AT = re.compile(r"ziel|quell|anrain|anlieg|zustell|lieferung")


def at_zone():
    """Le zone dei testi austriaci e i loro confini, scritte da zone.py; senza il file nessuna deroga ha una zona, e tutto resta com'era."""
    q = os.path.join(os.path.dirname(os.path.abspath(__file__)), "at-zone.json.gz")
    return json.load(gzip.open(q)) if os.path.exists(q) else {"testi": {}, "inizi": {}, "zone": {}, "_fonti": []}


def con_zona(zz, testo):
    z = zone.zona(zz, testo); return {"zona": z, "gruppo": zone.gruppo(testo)} if z else {}


def austria_alta(leggi):
    z = zipfile.ZipFile(io.BytesIO(leggi("at-ooe.zip", OOE)))
    righe, linee = list(dbf(z.read("LKW_FAHRVERBOTE.dbf"))), list(shp(z.read("LKW_FAHRVERBOTE.shp")))
    if len(righe) != len(linee) or len(righe) < 40: raise Illeggibile("Alta Austria: tabella e linee non tornano")
    out, scarti, zz = [], [], at_zone()
    for r, l in zip(righe, linee):
        t, c = numero(r["Gewicht_t"]), piatto(r["Ausnahmenl"])
        if t is None or not l or float(r["Zeitraumbe"] or 0): scarti.append(f"{r['StraßenNr']} {r['Gewicht_t']} {r['Verbot_Bes'][:60]}"); continue
        a, b, d = float(r["vonStrkm"]), float(r["bisStrkm"]), int(float(r["Richtung"]))
        out.append(riga("ooe", f"{r['StraßenNr']} {a:.3f}-{b:.3f} {t:g} {d}", strada=r["StraßenNr"], km=[a, b], t=t,
                        linee=[[geo.AUSTRIA_CENTRALE(x, y) for x, y in p] for p in l], verso={1: 1, 2: -1}.get(d, 0), solo_camion=True,
                        eccetto="destinazione" if DEST_AT.search(c) else "autorizzati" if c else "non detto",
                        testo=f"{r['Verordnung']}. {r['Ausnahmenl'][:160]}", **con_zona(zz, r["Ausnahmenl"])))
    return out, scarti


# Il nome dice un senso («Richtung Osten»), il disegno l'altro, e il divieto gemello non c'è. Senza l'ordinanza non si sa chi ha ragione: vale nei due sensi.
# La B311 fra Lend e Lofer: tutte le altre strade del Salisburghese hanno i due sensi in due codici, a lei manca il secondo; l'ordinanza della BH Zell am
# See (12/06/2007, 30608/367143/45-2007) vieta «im gesamten Bereich des Bezirkes», e chi veniva da Lofer passava per 61 km (30/12/2026).
GIP_DUBBI = ("AT5_ZE_22_01_1", "AT5_ZE_22_01_2", "AT5_ZE_22_01_3", "AT3_KU_14_01_16", "AT3_KR_ME_19_01_2", "AT5_SL_26_01", "AT7_IL_26_02_3", "AT1_BL_12_01_2")


# «7,5 t ab der Bezirksgrenze Pongau/Lungau» (BH Tamsweg 20/07/2020), ma il GIP comincia 1,9 km prima, a Obertauern: chi consegna lì nel Pongau risultava
# vietato di sicuro (30/12/2026). Il pezzo che cade nel distretto accanto si toglie
GIP_FUORI = {"AT5_TA_10_01_1": "AT-504", "AT5_TA_10_01_2": "AT-504"}
# il GIP vieta quasi tutta la L269, l'ordinanza 494 m: quelli stanno in sbg.py
GIP_NO = ("AT5_JO_36_01_1", "AT5_JO_36_01_2", "AT5_JO_36_01_3")


def austria_gip(alta):
    """L'archivio nazionale GIP, che gip.py ha già ridotto in at-gip.json.gz. `alta`: le strade che l'elenco dell'Alta Austria dà già, e meglio. Non le ha
    tutte: B147, B156 e L505 del distretto di Braunau (ordinanze del 27/04/2020, 7,5 t nei due sensi) ci mancavano il 28/12/2026."""
    q = os.path.join(os.path.dirname(os.path.abspath(__file__)), "at-gip.json.gz")
    if not os.path.exists(q): raise Illeggibile("manca at-gip.json.gz")
    out, scarti, zz = [], [], at_zone()
    for r in json.load(gzip.open(q))["divieti"]:
        n = piatto(r["nome"])
        if r["codice"].startswith("AT4") and r["strada"] in alta or r["codice"] in GIP_NO: continue
        if r["codice"] in GIP_FUORI: r["linee"] = geo.senza(r["linee"], zz["zone"].get(GIP_FUORI[r["codice"]], {}).get("poligoni", []))
        if not r["linee"]: continue
        if re.search(r"zeitlich|nachtfahr|sommer|winter|\buhr\b", n): scarti.append(r["nome"]); continue
        t = re.search(r"(?:uber|mehr als|>|gesamtgewicht von)\s*([\d,]+)\s?t", n); t = numero(t[1]) if t else {1: 3.5, 2: 7.5}.get(r["classe"])
        out.append(riga("gip", r["id"], strada=r["strada"], t=t, tipo="massa" if t else "camion", linee=r["linee"], verso=0 if any(re.search(rf"\b{x}\b", r["codice"]) for x in GIP_DUBBI) else r["verso"], eccetto="destinazione", solo_camion=bool(t), testo=f"{r['codice']} {r['nome']}"[:170], **con_zona(zz, r["nome"])))
    return out, scarti


def austria_sbg():
    """I divieti che il GIP non ha ancora, scritti a mano in sbg.py dalle ordinanze del Land Salisburgo (at-sbg.json). `solo_zona` (B320, B158, L227): senza i confini
    delle zone non si può dire chi è vietato, e la riga non vale."""
    q = os.path.join(os.path.dirname(os.path.abspath(__file__)), "at-sbg.json")
    if not os.path.exists(q): raise Illeggibile("manca at-sbg.json")
    zz = at_zone()
    righe = [riga("sbg", r["id"], strada=r["strada"], km=r["km"], t=r["t"], linee=r["linee"], verso=r.get("verso", 0), tipo="smentito" if "togli" in r else "massa" if r["t"] else "camion", togli=r.get("togli"), attesi=r.get("attesi"),
                  eccetto=r.get("eccetto", "destinazione"), solo_camion=bool(r["t"]) and not r.get("massa"), solo_zona=r.get("solo_zona"), orari=r.get("orari"), chi=r.get("chi"),
                  testo=f"{r['ordinanza']}. {r['testo']}", **con_zona(zz, r["testo"])) for r in json.load(open(q, encoding="utf8"))["divieti"]]
    return [r for r in righe if r.get("zona") or not r.get("solo_zona")], [r["testo"] for r in righe if r.get("solo_zona") and not r.get("zona")]


def austria(leggi):
    esito = {}
    try: esito["ooe"] = austria_alta(leggi)
    except (Illeggibile, ValueError, KeyError) as e: esito["ooe"] = Illeggibile(str(e))
    try: esito["gip"] = austria_gip(set() if isinstance(esito["ooe"], Exception) else {r["strada"] for r in esito["ooe"][0]} | {s.split()[0] for s in esito["ooe"][1]})      # anche le scartate: L1186 vale a ore
    except Illeggibile as e: esito["gip"] = e
    try: esito["sbg"] = austria_sbg()
    except Illeggibile as e: esito["sbg"] = e
    return esito


# ---------------------------------------------------------------- Italia

MERCI_IT = r"trasporto (?:di )?merci|trasportano merci|autocarri|autotreni|autoarticolati|mezzi pesanti"
STRADA_IT = re.compile(r"\b(SS|SP|SR|NSA|SGC|R\.\s?A\.|RA|A)\s*(\d+)\b((?:(?!\b(?:SS|SP|SR|NSA|SGC)\s*\d)[^,;])*?)\s(?:dal|al) km\s*(\d+)\+(\d+)(?:\s+al km\s*(\d+)\+(\d+))?(?=([^;]{0,90}))")


# «direzione Colle Val d'Elsa»: il nome finisce alla virgola, a un numero o a una di queste parole
META_IT = re.compile(r"\b(?:dir(?:ezione|\.)|verso|senso di marcia) *([a-z'](?:(?!\bdir(?:ezione|\.)|\bverso\b)[a-z' .-])*)")
NOME_FINITO = {"in", "a", "al", "all", "alla", "dal", "da", "dalla", "per", "con", "su", "sul", "sulla", "che", "nel", "nella", "tra", "fra", "ad", "sia", "km", "attuando", "corsia", "carreggiata", "eccetto", "tranne"}
NON_POSTI = {"monte", "valle", "mare", "nord", "sud", "est", "ovest", "opposta", "opposto", "obbligatoria", "di", "del", "della", "la", "il", "lo"}
SIGLE_IT = dict(re.findall(r"([a-z]{2}):([a-z' ]+?)(?=\s+[a-z]{2}:|$)", """ag:agrigento al:alessandria an:ancona ao:aosta ar:arezzo ap:ascoli piceno at:asti av:avellino ba:bari bt:barletta bl:belluno bn:benevento bg:bergamo bi:biella bo:bologna
bz:bolzano bs:brescia br:brindisi ca:cagliari cl:caltanissetta cb:campobasso ce:caserta ct:catania cz:catanzaro ch:chieti co:como cs:cosenza cr:cremona kr:crotone cn:cuneo en:enna fm:fermo fe:ferrara fi:firenze
fg:foggia fc:forli fr:frosinone ge:genova go:gorizia gr:grosseto im:imperia is:isernia aq:l'aquila sp:la spezia lt:latina le:lecce lc:lecco li:livorno lo:lodi lu:lucca mc:macerata mn:mantova
ms:massa mt:matera me:messina mi:milano mo:modena mb:monza na:napoli no:novara nu:nuoro or:oristano pd:padova pa:palermo pr:parma pv:pavia pg:perugia pu:pesaro pe:pescara pc:piacenza pi:pisa pt:pistoia
pn:pordenone pz:potenza po:prato rg:ragusa ra:ravenna rc:reggio calabria re:reggio emilia ri:rieti rn:rimini rm:roma ro:rovigo sa:salerno ss:sassari sv:savona si:siena sr:siracusa so:sondrio
ta:taranto te:teramo tr:terni to:torino tp:trapani tn:trento tv:treviso ts:trieste ud:udine va:varese ve:venezia vb:verbania vc:vercelli vr:verona vv:vibo valentia vi:vicenza vt:viterbo""".replace("\n", " ")))


def anas_nomi(dopo):
    """I posti verso cui va un tratto, per intero: «direzione Colle Val d'Elsa», «in dir. RM-IS» (Isernia: si legge la seconda). None se la frase vale nei due
    sensi o dopo un «e» ne nomina un altro."""
    if re.search(r"entramb[ei]|ambo |ambedue|ambi i|due sensi|doppio senso", dopo): return None
    out = []
    for m in META_IT.finditer(dopo):
        if x := re.match(r"(?:([a-z]{2}) ?- ?)?([a-z]{2})\b(?![a-z'])", m[1]):
            if (x[1] is None or x[1] in SIGLE_IT) and x[2] in SIGLE_IT and x[2] not in NOME_FINITO: out.append(SIGLE_IT[x[2]]); continue
        nome = []; parole = m[1].replace(".", " ").split()
        for i, p in enumerate(parole):
            if p in ("e", "ed"):
                if nome and i + 1 < len(parole) and len(parole[i + 1]) > 2 and parole[i + 1] not in NOME_FINITO: return None
                break
            if p in NOME_FINITO or p.startswith(("all'", "dall'", "sull'", "nell'")) or not nome and p in NON_POSTI or p == "-": break
            nome.append(p)
        if nome and len(nome[0]) + len(nome) > 3: out.append(" ".join(nome))
    return sorted(set(out))


def anas_mete(dopo):
    """I posti verso cui vale un tratto, quando il nome della strada non dice da che parte crescono i km: «SS361 … direzione Macerata». Li cerca colloca.py
    sulla mappa. Niente se la frase vale nei due sensi o ne nomina due."""
    return anas_nomi(dopo) or []


def anas_verso(nome, dopo):
    """Il senso di un tratto: 1 verso i km che crescono, -1 il contrario, 0 tutti e due. «A19 PALERMO - CATANIA … direzione Palermo»: i km partono dal
    primo nome, quindi si va verso i km più bassi."""
    mete = anas_nomi(dopo)
    if mete is None: return 0
    if "decrescente" in dopo or "carreggiata sinistra" in dopo: return -1
    if "crescente" in dopo or "carreggiata destra" in dopo: return 1
    capi = [x.split() for x in piatto(nome).split(" - ")]
    if len(capi) != 2 or not mete: return 0
    v = {-1 if m in capi[0] else 1 if m in capi[1] else 0 for m in (x.split()[0] for x in mete)}
    return v.pop() if len(v) == 1 else 0


# un divieto su queste corsie non è un divieto sulla strada: il camion viaggia a destra. Nemmeno quello di uno svincolo o del sottopasso (28/12/2026: i 7 t
# delle rampe di Civitavecchia chiudevano la SS698, i 3,9 m di un sottopasso la SS348 Feltrina che gli passa sopra)
CORSIA_ALTRA = re.compile(r"\b(?:sull[ae]? (?:corsi[ae] di (?:sorpasso|sinistra|emergenza|accelerazione|decelerazione)|ramp[ae])|(?:sull[oae]?|sugli|sul|nel) (?:svincol[oi]|sottopass[oi]|complanar[ei]))")
CORSIA_SUA = re.compile(r"tutte le corsie|corsi[ae] di (?:marcia|destra)")
# il divieto è di un'altra strada, e ANAS lo scrive col km della statale vicina: la complanare della SS106 sul Tara, la comunale che scavalca la SS16 a Bari, il
# cavalcavia fra la A14 e la SS16 ad Ancona. «Su tutte le corsie» qui vuol dire di quella strada, e a volte lo dice solo l'oggetto
ALTRA_STRADA = re.compile(r"\bsull[ae] complanar[ei]|\bsulla strada (?:comunale|provinciale|vicinale|poderale|interpoderale)|\bcavalcavia in (?:uscita|entrata|ingresso)")
ALTRA_STRADA_QUI = re.compile(ALTRA_STRADA.pattern + r"|\bdella strada (?:comunale|provinciale|vicinale|poderale|interpoderale)")


# «divieto oltre 26 t sulla corsia di marcia, passaggio obbligatorio sulla corsia centrale» (ponte della SS16 al km 51, 398/2022/VE): quei camion passano, in
# mezzo e distanziati. Il divieto vero è quello dello stesso ponte «su tutte le corsie», a 86 t
CORSIA_SOLA = re.compile(r"\bsulla corsia di (?:marcia|destra)\b")
OLTRE_T = re.compile(r"massa[a-z ]*superiore a\s*([\d.,]+)\s*t")

# Il divieto è di un ponte solo, che i km della strada non distinguono dalle carreggiate a raso lì accanto. 760/2026/AN, 3,5 t fino al 31/05/2027, la ripete
# l'avviso AN 3784/2026 «direzione: entrambe»: il cavalcavia «in uscita dalla A14» ad Ancona Sud, km 307+150, è la way 28087500 di OpenStreetMap. Contati lungo
# la strada, il ponte accanto (28620785) sta ai km 306,84-307,01, fuori dal tratto, e porta alla Variante Sud: resta aperto (30/12/2026)
ANAS_PONTI = {"760/2026/AN": ("SS16", 3.5, [[[13.51488, 43.53398], [13.51381, 43.53344]]])}


def anas_strade(testo):
    """I tratti di una frase ANAS: (strada, da km, a km, verso, mete). Quelli su una corsia che il camion non usa restano fuori (SS47 Valsugana, 28/12/2026:
    3,5 t sulla sola corsia di sorpasso, a destra si passa fino a 44 t)."""
    out = []
    for m in STRADA_IT.finditer(testo):
        su = re.match(r"\s*/?\s*(bis|ter|quater|quinquies|dir(?:\s?/?\s?[A-C])?|var(?:\s?/?\s?[A-C])?|racc)\b", m[3], re.I)
        a = int(m[4]) + int(m[5]) / 1000; b = int(m[6]) + int(m[7]) / 1000 if m[6] else a
        dopo = piatto(re.split(r"\b(?:SS|SP|SR|R\.A\.|NSA|SGC|A) ?\d", testo[m.start(8):m.start(8) + 320])[0])
        if ALTRA_STRADA_QUI.search(dopo) or CORSIA_ALTRA.search(dopo) and not CORSIA_SUA.search(dopo): continue
        v = anas_verso(m[3], dopo); mete = [] if v else anas_mete(dopo)
        # «dal km 81 al km 78, direzione Civitavecchia»: i km sono scritti nel verso di marcia
        if not v and a > b and len(mete) == 1: v, mete = -1, []
        out.append((re.sub(r"[.\s]", "", m[1]) + m[2] + (re.sub(r"[\s/]", "", su[1].lower()) if su else ""), min(a, b), max(a, b), v, mete))
    return out


SOLO_NEVE = re.compile(r"(?:in caso di|in presenza di|durante|con) (?:[a-z]+ ){0,3}(?:nev[ei]\b|nevos|nevicat|ghiacci|strad[ae] ghiacciat)|solo con (?:neve|ghiaccio)")


def anas(leggi):
    ordini = []
    for lim in "TE":
        p, tot = 1, 1
        while p <= tot:
            d = json.loads(leggi(f"it-anas-{lim}{p}.json", ANAS, "action=search_ordinanze", f"page={p}", "causa=*", "causa_dett=*", "area_compartimentale=*",
                                 "strada=*", "numero_ordinanza=", f"limitazioni={lim}", f"data_validita_inizio={datetime.now():%Y-%m-%d}", "data_validita_fine=", f"random={p}"))
            if not d.get("esito"): raise Illeggibile("ANAS: risposta senza esito")
            tot = int(d["tot_pagine"]); ordini += d["results"]; p += 1
            if not getattr(leggi, "da", None): time.sleep(1)
    out, scarti = [], []
    for o in {x["ID"]: x for x in ordini}.values():
        oggetto = piatto(pulito(o.get("OGGETTO") or ""))
        # «trova applicazione in caso di neve o di strada ghiacciata»: d'estate, e d'inverno col sereno, si passa (SS650 Trignina, SS16, SS17, 28/12/2026)
        if piatto(o.get("CAUSA_DETT") or "") == "neve" or SOLO_NEVE.search(oggetto): scarti.append(f"{o['NUMERO_ORDINANZA']}: vale solo con la neve o il ghiaccio"); continue
        ponte = ANAS_PONTI.get(o["NUMERO_ORDINANZA"])
        if ponte:
            tutto = piatto(pulito(o["RIEPILOGO"])); fine = re.search(r"chiusura al traffico a partire dal (\d\d)/(\d\d)/(\d{4}).{0,40}? fino al (\d\d)/(\d\d)/(\d{4})", tutto)
            if fine and numero((OLTRE_T.search(tutto) or [0, "0"])[1]) == ponte[1]:
                out.append(riga("anas", f"{o['NUMERO_ORDINANZA']} {ponte[0]} ponte", strada=ponte[0], linee=ponte[2], t=ponte[1], dal="-".join(fine.group(3, 2, 1)), fino="-".join(fine.group(6, 5, 4)),
                                testo=f"Ordinanza {o['NUMERO_ORDINANZA']}"))
                continue
        if m := ALTRA_STRADA.search(oggetto): scarti.append(f"{o['NUMERO_ORDINANZA']}: di un'altra strada: {oggetto[max(0, m.start() - 60):m.end() + 50]}"); continue
        pezzi = [x.partition("attuando i seguenti provvedimenti")[::2] for x in
                 re.split(r"L'Ordinanza sarà applicata all[ae] seguent[ei] tratt[ae]:?|L'Ordinanza sarà applicata alla tratta", pulito(o["RIEPILOGO"]))[1:]]
        obbligo = {(s[:3], numero(m[1])) for testa, coda in pezzi if "passaggio obbligatorio" in coda and (m := OLTRE_T.search(piatto(coda))) for s in anas_strade(testa)}
        for testa, coda in pezzi:
            pp = piatto(coda)
            # «chiusura al traffico … interesserà i veicoli sopra 3,5 t» è un divieto di transito scritto in un altro modo (SS16 al km 307, 760/2026/AN)
            if "divieto di transito" not in pp and "chiusura al traffico" not in pp:
                # «apertura al traffico … tutti tranne i veicoli sopra 3,5 t»: un divieto scritto al contrario, ma sono vecchie (SS685 del 2019, SS51 di Longarone) e
                # nessuno le ha chiuse. Vanno guardate, non credute
                if "apertura al traffico" in pp and re.search(r"tranne[^.]*superiore a", pp): scarti.append(f"{o['NUMERO_ORDINANZA']}: da guardare, apertura con un'eccezione: {pp[-90:]}")
                continue
            # «divieto di transito, divieto di sorpasso» in un'ordinanza che spiega solo il sorpasso: chiudeva ai camion la SS685 (749/2026/AN)
            if "divieto di sorpasso" in pp and "divieto di sorpasso" in piatto(testa) and "transito" not in piatto(testa): scarti.append(f"{o['NUMERO_ORDINANZA']}: solo divieto di sorpasso"); continue
            chi = pp.partition("interessera")[2]
            # «tutti gli utenti tranne i veicoli sopra le 7,5 t» è una strada tenuta aperta ai soli camion, non un divieto per loro
            chi = re.sub(r"tranne tutti veicoli.*?superiore a [\d.,]+\s?(?:t|m)\b", " ", chi)
            limiti = []
            m = re.search(r"veicoli (?:aventi|(che trasportano merci) con|(adibiti al trasporto [a-z ]*merci)[a-z ]*con|a motore[a-z ]*) ?massa[a-z ]*superiore a\s*([\d.,]+)\s*t", chi)
            if m and "eccezionali" not in chi[max(0, m.start() - 60):m.end()]: limiti.append(("massa", {"t": numero(m[3]), "solo_camion": bool(m[1] or m[2])}))
            for q in ("altezza", "lunghezza", "larghezza"):
                m = re.search(q + r" superiore a\s*([\d.,]+)\s*m\b", chi)
                if m and numero(m[1]): limiti.append((q, {"m": numero(m[1])}))
            # le sole merci pericolose non sono tutti i camion (SS280 Lamezia-Catanzaro, 28/12/2026)
            if not limiti and re.search(MERCI_IT, re.sub(r"(?:che )?(?:trasport\w+ (?:di )?)?merci (?:pericolos|esplosiv|infiammabil)\w*", " ", chi)) and "superiore a" not in chi: limiti.append(("camion", {}))
            if not limiti:
                if re.search(r"massa|merci|superiore", chi): scarti.append(f"{o['NUMERO_ORDINANZA']}: {chi[:110]}")
                continue
            fine = re.search(r"fino al (\d\d)/(\d\d)/(\d{4})", coda); dal = re.search(r"a partire dal (\d\d)/(\d\d)/(\d{4})", coda)
            ore = re.search(r"fascia oraria dalle (\d\d:\d\d) alle (\d\d:\d\d)", coda)
            ecc = "destinazione" if re.search(r"(?:tranne|esclus|eccett|derog|ammess)[^.]{0,120}(?:resident|frontist|carico e scarico|destinat|diretti)", pp + piatto(testa)) else \
                  "autorizzati" if re.search(r"(?:tranne|eccett|esclus)[^.]{0,60}autorizzat", pp + piatto(testa)) else None
            if not ecc and re.search(r"(?:non riguarda|esclus|eccezione|eccett|tranne)[^.]{0,80}(?:carico e scarico|resident|frontist|destinat|dirett[ie] )", oggetto): ecc = "destinazione"
            tr = anas_strade(testa)
            if CORSIA_SOLA.search(piatto(testa)) and tr and all((x[:3], y[1].get("t")) in obbligo for x in tr for y in limiti):
                scarti.append(f"{o['NUMERO_ORDINANZA']}: solo sulla corsia di marcia, in mezzo si passa: {pp[-70:]}"); continue
            if not tr: scarti.append(f"{o['NUMERO_ORDINANZA']}: tratto non letto: {testa[:110]}")
            for (s, a, b, v, mete), (tipo, quanto) in ((x, y) for x in tr for y in limiti):
                misura = quanto.get("t") or quanto.get("m") or ""
                out.append(riga("anas", f"{o['NUMERO_ORDINANZA']} {s} {a:.3f}-{b:.3f} {tipo} {misura} {v}{' ' + ore[1] if ore else ''}", strada=s, km=[round(a, 3), round(b, 3)],
                                tipo=tipo, verso=v, mete=mete, eccetto=ecc, orari="-".join(ore.groups()) if ore else None, dal="-".join(reversed(dal.groups())) if dal else None,
                                fino="-".join(reversed(fine.groups())) if fine else None, testo=f"Ordinanza {o['NUMERO_ORDINANZA']}", **quanto))
    return list({x["id"]: x for x in out}.values()), scarti


def anas_ancore(leggi, strade):
    """Dove cadono i km delle statali: gli avvisi della mappa del traffico ANAS hanno strada, km d'inizio e coordinate."""
    d = json.loads(leggi("it-anas-avvisi.json", "https://www.stradeanas.it/it/anas_vai/getevents?single_data=EVENTI_ALL&par=x"))["eventi"]
    out = {(x["sigla_strada"].replace(" ", ""), round(float(x["dal_km"]) / 1000, 3), round(float(x["longitudine"]), 5), round(float(x["latitudine"]), 5))
           for x in d if x.get("latitudine") and x.get("dal_km") and re.sub(r"\W", "", x["sigla_strada"]).upper() in strade}
    if not out: raise Illeggibile("avvisi ANAS senza coordinate")
    return [{"strada": s, "km": k, "punto": [x, y]} for s, k, x, y in sorted(out)]


def bolzano(leggi):
    f = json.loads(leggi("it-bolzano.json", BOLZANO))["features"]
    if len(f) < 500: raise Illeggibile(f"Bolzano: solo {len(f)} righe")
    out, scarti = [], []
    for x in f:
        p = x["properties"]
        tipo = {"Limite di peso": "massa", "Limite di altezza": "altezza", "Limite di lunghezza": "lunghezza", "Limite di larghezza": "larghezza"}.get(p["TYPE_IT"])
        if not tipo: continue
        e, g = p["EXCEPTION_IT"] or "", x["geometry"]
        # «[5:00-20:00]» sotto «eccezione» non dice se il divieto vale in quelle ore o fuori: non si indovina
        if "[" in e: scarti.append(f"{p['TYPE_IT']} {p['VALUE']} {e} ord. {p['ORDINANCE']}"); continue
        out.append(riga("bolzano", str(p["ID"]), tipo=tipo, **{"t" if tipo == "massa" else "m": float(p["VALUE"])}, linee=[g["coordinates"]] if g["type"] == "LineString" else g["coordinates"],
                        verso=1 if p["ONEWAY"] else 0,
                        eccetto="destinazione" if "carico" in e else "autorizzati" if "autorizzati" in e else None, testo=f"Ord. {p['ORDINANCE']} {e}".strip()))
    return out, scarti


def pisa(leggi):
    z = zipfile.ZipFile(io.BytesIO(leggi("it-pisa.zip", PISA)))
    n = next((n for n in z.namelist() if n.endswith(".geojson")), None)
    if not n: raise Illeggibile("Pisa: manca il GeoJSON")
    out, scarti = [], []
    for x in json.loads(z.read(n))["features"]:
        p, g = x["properties"], x["geometry"]
        if not g or not p.get("limite"): scarti.append(str(p)[:120]); continue
        l = [g["coordinates"]] if g["type"] == "LineString" else g["coordinates"]
        out.append(riga("pisa", str(int(p["id"])), strada=p["strada"].replace("_", "").replace(" ", ""), t=float(p["limite"]), linee=[[geo.GAUSS_BOAGA_OVEST(c[0], c[1]) for c in q] for q in l],
                        eccetto="destinazione" if "destinazione" in piatto(p.get("deroghe")) else None, testo=f"Ord. {p['n ordinanz']}. {p.get('deroghe') or ''}".strip()))
    return out, scarti


def italia(leggi):
    esito = {}
    for n, f in (("anas", anas), ("bolzano", bolzano), ("pisa", pisa)):
        try: esito[n] = f(leggi)
        except (Illeggibile, ValueError, KeyError) as e: esito[n] = Illeggibile(str(e))
    return esito


import aperti
PAESI = {"romania": romania, "hungary": ungheria, "austria": austria, "italy": italia, **aperti.PAESI}


# ---------------------------------------------------------------- insieme

# quando si cambia apposta il modo di leggere una fonte e le righe calano molto, qui il numero sale: Norvegia, 28/12/2026, 2.412 cartelli → 880 senza i preavvisi
# e quelli già detti dall'ostacolo; la mappa era rimasta con i vecchi
REGOLE = {"no-cartelli": 2}
# scritte a mano qui dentro: se una riga manca l'abbiamo tolta noi, non è un elenco rotto
A_MANO = {"noti"}


def ha_luogo(r): return bool(r.get("linee") or r.get("punto") or r.get("strada") and r.get("km"))


def unisci(paese, nuovo, prima, ora):
    """Il file del Paese: per ogni fonte le righe nuove, o quelle di prima se non si è letta o se è troppo più corta."""
    out, note, vecchie = {"paese": paese, "fonti": {}, "divieti": []}, [], {}
    for r in (prima or {}).get("divieti", []): vecchie.setdefault(r["fonte"], []).append(r)
    for f in sorted(set(nuovo) | set(vecchie)):
        v, n = vecchie.get(f, []), nuovo.get(f)
        letto = ora; righe = scarti = None; prima_f = (prima or {}).get("fonti", {}).get(f) or {}; regole = REGOLE.get(f, 1)
        if isinstance(n, tuple):                          # un divieto senza luogo non si può mettere da nessuna parte
            n = [r for r in n[0] if ha_luogo(r)], n[1] + [f"senza luogo: {r['id']}" for r in n[0] if not ha_luogo(r)]
        if n is None or isinstance(n, Exception): note.append(f"AVVISO {f}: non letta ({n}), restano le {len(v)} righe di prima" + (f", lette il {prima['fonti'][f]['letto'][:10]}" if v and (prima.get("fonti", {}).get(f) or {}).get("letto") else ""))
        # troppo corta: elenco rotto, a meno che le regole siano cambiate e le righe, con le scartate, ci siano ancora
        elif v and f not in A_MANO and len(n[0]) < len(v) * MENO_DI and not (regole > prima_f.get("regole", 1) and n[0] and len(n[0]) + len(n[1]) >= len(v) * MENO_DI): note.append(f"AVVISO {f}: {len(n[0])} righe contro {len(v)} di prima, restano quelle di prima")
        else: righe, scarti = n
        if righe is None: righe, letto, scarti, regole = v, prima_f.get("letto"), [], prima_f.get("regole", 1)
        a, b = {r["id"] for r in v}, {r["id"] for r in righe}
        out["fonti"][f] = {"letto": letto, "righe": len(righe), "scartate": len(scarti), **({"regole": regole} if regole > 1 else {})}
        out["divieti"] += righe
        note.append(f"{f}: {len(righe)} divieti, {len(scarti)} righe non capite" + (f", {len(b - a)} nuovi, {len(a - b)} tolti" if v else ""))
        note += [f"  non capita: {s}" for s in scarti[:200]]
    return out, note


ARCHIVI = {"italy": ("anas", "it-anas.json")}


def con_archivio(paese, prima, oggi, cartella=os.path.dirname(os.path.abspath(__file__))):
    """ANAS non risponde ai server che costruiscono le mappe (28/12/2026): se la lettura non riesce vale l'elenco letto da un altro computer e
    tenuto qui con la sua data, a meno che quello di prima sia più recente. A pari data vince quello tenuto qui: è la stessa lettura, corretta dopo
    (la SS650 vietata «solo con la neve» restava chiusa perché il server teneva le righe vecchie). I divieti già scaduti restano fuori."""
    if paese not in ARCHIVI or not os.path.exists(os.path.join(cartella, ARCHIVI[paese][1])): return prima
    f, nome = ARCHIVI[paese]; a = json.load(open(os.path.join(cartella, nome), encoding="utf8")); p = {"fonti": {}, "divieti": [], "ancore": [], **(prima or {})}
    if (p["fonti"].get(f) or {}).get("righe") and p["fonti"][f]["letto"] > a["letto"]: return prima
    righe = [r for r in a["divieti"] if not r.get("fino") or r["fino"] >= oggi]
    return {**p, "fonti": {**p["fonti"], f: {"letto": a["letto"], "righe": len(righe), "scartate": 0}}, "divieti": [r for r in p["divieti"] if r["fonte"] != f] + righe,
            "ancore": a["ancore"] + p["ancore"]}


def archivia(paese, d, ora, cartella=os.path.dirname(os.path.abspath(__file__))):
    f, nome = ARCHIVI[paese]; righe = [r for r in d["divieti"] if r["fonte"] == f]
    if d["fonti"][f]["letto"] != ora or not righe or not d.get("ancore"): raise SystemExit(f"{f}: oggi non letta, {nome} resta com'è")
    r = lambda x: ",\n".join(json.dumps(y, ensure_ascii=False, separators=(",", ":")) for y in x)
    vie = {x["strada"].upper() for x in righe}
    with open(os.path.join(cartella, nome), "w", encoding="utf8") as o:
        o.write(f'{{"fonte":"ANAS S.p.A., ordinanze e avvisi di viabilità, www.stradeanas.it","letto":"{ora}","divieti":[\n{r(righe)}\n],"ancore":[\n{r(x for x in d["ancore"] if x["strada"].upper() in vie)}\n]}}\n')


def main():
    if sys.argv[1:] == ["--elenco"]: print("\n".join(PAESI)); return
    ap = argparse.ArgumentParser()
    ap.add_argument("paesi", nargs="+", choices=sorted(PAESI)); ap.add_argument("--fuori", required=True); ap.add_argument("--prima")
    ap.add_argument("--pagine"); ap.add_argument("--salva"); ap.add_argument("--archivia", action="store_true")
    a = ap.parse_args(); os.makedirs(a.fuori, exist_ok=True)
    leggi = Pagine(a.pagine, a.salva); ora = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    for p in a.paesi:
        vecchio = os.path.join(a.prima, f"divieti-{p}.json") if a.prima else ""
        prima = json.load(open(vecchio, encoding="utf8")) if os.path.exists(vecchio) else None
        if not a.archivia: prima = con_archivio(p, prima, ora[:10])
        try: nuovo = PAESI[p](leggi)
        except Illeggibile as e: nuovo = {f: e for f in ((prima or {}).get("fonti") or {p: 0})}
        d, note = unisci(p, nuovo, prima, ora)
        ancore = {"romania": lambda: romania_ancore(leggi), "italy": lambda: anas_ancore(leggi, {r["strada"].upper() for r in d["divieti"] if r["fonte"] == "anas"})}.get(p)
        if ancore:
            try: d["ancore"] = ancore()
            except (Illeggibile, StopIteration, ValueError, KeyError) as e: note.append(f"AVVISO ancore dei km non lette: {e}"); d["ancore"] = (prima or {}).get("ancore", [])
            # i punti di prima restano: un km non si sposta, e così col tempo se ne sanno di più
            if p == "italy": d["ancore"] = list({(x["strada"], x["km"]): x for x in (prima or {}).get("ancore", []) + d["ancore"]}.values())
        if p == "austria":
            zz = at_zone(); servono = {c for r in d["divieti"] for x in (r.get("zona") or {}).values() for c in x} - {zone.RESTO}
            # righe tenute da un giro prima, con un codice che zone.py non scrive più: per il motore è una zona sconosciuta, e la deroga non vale
            if manca := servono - set(zz["zone"]): note.append("AVVISO zone delle deroghe senza confini: " + ", ".join(sorted(manca)))
            if servono: d["zone"] = {"_fonti": zz["_fonti"], **{c: zz["zone"][c] for c in sorted(servono - manca)}}
        json.dump(d, open(os.path.join(a.fuori, f"divieti-{p}.json"), "w", encoding="utf8"), ensure_ascii=False, separators=(",", ":"))
        if a.archivia and p in ARCHIVI: archivia(p, d, ora)
        print(f"== {p}"); print("\n".join(note))


if __name__ == "__main__":
    main()
