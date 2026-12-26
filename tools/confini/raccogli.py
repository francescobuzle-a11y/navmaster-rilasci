#!/usr/bin/env python3
"""Lo stato dei confini, letto dalle fonti ufficiali, nel file che l'app NaviTude scarica (stato-valichi.json).

Regole, in ordine d'importanza:
- «chiuso» solo se una fonte ufficiale lo scrive. Una pagina che non risponde, o che non si capisce, non chiude e non
  riapre niente: le sue righe restano com'erano, con la loro data. Dopo VALE_GIORNI senza conferme il motore smette da
  solo di darle per chiuse e le tratta «da evitare, da verificare».
- «aperto» non si scrive: è aperto tutto quello che non è nel file.
- Un confine intero è chiuso quando sono chiusi tutti i suoi valichi, per quel tipo di mezzo.
- Il primo file si pubblica solo se si sono lette tutte le fonti: prende il posto dello stato di partenza dell'app.
- Più di TROPPI cambi in una volta (una fonte impazzita, o una guerra) aspettano la conferma della raccolta dopo.

Il formato è in docs/stato-valichi.md di navmaster-engine. Solo libreria standard.
Uso: raccogli.py --fuori stato-valichi.json [--prima vecchio.json] [--proposta proposta.json] [--pagine cartella] [--salva cartella]
"""
import argparse, html, json, math, os, re, sys, unicodedata, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

VALE_GIORNI = 10        # una chiusura letta da una fonte, senza più conferme
TROPPI = 8              # chiusure e riaperture insieme oltre le quali si aspetta la raccolta dopo
RINNOVA_ORE = 20        # senza cambi si ripubblica comunque, per la data delle conferme
MUTA_GIORNI = 3         # una fonte che non si legge da tanto: va guardata
RIVEDI_GIORNI = 90      # le righe scritte a mano (noti.json) vanno riguardate
AGENTE = "border-status-check/1.0"
MAX_BYTE = 5_000_000

PL = "https://granica.gov.pl/index.php/pl/czasy-oczekiwania/"
PAGINE = {
    "pl-by": PL + "bia%C5%82oru%C5%9B",
    "pl-ua": PL + "ukraina",
    **{f"ro-{v}{d}": f"https://www.politiadefrontiera.ro/ro/traficonline/?vt={v}&dt={d}" for v in "12" for d in "12"},
    "lt": "https://restrictions.eismoinfo.lt/",
    "lv": "https://lvrobeza.lv/en/border-chekpoints/",
    **{f"gb-{c}": f"https://www.gov.uk/api/content/foreign-travel-advice/{c}" for c in ("ukraine", "belarus", "moldova")},
}

# I valichi stradali: radice del nome (senza accenti), lat, lon, chi ci passa (c auto, t camion).
POLONIA = {
    "belarus": {"kuznic": (53.5212, 23.6571, "ct"), "bobrownik": (53.1232, 23.8943, "ct"), "polow": (52.4752, 23.3572, "ct"),
                "koroszczyn|kukuryk": (52.116, 23.565, "t"), "terespol": (52.0729, 23.6561, "c"), "slawatycz": (51.765, 23.595, "c")},
    "ukraine": {"dorohusk": (51.1813, 23.8016, "ct"), "zosin": (50.8597, 24.1358, "ct"), "dolhobycz": (50.59, 24.075, "ct"),
                "hrebenn": (50.2779, 23.585, "ct"), "budomierz": (50.0961, 23.277, "ct"), "korczow": (49.955, 23.11, "ct"),
                "medy[kc]": (49.80, 22.9422, "ct"), "malhowic": (49.6942, 22.8171, "c"), "kroscienk": (49.481, 22.6983, "ct")},
}
ROMANIA = {
    "ukraine": ["halmeu", "sighetu marmatiei", "sighetu marmatiei ii", "siret", "vicovu de sus", "racovat", "isaccea"],
    "moldova": ["albita", "bumbata", "galati", "oancea", "radauti prut", "sculeni", "stinca"],
    "serbia": ["foeni", "jimbolia", "lunga", "moldova noua", "moravita", "naidas", "portile de fier i", "portile de fier ii", "valcani"],
}
LITUANIA = [(54.5471, 25.6917), (54.2746, 25.375)]  # Medininkai e Šalčininkai: gli unici non chiusi dal 2024
LETTONIA = {"paternieki": (55.8205, 27.625, "ct"), "silene": (55.716, 26.8768, "c")}
# i posti fra l'Ucraina e la Transnistria (Kučurhan, Hradenyci, Platonove, Tymkove, Bolgan…)
TRANSNISTRIA = [(46.737, 29.975), (46.9501, 29.7053), (47.2437, 29.5596), (47.3478, 29.5888), (47.8777, 29.2751), (48.1364, 28.7425)]
RIAPERTO = r" (?:(?:is|are|has|have|was|were) (?:been )?(?:now )?)?(?:open|re-?opened)\b"
PAESI = {"belarus", "ukraine", "moldova", "romania", "poland", "serbia", "lithuania", "latvia"}


