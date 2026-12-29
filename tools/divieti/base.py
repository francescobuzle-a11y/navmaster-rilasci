"""Quello che serve a tutti i lettori dei divieti: le pagine dalla rete, i numeri, la riga."""
import html, os, re, subprocess, time, unicodedata

AGENTE = "road-restriction-check/1.0"
CAMION_T = 40.0          # il camion di riferimento del motore (HgvProfile.REF_TRUCK_T): i limiti più alti non servono
# intestazioni che un servizio pretende, sempre generiche
TESTE = {"nvdbapiles.atlas.vegvesen.no": "X-Client: road-restriction-check", "www.boe.es": "Accept: application/xml"}


CADUTE = {6, 7, 28, 35, 52, 56}      # errori di rete che passano da soli: indirizzo non trovato, niente risposta, collegamento caduto
ATTESE = (10, 30)


class Illeggibile(Exception):
    """La fonte non risponde, o non dice più le cose come le sappiamo leggere."""


class Vuota(Illeggibile):
    """La fonte ha risposto, ma con niente dentro: per una tessera di mappa è normale."""


class Pagine:
    """Le pagine dalla rete, o da una cartella (per le prove); con curl, che completa le catene dei certificati."""

    def __init__(self, da=None, salva=None):
        self.da, self.salva = da, salva; self.muti = set()      # i siti che non aprono nemmeno il collegamento: non si aspettano due volte

    def __call__(self, nome, url, *form):
        if self.da:
            p = os.path.join(self.da, nome)
            if not os.path.exists(p): raise Illeggibile(f"{nome}: non c'è")
            b = open(p, "rb").read()
            if not b: raise Vuota(f"{nome}: vuota")
            return b
        sito = url.split("/")[2]
        if sito in self.muti: raise Illeggibile(f"{nome}: {sito} non risponde")
        c = ["curl", "-sSfL", "--connect-timeout", "20", "-m", "120", "--retry", "2", "-A", AGENTE, url]
        for k, t in TESTE.items():
            if k in url: c += ["-H", t]
        for f in form: c += ["--data-urlencode", f]
        if form and "service=WFS" in url and sum(map(len, form)) < 1500: c.append("-G")
        for attesa in ATTESE:
            r = subprocess.run(c, capture_output=True)
            if r.returncode not in CADUTE or b"returned error" in r.stderr: break      # un 404 non passa riprovando
            time.sleep(attesa)
        else:
            # l'indirizzo non si trova col DNS del posto (28/12/2026, sito ungherese dai server di GitHub): quello pubblico
            r = subprocess.run(c + (["--doh-url", "https://1.1.1.1/dns-query"] if r.returncode == 6 else []), capture_output=True)
        if r.returncode == 28 and b"onnection timed out" in r.stderr: self.muti.add(sito)
        if r.returncode: raise Illeggibile(f"{nome}: {r.stderr.decode(errors='replace').strip()[:160]}")
        if self.salva: open(os.path.join(self.salva, nome), "wb").write(r.stdout)
        if not r.stdout: raise Vuota(f"{nome}: vuota")
        return r.stdout


def pulito(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def piatto(s):
    s = unicodedata.normalize("NFD", (s or "").lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def numero(s):
    s = (s or "").strip().replace(",", ".")
    return float(s) if re.fullmatch(r"\d+(\.\d+)?", s) else None


def riga(fonte, i, **k):
    d = {"id": f"{fonte}:{i}", "fonte": fonte, "verso": 0, "tipo": "massa", "eccetto": None}
    d.update({a: b for a, b in k.items() if b not in (None, "", [], False) or a == "verso" or a == "rotta" and b is not None})      # la rotta 0 è il nord, non un campo vuoto
    return d
