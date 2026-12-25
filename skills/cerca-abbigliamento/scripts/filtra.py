#!/usr/bin/env python3
"""Filtro unico, uguale per tutti i negozi, applicato a ogni candidato DOPO la lettura.
Il sub-agente o lo script del negozio legge i dati e basta; gli scarti li decide solo questo script.
Solo libreria standard, nessuna rete.

Uso:
  filtra.py <cartella> --budget 100 --taglia L --taglia XL [--tipo REGEX] [--escludi REGEX] [--colori 'beige,tortora,...']
        [--fibre 20] [--negozi 'Zara,Spada Roma,Dan John,Jack & Jones'] [--profilo maglione] [--sintetico-ignoto tieni|scarta]
        [--out candidati.json] [--contatori CARTELLA] [--tutti] [--per-colore K]
  filtra.py verifica <cartella> [--voti voti.jsonl]
  filtra.py prossime <cartella> --negozio zalando [--colori 'beige,tortora,...'] [--quanti 10] [--target 20]
  filtra.py autotest

Input: <cartella>/<negozio>.jsonl (una riga JSON per candidato: negozio, titolo, prezzo, colore, composizione, taglia,
vestibilita, link, stato, immagine, misure, categoria) e, se presenti, <cartella>/<negozio>.txt (contatori di contatori.py).
Un negozio che ha girato ma non ha candidati scrive comunque un .jsonl vuoto (o i contatori): file assente = FALLITO.

Controlli, in questo ordine (il primo che scatta e' il motivo dello scarto):
  tipo (regex sul titolo, sulle parole del link o sulla categoria del negozio), esclusioni fisse del profilo (solo titolo) + --escludi (su titolo, vestibilita, misure, ultima voce della categoria), budget, slim,
  polo in maglia, fibre non naturali oltre la soglia (acrilico/acrilica compresi), palette dei colori,
  taglia (scarto solo se TUTTE le taglie richieste sono verificate non disponibili; se l'annuncio dichiara la taglia
  italiana e si cercano taglie numeriche, decide quella e non il numero W), stato Vinted.
Composizione: `verificata` (percentuali che sommano 95-105), `nominale` (solo nomi di fibre, niente percentuali),
`non_verificata` (assente, "da verificare", illeggibile). Solo `verificata` con 0% puo' risultare "senza fibre
sintetiche"; negli altri casi il capo resta e va riletto se arriva tra i finalisti (campo `rileggere`).
Fibre non naturali nominate senza percentuali (es. "Lana, Acrilico"): `sintetico: presente, quota ignota`, mai "no".
--contatori: copia candidati.json anche nella cartella dei contatori, dove lo cerca il log (di solito e' la stessa cartella).
`verifica`: calcola i voti e li riscrive in voti.jsonl (base = qualita + abb + comp + dop; totale = base + bonus, senza tetto; comp e dop
vengono da simile_a e presente), poi elenca gli idonei di candidati.json senza una riga in voti.jsonl (ogni idoneo deve finire con un
voto o con uno scarto motivato): uscita 1 se ce n'e' qualcuno, cosi' nessun idoneo sparisce. Segnala anche (GUARDAROBA, uscita 1)
righe senza qualita, abbina_a senza abb e viceversa, doppioni esclusi come tali o con base almeno 7 (un doppione sotto soglia si
esclude), esclusi "sotto soglia" con voto base da 7 in su.
Uscita: 0 ok. Stampa i sopravvissuti, gli scarti per negozio (stesse chiavi di contatori.py) e una riga ESITO per negozio:
ok | nessun risultato | PARZIALE | FALLITO | SALTATO."""
import argparse, glob, json, os, re, sys, unicodedata

QUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, QUI)
sys.path.insert(1, os.path.join(QUI, "..", "..", "doppelganger", "scripts"))
import contatori
from doppelganger import decide_it, equivalenti_it_w, senza_marca_polo, senza_w, stoffa_esterna, tipo_ok

NON_NAT = re.compile(r"poliest|polyest|acril|acryl|poliammid|poliamid|polyamid|nylon|nailon|elast|spandex|lycra|viscos|"
                     r"rayon|modal|lyocell|tencel|acetat|poliuretan|polyuret|polipropilen|polyprop|pvc|similpelle|ecopelle", re.I)
SCARTI = ("slim", "fibre", "polo", "taglia", "budget", "colore", "altro")
CAT = re.compile(r"\s*\[cat: ([^\]]*)\]")  # categoria messa dagli script in coda al titolo
PREFIX = {"doppelganger": "DP", "spadaroma": "SP", "ovs": "OV", "zara": "ZA", "zalando": "ZL", "vinted": "VI",
          "decathlon": "DE", "amazon": "AM", "danjohn": "DJ", "jackjones": "JJ"}
VINTED_OK = ("nuovo con cartellino", "nuovo senza cartellino", "ottimo", "ottime")

# Profilo maglione: tipo giusto e capi che non lo sono (la lingua e' quella dei titoli dei negozi).
TIPO_MAGLIONE = r"maglion|pullover|\bmaglia\b|cardigan|sweater|knit|\bpull\b|serafino|henley|jumper|dolcevita|lupetto|girocollo"
FISSE_MAGLIONE = (r"gilet|smanicat|sleeveless|guanti|guanto|felpa|felpe|hoodie|sweatshirt|cappuccio|giacca|giubbott|jacket|blazer|"
                  r"camicia|imbottit|trapunt|padded|scamosciat|sciarpa|cappello|berretto|pantalon|calze\b|calzin|calzett")

# Maglione con colletto (polo, camicia): scartato dal titolo, senza conferma (decisione 23 dic)
COLLETTO_MAGLIONE = r"\bcollar(ed)?\b|\bcolletto\b"

KNIT = r"maglia|maglieria|lana|cashmere|merino|knit|pullover|maglion|sweater|cardigan"


