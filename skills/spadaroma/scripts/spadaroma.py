#!/usr/bin/env python3
"""Spada Roma: legge l'intero catalogo pubblico (Shopify products.json, ~3 chiamate),
filtra in codice e stampa solo i candidati. Sola lettura, solo libreria standard.
Uso: spadaroma.py --tipo "maglia|maglione|pullover" --colori marrone,cammello \
        --taglia L --budget 100 [--escludi REGEX] [--limite 20] [--fibre 20] [--contatori CARTELLA]
--contatori: scrive CARTELLA/spadaroma.txt nel formato fisso di cerca-abbigliamento/scripts/contatori.py,
cosi' il principale puo' lanciare lo script senza sub-agente e sommare i contatori con lo stesso script.
Exit 2 = errore (rete, regex non valida, filtro troppo lento): usare la catena di lettura della skill.
Regole: taglia assente su un prodotto che ha altre taglie = non disponibile; senza --taglia si tengono
solo i prodotti con almeno una variante disponibile; composizione senza percentuali = tenuta, da verificare."""
import argparse, json, os, re, shutil, signal, subprocess, sys, tempfile, time, urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "doppelganger", "scripts"))
from doppelganger import con_categoria, tipo_ok

BASE = "https://spadaroma.com/products.json?limit=250&page="
UA = "skill-cerca-abbigliamento (lettura catalogo pubblico)"
NATURALI = ("cotone", "lino", "canapa", "lana", "merino", "cashmere", "caschmere", "seta", "alpaca", "mohair", "cammello")
NON_NAT = ("poliestere", "polyester", "acrilico", "acrylic", "poliammide", "poliamide", "nylon", "elastan",
           "elastane", "lycra", "viscosa", "viscose", "modal", "modale", "lyocell", "tencel", "acetato", "poliuretano")
FIBRE = "|".join(NATURALI + NON_NAT)
CACHE = os.path.join(tempfile.gettempdir(), f"spadaroma_catalogo_{os.getuid()}.json")
TTL = 3600
MAX_PAGINE = 8
MAX_SCHEDE = 60  # pagine prodotto lette al massimo per ricerca, solo per i capi senza composizione nel catalogo
CACHE_SCHEDE = os.path.join(tempfile.gettempdir(), f"spadaroma_composizioni_{os.getuid()}.json")

T0 = time.time()


def errore(msg):
    print(f"ERRORE: {msg}")
    sys.exit(2)


def get(url):
    """curl (se c'e') con agente dichiarato; altrimenti urllib. Su errore/429: una pausa e un solo nuovo tentativo."""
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


def cache_valida():
    try:
        st = os.stat(CACHE)
        if st.st_uid != os.getuid() or time.time() - st.st_mtime >= TTL:
            return None
        with open(CACHE, encoding="utf-8") as f:
            dati = json.load(f)
        return dati if isinstance(dati, list) and dati else None
    except Exception:
        return None


def catalogo():
    """Ritorna (prodotti, chiamate, da_cache)."""
    dati = cache_valida()
    if dati:
        return dati, 0, True
    prodotti, chiamate = [], 0
    for page in range(1, MAX_PAGINE + 1):
        if page > 1:
            time.sleep(1)
        chiamate += 1
        batch = get(BASE + str(page)).get("products", [])
        prodotti += batch
        if len(batch) < 250:
            break
    tmp = f"{CACHE}.{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(prodotti, f)
    os.replace(tmp, CACHE)
    return prodotti, chiamate, False


def get_html(url):
    """Pagina prodotto (HTML) con curl, agente dichiarato. Solleva su HTTP diverso da 200 (429 compreso): niente nuovi tentativi."""
    if not shutil.which("curl"):
        raise RuntimeError("curl assente")
    r = subprocess.run(["curl", "-s", "-m", "30", "-A", UA, "-w", "\n%{http_code}", url], capture_output=True, text=True, timeout=40)
    corpo, _, code = r.stdout.rpartition("\n")
    if code != "200":
        raise RuntimeError(f"HTTP {code}")
    return corpo


def composizione_pagina(html):
    """Testo della sezione COMPOSIZIONE della pagina prodotto ("Tessuto: Lana 100%"), o None. Il catalogo JSON non la contiene
    quando la descrizione e' vuota."""
    m = re.search(r"COMPOSIZIONE\s*</p>(.*?)SPEDIZIONI\s+E\s+RESI", html or "", re.S)
    t = re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", m.group(1))).strip() if m else ""
    return t[:300] or None


def carica_cache_schede():
    try:
        with open(CACHE_SCHEDE, encoding="utf-8") as f:
            d = json.load(f)
        st = os.stat(CACHE_SCHEDE)
        return d if isinstance(d, dict) and st.st_uid == os.getuid() and time.time() - st.st_mtime < 24 * TTL else {}
    except Exception:
        return {}


def salva_cache_schede(d):
    tmp = f"{CACHE_SCHEDE}.{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f)
    os.replace(tmp, CACHE_SCHEDE)


