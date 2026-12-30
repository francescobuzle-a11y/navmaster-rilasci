"""Le zone delle deroghe austriache: «ausgenommen Zielverkehr Bezirk Zell am See» lascia passare solo chi arriva in quel distretto. Da qui nasce
at-zone.json.gz, che raccogli.py legge: per ogni testo le zone, e di ogni zona usata il confine ufficiale semplificato.

    python3 zone.py at-gem.json polbezirke.csv de-lan.json de-krs.json de-gem.json at-ooe.zip

I testi sono pochi e scritti a mano: la tabella è scritta a mano anche lei, e si ferma se un testo o un nome non corrisponde. Prudenza, prima di tutto:
una zona che manca fa allungare la strada, una di troppo manda un camion dove non può. Quindi solo le zone nominate per intero; niente se il testo le
restringe («südlich der B10», «Ortsteile», «entlang», a ore), se non dice se vale per chi arriva o per chi parte, o se non le nomina («div. Gemeinden»).
Se accanto alle zone nominate ne resta fuori qualcuna, alla voce si aggiunge RESTO, un codice senza confine: chi è nelle zone nominate passa, ma di tutti
gli altri il motore non può dire che sono di transito per certo (il ×100 dava 200 km di giro a chi scarica a Gröbming, 29/12/2026).
I testi che non sono qui non hanno zona, anche quelli nuovi."""
import csv, gzip, io, json, os, re, sys, zipfile

FONTI = ["Statistik Austria, Gliederung Österreichs in Gemeinden 1.1.2026, data.statistik.gv.at, CC BY 4.0", "© BKG 2026, VG250, dl-de/by-2-0, sg.geodatenzentrum.de"]
PASSO = 0.0004          # semplificazione del confine, in gradi: 30-45 m
CUCITO = 0.00015        # i confini di due comuni vicini sono arrotondati a 4 decimali: unendoli restano fessure

L, B, G, K, D = "Land:", "Bezirk:", "Gemeinde:", "Landkreis:", "GemeindeBY:"
SBG, AUT = L + "Salzburg", "Paese:Österreich"
RESTO = "?"             # il testo ne esenta altre che qui non ci sono
g = lambda s: [G + x.strip() for x in s.split(",")]
b = lambda s: [B + x.strip() for x in s.split(",")]
BGL = [K + "Berchtesgadener Land", K + "Traunstein"]
LUNGAU = b("Tamsweg, Murau, Murtal"); TELFS4 = g("Inzing, Hatting, Polling in Tirol, Flaurling"); WATTENS = g("Wattens, Wattenberg, Volders")
GOING = g("Going am Wilden Kaiser, Reith bei Kitzbühel, Oberndorf in Tirol"); SOLE = "Bad Goisern am Hallstättersee, Bad Ischl, Ebensee am Traunsee, Gosau, Hallstatt, Obertraun, St. Wolfgang im Salzkammergut, Steinbach am Attersee, Traunkirchen, Abtenau, Annaberg-Lungötz, St. Gilgen, Strobl, Rußbach am Paß Gschütt"

INN = [D + x for x in ("Kirchdorf a.Inn", "Julbach", "Simbach a.Inn", "Wittibreut", "Stubenberg", "Ering", "Kößlarn", "Malching")]
DURCH = " LKW-Durchfahrtverbot für Lastkraftfahrzeuge wenn das höchst zulässige Gesamtgewicht des Lastkraftfahrzeugs oder eines mitgeführten Anhängers 7,5t überschreitet"

