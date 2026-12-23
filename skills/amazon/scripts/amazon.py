#!/usr/bin/env python3
"""Cerca prodotti su amazon.it leggendo le pagine pubbliche, senza login. Solo libreria standard.
Uso:
  amazon.py product <ASIN o URL /dp/>
  amazon.py apify --file <dataset.json> [--taglia L] [--budget 100] [--tipo REGEX] [--escludi REGEX] [--limite 20] [--costo USD] [--durata SECONDI] [--contatori CARTELLA]
        (legge i prodotti gia' scaricati con l'Actor Apify alfalfa/amazon-product-scraper; nessuna rete, nessun token)
  amazon.py cerca --query "maglione uomo lana" [--query ...] --taglia L --budget 100 \
        [--tipo REGEX] [--escludi REGEX] [--fibre 20] [--limite 20] [--max-schede 30] [--contatori CARTELLA]
`cerca` stampa righe `titolo | prezzo | colori | composizione | taglia | vestibilita | link | immagine | collo | venditore | voto | recensioni`,
una riga INCOMPLETI (se mancano dati) e una riga ESITO.
Prime NON e' leggibile dalla pagina anonima; non e' un requisito (nessuno scarto). Taglie e colore sono quelli dell'ASIN aperto.
La composizione e' quella dichiarata dal venditore.
Uscita: 0 ok, 2 bloccato o pagina illeggibile (usare la riserva), 3 righe con dati mancanti (completarle con la riserva).
Al primo 403/429/503 o CAPTCHA si ferma: nessun nuovo tentativo, nessun aggiramento.
"""
import html, json, os, re, sys, time, urllib.parse, urllib.request

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(QUI, "..", "..", "doppelganger", "scripts"))
sys.path.insert(0, os.path.join(QUI, "..", "..", "zalando", "scripts"))
from doppelganger import UA, categoria_da, con_categoria
from doppelganger import lista_taglie
from zalando import Blocco, dispo, argomenti, chiudi, mancanti, motivo_scarto

BASE = "https://www.amazon.it"
PAUSA = 2


def bloccata(page):
    return bool(re.search(r"validateCaptcha|captchacharacters|api-services-support@amazon|bm-verify|triggerInterstitialChallenge", page))


def get(url):
    time.sleep(PAUSA)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "it-IT,it;q=0.9",
                                               "Accept": "text/html,application/xhtml+xml"})
    with urllib.request.urlopen(req, timeout=30) as r:
        page = r.read().decode("utf-8", "replace")
    if bloccata(page):
        raise Blocco("Amazon mostra un controllo anti-robot")
    return page


def testo(x):
    return " ".join(html.unescape(re.sub(r"<(script|style)[^>]*>.*?</\1>|<[^>]+>", " ", x, flags=re.S)).split())


def primo(pattern, s):
    m = re.search(pattern, s, re.S)
    return testo(m.group(1)) if m else ""


def blocco_id(s, ident, n):
    """Lo stesso id puo' comparire due volte (segnaposto e contenuto): si uniscono."""
    return " ¦ ".join(s[s.rfind("<", 0, m.start()):m.start() + n] for m in re.finditer(f'id="{ident}"', s))


def asin_organici(page):
    out = []
    for c in re.split(r'(?=<div[^>]+data-asin="B\w{9}")', page)[1:]:
        tag = c[:c.find(">")]
        if "s-search-result" in tag and "AdHolder" not in tag:
            out.append(re.search(r'data-asin="(\w+)"', tag).group(1))
    return list(dict.fromkeys(out))


def taglie(page):
    blocco = blocco_id(page, "inline-twister-row-size_name", 60000)
    out = {}
    for li in re.split(r"<li", blocco.split("</ul>")[0])[1:]:
        nome = primo(r"swatch-title-text-display[^>]*>([^<]+)<", li)
        if nome:
            out[nome] = 'data-initiallyUnavailable="true"' not in li and "a-button-unavailable" not in li
    if not out:  # menu a tendina
        for classe, nome in re.findall(r'<option[^>]*class="(dropdown\w+)"[^>]*>([^<]+)<', page):
            out[nome.strip()] = classe != "dropdownUnavailable"
    return out or taglie_mobile(page)


