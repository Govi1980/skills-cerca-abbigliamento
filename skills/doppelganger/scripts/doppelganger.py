#!/usr/bin/env python3
"""Cerca prodotti su doppelganger.it (Salesforce Commerce Cloud). Solo libreria standard.
Uso:
  doppelganger.py search "camicia bianca" [--limit 12]
  doppelganger.py product DGCC1002FR [--color "DK SKY"]   (accetta anche l'URL)
  doppelganger.py cerca --query "camicia bianca" [--query "camicia lino"] --taglia L --budget 100 \
        [--escludi REGEX] [--fibre 20] [--limite 20] [--contatori CARTELLA]
Output: JSON su stdout, tranne `cerca`: righe `titolo | prezzo | colori | composizione | taglia | vestibilita | link | immagine`
piu' una riga ESITO con i contatori (il principale lo lancia senza sub-agente). I colori in taglia sono elencati,
non filtrati: il confronto con la palette lo fa il chiamante. Con --contatori scrive CARTELLA/doppelganger.txt
nel formato fisso di cerca-abbigliamento/scripts/contatori.py.
"""
import argparse, contextlib, html, io, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request

T0 = time.time()  # avvio del processo: gli script dei negozi scrivono `durata` (secondi) nei contatori


def cartella_contatori(c):
    """Cartella dei contatori, idempotente: se `c` e' un file esistente (errore Errno 17 del 19 dic) non fallisce.
    Un file con una sola riga che e' una cartella esistente la indica; altrimenti si usa `<cartella del file>/contatori`."""
    if os.path.isfile(c):
        try:
            riga = open(c, encoding="utf-8").read().strip().splitlines()
        except OSError:
            riga = []
        c = riga[0].strip() if len(riga) == 1 and os.path.isdir(riga[0].strip()) else os.path.join(os.path.dirname(c), "contatori")
    os.makedirs(c, exist_ok=True)
    return c
from concurrent.futures import ThreadPoolExecutor

sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "zalando", "scripts"))

BASE = "https://www.doppelganger.it"
STORE = BASE + "/on/demandware.store/Sites-Doppelganger-Site/it_IT"
UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Safari/604.1"


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "it-IT,it;q=0.9"})
    with urllib.request.urlopen(req, timeout=25) as r:
        return r.read().decode("utf-8", "replace")


def search(q, limit):
    url = f"{STORE}/Search-UpdateGrid?q={urllib.parse.quote(q)}&sz={limit}&start=0"
    page = get(url)
    seen, out = set(), []
    for raw in re.findall(r'data-analytics-schemadata="([^"]+)"', page):
        try:
            d = json.loads(html.unescape(raw))
        except ValueError:
            continue
        pid = d.get("sku")
        if not pid or pid in seen:
            continue
        seen.add(pid)
        offer = d.get("offers") or {}
        out.append({
            "pid": pid,
            "nome": d.get("name"),
            "prezzo_eur": offer.get("price") if offer.get("price") is not None else offer.get("lowPrice"),
            "disponibile": "InStock" in str(offer.get("availability")),
            "url": d.get("url"),
        })
    return {"query": q, "risultati": out[:limit]}


def variation(pid, color=None, size=None):
    qs = [f"pid={pid}", "quantity=1"]
    if color is not None:
        qs.append(f"dwvar_{pid}_color={urllib.parse.quote(color)}")
    if size is not None:
        qs.append(f"dwvar_{pid}_size={urllib.parse.quote(size)}")
    return json.loads(get(f"{STORE}/Product-Variation?" + "&".join(qs)))["product"]


def attrs(p):
    flat = {}
    for g in p.get("attributes") or []:
        for a in g.get("attributes", []):
            flat[a.get("label")] = ", ".join(str(v) for v in (a.get("value") or []))
    return flat


