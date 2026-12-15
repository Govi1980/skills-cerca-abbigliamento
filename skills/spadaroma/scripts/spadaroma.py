#!/usr/bin/env python3
"""Spada Roma: legge l'intero catalogo pubblico (Shopify products.json, ~3 chiamate),
filtra in codice e stampa solo i candidati. Sola lettura, solo libreria standard.
Uso: spadaroma.py --tipo "maglia|maglione|pullover|cardigan" --colori marrone,cammello \
        --taglia L --budget 100 [--escludi REGEX] [--limite 10] [--fibre 20]
Exit 2 = errore di rete: usare la catena di lettura della skill."""
import argparse, json, os, re, shutil, subprocess, sys, tempfile, time, urllib.request

BASE = "https://spadaroma.com/products.json?limit=250&page="
UA = "Mozilla/5.0 (compatible; skill-cerca-abbigliamento)"
NON_NAT = ("poliestere", "polyester", "acrilico", "acrylic", "poliammide", "nylon", "elastan",
           "lycra", "viscosa", "viscose", "modal", "lyocell", "tencel", "acetato", "poliuretano")
CACHE = os.path.join(tempfile.gettempdir(), "spadaroma_catalogo.json")
TTL = 3600


def get(url):
    """curl (se c'e') con agente dichiarato; altrimenti urllib. Su 429 una pausa e un solo nuovo tentativo, poi errore."""
    for attempt, pausa in enumerate((10, 0)):
        try:
            if shutil.which("curl"):
                r = subprocess.run(["curl", "-s", "-m", "30", "-A", UA, "-w", "\n%{http_code}", url],
                                   capture_output=True, text=True, timeout=40)
                corpo, _, code = r.stdout.rpartition("\n")
                if code != "200":
                    raise RuntimeError(f"HTTP {code}")
                return json.loads(corpo)
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.load(resp)
        except Exception:
            if attempt == 1:
                raise
            time.sleep(pausa)


def catalogo():
    """Ritorna (prodotti, chiamate, da_cache)."""
    if os.path.exists(CACHE) and time.time() - os.path.getmtime(CACHE) < TTL:
        with open(CACHE, encoding="utf-8") as f:
            return json.load(f), 0, True
    prodotti, chiamate = [], 0
    for page in range(1, 9):
        if page > 1:
            time.sleep(1)
        chiamate += 1
        batch = get(BASE + str(page)).get("products", [])
        prodotti += batch
        if len(batch) < 250:
            break
    with open(CACHE, "w", encoding="utf-8") as f:
        json.dump(prodotti, f)
    return prodotti, chiamate, False


