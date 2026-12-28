# NavTud — rilasci

Qui si costruiscono e si pubblicano i **dati offline** (mappe, grafi del motore, luoghi, indirizzi, autovelox)
e l'**APK** dell'app NavTud. Il codice dell'app è in un repository privato: i workflow lo leggono
con una chiave di sola lettura (segreto `APP_DEPLOY_KEY`) e non lo pubblicano.

| Workflow | Cosa fa |
|---|---|
| `dati.yml` | mappa, POI, luoghi (OSM + Overture + Foursquare), indirizzi per Paese → release `dati-<paese>` (ogni mese) |
| `grafo-nm.yml` | grafo del motore [navtud-engine](https://github.com/francescobuzle-a11y/navtud-engine) con i divieti ufficiali per i camion di 13 Paesi ([tools/divieti](tools/divieti/)) → `nm.tar.gz` in `dati-<paese>` |
| `catalogo.yml` | `dati-catalogo/catalog.json`, l'elenco dei Paesi scaricabili |
| `autovelox.yml` | autovelox fissi e Tutor → release `autovelox` (ogni lunedì) |
| `voti-autovelox.yml` | risposte degli autisti sugli autovelox → `voti-autovelox` (ogni 4 ore) |
| `stato-valichi.yml` | confini chiusi o da evitare, dalle fonti ufficiali ([tools/confini](tools/confini/)) → release `stato-valichi` (ogni ora) |
| `app.yml` | APK → release `app-N` (N = numero del run + 600) |

## Licenze dei dati

- © OpenStreetMap contributors, [ODbL](https://opendatacommons.org/licenses/odbl/)
- Overture Maps Foundation (CDLA Permissive 2.0 / ODbL secondo il tema)
- Foursquare Open Source Places (Apache 2.0)
- Elenchi ufficiali degli autovelox: data.gouv.fr (Licence Ouverte), DGT (CC BY 4.0), velox.mit.gov.it
- Pendenze: Copernicus GLO-90 DEM
- Divieti ufficiali per i camion, collocati sulle strade di OpenStreetMap e ridotti a quelli che toccano un camion:
  - Austria: Datenquelle gip.gv.at e Land Oberösterreich (CC BY 4.0)
  - Belgio: Agentschap Wegen en Verkeer, Fiandre (open data)
  - Estonia: Transpordiamet, Tark Tee ([CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/))
  - Francia: DiaLog e IGN BD TOPO (Licence Ouverte 2.0)
  - Germania: SEVAS, Renania Settentrionale-Vestfalia (dl-de/zero-2-0)
  - Italia: Provincia di Bolzano (CC0), Provincia di Pisa (CC BY 4.0), ordinanze ANAS (condizioni non indicate dalla fonte; copia con la data di lettura in `tools/divieti/it-anas.json`)
  - Lettonia: Latvijas Valsts ceļi (CC0)
  - Lituania: Via Lietuva (condizioni non indicate dalla fonte)
  - Norvegia: contiene dati sotto licenza NLOD resi disponibili da Statens vegvesen
  - Paesi Bassi: NDW e Rijkswaterstaat (CC0)
  - Romania: elenchi CESTRIN (condizioni non indicate dalla fonte); punti di km dalle mappe del rumore CNAIR (CC BY 4.0)
  - Spagna: Agencia Estatal Boletín Oficial del Estado (condizioni di riuso del BOE)
  - Ungheria: Magyar Közút (condizioni non indicate dalla fonte)