# testo del GIP -> chi arriva (Z), chi parte (Q), tutti e due (ZQ)
GIP = {
    # Burgenland
    "BL LKW Ausnahme Gemeinde Bruck an der Leitha, Bruckneudorf und Höflein Zielverkehr": ("Z", g("Bruck an der Leitha, Bruckneudorf, Höflein")),
    "EU LKW Ausnahme Freistadt Eisenstadt, Freistadt Rust, Bezirk Eisenstadt-Umgebung und Mattersburg sowie den Kreis Sopron Zielverkehr": ("Z", b("Eisenstadt(Stadt), Rust(Stadt), Eisenstadt-Umgebung, Mattersburg") + [RESTO]),      # Sopron è in Ungheria
    "JE LKW Ausnahme Gemeinde A8385 Neuhaus am Klausenbach, A8385 Mühlgraben, A8384 Minihof-Liebau, A8383 Sankt Martin an der Raab Zielverkehr": ("Z", g("Neuhaus am Klausenbach, Mühlgraben, Minihof-Liebau, Sankt Martin an der Raab")),
    "MA LKW Ausnahme Gemeinde Mattersburg, Zagersdorf ...  Zielverkehr": ("Z", g("Mattersburg, Zagersdorf") + [RESTO]),
    "ND LKW Ausnahme Bezirk Neusiedl am See Zielverkehr": ("Z", b("Neusiedl am See")),
    "ND LKW Ausnahme Bezirk Neusiedl,Eisenstadt-U,Mattersb,Oberpullend,Oberwart,Eisenst,Rust Zielverkehr": ("Z", b("Neusiedl am See, Eisenstadt-Umgebung, Mattersburg, Oberpullendorf, Oberwart, Eisenstadt(Stadt), Rust(Stadt)")),
    "ND LKW Ausnahme Gemeinde Bruck an der Leitha und Bruckneudorf  Zielverkehr": ("Z", g("Bruck an der Leitha, Bruckneudorf")),
    "ND LKW Ausnahme Gemeinde Weiden am See Zielverkehr": ("Z", g("Weiden am See")),
    "OP LKW Ausnahme Bezirk Oberpullendorf Zielverkehr": ("Z", b("Oberpullendorf")),
    # Carinzia
    "WO - B70 Zielverkehr Bezirk Wolfsberg": ("Z", b("Wolfsberg")),
    "WO - B70 Zielverkehr Gemeinde Wolfsberg": ("Z", g("Wolfsberg")),
    "WO - B80 ausgenommen Zielverkehr: Bez: Wolfsberg": ("Z", b("Wolfsberg")),
    # Alta Austria. Il GIP non dice chi è esentato; lo dicono le ordinanze del distretto di Braunau del 27/04/2020, § 2 (land-oberoesterreich.gv.at,
    # Dokumente_BH_BR, lette il 28/12/2026): BHBR-2016-198940/155, -198930/170, -198966/119
    "B156_1" + DURCH: ("ZQ", [SBG] + b("Braunau") + INN),
    "B147_1" + DURCH: ("ZQ", [SBG] + b("Braunau, Ried, Vöcklabruck") + INN),
    "L505_1" + DURCH: ("ZQ", [SBG] + b("Braunau, Ried, Vöcklabruck") + INN),
    # Bassa Austria
    "BL Ausnahme Pellendorf,Lanzendorf Zielverkehr": ("Z", g("Lanzendorf") + [RESTO]),             # Pellendorf è una frazione di Himberg
    "BL LKW Ausnahme Bezirk Neusiedl am See Zielverkehr": ("Z", b("Neusiedl am See")),
    "BL LKW Ausnahme Bruck an der Leitha, Bruckneudorf und Höflein Zielverkehr": ("Z", g("Bruck an der Leitha, Bruckneudorf, Höflein")),
    "BL LKW Ausnahme Gem. Berg sowie Quellverkehr aus den Gem Hainburg u. Wolfsthal": ("Q", g("Hainburg a.d. Donau, Wolfsthal") + [RESTO]),          # di Berg non dice se arrivo o partenza
    "BL LKW Ausnahme Schwechat Zielverkehr": ("Z", g("Schwechat")),
    "BN - LKW AusnahmeQuellverkehr Münchendorf": ("Q", g("Münchendorf")),
    "BN LKW Ausnahme Zielverkehr Alland, Baden und Heiligenkreuz": ("Z", g("Alland, Baden, Heiligenkreuz")),
    "KR LKW Ausnahme Zielverkehr Grafenwörth": ("Z", g("Grafenwörth")),
    "KR LKW Ausnahme Zielverkehr Grafenwörth,Grafenegg,Hadersdorf-Kammern": ("Z", g("Grafenwörth, Grafenegg, Hadersdorf-Kammern")),
    # Tirolo
    "IL-Inzing_Hatting_Polling_Flauring_LKW Ausnahme Quellverkehr": ("Q", TELFS4),
    "IL-Inzing_Hatting_Polling_Flauring_LKW Ausnahme Zielverkehr": ("Z", TELFS4),
    "IL-Inzing_Hatting_Polling_Flauring_Oberhofen_Pfaffenhofen_LKW Ausnahme Quellverkehr": ("Q", TELFS4 + g("Oberhofen im Inntal, Pfaffenhofen")),
    "IL-Inzing_Hatting_Polling_Flauring_Oberhofen_Pfaffenhofen_LKW Ausnahme Zielverkehr": ("Z", TELFS4 + g("Oberhofen im Inntal, Pfaffenhofen")),
    "IL-Unterperfuss-ausgenommen Zielverkehr": ("Z", g("Unterperfuss")),
    "IL-Wattens,Wattenberg,Volders_ausgenommen Quellverkehr": ("Q", WATTENS),
    "IL-Wattens,Wattenberg,Volders_ausgenommen Zielverkehr": ("Z", WATTENS),
    "IL_Wattens_VoldersWattenberg_ausgenommen_Ziel": ("Z", WATTENS),
    "IL_Wattens_VoldersWattenberg_ausgenpmmen_Quell": ("Q", WATTENS),
    "IL-Zirl_und Pettnau ausgenommen Quellverkehr": ("Q", g("Zirl, Pettnau")),
    "IL-Zirl_und Pettnau ausgenommen Zielverkehr": ("Z", g("Zirl, Pettnau")),
    "KB-Going am Wilden Kaiser, Reiht bei Kitzbühel, Oberndorf, LKW Ausnahme Quellverkehr": ("Q", GOING),
    "KB-Going am Wilden Kaiser, Reiht bei Kitzbühel, Oberndorf, LKW Ausnahme Zielverkehr": ("Z", GOING),
    "KB-Hopfgarten_Westendorf_Brixen_im_Tale_Kirchberg_i_T_ausgenommen_Quellverkehr": ("Q", g("Hopfgarten im Brixental, Westendorf, Brixen im Thale, Kirchberg in Tirol")),
    "KB-Sankt Johann in Tirol, Fieberbrunn, Hochfilzen, Leogang_LKW Ausnahme Zielverkehr": ("Z", g("St. Johann in Tirol, Fieberbrunn, Hochfilzen, Leogang")),
    "KU-Wildschönau_LKW Ausnahme Quellverkehr": ("Q", g("Wildschönau")),
    "KU-Wildschönau_LKW Ausnahme Zielverkehr": ("Z", g("Wildschönau")),
    "KB LKW Ausnahme Bezirke Kitzbühel und div. Gemeinden in Kufstein Quellverkehr": ("Q", b("Kitzbühel") + [RESTO]),
    "KB LKW Ausnahme Bezirke Kitzbühel und div. Gemeinden in Kufstein Zielverkehr": ("Z", b("Kitzbühel") + [RESTO]),
    "KU LKW Ausnahme Gemeinde Bad Häring und Kirchbichl Quellgebiet": ("Q", g("Bad Häring, Kirchbichl")),
    "KU LKW Ausnahme Gemeinde Bad Häring und Kirchbichl Zielgebiet": ("Z", g("Bad Häring, Kirchbichl")),
    "KU LKW Ausnahme Gemeinde Kufstein Quellgebiet": ("Q", g("Kufstein")),
    "KU LKW Ausnahme Gemeinde Kufstein Zielgebiet": ("Z", g("Kufstein")),
    "KU LKW Ausnahme Gemeinde Kufstein und Thiersee Quellgebiet": ("Q", g("Kufstein, Thiersee")),
    "KU LKW Ausnahme Gemeinde Kufstein und Thiersee Zielgebiet": ("Z", g("Kufstein, Thiersee")),
    "KU LKW Ausnahme Gemeinde Münster Quellgebiet": ("Q", g("Münster")),
    "KU LKW Ausnahme Gemeinde Münster Zielgebiet": ("Z", g("Münster")),
    "RE LKW Ausnahme Gemeinde Musau  Quellverkehr": ("Q", g("Musau")),
    "RE LKW Ausnahme Gemeinde Musau  Zielverkehr": ("Z", g("Musau")),
    "SZ LKW Ausnahme Gemeinde Jenbach Quellverkehr": ("Q", g("Jenbach")),
    "SZ LKW Ausnahme Gemeinde Jenbach Zielverkehr": ("Z", g("Jenbach")),
    # Salisburgo. Il GIP abbrevia; il testo intero sta nell'elenco del Land del 28/07/2026 (salzburg.gv.at, lkw-fahrverbote.pdf, letto il 28/12/2026):
    # - B1, B147, B156, L101: «Bayern» sono gli otto comuni di INN, non tutta la Baviera; per la B178 i circondari di BGL
    # - B161, B165, B311, Felbertauernstraße (distretto di Zell am See, 30608/367-143/45-2007): passa anche «im österreichischen Binnenverkehr» e chi
    #   viaggia solo per caricare o scaricare «im Bundesgebiet». Resta vietato il transito: né partenza né arrivo in Austria o in BGL
    "JO - B159 ausgenommen Ziel- und Quellverkehr: Gem: Bischofshofen": ("ZQ", g("Bischofshofen")),
    "JO - B99 ausgenommen Ziel- und Quellverkehr: Gem: Eben im Pongau": ("ZQ", g("Eben im Pongau")),
    "S - B99 ausgenommen Ziel- und Quellverkehr: Pongau/Lungau": ("ZQ", b("St. Johann im Pongau, Tamsweg")),      # i due Gaue sono i due distretti
    "S - L107 ausgenommen Ziel- und Quellverkehr: Gem: Hof, Koppl, Ebenau, Adnet, Krispl, Faistenau, Hintersee": ("ZQ", g("Hof bei Salzburg, Koppl, Ebenau, Adnet, Krispl, Faistenau, Hintersee") + [RESTO]),      # e le parti di Hallein e Oberalm che non hanno un'altra strada
    "SL - B1 ausgenommen Ziel- und Quellverkehr: Gemeinden: Straßwalchen,Neumarkt,Lochen,Lengau / Bez: Vöcklabruck": ("ZQ", g("Straßwalchen, Neumarkt am Wallersee, Lochen am See, Lengau") + b("Vöcklabruck")),
    "SL - B1 ausgenommen Ziel- und Quellverkehr: Land Salzburg / OÖ-Bez: Braunau,Vöcklabruck,Ried / Bayern": ("ZQ", [SBG] + b("Braunau, Vöcklabruck, Ried") + INN),
    "SL - B147 ausgenommen Ziel- und Quellverkehr: Land: Salzburg / Bez: Braunau, Vöcklabruck, Ried/Innkreis": ("ZQ", [SBG] + b("Braunau, Vöcklabruck, Ried") + INN),
    "SL - B156 ausgenommen Ziel- und Quellverkehr: Land: Salzburg / Bez: Braunau /": ("ZQ", [SBG] + b("Braunau") + INN),
    "SL - L101 ausgenommen Ziel- und Quellverkehr: Land: Salzburg / Bez: Braunau, Vöcklabruck, Ried / Bayern": ("ZQ", [SBG] + b("Braunau, Vöcklabruck, Ried") + INN),
    "TA - B95 ausgenommen Ziel- und Quellverkehr Bezirke: Tamsweg, Murau, Murtal": ("ZQ", LUNGAU),
    "TA - B96 ausgenommen Ziel- und Quellverkehr Bezirke: Tamsweg, Murau, Murtal": ("ZQ", LUNGAU),
    "TA - B99 ausgenommen Ziel- und Quellverkehr: Bez: Tamsweg, Murau, Murtal": ("ZQ", LUNGAU),
    "TA - L212 ausgenommen Ziel- und Quellverkehr: Gem: St. Michael/Lungau, Zederhaus": ("ZQ", g("St. Michael im Lungau, Zederhaus")),
    "ZE - B161 ausgenommen Ziel- und Quellverkehr:  Bez: Zell/See  / Bayern: Berchtesgadener Land, Traunstein  (LK)": ("ZQ", [AUT] + BGL),
    "ZE - B165 ausgenommen Ziel- und Quellverkehr: Bez: Zell/See  / Bayern: Berchtesgadener Land, Traunstein": ("ZQ", [AUT] + BGL),
    "ZE - B178 ausgenommen Ziel- und Quellverkehr: Bez: Zell/See, Kitzbühel, Kufstein, Lienz / Bayern": ("ZQ", b("Zell am See, Kitzbühel, Kufstein, Lienz") + BGL),
    "ZE - B311 ausgenommen Ziel- und Quellverkehr:  Bez: Zell/See  / Bayern: Berchtesgadener Land, Traunstein": ("ZQ", [AUT] + BGL),
    "ZE - Felbertauernstraße ausgenommen Ziel- und Quellverkehr: Bez: Zell/See  / Bayern: Berchtesgaden, Traunstein": ("ZQ", [AUT] + BGL),
    # Stiria. Il distretto Bruck an der Mur è finito dentro Bruck-Mürzzuschlag, che è più grande
    "BM LKW Ausnahme Bezirk Bruck, Scheibbs, Lilienfeld  Zielverkehr": ("Z", b("Scheibbs, Lilienfeld") + [RESTO]),
    "HF LKW Ausnahme Bezirk Hartberg, Fürstenfeld, Weiz Zielverkehr": ("Z", b("Hartberg-Fürstenfeld, Weiz")),
    "HF LKW Ausnahme Bezirk Hartberg-Fürstenfeld und Weiz Zielverkehr": ("Z", b("Hartberg-Fürstenfeld, Weiz")),
    "LI LKW Ausnahme Gemeinde Aigen, Irnding ,Lassing  Zielverkehr": ("Z", g("Aigen im Ennstal, Lassing") + [RESTO]),        # Irdning è diventata più grande nel 2015
    "LI LKW Ausnahme Gemeinden Liezen,Spital,Windischgarsten,Rosenau Zielverkehr": ("Z", g("Liezen, Spital am Pyhrn, Windischgarsten, Rosenau am Hengstpaß")),
    "LI LKW Ausnahme div. Gemeinden. Bezirk St. Johann Zielverkehr": ("Z", b("St. Johann im Pongau") + [RESTO]),
    "MU LKW Ausnahme Bezirk Murau und St Veit an der Glan Zielverkehr": ("Z", b("Murau, Sankt Veit an der Glan")),
}
# i divieti che al GIP mancano, dall'elenco del Land Salisburgo (at-sbg.json): il testo è scritto in sbg.py
SALISBURGO = {
    "L102: ausgenommen Ziel- und Quellverkehr Land Salzburg, Bezirke Braunau, Vöcklabruck, Ried, acht bayerische Gemeinden": ("ZQ", [SBG] + b("Braunau, Vöcklabruck, Ried") + INN),
    "L242: ausgenommen Ziel- und Quellverkehr Land Salzburg, Bezirke Braunau, Vöcklabruck, Ried, acht bayerische Gemeinden": ("ZQ", [SBG] + b("Braunau, Vöcklabruck, Ried") + INN),
    # anche le frazioni Voregg e Moosegg di Scheffau, che non è tutta esentata
    "B159: ausgenommen Ziel- und Quellverkehr Kuchl, Golling, St. Koloman": ("ZQ", g("Kuchl, Golling an der Salzach, St. Koloman") + [RESTO]),
    "B320: gilt für Fahrten mit Quelle und Ziel außerhalb des Bundesgebietes": ("ZQ", [AUT]),
    "B158: gilt für Fahrten mit Quelle und Ziel außerhalb des Bundesgebietes": ("ZQ", [AUT]),
    "L227: gilt für Fahrten mit Quelle und Ziel außerhalb des Bundesgebietes": ("ZQ", [AUT]),
}
# colonna Ausnahmenl dell'elenco dell'Alta Austria (tagliata a 254 caratteri): come comincia
OOE = {
    "1)Fahrten im Ziel- und Quellverkehr in folgenden Gemeinden: a)Oberösterreich: Bad Goisern, Bad Ischl, Ebensee, Gosau, Hallstatt, Obertraun, St. Wolfgang, Steinbach a. A., Traunkirchen b)Salzburg: Abtenau, Annaberg-Lungötz, St.Gilgen, Strobl, Rußbach,": ("ZQ", g(SOLE) + [RESTO]),
    "1)Fahrten im Ziel- und Quellverkehr in folgenden Gemeinden: a)Oberösterreich: Bad Goisern, Bad Ischl, Ebensee, Gosau, Hallstatt, Obertraun, St. Wolfgang, Steinbach a. A., Traunkirchen b)Salzburg: Abtenau, Annaberg, St.Gilgen, Strobl, Rußbach, Fuschl,": ("ZQ", g(SOLE + ", Fuschl am See") + [RESTO]),
    "Fahrten im Ziel- oder Quellverkehr für den Bezirk Vöcklabruck, Straßwalchen, Neumarkt, Lochen und Lengau": ("ZQ", b("Vöcklabruck") + g("Straßwalchen, Neumarkt am Wallersee, Lochen am See, Lengau")),
    "Fahrten im Ziel- u. Quellverkehr (Ziel- u. Quellgebiet ist der gesamte Sprengel der Bezirkshauptmannschaft Schärding)": ("ZQ", b("Schärding") + [RESTO]),
    "Ziel- und Quellverkehr der Gemeinden Meggenhofen und Offenhausen": ("ZQ", g("Meggenhofen, Offenhausen")),
}


