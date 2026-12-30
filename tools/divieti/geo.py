"""Coordinate: dalle griglie nazionali a WGS84, distanze, e la linea come misura. Solo libreria standard."""
import math

BESSEL = (6377397.155, 1 / 299.1528128)
INTL = (6378388.0, 1 / 297.0)
WGS = (6378137.0, 1 / 298.257223563)
# sette parametri verso WGS84: metri, secondi d'arco (position vector), parti per milione
MGI = (577.326, 90.129, 463.919, 5.137, 1.474, 5.297, 2.4232)
MONTE_MARIO = (-104.1, -49.1, -9.9, 0.971, -2.917, 0.714, -11.68)


def _tm_inversa(x, y, ell, lon0, k, x0, y0):
    a, f = ell; e2 = f * (2 - f); ep2 = e2 / (1 - e2)
    m = (y - y0) / k; e1 = (1 - math.sqrt(1 - e2)) / (1 + math.sqrt(1 - e2))
    mu = m / (a * (1 - e2 / 4 - 3 * e2 ** 2 / 64 - 5 * e2 ** 3 / 256))
    p = (mu + (3 * e1 / 2 - 27 * e1 ** 3 / 32) * math.sin(2 * mu) + (21 * e1 ** 2 / 16 - 55 * e1 ** 4 / 32) * math.sin(4 * mu)
         + 151 * e1 ** 3 / 96 * math.sin(6 * mu) + 1097 * e1 ** 4 / 512 * math.sin(8 * mu))
    s, c, t = math.sin(p), math.cos(p), math.tan(p)
    n = a / math.sqrt(1 - e2 * s * s); r = a * (1 - e2) / (1 - e2 * s * s) ** 1.5
    T, C, D = t * t, ep2 * c * c, (x - x0) / (n * k)
    lat = p - n * t / r * (D ** 2 / 2 - (5 + 3 * T + 10 * C - 4 * C ** 2 - 9 * ep2) * D ** 4 / 24
                           + (61 + 90 * T + 298 * C + 45 * T ** 2 - 252 * ep2 - 3 * C ** 2) * D ** 6 / 720)
    lon = math.radians(lon0) + (D - (1 + 2 * T + C) * D ** 3 / 6 + (5 - 2 * C + 28 * T - 3 * C ** 2 + 8 * ep2 + 24 * T ** 2) * D ** 5 / 120) / c
    return lat, lon


def _cambio(lat, lon, ell, h7):
    a, f = ell; e2 = f * (2 - f); n = a / math.sqrt(1 - e2 * math.sin(lat) ** 2)
    x, y, z = n * math.cos(lat) * math.cos(lon), n * math.cos(lat) * math.sin(lon), n * (1 - e2) * math.sin(lat)
    dx, dy, dz, rx, ry, rz, ppm = h7; rx, ry, rz = (math.radians(v / 3600) for v in (rx, ry, rz)); s = 1 + ppm * 1e-6
    X = dx + s * (x - rz * y + ry * z); Y = dy + s * (rz * x + y - rx * z); Z = dz + s * (-ry * x + rx * y + z)
    a, f = WGS; e2 = f * (2 - f); p = math.hypot(X, Y); la = math.atan2(Z, p * (1 - e2))
    for _ in range(6):
        n = a / math.sqrt(1 - e2 * math.sin(la) ** 2); la = math.atan2(Z + e2 * n * math.sin(la), p)
    return math.degrees(la), math.degrees(math.atan2(Y, X))


def _griglia(ell, h7, lon0, k, x0, y0):
    def f(x, y):
        la, lo = _cambio(*_tm_inversa(x, y, ell, lon0, k, x0, y0), ell, h7)
        return round(lo, 6), round(la, 6)
    return f


# MGI / Austria GK centrale come lo pubblica l'Alta Austria (senza falso est), Gauss-Boaga fuso ovest
AUSTRIA_CENTRALE = _griglia(BESSEL, MGI, 13 + 1 / 3, 1.0, 0.0, -5_000_000.0)
GAUSS_BOAGA_OVEST = _griglia(INTL, MONTE_MARIO, 9.0, 0.9996, 1_500_000.0, 0.0)


