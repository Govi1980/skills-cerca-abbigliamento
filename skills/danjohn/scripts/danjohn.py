#!/usr/bin/env python3
"""Cerca prodotti su danjohn.com/it-it leggendo le pagine tramite Jina Reader (l'accesso diretto da' 403). Senza chiave, solo libreria standard.
Uso:
  danjohn.py product <URL o handle del prodotto>
  danjohn.py cerca --query "maglia lana" [--query ...] --taglia L --budget 100 \
        [--tipo REGEX] [--colori beige,tortora] [--escludi REGEX] [--fibre 20] [--limite 20] [--contatori CARTELLA]
`cerca` legge l'intero catalogo (products.json, circa 9 pagine, un minuto) e lo filtra qui; se il catalogo non e' leggibile passa alla
ricerca del sito, una scheda alla volta (--max-schede 40). Con --colori tiene solo i colori indicati, prima del limite. Stampa righe `titolo | prezzo | colori | composizione | taglia | vestibilita | link | immagine | collo | venditore`,
una riga COLORI SCARTATI (con --colori), una riga INCOMPLETI (se mancano dati) e una riga ESITO.
Uscita: 0 ok, 2 bloccato o pagina illeggibile (usare la riserva), 3 righe con dati mancanti (completarle con la riserva).
Al primo 403/429 o CAPTCHA si ferma: nessun nuovo tentativo, nessun aggiramento.
"""
import html, json, os, re, sys, time, urllib.parse, urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "zalando", "scripts"))
from zalando import UA, Blocco, argomenti, chiudi, mancanti, motivo_scarto, riga

BASE = "https://danjohn.com/it-it"
JINA = "https://r.jina.ai/"
PAUSA = 3  # Jina senza chiave: 20 richieste al minuto


def bloccata(page):
    return bool(re.search(r"Target URL returned error:? (403|429|503)|Verifying your connection|<title>\s*Access Denied|captcha-delivery", page, re.I))