def spazi(s): return re.sub(r"\s+", " ", s or "").strip()


def zona(dati, testo):
    """Le zone di un testo: {"Z": [...], "Q": [...]}, o None. `dati` è at-zone.json.gz."""
    t = spazi(testo); return dati["testi"].get(t) or next((z for k, z in dati["inizi"].items() if t.startswith(k)), None)


def gruppo(testo):
    """Il testo senza dire se vale per chi arriva o per chi parte: lo stesso divieto, scritto due volte. A Wattens anche con due grafie."""
    if (testo or "").startswith(("IL-Wattens", "IL_Wattens")): return "il wattens"
    return re.sub(r"[\W_]+", " ", re.sub(r"ziel|quell|verkehr|gebiet", "", (testo or "").lower())).strip()


def main():
    import raccogli
    from shapely import make_valid
    from shapely.geometry import MultiPolygon, mapping, shape as forma_di
    from shapely.ops import unary_union
    shape = lambda g: make_valid(forma_di(g)).buffer(0)          # l'arrotondamento a 4 decimali incrocia qualche lato
    comuni, bez, lan, krs, gem, ooe = sys.argv[1:]; j = lambda p: json.load(open(p, encoding="utf8"))["features"]
    at = {f["properties"]["g_id"]: (f["properties"]["g_name"], shape(f["geometry"])) for f in j(comuni)}
    distretti = {r[4]: r[3] for r in csv.reader(open(bez, encoding="utf-8-sig"), delimiter=";") if len(r) > 4 and r[4].isdigit()}
    de = {f["properties"]["ags"]: (f["properties"]["gen"], f["properties"]["bez"], shape(f["geometry"])) for p in (lan, krs, gem) for f in j(p) if f["properties"]["gf"] == 4}
    def uno(cosa, trovati):
        if len(trovati) != 1: raise SystemExit(f"{cosa}: {trovati or 'non trovato'}")
        return trovati[0]
    def codice(z):
        if z == RESTO: return z
        tipo, nome = z.split(":")
        if tipo == "Paese": return {"Österreich": "AT"}[nome]
        if tipo == "Land": return {"Salzburg": "AT-5"}[nome]
        if tipo == "Bezirk": return "AT-" + uno(z, [k for k, n in distretti.items() if n == nome])
        if tipo == "Gemeinde": return "AT-" + uno(z, [k for k, (n, _) in at.items() if n == nome])
        return "DE-" + uno(z, [k for k, (n, t, _) in de.items() if n == nome and len(k) == (5 if tipo == "Landkreis" else 8) and (tipo != "Landkreis" or t == "Landkreis")])
    def forma(c):
        p, _, k = c.partition("-"); return de[k][2] if p == "DE" else unary_union([s for i, (_, s) in at.items() if i.startswith(k)])
    def nome(c):
        p, _, k = c.partition("-")
        if not k: return "Österreich"
        if p == "DE": return de[k][0] if len(k) != 5 else "Landkreis " + de[k][0]
        return "Land Salzburg" if k == "5" else "Bezirk " + distretti[k] if len(k) == 3 else at[k][0]
    qui = os.path.dirname(os.path.abspath(__file__)); testi = {spazi(r["nome"]) for r in json.load(gzip.open(os.path.join(qui, "at-gip.json.gz")))["divieti"]} | {spazi(r["testo"]) for r in json.load(open(os.path.join(qui, "at-sbg.json"), encoding="utf8"))["divieti"]}
    inizi = [spazi(r["Ausnahmenl"]) for r in raccogli.dbf(zipfile.ZipFile(ooe).read("LKW_FAHRVERBOTE.dbf"))]
    voce = lambda x: {k: sorted({codice(z) for z in x[1]}) for k in x[0]}
    out = {"_fonti": FONTI, "testi": {spazi(t): voce(x) for t, x in (GIP | SALISBURGO).items()}, "inizi": {spazi(t): voce(x) for t, x in OOE.items()}}
    if m := [t for t in out["testi"] if t not in testi] + [t for t in out["inizi"] if not any(x.startswith(t) for x in inizi)]: raise SystemExit("testi che non ci sono più: " + " | ".join(m))
    out["zone"] = {}
    for c in sorted({c for d in ("testi", "inizi") for v in out[d].values() for x in v.values() for c in x} - {RESTO}):
        intera = forma(c); s = intera.buffer(CUCITO).buffer(-CUCITO).simplify(PASSO); s = s if isinstance(s, MultiPolygon) else MultiPolygon([s])
        if not s.is_valid or abs(s.area / intera.area - 1) > .01: raise SystemExit(f"{c}: confine rovinato dalla semplificazione")
        out["zone"][c] = {"nome": nome(c), "poligoni": [[[[round(x, 5), round(y, 5)] for x, y in a] for a in p] for p in mapping(s)["coordinates"]]}
    b = json.dumps(out, ensure_ascii=False, separators=(",", ":")).encode()
    with open(os.path.join(qui, "at-zone.json.gz"), "wb") as f, gzip.GzipFile(fileobj=f, mode="wb", mtime=0, compresslevel=9) as z: z.write(b)
    print(f"{len(out['testi'])} testi del GIP e del Land Salisburgo e {len(out['inizi'])} dell'Alta Austria, {len(out['zone'])} zone, {sum(len(a) for x in out['zone'].values() for p in x['poligoni'] for a in p)} punti, {len(b) // 1024} KB")


if __name__ == "__main__":
    main()
