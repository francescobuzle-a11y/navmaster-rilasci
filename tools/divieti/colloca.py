#!/usr/bin/env python3
"""Mette i divieti ufficiali (divieti-<paese>.json di raccogli.py) sulle strade di OpenStreetMap.

Entra l'estratto delle sole strade di grafo-nm.yml, esce lo stesso estratto con i
divieti scritti come etichette OSM, che il motore legge già. Le strade si dividono dove il divieto comincia e finisce;
i pezzi tengono il numero della strada intera, così i divieti di svolta restano validi. I dati di OSM non si allargano
mai: fra il limite della mappa e quello ufficiale vale il più basso.

Strada e km diventano un luogo così: le strade con quel numero, in fila, fanno da righello; lo tarano le pietre
chilometriche di OSM e quello che l'elenco dice col suo km: incroci, paesi, i due capi. Un punto che non torna con gli
altri si scarta. Una strada senza almeno due punti precisi, o che torna nei due versi, non si tara: i suoi divieti restano fuori, contati nel rapporto.

Uso: colloca.py strade.osm.pbf divieti-<paese>.json uscita.osm.pbf [--punti punti.osm.pbf] [--rapporto rapporto.tsv]
Serve pyosmium. I punti sono `n/highway=milestone n/place=city,town,village,hamlet,suburb` dell'estratto intero.
"""
import argparse, functools, heapq, json, math, operator, os, re, sys, unicodedata
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cartelli, geo, zone
from base import piatto

