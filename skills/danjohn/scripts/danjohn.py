#!/usr/bin/env python3
"""Cerca prodotti su danjohn.com/it-it leggendo le pagine tramite Jina Reader (l'accesso diretto da' 403). Senza chiave, solo libreria standard.
Uso:
  danjohn.py product <URL o handle del prodotto>
  danjohn.py cerca --query "maglia lana" [--query ...] --taglia L --budget 100 \
        [--tipo REGEX] [--escludi REGEX] [--fibre 20] [--limite 20] [--max-schede 40] [--contatori CARTELLA]
`cerca` stampa righe `titolo | prezzo | colori | composizione | taglia | vestibilita | link | immagine | collo | venditore`,
una riga INCOMPLETI (se mancano dati) e una riga ESITO.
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
        d = json.loads(page[page.index('{"id"'):page.rindex("}") + 1])
        titolo, varianti = d["title"], d["variants"]
    except (ValueError, KeyError):
        return None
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
    colori = [t for t in d.get("tags") or [] if len(t) > 2 and re.search(rf"\b{re.escape(t)}\b", titolo, re.I)]
    ultima = re.findall(r"[a-zà-ù]{3,}", titolo, re.I)  # tag assente o al maschile ("Nero" per "nera"): ultima parola del titolo
    img = d.get("featured_image") or ""
    listino = d.get("compare_at_price") or 0
    return {"categoria": d.get("type") or "", "nome": titolo, "colore": max(colori, key=len).lower() if colori else (ultima[-1].lower() if ultima else ""),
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


def cerca(a):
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
