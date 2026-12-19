#!/usr/bin/env python3
"""Cerca prodotti su ovs.it (Salesforce Commerce Cloud, endpoint ProductApi senza login). Solo libreria standard; Scrapling (solo parser, `pip install scrapling`) e' facoltativo e rende piu' robusta la lettura dei link.
Uso:
  ovs.py search "maglione uomo scollo a v" [--limit 12]
  ovs.py product 002769294            (codice a 9 cifre o URL della scheda)
  ovs.py cerca --query "maglione uomo scollo a v" [--query ...] --taglia L --budget 100 \
        [--escludi REGEX] [--fibre 20] [--limite 20] [--contatori CARTELLA]
`cerca` stampa righe `titolo | prezzo | colori | composizione | taglia | vestibilita | link | immagine` e una riga ESITO.
I colori elencati sono quelli con la taglia ordinabile online: il confronto con la palette lo fa il chiamante.
Al primo 403/429 si ferma: nessun nuovo tentativo, nessun aggiramento.
"""
import argparse, json, os, re, sys, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "doppelganger", "scripts"))
from doppelganger import UA, fibre_non_naturali, lista_taglie

BASE = "https://www.ovs.it"
API = BASE + "/on/demandware.store/Sites-ovs-Site/it_IT/ProductApi-Product"


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "it-IT,it;q=0.9"})
    with urllib.request.urlopen(req, timeout=25) as r:
        return r.read().decode("utf-8", "replace")


def ids_regex(page):
    return list(dict.fromkeys(re.findall(r"/p/[^\"'\s]*?-(\d{9})\.html", page)))


def ids_scrapling(page):
    """Facoltativo: legge i link prodotto con Scrapling (solo parser, nessun fetcher ne' browser).
    Il selettore viene salvato in ~/.cache/cerca-abbigliamento e, se OVS cambia l'HTML, Scrapling lo ritrova da solo.
    Senza il pacchetto (o con un errore) torna [] e vale la regex."""
    try:
        from scrapling.parser import Selector
        cache = os.path.join(os.path.expanduser("~"), ".cache", "cerca-abbigliamento")
        os.makedirs(cache, exist_ok=True)
        sel = Selector(page, url=BASE, adaptive=True, storage_args={"storage_file": os.path.join(cache, "scrapling.db"), "url": BASE})
        link = sel.css('a[href*="/p/"]', identifier="ovs-link-prodotto", auto_save=True)
        if not link:
            link = sel.css('a[href*="/p/"]', identifier="ovs-link-prodotto", adaptive=True)  # layout cambiato: ritrova il link salvato
            if link:  # ...e i suoi simili (gli altri prodotti della griglia)
                link = list(link) + [x for e in link for x in e.find_similar()]
        return list(dict.fromkeys(i for e in link for i in re.findall(r"-(\d{9})\.html", e.attrib.get("href", ""))))
    except Exception:  # qualunque problema: si resta sulla regex
        return []


def ids_da_html(page):
    """Regex come prima; gli id in piu' trovati da Scrapling si aggiungono in coda (stessa lista se la pagina e' invariata)."""
    base = ids_regex(page)
    extra = [i for i in ids_scrapling(page) if i not in base]
    return base + extra


def search(q, limit):
    return ids_da_html(get(f"{BASE}/it/it/search/?q={urllib.parse.quote(q)}"))[:limit]


def scheda(pid):
    d = json.loads(get(f"{API}?pid={pid}&quantity=1"))
    return d.get("product", d)


def valori(p, attr):
    return next((a.get("values", []) for a in p.get("variationAttributes") or [] if a.get("attributeId") == attr), [])


def taglie_libere(p):
    return [t["displayValue"] for t in valori(p, "size") if t.get("selectable") and not t.get("isOutOfStock")]


def composizione(p):
    return p.get("careLabelCompoExtended") or p.get("careLabelCompo") or ""


def url_di(p):
    u = p.get("productUrl") or ""
    return BASE + u if u.startswith("/") else u or "-"


def product(ref):
    m = re.search(r"(\d{9})(?:\.html)?/?$", ref.strip())
    p = scheda(m.group(1) if m else ref.strip())
    stock = {}
    for c in valori(p, "color") or [{"displayValue": "-", "productId": p["id"]}]:
        v = p if c["productId"] == p["id"] else scheda(c["productId"])
        stock[c["displayValue"]] = {t["displayValue"]: "disponibile" if t.get("selectable") and not t.get("isOutOfStock")
                                    else "esaurito" for t in valori(v, "size")}
    price = p.get("price") or {}
    return {"pid": p["id"], "nome": p.get("productName"), "url": url_di(p),
            "prezzo": (price.get("sales") or {}).get("formatted"),
            "prezzo_listino": (price.get("list") or {}).get("formatted"),
            "composizione": composizione(p) or None, "vestibilita": p.get("fitType"),
            "descrizione": p.get("longDescription"), "disponibilita_per_colore_taglia": stock}