def testo(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", html or "")).strip()


NATURALI = ("cotone", "lino", "canapa", "lana", "merino", "cashmere", "caschmere", "seta", "alpaca", "mohair", "cammello")


def fibre(desc):
    """Ritorna (percentuale non naturale o None, composizione breve o None, scarto_certo).
    scarto_certo = nominate solo fibre non naturali (nessuna naturale)."""
    tutte = NATURALI + NON_NAT
    parole = "|".join(tutte)
    coppie = re.findall(rf"(\d{{1,3}})\s*%\s*(?:di\s+)?({parole})", desc, re.I) + \
             [(p, n) for n, p in re.findall(rf"({parole})\s*(\d{{1,3}})\s*%", desc, re.I)]
    nominate = {w.lower() for w in re.findall(rf"\b({parole})\b", desc, re.I)}
    nat = nominate & set(NATURALI)
    non = nominate & set(NON_NAT)
    if coppie:
        tot_non = sum(int(p) for p, n in coppie if n.lower() in NON_NAT)
        comp = ", ".join(sorted({f"{p}% {n.lower()}" for p, n in coppie}))[:80]
        return tot_non, comp, False
    if non and not nat:
        return None, "solo " + ", ".join(sorted(non)), True
    if nominate:
        extra = " (fibre non naturali: " + ", ".join(sorted(non)) + ")" if non else ""
        return None, ", ".join(sorted(nominate)) + ", percentuali non indicate" + extra, False
    return None, None, False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tipo", required=True, help="regex su titolo e tipo (es. 'maglia|maglione|pullover')")
    ap.add_argument("--colori", required=True, help="nomi colore separati da virgola (tag Colore_<NOME>)")
    ap.add_argument("--taglia", default="")
    ap.add_argument("--budget", type=float, default=1e9)
    ap.add_argument("--escludi", default="", help="regex extra su titolo e descrizione")
    ap.add_argument("--fibre", type=int, default=20, help="massimo %% di fibre non naturali")
    ap.add_argument("--limite", type=int, default=10, help="massimo candidati stampati (K)")
    a = ap.parse_args()
    try:
        prodotti, chiamate, cache = catalogo()
    except Exception as e:
        print(f"ERRORE: catalogo non letto ({e})")
        sys.exit(2)

    tipo = re.compile(a.tipo, re.I)
    escl = re.compile(a.escludi, re.I) if a.escludi else None
    colori = [c.strip().upper() for c in a.colori.split(",") if c.strip()]
    sc = dict(slim=0, fibre=0, polo=0, taglia=0, budget=0, colore=0, altro=0)
    letti, ok = 0, []
    for p in prodotti:
        titolo, ptype, tags = p.get("title", ""), p.get("product_type", ""), p.get("tags", [])
        if isinstance(tags, str):
            tags = [t.strip() for t in tags.split(",")]
        if not tipo.search(titolo + " " + ptype):
            continue
        letti += 1
        desc = testo(p.get("body_html"))
        if re.search(r"\bpolo\b", titolo, re.I) and re.search(r"maglia|lana|cashmere|cotone", titolo + " " + desc, re.I):
            sc["polo"] += 1; continue
        cols = [t[7:] for t in tags if t.upper().startswith("COLORE_")]
        match = [c for c in cols if any(c.upper().startswith(x) for x in colori)]
        if not match:
            sc["colore"] += 1; continue
        if re.search(r"\bslim\b", titolo + " " + desc + " " + " ".join(tags), re.I):
            sc["slim"] += 1; continue
        if escl and escl.search(titolo + " " + desc):
            sc["altro"] += 1; continue
        var = p.get("variants", [])
        prezzo = min((float(v["price"]) for v in var), default=None)
        if prezzo is None or prezzo > a.budget:
            sc["budget"] += 1; continue
        nn, comp, certo = fibre(desc)
        if certo or (nn is not None and nn > a.fibre):
            sc["fibre"] += 1; continue
        if a.taglia:
            v = [x for x in var if str(x.get("option1")).upper() == a.taglia.upper()]
            con_taglie = any(str(x.get("option1")).upper() not in ("", "DEFAULT TITLE", "NONE") for x in var)
            if (v and not any(x.get("available") for x in v)) or (not v and con_taglie and len(var) > 1):
                sc["taglia"] += 1; continue
            tg = f"{a.taglia} disponibile" if v else f"{a.taglia} non verificata"
        else:
            tg = "-"
        pieno = max((float(v["compare_at_price"]) for v in var if v.get("compare_at_price")), default=None)
        vest = "regular fit" if re.search(r"regular", desc, re.I) else ("comfort" if re.search(r"comfort", desc, re.I) else "-")
        img = (p.get("images") or [{}])[0].get("src", "-").split("?")[0]
        ok.append((prezzo, f"{titolo} | {prezzo:.2f}" + (f" (pieno {pieno:.2f})" if pieno and pieno > prezzo else "")
                   + f" | {match[0].lower()} | {comp or 'da verificare'} | {tg} | {vest} | "
                   f"https://spadaroma.com/products/{p['handle']} | {img}"))
    ok.sort(key=lambda x: x[0])
    for _, riga in ok[:a.limite]:
        print(riga)
    print(f"ESITO: ok, {min(len(ok), a.limite)} risultati, via products.json, {chiamate} chiamate"
          f"{' (cache)' if cache else ''}, 0 crediti | contatori: letti {letti}, idonei {len(ok)}, "
          f"scarti slim {sc['slim']} fibre {sc['fibre']} polo {sc['polo']} taglia {sc['taglia']} "
          f"budget {sc['budget']} colore {sc['colore']} altro {sc['altro']}, pagine {chiamate}, "
          f"stop {'K' if len(ok) >= a.limite else 'finiti'}")


if __name__ == "__main__":
    main()