def product(ref, color_filter=None):
    m = re.search(r"([A-Z0-9]{8,14})\.html", ref)
    pid = m.group(1) if m else ref.strip()
    base = variation(pid)
    va = {a["id"]: a for a in base.get("variationAttributes", [])}
    colors = [v["value"] for v in va.get("color", {}).get("values", [])] or [None]
    if color_filter:
        colors = [c for c in colors if c and c.lower() == color_filter.lower()] or colors
    sizes = [v["value"] for v in va.get("size", {}).get("values", [])] or [None]
    jobs = [(c, s) for c in colors for s in sizes]

    def check(job):
        c, s = job
        try:
            p = variation(pid, c, s)
            return c, s, bool(p.get("available") and p.get("readyToOrder")), (p.get("availability") or {}).get("messages")
        except Exception as e:  # singola variante non raggiungibile
            return c, s, None, [str(e)]

    with ThreadPoolExecutor(8) as ex:
        results = list(ex.map(check, jobs))
    stock = {}
    for c, s, ok, msg in results:
        stock.setdefault(c or "-", {})[s or "-"] = "disponibile" if ok else ("sconosciuto" if ok is None else "esaurito")
    a = attrs(base)
    price = (base.get("price") or {})
    return {
        "pid": pid,
        "nome": base.get("productName"),
        "url": BASE + "/it/" + pid + ".html",
        "prezzo": (price.get("sales") or {}).get("formatted"),
        "prezzo_listino": (price.get("list") or {}).get("formatted") if price.get("list") else None,
        "composizione": a.get("Composizione"),
        "vestibilita": a.get("Vestibilità"),
        "tipo": a.get("Tipo"),
        "stagione": a.get("Stagione"),
        "dettagli": a.get("Dettagli"),
        "cura": next((x.get("value") for g in base.get("attributes", []) for x in g.get("attributes", []) if x.get("label") == "careLabels"), None),
        "valutazione": base.get("rating"),
        "disponibilita_per_colore_taglia": stock,
    }


NATURALI = ("cotone", "cotton", "lino", "linen", "canapa", "lana", "wool", "merino", "cashmere", "seta", "silk", "alpaca", "mohair")
NON_NAT = ("poliestere", "polyester", "acrilico", "acrilica", "acrylic", "poliacrilico", "polyacryl", "poliammide", "poliamide", "nylon", "polyamide", "elastan",
           "elastane", "lycra", "viscosa", "viscose", "modal", "modale", "lyocell", "tencel", "acetato", "poliuretano", "ecopelle", "similpelle")


def lista_taglie(t):
    """'L, XL' -> ['L', 'XL'] (maiuscole, senza doppioni): l'utente puo' chiedere piu' taglie."""
    return list(dict.fromkeys(x.strip().upper() for x in re.split(r"[,;]", t or "") if x.strip()))


IT_W = 14  # taglia italiana dei pantaloni = vita in pollici + 14 (IT 46 = W32); vale solo se l'etichetta non dichiara la taglia IT


def equivalenti_it_w(parti, etichetta=""):
    """Taglie equivalenti italiana <-> vita W: da "32W" o "W32" si ottiene "46"; da "46" si ottengono "W32" e "32W".
    Nessuna conversione se l'etichetta dichiara gia' la taglia italiana ("IT 44 / W34") o ha un numero W accanto a un numero IT."""
    if re.search(r"\bIT ?\d{2}\b", str(etichetta), re.I):
        return set()
    extra = set()
    ha_w = any(re.fullmatch(r"W\d{2}|\d{2}W", p) for p in parti)
    for p in parti:
        m = re.fullmatch(r"W(\d{2})|(\d{2})W", p)
        if m:
            n = int(m.group(1) or m.group(2))
            if 26 <= n <= 48:
                extra.add(str(n + IT_W))
        elif p.isdigit() and 40 <= int(p) <= 62 and not ha_w:
            n = int(p) - IT_W
            extra |= {f"W{n}", f"{n}W"}
    return extra


def parti_taglia(etichetta):
    """'32W / 32L' -> {'32W / 32L', '32W', '32L', '46'}: una taglia a piu' misure vale per ognuna (vita, lunghezza, taglia italiana
    equivalente della vita)."""
    e = str(etichetta or "").strip().upper()
    if not e:
        return set()
    parti = {e, *(x for x in re.split(r"[\s/]+", e) if x)}
    return parti | equivalenti_it_w(parti, e)


