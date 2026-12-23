#!/usr/bin/env python3
"""Cerca prodotti su Jack & Jones (jackjones.com/it-it, abbigliamento uomo) con richieste normali: la pagina categoria e le schede
contengono un JSON schema.org con composizione, colore, prezzo e disponibilita' per ogni taglia. Senza chiave, solo libreria standard.
Uso:
  jackjones.py product <URL della scheda>
  jackjones.py cerca --query "cardigan" [--tipo REGEX] [--categoria maglieria/cardigan] --taglia L --budget 100 \
        [--colori nero,blu] [--escludi REGEX] [--fibre 20] [--limite 20] [--max-schede 12] [--contatori CARTELLA]
`cerca` legge la categoria (una pagina, fino a circa 40 prodotti) e poi le schede dei prodotti che passano prezzo, colore e tipo, 3 alla volta.
Le pagine sono lente (10-50 secondi ciascuna). Al primo 403/429/503 o CAPTCHA si ferma: nessun nuovo tentativo, nessun aggiramento.
Stampa righe `titolo | prezzo | colore | composizione | taglia | vestibilita | link | immagine | collo | venditore`, INCOMPLETI e ESITO.
Uscita: 0 ok, 2 bloccato o pagina illeggibile (negozio FALLITO), 3 righe con dati mancanti.
"""
import concurrent.futures, gzip, json, os, re, sys, time, urllib.error, urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "zalando", "scripts"))
from zalando import UA, Blocco, argomenti, chiudi, mancanti, motivo_scarto, riga
from doppelganger import tipo_ok

BASE = "https://www.jackjones.com/it-it"
PAUSA = 1
LAVORI = 3  # schede lette insieme
# parole della richiesta -> pagine categoria del sito (le prime che combaciano)
CATEGORIE = (
    (r"cardigan", ["maglieria/cardigan"]),
    (r"dolcevita|collo alto|lupetto", ["maglieria/maglioni-a-collo-alto"]),
    (r"polo", ["maglieria/polo"]),
    (r"maglion|maglia|pullover|girocollo|scollo|maglieria", ["maglieria/maglioni", "maglieria/maglioni-a-collo-alto", "maglieria/cardigan"]),
    (r"camic", ["camicie"]),
    (r"chino", ["pantaloni/pantaloni-chino"]),
    (r"cargo", ["pantaloni/pantaloni-cargo"]),
    (r"jeans", ["jeans"]),
    (r"pantaloncin|bermuda", ["pantaloncini"]),
    (r"pantalon", ["pantaloni"]),
    (r"cappott", ["giacche/cappotti"]),
    (r"parka", ["giacche/parka"]),
    (r"bomber", ["giacche/bomber"]),
    (r"giacc|giubb", ["giacche"]),
    (r"felp", ["felpe"]),
    (r"t-?shirt|maglietta", ["t-shirt"]),
    (r"abit|completo|blazer", ["capi-di-sartoria/abiti"]),
)


def get(url):
    time.sleep(PAUSA)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip", "Accept-Language": "it-IT,it;q=0.9"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            raw = r.read()
            if r.headers.get("Content-Encoding") == "gzip":
                raw = gzip.decompress(raw)
    except urllib.error.HTTPError as e:
        if e.code in (403, 429, 503):
            raise Blocco(f"Jack & Jones: pagina bloccata (HTTP {e.code})")
        raise OSError(f"Jack & Jones: HTTP {e.code}")
    page = raw.decode("utf-8", "replace")
    if re.search(r"<title>\s*Access Denied|captcha-delivery|px-captcha|Verifying your connection", page, re.I):
        raise Blocco("Jack & Jones: controllo anti-robot")
    return page


def nodi(page):
    """Tutti gli oggetti dei JSON schema.org della pagina (anche dentro @graph), in ordine."""
    for x in re.findall(r"<script[^>]*ld\+json[^>]*>(.*?)</script>", page, re.S):
        try:
            pila = [json.loads(x)]
        except ValueError:
            continue
        while pila:
            y = pila.pop(0)
            if isinstance(y, list):
                pila[:0] = y
            elif isinstance(y, dict):
                yield y
                pila[:0] = [v for v in y.values() if isinstance(v, (dict, list))]


