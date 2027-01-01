#!/usr/bin/env python3
"""Le prove della raccolta dei divieti, senza rete: lettori su righe vere accorciate, righello su una strada inventata,
e il giro completo su una mappa piccola. Uso: prove.py (serve pyosmium)."""
import contextlib, io, itertools, json, math, os, re, sys, tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import aperti, base, cartelli, colloca, geo, raccogli, zone

M = 1 / 111195.0        # un metro in gradi di latitudine


def vicino(a, b, eps): assert abs(a - b) <= eps, f"{a} invece di {b}"


# ---------------------------------------------------------------- lettori

def prova_anas_tratti():
    t = raccogli.anas_strade("SS 624 PALERMO - SCIACCA dal km 14+300 al km 20+300 entrambe")
    assert t == [("SS624", 14.3, 20.3, 0, [])], t
    assert raccogli.anas_strade("SS 73 BIS DI BOCCA TRABARIA dal km 50+200 al km 50+350 su tutte le corsie")[0][0] == "SS73bis"
    assert raccogli.anas_strade("R.A. 13 RACCORDO AUTOSTRADALE A/4 - TRIESTE dal km 16+162 al km 17+020")[0] == ("RA13", 16.162, 17.02, 0, [])
    due = raccogli.anas_strade("SS 280 DEI DUE MARI dal km 18+640 al km 21+400 su tutte le corsie , direzione LT-CZ SS 280 DEI DUE MARI dal km 23+600 al km 20+100")
    assert [x[:3] for x in due] == [("SS280", 18.64, 21.4), ("SS280", 20.1, 23.6)], due
    # i due sensi della stessa autostrada, scritti di fila; e il senso detto col nome della città
    due = raccogli.anas_strade("A91 ROMA - AEROPORTO DI FIUMICINO dal km 4+800 al km 1+100 su tutte le corsie , Carreggiata direzione Roma A91 ROMA - AEROPORTO DI FIUMICINO dal km 1+100 al km 4+800 su tutte le corsie , Carreggiata direzione Fiumicino")
    assert due == [("A91", 1.1, 4.8, -1, []), ("A91", 1.1, 4.8, 1, [])], due
    a19 = "A19 PALERMO - CATANIA dal km 103+500 al km 119+500 su tutte le corsie , interdizione al transito per i veicoli con altezza superiore a 3,9m. dallo svincolo di Caltanissetta allo svincolo di Enna, nella carreggiata in direzione Palermo"
    assert raccogli.anas_strade(a19) == [("A19", 103.5, 119.5, -1, [])] and raccogli.anas_strade(a19.replace("nella carreggiata in direzione Palermo", "in entrambe le carreggiate"))[0][3] == 0
    # la SS4 qui è solo il nome dello svincolo
    tre = "SS 685 DELLE TRE VALLI UMBRE dal km 0+000 al km 3+740 su tutte le corsie , divieto di sorpasso, svincolo SS4 'Via Salaria a Viadotto Lama) SS 685 DELLE TRE VALLI UMBRE dal km 3+740 al km 4+480 su tutte le corsie"
    assert [x[:3] for x in raccogli.anas_strade(tre)] == [("SS685", 0.0, 3.74), ("SS685", 3.74, 4.48)], raccogli.anas_strade(tre)
    # Valsugana: vietata ai camion la sola corsia di sorpasso
    ss47 = "SS 47 DELLA VALSUGANA dal km 61+850 al km 63+600 sulla corsia di sorpasso , "
    assert raccogli.anas_strade(ss47) == [] and len(raccogli.anas_strade(ss47.replace("di sorpasso", "di marcia"))) == 1


def prova_anas_mete():
    """I nomi interi, le sigle delle province, e i divieti che sono di un'altra strada (300 righe rilette il 30/12/2026)."""
    n = raccogli.anas_nomi
    assert n("su tutte le corsie , direzione colle val d'elsa ") == ["colle val d'elsa"] and n("direzione civitanova m. ") == ["civitanova m"] and n("direzione viterbo ") == ["viterbo"]
    assert n("superiore a 6.5 t in dir. rm-is ad eccezione degli autobus di linea ") == ["isernia"] and n("carreggiata dir. cn ") == ["cuneo"] and n("direzione lt-cz ") == ["catanzaro"]
    assert n("pagino dx, dir. fano ") == ["fano"] and n("direzione trieste, direzione venezia ") == ["trieste", "venezia"] and n("sia in direzione cannobio che in direzione malesco ") == ["cannobio", "malesco"]
    assert n("direzione rimini e san marino ") is None and n("in entrambe le direzioni ") is None and n("direzione nord ") == [] == n("in direzione della galleria ") == n("in direzione opposta ")
    assert n("direzione san giovanni in persiceto ") == ["san giovanni"] and n("direzione reggio calabria attuando") == ["reggio calabria"]
    assert raccogli.anas_strade("SS 85 VENAFRANA dal km 20+370 al km 27+500 su tutte le corsie , limitazione superiore a 6.5 t in dir. RM-IS ad eccezione degli autobus di linea") == [("SS85", 20.37, 27.5, 0, ["isernia"])]
    assert raccogli.anas_strade("A3 SALERNO - REGGIO CALABRIA dal km 1+000 al km 2+000 , direzione Reggio Calabria")[0][3] == 1
    # di un'altra strada: la comunale sopra la SS16; il ponte della ferrovia sopra la SS11 invece è della SS11
    assert raccogli.anas_strade("SS 16 ADRIATICA al km 774+930 su tutte le corsie , della Strada Comunale ' Fondo Favale', sovrappasso alla SS. 16") == []
    assert len(raccogli.anas_strade("SS 11 PADANA SUPERIORE al km 409+330 su tutte le corsie , sovrappasso ferroviario")) == 1
    v = "divieto di transito a partire dal 09/02/2026 dalle ore 00:00 interesserà: tutti gli autoveicoli veicoli aventi massa superiore a 7,5t"
    pagina = lambda *o: json.dumps({"esito": True, "tot_pagine": 1, "results": list(o)})
    leggi = lambda og: raccogli.anas(Finta(**{"it-anas-T1.json": pagina({**ordine(v), "OGGETTO": og}), "it-anas-E1.json": pagina()}))
    assert len(leggi("sulla ss 106 jonica")[0]) == 1 and len(leggi("compreso il divieto di immettersi sull'a91 dalle rampe delle complanari interna ed esterna dell'a90")[0]) == 1
    for og in ("Regolamentazione del transito sulla complanare lato monte della SS 106 “Jonica”", "limitazione in transito sulla Strada Comunale “ Fondo Favale”", "restringimento del cavalcavia in uscita dalla A14 e limitazione ai mezzi"):
        d, scarti = leggi(og); assert d == [] and "di un'altra strada" in scarti[0], og


def prova_anas_senso():
    """Da che parte vale un'ordinanza, nelle parole vere di ANAS (29/12/2026)."""
    s = lambda t: [x[3:] for x in raccogli.anas_strade(t)]
    assert s("SS 1 AURELIA dal km 81+000 al km 78+000 su tutte le corsie , Direzione Civitavecchia") == [(-1, [])]
    assert s("SS 361 SEPTEMPEDANA dal km 11+000 al km 11+550 sulla corsia di marcia , direzione Macerata") == [(0, ["macerata"])]
    assert s("SS 3 FLAMINIA dal km 1+000 al km 2+000 in entrambe le direzioni, dir. Roma") == [(0, [])] == s("SS 3 FLAMINIA dal km 1+000 al km 2+000 , direzione Roma e Fano")
    # una rampa, il sottopasso e le complanari non sono la strada; «dallo svincolo» e «in prossimità dello svincolo» sì
    for via in ("sullo svincolo in uscita , Direzione A12", "sul sottopasso", "sulle complanari", "sulla rampa di ingresso"): assert s(f"SS 698 DEL PORTO dal km 7+250 al km 7+250 {via}") == [], via
    for via in ("in prossimità dello svincolo di Fano", "dallo svincolo di Fano allo svincolo di Orte"): assert len(s(f"SS 3 FLAMINIA dal km 7+250 al km 8+250 su tutte le corsie , {via}")) == 1, via


def prova_mete():
    """«Direzione Rimini»: i km crescono verso nord, Rimini sta a nord. Un posto di traverso, o lontano, non dice niente."""
    g = colloca.Righello([via(1, [(i, (12.0, 43.0 + i * 1000 * M)) for i in range(31)], ref="SS258")]); assert g.tara([(m * 1000, m, 80, 1) for m in (1, 15, 29)]); L = {"RIMINI": [(12.05, 43.4)], "SANSEPOLCRO": [(12.0, 42.9)], "URBINO": [(12.4, 43.0 + 15000 * M)], "PARIGI": [(2.3, 48.8)]}
    v = lambda *m: colloca.verso_le_mete({"km": [14.8, 15.2], "mete": list(m)}, g, L)
    L["COLLE DI VAL D ELSA"] = L["~COLLE VAL ELSA"] = [(12.0, 43.5)]; L["COLLE"] = [(12.0, 42.95)]; assert v("colle val d'elsa") == 1 and v("colle val badia") == 0
    assert v("rimini") == 1 and v("sansepolcro") == -1 and v("urbino") == 0 == v("parigi") == v("toscana") == v("rimini", "sansepolcro") and v("rimini", "rimini") == 1


def ordine(coda, n="1/2026/XX", dove="su tutte le corsie , "):
    return {"ID": n, "NUMERO_ORDINANZA": n, "RIEPILOGO": f"L'Ordinanza sarà applicata alla tratta SS 1 AURELIA dal km 1+000 al km 2+000 {dove}attuando i seguenti provvedimenti: " + coda}


class Finta:
    """Le pagine della rete, già scritte."""
    da = "finta"

    def __init__(self, **p): self.p = p
    def __call__(self, nome, url, *form):
        if nome not in self.p: raise raccogli.Illeggibile(nome)
        return self.p[nome]


def anas_di(*code):
    o = [ordine(c, f"{i}/2026/XX") for i, c in enumerate(code)]
    pag = lambda r: json.dumps({"esito": True, "tot_pagine": 1, "results": r}).encode()
    return raccogli.anas(Finta(**{"it-anas-T1.json": pag(o), "it-anas-E1.json": pag([])}))[0]


def prova_anas_divieti():
    r = anas_di("divieto di transito a partire dal 24/12/2026 dalle ore 20:00 Interesserà: tutti veicoli aventi massa superiore a 26t")
    assert len(r) == 1 and r[0]["t"] == 26 and r[0]["tipo"] == "massa" and r[0]["dal"] == "2026-12-24" and "fino" not in r[0], r
    # la strada chiusa a tutti tranne ai camion non è un divieto per loro, e la chiusura a tutti non è cosa nostra
    assert anas_di("divieto di transito a partire dal 01/01/2026 Interesserà: tutti gli utenti tranne tutti veicoli aventi massa superiore a 7.5t",
                   "divieto di transito a partire dal 01/01/2026 Interesserà: tutti gli utenti",
                   "divieto di sorpasso a partire dal 01/01/2026 Interesserà: tutti veicoli aventi massa superiore a 7.5t") == []
    r = anas_di("divieto di transito a partire dal 01/01/2026 fino al 30/04/2027 nella fascia oraria dalle 19:30 alle 05:30 Interesserà: tutti veicoli che trasportano merci con massa autorizzata a pieno carico superiore a 7,5t")
    assert r[0]["orari"] == "19:30-05:30" and r[0]["fino"] == "2027-04-30" and r[0]["solo_camion"], r
    r = anas_di("divieto di transito a partire dal 22/11/2026 Interesserà: tutti veicoli ed ai complessi di veicoli di lunghezza superiore a 13m tutti gli autoveicoli veicoli aventi altezza superiore a 3,20m")
    assert {(x["tipo"], x["m"]) for x in r} == {("lunghezza", 13), ("altezza", 3.2)}, r
    # le sole merci pericolose non sono tutti i camion
    assert anas_di("divieto di transito a partire dal 10/12/2026 Interesserà: veicoli che trasportano merci pericolose") == []
    # lo stesso divieto scritto «chiusura al traffico» (SS16 al km 307); una chiusura per tutti non è un divieto ai camion
    r = anas_di("chiusura al traffico a partire dal 04/12/2026 fino al 31/05/2027 Interesserà: tutti gli autoveicoli veicoli aventi massa superiore a 3,5t", "chiusura al traffico a partire dal 04/12/2026 Interesserà: tutti gli utenti")
    assert [x["t"] for x in r] == [3.5], r
    # un'ordinanza che parla solo di sorpasso (SS685): il «divieto di transito» delle caselle non conta
    pag = lambda r: json.dumps({"esito": True, "tot_pagine": 1, "results": r}).encode()
    o = lambda dove: raccogli.anas(Finta(**{"it-anas-T1.json": pag([ordine("divieto di transito divieto di sorpasso autoveicoli a partire dal 03/12/2026 Interesserà: tutti veicoli aventi massa superiore a 3,5t", dove=dove)]), "it-anas-E1.json": pag([])}))
    assert o("su tutte le corsie , divieto di sorpasso, da Viadotto Lama a confine ")[0] == [] and len(o("su tutte le corsie , ")[0]) == 1
    assert [x["tipo"] for x in anas_di("divieto di transito a partire dal 10/12/2026 Interesserà: veicoli che trasportano merci")] == ["camion"]
    # valida solo con la neve: SS650, SS16 e SS17 in Molise e Abruzzo. L'oggetto dice anche chi può passare lo stesso (SS210)
    o = ordine("divieto di transito a partire dal 01/01/2026 Interesserà: tutti veicoli che trasportano merci con massa complessiva superiore a 7.5t", "1/2026/XX")
    leggi = lambda **k: raccogli.anas(Finta(**{f"it-anas-{x}1.json": json.dumps({"esito": True, "tot_pagine": 1, "results": [{**o, **k}] if x == "T" else []}).encode() for x in "TE"}))
    assert len(leggi()[0]) == 1 and leggi()[0][0]["eccetto"] is None
    assert leggi(CAUSA_DETT="Neve")[0] == [] and leggi(OGGETTO="Il sopraelencato provvedimento trova applicazione in caso di neve o di strada ghiacciata")[0] == []
    assert len(leggi(OGGETTO="Divieto sul viadotto Neveri, in caso di cantiere")[0]) == 1
    assert leggi(OGGETTO="la limitazione non riguarda i veicoli destinati alle operazioni di carico e scarico e diretti nel centro abitato")[0][0]["eccetto"] == "destinazione"
    # i soli trasporti eccezionali non sono il camion normale
    assert anas_di("divieto di transito a partire dal 01/01/2026 Interesserà: tutti veicoli eccezionali e trasporti in condizioni di eccezionalità aventi massa superiore a 33t") == []
    # «apertura al traffico: tutti tranne i veicoli sopra 7,5 t» (SS51, 217/2019/VE) è vecchia: non è un divieto, ma non sparisce in silenzio
    r, s = leggi_ordini([ordine("apertura al traffico a partire dal 02/12/2019 interesserà: tutti tranne tutti veicoli aventi massa superiore a 7.5t")])
    assert not r and len(s) == 1 and "da guardare" in s[0], (r, s)


def leggi_ordini(o):
    return raccogli.anas(Finta(**{f"it-anas-{x}1.json": json.dumps({"esito": True, "tot_pagine": 1, "results": o if x == "T" else []}).encode() for x in "TE"}))


def prova_anas_corsie():
    """398/2022/VE, ponte della SS16 al km 51: oltre 26 t sulla corsia di marcia no, in mezzo sì e per obbligo; oltre 86 t su nessuna."""
    chi = lambda t: f"a partire dal 16/12/2022 dalle ore 00:00 Interesserà: tutti gli autoveicoli veicoli aventi massa superiore a {t}t"
    tratta = lambda corsia, cosa, km="51+150 al km 51+250": f"L'Ordinanza sarà applicata alla tratta SS 16 ADRIATICA dal km {km} {corsia} , attuando i seguenti provvedimenti: {cosa} "
    marcia = tratta("sulla corsia di marcia", "divieto di transito " + chi(26)); centro = tratta("sulla corsia centrale", "distanza minima obbligatoria 25m passaggio obbligatorio " + chi(26))
    tutte = tratta("su tutte le corsie", "divieto di transito " + chi(86)); o = lambda *p: {**ordine("", "398/2022/VE"), "RIEPILOGO": "".join(p)}
    r, s = leggi_ordini([o(marcia, centro, tutte)]); assert [x["t"] for x in r] == [86] and any("corsia di marcia" in x for x in s), (r, s)
    # senza l'obbligo di passare in mezzo, o se l'obbligo è di altri camion o di un altro tratto, il divieto resta
    for altro in ("", tratta("sulla corsia centrale", "passaggio obbligatorio " + chi(44)), tratta("sulla corsia centrale", "passaggio obbligatorio " + chi(26), "60+000 al km 61+000")):
        assert [x["t"] for x in leggi_ordini([o(marcia, altro, tutte)])[0]] == [26, 86], altro


def prova_anas_ponte():
    """760/2026/AN: il cavalcavia fra la A14 e la SS16 ad Ancona Sud. I km sono anche delle strade a raso, che restano aperte: conta il disegno del ponte."""
    t = ("L'Ordinanza sarà applicata alla tratta SS 16 ADRIATICA dal km 307+050 al km 307+350 si veda Tavola 2 allegata attuando i seguenti provvedimenti: chiusura al traffico a partire dal 04/12/2026 "
         "dalle ore 15:00 fino al 31/05/2027 alle ore 24:00 Interesserà: tutti gli autoveicoli veicoli aventi massa superiore a 3,5t")
    o = {**ordine("", "760/2026/AN"), "RIEPILOGO": t, "OGGETTO": "restringimento della carreggiata del cavalcavia in uscita dalla A14"}
    (r,), s = leggi_ordini([o]); assert r["t"] == 3.5 and r["fino"] == "2027-05-31" and "km" not in r and len(r["linee"]) == 1 and not s, (r, s)
    # se l'ordinanza cambia, il ponte scritto a mano non vale più: torna fra quelle da leggere
    r, s = leggi_ordini([{**o, "RIEPILOGO": t.replace("3,5t", "7,5t")}]); assert not r and len(s) == 1, (r, s)