def taglia_chiesta(etichetta, richieste):
    """True se l'etichetta del negozio (anche "32W / 32L") contiene una delle taglie richieste."""
    return bool(parti_taglia(etichetta) & set(richieste))


def decide_it(taglia, richieste):
    """True se l'annuncio dichiara la taglia italiana ("IT 44") e si cercano taglie numeriche: il numero W non conta."""
    return bool(re.search(r"\bIT \d{2}\b", taglia, re.I)) and any(t.isdigit() for t in richieste)


def senza_w(taglia, richieste):
    """'IT 44 / W34' cercando 50, 52, W34 -> 'IT 44 / '."""
    return re.sub(r"\bW ?\d{2}\b", "", taglia, flags=re.I) if decide_it(taglia, richieste) else taglia


def tipo_ok(tipo, titolo, link="", categoria=""):
    """--tipo si cerca nel titolo, nelle parole del link e nella categoria dichiarata dal negozio."""
    slug = urllib.parse.unquote(re.split(r"[?#]", str(link))[0].rstrip("/").rsplit("/", 1)[-1])
    return any(re.search(tipo, t, re.I) for t in (str(titolo), re.sub(r"[-_.]+", " ", slug), str(categoria)) if t)


def categoria_da(nomi):
    """Ultimi due livelli di un percorso di categorie: ['Uomo', 'Pantaloni', 'Chino'] -> 'Pantaloni > Chino'."""
    return " > ".join([str(n).strip() for n in nomi or [] if str(n or "").strip()][-2:])


def con_categoria(nome, categoria):
    """Titolo stampato con la categoria in coda: filtra.py la stacca e la usa per --tipo."""
    return f"{nome} [cat: {categoria}]" if categoria else nome


PARTI = re.compile(r"\b(?P<interna>(?:materiale\s+dell\W?\s*)?(?:fodera|lining|imbottitura|padding|filling|spalmatura|coating|"
                   r"(?:rivestimento\s+)?interno|composizione\s+intern\w+|altre\s+parti|other\s+parts))\b[^:;.%\d]{0,25}:?"
                   r"|\b(?:tessuto\s+(?:principale|esterno)|(?:materiale\s+)?esterno|outer(?:\s+shell)?|shell|composizione[^:;.%\d]{0,25}|"
                   r"materiale|parte\s+\w+|dietro|maniche)\s*:", re.I)


RIGENERATE = re.compile(r"\b(?:riciclat[oaie]|recycled|rigenerat[oaie]|vergine)\b", re.I)  # "poliestere riciclato 60%" resta poliestere
MARCA_POLO = re.compile(r"(?:\bu\.? ?s\.? )?\bpolo (?:ralph lauren|assn\.?|club)", re.I)
ALTRO_CAPO = re.compile(r"maglion|pullover|cardigan|sweater|jumper|girocollo|dolcevita|lupetto|felpa|camici|pantalon|chino|jeans|giacc|t-?shirt", re.I)


def senza_marca_polo(titolo):
    """Via la marca ("Polo Ralph Lauren", "U.S. Polo Assn.") solo se il titolo nomina anche un altro capo: nel dubbio resta una polo."""
    resto = MARCA_POLO.sub(" ", titolo)
    return resto if ALTRO_CAPO.search(resto) else titolo


def stoffa_esterna(comp):
    """Testi delle sole parti esterne del capo: via fodera, imbottitura, spalmatura e altre parti, prima o dopo che siano scritte.
    "Cotone (10%), Poliestere (90%)" si legge come "10% Cotone, 90% Poliestere"."""
    comp = RIGENERATE.sub("", comp or "")
    comp, parti, inizio, interna = re.sub(r"([a-zà-ù][a-zà-ù\-]*)\s*\(\s*(\d{1,3}(?:[.,]\d+)?)\s*%\s*\)", r"\2% \1", comp or "", flags=re.I), [], 0, False
    for m in [*PARTI.finditer(comp), None]:
        pezzo = comp[inizio:m.start() if m else len(comp)]
        if interna:  # la parte interna finisce a ; . o ): quello che segue e' di nuovo esterno solo se ha percentuali
            pezzo = (re.split(r";|\.(?!\d)|\)", pezzo, maxsplit=1) + [""])[1]
            pezzo = pezzo if "%" in pezzo else ""
        if re.search(r"\w", pezzo):
            parti.append(pezzo)
        if m:
            inizio, interna = m.end(), bool(m.group("interna"))
    return parti


