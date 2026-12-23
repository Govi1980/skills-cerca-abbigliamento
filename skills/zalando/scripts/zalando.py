#!/usr/bin/env python3
"""Cerca prodotti su zalando.it leggendo le pagine tramite Jina Reader (l'accesso diretto da' 403). Senza chiave, solo libreria standard.
Uso:
  zalando.py product <URL della scheda>
  zalando.py cerca --query "maglione uomo lana" [--query ...] --taglia L --budget 100 \
        [--genere uomo|donna] [--tipo REGEX] [--escludi REGEX] [--fibre 20] [--limite 20] [--max-schede 40] [--contatori CARTELLA]
`cerca` stampa righe `titolo | prezzo | colori | composizione | taglia | vestibilita | link | immagine | collo | venditore`,
una riga INCOMPLETI (se mancano dati) e una riga ESITO.
Uscita: 0 ok, 2 bloccato o pagina illeggibile (usare la riserva), 3 righe con dati mancanti (completarle con la riserva).
Al primo 403/429 o CAPTCHA si ferma: nessun nuovo tentativo, nessun aggiramento.
"""
import argparse, html, json, os, re, sys, time, urllib.parse, urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "doppelganger", "scripts"))
from doppelganger import senza_marca_polo, T0, cartella_contatori, UA, fibre_non_naturali, lista_taglie, categoria_da, con_categoria, tipo_ok, parti_taglia, taglia_chiesta

BASE = "https://www.zalando.it"
JINA = "https://r.jina.ai/"
PAUSA = 3  # Jina senza chiave: 20 richieste al minuto


class Blocco(OSError):
    pass


def bloccata(page):
    return bool(re.search(r"<title>\s*Access Denied|captcha-delivery|Target URL returned error (403|429)", page, re.I))


PAUSA_429 = 60  # dopo un 429: una pausa e un solo nuovo tentativo; 403 e CAPTCHA non si riprovano