def prova_romania():
    base = ["7", "DN", "1", "481", "+", "800", "-", "500", "+", "100", "Cluj-Napoca - Gilau", "Cluj", "altele", "masa totala", "", "7.5", "", "", ""]
    r, s = raccogli.romania_elenco([base], "x", 15)
    assert len(r) == 1 and r[0]["strada"] == "DN1" and r[0]["km"] == [481.8, 500.1] and r[0]["t"] == 7.5 and r[0]["eccetto"] == "non detto", r
    ponte = ["8", "DN", "15D", "65", "+", "702", "", "", "", "", "Poienari", "Neamt", "degradari pod", "masa totala", "", "10", "", "", ""]
    r, s = raccogli.romania_elenco([ponte], "x", 15)
    assert r[0]["km"] == [65.702, 65.702] and "eccetto" not in r[0] or r[0]["eccetto"] is None, r
    storta = base[:12] + ["masa totala", "", "7.5", "", "", "", ""]        # una cella in meno: tutto spostato di uno
    r, s = raccogli.romania_elenco([storta], "x", 15); assert r and r[0]["t"] == 7.5, (r, s)
    r, s = raccogli.romania_elenco([base[:15] + ["", "", "", ""]], "x", 15); assert not r and len(s) == 1      # senza peso non si indovina
    m = [["DN", "1F", "0", "16.1", "CLUJ", "INT DN1F-DN1J", "CJ", "8"], ["DN", "2", "0", "5", "A", "B", "CJ", "8"], ["DN", "3", "0", "5", "A", "B", "CJ", "40"]]
    r = raccogli.romania_masse(m, [{"strada": "DN2", "tipo": "massa", "t": 7.5, "km": [1, 2]}])
    assert [(x["strada"], x["t"]) for x in r] == [("DN1F", 7.5)], r


def prova_unisci():
    A = lambda i: {"id": f"a:{i}", "fonte": "a", "linee": [[[0, 0], [1, 1]]]}
    prima = {"fonti": {"a": {"letto": "ieri"}}, "divieti": [A(i) for i in range(10)]}
    d, n = raccogli.unisci("p", {"a": raccogli.Illeggibile("giù")}, prima, "oggi")
    assert len(d["divieti"]) == 10 and d["fonti"]["a"]["letto"] == "ieri" and "AVVISO" in n[0], (d, n)
    d, n = raccogli.unisci("p", {"a": ([A(0)], [])}, prima, "oggi")
    assert len(d["divieti"]) == 10 and "AVVISO" in n[0]                               # dimezzato: non si crede
    d, n = raccogli.unisci("p", {"a": ([A(i) for i in range(1, 11)] + [{"id": "a:99", "fonte": "a"}], [])}, prima, "oggi")
    assert {r["id"] for r in d["divieti"]} == {f"a:{i}" for i in range(1, 11)} and "1 nuovi, 1 tolti" in n[0], n
    # regole di lettura cambiate apposta: il calo si crede, se le righe scartate ci sono; la volta dopo la protezione torna
    raccogli.REGOLE["a"] = 2
    try:
        assert len(raccogli.unisci("p", {"a": ([A(0)], ["x"])}, prima, "oggi")[0]["divieti"]) == 10                       # mancano anche le scartate: elenco rotto
        assert len(raccogli.unisci("p", {"a": ([], ["x"] * 10)}, prima, "oggi")[0]["divieti"]) == 10
        d, n = raccogli.unisci("p", {"a": ([A(i) for i in range(3)], ["x"] * 7)}, prima, "oggi"); assert len(d["divieti"]) == 3 and d["fonti"]["a"]["regole"] == 2, (d, n)
        assert len(raccogli.unisci("p", {"a": ([A(0)], ["x"] * 9)}, d, "poi")[0]["divieti"]) == 3
        assert raccogli.unisci("p", {"a": raccogli.Illeggibile("giù")}, prima, "oggi")[0]["fonti"]["a"].get("regole") is None
    finally: del raccogli.REGOLE["a"]


def prova_archivio():
    """ANAS non risponde ai server: vale l'elenco tenuto qui, senza i divieti scaduti; e se quello di prima è più recente, resta quello."""
    A = lambda i, **k: {"id": f"anas:{i}", "fonte": "anas", "strada": "SS67", "km": [i, i + 1], **k}; B = {"id": "bolzano:1", "fonte": "bolzano", "linee": [[[0, 0], [1, 1]]]}
    with tempfile.TemporaryDirectory() as c:
        d = {"fonti": {"anas": {"letto": "2026-12-28T10"}}, "divieti": [A(1), A(2, fino="2027-01-31"), B], "ancore": [{"strada": "SS67", "km": 1, "punto": [11, 44]}, {"strada": "SS9", "km": 1, "punto": [11, 44]}]}
        raccogli.archivia("italy", d, "2026-12-28T10", c)
        p = raccogli.con_archivio("italy", None, "2027-01-15", c); assert [r["id"] for r in p["divieti"]] == ["anas:1", "anas:2"] and [x["strada"] for x in p["ancore"]] == ["SS67"], p
        p = raccogli.con_archivio("italy", {"fonti": {"bolzano": {"letto": "x"}}, "divieti": [B]}, "2027-02-15", c); assert {r["id"] for r in p["divieti"]} == {"bolzano:1", "anas:1"}, p
        e, n = raccogli.unisci("italy", {"anas": raccogli.Illeggibile("giù"), "bolzano": ([B], [])}, p, "2027-02-15T00"); assert len(e["divieti"]) == 2 and e["fonti"]["anas"]["letto"] == "2026-12-28T10" and "lette il 2026-12-28" in n[0], n
        q = {"fonti": {"anas": {"letto": "2027-02-01", "righe": 1}}, "divieti": [A(9)]}; assert raccogli.con_archivio("italy", q, "2027-02-15", c) is q and raccogli.con_archivio("france", None, "2027-02-15", c) is None
        # l'elenco tenuto qui è stato corretto dopo la lettura: a pari data le righe tolte non tornano dalla memoria del server
        v = {"fonti": {"anas": {"letto": "2026-12-28T10", "righe": 3}, "bolzano": {"letto": "x"}}, "divieti": [A(1), A(2), A(650), B], "ancore": []}
        p = raccogli.con_archivio("italy", v, "2027-01-15", c); assert {r["id"] for r in p["divieti"]} == {"anas:1", "anas:2", "bolzano:1"}, p
        e, n = raccogli.unisci("italy", {"anas": raccogli.Illeggibile("giù"), "bolzano": ([B], [])}, p, "2027-01-15T00"); assert "anas:650" not in {r["id"] for r in e["divieti"]}, e
        try: raccogli.archivia("italy", d, "2027-01-01T00", c); assert False
        except SystemExit: pass


# ---------------------------------------------------------------- righello ed etichette

def via(id, nodi, **tag): return colloca.Via(id, [n for n, _ in nodi], [p for _, p in nodi], {"highway": "primary", **{k.replace("__", ":"): v for k, v in tag.items()}})


def prova_righello():
    # 10 km verso nord, un nodo ogni 100 m, con un buco in mezzo (la strada perde il numero in città)
    n = [(i, (24.0, 46.0 + i * 100 * M)) for i in range(101)]
    g = colloca.Righello([via(1, n[:45], ref="DN1"), via(2, n[50:], ref="DN1")])
    vicino(g.lunga, 10000, 5)
    s = lambda m: g.dove((24.0, 46.0 + m * M), 5)
    assert g.tara([(s(1000), 101, 80, 1), (s(3000), 103, 80, 1), (s(9000), 109, 80, 1), (s(4000), 250, 80, 1)])        # una pietra sbagliata
    assert len(g.buoni) == 3, g.buoni
    for km in (100.2, 102, 107.3, 109.9): vicino(g.metro(km)[0], s((km - 100) * 1000), 30)
    assert not g.tara([(s(1000), 101, 80, 1)]) and not g.tara([(s(1000), 101, 80, 1), (s(3000), 180, 80, 1)])
    # i soli due capi, che tornano nei due versi, non bastano a dire da che parte si comincia
    assert not g.tara([(0, 0, 400, .8), (0, 10, 400, .8), (g.lunga, 0, 400, .8), (g.lunga, 10, 400, .8)])
    assert g.tara([(0, 0, 400, 1.2), (0, 10, 400, .8), (g.lunga, 0, 400, .8), (g.lunga, 10, 400, 1.2)])


def prova_omonime():
    # la statale 45 e, lontano, una provinciale 45 con le sue pietre senza sigla: il divieto non deve finire lì
    n = lambda lon, base: [(base + i, (lon, 46.0 + i * 100 * M)) for i in range(101)]
    vie = [via(1, n(9.0, 0), ref="SS45"), via(2, n(13.0, 1000), ref="SP45"), via(3, n(11.0, 2000), ref="SR48")]
    pietre = [((13.0, 46.0 + m * M), 10 + m / 1000, set()) for m in (1000, 5000, 9000)]
    div = [{"strada": "SS45", "km": [12, 13]}, {"strada": "SS48", "km": [82, 83]}]
    anc = [{"strada": "SS48", "km": 80 + m / 1000, "punto": [11.0, 46.0 + m * M]} for m in (1000, 6000, 9000)]
    rig, note = colloca.righelli(vie, pietre, {}, div, anc)
    assert "SS45" not in rig, note
    l = colloca.linee_dai_km({"km": [82, 83]}, rig["SS48"], []); vicino(l[0][0][1], 46.0 + 2000 * M, 30 * M); vicino(l[0][-1][1], 46.0 + 3000 * M, 30 * M)


def prova_cartelli():
    # A——B——C, stessa via: al capo sud un cartello per chi va a nord, al capo nord uno per chi va a sud, in mezzo un incrocio
    n = lambda base, da, a: [(base + i, (9.0, 46.0 + i * 50 * M)) for i in range(da, a + 1)]
    vie = [via(1, n(0, 0, 8), name="Via Lunga"), via(2, n(0, 8, 16), name="Via Lunga"), via(3, [(8, (9.0, 46.0 + 400 * M)), (900, (9.005, 46.0 + 400 * M))], name="Traversa")]
    seg = lambda m, r, **k: {"id": f"c{m}", "fonte": "x", "punto": [9.00005, 46.0 + m * M], "rotta": r, "tipo": "massa", "t": 7.5, "eccetto": None, "verso": 0, **k}
    a, b, c, d = seg(30, 0), seg(770, 180), seg(60, 0, t=3.5), seg(100, 90)
    cartelli.stende([a, b, c, d], colloca.Rete(vie), colloca.sigla)
    assert a["_segno"] == b["_segno"] == "coppia" and a["verso"] == 0 and a["eccetto"] == "non detto", a
    vicino(geo.lunga(a["linee"][0]), 740, 5); vicino(geo.lunga(b["linee"][0]), 740, 5)
    # da solo: fino all'incrocio, e solo nel suo verso; chi guarda di traverso non è di questa strada
    assert c["_segno"] == "solo" and c["verso"] == 1; vicino(geo.lunga(c["linee"][0]), 340, 5); assert d["linee"] == []
    # la rotta presa dalle pietre chilometriche è storta dove la strada curva (1521 a Jonava, 4509): sulla strada col suo numero vale il senso più vicino; di
    # traverso, tutti e due. Su una strada qualunque no, e mai la carreggiata opposta
    k = [colloca.Via(1, vie[0].nodi, vie[0].punti, {**vie[0].tag, "ref": "1521"}), *vie[1:]]
    for q, strada, nord in ((58, "1521", {True}), (122, "1521", {False}), (95, "1521", {True, False}), (58, None, set())):
        f = seg(200, q, tipo="camion", t=3.5, **({"strada": strada} if strada else {})); cartelli.stende([f], colloca.Rete(k), colloca.sigla)
        letti = {l[0][1] < l[-1][1] for l in f["linee"]} if f["verso"] >= 0 else {l[0][1] > l[-1][1] for l in f["linee"]}
        assert (letti and {True, False} if f["verso"] == 0 else letti) == nord, (q, strada, f)
    k = [colloca.Via(1, vie[0].nodi, vie[0].punti, {**vie[0].tag, "ref": "1521", "oneway": "yes"}), *vie[1:]]
    f = seg(30, 122, tipo="camion", t=3.5, strada="1521"); cartelli.stende([f], colloca.Rete(k), colloca.sigla); assert f["linee"] == [], f
    # un cartello subito prima dell'incrocio parla della strada dopo
    e = seg(385, 0, t=5.5); cartelli.stende([e], colloca.Rete(vie), colloca.sigla); assert geo.lunga(e["linee"][0]) > 100, e


    # un'altezza da sola vale nel punto, nei due versi; su una strada grande, o una lunghezza in un verso solo, non chiude
    h = {"id": "h", "fonte": "x", "punto": [9.00005, 46.0 + 100 * M], "rotta": 0, "tipo": "altezza", "m": 3.5, "eccetto": None, "verso": 0}
    for classe, tipo, verso, metri, chiude in (("tertiary", "altezza", 0, 40, True), ("primary", "altezza", 0, 40, False), ("tertiary", "lunghezza", 1, 300, True)):
        k = [colloca.Via(v.id, v.nodi, v.punti, {**v.tag, "highway": classe}) for v in vie]; f = {**h, "tipo": tipo}
        cartelli.stende([f], colloca.Rete(k), colloca.sigla); assert f["verso"] == verso, f; vicino(geo.lunga(f["linee"][0]), metri, 5)
        assert bool(colloca.etichette({}, f, f["verso"])) == chiude, (classe, tipo)
    # la E16 a Stalheim: due cartelli «10 m» ai capi della strada vecchia non chiudono la statale
    k = [colloca.Via(v.id, v.nodi, v.punti, {**v.tag, "highway": "trunk"}) for v in vie]
    f = [{**h, "tipo": "lunghezza", "m": 10.0, "rotta": None}, {**h, "id": "g", "tipo": "lunghezza", "m": 10.0, "rotta": None, "punto": [9.00005, 46.0 + 250 * M]}]
    cartelli.stende(f, colloca.Rete(k), colloca.sigla); assert not any(colloca.etichette({}, x, x["verso"]) for x in f), f


def prova_altro_senso():
    """DN14 a Sibiu, 28/12/2026: in centro la statale si divide in due vie a senso unico lontane 150 m, e il divieto sta su tutte e due."""
    sud = via(1, [(i, (9.0, 60.0 + i * 50 * M)) for i in range(5)], highway="primary", ref="DN14")
    est = via(2, [(4, (9.0, 60.0 + 200 * M))] + [(20 + i, (9.003, 60.0 + (250 + i * 50) * M)) for i in range(9)] + [(40, (9.0, 60.0 + 700 * M))], highway="primary", ref="DN14", oneway="yes")
    ovest = via(3, [(40, (9.0, 60.0 + 700 * M))] + [(60 - i, (8.997, 60.0 + (650 - i * 50) * M)) for i in range(9)] + [(4, (9.0, 60.0 + 200 * M))], highway="primary", ref="DN14", oneway="yes")
    nord = via(4, [(40, (9.0, 60.0 + 700 * M)), (41, (9.0, 60.0 + 900 * M))], highway="primary", ref="DN14")
    tutta = [(v, i, 1) for v in (sud, est, nord) for i in range(len(v.nodi) - 1)]
    f = lambda c, *v: {(x.id, i) for x, i, _ in colloca.altro_senso(c, list(v))}
    assert f(tutta, sud, est, ovest, nord) == {(3, i) for i in range(len(ovest.nodi) - 1)}
    assert f(tutta, sud, est, nord) == set() and f([(sud, 0, 1)], sud, est, ovest, nord) == set()      # senza l'altra via, o senza sensi unici
    assert f(tutta + [(ovest, i, -1) for i in range(len(ovest.nodi) - 1)], sud, est, ovest, nord) == set()   # già coperta
    # sulle due rive di un fiume, a 70 m, e unite solo da un'altra strada: vale per i divieti dati coi km, non per la linea di una fonte che dice il suo lato
    riva = lambda k, x, su: via(k, [(k * 100 + i, (x, 60.0 + (i if su else 10 - i) * 50 * M)) for i in range(11)], highway="primary", ref="DN14", oneway="yes")
    g = lambda **k: {v.id for v in (q[0] for q in colloca.Rete([riva(5, 9.0, False), riva(6, 9.00125, True), riva(7, 9.0025, True)]).copri({"tipo": "massa", "t": 3.5, "eccetto": "non detto", "strada": "DN14", "verso": 0, "linee": [[(9.0, 60.0 + 50 * M), (9.0, 60.0 + 450 * M)]], **k})[0])}
    assert g(_km=True) == {5, 6} and g() == {5}, (g(_km=True), g())
    # il divieto finisce o comincia a metà della via: il resto è libero, e l'altro senso non si tocca
    assert f([x for x in tutta if x[0] is sud or x[0] is est and x[1] < 5], sud, est, ovest, nord) == set()
    assert f([x for x in tutta if x[0] is nord or x[0] is est and x[1] > 5], sud, est, ovest, nord) == set()


