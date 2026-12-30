"""Da un cartello al tratto di strada vietato.

Un cartello dice dove il divieto comincia. Dove finisce lo dice il cartello uguale che guarda dall'altra parte, più
avanti sulla stessa strada: fra i due la strada è vietata nei due versi. Se non se ne trova uno, il divieto vale come dice
la legge, dal cartello al primo incrocio, e solo nel verso di chi il cartello lo vede.
"""
import math, re
import geo

VICINO_M = 25.0          # dal cartello alla strada
CERCA_M = 1500.0         # quanto lontano può stare l'altro cartello
IMBOCCO_M = 25.0         # un cartello subito prima dell'incrocio parla della strada dopo


def rotta(a, b):
    return math.degrees(math.atan2((b[0] - a[0]) * math.cos(math.radians(a[1])), b[1] - a[1])) % 360


def scarto(a, b): return abs((a - b + 180) % 360 - 180)


def corta(linea, m):
    """I primi m metri della linea."""
    out = [linea[0]]
    for a, b in zip(linea, linea[1:]):
        d = geo.metri(a, b)
        if d >= m: return out + [(a[0] + (b[0] - a[0]) * m / d, a[1] + (b[1] - a[1]) * m / d)]
        out.append(b); m -= d
    return out


class Incroci:
    """La rete delle strade come si percorre: da ogni nodo, i tratti che ne partono."""

    def __init__(self, vie):
        self.da = {}
        for v in vie:
            for i, n in enumerate(v.nodi):
                if i: self.da.setdefault(n, []).append((v, i - 1, -1))
                if i < len(v.nodi) - 1: self.da.setdefault(n, []).append((v, i, 1))

    def bracci(self, n): return [x for x in self.da.get(n, ()) if x[0].classe != "service"]

    def avanti(self, v, i, w):
        """Il tratto che continua la stessa strada, e se in mezzo c'è un incrocio."""
        n = v.nodi[i + 1] if w > 0 else v.nodi[i]; b = self.bracci(n); incrocio = len(b) > 2
        j = i + w
        if 0 <= j < len(v.nodi) - 1: return (v, j, w), incrocio
        r = rotta(*((v.punti[i], v.punti[i + 1]) if w > 0 else (v.punti[i + 1], v.punti[i]))); scelte = []
        for u, k, x in b:
            if u is v or u.senso and u.senso != x: continue
            q = (u.punti[k], u.punti[k + 1]) if x > 0 else (u.punti[k + 1], u.punti[k]); s = scarto(r, rotta(*q))
            stessa = bool(u.sigle & v.sigle) or bool(u.tag.get("name")) and u.tag.get("name") == v.tag.get("name")
            if s < 100 and (stessa or len(b) == 2 or s < 30 and u.classe == v.classe): scelte.append((not stessa, s, k, x, u))
        if not scelte: return None, incrocio
        m = min(scelte, key=lambda x: x[:4]); return (m[4], m[2], m[3]), incrocio


NUMERATA = re.compile(r"[ANRBE]\d+[A-Z]?|\d{1,4}")
GRANDI = ("motorway", "trunk", "primary")
# il motore questi li applica senza deroghe: un cartello attaccato alla strada sbagliata la chiuderebbe a tutti. Su una
# strada grande, da soli, non bastano: vanno fra quelli da verificare (E16 a Stalheim: i «10 m» sono della strada vecchia)
DURI = ("altezza", "lunghezza", "larghezza", "asse")


NUMERO = re.compile(r"[A-Z]{0,3}\d+[A-Z]?")


def numerata(v): return any(NUMERATA.fullmatch(s) for s in v.sigle)


def altra(minore, strada, v, duro):
    """La fonte dice quale strada è, e v di sicuro è un'altra: ha un altro numero, o è una strada grande."""
    # il numero di uno svincolo o di una strada di servizio («10447») non è quello dell'autostrada che le corre accanto
    if v.classe == "motorway" and NUMERO.fullmatch(strada): return True
    if minore: return numerata(v) or duro and v.classe in GRANDI
    # senza nome, mai su un'autostrada: a Varna i 3,4 m del sottopasso di Via del Paese erano finiti su 410 m di A22, che ci passa sopra
    if not strada and v.classe == "motorway": return True
    return bool(NUMERO.fullmatch(strada)) and (numerata(v) and (duro or v.classe in GRANDI) or duro and v.classe in GRANDI)


