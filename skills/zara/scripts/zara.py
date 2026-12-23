#!/usr/bin/env python3
"""Zara Italia: filtra i prodotti gia' scaricati con l'Actor Apify scrapewise/zara-scraper. Solo libreria standard, nessuna rete, nessun token.
Uso:
  zara.py apify --file <dataset.json> [--taglia L] [--budget 100] [--tipo REGEX] [--escludi REGEX] [--fibre 20] [--limite 20] [--costo USD] [--durata SECONDI] [--contatori CARTELLA]
Stampa righe `titolo | prezzo | colore | composizione | taglia | vestibilita | link | immagine | collo | venditore | voto | recensioni`
(stesso formato di amazon.py), una riga INCOMPLETI se mancano dati e una riga ESITO. Le taglie hanno lo stato reale (in_stock, low_on_stock = disponibile;
out_of_stock, coming_soon = non disponibile). Stesse regole degli altri script: slim, polo in maglia, fibre, budget, taglia, esclusioni.
Uscita: 0 ok, 2 file illeggibile o prodotti non di Zara Italia (usare la catena della skill), 3 righe con dati mancanti.
Input dell'Actor (impostazioni predefinite): {"searchQueries": ["maglione"], "country": "it", "language": "it", "section": "MAN", "maxItems": 20}.
"""
import json, os, re, sys

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(QUI, "..", "..", "doppelganger", "scripts"))
sys.path.insert(0, os.path.join(QUI, "..", "..", "zalando", "scripts"))
from zalando import chiudi, mancanti, motivo_scarto, riga

DISPONIBILI = ("in_stock", "low_on_stock")


# "family" dell'Actor e' un codice spagnolo (PANTALON, ...): si aggiunge il nome italiano per --tipo
ES_IT = {"PANTALON": "pantaloni", "BERMUDA": "bermuda", "CAMISA": "camicia", "CAMISETA": "t-shirt", "SUDADERA": "felpa",
         "ABRIGO": "cappotto", "CAZADORA": "giubbotto", "AMERICANA": "giacca blazer", "PUNTO": "maglieria maglione",
         "ZAPATO": "scarpe", "GABARDINA": "trench"}


def scheda(x):
    desc = x.get("description") or ""
    nome = x.get("name") or ""
    testo = f"{nome}. {desc}"
    taglie = {str(t.get("name")).upper(): t.get("availability") in DISPONIBILI for t in x.get("sizes") or [] if t.get("name")}
    comp = re.sub(r"^\s*ESTERNO:\s*", "", x.get("compositionText") or "", flags=re.I)
    vest = re.search(r"\b(slim|regular|relaxed|oversize|straight|boxy|skinny)\s+fit\b", testo, re.I)
    collo = re.search(r"\bcollo\s+(?:rotondo|alto|mezzo alto|a V|con zip|con chiusura[^.,]*|[a-zà-ù]+)|\bscollo\s+[a-zà-ù ]{1,12}", desc + " " + nome, re.I)
    pr, prev = x.get("price"), x.get("previousPrice")
    fam = str(x.get("family") or "")
    return {"nome": nome, "categoria": " ".join(filter(None, [fam, ES_IT.get(fam.upper())])), "link": x.get("url") or "", "nome_filtri": testo, "prezzo": float(pr) if pr is not None else None,
            "listino": f"{float(prev):.2f}".replace(".", ",") + " €" if prev else "", "composizione": comp,
            "collo": collo.group(0).strip() if collo else "", "vestibilita": vest.group(0) if vest else "", "chiusura": "",
            "taglie": taglie, "colore": x.get("colorName") or "", "venditore": "Zara", "voto": "", "recensioni": "",
            "immagine": x.get("image") or (x.get("images") or [""])[0] or ""}


def carica(percorso):
    dati = json.load(open(percorso, encoding="utf-8"))
    if isinstance(dati, dict):
        dati = dati.get("items") or (dati.get("data") or {}).get("items") or []
    if not isinstance(dati, list) or not dati or not all(isinstance(x, dict) for x in dati):
        raise ValueError("file Apify vuoto o in formato non riconosciuto")
    if all(x.get("error") for x in dati):
        raise ValueError("l'Actor ha restituito solo errori")
    buoni = [x for x in dati if not x.get("error")]
    if not any("zara.com/it/" in str(x.get("url", "")) and x.get("currency", "EUR") == "EUR" for x in buoni):
        raise ValueError("i prodotti non vengono da Zara Italia (country/language sbagliati nell'input dell'Actor)")
    return buoni