def prova_altra_strada():
    """Norvegia, 28/12/2026: la linea di una stradina che corre accanto alla statale non deve finire sulla statale."""
    n = lambda base, x, da, a: [(base + i, (x, 60.0 + i * 50 * M)) for i in range(da, a + 1)]
    e39 = lambda **k: via(1, n(0, 9.0, 0, 20), highway="trunk", ref="E 39", **k)
    r = lambda **k: {"tipo": "lunghezza", "m": 12.4, "eccetto": None, "verso": 0, "linee": [[(9.0001, 60.0 + 100 * M), (9.0001, 60.0 + 400 * M)]], **k}
    su = lambda x, *v: {q[0].id for q in colloca.Rete(list(v)).copri(x)[0]}
    assert su(r(minore=True), e39()) == set() and su(r(strada="5402"), e39()) == set() and su(r(strada="E39"), e39()) == {1}
    assert su(r(minore=True, tipo="massa", t=32), e39()) == set() and su(r(strada="5402", tipo="massa", t=32), e39()) == set()
    # senza nome: sulla statale resta solo se corre per la maggior parte su quella
    lato = via(2, [(7, (9.0, 60.0 + 350 * M)), (901, (9.0, 60.0 + 351 * M)), (900, (9.006, 60.0 + 900 * M))], highway="unclassified")
    assert su(r(), e39()) == {1}      # una strada senza nome che corre tutta sulla statale è la statale
    y = r(linee=[[(9.0, 60.0 + 300 * M), (9.0, 60.0 + 350 * M), (9.006, 60.0 + 900 * M)]]); assert su(y, e39(), lato) == {2}, su(y, e39(), lato)
    # Felbertauernstraße: OSM la tiene in tante vie senza numero, e nessuna da sola fa la metà della linea. A Wels e Linz l'elenco ne nomina parecchie insieme
    pezzi = [via(10 + k, n(0, 9.0, 0, 20)[k * 4:k * 4 + 5], name="Felbertauernstraße") for k in range(5)]
    y = r(tipo="massa", t=7.5, eccetto="destinazione", verso=1, linee=[[(9.0, 60.0), (9.0, 60.0 + 1000 * M)]])
    assert su(y, *pezzi) == {10, 11, 12, 13, 14} and su({**y, "tipo": "lunghezza"}, *pezzi) == {10, 11, 12, 13, 14}
    citta = [via(20 + k, n(0, 9.0, 0, 20)[k * 5:k * 5 + 6], name=f"Straße {k}") for k in range(4)]; assert su(y, *citta) == {20, 21, 22, 23} and su({**y, "tipo": "lunghezza"}, *citta) == set()
    # e una strada scartata non conta come collocata
    assert colloca.Rete(citta).copri({**y, "tipo": "lunghezza"})[1] == 0 and round(colloca.Rete(citta).copri(y)[1]) == 1000
    # Varna: il sottopasso di 50 m, quasi parallelo, non chiude l'A22
    a22 = via(3, n(0, 9.0, 0, 20)[::8], highway="motorway", ref="A22", oneway="yes")
    for t in ({"tipo": "altezza", "m": 3.4}, {"tipo": "massa", "t": 20}): assert su(r(linee=[[(9.0, 60.0 + 100 * M), (9.00025, 60.0 + 150 * M)]], **t), a22) == set()
    ss = via(4, n(0, 9.0, 0, 20)[::8], highway="primary", ref="SS12")
    assert su(r(tipo="altezza", m=3.4, linee=[[(9.0, 60.0 + 100 * M), (9.0, 60.0 + 150 * M)]]), ss) == set() and su(r(linee=[[(9.0, 60.0), (9.0, 60.0 + 390 * M)]]), ss) == {4}
    assert su(r(strada="SS12", tipo="altezza", m=3.4, linee=[[(9.0, 60.0 + 100 * M), (9.0, 60.0 + 150 * M)]]), ss) == {4}
    rif = lambda f, a, b, arm=False: {"kortform": f, "strekning": {"arm": arm, "fra_meter": a, "til_meter": b}}
    assert aperti.nvdb_strada([rif("EV39 S1D1 m0-900", 0, 900)]) == ("E39", False) and aperti.nvdb_strada([rif("FV5402 S1D1", 0, 9)]) == ("5402", False)
    assert aperti.nvdb_strada([rif("EV16 S14D50 m0-5", 0, 5), rif("EV16 S14D50 m5-1926", 5, 1926, True)]) == (None, True)
    assert aperti.nvdb_strada([rif("EV6 S116D1 m4139 KD1 m66", 0, 0)]) == (None, True)
    c = dict(r(tipo="altezza", m=3.9, linee=[[(9.0, 60.0 + 100 * M), (9.0, 60.0 + 140 * M)]]), punto=[9.0, 60.0 + 100 * M])
    assert su(c, e39()) == set() and su({**c, "_verifica": True}, e39()) == {1} and su({**c, "tipo": "camion", "t": 3.5}, e39()) == {1}
    assert aperti.nvdb_strada([rif("KV6000 S1D1", 0, 123)]) == (None, True) and aperti.nvdb_strada([]) == (None, False)


def prova_corsie():
    """Ungheria, 28/12/2026: ai valichi il cartello delle corsie per le auto non chiude la strada ai camion."""
    n = [(i, (17.0 + i * 200 * M, 47.0)) for i in range(60)]; fine = [n[-1][1]]
    r = {"fonte": "kozut", "tipo": "camion", "t": None, "eccetto": None, "solo_camion": False}
    m1, s4 = via(1, n, highway="motorway", ref="M1"), via(2, n, highway="primary", ref="4")
    assert colloca.corsie(r, m1, 50, fine) == colloca.corsie(r, m1, 0, fine) == "via"
    assert colloca.corsie(r, s4, 50, fine) == "forse" and colloca.corsie(r, s4, 0, fine) is None
    assert colloca.corsie({**r, "tipo": "massa", "t": 7.5, "solo_camion": True}, m1, 50, fine) == "via"
    # un limite di peso di un ponte vale per tutti i veicoli, e resta; e così ciò che ha una deroga scritta o viene da un'ordinanza
    assert colloca.corsie({**r, "tipo": "massa", "t": 7.5}, s4, 50, fine) is None and colloca.corsie({**r, "eccetto": "destinazione"}, s4, 50, fine) is None
    assert colloca.corsie({**r, "fonte": "anas"}, m1, 50, fine) is None
    # il numero di uno svincolo non è l'autostrada
    q = {"tipo": "massa", "t": 7.5, "eccetto": None, "verso": 0, "strada": "10447", "linee": [[n[10][1], n[14][1]]]}
    assert colloca.Rete([m1]).copri(q)[0] == [] and colloca.Rete([m1]).copri({**q, "strada": "M1"})[0]


def prova_aperti():
    assert aperti.cifra("+3.,5t") == 3.0 or aperti.cifra("3,5t") == 3.5; assert aperti.cifra("Onleesbaar") is None
    assert aperti.limite("massa", 44) is None and aperti.limite("altezza", 4.5) is None and aperti.limite("asse", 8) == {"tipo": "asse", "t": 8}
    assert aperti.wkt("LINESTRING Z (61.0 7.5 37.9,61.1 7.6 37.8)") == [[[7.5, 61.0], [7.6, 61.1]]]
    x, y = geo.LAMBERT_BELGA(635568.731, 707545.458); vicino(x, 4.1625, .0002); vicino(y, 51.1777, .0002)
    # DiaLog: «≤ 7,5 t» è il cartello, cioè vietato sopra; le consegne sono «cityLogistics» negato
    g = '{&quot;type&quot;:&quot;LineString&quot;,&quot;coordinates&quot;:[[2.38,48.39],[2.39,48.39]]}'
    t = ('<trafficRegulationOrder id="o1" version="1"><com:value>Rue X</com:value><trafficRegulation><accessRestrictionType>noEntry</accessRestrictionType>'
         f'<conditions><dx:geoJsonGeometry>{g}</dx:geoJsonGeometry></conditions><conditions><negate>false</negate><com:vehicleType>heavyGoodsVehicle</com:vehicleType>'
         '<com:grossVehicleWeight>7.5</com:grossVehicleWeight></conditions><conditions><negate>true</negate><com:vehicleUsage>cityLogistics</com:vehicleUsage></conditions>'
         '</trafficRegulation></trafficRegulationOrder>')
    (r,), _ = aperti.dialog(t); assert (r["t"], r["eccetto"], r["solo_camion"]) == (7.5, "destinazione", True), r
    t = ('<bloque id="a" titulo="ANEXO VII"><tr><td>N-340</td><td>957</td><td>Salida 278</td><td>997</td><td>Salida</td><td>MMA &gt; 7.5 t</td></tr>'
         '<tr><td>N-124(*)</td><td>45,99</td><td>x</td><td>39</td><td>y</td><td>4 o más ejes</td></tr></bloque>')
    r, _ = aperti.boe_tabelle(t); assert [(x["strada"], x["km"], x["t"]) for x in r] == [("N340", [957.0, 997.0], 7.5), ("N124", [39.0, 45.99], 26)], r
    r, _ = aperti.boe_catalogna("<p>8.1 Los vehículos de más de 26 toneladas</p><p>– N-340 del PK 1 058,4 en Alcanar hasta el PK 1 122,0 en X.</p><p>8.2 Están exentos</p><p>– N-2 del PK 1,0 hasta el PK 2,0</p>")
    assert [(x["strada"], x["km"], x["t"]) for x in r] == [("N340", [1058.4, 1122.0], 26)], r
    x = lambda d, t, i: f"<item><identificador>BOE-A-{i}</identificador><departamento codigo='1'>{d}</departamento><titulo>{t}</titulo></item>"
    t = x("Comunidad Foral de Navarra", "Resolución … durante el año 2027", "2027-9") + x("Ministerio del Interior", "Corrección de errores", "2027-8") + x("Ministerio del Interior", "medidas de tráfico durante el año 2027", "2027-7") + x("Ministerio del Interior", "medidas durante el año 2026", "2026-1")
    assert aperti.boe_atti(t) == {"navarra": "BOE-A-2027-9", "dgt": "BOE-A-2027-7"}
    # una tessera con una linea: mosse a zigzag, da (0,0) a (4096,4096)
    zz = lambda *k: bytes(b for x in k for b in ([x] if x < 128 else [x & 127 | 128, x >> 7] if x < 16384 else [x & 127 | 128, x >> 7 & 127 | 128, x >> 14]))
    campo = lambda k, b: zz(k << 3 | 2, len(b)) + b
    o = campo(2, zz(0, 0)) + zz(3 << 3, 2) + campo(4, zz(9, 0, 0, 10, 8192, 8192)); s = campo(1, b"x") + campo(2, o) + campo(3, b"id") + campo(4, zz(5 << 3, 7)) + zz(5 << 3, 4096)
    (tipo, p, l), = aperti.tessera(campo(3, s), 1, 1, 0); assert tipo == 2 and p == {"id": 7} and l[0][0] == [0.0, 85.051129] and l[0][1] == [180.0, 0.0], l


def prova_eccezioni():
    e = lambda testo, ecc, **k: colloca.eccezioni({"testo": testo, "eccetto": ecc, **k})
    assert e("Ord. 1278 eccetto carico e scarico e autorizzati", "destinazione") == ["carico", "autorizzati"]
    assert e("AT5_JO_36_01_1 JO - L269 ausgenommen Anrainerverkehr: Mitterberghütten", "destinazione") == ["residenti"]
    assert e("JO - B159 ausgenommen Ziel- und Quellverkehr: Gem: Bischofshofen", "destinazione") == ["locale"] == e("Kivéve Célforgalom", "destinazione") == e("", "destinazione")
    assert e("kivéve árúszállítás", "destinazione") == ["consegne"] == e("Unntatt varetransport", "destinazione") and e("KIVÉVE ENGEDÉLLYEL, AUTÓBUSZ, MG. JÁRMŰVEK", "autorizzati") == ["autorizzati", "autobus", "agricoli"]
    # «vietato agli autobus» non è un'eccezione; senza parole della fonte non se ne inventano, e «non detto» resta non detto
    assert e("kivéve mezőgazdasági vontató", None) == ["agricoli"] and e("Forbudt for buss", None) == [] == e("Ordinanza 351/2021/AN", None) and e("2908 Pakruojis", "non detto") == ["nd"]
    assert e("Musterstraße", "non detto", chi=["autobus"]) == ["autobus"]
    c = {}; f = lambda **k: colloca.scrivi_eccezioni(c, {"tipo": "massa", "t": 7.5, "testo": "", "eccetto": "destinazione", **k})
    f(testo="eccetto carico e scarico"); f(testo="eccetto residenti"); f(t=3.5, tipo="camion", eccetto="non detto"); f(tipo="altezza"); f(t=26, eccetto=None)
    assert c == {"nm:except": "7.5 carico|0 nd"}, c
    # un divieto di un senso solo dice le sue eccezioni solo lì, e non ripete quella che vale già nei due sensi
    g = lambda verso, **k: colloca.scrivi_eccezioni(c, {"tipo": "massa", "t": 7.5, "testo": "", "eccetto": "destinazione", **k}, verso)
    g(1, testo="eccetto residenti"); g(1, t=18, testo="eccetto residenti"); g(-1, t=18, testo="eccetto consegne"); g(-1, t=18, testo="eccetto residenti")
    assert c == {"nm:except": "7.5 carico|0 nd", "nm:except:forward": "18 residenti", "nm:except:backward": "18 consegne"}, c
    colloca.ripiega_eccezioni(c); assert c == {"nm:except": "7.5 carico|0 nd", "nm:except:forward": "18 residenti", "nm:except:backward": "18 consegne"}, c
    c = {"nm:except:forward": "7.5 locale|18 residenti", "nm:except:backward": "7.5 locale"}; colloca.ripiega_eccezioni(c); assert c == {"nm:except": "7.5 locale", "nm:except:forward": "18 residenti"}, c
    c = {"nm:except": "7.5 locale", "nm:except:forward": "7.5 locale", "nm:except:backward": "7.5 locale"}; colloca.ripiega_eccezioni(c); assert c == {"nm:except": "7.5 locale"}, c
    c = {"hgv": "no"}; colloca.ripiega_eccezioni(c); assert c == {"hgv": "no"}


def prova_rammenda():
    """Bischofshofen, 28/12/2026: la B159 è hgv=no, la deroga ufficiale lasciava fuori segmenti di pochi metri e chi consegnava restava chiuso fuori."""
    n = lambda da, a, passo=20: [(i, (13.2, 47.4 + i * passo * M)) for i in range(da, a + 1)]; r = {"tipo": "massa", "t": 7.5, "eccetto": "destinazione", "verso": 0, "testo": ""}
    b, nome, altra = via(1, n(0, 30), ref="B159", hgv="no"), via(2, n(30, 32), ref="B159", hgv="no"), via(3, [(5, (13.2, 47.4 + 100 * M)), (900, (13.201, 47.4 + 100 * M))], name="Feldgasse", hgv="no")
    vie = [b, nome, altra]
    def f(si, duri=(), vv=vie):
        q = [(v.id, i, s) for v, i, _, s in colloca.rammenda(vv, [(v, i, r, 0) for v, i in si], {(a, i, s) for a, i in duri for s in (1, -1)})]
        assert len(set(q)) == len(q) and {(a, i) for a, i, s in q if s == 1} == {(a, i) for a, i, s in q if s == -1}; return {x[:2] for x in q}
    tutti = [(b, i) for i in range(30)]
    assert f([x for x in tutti if x[1] not in (5, 6, 20)]) == {(1, 5), (1, 6), (1, 20), (2, 0), (2, 1)}                    # i buchi, e i 40 m in fondo; non la via di lato
    assert f([x for x in tutti if not 5 <= x[1] < 20]) == {(2, 0), (2, 1)}                                                  # 300 m senza deroga: non è un buco
    assert f([x for x in tutti if x[1] != 5], duri={(1, 5)}) == {(2, 0), (2, 1)}                                            # lì un altro divieto ufficiale non ha deroghe
    lunga = via(4, [(30, (13.2, 47.4 + 600 * M)), (950, (13.2, 47.4 + 700 * M))], ref="B159", hgv="no"); assert f(tutti, vv=[b, lunga]) == set()
    aperta = via(5, n(30, 31), ref="B159"); assert f(tutti, vv=[b, aperta]) == set() and f([]) == set()


def prova_rammenda_senso():
    """Salisburgo scrive ogni senso in una riga sua, e le due non cadono sugli stessi segmenti: sulla B159 e sulla L241 restavano chiusi 3 metri (30/12/2026)."""
    n = lambda da, a, passo=20: [(i, (13.2, 47.4 + i * passo * M)) for i in range(da, a + 1)]; r = {"tipo": "massa", "t": 7.5, "eccetto": "destinazione", "testo": ""}
    # la seconda strada è disegnata al contrario: di là il senso della riga è l'altro
    a, b = via(1, n(0, 10), ref="B159", hgv="no"), via(2, n(10, 20)[::-1], ref="B159", hgv="no"); q = lambda si, duri=(), vv=(a, b): sorted((v.id, i, s) for v, i, _, s in colloca.rammenda(vv, [(v, i, r, s) for v, i, s in si], set(duri)))
    nord = [(a, i, 1) for i in range(10)] + [(b, i, -1) for i in range(10)]; sud = [(v, i, -s) for v, i, s in nord]
    assert q(nord) == [] == q(nord + sud)
    assert q([x for x in nord if x[:2] not in ((a, 9), (b, 9))]) == [(1, 9, 1), (2, 9, -1)]                                   # il buco a cavallo, solo verso nord
    assert q([x for x in nord if x[:2] != (a, 4)] + [x for x in sud if x[:2] != (b, 3)]) == [(1, 4, 1), (2, 3, 1)]
    assert q([x for x in nord if x[:2] != (a, 4)] + sud, duri={(1, 4, 1)}) == [] and q([x for x in nord if x[:2] != (a, 4)] + sud, duri={(1, 4, -1)}) == [(1, 4, 1)]
    assert q([x for x in nord if not 2 <= x[1] < 9 or x[0] is b]) == [(1, i, 1) for i in range(2, 9)]                          # 140 m fra due pezzi: un buco
    assert q([(a, i, 1) for i in range(4)] + [(b, i, 1) for i in range(5, 10)]) == []                                      # uno va a nord e l'altro a sud: non è un buco fra i due
    # in fondo solo 60 m (53 sulla L247 a Thumersbach), e un senso unico nel suo senso
    assert q([(a, i, 1) for i in range(8)], vv=(a,)) == [(1, 8, 1), (1, 9, 1)] and q([(a, i, 1) for i in range(6)], vv=(a,)) == []
    u = via(3, n(10, 12), ref="B159", hgv="no", oneway="yes"); g = via(4, n(10, 12)[::-1], ref="B159", hgv="no", oneway="yes")
    assert q([(a, i, 1) for i in range(10)], vv=(a, u)) == [(3, 0, 1), (3, 1, 1)] and q([(a, i, 1) for i in range(10)], vv=(a, g)) == []
    # dove le carreggiate si uniscono non si torna indietro: chi va a nord ha la deroga, la carreggiata accanto va a sud e no (B16 a Klingenbach, 30/12/2026)
    y = lambda i, k: (i, (13.2001, 47.4 + k * 20 * M)); u = via(3, [n(10, 10)[0], y(50, 9), y(51, 8)], ref="B159", hgv="no", oneway="yes"); g = via(4, [n(10, 10)[0], y(52, 11), y(53, 12)], ref="B159", hgv="no", oneway="yes")
    assert q([(a, i, 1) for i in range(10)], vv=(a, u)) == [] and q([(a, i, 1) for i in range(10)], vv=(a, g)) == [(4, 0, 1), (4, 1, 1)]
    # nell'altro senso la deroga c'è già, pezzo per pezzo: non ferma chi ricuce questo
    assert q(nord + [x for x in sud if x[0] is b or x[1] < 4]) == [(1, i, -1) for i in range(4, 10)]
    # un incrocio di Bischofshofen: chi viene dalla via di lato (nodo 21) e va a sud passa su due pezzetti che prendono la deroga l'uno dall'altro
    x = lambda i, *p: (i, (13.2 + p[0] * M, 47.4 + p[1] * M)); s1, n1, s2, n2 = x(20, 30, 0), x(22, 30, 24), x(23, 15, 0), x(24, 15, 24); su = dict(ref="B159", hgv="no", oneway="yes")
    vv = (via(5, [x(30, 30, -50), s1], **su), via(6, [n1, x(31, 30, 70)], **su), via(7, [x(32, 15, 70), n2], **su), via(8, [s2, x(33, 15, -50)], **su), via(9, [s1, x(21, 30, 7)], ref="B159", hgv="no"), via(10, [x(21, 30, 7), n1], ref="B159", hgv="no"),
          via(11, [n1, n2], ref="B159", hgv="no"), via(12, [n2, s2], ref="B159", hgv="no"), via(13, [s2, s1], ref="B159", hgv="no"))
    assert {k[0]: k[2] for k in q([(v, 0, 0) for v in vv[:4]], vv=vv) if k[2] == -1}.keys() == {9, 10, 11, 12, 13} and len(q([(v, 0, 0) for v in vv[:4]], vv=vv)) == 10
    lunga = via(14, n(0, 60), ref="B159", hgv="no"); assert q([(lunga, i, 1) for i in range(10)], vv=(lunga,)) == []                # una coda lunga resta fuori tutta, a ogni giro
    # le etichette: nei due sensi senza senso, in uno solo col suo
    d = lambda si, duri=(), vv=(a, b): {(v.id, i): e for v, i, e in colloca.deroghe(vv, [(v, i, r, s) for v, i, s in si], set(duri))}
    e = d(nord + [x for x in sud if x[:2] != (a, 4)]); assert len(e) == 20 and set(map(str, e.values())) == {"{'hgv:conditional': 'yes @ destination'}"}, e
    e = d(nord); assert e[1, 0] == {"hgv:forward:conditional": "yes @ destination"} and e[2, 0] == {"hgv:backward:conditional": "yes @ destination"}
    e = d(nord + sud, duri={(1, 0, -1)}); assert e[1, 0] == {"hgv:forward:conditional": "yes @ destination"} and e[1, 1] == {"hgv:conditional": "yes @ destination"}
    assert d([(u, 0, 0)], vv=(u,)) == {(3, 0): {"hgv:conditional": "yes @ destination"}, (3, 1): {"hgv:conditional": "yes @ destination"}}