def fibre_non_naturali(comp):
    """(percentuale non naturale o None, scarto_certo), solo sulla stoffa esterna; con piu' parti esterne vale la peggiore.
    Senza percentuali: None; solo fibre non naturali nominate: certo."""
    parti = stoffa_esterna(comp)
    note = [x for x in map(_fibre, parti) if x[0] is not None]
    return max(note) if note else _fibre(" ".join(parti))


def _fibre(comp):
    fib = "|".join(NATURALI + NON_NAT)
    dopo = re.findall(rf"\b({fib})\b\s*(\d{{1,3}})\s*%", comp, re.I)          # "Cotone 98% Elastan 2%"
    prima = re.findall(rf"(\d{{1,3}})\s*%\s*(?:di\s+)?\b({fib})\b", comp, re.I)  # "100% lana"
    coppie = [(p, n) for n, p in dopo] if len(dopo) > len(prima) else prima
    if coppie:
        return sum(int(p) for p, n in coppie if n.lower() in NON_NAT), False
    nom = {w.lower() for w in re.findall(r"[A-Za-zà-ù]+", comp)}
    return None, bool(nom & set(NON_NAT)) and not (nom & set(NATURALI))


def cerca(a):
    """Ricerca completa senza sub-agente: cerca, filtra e legge le schede solo per la taglia richiesta."""
    escl = re.compile(a.escludi, re.I) if a.escludi else None
    sc = dict(slim=0, fibre=0, polo=0, taglia=0, budget=0, colore=0, altro=0)
    from zalando import chiudi  # qui: zalando importa questo modulo
    chiamate, trovati, ok, letti, errore = 0, {}, [], 0, None
    try:
        for q in a.query:
            chiamate += 1
            for r in search(q, 12)["risultati"]:
                trovati.setdefault(r["pid"], r)
        for r in trovati.values():
            if len(ok) >= a.limite or (a.max_schede and letti >= a.max_schede):
                break
            nome = r.get("nome") or ""
            if not r.get("disponibile"):
                sc["altro"] += 1; continue
            if r.get("prezzo_eur") is not None and float(r["prezzo_eur"]) > a.budget:
                sc["budget"] += 1; continue
            if re.search(r"\bslim\b", nome, re.I):
                sc["slim"] += 1; continue
            if escl and escl.search(nome):
                sc["altro"] += 1; continue
            letti += 1; chiamate += 1
            try:
                base = variation(r["pid"])
            except urllib.error.HTTPError as e:
                if e.code < 500:  # 403/429: ci si ferma
                    raise
                # scheda rotta sul sito: il capo resta, da verificare, e la ricerca continua
                ok.append((float(r.get("prezzo_eur") or 0), " | ".join(str(x).replace("|", "/") for x in (
                    nome, f"{float(r['prezzo_eur']):.2f}" if r.get("prezzo_eur") else "-", "-", "da verificare", ", ".join(f"{t} non verificata" for t in lista_taglie(a.taglia)) or "-",
                    "-", r.get("url") or "-", "-"))))
                continue
            at = attrs(base)
            comp, vest = at.get("Composizione") or "", at.get("Vestibilità") or ""
            tipo = at.get("Tipo") or ""
            if re.search(r"\bpolo\b", nome, re.I) and re.search(r"maglia|maglieria|lana|cashmere|merino|knit", nome + " " + tipo + " " + comp, re.I) \
                    and not re.search(r"piqu[eé]|jersey", nome + " " + comp, re.I):
                sc["polo"] += 1; continue
            if re.search(r"\bslim\b", vest, re.I):
                sc["slim"] += 1; continue
            if escl and escl.search(" ".join([nome, tipo, vest, at.get("Dettagli") or ""])):
                sc["altro"] += 1; continue
            nn, certo = fibre_non_naturali(comp)
            if certo or (nn is not None and nn > a.fibre):
                sc["fibre"] += 1; continue
            va = {x["id"]: x for x in base.get("variationAttributes", [])}
            colori = [v["value"] for v in va.get("color", {}).get("values", [])] or [None]
            taglie = [v["value"] for v in va.get("size", {}).get("values", [])] or [None]
            if a.taglia:
                taglie = [t for t in taglie if t and taglia_chiesta(t, lista_taglie(a.taglia))]
                if not taglie:
                    sc["taglia"] += 1; continue

            def check(job):
                c, t = job
                try:
                    p = variation(r["pid"], c, t)
                    return (c, t), bool(p.get("available") and p.get("readyToOrder"))
                except Exception:
                    return (c, t), None
            with ThreadPoolExecutor(8) as ex:
                esiti = list(ex.map(check, [(c, t) for c in colori for t in taglie]))
            chiamate += len(esiti)
            liberi = sorted({c[0] for c, o in esiti if o and c[0]})
            if not liberi and not all(o is None for _, o in esiti):
                sc["taglia"] += 1; continue
            if not a.taglia:
                tg = "-"
            elif liberi:
                tg = ", ".join(f"{t} " + ("disponibile" if any(o and c[1] == t for c, o in esiti) else "non disponibile") for t in taglie)
            else:
                tg = ", ".join(f"{t} non verificata" for t in taglie)
            prezzo = r.get("prezzo_eur")
            ok.append((float(prezzo) if prezzo is not None else 0.0,
                       " | ".join(x.replace("|", "/").replace("\n", " ").strip() for x in (
                           con_categoria(nome, tipo), f"{float(prezzo):.2f}" if prezzo is not None else "-", ", ".join(liberi) or "-",
                           comp[:160] or "da verificare", tg, vest or "-", r.get("url") or "-", "-"))))
    except Exception as e:  # 403/429 compresi: ci si ferma qui, i capi gia' letti restano
        errore = str(e)
    stop = "errore" if errore else "K" if len(ok) >= a.limite else "schede" if a.max_schede and letti >= a.max_schede else "finiti"
    return chiudi("doppelganger", "Salesforce JSON", ok, [], sc, chiamate, letti, len(a.query), stop, errore, a.contatori,
                  durata=int(time.time() - T0))  # zalando ha un suo T0: qui vale l'avvio di questo script