def stato(page, chiave):
    """Un blocco <script type="a-state"> del layout mobile; {} se manca o non e' JSON."""
    m = re.search(rf'data-a-state="{{&quot;key&quot;:&quot;{chiave}&quot;}}">(.*?)</script>', page, re.S)
    try:
        return json.loads(m.group(1)) if m else {}
    except ValueError:
        return {}


def taglie_mobile(page):
    """Layout mobile: la lista visibile e' vuota, taglie e disponibilita' stanno nel JSON. Per il colore aperto:
    disponibile = la combinazione taglia+colore esiste e il suo ASIN non e' UNAVAILABLE. Manca un blocco: {}."""
    k = "twister-plus-mobile-inline-twister"
    ordine = stato(page, k + "-dim-list").get("key", [])
    scelte = stato(page, k).get("selectedDimensions", {})
    asin = stato(page, k + "-dims-to-asin-list")
    offerte = stato(page, k + "-featured-offer-asins-data")
    if "size_name" not in ordine or not (asin and offerte and all(d in scelte for d in ordine if d != "size_name")):
        return {}
    i = ordine.index("size_name")
    motivi = offerte.get("secondaryViewReasonByAsin", {})
    ok = {c.split(":")[i] for c, a in asin.items() if motivi.get(a) != "UNAVAILABLE"
          and all(v == str(scelte.get(d)) for d, v in zip(ordine, c.split(":")) if d != "size_name")}
    return {n: str(x) in ok for x, n in enumerate(stato(page, k + "-dim-val-list").get("size_name", []))}


def scheda(page):
    # desktop: id="productTitle"; mobile (lo User-Agent e' un iPhone): id="title"
    nome = primo(r'id="productTitle"[^>]*>([^<]+)<', page) or primo(r'id="title"[^>]*>([^<]+)<', page)
    if not nome:
        return None
    fatti = " ".join(blocco_id(page, i, 7000) for i in (
        "productFacts_T1_feature_div", "productFactsDesktopExpander", "productFactsDesktop_feature_div", "productOverview_feature_div",
        "detailBullets_feature_div", "prodDetails", "feature-bullets", "features_and_specs"))
    fatti = testo(re.sub(r"</(li|tr|div|h\d|p|ul|table)>", " ¦ ", fatti))  # fine di riga = fine del valore
    FINE = (r"(?= ?¦| Istruzioni | Tipo di | Paese | Informazioni | Lunghezza | Collo |Vestibilit| Manic| Polsini | Stile | Chiusura "
            r"| Cura del | Materiale | Numero | Visualizza |$)")

    def campo(*etichette):
        return next((v for v in (primo(rf"(?:{e})[\s:¦\u200e\u200f]+([^¦]{{1,120}}?){FINE}", fatti) for e in etichette) if v), "")

    prezzo = None
    m = re.search(r'priceToPay.{0,400}?a-price-whole">([\d.]+).{0,200}?a-price-fraction">(\d+)', page, re.S) or \
        re.search(r'id="corePrice.{0,800}?a-offscreen">\s*([\d.]+),(\d\d)', page, re.S)
    if m:
        prezzo = float(m.group(1).replace(".", "") + "." + m.group(2))
    vend = primo(r'offer-display-feature-text-message[^>]*>([^<]+)<', blocco_id(page, "merchantInfoFeature_feature_div", 2500))
    # "Nome, Pantaloni, Uomo, ..." nel <title>: il riquadro delle briciole arriva vuoto
    return {"nome": nome, "categoria": primo(r"<title[^>]*>[^<]*?, ([^,<]+), (?:Uomo|Donna|Unisex)\b", page), "prezzo": prezzo, "listino": "",
            "composizione": campo("Composizione materiale", "Composizione del tessuto", "Composizione"),
            "collo": campo("Tipo di collo", "Collo :", "Still?e del colletto", "Tipo di scollo", "Stile del collo"), "vestibilita": campo("Tipo di vestibilità", "Tipo di forma", "Vestibilità"),
            "chiusura": campo("Tipo di chiusura"), "taglie": taglie(page),
            "colore": primo(r'id="inline-twister-expanded-dimension-text-color_name"[^>]*>([^<]+)<', page),
            "venditore": vend,
            "voto": primo(r'id="acrPopover"[^>]*title="([\d,]+) su', page) or primo(r'id="acrCustomerReviewLink".{0,600}?a-icon-alt">([\d,]+) su', page),
            "recensioni": primo(r'id="acrCustomerReviewText"[^>]*>\(?([\d.]+)', page) or primo(r'id="acrCustomerReviewLink".{0,900}?aria-label="([\d.]+) Recension', page),
            "immagine": primo(r'data-old-hires="(https://[^"]+)"', page) or primo(r'id="main-image"[^>]*data-a-hires="(https://[^"]+)"', page)}