def aggancia(r, griglia, sigla):
    """La strada del cartello: la più vicina che vada nel verso in cui il cartello parla; quella col suo numero, se la fonte lo dice."""
    m = None; mia = sigla(r.get("strada"))
    for d, t, a, b, (v, i) in griglia.vicini(tuple(r["punto"]), VICINO_M):
        if v.classe == "motorway" and mia not in v.sigle: continue                       # un cartello sulla complanare non chiude l'autostrada
        if r.get("minore") and numerata(v): continue
        q = rotta(a, b); versi = [w for w in (1, -1) if not v.senso or v.senso == w]
        storta = False
        if r.get("rotta") is not None:
            giusti = [w for w in versi if scarto(q if w > 0 else q + 180, r["rotta"]) < 50]
            # la rotta viene dalle pietre chilometriche, e nei paesi la strada curva: su quella col numero del cartello decide il senso che ci va più vicino.
            # Prima si scartava proprio lei, e il 3,5 t di Jonava spariva o finiva su una traversa (1521 e 4509, 30/12/2026)
            storta = not giusti and bool(mia) and mia in v.sigle
            vicini = [w for w in versi if scarto(q if w > 0 else q + 180, r["rotta"]) <= 100] if storta else []
            versi = giusti or [w for w in vicini if scarto(q if w > 0 else q + 180, r["rotta"]) < 80] or vicini      # di traverso non dice niente: tutti e due
        if not versi: continue
        p = (bool(mia) and mia not in v.sigle, storta, d + (10 if v.classe == "service" else 0))
        if m is None or p < m[0]: m = (p, v, i, t, versi)
    return m and m[1:]


def stende(divieti, rete, sigla):
    """Mette le `linee` ai divieti dati con un `punto`."""
    segni = [r for r in divieti if "punto" in r and "linee" not in r]
    if not segni: return
    inc = Incroci(rete.vie); posti = {}
    for r in segni:
        r["_ag"] = aggancia(r, rete.g, sigla)
        if r["_ag"]: v, i, t, versi = r["_ag"]; posti.setdefault((id(v), i), []).append((t, r, versi))
    def uguali(a, b): return a["tipo"] == b["tipo"] and abs((a.get("t") or a.get("m")) - (b.get("t") or b.get("m"))) < .05
    def cammina(r, v, i, t, w):
        """(percorso, trovato l'altro cartello, metri fino al primo incrocio) andando nel verso w."""
        a, b = v.punti[i], v.punti[i + 1]; qui = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
        linea, fatti, primo, taglio, visti = [qui], 0.0, None, 1, set()
        while fatti < r.get("cerca", CERCA_M) and (id(v), i) not in visti:
            visti.add((id(v), i)); p, q = (v.punti[i], v.punti[i + 1]) if w > 0 else (v.punti[i + 1], v.punti[i])
            for tt, s, versi in posti.get((id(v), i), ()):
                f = tt if w > 0 else 1 - tt; x = (p[0] + (q[0] - p[0]) * f, p[1] + (q[1] - p[1]) * f); d = fatti + geo.metri(linea[-1], x)
                if s is r or not uguali(r, s) or -w not in versi or len(versi) == 1 and versi[0] == w or d < 20 or len(visti) == 1 and (f - (t if w > 0 else 1 - t)) <= 0: continue
                return linea + [x], True, primo if primo is not None else d
            fatti += geo.metri(linea[-1], q); linea.append(q); poi, incrocio = inc.avanti(v, i, w)
            if incrocio and primo is None and fatti > IMBOCCO_M: primo, taglio = fatti, len(linea)
            if not poi: break
            v, i, w = poi
        return linea[:taglio] if primo is not None else linea, False, primo if primo is not None else fatti
    for r in segni:
        ag = r.pop("_ag")
        if not ag: r["linee"] = []; continue
        v, i, t, versi = ag; r["_verifica"] = r["tipo"] in DURI and v.classe in GRANDI; giri = [(cammina(r, v, i, t, w), w) for w in versi]; coppie = [g for g in giri if g[0][1]]
        if coppie:
            linea = min(coppie, key=lambda g: geo.lunga(g[0][0]))[0][0]; r["verso"] = 0; r["_segno"] = "coppia"
            if r["eccetto"] is None and r["tipo"] in ("massa", "camion") and (r["tipo"] == "camion" or geo.lunga(linea) > 300): r["eccetto"] = "non detto"
            r["linee"] = [linea]; continue
        r["_segno"] = "solo"; r["eccetto"] = r["eccetto"] or ("non detto" if r["tipo"] in ("massa", "camion") else None)
        if r["tipo"] == "altezza":
            # l'ostacolo è lì davanti e ferma chi passa nei due versi; chi consegna prima o dopo ci arriva lo stesso
            r["linee"] = [corta(giri[0][0][0], 40)]; r["verso"] = 0; continue
        if len(giri) == 1: r["linee"] = [giri[0][0][0]]; r["verso"] = 1; continue
        if r["tipo"] in DURI: r["linee"] = [giri[0][0][0]]; r["verso"] = 0; r["_verifica"] = True; continue
        # non si sa da che parte guarda: chi sta vicino a un incrocio parla della strada che se ne allontana
        (a, _), (b, _) = giri; r["verso"] = 0
        r["linee"] = [b[0]] if a[2] < 40 <= b[2] else [a[0]] if b[2] < 40 <= a[2] else [a[0], b[0]]
    print(f"{len(segni)} cartelli: {sum(r.get('_segno') == 'coppia' for r in segni)} con l'altro capo, {sum(r.get('_segno') == 'solo' for r in segni)} fino al primo incrocio, {sum(not r['linee'] for r in segni)} senza strada vicina")