def prova_ripiega_limiti():
    """Lo stesso limite nei due sensi si scrive una volta sola: un motore di prima di uno scritto per senso non legge la deroga."""
    d = "none @ destination"; k = "maxweightrating:hgv"
    def f(c, **tag): c = dict(c); colloca.ripiega_limiti({x.replace("__", ":"): v for x, v in tag.items()}, c); return c
    due = {k + ":forward": "7.5", k + ":forward:conditional": d, k + ":backward": "7.5", k + ":backward:conditional": d}
    assert f(due) == {k: "7.5", k + ":conditional": d} == f(due, maxweight="12") and f({"maxheight:forward": "3.5", "maxheight:backward": "3.5"}) == {"maxheight": "3.5"}
    for c in ({**due, k + ":backward": "3.5"}, {x: v for x, v in due.items() if x != k + ":backward:conditional"}, {k + ":forward": "7.5"}, {"nm:except:forward": "0 nd", "nm:except:backward": "0 nd"}): assert f(c) == c
    # la mappa ha già qualcosa di suo per un senso, o a certe ore
    assert f(due, maxweightrating__hgv__forward="12") == due == f(due, maxweightrating__hgv__conditional="none @ (22:00-06:00)")


def prova_zone():
    """La Felbertauernstraße lascia passare chi carica o scarica in Austria: da Lienz a Mittersill il 40 t girava per 239 km (28/12/2026)."""
    e = lambda tag, *v: colloca.etichetta_zone(tag, list(v)); zell = {"Z": ["AT-506"], "Q": ["AT-506"]}; z = lambda verso, t, zona, g="a": (verso, t, g if zona else "", zona)
    assert e({}, z(1, 7.5, zell)) == "1 7.5 ZQ:AT-506"
    assert e({}, z(0, 7.5, None)) is None and e({"maxweight": "3.5"}, z(0, 7.5, None)) is None                                 # senza zone niente etichetta
    assert e({}, z(1, 7.5, zell), z(0, 3.5, None)) == "0 3.5 -|1 7.5 ZQ:AT-506"                                                # due divieti: valgono tutti e due
    assert e({}, z(1, 7.5, {"Z": ["AT-70917"]}), z(1, 7.5, {"Q": ["AT-70917"]})) == "1 7.5 ZQ:AT-70917"                       # lo stesso scritto due volte
    assert e({}, z(1, 7.5, {"Z": ["AT-1"]}), z(1, 7.5, {"Q": ["AT-2"]})) == "1 7.5 Z:AT-1/Q:AT-2"
    assert e({}, z(1, 7.5, {"Z": ["AT-1"]}), z(1, 7.5, {"Z": ["AT-2"]}, "b")) == "1 7.5 Z:AT-1|1 7.5 Z:AT-2"                  # due divieti diversi: non si sommano
    due = z(1, 7.5, zell), z(-1, 7.5, zell)
    assert e({"maxweightrating:hgv": "7.5"}, *due) == e({}, *due) == "0 7.5 ZQ:AT-506"                        # il limite della mappa è questo
    assert e({"maxweight": "12"}, *due) == "0 12 -|0 7.5 ZQ:AT-506"                                          # questo è un altro: un ponte
    assert e({"maxweight": "7.5"}, due[0]) == "-1 7.5 -|1 7.5 ZQ:AT-506" and e({"hgv": "no"}, due[0]) == "-1 0 -|1 7.5 ZQ:AT-506"
    assert e({"hgv": "destination"}, *due) == e({}, *due) and e({"maxweight:backward": "3.5"}, *due).startswith("-1 3.5 -|")
    # la stessa deroga in righe di versi diversi: B171 a Wörgl, chi parte in una riga da due sensi, chi arriva in due da uno (29/12/2026)
    q, a = {"Q": ["AT-70530"]}, {"Z": ["AT-70530"]}
    assert e({}, z(0, 7.5, q), z(1, 7.5, a), z(-1, 7.5, a)) == e({}, z(1, 7.5, a), z(-1, 7.5, a), z(1, 7.5, q), z(-1, 7.5, q), z(0, 7.5, q)) == "0 7.5 ZQ:AT-70530"
    assert e({}, z(0, 7.5, q), z(1, 7.5, a)) == "-1 7.5 Q:AT-70530|1 7.5 ZQ:AT-70530"
    assert e({}, z(0, 7.5, q), z(1, 7.5, a, "b")) == "0 7.5 Q:AT-70530|1 7.5 Z:AT-70530"
    v = via(1, [(0, (13, 47)), (1, (13.01, 47))], ref="B108"); r = {"tipo": "massa", "t": 7.5, "eccetto": "destinazione", "zona": zell, "gruppo": "a"}
    for q in (r, {**r, "orari": "22:00-05:00"}, {**r, "_verifica": True}, {**r, "tipo": "altezza"}, {**r, "eccetto": "non detto"}): colloca.segna_zona(v, 0, q, 1)
    assert v.zone == {0: [(1, 7.5, "a", zell), (1, 7.5, "", None)]}                                                           # solo i divieti di peso; senza deroga certa, senza zona

    dati = raccogli.at_zone(); f = lambda t: zone.zona(dati, t); usate = {c for d in ("testi", "inizi") for x in dati[d].values() for y in x.values() for c in y}
    assert usate == set(dati["zone"]) | {zone.RESTO} and all(re.fullmatch(r"AT(-\d(\d\d(\d\d)?)?)?|DE-09\d{3}(\d{3})?", c) for c in usate - {zone.RESTO})
    assert all(a[0] == a[-1] and len(a) > 3 for x in dati["zone"].values() for p in x["poligoni"] for a in p)
    def dentro(c, x, y):
        n = False
        for a in (a for p in dati["zone"][c]["poligoni"] for a in p):
            for (x1, y1), (x2, y2) in zip(a, a[1:]): n ^= (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1)
        return n
    assert dentro("AT-506", 12.482, 47.281) and not dentro("AT-506", 12.769, 46.829) and dentro("AT-707", 12.769, 46.829)       # Mittersill, Lienz
    assert dentro("AT-50404", 13.2196, 47.4165) and dentro("AT-5", 13.044, 47.8)
    # l'elenco del Land Salisburgo del 28/07/2026: chi passa sta nel testo intero dell'ordinanza, non nell'abbreviazione del GIP
    posti = {"Lienz": (12.769, 46.829), "Kitzbühel": (12.39, 47.446), "Villaco": (13.85, 46.61), "Vienna": (16.37, 48.21), "Simbach": (13.02, 48.265), "Freilassing": (12.98, 47.84), "Traunstein": (12.64, 47.87),
             "Monaco": (11.576, 48.137), "Rosenheim": (12.13, 47.856), "Passau": (13.46, 48.57), "Burghausen": (12.83, 48.17), "Brunico": (11.94, 46.796), "Verona": (10.99, 45.44)}
    austria = {"Lienz", "Kitzbühel", "Villaco", "Vienna"}
    for inizio, passa in (("ZE - B161", austria | {"Freilassing", "Traunstein"}), ("ZE - B165", austria | {"Freilassing", "Traunstein"}), ("ZE - B311", austria | {"Freilassing", "Traunstein"}),
                          ("ZE - Felbertauernstraße", austria | {"Freilassing", "Traunstein"}), ("ZE - B178", {"Lienz", "Kitzbühel", "Freilassing", "Traunstein"}),
                          ("SL - B1 ausgenommen Ziel- und Quellverkehr: Land", {"Simbach"}), ("SL - B147", {"Simbach"}), ("SL - B156", {"Simbach"}), ("SL - L101", {"Simbach"})):
        x, = [x for t, x in dati["testi"].items() if t.startswith(inizio)]
        assert x["Z"] == x["Q"] and {n for n, p in posti.items() if any(dentro(c, *p) for c in x["Z"])} == passa, inizio
    assert f("KB LKW Ausnahme Bezirke Kitzbühel und div. Gemeinden in Kufstein Zielverkehr") == {"Z": ["?", "AT-704"]}
    # dove il testo ne esenta altre che non abbiamo c'è scritto: il motore non può dire che gli altri sono di transito per certo
    for d, T in (("testi", zone.GIP | zone.SALISBURGO), ("inizi", zone.OOE)):
        for t, (_, x) in T.items(): assert all(("?" in c) == (zone.RESTO in x) for c in dati[d][zone.spazi(t)].values()), t
    resto = {t for d in ("testi", "inizi") for t, x in dati[d].items() if any("?" in c for c in x.values())}
    assert all(t in resto for t in [*dati["testi"], *dati["inizi"]] if re.search(r"\bdiv\b|\.\.\.|,$|Sopron|Pellendorf|Irnding|Bezirk Bruck,|Gem\. Berg|B159: |Schärding", t)) and len(resto) == 14, len(resto)
    assert {zone.gruppo(t) for t in zone.GIP if "Wattens" in t} == {"il wattens"}
    assert colloca.codici_zone("0 7.5 Z:?,AT-704/Q:AT-5") == {"AT-704", "AT-5"}
    b156 = f("B156_1" + zone.DURCH); assert {"AT-404", "AT-5"} < set(b156["Z"]) and len(b156["Q"]) == 10 and "AT-412" not in b156["Z"]          # l'ordinanza di Braunau
    # quello che restringe o non nomina non dà zone
    for t in ("KB LKW Ausnahme div. Bezirke Zielverkehr", "BL LKW Ausnahme südlich B10 Zielverkehr", "MD LKW Ausnahme Guntramsdorf", "JO - B159 ausgenommen Ziel- und Quellverkehr: Gemeinde: Werfen (Ortsteile: Sulzau, Tenneck, Imlau, Werfen)",
              "SV - B94 ausgenommen Zielverkehr: Gem: insgesamt 18 Gemeinden entlang der B94", "BN LKW Ausnahme Zielverkehr Alland,Baden und Heiligenkreuz zeitl. Beschränkung", "", None): assert f(t) is None, t
    assert not any(re.search(r"\bdiv\b|lich (?:der|von|b)|entlang|ortsteil|zeitl|\bkg\b", t.lower()) for t, x in dati["testi"].items() if "div. Gemeinden" not in t)


def prova_sbg():
    """I divieti che il GIP non ha, dall'elenco del Land Salisburgo, ognuno col peso, il senso, chi passa lo stesso e la zona dell'ordinanza."""
    r = {x["id"]: x for x in raccogli.austria_sbg()[0]}; zone_ = raccogli.at_zone()["zone"]
    # (tonnellate, senso, eccetto, peso della carta di circolazione e non quello vero, solo chi è fuori dalla zona, zone); un senso solo ce l'ha la L227, verso la B158
    D = "destinazione"; AT = ["AT"]
    assert {k[4:]: (x.get("t"), x["verso"], x["eccetto"], x.get("solo_camion", False), x.get("solo_zona", False), (x.get("zona") or {}).get("Z") if x.get("solo_zona") else bool(x.get("zona"))) for k, x in r.items()} == {
        "L102": (7.5, 0, D, True, False, True), "L242": (7.5, 0, D, True, False, True), "B159": (3.5, 0, D, True, False, True), "B320 ovest": (3.5, 0, D, True, True, AT), "B320 est": (3.5, 0, D, True, True, AT),
        "B158": (3.5, 0, D, True, True, AT), "L227": (3.5, -1, D, True, True, AT), "B99 Katschberg": (None, 0, D, False, False, False), "L225": (16, 0, D, True, False, False), "L247": (3.5, 0, D, True, False, False),
        "L267": (26, 0, None, False, False, False), "B1 confine": (3.5, 0, None, True, False, False), "B96 notte": (None, 0, None, False, False, False),
        "L237 Glanegg tolto": (None, 0, D, False, False, False), "L237 Großgmain tolto": (None, 0, D, False, False, False), "L217 tolto": (None, 0, D, False, False, False), "L237 Kellerstraße tolto": (None, 0, D, False, False, False), "L237 zona": (25, 0, None, False, False, False),
        "L237": (7.5, 0, None, False, False, False), "L217": (7.5, 0, None, False, False, False), "L269": (None, 0, D, False, False, False), "L269 Zimmerbergsiedlung": (None, 1, D, False, False, False)}
    assert {k[4:]: (x["togli"]["maxweight"], x["attesi"]) for k, x in r.items() if x["tipo"] == "smentito"} == {"L237 Glanegg tolto": ("7.5", 1151), "L237 Großgmain tolto": ("7.5", 1703), "L237 Kellerstraße tolto": ("25", 64), "L217 tolto": ("7.5", 392)}
    assert not any("togli" in x for x in r.values() if x["tipo"] != "smentito")
    # dove il 7,5 t della mappa non c'è ancora, un ponte che lo prendesse domani sarebbe vero: la riga comincia dove comincia l'errore
    assert min(p[0] for l in r["sbg:L237 Glanegg tolto"]["linee"] for p in l) > 12.979 and max(p[0] for l in r["sbg:L237 Glanegg tolto"]["linee"] for p in l) < 12.992
    assert all(x["zona"]["Z"] == x["zona"]["Q"] for x in r.values() if x.get("zona"))
    assert r["sbg:B159"]["zona"]["Z"] == ["?", "AT-50204", "AT-50207", "AT-50211"] and r["sbg:B320 est"]["zona"]["Z"] == ["AT"] and all(c in zone_ or c == zone.RESTO for x in r.values() if x.get("zona") for c in x["zona"]["Z"])
    assert {"AT-5", "AT-404", "AT-412", "AT-417"} < set(r["sbg:L102"]["zona"]["Z"]) and sum(c.startswith("DE-") for c in r["sbg:L102"]["zona"]["Z"]) == 8 and r["sbg:L102"]["zona"] == r["sbg:L242"]["zona"]
    for x in (x for x in r.values() if "km" in x): assert abs(geo.lunga(x["linee"][0]) / 1000 - x["km"][1] + x["km"][0] - (1.4 if x["id"] == "sbg:B96 notte" else 0)) < .2, x["id"]
    # la L227 è vietata andando verso la B158, che è a sud: contro il verso della linea, che va coi km. Tutte le sue linee, anche il ramo a senso unico
    assert all(l[0][1] < l[-1][1] and l[0][1] < 47.7953 for l in r["sbg:L227"]["linee"]) and len(r["sbg:L227"]["linee"]) == 2
    # dove cominciano e dove finiscono: Hof e Strobl, il passo del Katschberg, il confine di Bad Reichenhall
    capi = lambda k: [tuple(round(c, 3) for c in r["sbg:" + k]["linee"][0][i]) for i in (0, -1)]
    assert {k: capi(k) for k in ("B158", "B99 Katschberg", "L225", "L247", "L267", "B1 confine", "B96 notte", "L237 zona", "L237", "L237 Großgmain tolto", "L237 Glanegg tolto", "L237 Kellerstraße tolto", "L217", "L269", "L269 Zimmerbergsiedlung")} == {
        "L237 Glanegg tolto": [(12.991, 47.742), (12.98, 47.737)], "L237 Kellerstraße tolto": [(13.031, 47.743), (13.03, 47.744)], "L269 Zimmerbergsiedlung": [(13.214, 47.402), (13.214, 47.402)],
        "L237 zona": [(13.03, 47.744), (12.98, 47.737)], "L237": [(12.98, 47.737), (12.95, 47.736)], "L237 Großgmain tolto": [(12.95, 47.736), (12.936, 47.747)], "L217": [(13.406, 47.798), (13.448, 47.803)],
        "L269": [(13.223, 47.396), (13.217, 47.394)],
        "B158": [(13.203, 47.82), (13.547, 47.711)], "B99 Katschberg": [(13.64, 47.095), (13.616, 47.059)],
        "L225": [(13.816, 47.077), (13.692, 47.091)], "L247": [(12.812, 47.290), (12.798, 47.340)], "L267": [(13.723, 47.081), (13.772, 46.977)], "B1 confine": [(12.943, 47.771), (12.942, 47.771)], "B96 notte": [(13.797, 47.134), (13.679, 47.093)]}
    # che cosa ne esce sulla mappa: 26 t sono il peso vero, 16 il massimo ammesso dei camion, la L267 e la B1 non hanno deroghe, di notte non si chiude ma si dice, e l'app nomina chi passa
    def fuori(k):
        c = colloca.etichette({}, r["sbg:" + k], 0); colloca.scrivi_eccezioni(c, r["sbg:" + k]); return c
    assert fuori("L225") == {"maxweightrating:hgv": "16", "maxweightrating:hgv:conditional": "none @ destination", "nm:except": "16 consegne,locale"} and fuori("L267") == {"maxweight": "26"}
    assert fuori("L247") == {"maxweightrating:hgv": "3.5", "maxweightrating:hgv:conditional": "none @ destination", "nm:except": "3.5 consegne,residenti"} and fuori("B99 Katschberg") == {"hgv": "destination", "nm:except": "0 locale"}
    assert fuori("B1 confine") == {"maxweightrating:hgv": "3.5", "nm:except": "3.5 nd"} and fuori("B96 notte") == {"hgv:conditional": "no @ (22:00-06:00)", "nm:except": "0 residenti"}
    assert fuori("L237") == {"maxweight": "7.5", "nm:except": "7.5 agricoli"} and fuori("L237 zona") == {"maxweight": "25"} and fuori("L269") == {"hgv": "destination", "nm:except": "0 residenti,locale"} == fuori("L269 Zimmerbergsiedlung")
    # a Golling la B159 si divide, un senso per la piazza e uno più a ovest: il divieto sta su tutti e due
    vicino = lambda k, p: min(geo.piede(p, a, b)[0] for l in r[k]["linee"] for a, b in zip(l, l[1:])) < 5
    assert vicino("sbg:B159", (13.16635, 47.5976)) and vicino("sbg:B159", (13.16751, 47.59638)) and not vicino("sbg:B159", (13.13382, 47.64468))
    # non prendono la rotonda di Hof, che è prima del cartello, né la strada fra il Lungau e lo svincolo dell'A10 (la rotonda B99/B96 e quello che c'è prima)
    assert not vicino("sbg:B158", (13.20183, 47.81956)) and not vicino("sbg:B99 Katschberg", (13.64457, 47.09712)) and not vicino("sbg:B99 Katschberg", (13.64068, 47.09522))
    # la L217 si apre fino al bivio per Kienberg e non oltre: 4 m dopo c'è un portale alto 3,5 m che il motore non legge. Dall'altra parte arriva all'incrocio con la B154
    assert vicino("sbg:L217 tolto", (13.39847, 47.79741)) and vicino("sbg:L217 tolto", (13.4019, 47.79946)) and not any(geo.metri(p, (13.402036, 47.799506)) < 3 for l in r["sbg:L217 tolto"]["linee"] for p in l)
    # «B320: solo chi parte e arriva fuori dall'Austria»: un cartello comune farebbe girare largo anche chi va da Liezen a Radstadt
    assert colloca.etichette({}, r["sbg:B320 est"], 0) == {} and colloca.etichette({}, r["sbg:B159"], 0) == {"maxweightrating:hgv": "3.5", "maxweightrating:hgv:conditional": "none @ destination"}
    v = via(1, [(0, (13, 47)), (1, (13.01, 47))], ref="B320"); colloca.segna_zona(v, 0, r["sbg:B320 est"], 0); assert colloca.etichetta_zone(v.tag, v.zone[0]) == "0 3.5 ZQ:AT"
    # senza i confini delle zone la B320, la B158 e la L227 non si possono scrivere, le altre sì
    vera = raccogli.at_zone; raccogli.at_zone = lambda: {"testi": {}, "inizi": {}, "zone": {}, "_fonti": []}
    try: buone, scarti = raccogli.austria_sbg()
    finally: raccogli.at_zone = vera
    assert [x.get("strada") for x in buone] == ["L102", "L242", "B159", "B99", "L225", "L247", "L267", "B1", "B96", *["L237"] * 5, "L217", "L217", "L269", None] and len(scarti) == 4