def get(url, riprova=True):
    time.sleep(PAUSA)
    req = urllib.request.Request(JINA + url, headers={"User-Agent": UA, "X-Return-Format": "html", "X-No-Cache": "true"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            page = r.read().decode("utf-8", "replace")
    except OSError as e:  # errore del lettore, non del negozio
        raise OSError(f"Jina: {e}")
    if bloccata(page):
        if riprova and re.search(r"error:? 429", page) and not re.search(r"captcha|Access Denied|error:? 403", page, re.I):
            time.sleep(PAUSA_429)
            return get(url, False)
        raise Blocco("Zalando: pagina bloccata (" + ("429 anche al secondo tentativo" if re.search(r"error:? 429", page) else "403 o CAPTCHA") + ")")
    return page


def prodotti(page):
    return list(dict.fromkeys(re.findall(r'href="(https://www\.zalando\.it/[a-z0-9-]+-[a-z0-9]{9}-[a-z0-9]{3}\.html)', page)))


def jsonld(page, tipi=("ProductGroup", "Product")):
    for x in re.findall(r"<script[^>]*ld\+json[^>]*>(.*?)</script>", page, re.S):
        try:
            d = json.loads(x)
        except ValueError:
            continue
        for y in d if isinstance(d, list) else [d]:
            if y.get("@type") in tipi:
                return y


def attributi(page):
    return {k: json.loads(f'"{v}"') for k, v in re.findall(r'"key":"([^"]+)","value":"((?:[^"\\]|\\.)*)"', page)}


def scheda(page):
    d = jsonld(page)
    if not d:
        return None
    taglie, prezzi = {}, []
    for v in d.get("hasVariant") or [d]:
        o = v.get("offers") or {}
        o = o[0] if isinstance(o, list) else o
        t = str(v.get("size") or "")
        ok = str(o.get("availability", "")).endswith(("InStock", "LimitedAvailability"))
        if t:
            taglie[t] = ok
        if o.get("price") is not None:
            prezzi.append((not ok, float(o["price"])))
    a = attributi(page)
    listino = re.search(r'"displayPrice":\{"original":\{"formatted":"([^"]+)"', page)
    vend = re.search(r'"fulfillmentLabel":\{[^\[\]]*"label":\[(.*?)\]', page)
    img = re.search(r'property="og:image" content="([^"]+)"', page)
    briciole = (jsonld(page, ("BreadcrumbList",)) or {}).get("itemListElement") or []
    return {"categoria": categoria_da(i.get("name") for i in briciole),
            "nome": f"{(d.get('brand') or {}).get('name', '')} {d.get('name', '')}".strip(), "colore": d.get("color") or "",
            "prezzo": min(prezzi)[1] if prezzi else None, "listino": listino.group(1).replace("\xa0", " ") if listino else "",
            "taglie": taglie, "composizione": a.get("Composizione") or a.get("Materiale", ""), "vestibilita": a.get("Vestibilità", ""),
            "collo": " / ".join(a[k] for k in ("Scollo", "Colletto") if a.get(k)), "chiusura": a.get("Chiusura", ""),
            "descrizione": d.get("description") or "",
            "venditore": "".join(re.findall(r'"text":"([^"]*)"', vend.group(1))) if vend else "",
            "immagine": html.unescape(img.group(1)) if img else ""}


def motivo_scarto(nome, s, escludi, fibre, budget, taglia, tipo=""):
    """Stesse regole degli altri script. None = idoneo. `escludi` e `tipo` sono regex; `tipo` (se dato) deve comparire nel nome, nel link o nella categoria: altrimenti scarto 'altro' (capo di tipo sbagliato, non conta tra gli idonei)."""
    if tipo and not tipo_ok(tipo, nome, s.get("link", ""), s.get("categoria", "")):
        return "altro"
    vest, collo, comp = s.get("vestibilita", ""), s.get("collo", ""), s.get("composizione", "")
    testo = " ".join([nome, vest, "collo " + collo, "girocollo" if re.search(r"\btondo\b|paricollo", collo, re.I) else "",
                      "chiusura " + s.get("chiusura", "")])
    if s.get("prezzo") is not None and s["prezzo"] > budget:
        return "budget"
    if re.search(r"\bslim\b", nome + " " + vest, re.I):
        return "slim"
    if re.search(r"\bpolo\b", senza_marca_polo(nome), re.I) and re.search(r"maglia|maglieria|lana|cashmere|merino|knit", testo + " " + comp, re.I) \
            and not re.search(r"piqu[eé]", testo + " " + comp, re.I):
        return "polo"
    if escludi and re.search(escludi, testo, re.I):
        return "altro"
    nn, certo = fibre_non_naturali(comp)
    if certo or (nn is not None and nn > fibre):
        return "fibre"
    if taglia and s.get("taglie") and not any(ok for t, ok in s["taglie"].items() if taglia_chiesta(t, lista_taglie(taglia))):
        return "taglia"


def mancanti(s, taglia):
    return [n for n, v in (("prezzo", s.get("prezzo") is not None), ("composizione", s.get("composizione")),
                           ("taglie", s.get("taglie"))) if not v]


def dispo(taglie, taglia):
    """'L disponibile, XL non disponibile' per ogni taglia richiesta (le non elencate dal negozio: non verificata)."""
    return ", ".join(f"{t} " + ("non verificata" if not any(t in parti_taglia(x) for x in taglie) else
                               "disponibile" if any(ok for x, ok in taglie.items() if t in parti_taglia(x)) else "non disponibile")
                     for t in lista_taglie(taglia))


def riga(s, url, taglia):
    stock = ", ".join(t for t, ok in s["taglie"].items() if ok)
    if not s["taglie"]:
        disp = "da verificare"
    elif taglia:
        disp = dispo(s["taglie"], taglia) + (f" (in stock: {stock})" if stock else "")
    else:
        disp = stock or "tutte esaurite"
    prezzo = "da verificare" if s["prezzo"] is None else f"{s['prezzo']:.2f}"
    if s.get("listino") and s["listino"].replace(" €", "").replace(",", ".") != prezzo:
        prezzo += f" (listino {s['listino']})"
    campi = (con_categoria(s["nome"], s.get("categoria", "")), prezzo, s["colore"] or "-", s["composizione"][:160] or "da verificare", disp,
             s["vestibilita"] or "non indicata", url, s["immagine"] or "-", s["collo"] or "non indicato", s["venditore"] or "non indicato")
    return " | ".join(str(x).replace("|", "/").replace("\n", " ").strip() for x in campi)


def chiudi(negozio, via, ok, incompleti, sc, chiamate, letti, pagine, stop, errore, contatori, durata=None):
    """Stampa righe, INCOMPLETI, ERRORE ed ESITO; scrive i contatori; torna il codice di uscita.
    durata: secondi del negozio; senza valore si misura dall'avvio del processo. Con Apify il tempo vero e' quello della chiamata fatta dal principale: si passa `-` se ignoto."""
    for _, r in sorted(ok, key=lambda x: x[0]):
        print(r)
    if incompleti:
        print("INCOMPLETI (leggere con la riserva): " + "; ".join(incompleti))
    if errore:
        print(f"ERRORE: {errore}")
    stato = "errore" if errore else ("ok" if ok else "nessun risultato")
    print(f"ESITO: {stato}, {len(ok)} risultati, via {via}, {chiamate} chiamate, 0 crediti | contatori: letti {letti}, "
          f"idonei {len(ok)}, scarti slim {sc['slim']} fibre {sc['fibre']} polo {sc['polo']} taglia {sc['taglia']} "
          f"budget {sc['budget']} colore {sc['colore']} altro {sc['altro']}, pagine {pagine}, stop {stop}")
    if contatori:
        contatori = cartella_contatori(contatori)
        coppie = [("esito", stato), ("risultati", len(ok)), ("via", via), ("chiamate", chiamate), ("crediti", 0),
                  ("letti", letti), ("idonei", len(ok))] + list(sc.items()) + [("pagine", pagine), ("stop", stop),
                  ("errore", (errore or "-").replace("|", "/").replace("\n", " ")), ("ripieghi", "-"), ("letto", 0), ("durata", int(time.time() - T0) if durata is None else durata)]
        with open(os.path.join(contatori, negozio + ".txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(f"{k}={v}" for k, v in coppie) + "\n")
    return 2 if errore else 3 if incompleti else 0


def leggi_scheda(url, conta):
    """Una sola ripetizione se la pagina arriva senza dati (visto con Jina); mai dopo un blocco."""
    for _ in range(2):
        conta[0] += 1
        s = scheda(get(url))
        if s:
            s["link"] = url
            return s


def cerca(a):
    sc = dict(slim=0, fibre=0, polo=0, taglia=0, budget=0, colore=0, altro=0)
    ok, incompleti, visti, conta, letti, pagine, errore, vuote = [], [], set(), [0], 0, 0, None, 0
    stop = "finiti"
    try:
        for q in a.query:
            for n in range(1, 7):
                conta[0] += 1
                trovati = prodotti(get(f"{BASE}/{a.genere}/?q={urllib.parse.quote_plus(q)}" + (f"&p={n}" if n > 1 else "")))
                nuovi = [u for u in trovati if u not in visti]
                if not trovati and n == 1:
                    raise ValueError("pagina di ricerca senza prodotti: formato cambiato o pagina vuota")
                if not nuovi:
                    break
                pagine += 1
                for url in nuovi:
                    if len(ok) >= a.limite or letti >= a.max_schede:
                        break
                    visti.add(url)
                    s = leggi_scheda(url, conta); letti += 1
                    if not s:
                        incompleti.append(f"{url} (scheda illeggibile)")
                        vuote += 1
                        if vuote >= 3:
                            raise ValueError("tre schede di fila illeggibili")
                        continue
                    vuote = 0
                    motivo = motivo_scarto(s["nome"], s, a.escludi, a.fibre, a.budget, a.taglia, a.tipo)
                    if motivo:
                        sc[motivo] += 1; continue
                    if mancanti(s, a.taglia):
                        incompleti.append(f"{url} ({', '.join(mancanti(s, a.taglia))})")
                    ok.append((s["prezzo"] or 0.0, riga(s, url, a.taglia)))
                if len(ok) >= a.limite or letti >= a.max_schede:
                    break
            if len(ok) >= a.limite or letti >= a.max_schede:
                stop = "K" if len(ok) >= a.limite else "schede"
                break
    except (OSError, ValueError, KeyError) as e:  # HTTPError (403/429) compreso: ci si ferma qui
        errore, stop = str(e), "errore"
    return chiudi("zalando", "Jina", ok, incompleti, sc, conta[0], letti, pagine, stop, errore, a.contatori)


def argomenti(max_schede, autotest_fn):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("cerca"); c.add_argument("--query", action="append", required=True)
    c.add_argument("--taglia", default=""); c.add_argument("--budget", type=float, default=1e9)
    c.add_argument("--genere", default="uomo", choices=("uomo", "donna"))
    c.add_argument("--escludi", default=""); c.add_argument("--tipo", default="", help="regex su titolo, link e categoria: capi di altro tipo = scarto altro"); c.add_argument("--fibre", type=int, default=20)
    c.add_argument("--limite", type=int, default=20); c.add_argument("--max-schede", type=int, default=max_schede)
    c.add_argument("--contatori", default=""); c.add_argument("--colori", default="", help="solo Dan John e Jack & Jones: nomi separati da virgola")
    c.add_argument("--categoria", default="", help="solo Jack & Jones: percorso della pagina categoria (es. maglieria/maglioni)")
    d = sub.add_parser("product"); d.add_argument("ref")
    sub.add_parser("autotest")
    return ap.parse_args()


def autotest():
    """Senza rete."""
    # taglia a piu' misure ("32W / 32L"): vale per ognuna, non solo per l'etichetta intera
    sp = dict(nome="Chino", prezzo=40.0, composizione="100% cotone", taglie={"32W / 32L": True, "34W / 32L": False})
    assert motivo_scarto("Chino", sp, "", 20, 100, "32W") is None and motivo_scarto("Chino", sp, "", 20, 100, "32L") is None
    assert motivo_scarto("Chino", sp, "", 20, 100, "30W") == "taglia"
    assert dispo(sp["taglie"], "32W, 34W, 30W") == "32W disponibile, 34W non disponibile, 30W non verificata"
    ld = json.dumps({"@type": "ProductGroup", "name": "Maglione", "brand": {"name": "B"}, "color": "brown/marrone", "description": "d",
                     "hasVariant": [{"size": "M", "offers": {"price": "29.39", "availability": "https://schema.org/InStock"}},
                                    {"size": "L", "offers": {"price": "29.39", "availability": "https://schema.org/OutOfStock"}}]})
    attr = lambda k, v: json.dumps({"key": k, "value": v}, ensure_ascii=False, separators=(",", ":"))
    page = (f'<meta property="og:image" content="https://img01.ztat.net/a.jpg?x=1&amp;y=2"><script type="application/ld+json">{ld}</script>'
            + attr("Composizione", "70% acrilica, 30% lana") + attr("Scollo", "Tondo") + attr("Vestibilità", "Slim")
            + '"displayPrice":{"original":{"formatted":"38,99\u00a0€"},"promotional":null}'
            + '"fulfillmentLabel":{"kind":"PARTNER","label":[{"text":"Venduto e spedito da "},{"text":"Zalando"}]}')
    s = scheda(page)
    assert s["nome"] == "B Maglione" and s["colore"] == "brown/marrone" and s["prezzo"] == 29.39 and s["listino"] == "38,99 €"
    assert s["taglie"] == {"M": True, "L": False} and s["composizione"] == "70% acrilica, 30% lana"
    assert dispo({"M": True, "L": False}, "L, M, XL") == "L non disponibile, M disponibile, XL non verificata"
    assert s["collo"] == "Tondo" and s["vestibilita"] == "Slim" and s["venditore"] == "Venduto e spedito da Zalando"
    assert s["immagine"] == "https://img01.ztat.net/a.jpg?x=1&y=2"
    assert scheda("<html>niente</html>") is None
    assert prodotti('<a href="https://www.zalando.it/x-maglione-pi922q04l-m11.html"></a>' * 2) == ["https://www.zalando.it/x-maglione-pi922q04l-m11.html"]
    assert motivo_scarto("Maglione", s, "", 20, 100, "L") == "slim"
    assert motivo_scarto("Maglione", dict(s, vestibilita="Regular"), "girocollo", 100, 100, "") == "altro"
    assert motivo_scarto("Maglione", dict(s, vestibilita="Regular"), "", 20, 100, "") == "fibre"
    assert motivo_scarto("Maglione", dict(s, vestibilita="Regular"), "", 100, 100, "L") == "taglia"
    assert motivo_scarto("Maglione", dict(s, vestibilita="Regular"), "", 100, 20, "M") == "budget"
    assert motivo_scarto("Maglione", dict(s, vestibilita="Regular"), "", 100, 100, "m") is None
    assert motivo_scarto("Maglione", dict(s, vestibilita="Regular"), "", 100, 100, "m", "maglion|pullover") is None
    assert motivo_scarto("Camicia", dict(s, vestibilita="Regular"), "", 100, 100, "m", "maglion|pullover") == "altro"
    assert bloccata("<title>Access Denied</title>") and not bloccata(page)
    assert mancanti(s, "L") == [] and mancanti(dict(s, composizione="", taglie={}), "L") == ["composizione", "taglie"]
    briciole = json.dumps({"@type": "BreadcrumbList", "itemListElement": [{"name": n} for n in ("Uomo", "Abbigliamento", "Pantaloni", "Chino")]})
    k = scheda(f'<script type="application/ld+json">{briciole}</script>' + page)
    assert k["categoria"] == "Pantaloni > Chino"
    k = dict(k, vestibilita="Regular", composizione="", nome="B Modello")
    assert motivo_scarto("B Modello", k, "", 100, 100, "", "pantalon") is None
    assert motivo_scarto("B Modello", dict(k, categoria="", link="https://www.zalando.it/b-pantaloni-x.html"), "", 100, 100, "", "pantalon") is None
    assert motivo_scarto("B Modello", dict(k, categoria="Cinture"), "", 100, 100, "", "pantalon") == "altro"
    assert " | ".join(riga(k, "u", "").split(" | ")[:1]) == "B Modello [cat: Pantaloni > Chino]"
    print("autotest ok")


if __name__ == "__main__":
    a = argomenti(40, autotest)
    if a.cmd == "cerca":
        sys.exit(cerca(a))
    if a.cmd == "autotest":
        autotest()
    else:
        try:
            s = leggi_scheda(a.ref, [0])
            if not s:
                raise ValueError("scheda illeggibile")
            print(json.dumps({"url": a.ref, **s}, ensure_ascii=False, indent=2))
        except (OSError, ValueError, KeyError) as e:
            print(f"ERRORE: {e}"); sys.exit(2)
