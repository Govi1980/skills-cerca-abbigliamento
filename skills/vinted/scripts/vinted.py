#!/usr/bin/env python3
"""Cerca annunci su vinted.it leggendo le pagine pubbliche (dati RSC), senza login ne' cookie. Solo libreria standard.
Uso:
  vinted.py product <URL o id dell'annuncio>
  vinted.py cerca --query "maglione scollo a v" [--query ...] --taglia L --budget 30 \
        [--escludi REGEX] [--fibre 20] [--limite 20] [--max-schede 30] [--contatori CARTELLA]
`cerca` tiene solo "Nuovo con cartellino", "Nuovo senza cartellino" e "Ottime" e stampa righe
`titolo [condizioni] | prezzo | colori | composizione | taglia | vestibilita | link | immagine` e una riga ESITO.
Legge una scheda al secondo. Al primo 403/429 o controllo anti-robot si ferma: nessun nuovo tentativo.
"""
import argparse, contextlib, io, json, os, re, sys, time, urllib.parse, urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "doppelganger", "scripts"))
from doppelganger import senza_marca_polo, NATURALI, NON_NAT, T0, cartella_contatori, UA, fibre_non_naturali, lista_taglie, parti_taglia, senza_w, categoria_da, con_categoria

BASE = "https://www.vinted.it"
BUONE_CONDIZIONI = ("Nuovo con cartellino", "Nuovo senza cartellino", "Ottime")


FIB = "|".join(NATURALI + NON_NAT)


def percentuali_fibre(testo):
    """Solo le coppie fibra/percentuale scritte nella descrizione."""
    return ", ".join(dict.fromkeys(x.lower() for x in re.findall(rf"\d{{1,3}}\s*%\s*(?:di\s+)?\b(?:{FIB})\b|\b(?:{FIB})\b\s*\d{{1,3}}\s*%", testo, re.I)))


def get(url, riprova=True):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "it-IT,it;q=0.9",
                                               "RSC": "1", "Accept": "text/x-component"})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            page = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        if e.code == 429 and riprova:  # una pausa e un solo nuovo tentativo; 403 e anti-robot non si riprovano
            time.sleep(60)
            return get(url, False)
        raise
    if "captcha-delivery" in page:
        raise OSError("controllo anti-robot di Vinted")
    return page


def annunci(page):
    """Elenco degli annunci di una pagina di ricerca."""
    i = page.find('"items":[{"id":')
    if i < 0:
        if '"items":[]' in page:
            return []
        raise ValueError("formato della pagina di ricerca cambiato")
    righe = json.JSONDecoder().raw_decode(page, i + len('"items":'))[0]
    return [r["productItem"] for r in righe if r.get("productItem")]


def testo_json(s):
    return json.loads(f'"{s}"')


def scheda(page):
    a = {k: testo_json(v) for k, v in
         re.findall(r'"code":"(brand|size|status|material|color)","data":\{[^{}]*?"value":"((?:[^"\\]|\\.)*)"', page)}
    d = re.search(r'"description":"((?:[^"\\]|\\.)*)","image"', page)
    a["descrizione"] = testo_json(d.group(1)) if d else ""
    b = re.search(r'"breadcrumbs":\[(.*?)\]', page)
    a["categoria"] = categoria_da(testo_json(t) for t, u in re.findall(r'"title":"((?:[^"\\]|\\.)*)","url":"([^"]*)"', b.group(1) if b else "")
                                  if "/brand/" not in u)  # l'ultima briciola e' la marca
    a["venduto"] = '"can_buy":false' in page or '"is_reserved":true' in page
    return a


def product(ref):
    m = re.search(r"(\d{6,})(-[^/?#]*)?", ref)
    if not m:
        raise ValueError("serve l'URL o l'id dell'annuncio")
    url = f"{BASE}/items/{m.group(1)}{m.group(2) or ''}"
    return {"url": url, **scheda(get(url + "?_rsc=1"))}


def taglia_e_stato(p):
    parti = [x.strip() for x in ((p.get("itemBox") or {}).get("secondLine") or "").split("·")]
    return (parti[0], parti[-1]) if len(parti) > 1 else ("", parti[0])