def prova_due_limiti():
    """Lo stesso pezzo di strada con un limite per tutti e uno più basso salvo chi consegna: valgono tutti e due, in qualunque ordine arrivino."""
    def metti(tag, *righe):
        esce = []
        for r in itertools.permutations(righe):
            c, _, _ = colloca.decidi(tag, [({"tipo": "massa", "t": t, "eccetto": ecc, **(altro[0] if altro else {})}, verso) for t, ecc, verso, *altro in r])
            colloca.ripiega_limiti(tag, c); esce.append({k: x for k, x in {**tag, **c}.items() if x is not None})
        assert all(e == esce[0] for e in esce), esce                 # l'ordine dell'elenco non conta
        return esce[0]
    s = "none @ destination"; tutti = {"maxweight": "13", "maxweightrating:hgv": "2.5", "maxweightrating:hgv:conditional": s}; d = "destinazione"
    # Chemin de Pedeguien ad Auriol: due righe ufficiali, nei due ordini; o il limite per tutti è già in OSM, o ci è già quello con la deroga
    assert metti({}, (2.5, d, 0), (13, None, 0)) == metti({}, (13, None, 0), (2.5, d, 0)) == metti({"maxweight": "13"}, (2.5, d, 0)) == metti({"maxweight": "2.5", "maxweight:conditional": s}, (13, None, 0)) == tutti
    # se quello per tutti è più basso, la deroga cade; a parità di peso resta
    assert metti({}, (7.5, d, 0), (5, None, 0)) == {"maxweight": "5"} == metti({}, (5, None, 0), (7.5, d, 0))
    assert metti({}, (7.5, d, 0), (7.5, None, 0)) == {"maxweight": "7.5", "maxweight:conditional": s} and metti({"maxweight": "7.5"}, (7.5, d, 0)) == {"maxweight": "7.5"}
    # un senso solo: il limite per tutti di quel senso resta suo
    assert metti({}, (2.5, d, 0), (13, None, -1)) == {"maxweight:backward": "13", "maxweightrating:hgv": "2.5", "maxweightrating:hgv:conditional": s}
    assert metti({"maxweight": "2.5", "maxweight:conditional": s}, (13, None, -1)) == {"maxweight": "2.5", "maxweight:conditional": s, "maxweight:backward": "13", "maxweightrating:hgv:backward": "2.5", "maxweightrating:hgv:backward:conditional": s}
    # a parità di peso la deroga vale nei sensi in cui c'è, e solo in quelli (Halifaxstraße, SEVAS)
    assert metti({}, (3.5, d, 0), (3.5, None, 1)) == {"maxweight": "3.5", "maxweight:conditional": s} and metti({}, (3.5, d, 1), (3.5, None, 0)) == {"maxweight:backward": "3.5", "maxweightrating:hgv:forward": "3.5", "maxweightrating:hgv:forward:conditional": s}
    # un limite più alto di un senso solo non copre quello più basso dei due, nemmeno se è già nella mappa
    assert metti({}, (26, None, 1), (5, None, 0)) == {"maxweight": "5"} and metti({"maxweight:forward": "26"}, (5, None, 0)) == {"maxweight": "5", "maxweight:forward": "5"} and metti({}, (26, None, 0), (5, None, 1)) == {"maxweight": "26", "maxweight:forward": "5"}
    assert metti({"maxweight:forward": "2.5", "maxweight:forward:conditional": s}, (13, None, 0)) == {"maxweight": "13", "maxweight:forward": "13", "maxweightrating:hgv:forward": "2.5", "maxweightrating:hgv:forward:conditional": s}
    alto = lambda m, v: (None, None, v, {"tipo": "altezza", "m": m}); assert metti({}, alto(4, 1), alto(3.5, 0)) == {"maxheight": "3.5"} and metti({"maxheight:forward": "3.9"}, alto(3.5, 0)) == {"maxheight": "3.5", "maxheight:forward": "3.5"} and metti({"maxheight:forward": "3"}, alto(3.5, 0)) == {"maxheight": "3.5", "maxheight:forward": "3"}
    # 5 t dei soli camion per tutti, 12 t salvo consegne in avanti: la deroga non apre niente (B)
    assert metti({}, (12, d, 1), (5, None, 0, {"solo_camion": True})) == {"maxweightrating:hgv": "5"}
    assert metti({"maxweight:forward": "2.5", "maxweight:forward:conditional": s}, (2.5, None, 0), (12, None, 1)) == {"maxweight:backward": "2.5", "maxweight:forward": "12", "maxweightrating:hgv:forward": "2.5", "maxweightrating:hgv:forward:conditional": s}
    # tre insieme
    assert metti({}, (2.5, d, 0), (13, None, 0), (7.5, d, 1)) == tutti == metti({}, (2.5, d, 0), (13, None, 0), (19, None, 1))
    # la mappa ferma già ogni camion oltre 12 t: due righe da 7,5 t salvo destinazione, una per senso, non lo aprono (E, 30/12/2026)
    o = {"maxweightrating:hgv": "12"}; assert metti(o, (7.5, d, 1), (7.5, d, -1)) == o == metti(o, (7.5, d, 0))
    o = {"maxweightrating:hgv:backward": "12"}; assert metti(o, (7.5, d, 0)) == {**o, "maxweightrating:hgv:forward": "7.5", "maxweightrating:hgv:forward:conditional": s}
    assert metti({}, (7.5, d, 1), (7.5, d, -1)) == {"maxweightrating:hgv": "7.5", "maxweightrating:hgv:conditional": s}
    # un divieto solo dei camion senza deroga dopo uno con la deroga
    assert metti({}, (7.5, d, 0, {"solo_camion": True}), (3.5, None, 0, {"solo_camion": True})) == {"maxweightrating:hgv": "3.5"}


def prova_strada_accanto():
    """La linea ufficiale e la strada giusta: non quella parallela, né quella col senso unico contrario di fianco."""
    M_X = 1 / (111320 * 0.6947); n = lambda x, base: [(base + i, (9.0 + x * M_X, 46.0 + i * 50 * M)) for i in range(9)]
    linea = [[[9.0, 46.0], [9.0, 46.0 + 400 * M]]]; r = {"fonte": "x", "id": "x", "tipo": "altezza", "m": 3.4, "eccetto": None, "verso": 0, "linee": linea}
    su = lambda r, *vie: {v.id for v, _, _ in colloca.Rete(list(vie)).copri({**r})[0]}
    # Jan Steenstraat ad Almere: 3,4 m di una ciclabile a 23 m. Se la fonte dice il nome della via, la distanza conta meno
    lontana = via(1, n(20, 0), name="Jan Steenstraat", highway="residential"); assert su(r, lontana) == set() and su({**r, "strada": "Jan Steenstraat"}, lontana) == {1} and su(r, via(1, n(13, 0), highway="residential")) == {1}
    # l'Olanda ha anche le ciclabili nel suo elenco, e le due mappe combaciano meglio
    assert su({**r, "fonte": "nl-verkeerstypen"}, via(1, n(13, 0), highway="residential")) == set() and su({**r, "fonte": "nl-verkeerstypen"}, via(1, n(8, 0), highway="residential")) == {1}
    # il passaggio sotto il palazzo è una stradina: la via che gli sta sopra non c'entra
    sotto, sopra = via(2, n(0, 100), highway="service", tunnel="building_passage"), via(3, n(6, 200), highway="residential", bridge="yes"); assert su(r, sotto, sopra) == {2}
    # un divieto verso nord accanto a un senso unico verso sud: la via B, a due sensi, è un'altra strada; se è senza nome può essere l'altra carreggiata
    r = {**r, "tipo": "massa", "t": 3.5, "verso": 1}; A = via(4, n(0, 300), name="Via A", highway="tertiary", oneway="-1")
    assert su(r, A, via(5, n(9, 400), name="Via B", highway="tertiary")) == set() and su(r, A, via(5, n(9, 400), name="Via A", highway="tertiary", oneway="yes")) == {5} == su(r, A, via(5, n(9, 400), highway="tertiary", oneway="yes"))
    # la galleria che le passa sotto in senso contrario non manda via il divieto dalla strada di sopra (Avenue Juin a Tolone)
    juin = via(6, n(4, 500), name="Avenue Juin", highway="primary", oneway="yes"); assert su(r, via(7, n(0, 600), name="Tunnel", ref="A 50", highway="motorway", oneway="-1", tunnel="yes"), juin) == {6}
    # una strada divisa con due nomi: se la linea sta quasi in mezzo decide il verso (Avenue Magnan e Allées Courbet)
    assert su(r, via(8, n(-3, 700), name="Allées Courbet", highway="tertiary", oneway="-1"), via(9, n(4, 800), name="Avenue Magnan", highway="tertiary", oneway="yes")) == {9}


def prova_noti():
    """Il passo Riedberg, scritto a mano: resta anche se SEVAS non risponde, lascia passare chi consegna, e sta sulla strada del passo nei due sensi."""
    def muto(nome, *a): raise base.Illeggibile("non risponde")
    d = aperti.germania(muto); assert isinstance(d["sevas"], base.Illeggibile)
    (r,), scarti = d["noti"]; assert not scarti and (r["t"], r["eccetto"], r["solo_camion"], r["verso"], r["strada"]) == (19, "destinazione", True, 0, "OA9"), r
    vicino(geo.lunga(r["linee"][0]), 11699, 60)
    for x in json.load(open(os.path.join(os.path.dirname(os.path.abspath(aperti.__file__)), "de-noti.json"), encoding="utf8"))["divieti"]: assert x["fonti"] and x["letto"] and x["dubbio"]
    # una riga tolta a mano sparisce davvero; se il file non si legge resta
    u = lambda n: [x["fonte"] for x in raccogli.unisci("germany", {"noti": n}, {"fonti": {"noti": {"letto": "2027-01-01"}}, "divieti": [r]}, "2027-01-02")[0]["divieti"]]
    assert u(([], [])) == [] and u(base.Illeggibile("x")) == ["noti"] == u(([r], [])), (u(([], [])), u(([r], [])))


def prova_bdtopo_verso():
    """In BD TOPO il verso è quello in cui la strada si percorre: se OSM la disegna al contrario il divieto è comunque suo, nel senso in cui si va."""
    M_X = 1 / (111320 * 0.6947); n = lambda x, base: [(base + i, (9.0 + x * M_X, 46.0 + i * 50 * M)) for i in range(9)]
    r = {"fonte": "bdtopo", "id": "x", "tipo": "massa", "t": 6.0, "eccetto": "non detto", "verso": 1, "linee": [[[9.0, 46.0], [9.0, 46.0 + 400 * M]]]}
    # quello che `principale` tiene: il senso della riga, letto lungo la via, dev'essere quello in cui la via si percorre
    tiene = lambda r, *vie: {(v.id, s * r["verso"]) for v, _, s in colloca.Rete(list(vie)).copri({**r})[0] if not v.senso or s * r["verso"] == v.senso}
    A = via(1, n(1, 0), name="Place Valle", oneway="-1", highway="tertiary"); B = via(2, n(9, 100), name="Avenue de Besagne", highway="tertiary"); C = via(3, n(9, 100), name="Place Valle", oneway="yes", highway="tertiary")
    assert tiene(r, A) == {(1, -1)} == tiene(r, A, B) and tiene(r, A, C) == {(3, 1)}, (tiene(r, A), tiene(r, A, B), tiene(r, A, C))
    # mai su un'autostrada o in galleria: la canna della A50 sotto Tolone
    for t in ({"highway": "motorway"}, {"highway": "primary", "tunnel": "yes"}): assert tiene({**r, "t": 19}, via(1, n(1, 0), ref="A 50", oneway="-1", **t)) == set()
    # le altre fonti il senso del divieto lo dicono davvero: su chi va dall'altra parte non si mette
    assert tiene({**r, "fonte": "sevas"}, A) == set() and tiene(r, via(1, n(9, 0), name="Place Valle", oneway="-1", highway="tertiary")) == set()


def prova_gemella_col_nome():
    """Una via divisa in due che ha il nome e non il numero (Rue de Gaillardon a Melun): un divieto dei due versi va su tutte e due le carreggiate."""
    M_X = 1 / (111320 * 0.6947); n = lambda x, base: [(base + i, (9.0 + x * M_X, 46.0 + i * 50 * M)) for i in range(9)]
    r = {"fonte": "x", "id": "x", "tipo": "massa", "t": 3.5, "eccetto": None, "verso": 0, "linee": [[[9.0, 46.0], [9.0, 46.0 + 400 * M]]]}
    su = lambda *vie: {v.id for v, _, _ in colloca.Rete(list(vie)).copri({**r})[0]}; una = via(1, n(0, 0), name="Rue G", oneway="yes", highway="tertiary")
    altra = lambda x, **t: via(2, n(x, 100), **{"name": "Rue G", "oneway": "-1", "highway": "tertiary", **t})
    assert su(una, altra(8)) == {1, 2} == su(una, altra(18)) and su(una, altra(24)) == {1} == su(una, altra(8, oneway="yes")) == su(una, altra(8, name="Rue H")) == su(una, altra(8, highway="service"))
    # il tratto olandese è uno solo per i due sensi, e OSM lo divide per un pezzo: lì vale su tutte e due (N705)
    q = {**r, "fonte": "nl-lengtebeperkingen", "tipo": "lunghezza", "m": 6}; p = [(900 + i, (9.0, 46.0 + (400 + i * 50) * M)) for i in range(5)]
    assert {v.id for v, _, _ in colloca.Rete([una, altra(9), via(3, p, name="Rue G", highway="tertiary")]).copri({**q, "linee": [[[9.0, 46.0], [9.0, 46.0 + 600 * M]]]})[0]} == {1, 2, 3}
    # Olanda e SEVAS hanno una riga per carreggiata: un limite scritto su una sola non passa all'altra (Vuurtorenstraat a Urk, Karl-Marx-Straße a Dortmund), anche se
    # la strada ha il numero. Se invece la linea è una sola e corre in mezzo, è di tutte e due
    for t in ({}, {"ref": "N 1"}):
        a, b = via(1, n(1, 0), name="Rue G", oneway="yes", highway="tertiary", **t), altra(9, **t); q = {**r, "fonte": "nl-lengtebeperkingen", "tipo": "lunghezza", "m": 6}; su2 = lambda r, *vie: {v.id for v, _, _ in colloca.Rete(list(vie)).copri({**r})[0]}
        assert su2(q, a, b) == {1} == su2({**r, "fonte": "sevas", "osm": 1}, a, b) and su2(q, via(1, n(-4, 0), name="Rue G", oneway="yes", highway="tertiary", **t), altra(5, **t)) == {1, 2} == su2({**r, "fonte": "nl-verkeerstypen"}, a, b)