def riga(s, url, taglia):
    stock = ", ".join(t for t, ok in s["taglie"].items() if ok)
    disp = "da verificare" if not s["taglie"] else (f"{dispo(s['taglie'], taglia)} (in stock: {stock})" if taglia else stock or "tutte esaurite")
    campi = (con_categoria(s["nome"][:120], s.get("categoria", "")), "da verificare" if s["prezzo"] is None else f"{s['prezzo']:.2f}", s["colore"] or "-",
             s["composizione"] or "da verificare", disp, s["vestibilita"] or "non indicata", url, s["immagine"] or "-",
             s["collo"] or "non indicato", s["venditore"] or "non indicato", s["voto"] or "-", s["recensioni"] or "-")
    return " | ".join(str(x).replace("|", "/").replace("\n", " ").strip() for x in campi)


def leggi_scheda(asin):
    return scheda(get(f"{BASE}/dp/{asin}?th=1&psc=1"))


def cerca(a):
    sc = dict(slim=0, fibre=0, polo=0, taglia=0, budget=0, colore=0, altro=0)
    ok, incompleti, visti, chiamate, letti, pagine, errore, vuote = [], [], set(), 0, 0, 0, None, 0
    stop = "finiti"
    try:
        for q in a.query:
            for n in range(1, 4):
                qs = [("k", q), ("s", "review-rank")] + ([("rh", f"p_36:-{int(a.budget * 100)}")] if a.budget < 1e9 else []) \
                    + ([("page", n)] if n > 1 else [])
                chiamate += 1
                trovati = asin_organici(get(f"{BASE}/s?{urllib.parse.urlencode(qs)}"))
                nuovi = [x for x in trovati if x not in visti]
                if not trovati and n == 1:
                    raise ValueError("pagina di ricerca senza risultati organici: formato cambiato o pagina vuota")
                if not nuovi:
                    break
                pagine += 1
                for asin in nuovi:
                    if len(ok) >= a.limite or letti >= a.max_schede:
                        break
                    visti.add(asin)
                    url = f"{BASE}/dp/{asin}"
                    chiamate += 1; letti += 1
                    s = leggi_scheda(asin)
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
    except (OSError, ValueError, KeyError) as e:  # HTTPError (403/429/503) compreso: ci si ferma qui
        errore, stop = str(e), "errore"
    if ok:
        print("Prime: non verificato (non e' un requisito, nessuno scarto).")
    return chiudi("amazon", "pagine pubbliche", ok, incompleti, sc, chiamate, letti, pagine, stop, errore, a.contatori)


# ---------------------------------------------------------------- Apify (solo lettura di un file gia' scaricato)
EN_IT = [(r"crew[- ]?neck|round[- ]?neck", "girocollo"), (r"turtle[- ]?neck|roll[- ]?neck|mock[- ]?neck|high[- ]?neck", "collo alto lupetto"),
         (r"v[- ]?neck", "scollo a V"), (r"half[- ]?zip|1/4 zip|zip(?:per|ped)?\b", "zip"), (r"\bjumpers?\b|\bsweaters?\b", "maglione"),
         (r"sweatshirt", "felpa"), (r"t-?shirt|\btee\b", "maglietta"), (r"cardigan", "cardigan"), (r"\bvest\b|waistcoat", "gilet"),
         (r"hood(?:ed|ie)", "cappuccio"), (r"slim fit|slim", "slim"), (r"button(?:s|ed)?\b", "bottoni")]