def cerca(a):
    escl = re.compile(a.escludi, re.I) if a.escludi else None
    sc = dict(slim=0, fibre=0, polo=0, taglia=0, budget=0, colore=0, altro=0)
    pids = []
    for q in a.query:
        pids += search(q, 40)
    chiamate, visti, ok, letti = len(a.query), set(), [], 0
    for pid in dict.fromkeys(pids):
        if len(ok) >= a.limite or (a.max_schede and letti >= a.max_schede):
            break
        if pid in visti:  # altro colore di un modello gia' letto
            continue
        p = scheda(pid); chiamate += 1; letti += 1
        colori = valori(p, "color") or [{"displayValue": "-", "productId": p["id"]}]
        visti.update(c["productId"] for c in colori)
        nome, comp, vest = p.get("productName") or "", composizione(p), p.get("fitType") or ""
        testo = " ".join([nome, vest, p.get("longDescription") or ""])
        prezzo = ((p.get("price") or {}).get("sales") or {}).get("value")
        if prezzo is not None and prezzo > a.budget:
            sc["budget"] += 1; continue
        if re.search(r"\bslim\b", nome + " " + vest, re.I):
            sc["slim"] += 1; continue
        if re.search(r"\bpolo\b", nome, re.I) and re.search(r"maglia|maglieria|lana|cashmere|merino|knit", testo + " " + comp, re.I) \
                and not re.search(r"piqu[eé]", testo + " " + comp, re.I):
            sc["polo"] += 1; continue
        if escl and escl.search(testo):
            sc["altro"] += 1; continue
        nn, certo = fibre_non_naturali(comp)
        if certo or (nn is not None and nn > a.fibre):
            sc["fibre"] += 1; continue
        schede = {p["id"]: p}
        altri = [c["productId"] for c in colori if c["productId"] not in schede]
        with ThreadPoolExecutor(4) as ex:
            schede.update(zip(altri, ex.map(scheda, altri)))
        chiamate += len(altri)
        liberi = [c["displayValue"] for c in colori
                  if any(not a.taglia or t.upper() in lista_taglie(a.taglia) for t in taglie_libere(schede[c["productId"]]))]
        if not liberi:
            sc["taglia"] += 1; continue
        img = ((p.get("imgs") or {}).get("urls") or ["-"])[0]
        ok.append((prezzo or 0.0, " | ".join(str(x).replace("|", "/").replace("\n", " ").strip() for x in (
            nome, f"{prezzo:.2f}" if prezzo is not None else "-", ", ".join(liberi), comp[:80] or "da verificare",
            ", ".join(f"{t} " + ("disponibile" if any(t in {x.upper() for x in taglie_libere(schede[c["productId"]])} for c in colori) else "non disponibile")
                      for t in lista_taglie(a.taglia)) if a.taglia else "-", vest or "-", url_di(p), img))))
    for _, riga in sorted(ok, key=lambda x: x[0]):
        print(riga)
    stato = "ok" if ok else "nessun risultato"
    stop = "K" if len(ok) >= a.limite else ("schede" if a.max_schede and letti >= a.max_schede else "finiti")
    print(f"ESITO: {stato}, {len(ok)} risultati, via ProductApi, {chiamate} chiamate, 0 crediti | contatori: letti {letti}, "
          f"idonei {len(ok)}, scarti slim {sc['slim']} fibre {sc['fibre']} polo {sc['polo']} taglia {sc['taglia']} "
          f"budget {sc['budget']} colore {sc['colore']} altro {sc['altro']}, pagine {len(a.query)}, stop {stop}")
    if a.contatori:
        os.makedirs(a.contatori, exist_ok=True)
        coppie = [("esito", stato), ("risultati", len(ok)), ("via", "ProductApi"), ("chiamate", chiamate), ("crediti", 0),
                  ("letti", letti), ("idonei", len(ok))] + list(sc.items()) + [("pagine", len(a.query)), ("stop", stop),
                  ("errore", "-"), ("ripieghi", "-"), ("letto", 0)]
        with open(os.path.join(a.contatori, "ovs.txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(f"{k}={v}" for k, v in coppie) + "\n")


def autotest():
    """Senza rete."""
    assert ids_da_html('<a href="/it/it/p/maglione-002769294.html">x</a><a href="/it/it/p/maglione-002769294.html">') == ["002769294"]
    p = {"variationAttributes": [{"attributeId": "size", "values": [
        {"displayValue": "M", "selectable": True, "isOutOfStock": False},
        {"displayValue": "L", "selectable": True, "isOutOfStock": True}]}]}
    assert taglie_libere(p) == ["M"]
    assert fibre_non_naturali("100% ACRILICA")[0] == 100
    assert fibre_non_naturali("52% poliestere 36% acrilica 10% lana 2% elastan")[0] == 90
    print("autotest ok")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("cerca"); c.add_argument("--query", action="append", required=True)
    c.add_argument("--taglia", default=""); c.add_argument("--budget", type=float, default=1e9)
    c.add_argument("--escludi", default=""); c.add_argument("--fibre", type=int, default=20)
    c.add_argument("--limite", type=int, default=20); c.add_argument("--max-schede", type=int, default=0, help="0 = nessun tetto")
    c.add_argument("--contatori", default="")
    s = sub.add_parser("search"); s.add_argument("q"); s.add_argument("--limit", type=int, default=12)
    d = sub.add_parser("product"); d.add_argument("ref")
    sub.add_parser("autotest")
    a = ap.parse_args()
    try:
        if a.cmd == "cerca":
            cerca(a)
        elif a.cmd == "autotest":
            autotest()
        else:
            print(json.dumps(search(a.q, a.limit) if a.cmd == "search" else product(a.ref), ensure_ascii=False, indent=2))
    except (OSError, ValueError, KeyError) as e:  # HTTPError (403/429) compreso: ci si ferma qui
        print(f"ERRORE: {e}"); sys.exit(2)