STRADE = {"motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "residential", "living_street", "road", "service"}
MINORI = {"service", "track", "living_street"}
LARGO_STESSA = 40.0     # l'altra carreggiata della stessa strada
LARGO_GEMELLA = 100.0   # i due sensi unici di una strada nei paesi, sulle due rive di un fiume (DN14 a Sibiu)
BUCO_M = 200                # metri senza deroga fra due pezzi che l'hanno: è la stessa strada con lo stesso cartello
CODA_M = 60                 # e in fondo, dove il divieto della mappa comincia un po' prima di quello ufficiale (53 m sulla L247 a Thumersbach)
SEGUE_M = 100               # metri lungo una strada senza numero che bastano per dire che il divieto è anche suo
PASSO_M = 300.0         # ogni quanto si guarda se l'altra carreggiata è già unita alla prima
GIRO_M = 3000.0         # più corto di così non è un andata e ritorno: le carreggiate si toccano lì vicino, o è un tornante
META_KM = 3.0           # fin dove si va avanti e indietro lungo la strada per capire da che parte sta un posto nominato dalla fonte
META_MAX_M = 80000.0
LARGO_SMENTITO = 12.0   # per togliere un limite: la mappa può essere ridisegnata di qualche metro, ma un tornante che torna indietro è più largo
LARGO_LINEA = 25.0      # la linea ufficiale e quella di OSM
LARGO_ANONIMA = 16.0    # lo stesso, se la fonte non dice che strada è: più in là è un'altra. In Francia le due mappe si scostano anche di 12-13 m (Pontoise, Beausoleil)
LARGO_OLANDA = 12.0     # l'Olanda disegna anche ciclabili e corsie dei bus: i loro limiti finivano sulla strada accanto (Jan Steenstraat 3,4 m, Evenaar ad Almere, 30/12/2026)
LARGO_NOME = 20.0       # l'altra carreggiata di una via che ha il nome e non il numero (Rue de Gaillardon a Melun)
BUCO_KM = 12.0          # una strada che perde il numero dentro una città
DURATA = 45             # giorni: quanto può restare in giro una mappa prima della prossima
PUNTO_M = 60.0          # più corto di così è un ponte, non un tratto


RADIALI = {"NI": "N1", "NII": "N2", "NIII": "N3", "NIV": "N4", "NV": "N5", "NVI": "N6"}      # le radiali spagnole: N-II e N-2 sono la stessa


def sigle(ref):
    return {sigla(r) for r in re.split(r"[;,]", ref or "") if r.strip()}


def parenti(s):
    """Le altre sigle con cui la mappa può chiamare la stessa strada: le statali italiane passate alle Regioni e tornate."""
    m = re.fullmatch(r"SS(\d+.*)", s)
    return ["SR" + m[1], "SP" + m[1]] if m else []


def sigla(s):
    s = re.sub(r"[\s\-./]", "", s or "").upper(); return RADIALI.get(s, s)


def senso_unico(tag, classe):
    """1 o -1 se la strada si percorre in un senso solo, 0 se in tutti e due; come il motore (WayDirections): un senso unico disegnato al contrario resta tale
    anche in rotatoria. «motor_vehicle:backward=no» è un senso unico scritto in un altro modo: una deroga di quel senso (`hgv:backward:conditional`) aprirebbe
    al camion il contromano. Un divieto del solo camion (`hgv:backward=no`) no: lì le auto ci passano, e la strada resta a due sensi."""
    o = next((tag[k] for k in ("oneway:motor_vehicle", "oneway:vehicle", "oneway") if k in tag), "")
    if o in ("-1", "reverse"): return -1
    if o in ("yes", "1", "true") or tag.get("junction") == "roundabout" or (classe == "motorway" or tag.get("junction") == "circular") and o != "no": return 1
    avanti, indietro = (f"hgv:{x}" not in tag and next((tag[f"{k}:{x}"] for k in ("motor_vehicle", "vehicle", "access") if f"{k}:{x}" in tag), None) == "no" for x in ("forward", "backward"))
    return indietro - avanti


class Via:
    __slots__ = ("id", "nodi", "punti", "tag", "sigle", "classe", "senso", "coperti", "zone", "tolti")

    def __init__(self, id, nodi, punti, tag):
        self.id, self.nodi, self.punti, self.tag = id, nodi, punti, tag
        self.sigle = sigle(tag.get("ref")) | sigle(tag.get("nat_ref")) | sigle(tag.get("old_ref") if "ref" not in tag else None)
        self.classe = tag["highway"].replace("_link", "")
        self.senso = senso_unico(tag, self.classe)
        self.coperti, self.zone, self.tolti = {}, {}, {}

    def qui(self, i):
        """Le etichette della mappa sul segmento i, senza quelle che un'ordinanza smentisce."""
        return {k: x for k, x in self.tag.items() if k not in self.tolti[i]} if i in self.tolti else self.tag


# ---------------------------------------------------------------- il righello di una strada

class Righello:
    """La strada come una linea sola, da un capo all'altro, e i km che le corrispondono. Una strada spezzata in tronconi
    lontani fra loro (una statale passata in parte alle Province) ha un righello per troncone: `altri`."""

    def __init__(self, vie, g=None, nodi=None):
        self.altri = []
        if g is None: self._unisci(vie); return
        self.nodi = nodi; self._asse(g)

    def _unisci(self, vie):
        self.nodi = {}; g = {}
        for v in vie:
            for (a, pa), (b, pb) in zip(zip(v.nodi, v.punti), zip(v.nodi[1:], v.punti[1:])):
                self.nodi[a], self.nodi[b] = pa, pb; d = geo.metri(pa, pb)
                g.setdefault(a, {})[b] = d; g.setdefault(b, {})[a] = d
        self._affianca(vie, g); self._salda(g); gruppi, visti = [], set()
        for n in g:
            if n in visti: continue
            pila, c = [n], {}; visti.add(n)
            while pila:
                x = pila.pop(); c[x] = g[x]
                for y in g[x]:
                    if y not in visti: visti.add(y); pila.append(y)
            gruppi.append((sum(sum(e.values()) for e in c.values()), len(gruppi), c))
        gruppi.sort(reverse=True); self._asse(gruppi[0][2])
        self.altri = [Righello(None, c, self.nodi) for l, _, c in gruppi[1:] if l > 1000]

    def _asse(self, g):
        a = self._lontano(g, next(iter(g)))[0]; b, da = self._lontano(g, a)
        self.asse = [b]
        while self.asse[-1] != a: self.asse.append(da[self.asse[-1]])
        self.punti = [self.nodi[n] for n in self.asse]; self.s = [0.0]
        for p, q in zip(self.punti, self.punti[1:]): self.s.append(self.s[-1] + geo.metri(p, q))
        self.lunga = self.s[-1]; self.posto = {n: s for n, s in zip(self.asse, self.s)}
        self.griglia = geo.Griglia(0.01)
        for i, (p, q) in enumerate(zip(self.punti, self.punti[1:])): self.griglia.metti(p, q, i)
        self.buoni = []; self.catena = []

    def _affianca(self, vie, g):
        """Le due carreggiate di una strada divisa, unite da un traversino ogni tanto. Senza, il righello può andare su una e tornare sull'altra: sulla A91
        misurava 27 km invece di 18, e il divieto cadeva 4 km più in là sulla carreggiata sbagliata (29/12/2026). Non serve dove dall'una si arriva
        all'altra in poco: lì sono già unite, o è un tornante."""
        acc = geo.Griglia(0.0015); uniche = [v for v in vie if v.senso and not v.tag["highway"].endswith("_link") and not v.tag.get("junction")]
        for v in uniche:
            for i in range(len(v.nodi) - 1): acc.metti(v.punti[i], v.punti[i + 1], (v, i))
        for v in uniche:
            fatti = PASSO_M
            for i in range(len(v.nodi) - 1):
                a, b = v.punti[i], v.punti[i + 1]; l = geo.metri(a, b); fatti += l
                if fatti < PASSO_M or not l: continue
                m = min(((d, u, k) for d, t, c, e, (u, k) in acc.vicini(a, LARGO_GEMELLA) if u is not v and angolo(a, b, c, e) * v.senso * u.senso < -.8), key=lambda x: x[0], default=None)
                if not m: continue
                fatti = 0.0; n, (_, u, k) = v.nodi[i], m; q = min((u.nodi[k], u.nodi[k + 1]), key=lambda x: geo.metri(a, self.nodi[x]))
                if q != n and not self._presto(g, n, q, GIRO_M): g[n][q] = g[q][n] = geo.metri(a, self.nodi[q])

    @staticmethod
    def _presto(g, da, a, entro):
        """Vero se da `da` si arriva ad `a` in meno di `entro` metri."""
        dist, h = {da: 0.0}, [(0.0, da)]
        while h:
            d, n = heapq.heappop(h)
            if n == a: return True
            if d > dist[n]: continue
            for m, l in g[n].items():
                if d + l < dist.get(m, entro): dist[m] = d + l; heapq.heappush(h, (d + l, m))
        return False

    def _salda(self, g):
        """Unisce i pezzi staccati (una strada che perde il numero in città) dai buchi più piccoli ai più larghi."""
        di, k = {}, 0
        for n in g:
            if n in di: continue
            pila = [n]; di[n] = k
            while pila:
                for y in g[pila.pop()]:
                    if y not in di: di[y] = k; pila.append(y)
            k += 1
        capo = list(range(k))
        def testa(x):
            while capo[x] != x: capo[x] = capo[capo[x]]; x = capo[x]
            return x
        per = {}
        for n, c in di.items(): per.setdefault(c, []).append(n)
        scelti = [n for c in per.values() for n in {*[x for x in c if len(g[x]) == 1][:40], *c[::max(1, len(c) // 60)]}]
        for raggio in (80, 400, 2000, 6000, BUCO_KM * 1000):
            if len({testa(c) for c in per}) == 1: break
            q = raggio / 111195 / max(.1, math.cos(math.radians(max(abs(p[1]) for p in self.nodi.values())))); celle = {}; vicini = []
            for n in scelti: celle.setdefault((int(self.nodi[n][0] // q), int(self.nodi[n][1] // q)), []).append(n)
            for (x, y), nn in celle.items():
                for i in (-1, 0, 1):
                    for j in (-1, 0, 1):
                        for b in celle.get((x + i, y + j), ()):
                            for a in nn:
                                if a < b and testa(di[a]) != testa(di[b]):
                                    d = geo.metri(self.nodi[a], self.nodi[b])
                                    if d <= raggio: vicini.append((d, a, b))
            for d, a, b in sorted(vicini):
                if testa(di[a]) != testa(di[b]): capo[testa(di[a])] = testa(di[b]); g[a][b] = g[b][a] = d * 1.05

    @staticmethod
    def _lontano(g, da):
        dist, padre, h, ultimo = {da: 0.0}, {}, [(0.0, da)], da
        while h:
            d, n = heapq.heappop(h)
            if d > dist[n]: continue
            ultimo = n
            for m, l in g[n].items():
                if d + l < dist.get(m, 1e18): dist[m] = d + l; padre[m] = n; heapq.heappush(h, (d + l, m))
        return ultimo, padre

    def dove(self, p, raggio):
        """La posizione sul righello del punto più vicino, in metri dall'inizio."""
        m = min(self.griglia.vicini(p, raggio), key=lambda x: x[0], default=None)
        return None if m is None else self.s[m[4]] + m[1] * (self.s[m[4] + 1] - self.s[m[4]])

    def tara(self, ancore):
        """Tiene la catena più pesante di punti (s, km, tolleranza, peso) che tornano fra loro. Serve che un verso dei km vinca
        chiaramente sull'altro, e che restino due punti precisi: False se no."""
        esiti = []
        for segno in (1, -1):
            a = sorted(set(ancore), key=lambda x: (x[0], segno * x[1])); n = [x[3] for x in a]; prima = [-1] * len(a)
            for i in range(len(a)):
                for j in range(max(0, i - 500), i):
                    ds, dk = a[i][0] - a[j][0], segno * (a[i][1] - a[j][1]) * 1000
                    if ds < 1 or dk <= 0 or n[j] + a[i][3] <= n[i]: continue
                    if abs(ds - dk) <= a[i][2] + a[j][2] + .025 * ds: n[i], prima[i] = n[j] + a[i][3], j
            c = []
            if n:
                i = max(range(len(a)), key=n.__getitem__)
                while i >= 0: c.append(a[i]); i = prima[i]
            esiti.append((sum(x[3] for x in c), c[::-1]))
        esiti.sort(key=lambda x: -x[0]); (p, c), (q, _) = esiti
        self.catena = c; fini = [x for x in c if x[2] <= 400]
        # due punti precisi, o uno solo con almeno tre paesi che tornano
        basta = len(fini) >= 2 and fini[-1][0] - fini[0][0] > 300 or len(fini) == 1 and len(c) >= 4
        self.buoni = [(x[0], x[1]) for x in fini] if basta and p >= 2 and p >= 1.25 * q else []; self.cresce = c[-1][1] > c[0][1] if len(c) > 1 else True
        return bool(self.buoni)

    def metro(self, km):
        """Dove cade un km: (s, distanza in metri dal punto noto più vicino)."""
        b = self.buoni; su = self.cresce
        c = b if su else b[::-1]
        fuori = min(abs(km - k) for _, k in c) * 1000
        if km <= c[0][1]: s = c[0][0] + (km - c[0][1]) * (1000 if su else -1000)
        elif km >= c[-1][1]: s = c[-1][0] + (km - c[-1][1]) * (1000 if su else -1000)
        else:
            i = next(i for i in range(len(c) - 1) if c[i][1] <= km <= c[i + 1][1]); (s0, k0), (s1, k1) = c[i], c[i + 1]
            s = s0 + (s1 - s0) * (km - k0) / (k1 - k0) if k1 > k0 else s0
        return s, fuori

    def km_di(self, s):
        """Il km che cade a s metri dall'inizio: il contrario di `metro`."""
        b, v = self.buoni, 1 if self.cresce else -1
        if s <= b[0][0]: return b[0][1] + v * (s - b[0][0]) / 1000
        if s >= b[-1][0]: return b[-1][1] + v * (s - b[-1][0]) / 1000
        i = next(i for i in range(len(b) - 1) if b[i][0] <= s <= b[i + 1][0]); (s0, k0), (s1, k1) = b[i], b[i + 1]
        return k0 + (k1 - k0) * (s - s0) / (s1 - s0)

    def taglia(self, a, b):
        a, b = max(0.0, min(a, b)), min(self.lunga, max(a, b))
        if b - a < 1: return []
        def punto(s):
            i = max(0, min(len(self.s) - 2, _cerca(self.s, s))); d = self.s[i + 1] - self.s[i]; f = (s - self.s[i]) / d if d else 0
            p, q = self.punti[i], self.punti[i + 1]; return p[0] + (q[0] - p[0]) * f, p[1] + (q[1] - p[1]) * f
        return [punto(a)] + [p for p, s in zip(self.punti, self.s) if a < s < b] + [punto(b)]


def _cerca(v, x):
    lo, hi = 0, len(v)
    while lo < hi:
        m = (lo + hi) // 2
        if v[m] <= x: lo = m + 1
        else: hi = m
    return lo - 1


def km_pietra(tag):
    m = re.fullmatch(r"\s*(?:km\s*)?(\d{1,4})(?:[.,+ ](\d{1,3}))?\s*(?:km)?\s*", (tag.get("distance") or tag.get("pk") or tag.get("railway:position") or "").lower())
    if not m: return None
    return int(m[1]) + (int(m[2].ljust(3, "0")) / 1000 if m[2] else 0)


# ---------------------------------------------------------------- dalla linea alle strade

def angolo(a, b, c, d):
    k = math.cos(math.radians(a[1]))
    u, v = ((b[0] - a[0]) * k, b[1] - a[1]), ((d[0] - c[0]) * k, d[1] - c[1])
    n = math.hypot(*u) * math.hypot(*v)
    return (u[0] * v[0] + u[1] * v[1]) / n if n else 0.0


def troppo(r, v, d):
    """Un limite che su quella strada non può stare, se la fonte non la chiama per numero: quasi sempre è della strada accanto o di quella sotto."""
    if v.classe == "motorway" and (d > 8 or r["tipo"] == "camion" or r["tipo"] == "massa" and r["t"] <= 12): return True
    return v.classe in ("motorway", "trunk", "primary", "secondary") and (r["tipo"] == "altezza" and r["m"] < 3 or r["tipo"] == "larghezza" and r["m"] < 2 or r["tipo"] == "massa" and r["t"] < 3 and d > 8)


class Rete:
    def __init__(self, vie):
        self.vie = vie; self.g = geo.Griglia(0.0015); self.ids = {v.id for v in vie}
        for v in vie:
            for i, (a, b) in enumerate(zip(v.punti, v.punti[1:])): self.g.metti(a, b, (v, i))

    def copri(self, r):
        """I tratti di strada sotto la linea del divieto: {via: {tratto: quota di linea nel verso della via}} e i metri della linea coperti."""
        strada = sigla(r.get("strada")); nomi = {strada, *parenti(strada)} - {""}; osm = r.get("osm") if r.get("osm") in self.ids else None; tutti, propri = {}, {}; tot = 0.0; duro = r["tipo"] in cartelli.DURI
        anonima = not osm and "km" not in r and "punto" not in r and not cartelli.NUMERO.fullmatch(strada)      # una linea che non dice di che strada è
        largo = LARGO_GEMELLA if r.get("_km") else LARGO_STESSA; via = " ".join((r.get("strada") or "").lower().split())
        nome = lambda v: bool(via) and via in (v.tag.get("name") or "").lower(); chi = lambda v: v.sigle | ({v.tag["name"]} if v.tag.get("name") else set())
        incerte, doppia = [], 0.0
        una = bool(osm) or str(r.get("fonte")).startswith("nl-") and r["fonte"] != "nl-verkeerstypen"
        vuoto = LARGO_OLANDA if str(r.get("fonte")).startswith("nl-") else LARGO_ANONIMA
        for linea in r["linee"]:
            for a, b in zip(linea, linea[1:]):
                l = geo.metri(a, b)
                if l < .5: continue
                # un divieto di un senso solo non ha la linea gemella a riempire i pezzi corti che fra un punto e l'altro si saltano (B1 a Eugendorf)
                n = max(1, round(l / (5 if r["verso"] else 20))); tot += l
                for k in range(n):
                    f = (k + .5) / n; p = (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f)
                    vicini, oltre, contro, giuste = [], [], [], []
                    for d, t, c, e, (v, i) in self.g.vicini(p, largo):
                        if v.classe not in STRADE: continue
                        co = angolo(a, b, c, e)
                        # un divieto di un senso solo non può stare su una carreggiata che va dall'altra parte: si guarda quella accanto (B50 a Hartberg)
                        if abs(co) < .8: continue
                        # una galleria o un'autostrada sotto la strada non è «la via accanto»: il divieto di sopra non è suo, e non lo manda via (A50 sotto Tolone)
                        accanto = v.classe != "motorway" and v.tag.get("tunnel") in (None, "no", "building_passage") and not troppo(r, v, d)
                        if r["verso"] and v.senso and co * r["verso"] * v.senso < 0:
                            if accanto and not cartelli.altra(r.get("minore"), strada, v, duro): contro.append((d, id(v), v, i, co))
                            continue
                        if accanto and d <= LARGO_LINEA: giuste.append((d, v))
                        stessa = bool(nomi & v.sigle) if not osm else v.id == osm
                        if not stessa and troppo(r, v, d): continue
                        # l'altezza di una galleria non è quella delle strade che le stanno sopra; quella di un sottopasso non è del ponte
                        if r.get("livello") == "galleria" and v.tag.get("tunnel") in (None, "no") and v.tag.get("covered") in (None, "no"): continue
                        if r.get("livello") == "sotto" and v.tag.get("bridge") not in (None, "no"): continue
                        # un cartello di una strada piccola non sborda su quella grande: Mosjøen, 3 m di E6 chiusi da un «3,9 m» all'uscita della rotonda
                        if duro and "punto" in r and not r.get("_verifica") and v.classe in cartelli.GRANDI: continue
                        # la fonte dice quale strada è: su un'altra col suo numero non va. Norvegia, 28/12/2026: i 12,4 m delle stradine accanto alla E6 e alla E39 le chiudevano ai bilici
                        if not stessa and cartelli.altra(r.get("minore"), strada, v, duro): continue
                        if v.senso and not v.tag.get("junction") and (stessa and d > LARGO_STESSA or not v.sigle and v.tag.get("name") and vuoto < d <= LARGO_NOME): oltre.append((False, d, d, v, i, co))
                        # il righello dei km segue una carreggiata sola: l'altra può essere più in là
                        if d > (LARGO_GEMELLA if stessa and v.senso and r["verso"] and r.get("_km") else LARGO_STESSA if stessa else vuoto if anonima and not nome(v) else LARGO_LINEA): continue
                        # la linea che corre proprio su una stradina è sua, non della via che le passa sopra (Muntmeesterhof ad Almere)
                        vicini.append((not stessa, d + (12 if v.classe in MINORI and d > 1.5 else 0) + (8 if v.tag["highway"].endswith("_link") else 0), d, v, i, co))
                    w = min(contro, key=lambda x: x[:2]) if contro else None
                    # BD TOPO dice il senso in cui la strada si percorre, non quello del divieto: se OSM la disegna al contrario, il divieto è comunque suo e vale nel
                    # senso in cui si va. Solo se accanto non c'è l'altra sua carreggiata (Avenue du Chalet e Rue Peiresc a Tolone, 30/12/2026)
                    if r.get("fonte") == "bdtopo" and w and w[0] <= 5 and not any(d <= w[0] or chi(v) & chi(w[2]) or not chi(v) and v.classe == w[2].classe for d, v in giuste):
                        vicini = [(True, w[0], w[0], w[2], w[3], -w[4])]
                    if not vicini: continue
                    m = min(vicini, key=lambda x: x[:3])
                    # la linea corre su una via che va dall'altra parte, e questa, più in là, ha un altro nome: è un'altra strada, libera. Se la differenza è poca
                    # decide il verso: può essere una strada divisa con due nomi (Avenue Magnan e Allées Courbet a Tolone)
                    if w and m[3] is not w[2] and m[0] and w[0] <= 1.5 and m[2] - w[0] > 4 and (io := chi(m[3])) and (lei := chi(w[2])) and not io & lei: continue
                    propri[id(m[3])] = propri.get(id(m[3]), 0.0) + l / n
                    buoni = [m]
                    # la stessa strada con le carreggiate divise: anche l'altra, se il divieto è dei due versi. Non se la fonte ha una riga per carreggiata e il verso non
                    # lo dice (i limiti olandesi: Vuurtorenstraat a Urk, 6 m su una sola; SEVAS, che nomina la via di OSM): l'altra ha il suo solo se la linea sta in mezzo
                    if m[3].senso and not r["verso"] and not r.get("solo_sotto"): buoni += [x for x in vicini + oltre if x[3] is not m[3] and x[3].senso and (x[3].sigle & m[3].sigle or not m[3].sigle and not x[3].sigle and m[3].tag.get("name") and x[3].tag.get("name") == m[3].tag["name"]) and x[3].classe == m[3].classe and x[5] * x[3].senso * m[5] * m[3].senso < 0]
                    if not m[3].senso: doppia += l / n
                    for x in buoni:
                        v, i, co = x[3:]
                        if una and x is not m and x[2] > 2 * m[2] + 2: incerte.append((v, i, co, l / n)); continue
                        z = tutti.setdefault(id(v), (v, {}))[1].setdefault(i, [0.0, 0.0]); z[0 if co > 0 else 1] += l / n
        # il resto dello stesso tratto olandese corre su una strada a due sensi: è uno solo per tutti e due, e dove OSM la divide vale di qua e di là (N705)
        if doppia > 20 and not osm:
            for v, i, co, m in incerte: tutti.setdefault(id(v), (v, {}))[1].setdefault(i, [0.0, 0.0])[0 if co > 0 else 1] += m
        if anonima:
            # la fonte non la chiama per numero: su una strada importante il limite resta solo se corre su quella, non se la tocca all'incrocio o le passa sotto
            # senza numero nemmeno in OSM la strada è quella col suo nome, e può essere una delle tante dell'elenco (i centri di Wels e Linz): basta che la linea
            # la segua per un po'. Contate via per via si perdevano tutti i 16 km della Felbertauernstraße (28/12/2026)
            per, presi = {}, sum(propri.values()); chi = lambda v: frozenset(v.sigle) or v.tag.get("name") or v.id
            for v, q in tutti.values(): per[chi(v)] = per.get(chi(v), 0) + sum(map(sum, q.values()))
            tutti = {k: (v, q) for k, (v, q) in tutti.items() if v.classe not in (*cartelli.GRANDI, "secondary") or per[chi(v)] >= .5 * presi or not duro and not v.sigle and per[chi(v)] >= SEGUE_M}
        out = []
        for v, q in tutti.values():
            for i, (av, ind) in sorted(q.items()):
                seg = geo.metri(v.punti[i], v.punti[i + 1])
                # un limite duro lungo 50 m non chiude un tratto di 400 m di una strada importante
                basta = seg * .5 if duro and anonima and v.classe in (*cartelli.GRANDI, "secondary") else min(seg * .5, 40, tot * .4)
                if av + ind < basta: continue
                out.append((v, i, 1 if av >= ind else -1))
                # la linea ci va e ci torna: i sensi sono due
                if r["verso"] and min(av, ind) >= basta: out.append((v, i, -1 if av >= ind else 1))
        # coperti sono solo i metri rimasti: una strada scartata qui sopra non è un divieto collocato
        return out, sum(m for k, m in propri.items() if k in tutti), tot


def altro_senso(cop, vie_strada):
    """Il divieto è dei due versi, ma nei paesi la strada si divide in due vie a senso unico lontane fra loro (DN14 a Sibiu: Malului a scendere, Cibinului a
    salire) e la linea dei km ne segue una. Da dove finisce ogni pezzo a senso unico si torna al suo inizio sulla stessa strada: quello è l'altro senso."""
    coperti = {(v.id, i) for v, i, _ in cop}; avanti, archi, dove = {}, {}, {n: p for v in vie_strada for n, p in zip(v.nodi, v.punti)}
    for v, i, _ in cop:
        if v.senso: a, b = (v.nodi[i], v.nodi[i + 1])[::v.senso]; avanti[a] = (b, geo.metri(v.punti[i], v.punti[i + 1]), v.classe)
    if not avanti: return []
    for v in vie_strada:
        for i in range(len(v.nodi) - 1):
            a, b = v.nodi[i], v.nodi[i + 1]; l = geo.metri(v.punti[i], v.punti[i + 1])
            if v.senso >= 0: archi.setdefault(a, []).append((b, l, v, i, 1))
            if v.senso <= 0: archi.setdefault(b, []).append((a, l, v, i, -1))
    out = []
    for inizio in set(avanti) - {b for b, *_ in avanti.values()}:
        n, lungo, classi, visti = inizio, 0.0, set(), set()
        while n in avanti and n not in visti: visti.add(n); n, l, c = avanti[n]; lungo += l; classi.add(c)
        if lungo < 50: continue
        costo, da, coda = {n: 0.0}, {}, [(0.0, n)]                      # il ritorno più corto sulla stessa strada
        while coda:
            d, x = heapq.heappop(coda)
            if x == inizio: break
            if d > costo[x]: continue
            for y, l, v, i, s in archi.get(x, ()):
                if d + l < costo.get(y, 1.5 * lungo + 300): costo[y] = d + l; da[y] = (x, v, i, s); heapq.heappush(coda, (d + l, y))
        x, giro = inizio, []
        while x in da and x != n: x, v, i, s = da[x]; giro.append((v, i, s))
        if not giro or x != n: continue
        # il divieto comincia o finisce a metà del senso unico: il ritorno passerebbe anche dal pezzo libero, oltre i due capi
        p, q = dove[inizio], dove[n]; k = math.cos(math.radians(p[1])); ux, uy = (q[0] - p[0]) * k, q[1] - p[1]; u = math.hypot(ux, uy)
        oltre = [((z[0] - p[0]) * k * ux + (z[1] - p[1]) * uy) / u * 111195 for v, i, _ in giro for z in v.punti[i:i + 2]] if u else [-1e9]
        if min(oltre) < -60 or max(oltre) > u * 111195 + 60: continue
        for v, i, s in giro:
            if v.senso and v.classe in classi and not v.tag.get("junction") and (v.id, i) not in coperti: coperti.add((v.id, i)); out.append((v, i, s))
    return out


def dogane(pbf):
    """I punti dove una strada importante finisce nel vuoto: il confine del Paese, perché la mappa è di un Paese solo."""
    import osmium
    capi = {}
    for o in osmium.FileProcessor(pbf).with_locations().with_filter(osmium.filter.TagFilter(*(("highway", h) for h in cartelli.GRANDI))):
        if o.is_way():
            nn = [n for n in o.nodes if n.location.valid()]
            for n in (nn[0], nn[-1]) if len(nn) > 1 else (): capi[n.ref] = (n.lon, n.lat)
    usi = dict.fromkeys(capi, 0)
    for o in osmium.FileProcessor(pbf, osmium.osm.WAY).with_filter(osmium.filter.KeyFilter("highway")):
        for n in o.nodes:
            if n.ref in usi: usi[n.ref] += 1
    return [capi[n] for n, k in usi.items() if k == 1]


DOGANA_M = 5000      # la mappa di un Paese sborda di tre o quattro chilometri oltre il confine


def corsie(r, v, i, confini):
    """Ungheria: il registro mette sul km della strada anche i cartelli di una corsia sola. Sull'autostrada un divieto ai camion senza deroga è quello
    delle corsie per le auto al valico o di un'area di sosta: «via», non si scrive. Vicino al confine, sulle altre strade grandi, non si sa: «forse»,
    si passa se non c'è di meglio. Il 28/12/2026 chiudeva ai camion Hegyeshalom (M1), Csanádpalota (M43) e Tornyosnémeti (M30)."""
    if r.get("fonte") != "kozut" or r["eccetto"] or not (r["tipo"] == "camion" or r.get("solo_camion")) or v.classe not in cartelli.GRANDI: return None
    if v.classe == "motorway": return "via"
    return "forse" if any(geo.metri(v.punti[i], c) < DOGANA_M for c in confini) else None


PESANTI = ("maxweightrating:hgv", "maxweight:hgv")
SALVO = "none @ destination"


def salvo_consegne(tag, chiave):
    """Vero se il limite di peso `chiave` non vale per chi va a consegnare lì."""
    return bool(re.match(r"none\s*@\s*\(?\s*(destination|delivery)", tag.get(chiave + ":conditional") or ""))


def limiti_duri(tag, chiavi, lati):
    """I limiti di peso che la strada ha già e che valgono anche per chi consegna: {(chiave, lato): tonnellate}."""
    return {(k, l): t for k in chiavi for l in lati if (t := tonnellate(tag.get(k + l))) and not salvo_consegne(tag, k + l) and not (l and salvo_consegne(tag, k) and tonnellate(tag.get(k)) in (None, t))}


GIORNI = ("Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"); SEMPRE = (1 << 7 * 1440) - 1


@functools.lru_cache(None)
def settimana(orari):
    """I minuti della settimana in cui vale («Mo-Fr 07:00-19:00; Sa 08:00-12:00»), un bit l'uno; None se non sono soltanto giorni e ore."""
    out, g = 0, "(?:%s)" % "|".join(GIORNI)
    for p in orari.split(";"):
        m = re.fullmatch(rf"\s*({g}(?:\s*[-,]\s*{g})*)?\s*(\d\d?:\d\d\s*-\s*\d\d?:\d\d(?:\s*,\s*\d\d?:\d\d\s*-\s*\d\d?:\d\d)*)?\s*", p)
        if not m or not (m[1] or m[2]): return None
        giorni = set() if m[1] else set(range(7))
        for x in (m[1] or "").replace(" ", "").split(",") if m[1] else ():
            a, b = GIORNI.index(x[:2]), GIORNI.index(x[-2:]); giorni |= {(a + n) % 7 for n in range((b - a) % 7 + 1)}
        for a, b, c, d in re.findall(r"(\d+):(\d+)\s*-\s*(\d+):(\d+)", m[2] or "0:00-24:00"):
            da, al = int(a) * 60 + int(b), int(c) * 60 + int(d) + (int(d) == 59)      # «00:00-23:59» è tutto il giorno
            if al <= da: al += 1440                                                  # dopo mezzanotte; «00:00-00:00» è tutto il giorno
            for n in giorni: x = ((1 << al - da) - 1) << n * 1440 + da; out |= (x | x >> 7 * 1440) & SEMPRE
    return out


def salvo(r):
    """Il divieto lascia passare chi va a consegnare lì, o la fonte non dice niente."""
    return r["eccetto"] in ("destinazione", "non detto")


def insieme(ore):
    """I divieti a orario caduti sullo stesso pezzo di strada, [(riga, verso)]: se fanno tutta la settimana il transito è vietato sempre, e il motore quelli a
    orario non li chiude, li dice soltanto. Melun ferma la notte tutti e il giorno chi non consegna (30/12/2026). Rende [(riga fissa, verso)] e gli orari che
    restano da dire a parte. Il peso del fisso è il più basso fermato a tutte le ore; se bastano le righe senza deroga, la deroga non c'è."""
    per, restano = {}, list(ore)
    peso = lambda r: r.get("t") or 3.5
    def soglia(g):
        for t in sorted({peso(r) for r in g}):
            if functools.reduce(operator.or_, (settimana(r["orari"]) for r in g if peso(r) <= t)) == SEMPRE: return t
    for s in (1, -1):
        g = [r for r, v in ore if v in (0, s) and settimana(r["orari"]) is not None]
        a, b = soglia([r for r in g if not salvo(r)]), soglia(g)
        for t in {a, b} - {None}:
            q = [r for r in g if peso(r) <= t and (t != a or not salvo(r))]
            r = next((r for r in q if r["eccetto"] == "destinazione"), None) or next((r for r in q if salvo(r)), q[0])
            per.setdefault(s, []).append({**r, "orari": "", "t": t, "tipo": "massa" if any(x["tipo"] == "massa" for x in q) else r["tipo"], "solo_camion": all(x.get("solo_camion") or x["tipo"] == "camion" for x in q)})
        dice = lambda x: settimana(x["orari"]) is not None and any(f["t"] <= peso(x) and (not salvo(f) or salvo(x)) for f in per.get(s, ()))
        restano = [y for x, v in restano for y in ([(x, v)] if v == -s or not dice(x) else [(x, -s)] if not v else [])]
    due = [f for f in per.get(1, ()) if f in per.get(-1, ())]
    return [(f, 0) for f in due] + [(f, s) for s in per for f in per[s] if f not in due], restano


def abbassa(tag, e):
    """Un limite nuovo per i due sensi vale anche dove la mappa ne ha uno di un senso solo, che per il motore viene prima: 5 t sotto un `maxweight:forward=26`.
    Se quello del senso è più basso ma con la deroga, passa sulla chiave dei soli camion: valgono tutti e due."""
    for k, x in list(e.items()):
        n = (metri_di if k in {y[0] for y in MISURE.values()} else tonnellate) if k in {y[0] for y in MISURE.values()} | {"maxweight", "maxaxleload", *PESANTI} else None
        if not n or not x or e.get(k + ":conditional"): continue
        for l in (":forward", ":backward"):
            y = n(tag.get(k + l))
            if not y or k + l in e: continue
            sotto = k == "maxweight" and y < n(x) - .01 and salvo_consegne(tag, k + l)
            if not sotto and y <= n(x) + .01: continue
            e[k + l] = x
            if k + l + ":conditional" in tag: e[k + l + ":conditional"] = None
            if sotto and not any(h + z in tag for h in PESANTI for z in ("", l)): e |= {PESANTI[0] + l: f"{y:g}", PESANTI[0] + l + ":conditional": SALVO}
    return e


def decidi(tag, righe, vecchio=False):
    """Le etichette da aggiungere a un pezzo di strada per tutti i divieti che ci cadono, [(riga, verso)], quali righe hanno aggiunto qualcosa, e i divieti fissi
    che escono dagli orari. Prima si mettevano nell'ordine dell'elenco, e la stessa via cambiava da un pezzo all'altro (Halifaxstraße, 30/12/2026): ora prima
    quelli senza deroga, dal più basso, poi gli altri. A parità di peso fra due righe ufficiali resta la deroga, nei sensi in cui c'è."""
    a_ore = lambda r: bool(r.get("orari")) and r["tipo"] in ("massa", "camion") and not r.get("_verifica")
    fissi, ore = insieme([x for x in righe if a_ore(x[0])]); altre = [x for x in righe if not a_ore(x[0])] + fissi
    chi = lambda r: (r.get("t"), r["tipo"] == "camion" and (r.get("t") or 0) <= 3.5); conta = lambda r: r["tipo"] in ("massa", "camion") and not r.get("_verifica") and not r.get("solo_zona")
    sensi = lambda v: (v,) if v else (1, -1); liberi = {(chi(r), s) for r, v in altre if conta(r) and salvo(r) for s in sensi(v)}; fila = []
    # la deroga che la mappa ha letto sul cartello vale come quella di una riga ufficiale, nei suoi sensi
    liberi |= {((tonnellate(tag[k + l]), False), s) for k in ("maxweight", *PESANTI) for l, s in ((":forward", 1), (":backward", -1)) if k + l in tag and salvo_consegne(tag, k + l)}
    for r, v in altre:
        if conta(r) and not salvo(r):
            s = [x for x in sensi(v) if (chi(r), x) not in liberi]
            if not s: continue
            if len(s) == 1: v = s[0]
        fila.append((r, v))
    fila.sort(key=lambda x: (salvo(x[0]), x[0].get("t") or x[0].get("m") or 0)); c, nuove = {}, set()
    for r, v in fila + ore:
        ora = {k: x for k, x in {**tag, **c}.items() if x is not None}; e = abbassa(ora, etichette(ora, r, v))
        if vecchio and v: e = di_prima(e)
        if e: c.update(e); nuove.add(r.get("_n"))
    return c, nuove, fissi


def etichette(tag, r, verso):
    """Le etichette OSM del divieto da aggiungere; {} se la mappa ha già altrettanto o di più. verso: 0, 1, -1 nella via."""
    t, dest = r.get("t"), r["eccetto"] in ("destinazione", "non detto")
    # solo_zona: vieta soltanto chi parte e arriva fuori dalla zona. Con un'etichetta comune il motore farebbe girare largo anche tutti gli altri: resta `nm:zone`
    if r.get("_verifica") or r.get("solo_zona"): return {}
    lato = LATO[verso]; gia = lambda *k: [tag.get(x + l) for x in k for l in {"", lato}]      # quello che la mappa dice già, per tutti e per questo senso
    if r["tipo"] in MISURE:
        # il motore non conosce le deroghe sulle misure, né gli orari: chi ne ha resta fuori, invece di chiudere a tutti
        if r["eccetto"] or r.get("orari"): return {}
        k = MISURE[r["tipo"]]; v = [x for x in map(metri_di, gia(*k)) if x]
        return {} if v and min(v) <= r["m"] + .01 else {k[0] + lato: f"{r['m']:g}"}
    if r.get("orari"):
        # più divieti a orario sulla stessa strada si sommano: di quello di giorno e di quello di notte di Melun restava solo il primo (30/12/2026)
        k = f"hgv{lato}:conditional"; ci = [m and m[1] for x in {"hgv:conditional", k} if x in tag for m in [re.fullmatch(r"no @ \(([^()]*)\)", tag[x])]]
        if not ci: return {k: f"no @ ({r['orari']})"}
        if None in ci or None in (s := [settimana(x) for x in (r["orari"], *ci)]): return {}
        if not s[0] & ~functools.reduce(operator.or_, s[1:]): return {}
        return {k: f"no @ ({tag[k][6:-1]}; {r['orari']})" if k in tag else f"no @ ({r['orari']})"}
    if r["tipo"] == "asse":
        if r["eccetto"]: return {}                                  # come per le misure: nel motore il peso per asse non ha deroghe
        v = [x for x in map(tonnellate, gia("maxaxleload")) if x]; return {} if v and min(v) <= t else {"maxaxleload" + lato: f"{t:g}"}
    if t is None or r["tipo"] == "camion" and t <= 3.5:            # «vietato ai camion sopra 25 t» è un limite di peso dei soli camion
        if any(x in ("no", "destination", "delivery", "private") for x in gia("hgv")): return {}
        # con «hgv» la destinazione varrebbe nei due sensi per i motori di prima: per un senso solo si usa il limite di classe, che leggono anche loro
        if not verso: return {"hgv": "destination" if dest else "no"}
        t = 3.5
    if "no" in gia("hgv") and not any(x + ":conditional" in tag for x in ("hgv", "hgv" + lato)): return {}
    # il limite dei soli camion senza deroga nel motore ferma ogni camion, anche il 7 t sotto un «32 t» (ponte di Kjøkøysund, 28/12/2026): dai 7,5 t in su,
    # dove auto e camper non arrivano, si scrive come limite di peso di tutti e conta il peso vero
    pesato = not dest and t >= 7.5
    # un limite più basso basta, ma uno con la deroga non copre questo se vale anche per chi consegna: 13 t sotto un «2,5 t salvo destinazione» ad Auriol spariva,
    # e il bilico ci passava (way 196519140, 30/12/2026). A parità di peso resta la deroga che la mappa ha letto sul cartello
    basso = lambda *k: any(v and (v <= t + .01 if dest or not salvo_consegne(tag, x + l) else abs(v - t) < .01) for x in k for l in {"", lato} for v in [tonnellate(tag.get(x + l))])
    if dest:
        # un limite di classe senza deroga ferma già ogni camion: scriverci sopra la deroga lo aprirebbe
        chiusi = {s for s in (1, -1) if any(v < 40 for v in limiti_duri(tag, PESANTI, ("", LATO[s])).values())}
        if verso in chiusi or len(chiusi) == 2: return {}
        if chiusi and not verso: return etichette(tag, r, -chiusi.pop())
    if pesato and basso(*PESANTI, "maxweightrating"): return {}
    if not pesato and (r.get("solo_camion") or r["tipo"] == "camion" or verso and dest or dest and limiti_duri(tag, ("maxweight",), LATO.values())):
        base = "maxweightrating:hgv" + lato
        if basso(*PESANTI, "maxweightrating", "maxweight"): return {}
        return {base: f"{t:g}", **({base + ":conditional": SALVO} if dest else {base + ":conditional": None} if salvo_consegne(tag, base) else {})}
    if basso("maxweight"): return {}
    base = "maxweight" + lato; out = {base: f"{t:g}", **({base + ":conditional": SALVO} if dest else {})}
    for l in {"", lato} if not dest else ():
        # il limite più basso con la deroga, che la mappa ha già, passa sulla chiave dei soli camion: valgono tutti e due
        if salvo_consegne(tag, "maxweight" + l):
            if l == lato: out[base + ":conditional"] = None
            if (s := tonnellate(tag.get("maxweight" + l))) and s < t and not any(k + lato in tag for k in PESANTI): h = "maxweightrating:hgv" + lato; out |= {h: f"{s:g}", h + ":conditional": SALVO}
    return out


LATO = {0: "", 1: ":forward", -1: ":backward"}
# dove grafo-nm.yml mette il motore che farà la mappa
MOTORE = os.path.join(os.path.dirname(os.path.abspath(__file__)), *[".."] * 3, "engine", "engine-core", "src", "main", "kotlin", "it", "navmaster", "engine", "profile")


def di_prima(e):
    """Le etichette di un senso solo per un motore che non legge ancora i limiti senso per senso (prima di WayDirections.kt). Di una massa senza deroga
    chiuderebbe i due sensi, o nessuno: diventa «solo destinazione» in quel senso. Le misure le ignora: restano, non fanno danno."""
    for k in list(e):
        s = k.rsplit(":", 1)[-1]
        if s in ("forward", "backward") and k.startswith(("maxweight:", "maxweightrating:hgv:")):
            b = f"maxweightrating:hgv:{s}"; v = e.pop(k); e = {**e, b: v, b + ":conditional": "none @ destination"}
    return e


MISURE = {"altezza": ("maxheight", "maxheight:physical"), "lunghezza": ("maxlength",), "larghezza": ("maxwidth", "maxwidth:physical")}
# le misure del camion più grande che l'app conosce: un limite più alto non lo riguarda
CAMION_M = {"altezza": 4.2, "lunghezza": 18.8, "larghezza": 2.6}


def sciolto(tag, r, verso=0):
    """La deroga da aggiungere quando la mappa ha già lo stesso divieto senza quella che la fonte ufficiale scrive: chi va a consegnare lì non arriverebbe
    più. Sul limite di peso (B320 in Austria) non sui ponti, dove può essere di portata; su `hgv=no` anche lì, perché la portata ha un'etichetta sua
    (B159 nel centro di Bischofshofen, 28/12/2026: «ausgenommen Ziel- und Quellverkehr»), ma non se la fonte parla solo di camion più pesanti."""
    if r["tipo"] not in ("massa", "camion") or r["eccetto"] != "destinazione" or r.get("orari") or r.get("_verifica"): return {}
    e, t, h = {}, r.get("t") or 0, f"hgv{LATO[verso]}:conditional"             # un divieto di un senso solo scioglie solo quel senso
    for b in ("maxweight", *PESANTI):                                           # l'Austria scrive quasi sempre `maxweightrating:hgv` (L1265 a Schörfling, 30/12/2026)
        v, k = tonnellate(tag.get(b)), f"{b}{LATO[verso]}:conditional"
        if v and abs(v - t) < .01 and b + ":conditional" not in tag and k not in tag and tag.get("bridge") in (None, "no"): e[k] = "none @ destination"
    if tag.get("hgv") == "no" and "hgv:conditional" not in tag and h not in tag and t <= 7.5: e[h] = "yes @ destination"
    return e


def sensi(v, verso=0):
    """I sensi della linea in cui vale una riga con quel verso: di una strada a senso unico, solo il suo."""
    return (v.senso,) if v.senso else (verso,) if verso else (1, -1)


def rammenda(vie, sciolti, duri):
    """`cuci` finché resta qualcosa: ai pezzetti di un incrocio la deroga arriva da quelli appena ricuciti (Bahnhofgasse e Molkereistraße a Bischofshofen).
    Dopo la prima volta solo i buchi corti, e niente code, che si allungherebbero a ogni giro."""
    out = cuci(vie, sciolti, duri)
    while nuovi := out and cuci(vie, sciolti + out, duri, CODA_M, 0): out += nuovi
    return out


def cuci(vie, sciolti, duri, buco=BUCO_M, fondo=CODA_M):
    """I pezzetti della stessa strada, col divieto della mappa, rimasti senza deroga fra quelli che l'hanno avuta: OSM la spezza in segmenti anche di 2 m, e
    la linea ufficiale non cade su tutti. Per un divieto non conta, ma una deroga con un buco non fa passare nessuno (B159 a Bischofshofen, 28/12/2026).
    Si chiudono i buchi fino a `buco` metri fra due pezzi con la deroga, e gli avanzi fino a `fondo` in fondo. Un senso alla volta: Salisburgo scrive ogni senso in
    una riga sua, e le due non cadono sugli stessi segmenti (B159 e L241, 30/12/2026). Entrano (via, segmento, riga, verso), escono (via, segmento, riga, senso)."""
    chi = lambda v: v.sigle | ({v.tag["name"]} if v.tag.get("name") else set())
    fatti, tocca = {(v.id, i, s) for v, i, r, verso in sciolti for s in sensi(v, verso)}, {}
    for v, i, r, verso in sciolti:
        for s in sensi(v, verso):
            if (v.id, i, s) in duri: continue
            a, b = (i, i + 1) if s == 1 else (i + 1, i)           # si entra nel pezzo da a e se ne esce da b
            for k in ((v.nodi[b], 1), (v.nodi[a], -1)): tocca.setdefault(k, []).append((v, i, r))
    if not tocca: return []
    nodi = {}
    for v in vie:
        if v.tag.get("hgv") != "no" and not any(b in v.tag for b in ("maxweight", *PESANTI)): continue
        for i in range(len(v.nodi) - 1):
            if any((v.id, i, s) not in fatti for s in sensi(v)):
                for n in (v.nodi[i], v.nodi[i + 1]): nodi.setdefault(n, []).append((v, i))
    out, visti = [], set()
    altro = lambda k, v, i: any(x is not v or j != i for x, j, _ in tocca.get(k, ()))         # un pezzo con la deroga che non sia questo: non si torna indietro
    for (inizio, via), da in tocca.items():                       # via 1: da qui si va avanti; -1: a questo nodo si arriva
        v0, _, r = da[0]
        pezzo, capi, coda = {}, {inizio}, [inizio]
        # il senso in cui si va nei pezzi già presi, a ogni nodo: dove le carreggiate si uniscono non si torna indietro sull'altra (B16 a Klingenbach)
        rotta = lambda v, i, s: (v.punti[i], v.punti[i + 1])[::s]; arriva = {inizio: [rotta(v, i, 1 if (v.nodi[i + 1] == inizio) == (via == 1) else -1) for v, i, _ in da]}
        inverte = lambda n, v, i, s: all(angolo(*q, *rotta(v, i, s)) < -.8 for q in arriva[n])
        while coda and sum(x[3] for x in pezzo.values()) <= buco:
            n = coda.pop()
            for v, i in nodi.get(n, ()):
                s = via if v.nodi[i] == n else -via; k = (v.id, i, s)
                if k in pezzo or (v.id, i, -s) in pezzo or k in visti or k in fatti or n == inizio and not altro((n, via), v, i) or s not in sensi(v) or not chi(v) & chi(v0) or not sciolto(v.qui(i), r, s) or inverte(n, v, i, s): continue
                pezzo[k] = (v, i, s, geo.metri(v.punti[i], v.punti[i + 1])); m = v.nodi[i + 1] if v.nodi[i] == n else v.nodi[i]
                if altro((m, -via), v, i): capi.add(m)
                elif m not in coda: coda.append(m)
                arriva.setdefault(m, []).append(rotta(v, i, s))
        lungo = sum(x[3] for x in pezzo.values())
        if not pezzo or any(k in duri for k in pezzo) or lungo > (buco if len(capi) > 1 else fondo): continue
        visti |= set(pezzo)
        for v, i, s, _ in pezzo.values(): out.append((v, i, r, s)); scrivi_eccezioni(v.coperti.setdefault(i, {}), r, 0 if v.senso else s)
    return out


def deroghe(vie, sciolti, duri):
    """Le deroghe da aggiungere ai limiti che la mappa ha già, ricucite: (via, segmento, etichette). Un altro divieto ufficiale senza deroga sullo stesso
    pezzo, in quel senso, vince. Quella che vale nei due sensi si scrive senza senso."""
    per = {}
    for v, i, r, s in [(v, i, r, s) for v, i, r, verso in sciolti for s in sensi(v, verso)] + rammenda(vie, sciolti, duri):
        if (v.id, i, s) not in duri: per.setdefault((v.id, i), (v, {}))[1].update(sciolto(v.qui(i), r, s))
    for (_, i), (v, d) in per.items():
        for b in ("maxweight", *PESANTI, "hgv"):
            f, g = (d.get(b + LATO[s] + ":conditional") for s in (1, -1))
            if (f or g) if v.senso else f and f == g:
                for s in (1, -1): d.pop(b + LATO[s] + ":conditional", None)
                d[b + ":conditional"] = f or g
        if d: yield v, i, d


def adesso(v, i):
    """Le etichette del segmento i con i divieti messi finora; None vuol dire tolta."""
    return {k: x for k, x in {**v.qui(i), **v.coperti.get(i, {})}.items() if x is not None}


def smentisci(vie, righe):
    """Un limite che la mappa porta oltre il tratto dell'ordinanza si toglie da lì, ma solo se c'è ancora proprio quello: OpenStreetMap di solito ha ragione, e
    ogni riga qui è stata letta a mano (L237 a Glanegg: 7,5 t su 6 km invece di 3,2, 30/12/2026). Escono le righe con i metri tolti.
    Per aprire serve il numero della strada, non basta la linea accanto, e il pezzo deve starci tutto: né un tornante che torna indietro né un segmento che
    esce dal capo. E non si usa `copri`, che salta i pezzi corti: 1 m col vecchio limite chiude tutto."""
    out = []
    for r in righe:
        m = 0.0; g = geo.Griglia(); capi = set()
        for n, l in enumerate(r["linee"]):
            l = [p for p, q in zip(l, [None, *l]) if p != q]; capi |= {(n, 0, 0.0), (n, len(l) - 2, 1.0)}      # un punto finale doppio nasconderebbe il capo
            for j, (a, b) in enumerate(zip(l, l[1:])): g.metti(a, b, (n, j))
        for v, i in ((v, i) for v in vie if sigla(r["strada"]) in v.sigle for i in range(len(v.punti) - 1)):
            a, b = v.punti[i], v.punti[i + 1]; qui = [min(g.vicini(p, LARGO_SMENTITO), key=lambda x: x[0], default=None) for p in (a, ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), b)]
            if None in qui or qui[1][0] > .5 and (*qui[1][4], qui[1][1]) in capi: continue      # il mezzo sta oltre il capo della linea
            # la deroga per chi consegna se ne va col suo limite; un divieto a ore è un'altra cosa, e resta
            k = {k for k, t in r["togli"].items() if v.tag.get(k) == t}; k |= {x + ":conditional" for x in k if salvo_consegne(v.tag, x)}
            if k: v.tolti.setdefault(i, set()).update(k); m += geo.metri(a, b)
        out.append((r, m))
    return out


def ripiega_limiti(tag, c):
    """I limiti nuovi uguali nei due sensi si scrivono senza senso: è lo stesso, e un motore di prima legge anche la deroga."""
    for k in [k for k in c if k.endswith(":forward")]:
        b = k[:-8]; g = b + ":backward"
        if b in tag and k + ":conditional" in c: continue                       # il limite della mappa senza deroga sparirebbe sotto questa
        if b.startswith("nm:") or c.get(g) != c[k] or b in c or any(x in tag for x in (k, g, b + ":conditional", k + ":conditional", g + ":conditional")): continue
        if c.get(k + ":conditional") != c.get(g + ":conditional"): continue
        c[b] = c.pop(k); del c[g]
        if (x := c.pop(k + ":conditional", None)) is not None: c[b + ":conditional"] = x; del c[g + ":conditional"]


# chi passa lo stesso, nelle lingue delle fonti: le parole che stanno sotto il cartello
ECCEZIONI = {
    "carico": r"carico|scarico|laden|lossen|entlad|belad|ladetatig|incarc|descarc|rakod|charge?ment|desserte|\bcarga|descarga|lasting|iskrov",
    "consegne": r"consegn|livr|liefer|zustell|lever(?:en|ing)|a?ru\w*szall|szallitas|aprovizion|aptarna|apkalpo|piegad|varetransport|varelever|teeninda|citylogistics|reparto",
    "locale": r"destinazion|\borigine|\bziel|\bquell|c[eé]?lforg|cimzett|traffico locale|plaatselijk|bestemm|doorgaand|gjennomkj|kohalik|sihtkoh|\blocal",
    "residenti": r"resident|frontist|anrain|anlieg|riverain|bewoner|aanwonend|aangeland|lakos|rezident|riziden|gyvento|elanik|iedzivot",
    "autorizzati": r"autorizza|autoriza|engedel|ontheffing|vergunning|\bluba|\bloal|loata|kooskolast|genehmig|dispens"}
# queste si credono solo dopo una parola che vuol dire «eccetto»: da sole potrebbero essere i mezzi vietati
ALTRI = {"autobus": r"autobus|\bbuss?\b|mezzi pubblici", "agricoli": r"agricol|mezogazd|\bmg\.|erdogazd|landwirt|landbouw|forst"}
TRANNE = r"kiveve|eccetto|tranne|esclus|ausgenommen|unntatt|unntak|valja arvatud|uitgezonderd|\bsauf\b|\bcu exceptia|iznemot|isskyrus"


def eccezioni(r):
    """Chi passa lo stesso secondo la fonte, per il conducente: i nomi che l'app sa dire (BanExceptions.kt). «nd» = la fonte non dà eccezioni e non dice
    che non ce ne sono. Il motore non le guarda: per il percorso conta `eccetto`."""
    n, e = piatto(r.get("testo")), r["eccetto"]
    if r.get("chi"): return r["chi"]                                # la fonte le ha già in caselle (SEVAS)
    if e == "non detto" or r.get("_verifica"): return ["nd"]
    out = [k for k, x in ECCEZIONI.items() if re.search(x, n)] if e == "destinazione" else ["autorizzati"] if e == "autorizzati" else []
    if e == "destinazione" and not set(out) - {"autorizzati"}: out.insert(0, "locale")
    if m := re.search(TRANNE, n): out += [k for k, x in ALTRI.items() if re.search(x, n[m.end():])]
    return out


def scrivi_eccezioni(c, r, verso=0):
    """In `nm:except` del pezzo c: una voce per limite («7.5 carico,residenti|0 nd»; 0 = divieto senza peso), la prima fonte vince. Di un divieto di un senso
    solo la voce sta in `nm:except:forward` o `:backward`: nell'altro senso la scheda non deve dirla. L'app guarda prima il suo senso, poi quella dei due."""
    e = eccezioni(r)
    if not e or r["tipo"] not in ("massa", "camion"): return
    t = f"{r.get('t') or 0:g}" if r["tipo"] == "massa" or (r.get("t") or 0) > 3.5 else "0"
    ha = lambda k: [x for x in c.get(k, "").split("|") if x]; k = "nm:except" + LATO[verso]
    if t not in (x.split()[0] for y in {k, "nm:except"} for x in ha(y)): c[k] = "|".join(ha(k) + [f"{t} {','.join(e)}"])


def ripiega_eccezioni(c):
    """Le voci uguali nei due sensi tornano in `nm:except`: Salisburgo scrive ogni senso in una riga sua, e le app di prima leggono solo quella chiave."""
    voci = {k: [x for x in c.get("nm:except" + s, "").split("|") if x] for k, s in LATO.items()}
    ha = {x.split()[0] for x in voci[0]}
    for x in [x for x in voci[1] if x in voci[-1]]:
        voci[1].remove(x); voci[-1].remove(x)
        if x.split()[0] not in ha: voci[0].append(x)
    for k, s in LATO.items():
        if voci[k]: c["nm:except" + s] = "|".join(voci[k])
        else: c.pop("nm:except" + s, None)


def segna_zona(v, i, r, verso):
    """Il divieto r sul pezzo i, con la zona della sua deroga se il testo la dice."""
    if r["tipo"] not in ("massa", "camion") or r.get("orari") or r.get("_verifica"): return
    t = r.get("t") or 0; t = t if r["tipo"] == "massa" or t > 3.5 else 0; z = r.get("zona") if r["eccetto"] == "destinazione" else None
    v.zone.setdefault(i, []).append((verso, t, r["gruppo"] if z else "", z))


def altri_pesi(tag):
    """I limiti di peso che la mappa ha già: (verso, tonnellate)."""
    for k in ("maxweight", "maxweightrating", "maxweightrating:hgv", "maxweight:hgv"):
        for s, verso in (("", 0), (":forward", 1), (":backward", -1)):
            if t := tonnellate(tag.get(k + s)): yield verso, t


def etichetta_zone(tag, voci):
    """`nm:zone`: una voce per divieto, «<verso> <t> <deroghe>», separate da «|», e per passare devono andare bene tutte quelle che toccano il camion.
    Deroghe: «Z:AT-506» chi arriva nella zona, «Q:…» chi ne parte, «ZQ:…» tutti e due, «/» = una o l'altra, «-» = nessuna zona certa. «?» fra le zone: il
    testo ne esenta altre che non sappiamo (zone.RESTO). Esempio: «1 7.5 ZQ:AT-506,DE-09172|0 3.5 -». None se nessun divieto ha una zona: il pezzo resta com'è."""
    if not any(z for *_, z in voci): return None
    out = {}
    for verso, t, g, z in voci:                      # lo stesso divieto scritto due volte, per chi arriva e per chi parte: una voce sola, senso per senso
        for d in (verso,) if verso else (1, -1):     # (B171 a Wörgl: chi parte in una riga da due sensi, chi arriva in due righe da uno)
            x = out.setdefault((d, t, g), {})
            for k, c in (z or {}).items(): x.setdefault(k, set()).update(c)
    for t, g in {k[1:] for k in out}:
        if out.get((1, t, g)) == out.get((-1, t, g)): out[0, t, g] = out.pop((1, t, g)); del out[-1, t, g]
    # un limite della mappa che non è uno di questi divieti è un altro divieto, e di deroghe non ne sappiamo; lo stesso nel verso che l'elenco non dice
    noti = [(a, b) for a, b, _ in out]; altri = list(altri_pesi(tag)); chiusa = tag.get("hgv") in ("no", "destination", "delivery")
    for verso, t in altri:
        m = [d for d in ((1, -1) if not verso else (verso,)) if not any(abs(t - b) < .3 and a in (0, d) for a, b in noti)]
        for d in [0] if len(m) == 2 else m: out[d, t, ""] = {}
    for d in (1, -1) if chiusa else ():
        if not any(a in (0, d) for a, _ in noti): out[d, 0, ""] = {}
    def deroghe(x):
        if x.get("Z") and x.get("Z") == x.get("Q"): x = {"ZQ": x["Z"]}
        return "/".join(f"{k}:{','.join(sorted(c))}" for k, c in sorted(x.items(), reverse=True)) or "-"
    return "|".join(sorted({f"{verso} {t:g} {deroghe(x)}" for (verso, t, _), x in out.items()}))


def codici_zone(e):
    """I codici delle zone in un `nm:zone`: anche «AT», l'Austria intera, che non ha numero (28/12/2026: il suo confine restava fuori dal file)."""
    return set(re.findall(r"(?<=[:,])[^,/|\s]+", e)) - {zone.RESTO}


def tonnellate(s):
    m = re.fullmatch(r"\s*(\d+(?:[.,]\d+)?)\s*t?\s*", s or ""); return float(m[1].replace(",", ".")) if m else None


def metri_di(s):
    m = re.fullmatch(r"\s*(\d+(?:[.,]\d+)?)\s*m?\s*", s or ""); return float(m[1].replace(",", ".")) if m else None


def quale(tag, r):
    """Che cosa dice già la mappa su quel pezzo: «niente», «uguale», «più basso», «più alto», «altro»."""
    c = [tonnellate(tag.get(k)) for k in ("maxweight", "maxweightrating", "maxweightrating:hgv", "maxweight:hgv")]
    c = [x for x in c if x]
    if r["tipo"] in MISURE: c = [x for x in (metri_di(tag.get(k)) for k in MISURE[r["tipo"]]) if x]
    if r["tipo"] == "asse": c = [x for x in [tonnellate(tag.get("maxaxleload"))] if x]
    if not c: return "altro" if tag.get("hgv") in ("no", "destination", "delivery") or "hgv:conditional" in tag or "maxweight:conditional" in tag else "niente"
    t = r.get("t") or r.get("m") or 0; v = min(c)
    return "uguale" if abs(v - t) < .3 else "più basso" if v < t else "più alto"


# ---------------------------------------------------------------- tutto insieme

def a_km(r): return "linee" not in r and "punto" not in r


def leggi(pbf, punti, divieti, ancore):
    """Le vie che servono: quelle con una sigla cercata, e quelle vicine a una linea ufficiale; e le pietre."""
    import osmium
    con_km = {sigla(r["strada"]) for r in divieti if a_km(r)}
    cerca = con_km | {p for s in con_km for p in parenti(s)} | {sigla(a["incrocio"]) for a in ancore if "incrocio" in a and sigla(a["strada"]) in con_km}
    celle = set(); q = 0.002
    for r in divieti:
        if "punto" in r:                                                        # la strada del cartello, fin dove può essere l'altro
            x, y = math.floor(r["punto"][0] / q), math.floor(r["punto"][1] / q); g = math.ceil(r.get("cerca", cartelli.CERCA_M) / 222); h = math.ceil(g / math.cos(math.radians(r["punto"][1])))
            celle.update((x + i, y + j) for i in range(-h, h + 1) for j in range(-g, g + 1))
        for l in r.get("linee", ()):
            for a, b in zip(l, l[1:]):
                n = max(1, int(geo.metri(a, b) / 100))
                for k in range(n + 1):
                    x, y = math.floor((a[0] + (b[0] - a[0]) * k / n) / q), math.floor((a[1] + (b[1] - a[1]) * k / n) / q)
                    celle.update((x + i, y + j) for i in (-1, 0, 1) for j in (-1, 0, 1))
    vie, pietre, luoghi = [], [], {}
    for o in osmium.FileProcessor(punti, osmium.osm.NODE) if punti and con_km else ():
        p = (o.location.lon, o.location.lat)
        if o.tags.get("highway") == "milestone":
            k = km_pietra(o.tags)
            if k is not None: pietre.append((p, k, sigle(o.tags.get("ref")) | sigle(o.tags.get("road"))))
        for n in {o.tags.get("name"), o.tags.get("name:it"), o.tags.get("old_name")} - {None} if "place" in o.tags else ():
            for k in (posto(n), "~" + senza_di(posto(n))): luoghi.setdefault(k, []).append(p)
    for o in osmium.FileProcessor(pbf).with_locations().with_filter(osmium.filter.KeyFilter("highway")):
        if o.is_way():
            h = o.tags["highway"]
            if h.replace("_link", "") not in STRADE: continue
            mia = sigle(o.tags.get("ref")) & cerca
            if not mia:
                if not celle: continue
                if not any((math.floor(n.lon / q), math.floor(n.lat / q)) in celle for n in o.nodes if n.location.valid()): continue
            nn = [n for n in o.nodes if n.location.valid()]
            if len(nn) > 1: vie.append(Via(o.id, [n.ref for n in nn], [(n.lon, n.lat) for n in nn], {t.k: t.v for t in o.tags}))
    return vie, pietre, luoghi


def posto(s):
    s = re.sub(r"\(.*?\)|\bP\.?\s?T\.?\s?F\.?", " ", unicodedata.normalize("NFD", s.upper().replace("Î", "I").replace("Â", "A")))
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9]+", " ", re.sub(r"\b(LIM|MUN|IES|INTR|CENTRU|ORAS|MUNICIPIUL)\b\.?", " ", s))).strip()


def senza_di(p):
    """Il nome senza «di», «del»: la chiave con «~» davanti, che solo `verso_le_mete` guarda."""
    return " ".join(x for x in p.split() if x not in {"DI", "D", "DEL", "DELLA", "DELL", "DEI", "DEGLI", "DELLE", "DE"})


def capi(kk, g, mie, per, luoghi, segna):
    """I due capi della strada intera, se è lunga quanto dice l'elenco: quale è il km più basso lo dicono i nomi dei posti."""
    lontani = []
    for k in kk:
        d = [1e9, 1e9]
        for x in mie:
            if x.get("km") != k: continue
            for i, c in enumerate((g.punti[0], g.punti[-1])):
                for p in luoghi.get(posto(x["posto"]), ()) if "posto" in x else (p for v in per.get(sigla(x.get("incrocio")), ()) for p in v.punti): d[i] = min(d[i], geo.metri(c, p))
        lontani.append(d)
    (a0, a1), (b0, b1) = lontani; dritto, rovescio = min(a0, 5e4) + min(b1, 5e4), min(a1, 5e4) + min(b0, 5e4)
    for d, k, bene in ((0.0, kk[0], dritto < .7 * rovescio), (g.lunga, kk[1], dritto < .7 * rovescio), (0.0, kk[1], rovescio < .7 * dritto), (g.lunga, kk[0], rovescio < .7 * dritto)):
        segna(d, k, 400, 1.2 if bene else .8)


def righelli(vie, pietre, luoghi, divieti, ancore):
    """Un righello tarato per ogni strada con divieti dati a km."""
    per, mie = {}, {}
    for v in vie:
        if v.tag["highway"].endswith("_link"): continue
        for s in v.sigle: per.setdefault(s, []).append(v)
    for a in ancore: mie.setdefault(sigla(a["strada"]), []).append(a)
    out, note = {}, {}
    for s in sorted({sigla(r["strada"]) for r in divieti if a_km(r)}):
        if not any(x in per for x in [s, *parenti(s)]): note[s] = "strada non trovata in OSM"; continue
        # la stessa strada con un'altra sigla conta solo dove i punti noti ci cadono sopra: `tara` scarta le omonime lontane
        tutto = Righello(per[s]) if s in per else None; bene = []; punti = 0
        zie = [g for x in parenti(s) if x in per for r in [Righello(per[x])] for g in [r, *r.altri]]
        if tutto is None: tutto = zie[0]
        tutto.altri += [g for g in zie if g is not tutto]
        for g in [tutto, *tutto.altri]:
            # su una omonima (la SP45 del Lazio non è la SS45) non valgono le pietre senza sigla, che dicono i km di quella
            g.noti = noti(g, s, [x for x in pietre if s in x[2]] if g in zie else pietre, mie.get(s, ()), per, luoghi, not tutto.altri); punti += len(g.noti)
            if g.tara(g.noti): bene.append(g)
        note[s] = f"{sum(g.lunga for g in [tutto, *tutto.altri]) / 1000:.1f} km" + (f" in {1 + len(tutto.altri)} tronconi" if tutto.altri else "") + f", {punti} punti noti"
        if bene: out[s] = bene; note[s] += f", {sum(len(g.buoni) for g in bene)} buoni" + (f" su {len(bene)} tronconi" if tutto.altri else "")
        else:
            note[s] += ", NON TARATA"
            # un divieto lungo quanto la strada intera non ha bisogno di sapere da che parte si conta
            if not tutto.altri and any(copre_tutta(r, tutto) for r in divieti if "km" in r and sigla(r.get("strada")) == s): out[s] = [tutto]; tutto.intera = True; note[s] += ", divieto su tutta"
    return out, note


def copre_tutta(r, g): return r["km"][0] < .1 and abs(r["km"][1] - r["km"][0] - g.lunga / 1000) < .15 * g.lunga / 1000


def noti(g, s, pietre, mie, per, luoghi, intera):
    """I punti di km noti che cadono sul righello: (posizione, km, tolleranza in metri, peso)."""
    a = []
    def segna(d, km, toll, peso):
        if not any(abs(d - x[0]) < 150 and x[1] == km and x[2] <= toll for x in a): a.append((round(d, 1), km, toll, peso))
    for p, km, ss in pietre:
        if ss and s not in ss and any(re.search(r"[A-Z]", x) for x in ss): continue
        d = g.dove(p, 40)
        if d is not None: segna(d, km, 80, 1.0)
    for x in mie:
        if "punto" in x:
            d = g.dove(x["punto"], 150)
            if d is not None: segna(d, x["km"], 100, 1.0)
        elif "incrocio" in x:
            for v in per.get(sigla(x["incrocio"]), ()):
                for n in v.nodi:
                    if n in g.posto: segna(g.posto[n], x["km"], 200, 1.0); break
        elif "posto" in x:
            for p in luoghi.get(posto(x["posto"]), ()):
                d = g.dove(p, 3000)
                if d is not None: segna(d, x["km"], 2500, .4)
        elif "capi" in x and intera: capi(x["capi"], g, mie, per, luoghi, segna)
    return a


def verso_le_mete(r, g, luoghi):
    """Il senso di un tratto di cui la fonte dice solo dove va («SS361 … direzione Macerata»): 1 se i posti nominati stanno dalla parte dei km che crescono, -1
    dall'altra, 0 se non si capisce o i posti stanno uno di qua e uno di là. Si guarda se il posto è più vicino a chi prosegue o a chi torna indietro."""
    if g.lunga < 10: return 0
    a, b = r["km"]; versi = set(); punto = lambda km: g.taglia(*(lambda s: (s, s + 2))(min(max(g.metro(km)[0], 0), g.lunga - 5)))[0]
    su, giu, qui = punto(b + META_KM), punto(a - META_KM), punto((a + b) / 2)
    for m in r.get("mete", ()):
        # di un nome vale il posto più vicino: di Macerata ce n'è una, di San Giovanni cento. «Colle Val d'Elsa» è Colle di Val d'Elsa
        p = min(luoghi.get(posto(m)) or luoghi.get("~" + senza_di(posto(m)), ()), key=lambda p: geo.metri(p, qui), default=None)
        if not p or geo.metri(p, qui) > META_MAX_M: return 0
        d = geo.metri(p, giu) - geo.metri(p, su); versi.add(1 if d > META_KM * 500 else -1 if d < -META_KM * 500 else 0)
    return versi.pop() if len(versi) == 1 else 0


def linee_dai_km(r, righelli, vie_strada):
    """Le linee di un divieto dato a km, cominciando dal troncone che ha un punto noto più vicino."""
    # tutta la strada, senza sapere da che parte crescono i km: un divieto di un senso solo non si può mettere
    if getattr(righelli[0], "intera", False): return [righelli[0].punti] if copre_tutta(r, righelli[0]) and not r["verso"] else []
    a, b = r["km"]; manca, out = [(a, b)], []
    for g in sorted(righelli, key=lambda g: max(g.metro(a)[1], g.metro(b)[1])):
        k0, k1 = sorted((g.km_di(0), g.km_di(g.lunga))); resto = []
        for x, y in manca:
            u, v = max(x, k0 - .1), min(y, k1 + .1)
            if v < u or v - u < .02 < y - x: resto.append((x, y)); continue
            l = linea_dai_km(r, g, vie_strada, max(u, x), min(v, y))
            if not l: resto.append((x, y)); continue
            out += l; resto += [z for z in ((x, u), (v, y)) if z[1] - z[0] > .1]
        manca = resto
        if not manca: break
    return out


def linea_dai_km(r, g, vie_strada, ka, kb):
    """La linea fra due km dello stesso troncone; un punto solo si allarga al ponte più vicino, se c'è."""
    (a, fa), (b, fb) = g.metro(ka), g.metro(kb); r["_lontano"] = round(max(fa, fb, r.get("_lontano", 0)))
    if min(a, b) > g.lunga + 500 or max(a, b) < -500: return []
    if abs(a - b) < PUNTO_M:
        c = (a + b) / 2; m = None
        for v in vie_strada:
            if v.tag.get("bridge") in (None, "no"): continue
            s = [g.dove(p, 30) for p in (v.punti[0], v.punti[-1])]
            if None in s: continue
            d = 0 if min(s) <= c <= max(s) else min(abs(c - x) for x in s)
            if d < 200 and (m is None or d < m[0]): m = (d, min(s), max(s))
        a, b = (m[1], m[2]) if m else (c - 15, c + 15)
        r["_ponte"] = bool(m)
    l = g.taglia(a, b)
    if not g.cresce: l = l[::-1]                       # sempre nel verso dei km che crescono
    return [l] if l else []


def principale(pbf, punti, file, fuori, rapporto=None):
    dati = json.load(open(file, encoding="utf8")); oggi = date.today(); divieti, presto = [], 0
    for r in dati["divieti"]:
        if r["tipo"] == "massa" and r["t"] >= 40 or r["tipo"] == "asse" and r["t"] >= 11.5 or r["tipo"] in MISURE and r["m"] >= CAMION_M[r["tipo"]]: continue
        # la mappa dura settimane: un divieto che finisce prima, o non è ancora cominciato, non ci entra
        if r.get("fino", "9") < (oggi + timedelta(days=DURATA)).isoformat() or r.get("dal", "0") > oggi.isoformat(): presto += 1; continue
        divieti.append(r)
    # «00:00-23:59» non è un orario: è un divieto fisso (Dortmund, 204 righe: la B1 restava aperta, 30/12/2026)
    for r in divieti:
        if r.get("orari") and settimana(r["orari"]) == SEMPRE: r["orari"] = ""
    ancore = dati.get("ancore", [])
    vie, pietre, luoghi = leggi(pbf, punti, divieti, ancore)
    print(f"{len(divieti)} divieti che toccano il camion, {presto} lasciati fuori perché finiscono presto o devono cominciare, {len(vie)} strade lette, {len(pietre)} pietre")
    rig, note = righelli(vie, pietre, luoghi, divieti, ancore)
    for s, n in note.items(): print(f"  {s}: {n}")
    per = {}
    for v in vie:
        for s in v.sigle: per.setdefault(s, []).append(v)
    for r in divieti:
        if a_km(r):
            g = rig.get(sigla(r["strada"]))
            if g and r.get("mete") and not getattr(g[0], "intera", False): r["verso"] = verso_le_mete(r, min(g, key=lambda x: max(x.metro(k)[1] for k in r["km"])), luoghi)
            r["linee"] = linee_dai_km(r, g, [v for x in (sigla(r["strada"]), *parenti(sigla(r["strada"]))) for v in per.get(x, ())]) if g else []; r["_km"] = True
    smentiti = [r for r in divieti if r["tipo"] == "smentito"]; divieti = [r for r in divieti if r["tipo"] != "smentito"]
    rete = Rete(vie); righe = []; duri, sciolti = set(), []; cartelli.stende(divieti, rete, sigla); via = smentisci(vie, smentiti)
    vecchio = os.path.isdir(MOTORE) and not os.path.exists(os.path.join(MOTORE, "WayDirections.kt"))
    if vecchio: print("AVVISO il motore di questa mappa non legge i limiti senso per senso: i divieti senza deroga di un senso solo diventano «solo destinazione»")
    confini = dogane(pbf) if any(r.get("fonte") == "kozut" for r in divieti) else []
    posti, pezzi = [], {}
    for n, r in enumerate(divieti):
        r["_n"] = n
        if not r["linee"]: posti.append((r, 0, 0, 0.0, {}, [])); continue
        cop, presi, tot = rete.copri(r)
        if r.get("_km") and not r["verso"]: cop += altro_senso(cop, [v for x in (sigla(r["strada"]), *parenti(sigla(r["strada"]))) for v in per.get(x, ())])
        if r["tipo"] == "massa" and r["eccetto"] == "non detto" and not r["verso"] and "km" not in r:
            m = [(geo.metri(v.punti[i], v.punti[i + 1]), v.tag.get("bridge") not in (None, "no")) for v, i, _ in cop]
            if m and sum(a for a, b in m if b) > .5 * sum(a for a, b in m): r["eccetto"] = None; r["_ponte"] = True
        det, nomi, m_tot, suoi = {}, {}, 0.0, []
        for v, i, senso in cop:
            verso = 0 if r["verso"] == 0 or v.senso else senso * r["verso"]
            if r["verso"] and v.senso and senso * r["verso"] != v.senso: continue
            l = geo.metri(v.punti[i], v.punti[i + 1]); m_tot += l
            n = v.tag.get("ref") or v.tag.get("name") or v.classe; nomi[n] = nomi.get(n, 0) + l
            k = quale(v.qui(i), r); det[k] = det.get(k, 0) + l
            c = corsie(r, v, i, confini); q = {**r, "_verifica": True} if c == "via" else {**r, "eccetto": "non detto"} if c else r
            if c: r["_corsie"] = c
            pezzi.setdefault((v.id, i), (v, []))[1].append((q, verso)); suoi.append((v, i, verso, l, not r.get("_verifica") and k in ("uguale", "altro") and not c))
            if r["tipo"] in ("massa", "camion") and r["eccetto"] not in ("destinazione", "non detto") and not q.get("_verifica") and not r.get("orari"): duri |= {(v.id, i, s) for s in sensi(v, verso)}
            if sciolto(v.qui(i), q, verso): sciolti.append((v, i, q, verso))
            segna_zona(v, i, q, verso)
        r["_vie"] = ", ".join(f"{n} {x:.0f}" for n, x in sorted(nomi.items(), key=lambda x: -x[1])[:3])
        posti.append((r, presi, tot, m_tot, det, suoi))
    # tutti i divieti di un pezzo insieme, non uno alla volta: il risultato non dipende dall'ordine dell'elenco
    m, nuove = 0.0, {}
    for (w, i), (v, qui) in pezzi.items():
        c, nuove[w, i], fissi = decidi(v.qui(i), qui, vecchio)
        if c: v.coperti.setdefault(i, {}).update(c)
        for r, verso in fissi: scrivi_eccezioni(v.coperti.setdefault(i, {}), r, 0 if vecchio else verso)
        if fissi: m += geo.metri(v.punti[i], v.punti[i + 1])
    if m: print(f"più orari che insieme fanno un divieto fisso: {m / 1000:.0f} km")
    for r, presi, tot, m_tot, det, suoi in posti:
        if not r["linee"]: righe.append((r, "non collocato", 0, 0, "", "")); continue
        nuovo = 0.0
        for v, i, verso, l, detto in suoi:
            e = r["_n"] in nuove[v.id, i]
            if e: nuovo += l
            # anche dove il divieto c'era già: la mappa di solito non dice chi passa lo stesso
            if e or detto or r.get("solo_zona"): scrivi_eccezioni(v.coperti.setdefault(i, {}), r, 0 if vecchio else verso)
        esito = "collocato" if presi > .7 * tot else "in parte" if presi > .2 * tot else "non collocato"
        if esito != "non collocato" and not nuovo and det and max(det, key=det.get) in ("niente", "più alto") and (r.get("_verifica") or r.get("_corsie") == "via" or r["tipo"] in cartelli.DURI and r["eccetto"]): esito = "da verificare"
        righe.append((r, esito, m_tot, nuovo, max(det, key=det.get) if det else "", (r["linee"][0][0], r["linee"][-1][-1])))
    m = 0.0
    for v, i, d in deroghe(vie, sciolti, duri):
        c = v.coperti.setdefault(i, {})
        d = {k: x for k, x in d.items() if k not in c and re.sub(r"(:forward|:backward)?:conditional$", "", k) not in c}
        if d: c.update(d); m += geo.metri(v.punti[i], v.punti[i + 1])
    if m: print(f"deroga per chi consegna aggiunta a limiti che la mappa aveva già: {m / 1000:.0f} km")
    m = 0.0; usate = set()
    for v in vie:
        for i, c in v.coperti.items(): ripiega_eccezioni(c); ripiega_limiti(v.qui(i), c)
        for i, voci in v.zone.items():
            if e := etichetta_zone(adesso(v, i) if "hgv" in v.coperti.get(i, {}) else v.qui(i), voci): v.coperti.setdefault(i, {})["nm:zone"] = e; usate |= codici_zone(e); m += geo.metri(v.punti[i], v.punti[i + 1])
    if usate: print(f"deroga che vale solo per una zona: {m / 1000:.0f} km, {len(usate)} zone")
    # non ci si ferma: grafo-nm.yml farebbe la mappa senza nessun divieto ufficiale. Una zona senza confine per il motore non vale, cioè la strada resta chiusa
    if senza := usate - set(dati.get("zone") or {}): print("AVVISO zone delle deroghe senza confini, non valgono: " + ", ".join(sorted(senza)))
    if usate and fuori:
        with open(os.path.join(os.path.dirname(fuori), "zone-camion.json"), "w", encoding="utf8") as f:
            json.dump({k: z for k, z in dati["zone"].items() if k in usate or k.startswith("_")}, f, ensure_ascii=False, separators=(",", ":"))
    for v in vie:
        for i, kk in v.tolti.items():
            for k in kk: v.coperti.setdefault(i, {}).setdefault(k, None)
    for r, m in via:
        print(f"limite della mappa smentito dall'ordinanza, {r['id']}: tolto da {m:.0f} m")
        # la mappa è cambiata: corretta, o il limite è scritto in un altro modo e la strada è ancora chiusa. Lo deve guardare una persona
        if abs(m - r["attesi"]) > 20: print(f"AVVISO {r['id']}: tolti {m:.0f} m su {r['attesi']}, la mappa è cambiata e la riga va riletta")
        righe.append((r, "tolto" if m else "niente da togliere", m, 0, "", (r["linee"][0][0], r["linee"][-1][-1]) if r["linee"] else ""))
    if fuori: scrivi(pbf, fuori, {v.id: v for v in vie if v.coperti})
    if rapporto:
        with open(rapporto, "w", encoding="utf8") as f:
            f.write("esito\tid\tstrada\tda\ta\tt\ttipo\teccetto\torari\tmetri\tnuovi\tosm\tlontano_da_un_punto_noto\tponte\tinizio\tfine\tvie\ttesto\n")
            for r, e, m, n, k, p in righe:
                km = r.get("km", ["", ""]); q = [f"{x[1]:.5f},{x[0]:.5f}" for x in p] if p else ["", ""]
                f.write("\t".join(str(x) for x in (e, r["id"], r.get("strada", ""), km[0], km[1], r.get("t", r.get("m", "")), r["tipo"], r["eccetto"] or "", r.get("orari", ""), round(m), round(n), k,
                                                  r.get("_lontano", ""), r.get("_ponte", "") or r.get("_corsie", "") or r.get("_segno", ""), *q, r.get("_vie", "").replace("\t", " "), re.sub(r"\s+", " ", r.get("testo") or ""))) + "\n")
    c = {}
    for r, e, m, n, k, p in righe:
        z = c.setdefault(e, [0, 0.0, 0.0]); z[0] += 1; z[1] += m / 1000; z[2] += n / 1000
    for e, (n, m, x) in sorted(c.items()): print(f"{e}: {n} divieti, {m:.0f} km di strada, di cui {x:.0f} km che la mappa non aveva")
    return righe


def scrivi(pbf, fuori, vie):
    """Lo stesso file, con le vie toccate divise in pezzi (stesso numero) e le etichette dei divieti."""
    import osmium
    n = 0
    with osmium.SimpleWriter(fuori, overwrite=True) as w:
        # tutto il resto passa da un file all'altro senza entrare in Python: è dieci volte più svelto
        for o in osmium.FileProcessor(pbf).with_filter(osmium.filter.EntityFilter(osmium.osm.WAY)).with_filter(osmium.filter.IdFilter(vie)).handler_for_filtered(w):
            v = vie[o.id]
            ref = [x.ref for x in o.nodes]; pos = {}; k = 0
            for j, x in enumerate(ref):                       # i nodi senza posizione non erano fra quelli letti
                if k < len(v.nodi) and v.nodi[k] == x: pos[k] = j; k += 1
            seg = [{} for _ in range(len(ref) - 1)]
            for i, e in v.coperti.items():
                if i in pos and i + 1 in pos:
                    for j in range(pos[i], pos[i + 1]): seg[j] = e
            a = 0
            for j in range(1, len(seg) + 1):
                if j == len(seg) or seg[j] != seg[a]:
                    w.add_way(osmium.osm.mutable.Way(base=o, nodes=ref[a:j + 1], tags={k: x for k, x in {**{t.k: t.v for t in o.tags}, **seg[a]}.items() if x is not None})); n += 1; a = j
    print(f"scritto {fuori}: {len(vie)} strade cambiate, {n} pezzi")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("pbf"); ap.add_argument("divieti"); ap.add_argument("fuori"); ap.add_argument("--rapporto"); ap.add_argument("--punti")
    a = ap.parse_args(); principale(a.pbf, a.punti, a.divieti, None if a.fuori == "-" else a.fuori, a.rapporto)