def elenco(page):
    """Prodotti della pagina categoria (ItemList schema.org): {id: dict}."""
    trovati = {}
    for y in nodi(page):
        if y.get("@type") == "ItemList":
            for li in y.get("itemListElement") or []:
                it = li.get("item") or {}
                o = it.get("offers") or {}
                if it.get("url") and it.get("identifier"):
                    trovati.setdefault(it["identifier"], {"nome": it.get("name", ""), "url": it["url"], "colore": (it.get("color") or "").lower(),
                                                          "prezzo": o.get("price"), "categoria": it.get("category", ""), "immagine": it.get("image") or ""})
    return trovati


def riga_desc(descr, chiave):
    m = re.search(rf"^\s*-\s*{chiave}\s*:\s*(.+)$", descr or "", re.I | re.M)
    return m.group(1).strip() if m else ""


def scheda(page, url):
    d = next((y for y in nodi(page) if y.get("@type") in ("ProductGroup", "Product")), None)
    if not d:
        return None
    pid = str(d.get("productID") or "")
    varianti = d.get("hasVariant") or [d]
    propri = [v for v in varianti if str(v.get("sku", "")).startswith(pid + ",")] or varianti  # il gruppo elenca anche gli altri colori
    taglie, prezzi, colore = {}, [], ""
    for v in propri:
        o = v.get("offers") or {}
        o = o[0] if isinstance(o, list) else o
        t = str(v.get("size") or "")
        ok = str(o.get("availability", "")).endswith(("InStock", "LimitedAvailability"))
        if t:
            taglie[t] = ok
        if o.get("price") is not None:
            prezzi.append((not ok, float(o["price"])))
        colore = colore or str(v.get("color") or "")
    descr = d.get("description") or ""
    img = d.get("image") or ""
    return {"categoria": riga_desc(descr, r"Tipologia di prodotto") or d.get("category") or "",
            "nome": f"{(d.get('brand') or {}).get('name', '')} {d.get('name', '')}".strip(), "colore": colore.lower(),
            "prezzo": min(prezzi)[1] if prezzi else None, "listino": "", "taglie": taglie,
            "composizione": d.get("material") or "", "vestibilita": riga_desc(descr, "Vestibilit[àa]"),
            "collo": riga_desc(descr, "Collo").lower(), "chiusura": riga_desc(descr, "Chiusura").lower(),
            "descrizione": descr, "venditore": "Jack & Jones", "immagine": img[0] if isinstance(img, list) else img, "link": url}


def percorsi(a):
    if a.categoria:
        return [a.categoria.strip("/")]
    testo = " ".join(a.query) + " " + a.tipo
    for rx, cat in CATEGORIE:
        if re.search(rx, testo, re.I):
            return cat
    raise ValueError("categoria non riconosciuta: usa --categoria <percorso> (es. maglieria/maglioni)")


def colore_ok(colore, colori):
    return any(c in colore or (len(c) > 3 and c.rstrip("aeio") in colore) for c in colori)


def cerca(a):
    sc = dict(slim=0, fibre=0, polo=0, taglia=0, budget=0, colore=0, altro=0)
    ok, incompleti, conta, letti, pagine, errore, stop = [], [], [0], 0, 0, None, "finiti"
    if a.genere != "uomo":  # negozio solo uomo
        return chiudi("jackjones", "pagine", [], [], sc, 0, 0, 0, "finiti", None, a.contatori)
    colori = [c.strip().lower() for c in a.colori.split(",") if c.strip()]
    try:
        prodotti = {}
        for p in percorsi(a):
            conta[0] += 1
            trovati = elenco(get(f"{BASE}/{p}"))
            if not trovati:
                raise ValueError("pagina categoria senza prodotti: formato cambiato")
            pagine += 1
            prodotti.update({k: v for k, v in trovati.items() if k not in prodotti})
        da_leggere = []
        for v in prodotti.values():
            if a.tipo and not tipo_ok(a.tipo, v["nome"], v["url"], v["categoria"]):
                sc["altro"] += 1
            elif v["prezzo"] is not None and v["prezzo"] > a.budget:
                sc["budget"] += 1
            elif colori and not colore_ok(v["colore"], colori):
                sc["colore"] += 1
            else:
                da_leggere.append(v)
        if len(da_leggere) > a.max_schede:
            stop = "schede"
        da_leggere = da_leggere[:a.max_schede]
        with concurrent.futures.ThreadPoolExecutor(LAVORI) as ex:
            for i in range(0, len(da_leggere), LAVORI):
                gruppo = da_leggere[i:i + LAVORI]
                conta[0] += len(gruppo)
                for v, fut in zip(gruppo, [ex.submit(get, g["url"]) for g in gruppo]):
                    letti += 1
                    s = scheda(fut.result(), v["url"])
                    if not s:
                        incompleti.append(f"{v['url']} (scheda illeggibile)")
                        continue
                    s["immagine"] = v["immagine"] or s["immagine"]  # la scheda mostra la foto del primo colore del gruppo
                    motivo = motivo_scarto(s["nome"], s, a.escludi, a.fibre, a.budget, a.taglia, a.tipo)
                    if motivo:
                        sc[motivo] += 1
                        continue
                    manca = mancanti(s, a.taglia)
                    if manca:
                        incompleti.append(f"{v['url']} ({', '.join(manca)})")
                    ok.append((s["prezzo"] or 0.0, riga(s, v["url"], a.taglia)))
                if len(ok) >= a.limite:
                    stop = "K"
                    break
    except (OSError, ValueError, KeyError) as e:  # Blocco compreso: ci si ferma qui
        errore, stop = str(e), "errore"
    return chiudi("jackjones", "pagine", ok[:a.limite], incompleti, sc, conta[0], letti, pagine, stop, errore, a.contatori)