FIBRE_EN_IT = [(r"cotton", "cotone"), (r"polyester", "poliestere"), (r"acrylic", "acrilico"), (r"polyamide", "poliammide"),
               (r"elastane|spandex", "elastan"), (r"wool", "lana"), (r"linen", "lino"), (r"silk", "seta"), (r"viscose|rayon", "viscosa"),
               (r"nylon", "poliammide"), (r"cashmere", "cashmere"), (r"leather", "pelle")]


def it(testo_en, tabella=EN_IT):
    """Aggiunge i termini italiani che i filtri (regex italiane) si aspettano; l'originale resta."""
    extra = [it_ for pat, it_ in tabella if re.search(pat, testo_en or "", re.I)]
    return (testo_en or "") + (" " + " ".join(extra) if extra else "")


FIBRE_RE = r"cotton|polyester|acrylic|polyamide|nylon|elastane|spandex|wool|cashmere|linen|silk|viscose|rayon|modal|lyocell|alpaca|mohair|leather|polyurethane"
CHIAVI_MATERIALE = re.compile(r"fabric|material|composition|composizione|materiale|tessuto|outer|shell|lining", re.I)


def testi_di(v):
    """Appiattisce un campo dell'Actor (stringa, lista di stringhe o di {key,value}, dizionario) in righe di testo."""
    if isinstance(v, str):
        return [v]
    if isinstance(v, dict):
        if "key" in v and "value" in v and isinstance(v["value"], (str, int, float)):
            return [f"{v['key']}: {v['value']}"]
        return [f"{k}: {x}" for k, x in v.items() if isinstance(x, (str, int, float))] + [t for x in v.values() if isinstance(x, (list, dict)) for t in testi_di(x)]
    if isinstance(v, list):
        return [t for x in v for t in testi_di(x)]
    return []


def composizione_apify(x, attr):
    """Composizione con percentuali: prima gli attributi di materiale/tessuto, poi tabelle specifiche, punti elenco e descrizione.
    Senza percentuali ma con nomi di fibre, restituisce solo i nomi (come prima); altrimenti vuoto ("da verificare")."""
    fonti = [f"{k}: {v}" for k, v in attr.items() if CHIAVI_MATERIALE.search(str(k))]
    fonti += [t for t in testi_di(x.get("productOverview")) if CHIAVI_MATERIALE.search(t)]
    fonti += testi_di(x.get("features")) + testi_di(x.get("description"))
    pat = re.compile(rf"(\d{{1,3}}(?:[.,]\d)?)\s*%\s*(?:recycled\s+|virgin\s+|new\s+)?({FIBRE_RE})|({FIBRE_RE})\s*[:(]?\s*(\d{{1,3}})\s*%", re.I)
    for t in fonti:
        trovati, tot = [], 0.0
        for m in pat.finditer(t):  # si ferma a 100%: i valori dopo (fodera, imbottitura) non sono il tessuto esterno
            trovati.append((m.group(1) or m.group(4), (m.group(2) or m.group(3)).lower()))
            tot += float(trovati[-1][0].replace(",", "."))
            if tot >= 99:
                break
        if tot >= 90:
            return it(", ".join(f"{p}% {f}" for p, f in trovati), FIBRE_EN_IT)
    ft = attr.get("Fabric Type", "")
    if re.search(r"\d\s*%|%\s*\d", ft) or re.search(FIBRE_RE, ft, re.I):
        return it(ft, FIBRE_EN_IT)
    return ""