def get(url, formato, riprova=True):
    """formato: "html" per la ricerca, "text" per il JSON .js. country=IT: senza, puo' arrivare il negozio USA."""
    time.sleep(PAUSA)
    url += ("&" if "?" in url else "?") + "country=IT"
    req = urllib.request.Request(JINA + url, headers={"User-Agent": UA, "X-Return-Format": formato, "X-No-Cache": "true"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            page = r.read().decode("utf-8", "replace")
    except OSError as e:  # errore del lettore, non del negozio
        raise OSError(f"Jina: {e}")
    if bloccata(page):
        if riprova and re.search(r"error:? 429", page) and not re.search(r"Verifying your connection|Access Denied|captcha|error:? 403", page, re.I):
            time.sleep(60)  # 429: una pausa e un solo nuovo tentativo
            return get(url.replace("&country=IT", "").replace("?country=IT", ""), formato, False)
        raise Blocco("Dan John: pagina bloccata (429 anche al secondo tentativo, 403 o controllo anti-robot)")
    return page


def prodotti(page):
    """{handle: prezzi mostrati nella scheda della lista}, nell'ordine della pagina."""
    if not re.search(r'Shopify\.country = "IT"', page) or not re.search(r'"active":"EUR"', page):
        raise ValueError("pagina di ricerca non italiana in euro")
    trovati, gruppo, fine = {}, [], 0
    for m in re.finditer(r'href="/it-it/products/([a-z0-9-]+)|class="money">\s*€([0-9]+[.,][0-9]{2})', page):
        if m.group(1):
            if fine:
                gruppo, fine = [], 0
            if m.group(1) != "gift-card":
                gruppo.append(m.group(1))
                trovati.setdefault(m.group(1), set())
        else:
            fine = 1
            for h in gruppo:
                trovati[h].add(float(m.group(2).replace(",", ".")))
    return trovati


def testo(frammento):
    frammento = re.sub(r"</li>", ", ", frammento)
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", frammento)).split()).replace(" ,", ",").strip(" ,:.")


def scheda(page):
    """Dati dal JSON Shopify `.js`; None se la risposta non lo contiene."""
    try:
        return dati(json.loads(page[page.index('{"id"'):page.rindex("}") + 1]))
    except (ValueError, KeyError):
        return None


def dati(d):
    titolo, varianti = d["title"], d["variants"]
    nomi = [o.get("name", "") if isinstance(o, dict) else str(o) for o in d.get("options") or []]
    k = next((i for i, n in enumerate(nomi) if re.search(r"taglia|size", n, re.I)), 0) + 1
    taglie = {}
    for v in varianti:
        t = str(v.get(f"option{k}") or "")
        if t:
            taglie[t] = taglie.get(t, False) or bool(v.get("available"))
    descr = d.get("description") or ""
    comp = re.split(r"Composizione", descr, maxsplit=1, flags=re.I)
    comp = testo(comp[1]) if len(comp) > 1 else ""
    piano = testo(descr)
    fit = r"\b(slim|regular|comfort|relaxed|over|straight|tapered|skinny|loose|boxy)"
    vest = re.search(fit + r"[ -]?fit\b", piano, re.I) or re.search(fit + r"\b", titolo, re.I)
    collo = r"girocollo|dolcevita|lupetto|scollo a v|collo (?:alto|a zip|con zip|a lupetto|coreano|francese|button[- ]down)"
    collo = re.search(collo, titolo, re.I) or re.search(collo, piano, re.I)
    # il colore chiude il titolo, prima della vestibilita' o della linea ("... grigio medio slim", '... moro "Volume"')
    nudo = re.sub(r"""(?:\s+(?:slim|regular|kids|-|["“][^"”]*["”]))+\s*$""", "", titolo, flags=re.I)
    colori = [t for t in d.get("tags") or [] if len(t) > 2 and re.search(rf"\b{re.escape(t)}$", nudo, re.I)]
    ultima = re.search(r"[a-zà-ù]+(?:\s+(?:chiar|scur|medi|melange)\w*)?\W*$", nudo, re.I)  # tag assente o al maschile ("Nero" per "nera")
    img = d.get("featured_image") or ""
    listino = d.get("compare_at_price") or 0
    return {"categoria": d.get("type") or "", "nome": titolo, "colore": max(colori, key=len).lower() if colori else (ultima.group(0).lower().strip() if ultima else ""),
            "prezzo": d["price"] / 100 if d.get("price") else None,
            "listino": f"{listino / 100:.2f}".replace(".", ",") + " €" if listino > (d.get("price") or 0) else "",
            "taglie": taglie, "composizione": comp if "%" in comp else "", "vestibilita": vest.group(1).capitalize() if vest else "",
            "collo": collo.group(0).lower() if collo else "", "chiusura": "zip" if re.search(r"\bzip\b", titolo, re.I) else "",
            "descrizione": piano, "venditore": "Dan John", "immagine": "https:" + img if img.startswith("//") else img}


def leggi_scheda(handle, conta):
    """Una sola ripetizione se la pagina arriva senza dati (visto con Jina); mai dopo un blocco."""
    for _ in range(2):
        conta[0] += 1
        s = scheda(get(f"{BASE}/products/{handle}.js", "text"))
        if s:
            s["link"] = f"{BASE}/products/{handle}"
            return s


def pagina_catalogo(page):
    """Prodotti di una pagina di products.json, nello stesso formato della scheda `.js`."""
    try:
        elenco = json.loads(page[page.index('{"products"'):page.rindex("}") + 1])["products"]
    except (ValueError, KeyError):
        raise ValueError("catalogo illeggibile")
    cent = lambda v: round(float(v or 0) * 100)
    return [{**p, "description": p.get("body_html"), "price": min(cent(v["price"]) for v in p["variants"]),
             "compare_at_price": cent(p["variants"][0].get("compare_at_price")),
             "featured_image": ((p.get("images") or [{}])[0]).get("src", "")} for p in elenco if p.get("variants")]


def catalogo(conta):
    tutti = {}
    for n in range(1, 21):
        conta[0] += 1
        elenco = pagina_catalogo(get(f"{BASE}/products.json?limit=250&page={n}", "text"))
        if not elenco:
            break
        tutti.update((p["handle"], p) for p in elenco)
    if not any(re.search(r"pantalon|camici|magli", p["title"], re.I) for p in tutti.values()):
        raise ValueError("catalogo vuoto o non italiano")
    return list(tutti.values()), n - 1


def scegli(prodotti, query, tipo):
    """Prodotti del tipo cercato (regex `tipo` sul titolo, altrimenti prima parola di una query), prima i piu' vicini alle query."""
    radici = [[re.escape(w[:-1] if len(w) > 3 else w) for w in re.findall(r"[a-zà-ù0-9]+", q.lower()) if w not in ("uomo", "da", "di", "in", "con", "per")] for q in query]
    scelti = []
    for p in prodotti:
        nome = f"{p['title']} {p.get('product_type') or ''}"
        if re.search(tipo, p["title"], re.I) if tipo else any(r and re.search(rf"\b{r[0]}", nome, re.I) for r in radici):
            tutto = nome + " " + testo(p["description"] or "")
            scelti.append((-max((sum(bool(re.search(rf"\b{w}", tutto, re.I)) for w in r) for r in radici), default=0), p))
    return [p for _, p in sorted(scelti, key=lambda x: x[0])]


def cerca_catalogo(a):
    sc, ok, incompleti, conta = dict(slim=0, fibre=0, polo=0, taglia=0, budget=0, colore=0, altro=0), [], [], [0]
    prodotti_, pagine = catalogo(conta)
    scelti = scegli(prodotti_, a.query, a.tipo)
    colori, fuori = [c.strip().lower() for c in a.colori.split(",") if c.strip()], {}
    for p in scelti:
        s, url = dati(p), f"{BASE}/products/{p['handle']}"
        motivo = "altro" if "kids" in p["handle"] else motivo_scarto(s["nome"], s, a.escludi, a.fibre, a.budget, a.taglia, a.tipo)
        if not motivo and colori and not any(c in f"{s['nome']} {s['colore']}".lower() for c in colori):
            motivo = "colore"
            fuori[s["colore"] or "-"] = fuori.get(s["colore"] or "-", 0) + 1
        if motivo:
            sc[motivo] += 1; continue
        ok.append((s["prezzo"], riga(s, url, a.taglia), mancanti(s, a.taglia) and f"{url} ({', '.join(mancanti(s, a.taglia))})"))
    stop = "K" if len(ok) > a.limite else "finiti"
    ok = ok[:a.limite]
    if fuori:  # un sinonimo mancante in --colori si vede qui
        print("COLORI SCARTATI: " + ", ".join(f"{c} ({n})" for c, n in sorted(fuori.items(), key=lambda x: -x[1])))
    return chiudi("danjohn", "Jina", [x[:2] for x in ok], [x[2] for x in ok if x[2]], sc, conta[0], len(scelti), pagine, stop, None, a.contatori)


def cerca(a):
    if a.genere == "uomo":  # negozio solo uomo
        try:
            return cerca_catalogo(a)
        except ValueError as e:  # formato cambiato: si prova la ricerca del sito
            print(f"CATALOGO NON LETTO ({e}): uso la ricerca del sito", file=sys.stderr)
        except OSError as e:  # blocco o lettore in errore: ci si ferma qui
            sc = dict(slim=0, fibre=0, polo=0, taglia=0, budget=0, colore=0, altro=0)
            return chiudi("danjohn", "Jina", [], [], sc, 1, 0, 0, "errore", str(e), a.contatori)
    return cerca_sito(a)


def cerca_sito(a):
    sc = dict(slim=0, fibre=0, polo=0, taglia=0, budget=0, colore=0, altro=0)
    ok, incompleti, visti, conta, letti, pagine, errore, vuote = [], [], set(), [0], 0, 0, None, 0
    stop = "finiti"
    try:
        for q in a.query if a.genere == "uomo" else []:  # negozio solo uomo
            for n in range(1, 7):
                conta[0] += 1
                trovati = prodotti(get(f"{BASE}/search?q={urllib.parse.quote_plus(q)}&type=product" + (f"&page={n}" if n > 1 else ""), "html"))
                nuovi = [h for h in trovati if h not in visti]
                if not trovati and n == 1 and len(a.query) == 1:
                    raise ValueError("pagina di ricerca senza prodotti: formato cambiato o nessun risultato")
                if not nuovi:
                    break
                pagine += 1
                for h in nuovi:
                    if len(ok) >= a.limite or letti >= a.max_schede:
                        break
                    visti.add(h)
                    if "kids" in h:
                        sc["altro"] += 1; continue
                    url = f"{BASE}/products/{h}"
                    s = leggi_scheda(h, conta); letti += 1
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
                    manca = mancanti(s, a.taglia)
                    if trovati[h] and s["prezzo"] not in trovati[h]:
                        manca.append("prezzo diverso dalla lista")
                    if manca:
                        incompleti.append(f"{url} ({', '.join(manca)})")
                    ok.append((s["prezzo"] or 0.0, riga(s, url, a.taglia)))
                if len(ok) >= a.limite or letti >= a.max_schede:
                    break
            if len(ok) >= a.limite or letti >= a.max_schede:
                stop = "K" if len(ok) >= a.limite else "schede"
                break
    except (OSError, ValueError, KeyError) as e:  # Blocco compreso: ci si ferma qui
        errore, stop = str(e), "errore"
    return chiudi("danjohn", "Jina", ok, incompleti, sc, conta[0], letti, pagine, stop, errore, a.contatori)


def autotest():
    """Senza rete."""
    pagina = ('<script>Shopify.currency = {"active":"EUR","rate":"1.0"}; Shopify.country = "IT";</script>'
              '<a href="/it-it/products/gift-card"></a><a href="/it-it/products/a-blu?_pos=1"></a><a href="/it-it/products/a-moro"></a>'
              '<span class="money">€29.99</span><a href="/it-it/products/b"></a><span class="money">€39.99</span>')
    assert prodotti(pagina) == {"a-blu": {29.99}, "a-moro": {29.99}, "b": {39.99}}
    try:
        prodotti(pagina.replace('"IT"', '"US"'))
        raise AssertionError("negozio USA accettato")
    except ValueError:
        pass
    js = json.dumps({"id": 1, "title": "Maglia scollo a v regular grigio medio", "price": 2999, "compare_at_price": 3999,
                     "tags": ["Grigio", "Grigio medio", "M", "L"], "featured_image": "//cdn.shopify.com/a.jpg",
                     "description": "<p>Regular Fit.</p><p>Composizione:</p><ul><li>70% lana</li><li>30% nylon</li></ul>",
                     "options": [{"name": "Size"}],
                     "variants": [{"option1": "M", "available": True}, {"option1": "L", "available": False}]}, separators=(",", ":"))
    s = scheda("testo " + js)
    assert s["composizione"] == "70% lana, 30% nylon" and s["colore"] == "grigio medio" and s["collo"] == "scollo a v"
    assert s["prezzo"] == 29.99 and s["listino"] == "39,99 €" and s["taglie"] == {"M": True, "L": False}
    assert s["vestibilita"] == "Regular" and s["immagine"] == "https://cdn.shopify.com/a.jpg"
    assert scheda(js.replace("regular grigio medio", "nera"))["colore"] == "nera"
    assert scheda("404 Not Found undefined") is None
    # catalogo intero: stessi campi della scheda, prezzo in euro come testo
    v = lambda t, ok: {"option1": t, "available": ok, "price": "29.99", "compare_at_price": "39.99"}
    p = lambda h, titolo, corpo, tipo="Maglie": {"id": 1, "handle": h, "title": titolo, "product_type": tipo, "body_html": corpo, "tags": [], "variants": [v("M", True), v("L", False)],
                                  "options": [{"name": "Size"}], "images": [{"src": "https://cdn.shopify.com/a.jpg"}]}
    cat = pagina_catalogo("Title: x\n" + json.dumps({"products": [p("a", "Maglia regular tortora", "Composizione: 100% cotone"), p("b", "Maglia blu", "Slim Fit. Composizione: 100% lana"),
                                                                 p("c", "Cravatta seta", "Composizione: 100% seta", "Cravatte")]}, separators=(",", ":")))
    s1, s = s, dati(cat[0])
    assert (s["prezzo"], s["listino"], s["taglie"], s["composizione"]) == (29.99, "39,99 €", {"M": True, "L": False}, "100% cotone")
    assert motivo_scarto(dati(cat[1])["nome"], dati(cat[1]), "", 20, 100, "M") == "slim"
    assert [x["handle"] for x in scegli(cat, ["maglia lana"], "")] == ["b", "a"] and [x["handle"] for x in scegli(cat, ["x"], "cravatt")] == ["c"]
    assert pagina_catalogo('{"products":[]}') == []
    for titolo, colore in (("Maglia regular tortora", "tortora"), ("Camicia a righe blu scuro slim", "blu scuro"), ('Polo in maglia moro "Volume"', "moro")):
        assert dati({**cat[0], "title": titolo, "tags": ["Maglia", "Regular", "Tortora", "Blu"]})["colore"] == colore
    s = s1
    try:
        pagina_catalogo("404 Not Found")
        raise AssertionError("catalogo illeggibile accettato")
    except ValueError:
        pass
    assert motivo_scarto(s["nome"], s, "", 100, 100, "L") == "taglia"
    assert motivo_scarto(s["nome"], s, "", 20, 100, "M") == "fibre"
    assert mancanti(dict(s, composizione=""), "") == ["composizione"]
    assert bloccata("Warning: Target URL returned error 429: Too Many Requests") and bloccata("Verifying your connection...")
    assert not bloccata(pagina)
    assert scheda(js.replace('"id":1,', '"id":1,"type":"Pantaloni",'))["categoria"] == "Pantaloni"
    print("autotest ok")


if __name__ == "__main__":
    a = argomenti(40, autotest)
    if a.cmd == "cerca":
        sys.exit(cerca(a))
    if a.cmd == "autotest":
        autotest()
    else:
        try:
            h = a.ref.split("?")[0].rstrip("/").split("/")[-1].removesuffix(".js")
            s = leggi_scheda(h, [0])
            if not s:
                raise ValueError("scheda illeggibile")
            print(json.dumps({"url": f"{BASE}/products/{h}", **s}, ensure_ascii=False, indent=2))
            sys.exit(3 if mancanti(s, "") else 0)
        except (OSError, ValueError, KeyError) as e:
            print(f"ERRORE: {e}"); sys.exit(2)