def prova_orari():
    """Un divieto a orario che vale sempre è un divieto; due orari sulla stessa strada si sommano."""
    s, T = colloca.settimana, colloca.SEMPRE
    assert s("00:00-23:59") == s("00:00-00:00") == s("Mo-Su") == s("21:00-06:00; 06:00-21:00") == s("06:00-21:00,21:00-06:00") == T
    assert s("Mo-Fr 07:00-19:00") == s("Mo,Tu,We-Fr 07:00-19:00") and bin(s("Mo-Fr 07:00-19:00")).count("1") == 5 * 720 and s("Su 22:00-06:00") & 1 and s("PH") is None is s("Mar-Oct 08:00-12:00") is s("sunrise-sunset") and s("Fr-Mo") == s("Fr,Sa,Su,Mo")
    L = [[[9.0, 46.0], [9.0, 46.1]]]; r = lambda i, ore, ecc, **k: {"fonte": "x", "id": i, "tipo": "camion", "t": 3.5, "eccetto": ecc, "verso": 0, "linee": L, "orari": ore, **k}
    sensi = lambda x: [(a["eccetto"], a["t"], a["orari"], v) for a, v in x]
    # Melun: la notte nessuno, il giorno chi consegna. In transito mai, e la notte resta scritta
    notte, giorno = r("n", "21:00-06:00", None), r("g", "06:00-21:00", "destinazione"); f, o = colloca.insieme([(notte, 0), (giorno, 0)]); assert sensi(f) == [("destinazione", 3.5, "", 0)] and sensi(o) == [(None, 3.5, "21:00-06:00", 0)]
    assert colloca.insieme([(notte, 0), ({**giorno, "orari": "07:00-21:00"}, 0)])[0] == [] == colloca.insieme([(notte, 1), (giorno, -1)])[0]
    # un senso solo: il giorno vale solo in avanti, e indietro resta la notte
    f, o = colloca.insieme([(notte, 0), (giorno, 1)]); assert sensi(f) == [("destinazione", 3.5, "", 1)] and sensi(o) == [(None, 3.5, "21:00-06:00", 0)]
    # la stessa deroga in tutti e due: non resta niente da dire a parte. 3,5 t la notte e 12 t il giorno: sempre fermo è solo chi passa le 12 t
    f, o = colloca.insieme([({**notte, "eccetto": "non detto"}, 0), (giorno, 0)]); assert sensi(f) == [("destinazione", 3.5, "", 0)] and o == []
    f, o = colloca.insieme([(notte, 0), ({**giorno, "eccetto": None, "t": 12, "tipo": "massa"}, 0)]); assert sensi(f) == [(None, 12, "", 0)] and sensi(o) == [(None, 3.5, "21:00-06:00", 0)]
    # le righe senza deroga bastano da sole: la terza, con la deroga o più alta, non allenta niente (E)
    due = [(notte, 0), ({**giorno, "eccetto": None}, 0)]; f, o = colloca.insieme(due + [(r("k", "09:00-14:00", "destinazione"), 0)]); assert sensi(f) == [(None, 3.5, "", 0)] and o == []
    f, o = colloca.insieme(due + [({**r("k", "09:00-14:00", None), "t": 12}, 0)]); assert sensi(f) == [(None, 3.5, "", 0)] and o == []
    # 12 t sempre per tutti, 3,5 t sempre salvo consegne: due divieti fissi
    f, o = colloca.insieme([({**notte, "t": 12}, 0), ({**giorno, "t": 12, "eccetto": None}, 0), ({**notte, "eccetto": "destinazione"}, 0), (giorno, 0)]); assert sorted(sensi(f), key=str) == sorted([(None, 12, "", 0), ("destinazione", 3.5, "", 0)], key=str) and o == [], (sensi(f), sensi(o))
    e = colloca.etichette({}, notte, 0); assert colloca.etichette(e, r("h", "Sa 13:00-15:00", None), 0) == {"hgv:conditional": "no @ (21:00-06:00; Sa 13:00-15:00)"} and colloca.etichette(e, r("h", "22:00-05:00", None), 0) == {}
    o = {"hgv:conditional": "no @ (22:00-06:00)"}; assert colloca.etichette(o, r("n", "23:00-05:00", None), 0) == {} and colloca.etichette(o, r("n", "09:00-12:00", None), 1) == {"hgv:forward:conditional": "no @ (09:00-12:00)"}
    assert colloca.etichette({"hgv:conditional": "no @ (weight>7.5)"}, notte, 0) == {} == colloca.etichette({"hgv:conditional": "no @ (Mo-Fr 07:00-19:00 AND weight>7.5)"}, notte, 0)


def prova_senso_unico():
    u = lambda classe="secondary", **t: colloca.senso_unico({k.replace("__", ":"): x for k, x in t.items()}, classe)
    assert u() == 0 and u(oneway="yes") == 1 and u(oneway="-1") == -1 == u(oneway="-1", junction="roundabout") and u("motorway") == 1 and u("motorway", oneway="no") == 0
    # contromano per tutti è un senso unico; per il solo camion, o per i due sensi, no; e se il camion ha la sua corsia contromano ci va
    assert u(vehicle__backward="no") == 1 and u(motor_vehicle__forward="no") == -1 and u(oneway__motor_vehicle="yes") == 1 and u(oneway="yes", oneway__motor_vehicle="no") == 0
    assert u(hgv__backward="no") == 0 and u(access__backward="no", hgv__backward="yes") == 0 and u(vehicle__backward="no", vehicle__forward="no") == 0 and u(vehicle__backward="destination") == 0
    # un divieto col suo «salvo destinazione» scritto per il contromano non lo apre
    v = colloca.Via(1, [0, 1], [(9.0, 46.0), (9.0, 46.01)], {"highway": "secondary", "ref": "B1", "hgv": "no", "vehicle:backward": "no"})
    assert colloca.sensi(v, -1) == colloca.sensi(v, 1) == (1,)


def prova_gip():
    import gip
    f = lambda d, e: gip.sensi({"TRUCK_RESTRICTION_DIRECTION": d}, {"EDGE_DIRECTION": e})
    assert f("1", "1") == (1,) and f("1", "0") == (-1,) and f("2", "1") == (1, -1) == f("2", "0")
    import gzip; r = [x for x in json.load(gzip.open(os.path.join(os.path.dirname(os.path.abspath(raccogli.__file__)), "at-gip.json.gz")))["divieti"] if x["codice"].startswith("AT4_BR_B156")]
    assert r and all(x["verso"] == 0 for x in r)                      # B156 fra Lamprechtshausen e Braunau
    # B311 da Lofer a Lend: il GIP ha un senso solo, l'ordinanza vieta nei due. Ogni altra strada del Salisburghese li ha tutti e due, e così deve restare
    # il 7,5 t del Lungau comincia al confine del distretto, non 1,9 km prima a Obertauern, e in fondo arriva sempre al Katschberg; la L269 sta in sbg.py
    b99 = [l for x in raccogli.austria_gip(set())[0] if "AT5_TA_10_01" in x["testo"] for l in x["linee"]]; lat = [p[1] for l in b99 for p in l]
    assert 47.2475 < max(lat) < 47.2485 and min(lat) < 47.0592 and not any("AT5_JO_36" in x["testo"] for x in raccogli.austria_gip(set())[0])
    quadro = [[[[0, 0], [2, 0], [2, 2], [0, 2]], [[.5, .5], [1.5, .5], [1.5, 1.5], [.5, 1.5]]]]      # col buco in mezzo
    assert [geo.dentro(p, quadro) for p in ([.2, 1], [1, 1], [3, 1], [1.9, 1.9])] == [True, False, False, True]
    assert geo.senza([[[-1, 1], [3, 1]], [[-1, 5], [3, 5]]], quadro) == [[[-1, 1], [3, 1]], [[-1, 5], [3, 5]]]      # i due capi fuori: si guarda solo ai punti
    assert [[[round(a, 3), b] for a, b in l] for l in geo.senza([[[-1, 1], [.2, 1], [.3, 1], [1, 1], [1.7, 1], [3, 1]]], quadro)] == [[[-1, 1], [0, 1]], [[.5, 1], [1, 1], [1.5, 1]], [[2, 1], [3, 1]]]
    righe = raccogli.austria_gip(set())[0]; assert all(x["verso"] == 0 for x in righe if "AT5_ZE_22_01" in x["testo"]) and any("AT5_ZE_22_01" in x["testo"] for x in righe)
    km = {}
    for x in righe:
        if (c := re.search(r"AT5_\w+?(?=_\d+\b)", x["testo"])): km.setdefault(c[0], {0: 0, 1: 0, -1: 0})[x["verso"]] += geo.lunga(x["linee"][0]) if len(x["linee"]) == 1 else sum(map(geo.lunga, x["linee"]))
    assert len(km) > 20 and not [c for c, k in km.items() if abs(k[1] - k[-1]) > 3000], [c for c, k in km.items() if abs(k[1] - k[-1]) > 3000]
    # l'elenco del Land non ha tutte le strade: quelle che gli mancano restano dall'archivio nazionale
    n = lambda *alta: {x.get("strada") for x in raccogli.austria_gip(set(alta))[0] if "AT4_BR_" in x["testo"]}
    assert {"B156", "B147", "L505", "B148"} <= n() and "B148" not in n("B148") and {"B156", "B147", "L505"} <= n("B148")


def prova_pannelli():
    p = aperti.pannello
    for t, v in (("200m", 200), ("m,100", 100), ("1.,2,km", 1200), ("0.5km", 500), ("OP 340m", 340), ("STOP 50m", 50), (" m,400", 400), ("200 meter,m,200", 200.2)): assert p(t) == (v, None), (t, p(t))
    for t, v in (("5,ton", 5), ("+3.,5t", 3.5), ("+3,t,5", 3.5), ("+,5t,3.", 3.5), ("7.5", 7.5), ("+7,,,,t,5", 7.5), ("5.5", 5.5), ("12t", 12), ("Max. 3.5t", 3.5)): assert p(t) == (None, v), (t, p(t))
    for t in ("", "UITGEZONDERD,LADEN EN LOSSEN", "Max. 3u", "PLATEAU 25m"): assert p(t) == (None, None), t


def prova_norvegia():
    q = aperti.sotto_cartello; u = "808 - Underskilt med annen tekst"
    assert q("massa", 32, []) == (32, None) and q("massa", 32, [(u, "Maks 50 t ved sentrisk kjøring")]) == (50, None)
    assert q("altezza", 3.1, [("808.341 - .... m ved sentrisk", "4,0 m ved @@ sentrisk @@ kjøring")]) == (4, None) and q("altezza", 3.2, [(u, "Høgare vogn må kjøyre sentrisk")]) is None
    # il preavviso: il divieto è più avanti, o su un'altra strada
    for n, t in (("802 - Avstand", ""), (u, "700 m"), (u, "Gjelder 1,2 Km framme."), (u, "Gjelder@@Carlberg@@undergang"), (u, "Gjelder tunnel ved Mydland")): assert q("altezza", 2.9, [(n, t)]) is None, t
    for n, t in (("808.301 - Gjelder gjennomkjøring", ""), (u, "$Gjeld gjennomkjøring til Ualand St.$"), ("808.519 - Kjøring til eiendommene", ""), (u, "Køyring til eigedomane tillatt"),
                 (u, "Gjelder ikke varelevering"), ("808.305 - Gjelder ikke kjøring til", "Gjelder ikke buss og varelevering på Langestrand")): assert q("camion", 3.5, [(n, t)]) == (3.5, "destinazione"), t
    assert q("camion", 3.5, [(u, "Gjelder vogntog")]) == (3.5, "non detto") and q("massa", 7.5, [("808.307 - Gjelder ikke varetransport", "18-11")]) == (7.5, "destinazione")
    # quello che non cambia niente
    for t in ("Høgspenning Livsfare", "Gjelder ikke buss", "Berre ein bil på brua", "None", "Fare for glatt planovergang"): assert q("massa", 7.5, [(u, t)]) == (7.5, None), t
    # il registro: il palo unisce il cartello a quello sotto; l'ostacolo vero prende il posto del preavviso
    def og(i, wkt, palo=None, gruppo="K", via="KV12 S1D1 m5", **e):
        return {"id": i, "egenskaper": [{"id": int(k[1:]), "verdi": v} for k, v in e.items()], "geometri": {"wkt": wkt}, "lokasjon": {"vegsystemreferanser": [{"kortform": via, "strekning": {"trafikantgruppe": gruppo}}]},
                "relasjoner": {"foreldre": [{"vegobjekter": [palo]}]} if palo else {}}
    p = "POINT (59.0 10.0)"; l = "LINESTRING (59.001 10.0,59.0011 10.0)"
    seg = [og(1, p, 91, _5530="314 - Høydegrense", _1910="3,1 m"), og(2, p, 92, _5530="318.2 - Totalvektgrense", _1910="32 t"), og(3, p, 93, _5530="314 - Høydegrense", _1910="3,5 m"), og(4, p, 94, _5530="306.5 - Forbudt for lastebil")]
    sot = [og(5, p, 91, _5530="802 - Avstand", _1910="200 m"), og(6, p, 92, _5530=u, _1910="Maks 50 t ved sentrisk kjøring"), og(7, p, 93, _5530="808.341 - .... m ved sentrisk", _1910="4,1 m ved sentrisk kjøring"), og(8, p, 94, _5530="808.301 - Gjelder gjennomkjøring")]
    ost = [og(9, l, _5277=3.1), og(10, l, _5277=3.5), og(11, l, gruppo="G", _5277=2.2), og(12, l, via="EV16 S1D1 m5", _5277=2.7)]
    f = lambda o: json.dumps({"objekter": o, "metadata": {"returnert": len(o)}}).encode()
    o = aperti.norvegia(Finta(**{"no-904-0.json": f([]), "no-856-0.json": f([]), "no-913-0.json": f([]), "no-96-0.json": f(seg), "no-96s-0.json": f(sot), "no-591-0.json": f(ost)}))
    assert [(r["id"], r["tipo"], r.get("m"), r["eccetto"]) for r in o["no-cartelli"][0]] == [("no-cartelli:4", "camion", None, "destinazione")], o["no-cartelli"]
    assert [(r["id"], r["m"]) for r in o["no-ostacoli"][0]] == [("no-ostacoli:9", 3.1), ("no-ostacoli:10", 4.1)], o["no-ostacoli"]
    # la galleria sotto le vie della città (Sydnes a Bergen), e il ponte sopra il sottopasso
    v = lambda n, **t: via(n, [(n * 10, (10.0, 59.0)), (n * 10 + 1, (10.002, 59.0))], ref="12", **t)
    r = {"id": "x", "tipo": "altezza", "m": 3.6, "eccetto": None, "verso": 0, "strada": "12", "linee": [[(10.0, 59.0), (10.002, 59.0)]]}
    for liv, giusta in (("galleria", 2), ("sotto", 1)):
        cop = colloca.Rete([v(1), v(2, tunnel="yes"), v(3, bridge="yes")]).copri({**r, "livello": liv})[0]; assert {x[0].id for x in cop} == {giusta}, (liv, cop)


def prova_etichette():
    a = {"tipo": "asse", "t": 8, "eccetto": None, "verso": 0}
    assert colloca.etichette({}, a, 0) == {"maxaxleload": "8"} and colloca.etichette({}, {**a, "eccetto": "non detto"}, 0) == {}
    c = {"tipo": "camion", "eccetto": "non detto", "verso": 0}
    assert colloca.etichette({}, {**c, "t": 3.5}, 0) == {"hgv": "destination"}
    assert colloca.etichette({}, {**c, "t": 25}, 0) == {"maxweightrating:hgv": "25", "maxweightrating:hgv:conditional": "none @ destination"}
    assert colloca.etichette({"hgv": "no"}, {**c, "t": 25}, 0) == {}
    e = colloca.etichette; r = lambda **k: {"tipo": "massa", "t": 7.5, "eccetto": None, "verso": 0, **k}
    assert e({}, r(), 0) == {"maxweight": "7.5"}
    assert e({}, r(eccetto="destinazione"), 0) == {"maxweight": "7.5", "maxweight:conditional": "none @ destination"}
    assert e({"maxweight": "3.5"}, r(), 0) == {} and e({"maxweight": "20"}, r(), 0) == {"maxweight": "7.5"}
    assert e({"hgv": "no"}, r(), 0) == {}
    assert e({}, r(solo_camion=True, eccetto="destinazione"), 0) == {"maxweightrating:hgv": "7.5", "maxweightrating:hgv:conditional": "none @ destination"}
    assert e({}, r(orari="22:00-05:00"), 0) == {"hgv:conditional": "no @ (22:00-05:00)"}
    assert e({}, {"tipo": "altezza", "m": 3.2, "eccetto": None}, 0) == {"maxheight": "3.2"}
    assert e({}, {"tipo": "lunghezza", "m": 12.0, "eccetto": "autorizzati"}, 0) == {}
    assert e({}, {"tipo": "camion", "eccetto": None}, 0) == {"hgv": "no"}
    # il limite dei soli camion dai 7,5 t in su conta sul peso vero: un «32 t» non ferma un 7 t; sotto, dove passano i camper, resta dei camion
    assert e({}, r(solo_camion=True, t=32), 0) == {"maxweight": "32"} and e({}, {**c, "t": 25, "eccetto": None}, 0) == {"maxweight": "25"}
    assert e({"maxweightrating:hgv": "26"}, r(solo_camion=True, t=32), 0) == {} and e({}, r(solo_camion=True, t=5), 0) == {"maxweightrating:hgv": "5"}
    # la mappa ha il limite e non la deroga (B320); non sui ponti, non con un limite diverso, non se la fonte non lo dice
    f = lambda tag, **k: colloca.sciolto(tag, r(eccetto="destinazione", **k))
    assert f({"maxweight": "7.5"}) and f({"maxweight": "3.5"}, t=3.5) and not f({"maxweight": "3.5"}) and not f({}) and not f({"maxweight": "7.5", "bridge": "yes"})
    assert not f({"maxweight": "7.5"}, orari="22:00-05:00") and not colloca.sciolto({"maxweight": "7.5"}, r(eccetto="non detto")) and not f({"maxweight": "7.5", "maxweight:conditional": "none @ delivery"})
    assert f({"hgv": "no", "bridge": "yes"}) == {"hgv:conditional": "yes @ destination"} == f({"hgv": "no"}, t=None) and f({"maxweight": "7.5"}) == {"maxweight:conditional": "none @ destination"}
    assert not f({"hgv": "no"}, t=26) and not f({"hgv": "no", "hgv:conditional": "yes @ delivery"}) and not f({"hgv": "destination"}) and not colloca.sciolto({"hgv": "no"}, r(eccetto="autorizzati"))


# ---------------------------------------------------------------- il senso di marcia, fonte per fonte (29/12/2026)