def scheda_apify(x):
    """Un prodotto dell'Actor -> stesso dizionario di scheda(). Taglie = quelle ELENCATE per il colore mostrato (stock per taglia: ignoto)."""
    kv = lambda lista: {e.get("key"): e.get("value") for e in (lista or []) if isinstance(e, dict)}
    attr, va = kv(x.get("attributes")), kv(x.get("variantAttributes"))
    colore = next((va[k] for k in ("Colour", "Color", "Colour Name", "Color Name") if va.get(k)), "") or attr.get("Colour", "")
    taglie = {}
    for v in x.get("variantDetails") or []:
        a = kv(v.get("attributes"))
        c = next((a[k] for k in ("Colour", "Color", "Colour Name", "Color Name") if a.get(k)), "")
        t = next((a[k] for k in ("Size", "Size Name") if a.get(k)), "")
        if t and (not colore or c == colore):
            taglie[str(t).upper()] = True
    mio = next((va[k] for k in ("Size", "Size Name") if va.get(k)), "")
    if mio:
        taglie.setdefault(str(mio).upper(), True)
    pr = (x.get("price") or {}).get("value")
    lp = (x.get("listPrice") or {}).get("value")
    titolo = x.get("title") or ""
    marca = (x.get("brand") or "").strip()
    senza_marca = re.sub(rf"^{re.escape(marca)}\s*", "", titolo, flags=re.I) if marca else titolo  # "Polo Club" non e' un polo
    nome_filtri = it(senza_marca)
    return {"nome": titolo, "categoria": it(categoria_da(str(x.get("breadCrumbs") or "").split(">"))), "nome_filtri": nome_filtri, "prezzo": float(pr) if pr is not None else None,
            "listino": f"{lp:.2f}".replace(".", ",") + " €" if lp else "",
            "composizione": composizione_apify(x, attr),
            "collo": it(attr.get("Neck Style", "")), "vestibilita": it(attr.get("Fitting type", "")), "chiusura": it(attr.get("Closure Type", "")),
            "taglie": taglie, "colore": colore, "venditore": (x.get("seller") or {}).get("name", "") if isinstance(x.get("seller"), dict) else (x.get("seller") or ""),
            "voto": str(x.get("stars")).replace(".", ",") if x.get("stars") else "", "recensioni": str(x.get("reviewsCount") or ""),
            "immagine": x.get("thumbnailImage") or "", "dettagli": bool(x.get("detailsComplete"))}


def riga_apify(s, url, taglia):
    elenco = ", ".join(sorted(s["taglie"]))
    if not s["taglie"]:
        disp = "da verificare"
    elif taglia:
        disp = ", ".join(f"{t} " + ("elencata" if t in s["taglie"] else "non elencata") for t in lista_taglie(taglia)) + f" (elencate: {elenco}; stock per taglia non verificato)"
    else:
        disp = f"elencate: {elenco}; stock per taglia non verificato"
    prezzo = "da verificare" if s["prezzo"] is None else f"{s['prezzo']:.2f}"
    campi = (con_categoria(s["nome"][:120], s.get("categoria", "")), prezzo, s["colore"] or "-", s["composizione"] or "da verificare", disp, s["vestibilita"] or "non indicata", url,
             s["immagine"] or "-", s["collo"] or "non indicato", s["venditore"] or "non indicato", s["voto"] or "-", s["recensioni"] or "-")
    return " | ".join(str(x).replace("|", "/").replace("\n", " ").strip() for x in campi)


def carica_apify(percorso):
    dati = json.load(open(percorso, encoding="utf-8"))
    if isinstance(dati, dict):  # involucri possibili: {"items": [...]} o {"data": {"items": [...]}}
        dati = dati.get("items") or (dati.get("data") or {}).get("items") or []
    if not isinstance(dati, list) or not dati or not all(isinstance(x, dict) and x.get("asin") for x in dati):
        raise ValueError("file Apify vuoto o in formato non riconosciuto")
    if not any((x.get("domain") or "amazon.it") == "amazon.it" and "amazon.it" in str(x.get("url", "")) for x in dati):
        raise ValueError("i prodotti non vengono da amazon.it (negozio sbagliato nell'input dell'Actor)")
    return dati


