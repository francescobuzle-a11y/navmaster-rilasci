#!/usr/bin/env python3
"""Prove della raccolta dei confini su pagine finte, fatte come quelle vere: python3 tools/confini/prove.py"""
import contextlib, io, json, os, sys, unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import raccogli as R

ORA = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)
NOTI = {"transit": [{"country": "belarus", "state": "avoid", "vehicles": "hgv", "checked": "2026-12-26", "reason": "divieto", "source": "x"}]}


def polonia_by(sospesi="Połowce, Sławatycze", data="2026-12-26", coda=""):
    frase = f"<b>Czasowo zawieszony ruch graniczny</b> w następujących <b>przejściach granicznych:</b><br/>- granica z Białorusią: {sospesi} <br/>" if sospesi else ""
    return (f"<table><tr><td>Stan na:</b><br/>{data}</td></tr><tr><td>Kuźnica&nbsp;</td><td>Bobrowniki</td><td>Połowce</td><td>Koroszczyn<br/>(Kukuryki)</td>"
            f"<td>Terespol</td><td>Sławatycze</td></tr></table>{frase}{coda}Szacunkowe czasy oczekiwania aktualizowane są 8 razy na dobę")


def polonia_ua(frase="Od dnia 27.06.2022 r. <b>w Dorohusku</b> został zawieszony ruch osobowy.", data="2026-12-26"):
    pesi = "".join(f"<td>&nbsp;{p}&nbsp;<br/>0:00</td>" if p else "<td>&nbsp;</td>" for p in
                   (">7,5T DMC", "≤7,5T DMC", "≤7,5T DMC", ">7,5T DMC", "≤7,5T DMC", ">7,5T DMC", ">7,5T DMC", "", "≤7,5T DMC"))
    nomi = "".join(f"<td>{n}</td>" for n in ("Dorohusk", "Zosin", "Dołhobyczów", "Hrebenne", "Budomierz", "Korczowa", "Medyka", "Malhowice", "Krościenko"))
    return f"<table><tr><td>Stan na: {data}</td></tr><tr>{nomi}</tr><tr><td><img src='/images/ciezarowka.png'/>czas</td>{pesi}</tr></table>{frase} Szacunkowe czasy"


SOLO_AUTO = ("sighetu marmatiei", "vicovu de sus", "racovat", "bumbata", "radauti prut", "foeni", "lunga", "moldova noua", "portile de fier ii", "valcani")
POSTI = {n: (44 + i * .2, 21 + i * .3) for i, n in enumerate(n for l in R.ROMANIA.values() for n in l)}


def romania(mezzo, blu=(), senza=()):
    nomi = [n for n in POSTI if n not in senza and (mezzo == "1" or n not in SOLO_AUTO)]
    return "var markers = [" + ",".join(
        '{ "title": \'%s\', "lat": \'%s\', "lng": \'%s\', "description": \'<b>x</b>\', "marker_color": \'%s\' }' % (n, *POSTI[n], "blue" if n in blu else "green") for n in nomi) + "];"


def lituania(chiusi=(("54.72", "25.74"), ("55.28", "20.96")), fine="2026-12-31T23:00:00+02:00"):
    altri = [{"description": "Kelio darbai", "location": {"polyline": "55 24"}} for _ in range(40)]
    return json.dumps(altri + [{"description": "Pasienio punkto uždarymas Vyriausybės nutarimu.", "endTime": fine, "location": {"polyline": f"54.0 25.0 {a} {o}"}} for a, o in chiusi])


def lettonia(*nomi):
    return "<h2>Terehova</h2> (To the Russian Federation) Working hours: 24/7" + "".join(f"<h2>{n}</h2> (To the Republic of Belarus) Working hours: 24/7 Address" for n in nomi)


def gb(testo, avviso=("avoid_all_travel_to_parts",)):
    return json.dumps({"details": {"alert_status": list(avviso), "parts": [{"body": f"<p>{testo}</p>"}]}})


def pagine(**altre):
    p = {"pl-by": polonia_by(), "pl-ua": polonia_ua(), "ro-11": romania("1"), "ro-12": romania("1"), "ro-21": romania("2"), "ro-22": romania("2"),
         "lt": lituania(), "lv": lettonia("Pāternieki"), "gb-ukraine": gb("Ukraine’s border with Belarus is currently closed."),
         "gb-belarus": gb("x", ["avoid_all_travel_to_whole_country"]), "gb-moldova": gb("All border crossings between Ukraine and Transnistria are temporarily closed.")}
    p.update({k.replace("_", "-"): v for k, v in altre.items()})
    return p


def giro(p, ora=ORA, prima=None, proposta=None):
    def leggi(n):
        if p[n] is None:
            raise R.Illeggibile("non risponde")
        return p[n]
    with contextlib.redirect_stderr(io.StringIO()):
        return R.raccogli(leggi, ora, prima, proposta, NOTI)