def prova_senso_francia():
    # DiaLog: ogni linea dice per chi vale. «opposite» si gira, e chi vale in un senso solo sta in una riga sua
    g = lambda s, x: '<dx:geoJsonGeometry>{&quot;type&quot;:&quot;LineString&quot;,&quot;coordinates&quot;:[[%s,48.39],[%s,48.39]]}</dx:geoJsonGeometry>\n  <dx:directionRelativeOnLinearSection>%s</dx:directionRelativeOnLinearSection>' % (x, x + .01, s)
    t = ('<trafficRegulationOrder id="o1" version="1"><com:value>D107</com:value><trafficRegulation><accessRestrictionType>noEntry</accessRestrictionType>'
         f'<conditions>{g("both", 2.1)}{g("aligned", 2.2)}{g("opposite", 2.3)}</conditions><conditions><negate>false</negate><com:vehicleType>heavyGoodsVehicle</com:vehicleType>'
         '<com:grossVehicleWeight>12</com:grossVehicleWeight></conditions></trafficRegulation></trafficRegulationOrder>')
    r, _ = aperti.dialog(t); assert [(x["id"], x["verso"], [round(l[0][0], 2) for l in x["linee"]]) for x in r] == [("dialog:o1-0-massa", 0, [2.1]), ("dialog:o1-0-massa+", 1, [2.2, 2.31])], r
    # BD TOPO: ogni carreggiata è un tratto, col suo senso
    f = [{"properties": {"cleabs": s or "x", "restriction_de_poids_total": 7.5, "sens_de_circulation": s}, "geometry": {"type": "LineString", "coordinates": [[2.0, 48.0], [2.01, 48.0]]}} for s in ("Double sens", "Sens direct", "Sens inverse", "Sans objet", None)]
    o = aperti.francia(Finta(**{"fr-bdtopo-quanti.xml": b'numberMatched="5"', "fr-bdtopo-0.json": json.dumps({"features": f}).encode()}))
    assert [x["verso"] for x in o["bdtopo"][0]] == [0, 1, -1, 0, 0], o


def prova_senso_olanda():
    """Il tratto dice per ogni senso se l'auto passa e il camion no; il cartello NDW dice a quale dei due parla."""
    tratto = lambda i, ah, vh, at, vt: {"properties": {"wvk_id": i, "auto_h": ah, "vrchtt_h": vh, "auto_t": at, "vrchtt_t": vt}, "geometry": {"type": "LineString", "coordinates": [[6.0, 52.0], [6.01, 52.0]]}}
    cart = lambda w, d, t: {"properties": {"roadSectionId": w, "drivingDirection": d, "supplementarySigns": [{"text": t}]}}
    vuoto = json.dumps({"features": []}).encode(); p = {f"nl-{x}.json": vuoto for x in ("lastbeperkingen", "aslastbeperkingen", "hoogtebeperkingen", "lengtebeperkingen", "cartelli-C7B", "cartelli-C17", "cartelli-C21")}
    p["nl-cartelli-C7.json"] = json.dumps({"features": [cart(2, "FORTH", "uitgezonderd bestemmingsverkeer"), cart(3, "BACK", "uitgezonderd bestemmingsverkeer")]}).encode()
    # 1 i due sensi; 2 e 3 solo «heen» su una strada a due sensi; 4 una carreggiata sola (nell'altro senso non va nessuno)
    p["nl-verkeerstypen.json"] = json.dumps({"features": [tratto(1, "J", "N", "J", "N"), tratto(2, "J", "N", "J", "J"), tratto(3, "J", "N", "J", "J"), tratto(4, "N", "N", "J", "N")]}).encode()
    r = aperti.olanda(Finta(**p))["nl-verkeerstypen"][0]
    assert [(x["verso"], x["eccetto"]) for x in r] == [(0, "non detto"), (1, "destinazione"), (1, "non detto"), (-1, "non detto")], r      # la deroga del 3 è scritta per chi viene dall'altra parte


def prova_senso_altre():
    # Navarra: i km stanno sempre in ordine, il senso è nella sua colonna
    t = "".join(f"<tr><td>{x}</td><td>1,0</td><td>5,0</td><td>{s}</td></tr>" for x, s in (("NA-1", "Descendente"), ("NA-2", "Ascendente"), ("NA-3", "Ambos sentidos")))
    r, _ = aperti.boe_navarra(f'<bloque id="a" titulo="ANEXO VIII"><table>{t}</table></bloque>'); assert [(x["strada"], x["verso"]) for x in r] == [("NA1", -1), ("NA2", 1), ("NA3", 0)], r
    # la N-121-C, vietata a chi va verso Tarazona: le pietre crescono da Tudela (km 2, 42.046) a Tarazona (km 14, 41.961)
    c = "4 o más ejes, entre el 1 de enero y el 31 de diciembre, en la carretera N-121-C, entre los P.K. 1,85 y 4,00"
    assert [(x["km"], x["verso"]) for y in (c + ", sentido Tarazona.", c + ".") for x in aperti.boe_navarra('<bloque id="a" titulo="ANEXO VIII"></bloque>' + y)[0]] == [([1.85, 4.0], 1), ([1.85, 4.0], 0)]
    # Ungheria: due righe uguali, 1 e 2, sono i due sensi; una sola è un senso solo
    riga = lambda via, pk, a="1 + 0", b="2 + 0": {"properties": {"SULYKTIP_L": "x (38)", "SULYKORL": 7.5, "SULYKIEG": "", "SULYKTIPP2": None, "SULYKORLP1": None, "SULYKIEGP1": None, "KSZAM": via, "KSZELV": a, "VSZELV": b, "PKOD": pk}, "geometry": {"coordinates": [[[19, 47], [19.01, 47]]]}}
    f = [riga("84", 1), riga("85", 2), riga("86", 1), riga("86", 2), riga("87", None)] + [riga(str(1000 + i), 0) for i in range(1500)]
    r = raccogli.ungheria(Finta(**{"hu.js": ("var x = " + json.dumps({"features": f}) + ";").encode()}))["kozut"][0]
    assert {(x["strada"], x["verso"]) for x in r if x["strada"] in ("84", "85", "86", "87")} == {("84", 1), ("85", -1), ("86", 0), ("87", 0)}, r[:5]
    # un cartello che guarda a nord ha rotta 0: non è «senza direzione»
    assert base.riga("x", 1, rotta=0)["rotta"] == 0 and "rotta" not in base.riga("x", 1, rotta=None)
    # Lituania: «ONE_DIRECTION» non dice quale, la linea segue i km. Vale la carreggiata su cui sta
    p = json.dumps([{"_id": "a", "location": {"polyline": "55.0 24.0 55.0 24.1", "street": "A1 km 230", "direction": d}, "restrictions": [{"restrictionType": "weightLimit", "value": 20}]} for d in ("ONE_DIRECTION", "BOTH_DIRECTIONS")]).encode()
    assert [(x["verso"], bool(x.get("solo_sotto"))) for x in aperti.lituania(Finta(**{"lt-limiti.json": p}))["lt-limiti"][0]] == [(0, True), (0, False)]


def prova_senso_norvegia():
    """Il registro parla del verso dei metri: serve la rete delle strade per sapere da che parte crescono. Qui crescono verso sud."""
    rif = lambda m, ret=None, corsie=None: [{"kortform": f"FV12 S1D1 m{m}", "strekning": {"trafikantgruppe": "K"}, "metrertLokasjon": {"retning": ret, "kjørefelt": corsie or []}}]
    og = lambda i, wkt, r, **e: {"id": i, "egenskaper": [{"id": int(k[1:]), "verdi": v} for k, v in e.items()], "geometri": {"wkt": wkt}, "lokasjon": {"vegsystemreferanser": r}, "relasjoner": {}}
    f = lambda o: json.dumps({"objekter": o, "metadata": {"returnert": len(o)}}).encode(); p = "POINT (59.0 10.0)"
    seg = [og(1, p, rif(100), _5530="306.5 - Forbudt for lastebil", _1894="Trafikk i metreringsretning"), og(2, p, rif(100), _5530="306.5 - Forbudt for lastebil", _1894="Trafikk mot metreringsretning"), og(3, p, rif(100), _5530="306.5 - Forbudt for lastebil")]
    rete = [{"vegsystemreferanse": {"kortform": "FV12 S1D1 m0-300", "strekning": {"trafikantgruppe": "K", "fra_meter": 0, "til_meter": 300, "retning": "MED"}}, "geometri": {"wkt": "LINESTRING (59.001 10.0,58.999 10.0)"}}]
    o = aperti.norvegia(Finta(**{**{f"no-{x}-0.json": f([]) for x in ("904", "856", "913", "96s", "591")}, "no-96-0.json": f(seg), "no-metri-0.json": f(rete)}))
    assert [r.get("rotta") for r in o["no-cartelli"][0]] == [180, 0, None], o["no-cartelli"]
    assert aperti.nvdb_lato(rif(1, corsie=["1", "3K"])) == 1 and aperti.nvdb_lato(rif(1, corsie=["2"])) == -1 and aperti.nvdb_lato(rif(1, corsie=["1", "2"])) == 0 == aperti.nvdb_lato(rif(1))


def prova_senso_etichette():
    """Un divieto di un senso solo si scrive nel suo senso: l'altro resta libero."""
    e = colloca.etichette; r = lambda **k: {"tipo": "massa", "t": 7.5, "eccetto": None, "verso": 1, **k}; d = "none @ destination"
    assert e({}, r(), 1) == {"maxweight:forward": "7.5"} and e({}, r(solo_camion=True), -1) == {"maxweight:backward": "7.5"}
    assert e({}, r(eccetto="destinazione"), 1) == {"maxweightrating:hgv:forward": "7.5", "maxweightrating:hgv:forward:conditional": d}
    # vietato ai camion, senza peso o da 3,5 t: mai «hgv=destination», che varrebbe nei due sensi
    assert e({}, r(tipo="camion", t=None, eccetto="non detto"), -1) == {"maxweightrating:hgv:backward": "3.5", "maxweightrating:hgv:backward:conditional": d}
    assert e({}, r(tipo="camion", t=3.5), 1) == {"maxweightrating:hgv:forward": "3.5"}
    for tipo, k in (("altezza", "maxheight"), ("larghezza", "maxwidth"), ("lunghezza", "maxlength")): assert e({}, {"tipo": tipo, "m": 2.2, "eccetto": None}, -1) == {k + ":backward": "2.2"}
    assert e({}, r(tipo="asse", t=8), 1) == {"maxaxleload:forward": "8"} and e({}, r(orari="22:00-05:00"), -1) == {"hgv:backward:conditional": "no @ (22:00-05:00)"}
    # quello che la mappa dice già, nei due sensi o in questo; il limite dell'altro senso non conta
    assert e({"maxweight": "3.5"}, r(), 1) == {} == e({"maxweight:forward": "3.5"}, r(), 1) == e({"hgv": "no"}, r(), 1) == e({"hgv:forward": "no"}, r(), 1) == e({"maxheight:forward": "3"}, {"tipo": "altezza", "m": 3.2, "eccetto": None}, 1)
    assert e({"maxweight:backward": "3.5"}, r(), 1) and e({"hgv:backward": "no"}, r(), 1) and e({"hgv:backward:conditional": "no @ (22:00-05:00)"}, r(orari="22:00-05:00"), 1)
    # la deroga di un senso solo non apre l'altro
    q = {"tipo": "massa", "t": 7.5, "eccetto": "destinazione"}
    # l'Austria il limite lo scrive quasi sempre come classe dei soli camion (L1265 a Schörfling)
    assert colloca.sciolto({"maxweightrating:hgv": "7.5"}, q, 1) == {"maxweightrating:hgv:forward:conditional": d} and colloca.sciolto({"maxweightrating:hgv": "7.5"}, q) == {"maxweightrating:hgv:conditional": d}
    assert not colloca.sciolto({"maxweightrating:hgv": "7.5", "bridge": "yes"}, q) and not colloca.sciolto({"maxweightrating:hgv": "12"}, q) and not colloca.sciolto({"maxweightrating:hgv": "7.5", "maxweightrating:hgv:conditional": "none @ delivery"}, q)
    assert colloca.sciolto({"maxweight": "7.5", "hgv": "no"}, q, 1) == {"maxweight:forward:conditional": d, "hgv:forward:conditional": "yes @ destination"} and colloca.sciolto({"maxweight": "7.5", "maxweight:forward:conditional": d}, q, 1) == {}
    # il motore di prima non legge i limiti di un senso: diventano «solo destinazione» in quel senso, che legge
    assert colloca.di_prima({"maxweight:forward": "7.5"}) == {"maxweightrating:hgv:forward": "7.5", "maxweightrating:hgv:forward:conditional": d} == colloca.di_prima({"maxweightrating:hgv:forward": "7.5"})
    assert colloca.di_prima({"maxweight": "7.5", "maxheight:forward": "3.4"}) == {"maxweight": "7.5", "maxheight:forward": "3.4"}


def prova_senso_carreggiate():
    """La linea della fonte passa in mezzo, o più vicina alla carreggiata sbagliata: il divieto va su quella che va nel suo senso (B50 a Hartberg)."""
    n = lambda base, lon, giu=False: [(base + i, (lon, 47.0 + i * 100 * M)) for i in (range(10, -1, -1) if giu else range(11))]
    k = 1 / (111195 * math.cos(math.radians(47)))      # un metro in longitudine
    su, giu = via(1, n(0, 9.0), ref="S8", oneway="yes"), via(2, n(100, 9.0 - 15 * k, True), ref="S8", oneway="yes"); rete = colloca.Rete([su, giu])
    r = {"id": "x", "tipo": "massa", "t": 7.5, "eccetto": None, "strada": "S8"}; linea = lambda m: [[(9.0 + m * k, 47.0), (9.0 + m * k, 47.0 + 1000 * M)]]
    chi = lambda **q: {v.id for v, i, _ in rete.copri({**r, **q})[0]}
    assert chi(verso=1, linee=linea(-12)) == {1} and chi(verso=-1, linee=linea(-3)) == {2} and chi(verso=0, linee=linea(-3)) == {1, 2}
    assert chi(verso=0, linee=linea(-3), solo_sotto=True) == {1}                                                    # Lituania: solo quella sotto
    # dai km: il righello segue una carreggiata, l'altra è a 38 m; e nel nord un grado di longitudine è più corto
    for lat in (47.0, 69.0):
        q = 1 / (111195 * math.cos(math.radians(lat))); a = via(1, [(i, (9.0, lat + i * 100 * M)) for i in range(11)], ref="E6", oneway="yes"); b = via(2, [(100 + i, (9.0 - 35 * q, lat + i * 100 * M)) for i in range(10, -1, -1)], ref="E6", oneway="yes")
        c = colloca.Rete([a, b]).copri({**r, "strada": "E6", "verso": -1, "_km": True, "linee": [[(9.0, lat), (9.0, lat + 1000 * M)]]})[0]; assert {v.id for v, *_ in c} == {2}, (lat, c)
    # una strada a due sensi: il senso della linea rispetto alla via
    due = via(3, n(200, 9.1, True), ref="B1"); (c, *_), *_ = colloca.Rete([due]).copri({**r, "strada": "B1", "verso": 1, "linee": [[(9.1, 47.0), (9.1, 47.0 + 1000 * M)]]}); assert c[2] == -1
    # i sensi unici come li legge il motore
    s = lambda **t: via(9, n(300, 9.2), **t).senso
    assert s(oneway="-1", junction="roundabout") == -1 and s(junction="circular") == 1 and s(junction="circular", oneway="no") == 0 and s(highway="motorway") == 1 and s(junction="roundabout", oneway="no") == 1 and s(oneway="reversible") == 0


