# Apify per Zara e Amazon: codice pronto

Si legge solo se tra i tuoi strumenti c'è `COMPOSIO_REMOTE_WORKBENCH` (connettore Composio con Apify collegato). Non serve cercare l'Actor né lo strumento: niente `COMPOSIO_SEARCH_TOOLS`, niente schemi da leggere.

| Negozio | Actor | ID |
|---|---|---|
| Zara | `scrapewise~zara-scraper` | `9nhWXw7UPci4YzHiy` |
| Amazon | `alfalfa~amazon-product-scraper` | `yXsjBfM1dQOkdtlwy` |

**1. Lancia, aspetta e salva**, con una sola chiamata per tutti e due i negozi. Cambia solo la prima parte (termini, genere; togli il negozio non scelto):

```python
import json, io, time, contextlib
ZARA = ["trench", "cappotto"]                      # [] se Zara non è scelta
AMAZON = ["trench uomo beige", "cappotto uomo"]    # [] se Amazon non è scelta
SEZIONE = "MAN"                                    # WOMAN per donna

def api(metodo, via, q=None, body=None):
    with contextlib.redirect_stdout(io.StringIO()):
        r, e = proxy_execute(metodo, via, "apify", query_params=q, body=body)
    d = r.get("data", r) if isinstance(r, dict) else r
    return (d.get("data", d) if isinstance(d, dict) else d), e

giri = [("zara", "9nhWXw7UPci4YzHiy", 0.10, {"searchQueries": [t], "country": "it", "language": "it", "section": SEZIONE, "maxItems": 20}) for t in ZARA]
if AMAZON:
    giri.append(("amazon", "yXsjBfM1dQOkdtlwy", 0.40, {"keywords": AMAZON, "domain": "amazon.it", "maxItems": 20 if len(AMAZON) < 6 else 8, "scrapeDetails": True}))
AVVIO = time.time()
corse = []
for nome, attore, tetto, body in giri:
    d, e = api("POST", f"/acts/{attore}/runs", {"maxTotalChargeUsd": tetto}, body)
    corse.append((nome, d.get("id") if isinstance(d, dict) else None, e))

def raccogli(secondi=140):
    fine, dati, costo, stati = time.time() + secondi, {}, {}, {}
    for nome, run, e in corse:
        d = {}
        while run:
            d, e = api("GET", f"/actor-runs/{run}")
            d = d if isinstance(d, dict) else {}
            if d.get("status") not in ("READY", "RUNNING") or time.time() > fine:
                break
            time.sleep(5)
        stati.setdefault(nome, []).append(d.get("status") or f"non partita: {e}")
        costo[nome] = costo.get(nome, 0) + (d.get("usageTotalUsd") or 0)
        q = {"format": "json", "clean": "true"}
        if nome == "amazon":
            q["fields"] = "asin,title,brand,price,listPrice,stars,reviewsCount,seller,url,domain,detailsComplete,isSponsored,thumbnailImage,attributes,variantAttributes,variantDetails,features,description,productOverview"
        righe = api("GET", f"/datasets/{d['defaultDatasetId']}/items", q)[0] if d.get("defaultDatasetId") else []
        dati.setdefault(nome, []).extend(righe if isinstance(righe, list) else [])
    for nome, righe in dati.items():
        if {"READY", "RUNNING"} & set(stati[nome]):
            print(nome, stati[nome], "non finito: richiama raccogli()")
            continue
        json.dump(righe, open(f"/tmp/apify-{nome}.json", "w"))
        with contextlib.redirect_stdout(io.StringIO()):
            u, e = upload_local_file(f"/tmp/apify-{nome}.json")
        print(nome, stati[nome], len(righe), "righe, costo", round(costo[nome], 4), "USD, durata", int(time.time() - AVVIO), "s", (u or {}).get("s3_url") or e)
raccogli()
```

Se stampa `non finito`, richiama solo `raccogli()`: non rilanciare gli Actor, si pagherebbero due volte. Lo stesso se la chiamata va in timeout.

**2. Scarica e filtra sul computer**, con le stesse regole degli altri negozi:

`curl -sL '<url stampato>' -o <cartella>/apify-zara.json` e poi `zara.py apify --file <cartella>/apify-zara.json ... --costo <USD stampati> --durata <secondi stampati>` (uguale per `amazon.py`; senza `--durata` il log scrive `-`, non 0). Non stampare i prodotti nel workbench e non filtrarli lì: costerebbe testo e userebbe regole diverse.

**Zara: un'esecuzione per termine.** `maxItems` di quell'Actor vale per l'intera esecuzione: con più termini insieme il primo può consumare tutto il tetto e gli altri restano vuoti. Per Amazon invece `maxItems` vale per ogni termine, quindi basta un'esecuzione.