def autotest():
    """Senza rete."""
    ld = lambda o: f'<script type="application/ld+json">{json.dumps(o)}</script>'
    cat = ld({"@graph": [{"@type": "ItemList", "itemListElement": [
        {"item": {"name": "Knitted cardigan", "url": f"{BASE}/product/1_2161/cardigan-in-maglia-scialle", "identifier": "1_2161", "color": "Nera",
                  "category": "Maglioni", "offers": {"price": 59.99}}},
        {"item": {"name": "Camicia", "url": f"{BASE}/product/2_1/camicia", "identifier": "2_1", "color": "Blu", "offers": {"price": 29.99}}}]}]})
    e = elenco(cat)
    assert set(e) == {"1_2161", "2_1"} and e["1_2161"]["prezzo"] == 59.99 and e["1_2161"]["colore"] == "nera"
    var = lambda sku, t, c, av, pr=59.99: {"sku": f"{sku},{t}", "size": t, "color": c, "offers": {"price": pr, "availability": "https://schema.org/" + av}}
    sch = ld({"@graph": [{"@type": "ProductGroup", "productID": "1_2161", "name": "Knitted cardigan", "brand": {"name": "Jack & Jones"},
                          "material": "82% Acrilico, 18% Cotone", "image": "https://x/i.png",
                          "description": "Testo.\n - Tipologia di prodotto : Cardigan\n - Collo : Scialle\n - Chiusura : Chiusura con bottoni\n - Vestibilità : Regular Fit",
                          "hasVariant": [var("1_2161", "M", "Nera", "InStock"), var("1_2161", "L", "Nera", "OutOfStock"), var("1_2384", "M", "Grigia", "InStock", 40)]}]})
    s = scheda(sch, "u")
    assert s["taglie"] == {"M": True, "L": False} and s["prezzo"] == 59.99 and s["colore"] == "nera"  # il colore degli altri non entra
    assert (s["collo"], s["vestibilita"], s["categoria"], s["composizione"]) == ("scialle", "Regular Fit", "Cardigan", "82% Acrilico, 18% Cotone")
    assert motivo_scarto(s["nome"], s, "", 100, 100, "L") == "taglia" and motivo_scarto(s["nome"], s, "", 100, 100, "M") is None
    assert motivo_scarto(s["nome"], s, "", 20, 100, "M") == "fibre"
    assert scheda("<html></html>", "u") is None
    assert colore_ok("nera", ["nero"]) and not colore_ok("blu", ["nero"])
    assert percorsi(type("A", (), {"categoria": "", "query": ["cardigan lana"], "tipo": ""})) == ["maglieria/cardigan"]
    print("autotest ok")


if __name__ == "__main__":
    a = argomenti(12, autotest)
    if a.cmd == "cerca":
        sys.exit(cerca(a))
    if a.cmd == "autotest":
        autotest()
    else:
        try:
            s = scheda(get(a.ref.split("?")[0]), a.ref.split("?")[0])
            if not s:
                raise ValueError("scheda illeggibile")
            print(json.dumps(s, ensure_ascii=False, indent=2))
            sys.exit(3 if mancanti(s, "") else 0)
        except (OSError, ValueError, KeyError) as e:
            print(f"ERRORE: {e}"); sys.exit(2)