def _lambert(lat1, lat2, lat0, lon0, x0, y0, a=6378137.0, f=1 / 298.257222101):
    """Lambert conforme con due paralleli su ETRS89, che per queste distanze è WGS84."""
    e = math.sqrt(f * (2 - f)); R = math.radians
    m = lambda p: math.cos(p) / math.sqrt(1 - (e * math.sin(p)) ** 2)
    t = lambda p: math.tan(math.pi / 4 - p / 2) / ((1 - e * math.sin(p)) / (1 + e * math.sin(p))) ** (e / 2)
    n = (math.log(m(R(lat1))) - math.log(m(R(lat2)))) / (math.log(t(R(lat1))) - math.log(t(R(lat2)))); F = m(R(lat1)) / (n * t(R(lat1)) ** n); r0 = a * F * t(R(lat0)) ** n
    def inversa(x, y):
        dx, dy = x - x0, r0 - (y - y0); T = (math.hypot(dx, dy) / (a * F)) ** (1 / n); p = math.pi / 2 - 2 * math.atan(T)
        for _ in range(6): p = math.pi / 2 - 2 * math.atan(T * ((1 - e * math.sin(p)) / (1 + e * math.sin(p))) ** (e / 2))
        return round(math.degrees(math.atan2(dx, dy) / n) + lon0, 6), round(math.degrees(p), 6)
    return inversa


LAMBERT_BELGA = _lambert(49 + 5 / 6, 51 + 1 / 6, 50.797815, 4.359215833333333, 649328.0, 665262.0)      # Lambert 2008


def metri(a, b):
    """Fra due punti (lon, lat) vicini."""
    y = math.radians(b[1] - a[1]); x = math.radians(b[0] - a[0]) * math.cos(math.radians((a[1] + b[1]) / 2))
    return 6371000 * math.hypot(x, y)


def lunga(linea):
    return sum(metri(p, q) for p, q in zip(linea, linea[1:]))


def piede(p, a, b):
    """La distanza in metri di p dal tratto a-b, e a che frazione del tratto."""
    k = math.cos(math.radians(p[1])) * 111195; h = 111195
    ax, ay, bx, by = (a[0] - p[0]) * k, (a[1] - p[1]) * h, (b[0] - p[0]) * k, (b[1] - p[1]) * h
    dx, dy = bx - ax, by - ay; q = dx * dx + dy * dy
    t = 0.0 if q == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / q))
    return math.hypot(ax + t * dx, ay + t * dy), t


def dentro(p, poligoni):
    """Se p sta in uno dei poligoni [[anello esterno, buchi…], …]."""
    n = False
    for a in (a for q in poligoni for a in q):
        for (x0, y0), (x1, y1) in zip(a, a[1:] + a[:1]):
            if (y0 > p[1]) != (y1 > p[1]) and p[0] < x0 + (p[1] - y0) * (x1 - x0) / (y1 - y0): n = not n
    return n


def senza(linee, poligoni):
    """Le linee senza i pezzi che cadono nei poligoni, tagliate sul confine."""
    out = []
    for l in linee:
        qui = [] if dentro(l[0], poligoni) else [l[0]]
        for a, b in zip(l, l[1:]):
            da, a_ = dentro(a, poligoni), dentro(b, poligoni)
            if da != a_:
                p, q = a, b
                for _ in range(20):
                    m = [(p[0] + q[0]) / 2, (p[1] + q[1]) / 2]
                    if dentro(m, poligoni) == da: p = m
                    else: q = m
                qui.append([round(p[0], 6), round(p[1], 6)])
            if a_ and len(qui) > 1: out.append(qui)
            if a_: qui = []
            else: qui.append(b)
        if len(qui) > 1: out.append(qui)
    return out


class Griglia:
    """I tratti di tante linee in caselle, per trovare in fretta quelli vicini a un punto."""

    def __init__(self, passo=0.005):
        self.passo, self.c = passo, {}

    def _k(self, lon, lat):
        return int(math.floor(lon / self.passo)), int(math.floor(lat / self.passo))

    def metti(self, a, b, cosa):
        (x0, y0), (x1, y1) = self._k(min(a[0], b[0]), min(a[1], b[1])), self._k(max(a[0], b[0]), max(a[1], b[1]))
        for x in range(x0, x1 + 1):
            for y in range(y0, y1 + 1):
                self.c.setdefault((x, y), []).append((a, b, cosa))

    def vicini(self, p, raggio):
        # un grado di longitudine si accorcia salendo a nord: con la stessa misura, in Norvegia la carreggiata accanto a 38 m non si trovava
        x, y = p; h = raggio / 110000; g = h / max(.1, math.cos(math.radians(y))); x0, x1, y0, y1 = x - g, x + g, y - h, y + h; m, M, n, N = x0, x1, y0, y1
        (x0, y0), (x1, y1) = self._k(x0, y0), self._k(x1, y1)
        visti = set()
        for x in range(x0, x1 + 1):
            for y in range(y0, y1 + 1):
                for t in self.c.get((x, y), ()):
                    a, b = t[0], t[1]
                    if a[0] < m and b[0] < m or a[0] > M and b[0] > M or a[1] < n and b[1] < n or a[1] > N and b[1] > N: continue
                    if id(t) not in visti:
                        visti.add(id(t)); d, f = piede(p, t[0], t[1])
                        if d <= raggio: yield d, f, t[0], t[1], t[2]