def testo(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", html or "")).strip()


def fibre(desc):
    """Ritorna (percentuale non naturale o None, composizione breve o None, scarto_certo).
    La fodera e l'imbottitura non contano. scarto_certo = nominate solo fibre non naturali."""
    desc = re.sub(rf"\b(fodera|foderato|imbottitura|imbottito)\b[^.;,]*(?:,\s*(?:\d{{1,3}}\s*%|(?:{FIBRE})\b)[^.;,]*)*", " ", desc, flags=re.I)
    dopo = re.findall(rf"\b({FIBRE})\b\s*(\d{{1,3}})\s*%", desc, re.I)          # "Cotone 98% Elastan 2%"
    prima = re.findall(rf"(\d{{1,3}})\s*%\s*(?:di\s+)?\b({FIBRE})\b", desc, re.I)  # "100% lana"
    coppie = [(p, n) for n, p in dopo] if len(dopo) > len(prima) else prima
    nominate = {w.lower() for w in re.findall(rf"\b({FIBRE})\b", desc, re.I)}
    nat, non = nominate & set(NATURALI), nominate & set(NON_NAT)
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


def scrivi_contatori(cartella, coppie):
    """Formato fisso chiave=valore, uno per riga (vedi cerca-abbigliamento/scripts/contatori.py)."""
    if os.path.isfile(cartella):  # idempotente: mai Errno 17 se la cartella e' un file esistente
        cartella = os.path.join(os.path.dirname(cartella), "contatori")
    os.makedirs(cartella, exist_ok=True)
    tmp = os.path.join(cartella, f".spadaroma.{os.getpid()}")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("\n".join(f"{k}={v}" for k, v in coppie) + "\n")
    os.replace(tmp, os.path.join(cartella, "spadaroma.txt"))


def pulito(s, n=120):
    return re.sub(r"[|\r\n\t]+", " ", s or "").strip()[:n]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tipo", required=True, help="regex su titolo e tipo (es. 'maglia|maglione|pullover')")
    ap.add_argument("--colori", required=True, help="nomi colore separati da virgola (tag Colore_<NOME>)")
    ap.add_argument("--taglia", default="")
    ap.add_argument("--budget", type=float, default=1e9)
    ap.add_argument("--escludi", default="", help="regex extra su titolo, tipo, tag e descrizione")
    ap.add_argument("--fibre", type=int, default=20, help="massimo %% di fibre non naturali")
    ap.add_argument("--limite", type=int, default=20, help="massimo candidati stampati (K)")
    ap.add_argument("--contatori", default="", help="cartella dove scrivere spadaroma.txt (contatori in formato fisso)")
    a = ap.parse_args()
    try:
        tipo = re.compile(a.tipo, re.I)
        escl = re.compile(a.escludi, re.I) if a.escludi else None
    except re.error as e:
        errore(f"regex non valida ({e})")
    try:
        prodotti, chiamate, cache = catalogo()
    except Exception as e:
        errore(f"catalogo non letto ({e})")

    signal.signal(signal.SIGALRM, lambda *_: errore("filtro troppo lento (regex?)"))
    signal.alarm(20 + 2 * MAX_SCHEDE + 30)  # filtro + al piu' MAX_SCHEDE pagine con pausa
    colori = [c.strip().upper() for c in a.colori.split(",") if c.strip()]
    sc = dict(slim=0, fibre=0, polo=0, taglia=0, budget=0, colore=0, altro=0)
    letti, ok = 0, []
    schede, da_scaricare, schede_ferme = carica_cache_schede(), [], False
    for p in prodotti:
        titolo, ptype, tags = p.get("title", ""), p.get("product_type", ""), p.get("tags", [])
        if isinstance(tags, str):
            tags = [t.strip() for t in tags.split(",")]
        if not tipo_ok(a.tipo, titolo + " " + ptype, p.get("handle", "")):
            continue
        letti += 1
        desc = testo(p.get("body_html"))
        maglia = re.search(r"maglia|maglieria|lana|cashmere|merino|knit", titolo + " " + ptype + " " + " ".join(tags), re.I)
        if re.search(r"\bpolo\b", titolo, re.I) and maglia and not re.search(r"piqu[eé]|jersey", titolo + " " + desc, re.I):
            sc["polo"] += 1; continue
        cols = [t[7:] for t in tags if t.upper().startswith("COLORE_")]
        match = [c for c in cols if any(c.upper() == x or c.upper().startswith(x + " ") for x in colori)]
        if not match:
            sc["colore"] += 1; continue
        if re.search(r"\bslim\b", titolo + " " + " ".join(tags), re.I) or re.search(r"(?<!non )(?<!not )\bslim fit\b", desc, re.I):
            sc["slim"] += 1; continue
        if escl and escl.search(" ".join([titolo, ptype, " ".join(tags), desc])):
            sc["altro"] += 1; continue
        var = p.get("variants", [])
        taglie = [x for x in var if str(x.get("option1")).strip().upper() not in ("", "DEFAULT TITLE", "NONE")]
        if a.taglia:
            T = list(dict.fromkeys(x.strip().upper() for x in re.split(r"[,;]", a.taglia) if x.strip()))
            v = [x for x in var if str(x.get("option1")).strip().upper() in T]
            if (v and not any(x.get("available") for x in v)) or (not v and taglie):
                sc["taglia"] += 1; continue
            tg = ", ".join(f"{t} " + ("disponibile" if any(x.get("available") for x in v if str(x.get("option1")).strip().upper() == t)
                                      else "non disponibile") for t in T) if v else ", ".join(f"{t} non verificata" for t in T)
            usate = v or var
        else:
            if var and not any(x.get("available") for x in var):
                sc["taglia"] += 1; continue
            tg, usate = "-", [x for x in var if x.get("available")] or var
        prezzi = [float(x["price"]) for x in usate if x.get("price")]
        prezzo = min(prezzi) if prezzi else None
        if prezzo is None or prezzo > a.budget:
            sc["budget"] += 1; continue
        nn, comp, certo = fibre(desc)
        if nn is None and not certo and not schede_ferme:  # composizione senza percentuali: si legge la pagina prodotto
            handle = p.get("handle", "")
            if handle not in schede:
                if len(da_scaricare) >= MAX_SCHEDE:
                    schede_ferme = True
                else:
                    try:
                        if da_scaricare:
                            time.sleep(1)
                        da_scaricare.append(handle)
                        chiamate += 1
                        schede[handle] = composizione_pagina(get_html(f"https://spadaroma.com/products/{handle}")) or ""
                    except Exception:
                        schede_ferme = True  # 429 o rete: si smette, i capi restano "da verificare"
            if schede.get(handle):
                nn, comp, certo = fibre(schede[handle])
        if certo or (nn is not None and nn > a.fibre):
            sc["fibre"] += 1; continue
        pieno = max((float(x["compare_at_price"]) for x in usate if x.get("compare_at_price")), default=None)
        vest = "regular fit" if re.search(r"regular", desc, re.I) else ("comfort" if re.search(r"comfort", desc, re.I) else "-")
        img = ((p.get("images") or [{}])[0].get("src") or "-").split("?")[0]
        ok.append((prezzo, f"{con_categoria(pulito(titolo), pulito(ptype, 40))} | {prezzo:.2f}" + (f" (pieno {pieno:.2f})" if pieno and pieno > prezzo else "")
                   + f" | {pulito(match[0], 30).lower()} | {pulito(comp, 80) if comp else 'da verificare'} | {tg} | {vest} | "
                   f"https://spadaroma.com/products/{p['handle']} | {img}"))
    signal.alarm(0)
    if da_scaricare:
        try:
            salva_cache_schede(schede)
        except OSError:
            pass
    ok.sort(key=lambda x: x[0])
    for _, riga in ok[:a.limite]:
        print(riga)
    stato = "ok" if ok else "nessun risultato"
    if a.contatori:
        scrivi_contatori(a.contatori, [("esito", stato), ("risultati", min(len(ok), a.limite)), ("via", "products.json"),
                         ("chiamate", chiamate), ("crediti", 0), ("letti", letti), ("idonei", len(ok))]
                         + [(k, v) for k, v in sc.items()]
                         + [("pagine", chiamate), ("stop", "K" if len(ok) >= a.limite else "finiti"),
                            ("errore", "-"), ("ripieghi", "-"), ("letto", 0), ("durata", int(time.time() - T0))])
    print(f"ESITO: {stato}, {min(len(ok), a.limite)} risultati, via products.json, {chiamate} chiamate"
          f"{' (cache)' if cache else ''}, 0 crediti | contatori: letti {letti}, idonei {len(ok)}, "
          f"scarti slim {sc['slim']} fibre {sc['fibre']} polo {sc['polo']} taglia {sc['taglia']} "
          f"budget {sc['budget']} colore {sc['colore']} altro {sc['altro']}, pagine {chiamate}, "
          f"stop {'K' if len(ok) >= a.limite else 'finiti'}")


def autotest():
    html = '<div class="x">COMPOSIZIONE </p></div><div><p>Tessuto: Nylon 40%; Acrilico 30%; Poliestere 24%; Lana merino 6%</p></div> SPEDIZIONI E RESI Spedizione'
    c = composizione_pagina(html)
    assert c == "Tessuto: Nylon 40%; Acrilico 30%; Poliestere 24%; Lana merino 6%", c
    nn, comp, certo = fibre(c)
    assert nn == 94 and not certo, (nn, comp)
    assert composizione_pagina("<p>niente</p>") is None
    assert fibre("Tessuto: Lana 100%")[0] == 0
    print("autotest ok")


if __name__ == "__main__":
    if sys.argv[1:] == ["autotest"]:
        autotest()
    else:
        main()