def di(e, *tra, stato="closed"):
    return [r for r in R.righe(e["stato"]) if sorted(r.get("between") or [r.get("country")]) == sorted(tra) and r["state"] == stato]


class Prove(unittest.TestCase):
    def test_giorno_normale(self):
        e = giro(pagine())
        self.assertEqual([], e["avvisi"])
        self.assertTrue(e["pubblica"])
        self.assertEqual([[51.765, 23.595], [52.4752, 23.3572]], sorted(r["at"] for r in di(e, "poland", "belarus")))
        self.assertEqual([([51.1813, 23.8016], "car")], [(r["at"], r["vehicles"]) for r in di(e, "poland", "ukraine")])
        self.assertEqual(4, len(di(e, "poland", "ukraine", stato="avoid")), "fino a 7,5 t")
        self.assertEqual([[54.72, 25.74]], [r["at"] for r in di(e, "lithuania", "belarus")], "Nida è verso la Russia")
        self.assertEqual([[55.716, 26.8768]], [r["at"] for r in di(e, "latvia", "belarus")])
        self.assertEqual([None], [r.get("at") for r in di(e, "ukraine", "belarus")])
        self.assertEqual(6, len(di(e, "ukraine", "moldova")))
        self.assertEqual(1, len(di(e, "ukraine", stato="avoid")))
        self.assertEqual(len(SOLO_AUTO), len([r for r in R.righe(e["stato"]) if r["reason"] == "valico non per camion"]))

    def test_polonia_chiude_tutto_e_riapre(self):
        tutti = "Kuźnica, Bobrowniki, Połowce, Koroszczyn, Terespol, Sławatycze"
        e = giro(pagine(pl_by=polonia_by(tutti)))
        intero = [r for r in di(e, "poland", "belarus") if "at" not in r]
        self.assertEqual(1, len(intero))
        self.assertNotIn("vehicles", intero[0])
        self.assertEqual([], di(giro(pagine(pl_by=polonia_by(""))), "poland", "belarus"), "riaperti: nessuna riga")
        # tutti quelli dove passano i camion: chiuso ai camion, le auto passano ancora da Terespol
        e = giro(pagine(pl_by=polonia_by("Kuźnica, Bobrowniki, Połowce, Kukuryki")))
        self.assertEqual(["hgv"], [r.get("vehicles") for r in di(e, "poland", "belarus") if "at" not in r])

    def test_polonia_frase_nuova(self):
        e = giro(pagine(pl_by=polonia_by(coda="Zawieszono odprawy na wszystkich przejściach. ")))
        self.assertTrue(any("non sa leggere" in a for a in e["avvisi"]), e["avvisi"])
        self.assertEqual(2, len(di(e, "poland", "belarus")), "quello che si capisce resta")

    def test_romania(self):
        e = giro(pagine(ro_11=romania("1", ["siret"]), ro_12=romania("1", ["siret"]), ro_21=romania("2", ["siret"]), ro_22=romania("2", ["siret", "halmeu"])))
        self.assertEqual([(list(map(lambda x: round(x, 5), POSTI["siret"])), None)], [(r["at"], r.get("vehicles")) for r in di(e, "romania", "ukraine")])
        self.assertTrue(any(r["reason"] == "traffico sospeso in un senso" and r["vehicles"] == "hgv" for r in di(e, "romania", "ukraine", stato="avoid")))
        camion = [n for n in R.ROMANIA["ukraine"] if n not in SOLO_AUTO]
        e = giro(pagine(ro_21=romania("2", camion), ro_22=romania("2", camion)))
        self.assertEqual(["hgv"], [r.get("vehicles") for r in di(e, "romania", "ukraine") if "at" not in r])

    def test_lituania(self):
        due = (("54.547", "25.690"), ("54.274", "25.375"))
        self.assertEqual(1, len([r for r in di(giro(pagine(lt=lituania(due))), "lithuania", "belarus") if "at" not in r]))
        self.assertEqual(0, len([r for r in di(giro(pagine(lt=lituania(due[:1]))), "lithuania", "belarus") if "at" not in r]), "ne resta uno aperto")
        self.assertEqual([], di(giro(pagine(lt=lituania(fine="2026-12-01T00:00:00+02:00"))), "lithuania", "belarus"), "finita")

    def test_lettonia(self):
        self.assertEqual(3, len(di(giro(pagine(lv=lettonia())), "latvia", "belarus")), "i due valichi e il confine")
        self.assertEqual([], di(giro(pagine(lv=lettonia("Pāternieki", "Silene"))), "latvia", "belarus"))

    def test_avvisi_britannici(self):
        prima = giro(pagine())["stato"]
        poi = ORA + timedelta(hours=5)
        e = giro(pagine(gb_ukraine=gb("Ukraine’s border with Belarus has reopened.", [])), poi, prima)
        self.assertEqual([], di(e, "ukraine", "belarus"))
        self.assertEqual([], di(e, "ukraine", stato="avoid"), "finito l'avviso, si attraversa di nuovo")
        self.assertTrue(e["pubblica"])
        for frase in ("is open", "is now open", "reopened on 3 March 2027", "has been reopened", "was re-opened"):
            self.assertEqual([], di(giro(pagine(gb_ukraine=gb(f"Ukraine’s border with Belarus {frase}.")), poi, prima), "ukraine", "belarus"), frase)
        for frase in ("is not open", "is currently closed", "is temporarily closed", "is closed"):
            self.assertEqual(1, len(di(giro(pagine(gb_ukraine=gb(f"Ukraine’s border with Belarus {frase}.")), poi, prima), "ukraine", "belarus")), frase)
        self.assertEqual([], di(giro(pagine(gb_moldova=gb("All border crossings between Ukraine and Transnistria have reopened.")), poi, prima), "ukraine", "moldova"))
        # la frase sparisce senza dire che è riaperto: la riga resta, con la sua vecchia data
        e = giro(pagine(gb_ukraine=gb("Nothing about it.")), poi, prima)
        self.assertEqual([R.giorno(ORA)], [r["checked"] for r in di(e, "ukraine", "belarus")])

    def test_una_fonte_guasta_non_chiude_e_non_apre(self):
        prima = giro(pagine())["stato"]
        for rotta in (None, "<html>503</html>", polonia_by(data="2026-11-01"), polonia_by()[:120]):
            e = giro(pagine(pl_by=rotta), ORA + timedelta(hours=1), prima)
            self.assertEqual([], e["cambi"], rotta)
            self.assertFalse(e["pubblica"])
            self.assertEqual({R.giorno(ORA)}, {r["checked"] for r in di(e, "poland", "belarus")})
            self.assertEqual({R.giorno(ORA + timedelta(hours=1))}, {r["checked"] for r in di(e, "latvia", "belarus")})
        for nome in ("ro-22", "lt", "lv", "gb-moldova"):
            for rotta in (None, "", "[]", "<html></html>", "null", '{"details":{}}'):
                self.assertEqual([], giro(pagine(**{nome: rotta}), ORA, prima)["cambi"], (nome, rotta))
        # a lungo muta: si avvisa
        self.assertTrue(any(a.startswith("polonia: non si legge") for a in giro(pagine(pl_by=None), ORA + timedelta(days=4), prima)["avvisi"]))

    def test_nessuna_fonte(self):
        e = giro({k: None for k in R.PAGINE}, ORA + timedelta(days=2), giro(pagine())["stato"])
        self.assertFalse(e["pubblica"])
        self.assertEqual([], e["cambi"])
        e = giro({k: None for k in R.PAGINE}, ORA + timedelta(days=4), giro(pagine())["stato"])
        self.assertTrue(e["pubblica"], "muta da tanto: l'avviso si scrive nel file, così non si ripete ogni ora")
        self.assertEqual(len(R.Raccolta.FONTI), len(e["nuovi"]))
        self.assertEqual([], giro({k: None for k in R.PAGINE}, ORA + timedelta(days=4, hours=1), e["stato"])["nuovi"])

    def test_il_primo_file_vuole_tutte_le_fonti(self):
        for nome in R.PAGINE:
            self.assertFalse(giro(pagine(**{nome: None}))["pubblica"], nome)

    def test_troppi_cambi_aspettano_la_conferma(self):
        prima = giro(pagine())["stato"]
        chiudi = pagine(pl_by=polonia_by("Kuźnica, Bobrowniki, Połowce, Koroszczyn, Terespol, Sławatycze"), lv=lettonia(),
                        ro_11=romania("1", R.ROMANIA["serbia"]), ro_12=romania("1", R.ROMANIA["serbia"]))
        e = giro(chiudi, ORA + timedelta(hours=1), prima)
        self.assertFalse(e["pubblica"])
        e2 = giro(chiudi, ORA + timedelta(hours=2), prima, e["proposta"])
        self.assertTrue(e2["pubblica"], "la raccolta dopo dice lo stesso")
        self.assertIsNone(e2["proposta"])
        e3 = giro(dict(chiudi, lv=lettonia("Pāternieki")), ORA + timedelta(hours=2), prima, e["proposta"])
        self.assertFalse(e3["pubblica"], "dice un'altra cosa: si aspetta ancora")

    def test_quando_si_ripubblica(self):
        prima = giro(pagine())["stato"]
        self.assertFalse(giro(pagine(), ORA + timedelta(hours=19), prima)["pubblica"])
        self.assertTrue(giro(pagine(), ORA + timedelta(hours=20), prima)["pubblica"])

    def test_righe_a_mano_da_riguardare(self):
        self.assertTrue(any("riguardare" in a for a in giro(pagine(), ORA + timedelta(days=91))["avvisi"]))


if __name__ == "__main__":
    unittest.main()