def da_apify(a):
    sc = dict(slim=0, fibre=0, polo=0, taglia=0, budget=0, colore=0, altro=0)
    ok, incompleti, errore, visti, letti = [], [], None, set(), 0
    stop = "finiti"
    try:
        dati = carica_apify(a.file)
        for x in dati:
            if x.get("isSponsored") or x["asin"] in visti:
                continue
            visti.add(x["asin"]); letti += 1
            if len(ok) >= a.limite:
                stop = "K"; break
            s = scheda_apify(x)
            url = f"{BASE}/dp/{x['asin']}"
            motivo = motivo_scarto(s["nome_filtri"], s, a.escludi, a.fibre, a.budget, a.taglia, a.tipo)
            if motivo:
                sc[motivo] += 1; continue
            if mancanti(s, a.taglia):
                incompleti.append(f"{url} ({', '.join(mancanti(s, a.taglia))})")
            ok.append((s["prezzo"] or 0.0, riga_apify(s, url, a.taglia)))
        totale = sum(1 for x in dati if not x.get("isSponsored"))
        con_dettagli = sum(1 for x in dati if x.get("detailsComplete"))
    except (OSError, ValueError, KeyError) as e:
        errore, stop, totale, con_dettagli = str(e), "errore", 0, 0
    costo = a.costo if a.costo is not None else round(len(dati) * 0.00028 + con_dettagli * 0.0015, 4) if not errore else 0
    if ok:
        print("Prime: non verificato (non e' un requisito, nessuno scarto). Stock per taglia: non fornito da Apify (taglie solo elencate).")
    via = f"Apify alfalfa/amazon-product-scraper ({'costo' if a.costo is not None else 'stima'} {costo} USD, {totale} prodotti, {con_dettagli} con dettagli)"
    cod = chiudi("amazon", via, ok, incompleti, sc, 1, letti, 1, stop, errore, a.contatori, durata=a.durata if a.durata is not None else "-")
    return cod


def argomenti_apify():
    import argparse
    ap = argparse.ArgumentParser(prog="amazon.py apify")
    ap.add_argument("--file", required=True)
    ap.add_argument("--taglia", default=""); ap.add_argument("--budget", type=float, default=1e9)
    ap.add_argument("--tipo", default=""); ap.add_argument("--escludi", default=""); ap.add_argument("--fibre", type=int, default=20)
    ap.add_argument("--limite", type=int, default=20); ap.add_argument("--costo", type=float, default=None)
    ap.add_argument("--contatori", default=""); ap.add_argument("--durata", type=int, default=None)  # secondi della chiamata Apify; assente = "-"
    return ap.parse_args(sys.argv[2:])