def autotest():
    """Senza rete."""
    global search, variation
    assert senza_marca_polo("Polo Ralph Lauren Maglione").strip() == "Maglione"
    assert senza_marca_polo("U.S. Polo Assn. Pullover").strip() == "Pullover"
    assert "Polo" in senza_marca_polo("Polo Ralph Lauren in maglia")  # nel dubbio resta polo
    assert fibre_non_naturali("Poliestere riciclato 60%, cotone 40%")[0] == 60
    veri = search, variation

    def finta(pid, color=None, size=None):
        if pid == "B":
            raise OSError("timed out")
        return {"attributes": [], "variationAttributes": [{"id": "color", "values": [{"value": "blu"}]}], "available": True, "readyToOrder": True}
    search, variation = lambda q, l: {"risultati": [{"pid": x, "nome": "Maglione " + x, "disponibile": True, "prezzo_eur": 20} for x in "AB"]}, finta
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            esito = cerca(argparse.Namespace(query=["m"], taglia="", budget=1e9, escludi="", fibre=20, limite=20, max_schede=0, contatori=""))
    finally:
        search, variation = veri
    assert esito == 2 and "Maglione A | 20.00" in out.getvalue() and "ESITO: errore, 1 risultati" in out.getvalue(), out.getvalue()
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
    p = sub.add_parser("product"); p.add_argument("ref"); p.add_argument("--color")
    sub.add_parser("autotest")
    a = ap.parse_args()
    if a.cmd == "autotest":
        sys.exit(autotest())
    if a.cmd == "cerca":
        sys.exit(cerca(a))
    try:
        res = search(a.q, a.limit) if a.cmd == "search" else product(a.ref, a.color)
    except Exception as e:
        print(json.dumps({"errore": str(e)}, ensure_ascii=False)); sys.exit(1)
    print(json.dumps(res, ensure_ascii=False, indent=2))
