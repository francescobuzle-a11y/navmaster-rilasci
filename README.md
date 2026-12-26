# NavMaster — rilasci

Qui si costruiscono e si pubblicano i **dati offline** (mappe, grafi del motore, luoghi, indirizzi, autovelox)
e l'**APK** dell'app NavMaster. Il codice dell'app è in un repository privato: i workflow lo leggono
con una chiave di sola lettura (segreto `APP_DEPLOY_KEY`) e non lo pubblicano.

| Workflow | Cosa fa |
|---|---|
| `dati.yml` | mappa, POI, luoghi (OSM + Overture + Foursquare), indirizzi per Paese → release `dati-<paese>` (ogni mese) |
| `grafo-nm.yml` | grafo del motore [navmaster-engine](https://github.com/francescobuzle-a11y/navmaster-engine) → `nm.tar.gz` in `dati-<paese>` |
| `catalogo.yml` | `dati-catalogo/catalog.json`, l'elenco dei Paesi scaricabili |
| `autovelox.yml` | autovelox fissi e Tutor → release `autovelox` (ogni lunedì) |
| `voti-autovelox.yml` | risposte degli autisti sugli autovelox → `voti-autovelox` (ogni 4 ore) |
| `stato-valichi.yml` | confini chiusi o da evitare, dalle fonti ufficiali ([tools/confini](tools/confini/)) → release `stato-valichi` (spento: solo a mano) |
| `app.yml` | APK → release `app-N` (N = numero del run + 600) |

## Licenze dei dati

- © OpenStreetMap contributors, [ODbL](https://opendatacommons.org/licenses/odbl/)
- Overture Maps Foundation (CDLA Permissive 2.0 / ODbL secondo il tema)
- Foursquare Open Source Places (Apache 2.0)
- Elenchi ufficiali degli autovelox: data.gouv.fr (Licence Ouverte), DGT (CC BY 4.0), velox.mit.gov.it
- Pendenze: Copernicus GLO-90 DEM