def autotest():
    """Senza rete."""
    li = lambda t, u: f'<li data-asin="B000000001" data-initiallyUnavailable="{u}"><span class="a-size-base swatch-title-text-display"> {t} </span></li>'
    page = ('<span id="productTitle" class="x"> Marca Maglione &amp; co </span><span class="priceToPay x"><span><span class="a-price-whole">1.021<span class="a-price-decimal">,</span></span><span class="a-price-fraction">80</span></span></span>'
            '<div id="productFactsDesktopExpander"><h3>Composizione materiale</h3> 100% Poliacrilico <h3>Istruzioni di lavaggio</h3> x <li>Collo : Paricollo</li><li>Vestibilità : Knit Fit</li></div>'
            '<span id="inline-twister-expanded-dimension-text-color_name" class="y"> Nero </span>'
            f'<div id="inline-twister-row-size_name"><ul>{li("M", "false")}{li("L", "true")}</ul></div>'
            '<div id="merchantInfoFeature_feature_div">Venditore <span class="offer-display-feature-text-message">Hisir</span></div>'
            '<span id="acrPopover" title="4,3 su 5 stelle"></span><span id="acrCustomerReviewText" class="z">(1.370)</span>'
            '<img data-old-hires="https://m.media-amazon.com/images/I/a.jpg">')
    s = scheda(page)
    assert s["nome"] == "Marca Maglione & co" and s["prezzo"] == 1021.80 and s["composizione"] == "100% Poliacrilico"
    assert s["collo"] == "Paricollo" and s["vestibilita"] == "Knit Fit" and s["colore"] == "Nero"
    assert s["taglie"] == {"M": True, "L": False} and s["venditore"] == "Hisir"
    assert s["voto"] == "4,3" and s["recensioni"] == "1.370" and s["immagine"].endswith("a.jpg")
    assert scheda("<html></html>") is None
    card = lambda a, cls: f'<div data-asin="{a}" data-component-type="s-search-result" class="{cls}"><h2><span>t</span></h2></div>'
    hl = '<span id="productTitle">m</span><div id="features_and_specs"><div><span>Stile del collo</span></div><div><span>Scollo rotondo</span></div><div><span>Tipo di forma</span></div><div><span>Slim fit</span></div></div>'
    hl = hl.replace('<div id="features_and_specs">', '<div id="features_and_specs"></div>' + "x" * 8000 + '<div id="features_and_specs">')
    assert scheda(hl)["collo"] == "Scollo rotondo" and scheda(hl)["vestibilita"] == "Slim fit"
    assert asin_organici(card("B000000001", "AdHolder") + card("B000000002", "x") + card("B000000002", "x")) == ["B000000002"]
    assert bloccata("... validateCaptcha ...") and not bloccata(page)
    assert bloccata('<script>triggerInterstitialChallenge(); "bm-verify"</script>')
    assert scheda(page + "<div id=\"prodDetails\"><table><tr><th>Stile del colletto</th><td>Girocollo</td></tr></table></div>")["collo"] == "Paricollo"
    assert scheda('<span id="productTitle">m</span><div id="prodDetails"><table><tr><th>Stille del colletto</th><td>Scollo rotondo</td></tr></table></div>')["collo"] == "Scollo rotondo"
    assert motivo_scarto(s["nome"], s, "", 20, 2000, "") == "fibre"
    ap = lambda **k: {"asin": "B0TEST0001", "title": "Marca Men's Crew Neck Sweater", "brand": "Marca", "price": {"value": 30.0}, "stars": 4.4, "reviewsCount": 10,
                      "seller": {"name": "Amazon"}, "url": "https://www.amazon.it/dp/B0TEST0001", "domain": "amazon.it", "detailsComplete": True,
                      "attributes": [{"key": "Fabric Type", "value": "100% cotton"}, {"key": "Neck Style", "value": "Crew Neck"}],
                      "variantAttributes": [{"key": "Size", "value": "M"}, {"key": "Colour", "value": "Blue"}],
                      "variantDetails": [{"attributes": [{"key": "Size", "value": "L"}, {"key": "Colour", "value": "Blue"}]},
                                         {"attributes": [{"key": "Size", "value": "S"}, {"key": "Colour", "value": "Red"}]}], **k}
    sa = scheda_apify(ap())
    assert sa["taglie"] == {"L": True, "M": True} and sa["composizione"] == "100% cotton cotone" and "girocollo" in sa["nome_filtri"] and sa["prezzo"] == 30.0
    assert motivo_scarto(sa["nome_filtri"], sa, "", 20, 100, "XL") == "taglia" and motivo_scarto(sa["nome_filtri"], sa, "", 20, 100, "L") is None
    assert motivo_scarto(sa["nome_filtri"], sa, "girocollo", 20, 100, "") == "altro"
    pc = scheda_apify(ap(title="Polo Club Knitted Jumper", brand="Polo Club"))
    assert motivo_scarto(pc["nome_filtri"], pc, "", 20, 100, "") is None  # marca "Polo" non e' un polo
    ac = scheda_apify(ap(attributes=[{"key": "Fabric Type", "value": "74% acrylic, 26% cotton"}]))
    assert motivo_scarto(ac["nome_filtri"], ac, "", 20, 100, "") == "fibre"
    assert scheda_apify(ap(attributes=[], variantDetails=[]))["composizione"] == ""
    # composizione dalle caratteristiche (bullet) o dalla tabella specifiche quando "Fabric Type" non c'e' o non ha percentuali
    bu = scheda_apify(ap(attributes=[], features=["Warm winter coat", "Material: 60% Wool, 40% Polyester. Lining: 100% polyester"]))
    assert bu["composizione"].startswith("60% wool, 40% polyester") and "lana" in bu["composizione"] and "100% polyester" not in bu["composizione"]
    po = scheda_apify(ap(attributes=[], productOverview=[{"key": "Material composition", "value": "80% cotton, 20% nylon"}]))
    assert "80% cotton" in po["composizione"] and "poliammide" in po["composizione"]
    assert scheda_apify(ap(attributes=[], features=["Warm coat 50% off"]))["composizione"] == ""  # sconto: non e' una fibra
    t = "<title>Marca Modello, Pantaloni, Uomo, Denim, 34W / 32L : Amazon.it: Moda</title>"
    assert scheda(t + page)["categoria"] == "Pantaloni"
    assert riga(scheda(t + page), "u", "").startswith("Marca Maglione & co [cat: Pantaloni] | ")
    c = scheda_apify(ap(breadCrumbs="Moda > Uomo > Abbigliamento > Pantaloni"))
    assert c["categoria"] == "Abbigliamento > Pantaloni" and riga_apify(c, "u", "").split(" | ")[0].endswith("[cat: Abbigliamento > Pantaloni]")
    assert motivo_scarto(c["nome_filtri"], c, "", 20, 100, "", "pantalon") is None
    # layout mobile (User-Agent iPhone): titolo in id="title", taglie nel JSON a-state
    st = lambda k, v: f'<script type="a-state" data-a-state="{{&quot;key&quot;:&quot;twister-plus-mobile-inline-twister{k}&quot;}}">{json.dumps(v)}</script>'
    mobile = ('<h1><span id="title" class="a-color-base"> Marca Chino </span></h1><span class="priceToPay"><span class="a-price-whole">59<span>,</span></span><span class="a-price-fraction">99</span></span>'
              '<div id="productFacts_T1_feature_div"><div role="listitem"><div><span>Composizione materiale</span></div> <div><span>98% Cotone, 2% Elastan</span></div> </div></div>'
              '<a id="acrCustomerReviewLink"><i><span class="a-icon-alt">4,2 su 5 stelle</span></i> <span aria-label="433 Recensioni"> (433) </span></a>'
              '<img id="main-image" data-a-image-name="mainImage" data-a-hires="https://m.media-amazon.com/images/I/b.jpg"/>'
              + st("", {"selectedDimensions": {"size_name": 1, "color_name": 1}}) + st("-dim-list", {"key": ["size_name", "color_name"]})
              + st("-dim-val-list", {"size_name": ["30W / 32L", "32W / 32L", "34W / 32L", "36W / 32L"], "color_name": ["Nero", "Blu"]})
              + st("-dims-to-asin-list", {"0:1": "B000000010", "1:1": "B000000011", "2:1": "B000000012", "3:0": "B000000013"}))
    offerte = st("-featured-offer-asins-data", {"secondaryViewReasonByAsin": {"B000000010": "FEATURED_OFFER_DISQUALIFIED", "B000000012": "UNAVAILABLE"}})
    sm = scheda(mobile + offerte)
    assert sm and sm["nome"] == "Marca Chino" and sm["prezzo"] == 59.99 and sm["composizione"] == "98% Cotone, 2% Elastan"
    assert sm["taglie"] == {"30W / 32L": True, "32W / 32L": True, "34W / 32L": False, "36W / 32L": False}  # 36W esiste solo in altro colore
    assert sm["voto"] == "4,2" and sm["recensioni"] == "433" and sm["immagine"].endswith("b.jpg")
    assert scheda(mobile)["taglie"] == {}  # senza il blocco disponibilita': da verificare, non "tutte disponibili"
    print("autotest ok")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "apify":
        sys.exit(da_apify(argomenti_apify()))
    a = argomenti(30, autotest)
    if a.cmd == "cerca":
        sys.exit(cerca(a))
    if a.cmd == "autotest":
        autotest()
    else:
        try:
            m = re.search(r"\b(B[0-9A-Z]{9})\b", a.ref)
            s = leggi_scheda(m.group(1) if m else a.ref)
            if not s:
                raise ValueError("scheda illeggibile")
            print(json.dumps({"url": a.ref, "prime": "non verificato", **s}, ensure_ascii=False, indent=2))
        except (OSError, ValueError, KeyError) as e:
            print(f"ERRORE: {e}"); sys.exit(2)