class Illeggibile(Exception):
    """La fonte non risponde, o non dice più le cose come le sappiamo leggere."""


def piatto(s):
    """Minuscole senza accenti, tag e spazi doppi."""
    s = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<!--.*?-->|<(script|style)\b.*?</\1>", " ", s)))
    s = unicodedata.normalize("NFD", s.lower().replace("ł", "l"))
    return re.sub(r"\s+", " ", "".join(c for c in s if not unicodedata.combining(c))).strip()


def metri(a, b):
    y = math.radians(b[0] - a[0]); x = math.radians(b[1] - a[1]) * math.cos(math.radians((a[0] + b[0]) / 2))
    return 6371000 * math.hypot(x, y)


def raggio(p, altri):
    """Il cerchio attorno a un valico: vicino a un altro si stringe, chiuderne uno non deve chiudere anche l'altro."""
    return int(max(500, min([5000] + [metri(p, a) * .45 for a in altri])))


def giorno(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def tempo(s):
    t = datetime.fromisoformat(s.replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


class Raccolta:
    def __init__(self, leggi, ora):
        self.leggi, self.ora, self.avvisi = leggi, ora, []

    def riga(self, stato, motivo, fonte, tra=None, paese=None, dove=None, largo=5000, mezzi=None):
        r = {"between": sorted(tra)} if tra else {"country": paese}
        if dove:
            r["at"] = [round(dove[0], 5), round(dove[1], 5)]
            r["radius_m"] = largo
        r["state"] = stato
        if mezzi:
            r["vehicles"] = mezzi
        r.update(checked=giorno(self.ora), valid_days=VALE_GIORNI, reason=motivo, source=fonte)
        return r

    def confine(self, tra, valichi, chiusi, motivo, fonte):
        """Le righe dei valichi [chiusi] {(nome, 'c'|'t')} fra i [valichi] {nome: (lat, lon, chi)}, e quella del confine se non ne resta nessuno."""
        fuori = []
        for n, (la, lo, chi) in valichi.items():
            quali = [m for m in chi if (n, m) in chiusi]
            if quali:
                fuori.append(self.riga("closed", motivo, fonte, tra=tra, dove=(la, lo), largo=raggio((la, lo), [v[:2] for k, v in valichi.items() if k != n]),
                                       mezzi=None if len(quali) == len(chi) else {"c": "car", "t": "hgv"}[quali[0]]))
        tutti = {m: all((n, m) in chiusi for n, v in valichi.items() if m in v[2]) and any(m in v[2] for v in valichi.values()) for m in "ct"}
        if tutti["c"] or tutti["t"]:
            fuori.append(self.riga("closed", motivo, fonte, tra=tra, mezzi=None if tutti["c"] and tutti["t"] else "car" if tutti["c"] else "hgv"))
        return fuori

    # ---- le fonti

    def polonia(self):
        """Guardia di frontiera e dogane polacche: i valichi sospesi, e quelli dove i camion oltre 7,5 t non passano."""
        fuori = []
        testi = {}
        for paese, pagina in (("belarus", "pl-by"), ("ukraine", "pl-ua")):
            grezzo = self.leggi(pagina)
            t = testi[paese] = piatto(grezzo)
            trovati = [n for n in POLONIA[paese] if re.search(n, t)]
            if len(trovati) < len(POLONIA[paese]) - 1:
                raise Illeggibile(f"{pagina}: solo {len(trovati)} valichi noti")
            d = re.search(r"stan na:\s*(\d{4}-\d\d-\d\d)", t)
            if not d or self.ora - tempo(d[1]) > timedelta(days=3):
                raise Illeggibile(f"{pagina}: senza data o vecchia ({d and d[1]})")
            if paese == "ukraine":
                fuori += self._pesi(grezzo)
        chiusi = {p: set() for p in POLONIA}
        for t in testi.values():
            capite = 0
            for m in re.finditer(r"zawieszony ruch graniczny w nastepujacych przejsciach granicznych:(.*?)(?:szacunkowe czasy|sytuacja na|$)", t):
                capite += 1
                for paese, radice in (("belarus", "bialorusi"), ("ukraine", "ukrain")):
                    for pezzo in re.findall(rf"granica z {radice}\w*:([^:]*?)(?=- granica|$)", m[1]):
                        chiusi[paese] |= {(n, c) for n, v in POLONIA[paese].items() if re.search(n, pezzo) for c in v[2]}
            for m in re.finditer(r"\bw (\w+) zostal zawieszony ruch (osobowy|towarowy|ciezarowy)\b", t):
                nomi = [(p, n) for p in POLONIA for n in POLONIA[p] if re.search(n, m[1])]
                capite += bool(nomi)
                for p, n in nomi:
                    chiusi[p].add((n, "c" if m[2] == "osobowy" else "t"))
            if len(re.findall(r"zawiesz", t)) > capite:
                self.avvisi.append("Polonia: una frase con «zawieszony» che la raccolta non sa leggere")
        for paese in POLONIA:
            fuori += self.confine(("poland", paese), POLONIA[paese], chiusi[paese], "traffico sospeso", PAGINE["pl-by" if paese == "belarus" else "pl-ua"])
        return fuori

    def _pesi(self, grezzo):
        camion = next((r for r in re.split(r"(?i)<tr\b", grezzo) if "ciezarowka" in r), None)
        valichi = POLONIA["ukraine"]
        # una casella per valico, nell'ordine dell'intestazione: «≤7,5T DMC 0:00»
        limiti = [piatto(c) for c in re.findall(r"(?is)<td\b[^>]*>(.*?)</td>", camion or "")][1:]
        if len(limiti) != len(valichi):
            self.avvisi.append("Polonia: la riga dei camion verso l'Ucraina non torna, limiti di peso non letti")
            return []
        return [self.riga("avoid", "valico per camion fino a 7,5 t", PAGINE["pl-ua"], tra=("poland", "ukraine"), dove=v[:2], mezzi="hgv",
                          largo=raggio(v[:2], [x[:2] for k, x in valichi.items() if k != n]))
                for (n, v), l in zip(valichi.items(), limiti) if re.search(r"(≤|<=)\s*7,5", l)]

    def romania(self):
        """Polizia di frontiera romena, «Trafic online»: per valico, auto e camion, uscita e entrata; blu = traffico sospeso."""
        visti = {}
        for v, m in (("1", "c"), ("2", "t")):
            for d in "12":
                for titolo, la, lo, colore in re.findall(
                        r"\"title\":\s*'([^']*)',\s*\"lat\":\s*'([\d.]+)',\s*\"lng\":\s*'([\d.]+)',.*?\"marker_color\":\s*'(\w*)'", self.leggi(f"ro-{v}{d}"), re.S):
                    x = visti.setdefault(piatto(titolo), {"dove": (float(la), float(lo)), "c": {}, "t": {}})
                    x[m][d] = colore
        noti = {n: p for p, l in ROMANIA.items() for n in l}
        auto = [n for n in noti if n in visti and visti[n]["c"]]
        camion = [n for n in noti if n in visti and visti[n]["t"]]
        if len(auto) < len(noti) * .7 or len(camion) < 8:
            raise Illeggibile(f"solo {len(auto)} valichi per auto e {len(camion)} per camion")
        colori = {c for x in visti.values() for m in "ct" for c in x[m].values()}
        if colori - {"green", "orange", "red", "blue"}:
            self.avvisi.append(f"Romania: colori mai visti {sorted(colori)}")
        for n in sorted(set(visti) - set(noti)):
            self.avvisi.append(f"Romania: valico nuovo «{n}», da aggiungere all'elenco")
        fuori = []
        for paese, nomi in ROMANIA.items():
            qui = [n for n in nomi if n in visti]
            valichi = {n: (*visti[n]["dove"], "".join(m for m in "ct" if visti[n][m])) for n in qui}
            blu = lambda n, m: [c == "blue" for c in visti[n][m].values()]
            chiusi = {(n, m) for n in qui for m in "ct" if blu(n, m) and all(blu(n, m))}
            fuori += self.confine(("romania", paese), valichi, chiusi, "traffico sospeso", PAGINE["ro-11"])
            for n in qui:
                dove = visti[n]["dove"]
                largo = raggio(dove, [visti[k]["dove"] for k in qui if k != n])
                for m in "ct":
                    if any(blu(n, m)) and not all(blu(n, m)):
                        fuori.append(self.riga("avoid", "traffico sospeso in un senso", PAGINE["ro-11"], tra=("romania", paese), dove=dove, largo=largo,
                                               mezzi={"c": "car", "t": "hgv"}[m]))
                if not visti[n]["t"]:
                    fuori.append(self.riga("avoid", "valico non per camion", PAGINE["ro-21"], tra=("romania", paese), dove=dove, largo=largo, mezzi="hgv"))
        return fuori

    def lituania(self):
        """Via Lietuva, l'elenco nazionale delle strade chiuse: contiene i posti di frontiera chiusi dal governo."""
        try:
            dati = json.loads(self.leggi("lt"))
        except ValueError:
            raise Illeggibile("non è JSON")
        if not isinstance(dati, list) or len(dati) < 30 or not all(isinstance(e, dict) and "location" in e for e in dati):
            raise Illeggibile("elenco vuoto o cambiato")
        chiusi = []
        for e in dati:
            t = piatto(e.get("description") or "")
            if not (re.search(r"pasienio (kontroles )?punkt|\bpkp\b", t) and "uzdar" in t):
                continue
            n = [float(x) for x in ((e["location"] or {}).get("polyline") or "").split()]
            if len(n) < 2:
                self.avvisi.append("Lituania: un posto di frontiera chiuso senza posizione")
                continue
            if n[-1] < 23.4 or e.get("endTime") and tempo(e["endTime"]) < self.ora:
                continue  # verso la Russia (Kaliningrad), o chiusura finita
            chiusi.append((n[-2], n[-1]))
        # niente «until»: la data del governo si rinnova di anno in anno, e la riga cade da sola se la fonte la toglie
        fuori = [self.riga("closed", "posto di frontiera chiuso", PAGINE["lt"], tra=("lithuania", "belarus"), dove=c,
                           largo=raggio(c, [a for a in LITUANIA if metri(c, a) > 3000])) for c in chiusi]
        if all(any(metri(p, c) <= 3000 for c in chiusi) for p in LITUANIA):
            fuori.append(self.riga("closed", "posti di frontiera chiusi", PAGINE["lt"], tra=("lithuania", "belarus")))
        return fuori

    def lettonia(self):
        """La prenotazione obbligatoria della coda lettone: elenca i valichi attivi. Uno noto che non c'è è chiuso."""
        t = piatto(self.leggi("lv"))
        blocchi = re.findall(r"(\w+) \(to the ([a-z ]+)\)(.*?)(?=\w+ \(to the |$)", t)
        if not blocchi:
            raise Illeggibile("nessun valico in elenco")
        attivi = {n for n, verso, resto in blocchi if "belarus" in verso and not re.search(r"\b(closed|suspended)\b", resto[:200])}
        for n in attivi - set(LETTONIA):
            self.avvisi.append(f"Lettonia: valico nuovo «{n}», da aggiungere all'elenco")
        chiusi = {(n, m) for n, v in LETTONIA.items() if n not in attivi for m in v[2]}
        return self.confine(("latvia", "belarus"), LETTONIA, chiusi, "valico non attivo", PAGINE["lv"])

    def _gb(self, paese):
        try:
            d = json.loads(self.leggi("gb-" + paese))["details"]
            return piatto(" ".join(p["body"] for p in d["parts"])), d["alert_status"]
        except (ValueError, KeyError, TypeError):
            raise Illeggibile("avviso cambiato")

    def ucraina_bielorussia(self):
        """Il confine che nessuna fonte vicina pubblica: gli avvisi di viaggio del governo britannico."""
        t = self._gb("ukraine")[0]
        if re.search(r"border with belarus" + RIAPERTO, t):
            return []
        if not re.search(r"border with belarus is (currently |temporarily )?closed", t):
            raise Illeggibile("l'avviso non dice più niente del confine")
        return [self.riga("closed", "confine chiuso dalla guerra", "https://www.gov.uk/foreign-travel-advice/ukraine", tra=("belarus", "ukraine"))]

    def transnistria(self):
        t = self._gb("moldova")[0]
        if re.search(r"crossings between ukraine and transnistria" + RIAPERTO, t):
            return []
        if not re.search(r"crossings between ukraine and transnistria are (currently |temporarily )?closed", t):
            raise Illeggibile("l'avviso non dice più niente della Transnistria")
        return [self.riga("closed", "tratto della Transnistria chiuso", "https://www.gov.uk/foreign-travel-advice/moldova", tra=("moldova", "ukraine"), dove=c, largo=10000)
                for c in TRANSNISTRIA]

    def transiti(self):
        """Attraversare un Paese che il governo britannico sconsiglia: solo se non c'è altra strada. Finito l'avviso, si torna a passare."""
        fuori = []
        for paese, motivo in (("ukraine", "guerra"), ("belarus", "viaggio sconsigliato")):
            if any(x.startswith("avoid_all_travel") for x in self._gb(paese)[1]):
                fuori.append(self.riga("avoid", motivo, f"https://www.gov.uk/foreign-travel-advice/{paese}", paese=paese))
        return fuori

    FONTI = {"polonia": polonia, "romania": romania, "lituania": lituania, "lettonia": lettonia,
             "ucraina-bielorussia": ucraina_bielorussia, "transnistria": transnistria, "transiti": transiti}


def righe(stato):
    return (stato or {}).get("borders", []) + (stato or {}).get("transit", [])


def impronta(r):
    """Quello che cambia una strada: non le date delle conferme."""
    return json.dumps({k: r.get(k) for k in ("between", "country", "at", "radius_m", "state", "vehicles", "from", "until")}, sort_keys=True)


def controlla(stato):
    """Il file si legge come lo legge il motore: meglio non pubblicare che pubblicare una riga sbagliata."""
    for r in righe(stato):
        ids = r.get("between") or [r.get("country")]
        assert set(ids) <= PAESI and len(ids) == (2 if "between" in r else 1), r
        assert r["state"] in ("open", "avoid", "closed") and r.get("vehicles") in (None, "hgv", "car"), r
        assert "at" not in r or (len(r["at"]) == 2 and 34 < r["at"][0] < 72 and -25 < r["at"][1] < 45 and 500 <= r["radius_m"] <= 10000), r
        tempo(r["checked"])


def raccogli(leggi, ora, prima=None, proposta=None, noti=None):
    """Lo stato nuovo e che cosa farne: {'stato', 'pubblica', 'proposta', 'avvisi', 'cambi'}."""
    c = Raccolta(leggi, ora)
    vecchie, lette = righe(prima), {f["id"]: f for f in (prima or {}).get("fonti", [])}
    tutte, fonti = [], []
    for r in noti and righe(noti) or []:
        tutte.append(dict(r, fonte="noti"))
        if ora - tempo(r["checked"]) > timedelta(days=RIVEDI_GIORNI):
            c.avvisi.append(f"da riguardare a mano: {r.get('between') or r.get('country')} ({r.get('reason')}), scritta il {r['checked']}")
    for nome, f in Raccolta.FONTI.items():
        try:
            nuove = [dict(r, fonte=nome) for r in f(c)]
            fonti.append({"id": nome, "letta": giorno(ora)})
        except Exception as x:  # una fonte rotta, in qualunque modo, non ferma le altre
            nuove = [r for r in vecchie if r.get("fonte") == nome]
            ultima = lette.get(nome, {}).get("letta")
            fonti.append({"id": nome, "letta": ultima, "errore": f"{type(x).__name__}: {x}"[:200]})
            print(f"{nome}: non letta ({x}); restano {len(nuove)} righe del {ultima}", file=sys.stderr)
            if not ultima or ora - tempo(ultima) > timedelta(days=MUTA_GIORNI):
                c.avvisi.append(f"{nome}: non si legge dal {ultima or 'primo giorno'}")
        tutte += nuove
    stato = {"version": 1, "updated": giorno(ora), "borders": [r for r in tutte if "between" in r], "transit": [r for r in tutte if "country" in r], "fonti": fonti, "avvisi": sorted(set(c.avvisi))}
    controlla(stato)
    adesso, allora = {impronta(r) for r in tutte}, {impronta(r) for r in vecchie}
    cambi = sorted(adesso ^ allora)
    chiusure = [k for k in cambi if '"state": "closed"' in k]
    guaste = [f["id"] for f in fonti if "errore" in f]
    if prima is None:
        # il primo file prende il posto dello stato di partenza dell'app: senza una fonte, le sue chiusure sparirebbero
        pubblica = not guaste
    else:
        pubblica = bool(cambi) or stato["avvisi"] != prima.get("avvisi", []) or \
            len(guaste) < len(fonti) and ora - tempo(prima["updated"]) >= timedelta(hours=RINNOVA_ORE)
    nuova = None
    if prima is not None and len(chiusure) > TROPPI and (proposta or {}).get("cambi") != cambi:
        pubblica, nuova = False, {"cambi": cambi, "vista": giorno(ora)}
        print(f"{len(chiusure)} chiusure o riaperture insieme: aspetto che la prossima raccolta le confermi", file=sys.stderr)
    nuovi = [a for a in stato["avvisi"] if a not in (prima or {}).get("avvisi", [])]
    return {"stato": stato, "pubblica": pubblica, "proposta": nuova, "avvisi": stato["avvisi"], "nuovi": nuovi, "cambi": cambi}


def scarica(url):
    for giro in (1, 2):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": AGENTE, "Accept": "*/*"}), timeout=25) as r:
                b = r.read(MAX_BYTE + 1)
            if len(b) > MAX_BYTE:
                raise Illeggibile("pagina troppo grande")
            return b.decode("utf-8", "replace")
        except OSError as x:
            if giro == 2:
                raise Illeggibile(str(x))


def main():
    a = argparse.ArgumentParser()
    for n in ("fuori", "prima", "proposta", "pagine", "salva"):
        a.add_argument("--" + n, required=n == "fuori")
    a = a.parse_args()
    apri = lambda p: json.load(open(p, encoding="utf-8")) if p and os.path.exists(p) else None

    def una(n):
        try:
            t = open(os.path.join(a.pagine, n), encoding="utf-8").read() if a.pagine else scarica(PAGINE[n])
        except (OSError, Illeggibile) as x:
            return n, x
        if a.salva:
            os.makedirs(a.salva, exist_ok=True)
            open(os.path.join(a.salva, n), "w", encoding="utf-8").write(t)
        return n, t
    with ThreadPoolExecutor(6) as p:
        pagine = dict(p.map(una, PAGINE))

    def leggi(n):
        if isinstance(pagine[n], Exception):
            raise Illeggibile(f"{n}: {pagine[n]}")
        return pagine[n]

    e = raccogli(leggi, datetime.now(timezone.utc).replace(microsecond=0), apri(a.prima), apri(a.proposta), apri(os.path.join(os.path.dirname(os.path.abspath(__file__)), "noti.json")))
    json.dump(e["stato"], open(a.fuori, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if a.proposta:
        json.dump(e["proposta"] or {}, open(a.proposta, "w", encoding="utf-8"))
    for r in righe(e["stato"]):
        print(f"{r['state']:6} {'-'.join(r.get('between') or [r['country']]):20} {r.get('at', 'tutto')} {r.get('vehicles', 'tutti')} · {r['reason']} · {r['fonte']}")
    print(f"{len(e['cambi'])} cambi; pubblica: {e['pubblica']}")
    for x in e["avvisi"]:
        print("AVVISO", x)
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as o:
            o.write(f"pubblica={str(e['pubblica']).lower()}\nnuovi_avvisi={len(e['nuovi'])}\n")


if __name__ == "__main__":
    main()