def cerca(a):
    sc = dict(slim=0, fibre=0, polo=0, taglia=0, budget=0, colore=0, altro=0)
    ok, incompleti, errore, visti, letti, stop, dati = [], [], None, set(), 0, "finiti", []
    try:
        dati = carica(a.file)
        for x in dati:
            chiave = (x.get("colorProductId") or x.get("url"))
            if chiave in visti:
                continue
            visti.add(chiave); letti += 1
            if len(ok) >= a.limite:
                stop = "K"; break
            s = scheda(x)
            motivo = motivo_scarto(s["nome_filtri"], s, a.escludi, a.fibre, a.budget, a.taglia, a.tipo)
            if motivo:
                sc[motivo] += 1; continue
            if mancanti(s, a.taglia):
                incompleti.append(f"{x.get('url')} ({', '.join(mancanti(s, a.taglia))})")
            ok.append((s["prezzo"] or 0.0, riga(s, x.get("url") or "-", a.taglia) + " | - | -"))
    except (OSError, ValueError, KeyError) as e:
        errore, stop = str(e), "errore"
    costo = a.costo if a.costo is not None else round(0.005 + len(dati) * 0.001, 4)
    via = f"Apify scrapewise/zara-scraper ({'costo' if a.costo is not None else 'stima'} {costo} USD, {len(dati)} prodotti-colore)"
    return chiudi("zara", via, ok, incompleti, sc, 1, letti, 1, stop, errore, a.contatori, durata=a.durata if a.durata is not None else "-")


def argomenti():
    import argparse
    ap = argparse.ArgumentParser(prog="zara.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("apify"); c.add_argument("--file", required=True)
    c.add_argument("--taglia", default=""); c.add_argument("--budget", type=float, default=1e9)
    c.add_argument("--tipo", default=""); c.add_argument("--escludi", default=""); c.add_argument("--fibre", type=int, default=20)
    c.add_argument("--limite", type=int, default=20); c.add_argument("--costo", type=float, default=None); c.add_argument("--contatori", default="")
    c.add_argument("--durata", type=int, default=None)  # secondi della chiamata Apify fatta dal principale; assente = "-" (non misurato)
    sub.add_parser("autotest")
    return ap.parse_args()


def autotest():
    """Senza rete."""
    x = {"name": "PULLOVER COLLO CON ZIP SOFT", "price": 49.95, "previousPrice": None, "colorName": "Écru", "compositionText": "ESTERNO: 37% poliestere, 36% acrilico, 18% poliammide, 9% lana",
         "description": "Pullover in maglia relaxed fit. Collo alto con chiusura frontale a zip.", "url": "https://www.zara.com/it/it/p1.html", "currency": "EUR", "colorProductId": "1",
         "sizes": [{"name": "S", "availability": "in_stock"}, {"name": "M", "availability": "out_of_stock"}, {"name": "L", "availability": "low_on_stock"}]}
    s = scheda(x)
    assert s["taglie"] == {"S": True, "M": False, "L": True} and s["vestibilita"] == "relaxed fit" and s["collo"].startswith("Collo alto") and s["composizione"].startswith("37%")
    assert motivo_scarto(s["nome_filtri"], s, "zip", 90, 100, "") == "altro"
    assert motivo_scarto(s["nome_filtri"], s, "", 20, 100, "") == "fibre"
    s2 = scheda({**x, "compositionText": "ESTERNO: 100% lana", "name": "POLO IN MAGLIA", "description": "Polo regular fit in maglia."})
    assert motivo_scarto(s2["nome_filtri"], s2, "", 20, 100, "") == "polo"
    s3 = scheda({**x, "compositionText": "ESTERNO: 100% lana", "name": "MAGLIONE", "description": "Maglione slim fit."})
    assert motivo_scarto(s3["nome_filtri"], s3, "", 20, 100, "") == "slim"
    s4 = scheda({**x, "compositionText": "ESTERNO: 100% lana", "name": "MAGLIONE", "description": "Maglione regular fit. Collo rotondo."})
    assert motivo_scarto(s4["nome_filtri"], s4, "", 20, 100, "M") == "taglia"
    assert motivo_scarto(s4["nome_filtri"], s4, "", 20, 100, "S") is None
    z = scheda({**x, "name": "Z1975 DENIM", "description": "", "family": "PANTALON", "subfamily": "B.PANTALON"})
    assert "pantaloni" in z["categoria"] and motivo_scarto(z["nome_filtri"], z, "", 100, 100, "", r"\bpantaloni\b") is None
    assert riga(z, "u", "").startswith("Z1975 DENIM [cat: ")
    print("autotest ok")


if __name__ == "__main__":
    a = argomenti()
    if a.cmd == "autotest":
        autotest()
    else:
        sys.exit(cerca(a))
