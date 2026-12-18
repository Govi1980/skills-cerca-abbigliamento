#!/usr/bin/env python3
"""Cerca prodotti su amazon.it leggendo le pagine pubbliche, senza login. Solo libreria standard.
Uso:
  amazon.py product <ASIN o URL /dp/>
  amazon.py cerca --query "maglione uomo lana" [--query ...] --taglia L --budget 100 \
        [--tipo REGEX] [--escludi REGEX] [--fibre 20] [--limite 20] [--max-schede 30] [--contatori CARTELLA]
`cerca` stampa righe `titolo | prezzo | colori | composizione | taglia | vestibilita | link | immagine | collo | venditore | voto | recensioni`,
una riga INCOMPLETI (se mancano dati) e una riga ESITO.
Prime NON e' leggibile dalla pagina anonima: va verificato a parte. Taglie e colore sono quelli dell'ASIN aperto.
La composizione e' quella dichiarata dal venditore.
Uscita: 0 ok, 2 bloccato o pagina illeggibile (usare la riserva), 3 righe con dati mancanti (completarle con la riserva).
Al primo 403/429/503 o CAPTCHA si ferma: nessun nuovo tentativo, nessun aggiramento.
"""
import html, json, os, re, sys, time, urllib.parse, urllib.request

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(QUI, "..", "..", "doppelganger", "scripts"))
sys.path.insert(0, os.path.join(QUI, "..", "..", "zalando", "scripts"))
from doppelganger import UA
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
    return out


def scheda(page):
    nome = primo(r'id="productTitle"[^>]*>([^<]+)<', page)
    if not nome:
        return None
    fatti = " ".join(blocco_id(page, i, 7000) for i in (
        "productFactsDesktopExpander", "productFactsDesktop_feature_div", "productOverview_feature_div",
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
    return {"nome": nome, "prezzo": prezzo, "listino": "",
            "composizione": campo("Composizione materiale", "Composizione del tessuto", "Composizione"),
            "collo": campo("Tipo di collo", "Collo :", "Still?e del colletto", "Tipo di scollo", "Stile del collo"), "vestibilita": campo("Tipo di vestibilità", "Tipo di forma", "Vestibilità"),
            "chiusura": campo("Tipo di chiusura"), "taglie": taglie(page),
            "colore": primo(r'id="inline-twister-expanded-dimension-text-color_name"[^>]*>([^<]+)<', page),
            "venditore": vend, "voto": primo(r'id="acrPopover"[^>]*title="([\d,]+) su', page),
            "recensioni": primo(r'id="acrCustomerReviewText"[^>]*>\(?([\d.]+)', page),
            "immagine": primo(r'data-old-hires="(https://[^"]+)"', page)}


def riga(s, url, taglia):
    stock = ", ".join(t for t, ok in s["taglie"].items() if ok)
    disp = "da verificare" if not s["taglie"] else (f"{dispo(s['taglie'], taglia)} (in stock: {stock})" if taglia else stock or "tutte esaurite")
    campi = (s["nome"][:120], "da verificare" if s["prezzo"] is None else f"{s['prezzo']:.2f}", s["colore"] or "-",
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
        print("Prime: NON verificato su nessuna riga; verificarlo sui finalisti.")
    return chiudi("amazon", "pagine pubbliche", ok, incompleti, sc, chiamate, letti, pagine, stop, errore, a.contatori)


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
    print("autotest ok")


if __name__ == "__main__":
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