def prova_righello_diviso():
    """La A91: due carreggiate unite solo ai capi. Il righello misurava andata e ritorno, e i km cadevano sulla carreggiata sbagliata."""
    k = 1 / (111195 * math.cos(math.radians(42))); su = [(i, (12.0, 42.0 + i * 100 * M)) for i in range(181)]; giu = [(1000 + i, (12.0 + 20 * k, 42.0 + i * 100 * M)) for i in range(181)]
    vie = [via(1, su, ref="A91", oneway="yes"), via(2, giu[::-1], ref="A91", oneway="yes"), via(3, [su[-1], giu[-1]], ref="A91", oneway="yes"), via(4, [giu[0], su[0]], ref="A91", oneway="yes")]
    g = colloca.Righello(vie); vicino(g.lunga, 18000, 120)
    # un tornante non è una strada divisa: i suoi rami restano lunghi quanto sono
    t = [(i, (12.0 + 18 * k * (i // 6), 42.0 + (i % 6 if i // 6 % 2 == 0 else 5 - i % 6) * 60 * M)) for i in range(24)]; vicino(colloca.Righello([via(1, t, ref="SS1", highway="secondary")]).lunga, 1254, 30)


# ---------------------------------------------------------------- il giro completo

def prova_giro():
    import osmium
    q = tempfile.mkdtemp(); mappa, punti, fuori, elenco, rap = (os.path.join(q, n) for n in ("m.osm.pbf", "p.osm.pbf", "f.osm.pbf", "d.json", "r.tsv"))
    N = lambda i, lon, lat, **t: osmium.osm.mutable.Node(id=i, location=(lon, lat), tags=t, version=1)
    W = lambda i, n, **t: osmium.osm.mutable.Way(id=i, nodes=n, tags={k.replace("__", ":"): v for k, v in t.items()}, version=1)
    with osmium.SimpleWriter(mappa) as w, osmium.SimpleWriter(punti) as p:
        for i in range(51): w.add_node(N(1 + i, 24.0, 46.0 + i * 100 * M))                          # DN7: 5 km verso nord
        for i in range(51): w.add_node(N(101 + i, 24.0003, 46.0 + i * 100 * M))                     # una strada comunale a 23 m
        for i in range(21): w.add_node(N(201 + i, 24.1, 46.0 + i * 100 * M)); w.add_node(N(301 + i, 24.1002, 46.0 + i * 100 * M))       # due carreggiate a 15 m
        w.add_way(W(1, list(range(1, 31)), highway="primary", ref="DN7", name="Lunga")); w.add_way(W(2, [30, 31], highway="primary", ref="DN7", bridge="yes"))
        w.add_way(W(3, list(range(31, 52)), highway="primary", ref="DN7", maxweight="3.5")); w.add_way(W(4, list(range(101, 152)), highway="residential"))
        w.add_way(W(5, list(range(201, 222)), highway="trunk", ref="S8", oneway="yes")); w.add_way(W(6, list(range(321, 300, -1)), highway="trunk", ref="S8", oneway="yes"))
        w.add_relation(osmium.osm.mutable.Relation(id=1, members=[("w", 1, "from"), ("n", 30, "via"), ("w", 2, "to")], tags={"type": "restriction", "restriction": "no_u_turn"}, version=1))
        for i, m in enumerate((500, 1500, 4500)): p.add_node(N(900 + i, 24.0001, 46.0 + m * M, highway="milestone", distance=str(10 + m / 1000)))
    D = lambda i, **k: {"id": f"x:{i}", "fonte": "x", "verso": 0, "tipo": "massa", "eccetto": None, **k}
    linea = [[24.1, 46.0 + 300 * M], [24.1, 46.0 + 1200 * M]]
    json.dump({"divieti": [D("tratto", strada="DN7", km=[11.0, 12.0], t=7.5, eccetto="non detto"), D("ponte", strada="DN7", km=[12.96, 12.96], t=10), D("più alto", strada="DN7", km=[13.5, 14.0], t=12),
                           D("due carreggiate", strada="S8", linee=[linea], t=7.5), D("finisce presto", strada="DN7", km=[10.2, 10.6], t=5, fino="2000-01-01"), D("altrove", strada="DN99", km=[1, 2], t=5)]}, open(elenco, "w"))
    colloca.principale(mappa, punti, elenco, fuori, rap)
    ww, rel = {}, 0
    for o in osmium.FileProcessor(fuori):
        if o.is_way(): ww.setdefault(o.id, []).append(([n.ref for n in o.nodes], {t.k: t.v for t in o.tags}))
        if o.is_relation(): rel += 1
    assert rel == 1 and set(ww) == {1, 2, 3, 4, 5, 6}
    # la strada divisa in tre pezzi con lo stesso numero, che si toccano, e il nome resta
    assert [n for n, _ in ww[1]] == [list(range(1, 12)), list(range(11, 22)), list(range(21, 31))], ww[1]
    assert [t.get("maxweight") for _, t in ww[1]] == [None, "7.5", None] and ww[1][1][1]["maxweight:conditional"] == "none @ destination" and all(t["name"] == "Lunga" for _, t in ww[1])
    assert ww[2][0][1]["maxweight"] == "10" and "maxweight:conditional" not in ww[2][0][1]              # il ponte vicino, non i metri attorno
    assert len(ww[3]) == 1 and ww[3][0][1]["maxweight"] == "3.5"                                        # la mappa era già più stretta
    assert len(ww[4]) == 1 and "maxweight" not in ww[4][0][1]                                           # la comunale accanto non c'entra
    for i in (5, 6): assert [t.get("maxweight") for _, t in ww[i]] == [None, "7.5", None], (i, ww[i])     # tutte e due le carreggiate
    esiti = {l.split("\t")[1]: l.split("\t")[0] for l in open(rap, encoding="utf8").read().splitlines()[1:]}
    assert esiti["x:altrove"] == "non collocato" and "x:finisce presto" not in esiti and esiti["x:tratto"] == "collocato", esiti


def prova_smentito():
    """Un limite della mappa più lungo del tratto dell'ordinanza (L237 a Glanegg): si toglie solo lì, solo se è proprio quello e solo dalla strada con quel numero."""
    import osmium
    q = tempfile.mkdtemp(); mappa, fuori, elenco, rap = (os.path.join(q, n) for n in ("m.osm.pbf", "f.osm.pbf", "d.json", "r.tsv"))
    W = lambda i, n, **t: osmium.osm.mutable.Way(id=i, nodes=n, tags={"highway": "secondary", **{k.replace("__", ":"): v for k, v in t.items()}}, version=1)
    with osmium.SimpleWriter(mappa) as w:
        for s in range(3):
            for i in range(41): w.add_node(osmium.osm.mutable.Node(id=100 * s + 1 + i, location=(13 + s * .0002, 47 + i * 100 * M), version=1))
        w.add_node(osmium.osm.mutable.Node(id=501, location=(13, 47 + 1999 * M), version=1))            # un pezzetto di 1 m: rimasto col vecchio limite chiudeva tutta la L237
        w.add_way(W(1, list(range(1, 21)), ref="L 1", maxweight="7.5", trailer="no")); w.add_way(W(2, [20, 501, 21], ref="L 1", bridge="yes", maxweight="7.5")); w.add_way(W(3, list(range(21, 32)), ref="L 1", maxweight="7.5", maxweight__conditional="none @ destination"))
        w.add_way(W(4, list(range(31, 42)), ref="L 1", maxweight="5")); w.add_way(W(5, list(range(101, 142)), maxweight="7.5")); w.add_way(W(6, list(range(201, 242)), ref="L 2", maxweight="7.5"))
    L = lambda a, b: [[[13, 47 + a * M], [13, 47 + b * M]]]; D = lambda i, a, b, **k: {"id": f"x:{i}", "fonte": "x", "strada": "L1", "verso": 0, "tipo": "massa", "eccetto": None, "linee": L(a, b), **k}
    def giro(*righe):
        json.dump({"divieti": list(righe)}, open(elenco, "w")); detto = io.StringIO()
        with contextlib.redirect_stdout(detto): colloca.principale(mappa, None, elenco, fuori, rap)
        out = {}
        for o in osmium.FileProcessor(fuori, osmium.osm.WAY): out.setdefault(o.id, []).append((len(o.nodes) - 1, {t.k: t.v for t in o.tags if t.k not in ("highway", "ref", "bridge", "trailer")}))
        return out, detto.getvalue()
    togli = D("tolto", 1000, 4000, tipo="smentito", togli={"maxweight": "7.5"}, attesi=2000); sette = {"maxweight": "7.5"}
    o, detto = giro(togli, D("zona", 1000, 1500, t=25), D("vero", 2500, 2800, t=7.5, chi=["agricoli"]))
    # la strada prima del tratto resta com'era; poi il 25 t che il 7,5 t copriva; poi niente, ponte compreso; e il 7,5 t vero torna nel suo pezzo, senza la deroga della mappa
    assert o[1] == [(10, sette), (5, {"maxweight": "25"}), (4, {})] and o[2] == [(2, {})], o
    assert o[3] == [(5, {}), (3, {"maxweight": "7.5", "nm:except": "7.5 agricoli"}), (2, {})], o[3]
    # il 5 t non è quello smentito; la strada senza numero e quella con un altro numero, a 15 e 30 m, non c'entrano
    assert o[4] == [(10, {"maxweight": "5"})] and o[5] == [(40, sette)] and o[6] == [(40, sette)] and "tolto da 2000 m" in detto and "AVVISO" not in detto, (o, detto)
    assert "x:tolto" in open(rap).read() and open(rap).read().count("\ntolto\t") == 1
    # se nella mappa non c'è più, o è cambiato, lo si dice a una persona, e non si tocca niente
    o, detto = giro(D("tolto", 3000, 4000, tipo="smentito", togli={"maxweight": "7.5"}, attesi=1000)); assert "AVVISO x:tolto: tolti 0 m su 1000" in detto and o[4] == [(10, {"maxweight": "5"})], detto


def prova_smentito_ai_capi():
    """Togliere un limite apre una strada: mai oltre il capo del tratto (sulla L217 il portale da 3,5 m sta 5 m dopo), né su un tornante, né su un limite scritto diverso."""
    import osmium
    q = tempfile.mkdtemp(); mappa, fuori, elenco = (os.path.join(q, n) for n in ("m.osm.pbf", "f.osm.pbf", "d.json")); cento = range(0, 1001, 100)
    vie = {  # numero: (punti in metri, etichette, linea del tratto, metri attesi, segmenti tolti)
        1: ([(0, y) for y in (*cento, 1005, 1010, 1100)], {}, [(0, 0), (0, 1000)], 1000, 10),                     # segmenti corti dopo il capo: la metà del primo sta a 2,5 m
        2: ([(0, y) for y in cento] + [(18, y) for y in range(1000, 400, -100)], {}, [(0, 0), (0, 1000)], 1000, 10),      # un tornante che torna indietro a 18 m
        3: ([(0, y) for y in (0, 500, 1000, 1600)], {}, [(0, 0), (0, 1310)], 1000, 2),                             # un segmento lungo a cavallo del capo resta chiuso
        4: ([(0, y) for y in (0, 200, 400, 405, 500)], {}, [(0, 0), (0, 400), (0, 400)], 400, 2),                  # il punto finale doppio non nasconde il capo
        5: ([(0, y) for y in (0, 200, 400)], {"maxweight:conditional": "3.5 @ (22:00-06:00)"}, [(0, 0), (0, 400)], 400, 2),      # il divieto di notte è un altro e resta
        6: ([(0, y) for y in (0, 200, 400)], {"maxweight": "7.5 t"}, [(0, 0), (0, 400)], 400, 0),                  # scritto in un altro modo: resta chiusa, e lo si dice
        7: ([(0, y) for y in (0, 200, 400)], {}, [], 400, 0),                                                      # senza linea non si ferma tutto il resto
        8: ([(3, y) for y in (0, 200, 400)], {"ref": "L 99"}, [(0, 0), (0, 400)], 0, 0)}                           # la complanare a 3 m ha un altro numero
    P = lambda n, x, y: (13 + n * .01 + x * M / .682, 47 + y * M)
    with osmium.SimpleWriter(mappa) as w:
        for n, (punti, *_) in vie.items():
            for i, p in enumerate(punti): w.add_node(osmium.osm.mutable.Node(id=100 * n + i, location=P(n, *p), version=1))
        for n, (punti, t, *_) in vie.items(): w.add_way(osmium.osm.mutable.Way(id=n, nodes=[100 * n + i for i in range(len(punti))], tags={"highway": "secondary", "ref": f"L {n}", "maxweight": "7.5", **t}, version=1))
    json.dump({"divieti": [{"id": f"x:{n}", "fonte": "x", "strada": f"L{n}", "verso": 0, "tipo": "smentito", "eccetto": None, "togli": {"maxweight": "7.5"}, "attesi": m, "linee": [[P(n, *p) for p in l]] if l else []}
                           for n, (_, _, l, m, _) in vie.items()]}, open(elenco, "w")); detto = io.StringIO()
    with contextlib.redirect_stdout(detto): colloca.principale(mappa, None, elenco, fuori, os.path.join(q, "r.tsv"))
    tolti = dict.fromkeys(vie, 0); resta = {}
    for o in osmium.FileProcessor(fuori, osmium.osm.WAY):
        if "maxweight" not in o.tags: tolti[o.id] += len(o.nodes) - 1; resta[o.id] = o.tags.get("maxweight:conditional"); assert o.nodes[0].ref == 100 * o.id, o
    assert tolti == {n: x[4] for n, x in vie.items()} and resta[5] == "3.5 @ (22:00-06:00)", (tolti, resta)
    assert [r.split(":")[1] for r in detto.getvalue().splitlines() if r.startswith("AVVISO x:")] == ["6", "7"], detto.getvalue()


def prova_smentito_come_mai_scritto():
    """Tolto il limite, i divieti ufficiali devono cadere come su una mappa che non l'ha mai avuto: leggere ancora le etichette vecchie, in un punto qualunque
    del giro, lascerebbe deroghe senza limite o chiuderebbe chi ha la deroga della zona."""
    import osmium
    q = tempfile.mkdtemp(); fuori, elenco, rap = (os.path.join(q, n) for n in ("f.osm.pbf", "d.json", "r.tsv"))
    L = lambda n, *t: [[[13 + n * .01, 47 + a * M], [13 + n * .01, 47 + b * M]] for a, b in t]
    D = lambda n, *t, **k: {"id": f"x:{n}{k.get('verso', '')}", "fonte": "x", "strada": f"L{n}", "verso": 0, "tipo": "massa", "eccetto": "destinazione", "linee": L(n, *t), **k}
    zona = {"gruppo": "g", "zona": {"Z": ["AT-1"], "Q": ["AT-1"]}}
    righe = [D(1, (0, 1000), t=3.5, solo_camion=True, **zona), D(2, (0, 1000), t=None, tipo="camion", **zona), D(3, (0, 1000), t=12, verso=1), D(3, (0, 1000), t=12, verso=-1),
             D(4, (0, 1000), t=7.5, solo_camion=True), D(5, (0, 400), (500, 1000), t=7.5, solo_camion=True), D(6, (0, 1000), t=7.5), D(7, (0, 1000), t=5, eccetto=None), D(8, (0, 1000), t=18, eccetto=None, orari="22:00-06:00")]
    esiti = []
    for tag, tolti in (({}, []), ({"maxweight": "7.5"}, [D(n, (0, 1000), tipo="smentito", togli={"maxweight": "7.5"}, attesi=1000) for n in range(1, 9)])):
        mappa = os.path.join(q, f"m{len(tag)}.osm.pbf")
        with osmium.SimpleWriter(mappa) as w:
            for n in range(1, 9):
                for i in range(11): w.add_node(osmium.osm.mutable.Node(id=100 * n + i, location=(13 + n * .01, 47 + i * 100 * M), version=1))
            for n in range(1, 9): w.add_way(osmium.osm.mutable.Way(id=n, nodes=[100 * n + i for i in range(11)], tags={"highway": "secondary", "ref": f"L {n}", **tag}, version=1))
        json.dump({"divieti": righe + tolti, "zone": {"AT-1": {"poligoni": []}}}, open(elenco, "w"))
        with contextlib.redirect_stdout(io.StringIO()): colloca.principale(mappa, None, elenco, fuori, rap)
        esiti.append(([(o.id, [x.ref for x in o.nodes], {t.k: t.v for t in o.tags}) for o in osmium.FileProcessor(fuori, osmium.osm.WAY)], [r for r in open(rap) if not r.startswith("tolto")]))
    assert esiti[0][0] == esiti[1][0], [x for x in zip(*(e[0] for e in esiti)) if x[0] != x[1]]
    assert esiti[0][1] == esiti[1][1] and "nm:zone" in str(esiti[0]), "il rapporto è diverso"


def prova_giro_zone():
    """Dall'elenco al file: ogni zona scritta su una strada deve avere il suo confine accanto alla mappa. Senza, il motore non crede alla deroga."""
    import osmium
    assert colloca.codici_zone("-1 7.5 Z:AT/Q:AT-506,DE-09172|0 12 -|1 7.5 ZQ:AT-5,AT") == {"AT", "AT-506", "DE-09172", "AT-5"} and not colloca.codici_zone("0 3.5 -")
    q = tempfile.mkdtemp(); mappa, punti, fuori, elenco, rap = (os.path.join(q, n) for n in ("m.osm.pbf", "p.osm.pbf", "f.osm.pbf", "d.json", "r.tsv"))
    N = lambda i, lon, lat: osmium.osm.mutable.Node(id=i, location=(lon, lat), version=1)
    with osmium.SimpleWriter(mappa) as w, osmium.SimpleWriter(punti) as p:
        for s in range(5):
            for i in range(21): w.add_node(N(100 * s + 1 + i, 12.5 + s / 10, 47.2 + i * 100 * M))
            w.add_way(osmium.osm.mutable.Way(id=s + 1, nodes=list(range(100 * s + 1, 100 * s + 22)), tags={"highway": "primary", "ref": f"B{s + 1}", **({"maxweightrating:hgv": "7.5"} if s == 4 else {})}, version=1))
        p.add_node(N(999, 12.5, 47.2))
    dati = raccogli.at_zone(); D = lambda s, zona: {"id": f"x:{s}", "fonte": "x", "strada": f"B{s + 1}", "verso": 0, "tipo": "massa", "t": 7.5, "eccetto": "destinazione", "gruppo": "a", "zona": zona,
                                                 "linee": [[[12.5 + s / 10, 47.2], [12.5 + s / 10, 47.2 + 2000 * M]]]}
    zone = [{"Z": ["AT", "DE-09172"], "Q": ["AT", "DE-09172"]}, {"Z": ["AT-506"]}, None]
    # la quarta vieta solo chi è fuori dalla zona (B158): il limite e chi passa li dice `nm:except`, perché il peso non è scritto. La quinta è vietata anche di
    # notte, senza deroga: il divieto a ore sta a parte e non toglie al 7,5 t della mappa la deroga dell'ordinanza (B96 da Tamsweg a St. Michael)
    altri = [{**D(3, {"Z": ["AT"], "Q": ["AT"]}), "t": 3.5, "solo_camion": True, "solo_zona": True}, D(4, None), {**D(4, None), "id": "x:notte", "tipo": "camion", "t": None, "eccetto": None, "orari": "22:00-06:00", "chi": ["residenti"]}]
    json.dump({"divieti": [D(s, z) for s, z in enumerate(zone)] + altri, "zone": {"_fonti": dati["_fonti"], **dati["zone"]}}, open(elenco, "w"))
    colloca.principale(mappa, punti, elenco, fuori, rap)
    scritte = {o.id: o.tags.get("nm:zone") for o in osmium.FileProcessor(fuori) if o.is_way()}
    assert scritte == {1: "0 7.5 ZQ:AT,DE-09172", 2: "0 7.5 Z:AT-506", 3: None, 4: "0 3.5 ZQ:AT", 5: None}, scritte
    t = {o.id: {k.k: k.v for k in o.tags if k.k not in ("highway", "ref", "nm:zone")} for o in osmium.FileProcessor(fuori) if o.is_way()}
    assert t[4] == {"nm:except": "3.5 locale"} and t[5] == {"maxweightrating:hgv": "7.5", "maxweightrating:hgv:conditional": "none @ destination", "hgv:conditional": "no @ (22:00-06:00)", "nm:except": "7.5 locale|0 residenti"}, t
    f = json.load(open(os.path.join(q, "zone-camion.json"), encoding="utf8"))
    assert {k for k in f if not k.startswith("_")} == {"AT", "AT-506", "DE-09172"} and f["AT"]["nome"] and all(f[k]["poligoni"] for k in f if not k.startswith("_")), list(f)
    # una zona senza confine si dice, ma i divieti si mettono lo stesso
    json.dump({"divieti": [D(0, zone[0])], "zone": {"DE-09172": dati["zone"]["DE-09172"]}}, open(elenco, "w")); detto = io.StringIO()
    with contextlib.redirect_stdout(detto): colloca.principale(mappa, punti, elenco, fuori, rap)
    assert "AVVISO zone delle deroghe senza confini, non valgono: AT\n" in detto.getvalue(), detto.getvalue()
    assert [o.tags.get("maxweight") for o in osmium.FileProcessor(fuori) if o.is_way() and o.id == 1] == ["7.5"]


if __name__ == "__main__":
    male = 0
    for n, f in list(globals().items()):
        if n.startswith("prova_"):
            try: f(); print("bene ", n[6:])
            except Exception as e: male += 1; print("MALE ", n[6:], type(e).__name__, e)
    sys.exit(bool(male))