def cerca(a):
    escl = re.compile(a.escludi, re.I) if a.escludi else None
    sc = dict(slim=0, fibre=0, polo=0, taglia=0, budget=0, colore=0, altro=0)
    trovati, ok, chiamate, letti, errore = {}, [], 0, 0, None
    try:
        for q in a.query:
            qs = [("search_text", q), ("status_ids[]", 6), ("status_ids[]", 1), ("status_ids[]", 2), ("_rsc", 1)]
            if a.budget < 1e9:
                qs.append(("price_to", a.budget))
            chiamate += 1
            for p in annunci(get(f"{BASE}/catalog?{urllib.parse.urlencode(qs)}")):
                trovati.setdefault(p["id"], p)
        for p in trovati.values():
            if len(ok) >= a.limite or letti >= a.max_schede:
                break
            nome, (taglia, stato) = p.get("title") or "", taglia_e_stato(p)
            prezzo = float(p["price"]["amount"])
            if stato not in BUONE_CONDIZIONI:
                sc["altro"] += 1; continue
            richieste = lista_taglie(a.taglia)
            if a.taglia and not set(richieste) & parti_taglia(senza_w(taglia, richieste)):
                sc["taglia"] += 1; continue
            if prezzo > a.budget:
                sc["budget"] += 1; continue
            if re.search(r"\bslim\b", nome, re.I):
                sc["slim"] += 1; continue
            if escl and escl.search(nome):
                sc["altro"] += 1; continue
            time.sleep(1)
            s = scheda(get(f"{BASE}{p['url']}?_rsc=1")); chiamate += 1; letti += 1
            testo = nome + " " + s["descrizione"]
            materiale = s.get("material", "")
            if s["venduto"] or (escl and escl.search(testo)):
                sc["altro"] += 1; continue
            if re.search(r"\bslim\b", testo, re.I):
                sc["slim"] += 1; continue
            if re.search(r"\bpolo\b", senza_marca_polo(nome), re.I) and re.search(r"maglia|maglieria|lana|cashmere|merino|knit", testo + " " + materiale, re.I) \
                    and not re.search(r"piqu[eé]", testo, re.I):
                sc["polo"] += 1; continue
            percentuali = percentuali_fibre(s["descrizione"])
            nn, certo = fibre_non_naturali(percentuali or materiale)
            if certo or (nn is not None and nn > a.fibre):
                sc["fibre"] += 1; continue
            img = (p.get("thumbnailUrl") or "-")
            ok.append((prezzo, " | ".join(str(x).replace("|", "/").replace("\n", " ").strip() for x in (
                f"{con_categoria(nome, s.get('categoria'))} [{stato}]", f"{prezzo:.2f}", s.get("color") or "-", (percentuali or materiale)[:80] or "da verificare",
                taglia or "-", "-", BASE + p["url"], img))))
    except (OSError, ValueError, KeyError) as e:  # HTTPError (403/429) compreso: ci si ferma qui
        errore = str(e)
    for _, riga in sorted(ok, key=lambda x: x[0]):
        print(riga)
    if errore:
        print(f"ERRORE: {errore}")
    stato = "errore" if errore else ("ok" if ok else "nessun risultato")
    stop = "errore" if errore else "K" if len(ok) >= a.limite else "schede" if letti >= a.max_schede else "finiti"
    print(f"ESITO: {stato}, {len(ok)} risultati, via pagine RSC, {chiamate} chiamate, 0 crediti | contatori: letti {letti}, "
          f"idonei {len(ok)}, scarti slim {sc['slim']} fibre {sc['fibre']} polo {sc['polo']} taglia {sc['taglia']} "
          f"budget {sc['budget']} colore {sc['colore']} altro {sc['altro']}, pagine {len(a.query)}, stop {stop}")
    if a.contatori:
        a.contatori = cartella_contatori(a.contatori)
        coppie = [("esito", stato), ("risultati", len(ok)), ("via", "pagine RSC"), ("chiamate", chiamate), ("crediti", 0),
                  ("letti", letti), ("idonei", len(ok))] + list(sc.items()) + [("pagine", len(a.query)), ("stop", stop),
                  ("errore", (errore or "-").replace("|", "/").replace("\n", " ")), ("ripieghi", "-"), ("letto", 0), ("durata", int(time.time() - T0))]
        with open(os.path.join(a.contatori, "vinted.txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(f"{k}={v}" for k, v in coppie) + "\n")
    return 2 if errore else 0


def autotest():
    """Senza rete."""
    p = 'x"items":[{"id":1,"productItem":{"id":1,"title":"a","itemBox":{"secondLine":"L · Ottime"}}}],"y":1'
    assert taglia_e_stato(annunci(p)[0]) == ("L", "Ottime")
    s = scheda('"code":"material","data":{"title":"M","value":"Cotone, Lana"},"description":"d \\"x\\"","image":"", "can_buy":true')
    assert s["material"] == "Cotone, Lana" and s["descrizione"] == 'd "x"' and not s["venduto"]
    assert percentuali_fibre("Mix 70% e 30%, 100% Merino, taglia 5") == "100% merino"
    assert percentuali_fibre("100% lana. 100% Lana") == "100% lana"
    # IT 44 / W34 cercando 50, 52, W34, M: scartato per taglia (get finto, senza rete)
    global get
    vero, get = get, lambda url, riprova=True: ('x"items":[{"id":1,"productItem":{"id":1,"title":"a","url":"/items/1",'
                                                '"price":{"amount":"5"},"itemBox":{"secondLine":"IT 44 / W34 · Nuovo con cartellino"}}}],"y":1')
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            cerca(argparse.Namespace(query=["x"], taglia="50,52,W34,M", budget=1e9, escludi="", fibre=20,
                                     limite=20, max_schede=30, contatori=""))
    finally:
        get = vero
    assert "scarti slim 0 fibre 0 polo 0 taglia 1" in out.getvalue(), out.getvalue()
    b = ('"breadcrumbs":[{"title":"Uomo","url":"/catalog/5-men"},{"title":"Vestiti","url":"/catalog/2050-clothing"},{"title":"Pantaloni","url":"/catalog/34-trousers"},'
         '{"title":"Pantaloni chino","url":"/catalog/1820-chinos"},{"title":"X Pantaloni chino","url":"/catalog/1820-chinos/brand/1-x"}]')
    assert scheda(b)["categoria"] == "Pantaloni > Pantaloni chino"
    print("autotest ok")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("cerca"); c.add_argument("--query", action="append", required=True)
    c.add_argument("--taglia", default=""); c.add_argument("--budget", type=float, default=1e9)
    c.add_argument("--escludi", default=""); c.add_argument("--fibre", type=int, default=20)
    c.add_argument("--limite", type=int, default=20); c.add_argument("--max-schede", type=int, default=30)
    c.add_argument("--contatori", default="")
    d = sub.add_parser("product"); d.add_argument("ref")
    sub.add_parser("autotest")
    a = ap.parse_args()
    if a.cmd == "cerca":
        sys.exit(cerca(a))
    if a.cmd == "autotest":
        autotest()
    else:
        try:
            print(json.dumps(product(a.ref), ensure_ascii=False, indent=2))
        except (OSError, ValueError) as e:
            print(f"ERRORE: {e}"); sys.exit(2)