def norm(t):
    t = unicodedata.normalize("NFD", str(t or "").lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def slug(t):
    return re.sub(r"[^a-z0-9]", "", norm(t))


def num(x):
    """Primo numero del testo: "129.99 (listino 199 €)" -> 129.99, "1.299,00" -> 1299.0."""
    m = re.search(r"\d+(?:[.,]\d+)*", str(x))
    if not m:
        return None
    n = m.group(0)
    try:
        return float(n.replace(".", "").replace(",", ".") if "," in n else n)
    except ValueError:
        return None


def lista_taglie(t):
    out = []
    for x in re.split(r"[,;]", ",".join(t) if isinstance(t, (list, tuple)) else str(t or "")):
        x = x.strip().upper()
        if x and x not in out:
            out.append(x)
    return out


# ---------------------------------------------------------------- composizione
def composizione(testo):
    """(stato, nn, sintetico) della stoffa esterna (fodera e imbottitura non contano); con piu' parti esterne vale la peggiore.
    stato: verificata | nominale | non_verificata. nn: % non naturali o None. sintetico: no | si | presente, quota ignota | non noto."""
    t = str(testo or "").strip()
    parti = stoffa_esterna(t)
    if not parti or t == "-" or re.search(r"da verificare|non leggibile", t, re.I) and not re.search(r"\d\s*%", t):
        return "non_verificata", None, "non noto"
    return max(map(_composizione, parti), key=lambda x: x[1] or 0)


def _composizione(t):
    t = re.sub(r"\([^)]*\)", " ", t)
    prima = [(float(p.replace(",", ".")), n.strip()) for p, n in
             re.findall(r"(\d{1,3}(?:[.,]\d+)?)\s*%\s*(?:di\s+)?([a-zà-ù][a-zà-ù \-]*?)(?=[,;/]|\d|$|\s+e\s|\s+\()", t, re.I)]
    dopo = [(float(p.replace(",", ".")), n.strip()) for n, p in
            re.findall(r"([a-zà-ù][a-zà-ù\-]*)\s+(\d{1,3}(?:[.,]\d+)?)\s*%", t, re.I)]
    valide = [c for c in (prima, dopo) if c and 95 <= sum(p for p, _ in c) <= 105]
    coppie = max(valide, key=len) if valide else (prima or dopo)
    tot = sum(p for p, _ in coppie)
    if coppie and 95 <= tot <= 105:
        nn = round(sum(p for p, n in coppie if NON_NAT.search(n)))
        return "verificata", nn, "si" if nn else "no"
    if NON_NAT.search(t):
        return "nominale" if not coppie else "non_verificata", None, "presente, quota ignota"
    if coppie or re.search(r"[a-zà-ù]{3,}", t, re.I):
        return ("nominale" if not coppie else "non_verificata"), None, "non noto"
    return "non_verificata", None, "non noto"


# ---------------------------------------------------------------- colori
COLORI_BASE = (r"ner[oaie]|black|noir|bianc\w+|white|blanc|grigi\w*|grey|gray|gris|blu|blue|bleu|navy|azzurr\w+|celeste|ross[oaie]|red|rouge|bordeaux|"
               r"borgogna|giall\w+|verd[ei]|green|vert|viola|rosa|arancion?[ei]?|marron\w*|brown")
MATERIALI = ("lino", "cuoio", "canapa", "seta", "corda")  # nomi di palette che in un titolo di solito indicano il tessuto


def colore_nel_titolo(titolo, palette):
    """Colore di palette scritto nel titolo, quando il campo del negozio e' generico o sbagliato ("Grigio" per "Grigio Tortora").
    None se manca o se il titolo nomina anche un altro colore (fantasie, piu' varianti): nel dubbio vale il campo."""
    t = norm(titolo)
    for c in sorted(palette, key=len, reverse=True):
        rx = rf"\b{re.escape(c)}\b"
        if c not in MATERIALI and re.search(rx, t):
            return None if re.search(rf"\b(?:{COLORI_BASE})\b", re.sub(rf"(?:\b(?:{COLORI_BASE})\s+)?{rx}", " ", t)) else c


def marrone_generico(col, palette):
    """I negozi scrivono "marrone"/"brown" anche per tabacco e cuoio: con questi in palette il capo resta, da verificare. Gli scuri no."""
    return bool(re.search(r"marron|brown", col) and not re.search(r"scur|dark|moro|chocol|cioccol|espresso|ebano", col)
                and any(re.search(r"tabacco|cuoio", c) for c in palette))


# ---------------------------------------------------------------- taglie
def stato_taglie(campo, T):
    """{taglia richiesta: disponibile | non disponibile | non verificata}."""
    c = norm(senza_w(str(campo or ""), T))
    out = {t: "non verificata" for t in T}
    if not c.strip() or c.strip() == "-":
        return out
    token = {x.upper() for x in re.findall(r"[a-z0-9]+", c)}
    token |= equivalenti_it_w(token, c)  # 32W / 32L vale per chi cerca 46 (e viceversa)
    if decide_it(c, T) and not token & set(T):  # annuncio in un'altra taglia italiana
        return {t: "non disponibile" for t in T}
    if "stock per taglia non verificato" in c:  # Apify Amazon: taglie solo elencate
        return out
    stock = re.search(r"in stock:?\s*([^)]*)", c)
    insto = {x.strip().upper() for x in re.split(r"[,;/ ]+", stock.group(1)) if x.strip()} if stock else None
    esplicite = {m.group(1).upper(): m.group(2) for m in
                 re.finditer(r"\b(xxs|xs|s|m|l|xl|xxl|3xl|4xl|\d{2,3})\s+(non disponibile|non verificata|disponibile|esaurit[ao])", c)}
    for t in T:
        if t in esplicite:
            e = esplicite[t]
            out[t] = "non disponibile" if e.startswith(("non disp", "esaur")) else ("non verificata" if e.startswith("non verif") else "disponibile")
        elif insto is not None:
            out[t] = "disponibile" if t in insto else "non disponibile"
        elif not esplicite and t in token and not re.search(r"non disponibile|esaurit", c):
            out[t] = "disponibile"  # es. Vinted: l'annuncio e' gia' nella taglia
    return out


# ---------------------------------------------------------------- un candidato
def valuta(r, o):
    """Applica i controlli a una riga. Ritorna dict con scarti (motivo di contatore, testo), da_verificare, ecc."""
    titolo, vest = str(r.get("titolo", "")), str(r.get("vestibilita", ""))
    extra = " ".join(str(r.get(k, "")) for k in ("misure", "note", "descrizione"))
    testo = " ".join([titolo, vest, extra])
    foglia = str(r.get("categoria", "")).split(">")[-1]  # solo l'ultima voce: "Maglieria e felpe" non e' una felpa
    scarti, dv = [], []

    def scarta(chiave, testo_):
        scarti.append((chiave, testo_))

    if o.tipo and not tipo_ok(o.tipo, titolo, r.get("link", ""), r.get("categoria", "")):
        scarta("altro", "tipo di capo diverso")
    elif o.fisse and re.search(o.fisse, norm(titolo), re.I):  # solo titolo: "calzata", "sopra la camicia" non sono il capo
        m = re.search(o.fisse, norm(titolo), re.I)
        scarta("altro", f"esclusione fissa ({m.group(0)})")
    elif o.fisse and re.search(COLLETTO_MAGLIONE, norm(titolo), re.I):
        scarta("altro", "colletto nel titolo (collar/colletto)")
    elif o.escludi and re.search(o.escludi, norm(testo + " " + foglia), re.I):
        m = re.search(o.escludi, norm(testo + " " + foglia), re.I)
        scarta("altro", f"esclusione ({m.group(0)})")
    p = num(r.get("prezzo"))
    if p is None:
        dv.append("prezzo")
    elif p > o.budget and not scarti:
        scarta("budget", "oltre il budget")
    if not scarti and re.search(r"\bslim\b", norm(titolo + " " + vest + " " + foglia)):
        scarta("slim", "slim fit")
    if not scarti and re.search(r"\bpolo\b", norm(senza_marca_polo(titolo))) and re.search(KNIT, norm(testo + " " + str(r.get("composizione", ""))), re.I) \
            and not re.search(r"pique", norm(testo)):
        scarta("polo", "polo in maglia")
    stato_c, nn, sint = composizione(r.get("composizione"))
    if not scarti and nn is not None and nn > o.fibre:
        scarta("fibre", f"fibre non naturali {nn}%")
    if not scarti and sint == "presente, quota ignota" and o.sintetico_ignoto == "scarta":
        scarta("fibre", "fibre sintetiche presenti, quota ignota")
    if stato_c == "non_verificata":
        dv.append("composizione non verificata")
    elif stato_c == "nominale":
        dv.append("composizione senza percentuali")
    if sint == "presente, quota ignota":
        dv.append("fibre sintetiche presenti, quota ignota")
    col = norm(r.get("colore", ""))
    fuori = False
    if o.colori:
        if not col.strip() or col.strip() == "-":
            dv.append("colore")
        elif any(c in col for c in o.colori):
            pass
        elif colore_nel_titolo(titolo, o.colori):
            dv.append(f"colore (titolo: {colore_nel_titolo(titolo, o.colori)}, campo: {r.get('colore')})")
        elif marrone_generico(col, o.colori):
            dv.append("colore (marrone generico: tabacco o cuoio?)")
        else:
            fuori = True
            if not scarti:
                scarta("colore", f"colore fuori palette ({r.get('colore')})")
    T = o.taglie
    tg = stato_taglie(r.get("taglia", ""), T) if T else {}
    if T and not scarti and all(v == "non disponibile" for v in tg.values()):
        scarta("taglia", "taglia non disponibile")
    elif T and not any(v == "disponibile" for v in tg.values()):
        dv.append("taglia")
    if r.get("stato") is not None and slug(r.get("negozio")) == "vinted" and norm(r.get("stato")) not in VINTED_OK and not scarti:
        scarta("altro", "stato Vinted non ammesso")
    if not r.get("link"):
        dv.append("link")
    return dict(scarti=scarti, da_verificare=dv, composizione_stato=stato_c, nn=nn, sintetico=sint,
                senza_sintetiche=bool(stato_c == "verificata" and nn == 0), taglie=tg, prezzo_num=p, flag_colore=fuori,
                rileggere=bool(stato_c != "verificata" or (T and not any(v == "disponibile" for v in tg.values()))))


# ---------------------------------------------------------------- negozi: ok / nessun risultato / FALLITO
def esito_negozio(nome, righe, cont, scartati, idonei):
    """righe: None se il .jsonl manca. cont: dict dei contatori o None."""
    esito = (cont or {}).get("esito", "")
    err = (cont or {}).get("errore", "-")
    stop = (cont or {}).get("stop", "")
    ripr = " Riprovabile: pausa e un solo nuovo tentativo." if re.search(r"\b429\b", err or "") else ""
    n = len(righe or [])
    lette = re.findall(r"([\w ]+):ok", (cont or {}).get("ripieghi", "") or "")
    if n == 0 and lette and (esito == "errore" or num((cont or {}).get("idonei")) or num((cont or {}).get("risultati"))):
        return (f"FALLITO: {lette[-1].strip()} ha letto il negozio ma nel file non c'e' nessun prodotto. Riapri quella lettura e scrivi ogni prodotto "
                f"trovato, 'da verificare' dove la scheda non si e' aperta (errore dichiarato: {err}).")
    if esito == "saltato":
        return f"SALTATO: {err if err not in ('-', '') else 'motivo non indicato'}"
    if esito == "errore" or stop == "errore":
        if n:
            return f"PARZIALE: letti {n} candidati poi errore ({err}); i colori o le pagine successive non sono stati cercati.{ripr}"
        return f"FALLITO: {err if err not in ('-', '') else 'errore non specificato'}. Non e' 'nessun risultato': il negozio non ha risposto.{ripr}"
    if righe is None and cont is None:
        return "FALLITO: nessun file ricevuto (ne' righe ne' contatori). Non e' 'nessun risultato': un negozio che gira senza trovare nulla scrive comunque un file vuoto."
    if n == 0:
        dett = ""
        if cont:
            dett = f" (letti {cont.get('letti', '-')}, scarti " + " ".join(f"{k} {cont.get(k, '-')}" for k in SCARTI) + ")"
        return "nessun risultato" + (dett or " (file vuoto)")
    if idonei == 0:
        return f"nessun risultato dopo il filtro ({n} letti, tutti scartati)"
    return f"ok, {n} letti, {idonei} idonei dopo il filtro"


def esegui(o):
    # voti.jsonl (e la copia <log>_voti.jsonl) sta nella stessa cartella ma non e' un negozio
    files = sorted(f for f in glob.glob(os.path.join(o.cartella, "*.jsonl")) if not f.endswith("voti.jsonl"))
    cont, _ = contatori.leggi(o.cartella) if os.path.isdir(o.cartella) else ({}, [])
    negozi, cand, avvisi = {}, {}, []
    for f in files:
        sg = slug(os.path.basename(f)[:-6])
        righe = []
        for riga in open(f, encoding="utf-8"):
            riga = riga.strip()
            if not riga:
                continue
            try:
                righe.append(json.loads(riga))
            except ValueError:
                avvisi.append(f"{sg}: riga non JSON ignorata")
        negozi[sg] = {"righe": righe}
    for sg in cont:
        negozi.setdefault(sg, {"righe": None})
    attesi = [slug(x) for x in re.split(r"[,;]", o.negozi) if x.strip()]
    for sg in attesi:
        negozi.setdefault(sg, {"righe": None})
    tempi = [os.path.getmtime(f) for f in files]
    if tempi:
        for f in files:
            if max(tempi) - os.path.getmtime(f) > 7200:
                avvisi.append(f"{os.path.basename(f)}: file piu' vecchio di oltre 2 ore degli altri: possibile mescolanza con un'altra ricerca")
    riepilogo = {}
    for sg in sorted(negozi):
        righe = negozi[sg]["righe"]
        pre = PREFIX.get(sg, sg[:2].upper())
        sc = dict.fromkeys(SCARTI, 0)
        idonei = 0
        ids_ok = []
        for i, r in enumerate(righe or [], 1):
            r = {k: v for k, v in r.items() if v not in (None, "")}
            m = CAT.search(str(r.get("titolo", "")))
            if m:  # serve solo a --tipo: fuori dal titolo per gli altri controlli, il log e Notion
                r["titolo"] = CAT.sub("", str(r["titolo"]))
                r.setdefault("categoria", m.group(1))
            v = valuta(r, o)
            cid = f"{pre}{i:02d}"
            r.update(id=cid, scarti=[t for _, t in v["scarti"]], da_verificare=v["da_verificare"], flag_colore=v["flag_colore"],
                     prezzo_num=v["prezzo_num"], nn=v["nn"], composizione_stato=v["composizione_stato"], sintetico=v["sintetico"],
                     senza_sintetiche=v["senza_sintetiche"], taglie=v["taglie"], rileggere=v["rileggere"])
            cand[cid] = r
            if v["scarti"]:
                sc[v["scarti"][0][0]] += 1
            else:
                idonei += 1
                ids_ok.append(cid)
        oltre = tetto_per_colore(cand, ids_ok, o) if o.per_colore else 0
        idonei -= oltre
        sc["altro"] += oltre
        riepilogo[sg] = dict(display=((righe or [{}])[0].get("negozio") if righe else None) or sg, letti=len(righe or []), idonei=idonei,
                             scarti=sc, oltre_tetto=oltre, esito=esito_negozio(sg, righe, cont.get(sg), sc, idonei))
    meta = dict(budget=o.budget, soglia_fibre=o.fibre, taglie=o.taglie, palette=o.colori, profilo=o.profilo,
                negozi={sg: dict(display=x["display"], totale=x["letti"], scartati=x["letti"] - x["idonei"],
                                 motivi={k: v for k, v in x["scarti"].items() if v}, esito=x["esito"]) for sg, x in riepilogo.items()},
                avvisi=[f"{sg}: {x['esito']}" for sg, x in riepilogo.items() if x["esito"].startswith(("FALLITO", "PARZIALE", "SALTATO"))] + avvisi)
    out = o.out or os.path.join(o.cartella, "candidati.json")
    json.dump({"meta": meta, "candidati": cand}, open(out, "w", encoding="utf-8"), ensure_ascii=False)
    if o.contatori:
        os.makedirs(o.contatori, exist_ok=True)
        if os.path.abspath(os.path.dirname(out)) != os.path.abspath(o.contatori):
            json.dump({"meta": meta, "candidati": cand}, open(os.path.join(o.contatori, "candidati.json"), "w", encoding="utf-8"), ensure_ascii=False)
    return cand, riepilogo, out


def colore_gruppo(c, palette):
    """Colore di palette (il primo in ordine di palette) che compare nel campo colore o nel titolo; '(colore da verificare)' se nessuno."""
    col = norm(str(c.get("colore", "")) + " " + str(c.get("titolo", "")))
    return next((x for x in palette if x in col), "(colore da verificare)")


def tetto_per_colore(cand, ids_ok, o):
    """Tetto K per colore (menu "per negozio e per colore"): tra gli idonei di UN negozio tiene al massimo o.per_colore capi per colore di
    palette. Ordine di chi resta, deterministico e senza voto: meno fibre non naturali, taglia disponibile, prezzo piu' basso.
    Gli altri non sono scartati per difetto: restano idonei oltre il tetto, con motivo esplicito. Ritorna quanti ne ha messi oltre."""
    gruppi = {}
    for cid in ids_ok:
        gruppi.setdefault(colore_gruppo(cand[cid], o.colori), []).append(cid)
    oltre = 0
    for g, ids in gruppi.items():
        def chiave(cid):
            c = cand[cid]
            disp = any(v == "disponibile" for v in c["taglie"].values())
            return (c["nn"] if c.get("nn") is not None else 5, 0 if disp else 1,
                    c["prezzo_num"] if c.get("prezzo_num") is not None else 1e9, cid)
        for cid in sorted(ids, key=chiave)[o.per_colore:]:
            cand[cid]["scarti"] = [f"oltre il tetto di {o.per_colore} per colore ({g})"]
            cand[cid]["oltre_tetto"] = True
            oltre += 1
    return oltre


def stampa(cand, riepilogo, out, tutti):
    print("ID | titolo | colore | prezzo | composizione (stato) | sintetico | taglie | da verificare")
    for c in cand.values():
        if c["scarti"]:
            continue
        tg = ",".join(f"{k}:{v}" for k, v in c["taglie"].items()) or "-"
        print(f"{c['id']} | {str(c.get('titolo', ''))[:60]} | {c.get('colore', '-')} | {c.get('prezzo', '-')} | "
              f"{str(c.get('composizione', '-'))[:45]} ({c['composizione_stato']}) | {c['sintetico']} | {tg} | {', '.join(c['da_verificare']) or '-'}")
    if tutti:
        print("\nSCARTATI")
        for c in cand.values():
            if c["scarti"]:
                print(f"{c['id']} | {str(c.get('titolo', ''))[:60]} | {c.get('colore', '-')} | {', '.join(c['scarti'])}")
    print("\nRIEPILOGO")
    for sg, x in riepilogo.items():
        print(f"{x['display']}: {x['letti']} letti, {x['idonei']} idonei, scarti " + " ".join(f"{k} {v}" for k, v in x["scarti"].items())
              + (f" (di cui {x['oltre_tetto']} oltre il tetto per colore)" if x.get("oltre_tetto") else ""))
    print("\nESITO PER NEGOZIO")
    for sg, x in riepilogo.items():
        print(f"{x['display']}: {x['esito']}")
    print("scritto:", out)


def opzioni(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("cartella")
    ap.add_argument("--budget", type=float, default=1e9)
    ap.add_argument("--taglia", action="append", default=[])
    ap.add_argument("--tipo", default="")
    ap.add_argument("--escludi", default="")
    ap.add_argument("--colori", default="")
    ap.add_argument("--fibre", type=float, default=20)
    ap.add_argument("--negozi", default="")
    ap.add_argument("--profilo", default="", choices=("", "maglione"))
    ap.add_argument("--sintetico-ignoto", default="tieni", choices=("tieni", "scarta"))
    ap.add_argument("--out", default="")
    ap.add_argument("--contatori", default="")
    ap.add_argument("--tutti", action="store_true")
    ap.add_argument("--per-colore", type=int, default=0, help="tetto di idonei per negozio e per colore (menu quantita'); 0 = nessuno")
    o = ap.parse_args(argv)
    o.taglie = lista_taglie(o.taglia)
    o.colori = [norm(c).strip() for c in re.split(r"[,;]", o.colori) if c.strip()]
    o.fisse = ""
    if o.profilo == "maglione":
        o.tipo = o.tipo or TIPO_MAGLIONE
        o.fisse = FISSE_MAGLIONE
    o.escludi = norm(o.escludi)
    return o


def verifica(argv):
    """Idonei senza esito: ogni idoneo deve avere una riga in voti.jsonl (voto o scarto con motivo)."""
    ap = argparse.ArgumentParser(prog="filtra.py verifica")
    ap.add_argument("cartella")
    ap.add_argument("--voti", default="")
    o = ap.parse_args(argv)
    try:
        cand = json.load(open(os.path.join(o.cartella, "candidati.json"), encoding="utf-8"))["candidati"]
    except (OSError, ValueError, KeyError):
        print("ERRORE: candidati.json assente o non valido: lancia prima filtra.py")
        return 2
    voti = set()
    righe, testo = [], []
    percorso = o.voti or os.path.join(o.cartella, "voti.jsonl")
    try:
        for riga in open(percorso, encoding="utf-8"):
            try:
                r = json.loads(riga)
                voti.add(r.get("id"))
                calcola_voto(r)
                righe.append(r)
                riga = json.dumps(r, ensure_ascii=False) + "\n"
            except (ValueError, AttributeError):
                pass  # riga illeggibile: resta com'e'
            testo.append(riga)
        with open(percorso + ".tmp", "w", encoding="utf-8") as f:
            f.writelines(testo)
        os.replace(percorso + ".tmp", percorso)
    except OSError:
        pass
    idonei = [c for c in cand.values() if not c["scarti"]]
    senza = [c for c in idonei if c["id"] not in voti]
    per = {}
    for c in idonei:
        d = per.setdefault(c.get("negozio", "-"), [0, 0])
        d[0] += 1
        d[1] += c["id"] in voti
    for n, (tot, ok) in sorted(per.items()):
        print(f"{n}: {tot} idonei, {ok} con esito")
    for c in senza:
        print(f"SENZA ESITO: {c['id']} | {str(c.get('titolo', ''))[:60]}")
    print("OK: ogni idoneo ha un esito" if not senza else f"MANCANO {len(senza)} esiti: scrivi voto o scarto motivato in voti.jsonl")
    inc = incoerenze_guardaroba(righe)
    for i in inc:
        print(f"GUARDAROBA: {i}")
    if inc:
        print(f"CORREGGI {len(inc)} righe di voti.jsonl (regole in references/guardaroba.md)")
    nl = non_lette(righe)
    for r in nl:
        print(f"NON LETTA: {r.get('id')} | {str(r.get('titolo', ''))[:60]}")
    if nl:
        print(f"LEGGI {len(nl)} schede (Firecrawl, circa 1 credito l'una) e rivota, oppure scrivi esito \"non_valutato\" senza voto: un capo non letto non si scarta con un voto che sembra un giudizio")
    print_ordine(righe, cand)
    for r in righe:
        if r.get("opportunita"):
            print(f"OPPORTUNITA': {r.get('id')} | {str(r.get('titolo', ''))[:60]} | base {r['base']:g} | manca: {', '.join(r['dati_mancanti'])}")
    return 1 if senza or inc or nl else 0


def prossime(argv):
    """Schede da aprire per un negozio che mostra solo l'elenco (Zalando): tra gli idonei del filtro (tipo, esclusioni, budget,
    colore gia' applicati) quelli con la scheda ancora da leggere, nell'ordine colore piu' in alto in --colori, poi prezzo piu'
    basso. Si ferma quando il negozio ha --target idonei con composizione verificata. I restanti sono `non aperti`."""
    ap = argparse.ArgumentParser(prog="filtra.py prossime")
    ap.add_argument("cartella")
    ap.add_argument("--negozio", required=True)
    ap.add_argument("--colori", default="")
    ap.add_argument("--quanti", type=int, default=10)
    ap.add_argument("--target", type=int, default=20)
    o = ap.parse_args(argv)
    try:
        cand = json.load(open(os.path.join(o.cartella, "candidati.json"), encoding="utf-8"))["candidati"]
    except (OSError, ValueError, KeyError):
        print("ERRORE: candidati.json assente o non valido: lancia prima filtra.py")
        return 2
    pal = [norm(c).strip() for c in re.split(r"[,;]", o.colori) if c.strip()]
    sg = slug(o.negozio)
    idonei = [c for c in cand.values() if not c["scarti"] and slug(c.get("negozio")) == sg]
    lette = [c for c in idonei if c["composizione_stato"] == "verificata"]
    da_aprire = [c for c in idonei if c["composizione_stato"] != "verificata"]

    def chiave(c):
        col = norm(c.get("colore", "") + " " + str(c.get("titolo", "")))
        rango = next((i for i, x in enumerate(pal) if x in col), len(pal))
        return (rango, c.get("prezzo_num") if c.get("prezzo_num") is not None else 1e9)
    da_aprire.sort(key=chiave)
    print(f"{o.negozio}: {len(idonei)} idonei, {len(lette)} con scheda letta (composizione verificata), {len(da_aprire)} da aprire")
    if len(lette) >= o.target:
        print(f"STOP: {len(lette)} idonei con scheda letta (target {o.target}). NON APERTI: {len(da_aprire)}: scrivi esito non_valutato, motivo \"non aperto: oltre i {len(lette)} migliori per colore e prezzo\"")
        return 0
    if not da_aprire:
        print("STOP: nessuna scheda da aprire. NON APERTI: 0")
        return 0
    for c in da_aprire[:o.quanti]:
        print(f"APRI {c['id']} | {str(c.get('titolo', ''))[:60]} | {c.get('colore', '-')} | {c.get('prezzo', '-')} | {c.get('link', '-')}")
    resto = len(da_aprire) - min(len(da_aprire), o.quanti)
    print(f"Dopo aver aggiornato le righe in <negozio>.jsonl (stesso ordine) rilancia filtra.py e prossime. Restano {resto} dopo questo gruppo.")
    return 0


def taglia_non_verificata(c):
    """Capo idoneo con nessuna taglia richiesta verificata disponibile: va in coda, segnato, mai scartato."""
    tg = (c or {}).get("taglie") or {}
    return bool(tg) and not any(v == "disponibile" for v in tg.values())


def ordina_mostrati(righe, cand):
    """Ordine di consegna: prima i capi con taglia verificata, poi per tipologia (bonus di gradimento decrescente), poi per totale.
    I capi con taglia non verificata stanno in coda, anche se il voto e' alto."""
    mostrati = [r for r in righe if r.get("esito") == "mostrato" and "totale" in r]
    return sorted(mostrati, key=lambda r: (taglia_non_verificata(cand.get(r.get("id"))), -_num(r.get("bonus")), -r["totale"]))


def print_ordine(righe, cand):
    mostrati = ordina_mostrati(righe, cand)
    if not mostrati:
        return
    print("\nVOTI CALCOLATI, nell'ordine di consegna: id | tipologia | qualita | comp | dop | base | bonus guardaroba (capi) | gradimento | totale")
    for r in mostrati:
        nomi = ", ".join(r.get("abbina_a") or []) if r.get("abb") else "-"
        coda = " | TAGLIA NON VERIFICATA: in coda" if taglia_non_verificata(cand.get(r.get("id"))) else ""
        print(" | ".join([str(r.get("id")), str(r.get("tipologia") or "-")] + [f"{_num(r.get(k)):g}" for k in ("qualita", "comp", "dop", "base")]
                         + [f"{_num(r.get('abb')):g} ({nomi})"] + [f"{_num(r.get(k)):g}" for k in ("bonus", "totale")])
              + (" | sotto soglia" if r["base"] < 7 else "") + coda)


def non_lette(righe):
    """Capi esclusi con un voto perche' la scheda non e' stata letta: vanno letti o marcati non_valutato."""
    return [r for r in righe if r.get("esito") == "escluso" and re.search(r"non lett[ae]\b", str(r.get("motivo_esclusione", "")), re.I)]


def _num(x):
    try:
        return float(str(x).replace(",", "."))
    except (TypeError, ValueError):
        return 0.0


MIN_ABBINATI = 2  # capi del guardaroba con cui deve abbinarsi per il bonus guardaroba (+1)


COLORE_FOTO = {"palette": 0, "dubbio": -0.5, "fuori": -2, "non verificato": 0}  # giudizio dalla foto (foto-griglie.py)


def calcola_voto(r):
    """Il modello scrive qualita (0-10) e i fatti (abbina_a, simile_a, presente); i conti li fa solo questa funzione.
    Bonus guardaroba abb: 1 se abbina_a ha almeno 2 capi, altrimenti 0; non entra nel voto base. Doppione: -1. Simile ma non doppione: comp del modello, almeno -0,5. Nessun tetto a 10. Riga senza qualita: non toccata."""
    if r.get("qualita") is None:
        return
    doppione, comp = r.get("presente") is True, _num(r.get("comp"))
    # bonus guardaroba: 0 o 1, solo con almeno 2 capi abbinati; fuori dal voto base (nessun doppio conteggio)
    r["abb"] = 1 if len(r.get("abbina_a") or []) >= MIN_ABBINATI else 0
    r["dop"] = -1 if doppione else 0
    r["comp"] = 0 if doppione or not r.get("simile_a") else max(-1.0, min(-0.5, comp))
    colore = r.get("colore_foto")
    r["col"] = COLORE_FOTO.get(colore, 0)  # cambia il voto, non scarta da solo
    r["base"] = round(_num(r["qualita"]) + r["col"] + r["comp"] + r["dop"], 2)
    # Opportunita': sotto 7 solo per dati mancanti (con il dato favorevole arriverebbe a 7). Un colore "fuori" e' un difetto accertato.
    mancanti = [x for x in r.get("dati_mancanti") or [] if not (x == "colore" and colore in ("palette", "fuori"))]
    r["opportunita"] = bool(r["base"] < 7 and mancanti and colore != "fuori" and r.get("qualita_potenziale") is not None
                            and _num(r["qualita_potenziale"]) + r["col"] + r["comp"] + r["dop"] >= 7)
    r["totale"] = round(r["base"] + r["abb"] + _num(r.get("bonus")), 2)


def incoerenze_guardaroba(righe):
    """Controlli su voti.jsonl per abbinamento, doppione e complementarieta' (ogni tipo di capo).
    comp (0..-1) e dop (-1) sono nel voto base; abb (0 o 1, da abbina_a) e' un bonus separato."""
    out = []
    for r in righe:
        if r.get("qualita") is None and (r.get("esito") == "mostrato" or r.get("base") is not None):
            out.append(f"{r.get('id', '?')} senza qualita: scrivi la qualita oggettiva, il voto base lo calcola lo script")
        if r.get("opportunita") and not r.get("chiedi"):
            out.append(f"{r.get('id', '?')} opportunita' senza 'chiedi': scrivi cosa manca e cosa chiedere")
        rid, comp, abb, dop = r.get("id", "?"), _num(r.get("comp")), _num(r.get("abb")), _num(r.get("dop"))
        doppione = r.get("presente") is True
        if doppione and dop > -1:
            out.append(f"{rid} presente=true senza dop -1 (doppione nel voto base)")
        if r.get("simile_a") and not doppione and comp >= 0:
            out.append(f"{rid} simile_a compilato ({r['simile_a']}) senza comp (complementarieta' nel voto base)")
        mot = norm(r.get("motivo_esclusione") or "")
        # sotto 7 per soglia lo scarto e' regolare anche per un doppione
        base = _num(r.get("base"))
        per_doppione = re.search(r"doppion|gia['’]? (presente|posseduto|in guardaroba|nel guardaroba)", mot) \
            and not (base < 7 and re.search(r"sotto (la )?(soglia|7)", mot))
        if r.get("esito") == "escluso" and (per_doppione or (doppione and base >= 7)):
            out.append(f"{rid} escluso per doppione: il doppione resta in gara con -1 nel voto base")
        if abb > 0 and len(r.get("abbina_a") or []) < MIN_ABBINATI:
            out.append(f"{rid} abb {abb:g} con meno di {MIN_ABBINATI} capi in abbina_a: il bonus guardaroba vale solo con almeno {MIN_ABBINATI} capi abbinati")
        if r.get("esito") == "escluso" and _num(r.get("base")) >= 7 and re.search(r"sotto (la )?soglia|sotto 7|voto basso", mot):
            out.append(f"{rid} escluso per il voto ma il voto base e' {_num(r['base']):g}: va mostrato, o serve un altro motivo")
    return out


def autotest():
    import tempfile
    # composizione
    assert composizione("100% Cotone")[:2] == ("verificata", 0)
    assert composizione("82% COTONE,18% POLIAMMIDE")[:2] == ("verificata", 18)
    assert composizione("92% cotone, 8% yak")[:2] == ("verificata", 0)
    assert composizione("Lana, Acrilico") == ("nominale", None, "presente, quota ignota")
    assert composizione("Lana")[0] == "nominale" and composizione("Lana")[2] == "non noto"
    assert composizione("da verificare")[0] == "non_verificata" and composizione("")[0] == "non_verificata"
    assert composizione("100% ACRILICA")[1] == 100 and composizione("cashmere, lana, percentuali non indicate")[0] == "nominale"
    assert composizione("52% poliestere 36% acrilica 10% lana 2% elastan")[1] == 90
    assert composizione("Cotone 98% Elastan 2%")[1] == 2
    assert composizione("Cotone (10%), Poliestere (90%)")[:2] == ("verificata", 90)  # percentuale tra parentesi dopo il nome
    assert composizione("100% lino (fodera 65% poliestere, 35% cotone)")[:2] == ("verificata", 0)
    assert composizione("ESTERNO: 100% COTONE - FODERA: 100% POLIESTERE - IMBOTTITURA: 100% POLIESTERE - SPALMATURA: 100% POLIURETANO")[:2] == ("verificata", 0)
    assert composizione("Fodera: 100% poliestere, Esterno: 100% lana")[:2] == ("verificata", 0) and composizione("FODERA: 100% poliestere")[0] == "non_verificata"
    # taglie
    assert stato_taglie("L disponibile (in stock: M, L, XL, XXL)", ["L", "XL"]) == {"L": "disponibile", "XL": "disponibile"}
    assert stato_taglie("L disponibile (in stock: M, L)", ["L", "XL"]) == {"L": "disponibile", "XL": "non disponibile"}
    assert [r["id"] for r in non_lette([dict(id="Z1", esito="escluso", motivo_esclusione="scheda non letta: composizione e taglia non verificate"),
                                        dict(id="Z2", esito="escluso", motivo_esclusione="composizione non verificata"),
                                        dict(id="Z3", esito="non_valutato", motivo_esclusione="scheda non letta"),
                                        dict(id="Z4", esito="mostrato")])] == ["Z1"]
    assert stato_taglie("L", ["L", "XL"]) == {"L": "disponibile", "XL": "non verificata"}
    assert stato_taglie("XL disponibile", ["L"]) == {"L": "non verificata"}
    assert stato_taglie("L non verificata", ["L"]) == {"L": "non verificata"}
    assert stato_taglie("L non disponibile", ["L"]) == {"L": "non disponibile"}
    # la taglia italiana dell'annuncio prevale sul numero W
    R = ["50", "52", "W34", "M"]
    for campo in ("IT 44 / W34", "IT 44 / W34 disponibile", "IT 44 disponibile"):
        assert set(stato_taglie(campo, R).values()) == {"non disponibile"}, campo
    assert stato_taglie("IT 50 / W40", R)["50"] == "disponibile"
    assert stato_taglie("M / IT 42 / EU 38", R)["M"] == "disponibile"
    assert stato_taglie("IT 44 / W34", ["W34", "M"])["W34"] == "disponibile"  # nessuna taglia italiana chiesta: vale il W
    # conversione IT <-> W (IT 46 = W32): "32W / 32L" soddisfa chi cerca 46, e "46" chi cerca 32W
    assert stato_taglie("32W / 32L", ["46"]) == {"46": "disponibile"}
    assert stato_taglie("W32 L32", ["46", "48"]) == {"46": "disponibile", "48": "non verificata"}
    assert stato_taglie("46", ["32W"]) == {"32W": "disponibile"}
    assert stato_taglie("30W / 32L", ["46"]) == {"46": "non verificata"}

    class O:  # opzioni di prova: profilo maglione, palette beige/verde, budget 100, taglie L e XL
        pass
    o = opzioni(["x", "--budget", "100", "--taglia", "L", "--taglia", "XL", "--profilo", "maglione",
                 "--colori", "beige,tortora,panna,avorio,marrone,verde,sabbia,argilla,ecru,burro,cammello,kaki,grigio chiaro"])

    def v(**k):
        base = dict(negozio="X", titolo="Maglione uomo", prezzo=40, colore="beige", composizione="100% lana", taglia="L disponibile", link="u")
        base.update(k)
        return valuta(base, o)
    ok = v()
    assert not ok["scarti"] and ok["senza_sintetiche"]
    assert v(titolo="Guanti in Tessuto Combinato Effetto Teddy", colore="marrone")["scarti"][0][1].startswith("tipo")
    assert v(titolo="STARTER FELPA CON CAPPUCCIO VERDE - Felpa con cappuccio", colore="verde oliva")["scarti"]
    assert v(titolo="Felix Hardy POLO COLLAR PULLOVER PACK OF 2 - Maglione", composizione="100% cotone")["scarti"][0][0] in ("altro", "polo")  # colletto o polo in maglia
    assert v(titolo="Giacca uomo in maglia Punto Milano con tasche a toppa", colore="nut")["scarti"]
    assert v(titolo="Maglia imbottita scamosciata", colore="marrone", composizione="da verificare")["scarti"]
    assert v(titolo="Polo zara verde ecru", colore="verde")["scarti"]
    r = v(titolo="Maglione sorbino tg.L colore panna", composizione="Lana, Acrilico")
    assert not r["scarti"] and r["sintetico"] == "presente, quota ignota" and not r["senza_sintetiche"] and r["rileggere"]
    assert v(titolo="Cardigan", composizione="52% poliestere 48% lana")["scarti"][0][0] == "fibre"
    assert v(titolo="Pullover", composizione="82% cotone 18% poliammide")["scarti"] == []
    assert v(titolo="Pullover slim", composizione="100% lana")["scarti"][0][0] == "slim"
    assert v(titolo="Pullover", prezzo=150)["scarti"][0][0] == "budget"
    assert v(titolo="Pullover", taglia="L non disponibile, XL non disponibile")["scarti"][0][0] == "taglia"
    assert v(titolo="Pullover", taglia="L non disponibile")["scarti"] == []
    assert v(titolo="Pullover", colore="dark blue/blu scuro")["scarti"][0][0] == "colore"
    # colore di palette nel titolo, campo del negozio generico o sbagliato
    r = v(titolo="Maglione Zara Uomo – Grigio Tortora – XL", colore="Grigio")
    assert not r["scarti"] and any("tortora" in x for x in r["da_verificare"]) and not r["flag_colore"]
    assert v(titolo="Maglione grigio con bordi tortora", colore="Grigio")["scarti"][0][0] == "colore"
    assert v(titolo="Maglione fantasia bordeaux, blu e sabbia", colore="Borgogna")["scarti"][0][0] == "colore"
    pal = [norm(x) for x in ("cammello", "tabacco", "lino", "testa di moro")]
    assert colore_nel_titolo("Maglione color testa di moro", pal) == "testa di moro" and colore_nel_titolo("Maglia in lino", pal) is None
    assert marrone_generico("brown (marrone)", pal) and not marrone_generico("dark brown/marrone scuro", pal) and not marrone_generico("marrone", ["cammello"])
    assert v(titolo="Gilet in lana")["scarti"]
    # marca "Polo", parole fisse solo nel titolo, taglie Apify, fibre riciclate, prezzo con listino
    assert not v(titolo="Polo Ralph Lauren Maglione")["scarti"] and not v(titolo="U.S. Polo Assn. Pullover")["scarti"]
    assert v(titolo="Polo Ralph Lauren in maglia")["scarti"]
    assert not v(vestibilita="calzata regolare", descrizione="sopra la camicia")["scarti"] and v(titolo="Calzini in lana maglia")["scarti"]
    assert set(stato_taglie("L elencata, XL non elencata (elencate: L, M; stock per taglia non verificato)", ["L", "XL"]).values()) == {"non verificata"}
    assert composizione("Poliestere riciclato 60%, cotone 40%")[1] == 60
    assert num("129.99 (listino 199 €)") == 129.99 and num("1.299,00 €") == 1299 and num("da verificare") is None
    # colletto nel titolo: scartato (23 dic); il "collo" no
    assert v(titolo="Cardigan con collar in lana")["scarti"][0][1].startswith("colletto")
    assert v(titolo="Maglione collared in cotone")["scarti"][0][1].startswith("colletto") and v(titolo="Cardigan colletto a camicia")["scarti"]
    assert not v(titolo="Cardigan scollo a V in lana")["scarti"]
    r = v(titolo="Maglia collo a serafino 100% lana", composizione="100% lana", taglia="XL disponibile")
    assert not r["scarti"] and r["taglie"]["XL"] == "disponibile" and r["taglie"]["L"] == "non verificata"
    # stato Vinted: vinted.py scrive "Ottime" (etichetta del sito), i sub-agenti "Ottimo"; sotto si scarta
    for s in ("Nuovo con cartellino", "Nuovo senza cartellino", "Ottime", "Ottimo"):
        assert v(titolo="Pullover", negozio="Vinted", stato=s)["scarti"] == [], s
    for s in ("Buone", "Soddisfacenti"):
        assert v(titolo="Pullover", negozio="Vinted", stato=s)["scarti"][0][0] == "altro", s
    # esiti per negozio
    assert esito_negozio("a", None, None, {}, 0).startswith("FALLITO")
    assert esito_negozio("a", [], None, {}, 0) == "nessun risultato (file vuoto)"
    assert esito_negozio("a", None, {"esito": "errore", "errore": "429"}, {}, 0).startswith("FALLITO: 429")
    assert "Riprovabile" in esito_negozio("a", None, {"esito": "errore", "errore": "429"}, {}, 0)
    assert esito_negozio("a", [{}], {"esito": "errore", "errore": "403"}, {}, 0).startswith("PARZIALE")
    assert esito_negozio("a", None, {"esito": "ok", "letti": "8", "slim": "8"}, {}, 0).startswith("nessun risultato (letti 8")
    assert esito_negozio("a", [], {"esito": "errore", "errore": "403", "ripieghi": "Jina:403>Firecrawl:ok"}, {}, 0).startswith("FALLITO: Firecrawl ha letto")
    assert esito_negozio("a", [], {"esito": "ok", "letti": "9", "idonei": "0", "ripieghi": "Jina:403>Parallel:ok"}, {}, 0).startswith("nessun risultato")
    # cartella intera
    d = tempfile.mkdtemp()
    open(os.path.join(d, "vinted.jsonl"), "w").write(json.dumps(dict(negozio="Vinted", titolo="Maglione uomo", prezzo=5, colore="Beige",
                                                                    composizione="Lana, Acrilico", taglia="L", stato="Nuovo con cartellino", link="u")) + "\n")
    open(os.path.join(d, "ovs.jsonl"), "w").write("")
    contatori.scrivi_file(d, "danjohn", [("esito", "ok"), ("risultati", "0"), ("letti", "9"), ("slim", "9")])
    o2 = opzioni([d, "--negozi", "Vinted,OVS,Dan John,Amazon", "--taglia", "L", "--profilo", "maglione", "--colori", "beige"])
    cand, rie, out = esegui(o2)
    assert rie["vinted"]["idonei"] == 1 and rie["ovs"]["esito"] == "nessun risultato (file vuoto)"
    assert rie["danjohn"]["esito"].startswith("nessun risultato (letti 9") and rie["amazon"]["esito"].startswith("FALLITO")
    assert cand["VI01"]["sintetico"] == "presente, quota ignota"
    # secondo giro dopo i voti: voti.jsonl (e la copia <log>_voti.jsonl) non sono negozi
    for nome in ("voti.jsonl", "20261222_1200_maglione_voti.jsonl"):
        open(os.path.join(d, nome), "w").write(json.dumps(dict(id="VI01", negozio="Vinted", titolo="Maglione uomo")) + "\n")
    c_bis, rie_bis, _ = esegui(o2)
    assert set(rie_bis) == set(rie) and len(c_bis) == len(cand), "righe dei voti contate come candidati"
    # verifica: ogni idoneo deve avere un esito, Vinted e Doppelganger compresi
    d3 = tempfile.mkdtemp()
    for neg, n in (("Vinted", 3), ("Doppelganger", 2)):
        with open(os.path.join(d3, neg.lower() + ".jsonl"), "w") as f:
            for i in range(n):
                f.write(json.dumps(dict(negozio=neg, titolo=f"Maglione {i}", prezzo=10, colore="beige", composizione="100% lana",
                                        taglia="L disponibile", stato="Nuovo con cartellino", link="u")) + "\n")
    o3 = opzioni([d3, "--negozi", "Vinted,Doppelganger", "--taglia", "L", "--profilo", "maglione", "--colori", "beige", "--contatori", os.path.join(d3, "cont")])
    c3, r3, out3 = esegui(o3)
    assert os.path.isfile(os.path.join(d3, "cont", "candidati.json")) and r3["vinted"]["idonei"] == 3 and r3["doppelganger"]["idonei"] == 2
    open(os.path.join(d3, "voti.jsonl"), "w").write(json.dumps({"id": "VI01"}) + "\n" + json.dumps({"id": "DP01"}) + "\n")
    assert verifica([d3]) == 1
    open(os.path.join(d3, "voti.jsonl"), "a").write("".join(json.dumps({"id": i}) + "\n" for i in ("VI02", "VI03", "DP02")))
    assert verifica([d3]) == 0
    # guardaroba: coerenza di abbinamento, doppione e complementarieta'
    assert not incoerenze_guardaroba([dict(id="A", abb=1, dop=-1, comp=0, abbina_a=["x", "z"], simile_a="y", presente=True)])
    assert not incoerenze_guardaroba([dict(id="A2", comp=-0.5, simile_a="y")])
    assert len(incoerenze_guardaroba([dict(id="B", comp=0, simile_a="Chino cammello")])) == 1
    assert len(incoerenze_guardaroba([dict(id="C", dop=0, presente=True)])) == 1
    assert len(incoerenze_guardaroba([dict(id="D", dop=-1, presente=True, esito="escluso", motivo_esclusione="cammello gia' presente")])) == 1
    assert len(incoerenze_guardaroba([dict(id="E", esito="escluso", motivo_esclusione="Doppione di Chino beige")])) == 1
    assert not incoerenze_guardaroba([dict(id="F", abb=0, abbina_a=["Giacca blu"])])  # un solo capo: nessun bonus, nessun errore
    assert len(incoerenze_guardaroba([dict(id="F2", abb=1, abbina_a=["Giacca blu"])])) == 1
    assert not incoerenze_guardaroba([dict(id="G", esito="escluso", motivo_esclusione="taglia esaurita")])
    # i conti li fa lo script: qualita + abb + comp + dop, poi il gradimento, senza tetto a 10
    with open(os.path.join(d3, "voti.jsonl"), "w") as f:
        for x in (dict(id="VI01", qualita=9.5, abb=1, abbina_a=["Chino", "Camicia"], bonus=1.5, tipologia="serafino", esito="mostrato"),
                  dict(id="VI02", qualita=8, abb=0.5, abbina_a=["Chino"], simile_a="Cardigan", esito="mostrato"),
                  dict(id="VI03", qualita=8, simile_a="Cardigan", presente=True, comp=-0.5, esito="mostrato"),
                  dict(id="DP01", esito="escluso", motivo_esclusione="taglia esaurita"),
                  dict(id="DP02", qualita=5, esito="escluso", motivo_esclusione="sotto soglia")):
            f.write(json.dumps(x) + "\n")
    assert verifica([d3]) == 0 and verifica([d3]) == 0  # ripetibile
    x = {r["id"]: r for r in map(json.loads, open(os.path.join(d3, "voti.jsonl")))}
    assert (x["VI01"]["base"], x["VI01"]["abb"], x["VI01"]["totale"]) == (9.5, 1, 12) and (x["VI02"]["comp"], x["VI02"]["abb"], x["VI02"]["base"], x["VI02"]["totale"]) == (-0.5, 0, 7.5, 7.5)
    assert (x["VI03"]["comp"], x["VI03"]["dop"], x["VI03"]["base"]) == (0, -1, 7) and "base" not in x["DP01"]
    assert len(incoerenze_guardaroba([dict(id="H", base=8, esito="mostrato")])) == 1
    assert len(incoerenze_guardaroba([dict(id="I", qualita=7, base=7, abb=0, esito="escluso", motivo_esclusione="sotto soglia 7")])) == 1
    assert len(incoerenze_guardaroba([dict(id="L", abb=0.5)])) == 1
    # prossime: schede da aprire in ordine di colore (palette) e prezzo, stop a target idonei letti
    d5 = tempfile.mkdtemp()
    with open(os.path.join(d5, "zalando.jsonl"), "w") as f:
        for t, col, pr, comp in (("Maglione A", "beige", 80, ""), ("Maglione B", "verde", 30, ""), ("Maglione C", "beige", 50, ""),
                                 ("Maglione D", "verde", 20, "100% lana"), ("Gilet E", "beige", 10, "")):
            f.write(json.dumps(dict(negozio="Zalando", titolo=t, colore=col, prezzo=pr, composizione=comp, taglia="L", link="u")) + "\n")
    esegui(opzioni([d5, "--taglia", "L", "--profilo", "maglione", "--colori", "beige,verde"]))
    import io, contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        prossime([d5, "--negozio", "Zalando", "--colori", "beige,verde", "--quanti", "2"])
    righe_p = [x for x in buf.getvalue().splitlines() if x.startswith("APRI")]
    assert [x.split(" | ")[0] for x in righe_p] == ["APRI ZL03", "APRI ZL01"], righe_p  # beige per primo, a parita' il prezzo piu' basso
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        prossime([d5, "--negozio", "Zalando", "--colori", "beige,verde", "--target", "1"])
    assert "STOP" in buf.getvalue() and "NON APERTI: 3" in buf.getvalue(), buf.getvalue()
    # tetto per colore: al massimo 2 idonei per colore e negozio; resta chi ha meno fibre non naturali, poi taglia, poi prezzo
    d6 = tempfile.mkdtemp()
    with open(os.path.join(d6, "ovs.jsonl"), "w") as f:
        for t, col, pr, comp in (("Maglione A", "beige", 50, "100% lana"), ("Maglione B", "beige", 30, "100% lana"), ("Maglione C", "beige", 20, "60% lana, 40% poliestere"),
                                 ("Maglione D", "verde", 40, "100% lana"), ("Maglione E", "beige", 10, "100% cotone")):
            f.write(json.dumps(dict(negozio="OVS", titolo=t, colore=col, prezzo=pr, composizione=comp, taglia="L disponibile", link="u")) + "\n")
    c6, r6, _ = esegui(opzioni([d6, "--taglia", "L", "--profilo", "maglione", "--colori", "beige,verde", "--per-colore", "2", "--fibre", "50"]))
    assert r6["ovs"]["idonei"] == 3 and r6["ovs"]["oltre_tetto"] == 2, r6["ovs"]
    assert [i for i, c in c6.items() if c.get("oltre_tetto")] == ["OV01", "OV03"], c6.keys()  # restano E (10) e B (30), poi D verde
    c6b, r6b, _ = esegui(opzioni([d6, "--taglia", "L", "--profilo", "maglione", "--colori", "beige,verde", "--fibre", "50"]))
    assert r6b["ovs"]["idonei"] == 5 and r6b["ovs"]["oltre_tetto"] == 0
    # ordine di consegna: taglia verificata prima, poi bonus di gradimento (tipologia), poi totale; taglia non verificata in coda
    ordine = ordina_mostrati([dict(id="A", esito="mostrato", totale=9, bonus=0), dict(id="B", esito="mostrato", totale=8, bonus=1.5),
                              dict(id="C", esito="mostrato", totale=11, bonus=1), dict(id="D", esito="mostrato", totale=12, bonus=1.5)],
                             {"D": {"taglie": {"L": "non verificata"}}, "A": {"taglie": {"L": "disponibile"}}})
    assert [r["id"] for r in ordine] == ["B", "C", "A", "D"], [r["id"] for r in ordine]
    # doppione sotto soglia: si scarta per la soglia, come ogni capo
    assert not incoerenze_guardaroba([dict(id="DS1", qualita=7, base=6, dop=-1, presente=True, esito="escluso", motivo_esclusione="sotto soglia 7 sul voto base: lino estivo")])
    assert not incoerenze_guardaroba([dict(id="DS2", qualita=7, base="6,5", dop=-1, presente=True, esito="escluso", motivo_esclusione="sotto soglia 7: doppione di Chino beige, -1")])
    assert len(incoerenze_guardaroba([dict(id="DS3", qualita=8, base=7, dop=-1, presente=True, esito="escluso", motivo_esclusione="colore gia' visto")])) == 1
    assert len(incoerenze_guardaroba([dict(id="DS4", qualita=7, base=6, dop=-1, presente=True, esito="escluso", motivo_esclusione="Doppione di Chino beige")])) == 1
    # colore dalla foto e opportunita'
    for extra, atteso in ((dict(colore_foto="fuori"), (-2, 4, False)), (dict(colore_foto="dubbio"), (-0.5, 5.5, True)),
                          (dict(), (0, 6, True)), (dict(dati_mancanti=["colore"], colore_foto="palette"), (0, 6, False)),
                          (dict(dati_mancanti=[]), (0, 6, False))):
        x = dict(dict(qualita=6, qualita_potenziale=8, dati_mancanti=["composizione"]), **extra)
        calcola_voto(x)
        assert (x["col"], x["base"], x["opportunita"]) == atteso, (extra, x)
    open(os.path.join(d3, "voti.jsonl"), "a").write(json.dumps({"id": "VI01", "comp": 0, "simile_a": "Chino"}) + "\n")
    assert verifica([d3]) == 1
    # --tipo: titolo, parole del link, categoria del negozio (anche come "[cat: ...]" nel titolo)
    d4 = tempfile.mkdtemp()
    righe = [dict(titolo="Marca Relaxed Fit", link="https://www.zalando.it/marca-relaxed-fit-pantaloni-beige-xx2-b11.html"),
             dict(titolo="Marca Modello", link="https://www.amazon.it/dp/B000000001", categoria="Abbigliamento > Pantaloni"),
             dict(titolo="Marca Modello [cat: Pantaloni > Chino]", link="https://www.amazon.it/dp/B000000002"),
             dict(titolo="Marca Modello", link="https://www.amazon.it/dp/B000000003"),
             dict(titolo="Marca cintura in pelle [cat: Accessori > Cinture]", link="https://www.amazon.it/dp/B000000004")]
    open(os.path.join(d4, "amazon.jsonl"), "w").write("".join(json.dumps(dict(x, negozio="Amazon", prezzo=50)) + "\n" for x in righe))
    c4, r4, _ = esegui(opzioni([d4, "--tipo", "pantalon|chino"]))
    assert [bool(c["scarti"]) for c in c4.values()] == [False, False, False, True, True], [c["scarti"] for c in c4.values()]
    assert c4["AM03"]["titolo"] == "Marca Modello" and c4["AM03"]["categoria"] == "Pantaloni > Chino"
    # l'ultima voce della categoria vale anche per --escludi e slim, le voci superiori no
    o4 = opzioni([d4, "--tipo", "pantalon", "--escludi", "jeans|felpe"])
    base = dict(titolo="Marca Modello", prezzo=50, link="u")
    assert valuta(dict(base, categoria="Pantaloni > Jeans"), o4)["scarti"][0][1].startswith("esclusione")
    assert valuta(dict(base, categoria="Pantaloni > Pantaloni slim"), o4)["scarti"][0][0] == "slim"
    assert not valuta(dict(base, categoria="Maglieria e felpe > Pantaloni"), o4)["scarti"]
    print("autotest ok")


if __name__ == "__main__":
    if sys.argv[1:] == ["autotest"]:
        autotest()
    elif sys.argv[1:2] == ["verifica"]:
        sys.exit(verifica(sys.argv[2:]))
    elif sys.argv[1:2] == ["prossime"]:
        sys.exit(prossime(sys.argv[2:]))
    else:
        o = opzioni(sys.argv[1:])
        if not os.path.isdir(o.cartella):
            print(f"ERRORE: cartella assente: {o.cartella}")
            sys.exit(2)
        stampa(*esegui(o), o.tutti)
