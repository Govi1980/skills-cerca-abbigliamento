#!/usr/bin/env python3
"""Scrive il log di UNA ricerca in un solo file .md, leggendo le trascrizioni di Claude Code
(sessione principale e sub-agenti) e i contatori dei negozi. Il modello NON scrive il log a mano.
Solo libreria standard, nessuna rete.

Uso:
  log-ricerca.py --titolo "maglione-blu" --da 2026-12-18T14:30:00Z --contatori CARTELLA \
      [--param capo=maglione] [--param genere=uomo] [--param negozi=Zara,OVS] [--param colori='2 - blu, navy'] \
      [--param esclusioni=...] [--param specifiche=<testo|no>] [--param budget_euro=<importo>] [--param taglia=si|no] [--param budget=si|no] \
      [--param priorita=...] [--param principi=...] [--param output=tabella|grezzo] [--param apify='<stato>'] [--cartella CARTELLA_JSONL]
      [--risultati N] [--sequenziale] [--dest CARTELLA] [--dir ~/.claude/projects] [--usd-eur 0.85] [--eur-credito 0.0045]

Cartella di destinazione, in ordine: --dest; OneDrive 7.Claude/3.GuardaRoba/2.LogFileRicerche; ripiego
7.Claude/3.GuardaRoba/1.ConsulenteImmagine/ricerca; ultimo ripiego ~/cerca-abbigliamento-log.
Nome: yyyymmdd_hhmm_nome_ricerca.md (trattini bassi nel nome della ricerca) (ora Europe/Rome dell'inizio ricerca); mai sovrascrive (_2, _3, ...).
Legge anche, nella cartella contatori (e, se diversa, in --cartella): candidati.json (scritto da filtra.py: scarti con motivo) e voti.jsonl
(scritto dal principale al passo 5: una riga JSON per capo valutato, vedi references/log.md). Dato assente = "non disponibile".
Stampa una riga: `LOG: <percorso>` (cartella normale) oppure `LOG ripiego: <percorso> (<motivo>)`,
oppure `LOG non scritto: <motivo>` (uscita 2). Il budget non compare mai (solo "impostato"); la taglia sì (solo le taglie cercate).
"""
import argparse, glob, importlib.util, io, json, os, re, subprocess, sys
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path

QUI = Path(__file__).resolve().parent
RADICE_ONEDRIVE = "7.Claude/3.GuardaRoba"
NEGOZI = {"spadaroma": "Spada Roma", "danjohn": "Dan John", "jackjones": "Jack & Jones", "doppelganger": "Doppelganger", "decathlon": "Decathlon",
          "zalando": "Zalando", "amazon": "Amazon", "vinted": "Vinted", "zara": "Zara", "ovs": "OVS"}
SCRIPT = re.compile(r"\b(spadaroma|ovs|vinted|zalando|danjohn|jackjones|amazon|doppelganger)\.py\b")
RIDOTTI = (re.compile(r"(--(?:taglia|budget)[ =])\S+"), re.compile(r"\b((?:price_to|price_from|size_ids?(?:\[\])?|size|taglia|budget)=)[^&\s\"']+"))
CHIAVI_PARAM = ("capo", "genere", "negozi", "colori", "esclusioni", "specifiche", "priorita", "principi", "output", "log", "taglia", "budget", "budget_euro", "apify")
# Tariffe INDICATIVE per il costo in euro del log (stime, non fatture): si cambiano con --usd-eur e --eur-credito.
USD_EUR = 0.85
EUR_CREDITO = 0.0045
DOMINI = (("spadaroma", r"spadaroma"), ("danjohn", r"danjohn"), ("jackjones", r"jackjones"), ("doppelganger", r"doppelganger"), ("decathlon", r"decathlon"),
          ("zalando", r"zalando"), ("amazon", r"amazon\."), ("vinted", r"vinted"), ("zara", r"zara\.com"), ("ovs", r"ovs\.it"))
CREDITI_FIRECRAWL = {"firecrawl_scrape": 1, "firecrawl_search": 2, "firecrawl_map": 1, "firecrawl_crawl": 1}


def carica(nome):
    spec = importlib.util.spec_from_file_location(nome.replace("-", "_"), QUI / f"{nome}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def ridotto(t, n=160):
    t = " ".join(str(t).split())
    for rx in RIDOTTI:
        t = rx.sub(lambda m: m.group(1) + "<impostato>", t)
    return (t[: n - 1] + "…" if len(t) > n else t).replace("|", "/")


def ora(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None


def roma(dt):
    try:
        from zoneinfo import ZoneInfo
        return dt.astimezone(ZoneInfo("Europe/Rome"))
    except Exception:
        return dt.astimezone(timezone(timedelta(hours=1)))


def testo_risultato(c):
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return " ".join(b.get("text", "") for b in c if isinstance(b, dict))
    return ""


def esito_azione(res):
    """(testo breve, errore?) da un tool_result."""
    if res is None:
        return "risultato non registrato", False
    t, err = testo_risultato(res.get("content")), bool(res.get("is_error"))
    for rx in (r"^ERRORE:[^\n]{0,100}", r"^ESITO:[^\n]{0,100}"):  # a inizio riga e senza {}: una riga di traceback con print(f"ERRORE: {e}") non e' un esito
        m = re.search(rx, t, re.M)
        if m and not re.search(r"[{}]", m.group(0)):
            # una riga ESITO non e' un errore solo perche' lo script esce con 2 o 3 (INCOMPLETI): lo e' se dice errore/FALLITO
            if m.group(0).startswith("ESITO"):
                return ridotto(m.group(0), 110), bool(re.match(r"ESITO:\s*(errore|fallit)", m.group(0), re.I))
            return ridotto(m.group(0), 110), err or m.group(0).startswith("ERRORE")
    m = re.search(r"\b(403|429|503|CAPTCHA|captcha)\b", t) if (err or len(t) < 600) else None
    if err:
        return "errore: " + ridotto(t, 90), True
    if m:
        return f"{m.group(1)} nel risultato ({len(t)} car.)", True
    return f"ok ({len(t)} car.)", False


def bersaglio(nome, i):
    if nome == "Bash":
        return ridotto(i.get("command", ""))
    if nome == "Skill":
        return ridotto(i.get("skill", ""))
    if nome in ("Agent", "Task"):
        return ridotto(f"{i.get('subagent_type', '-')}: {i.get('description', '')}")
    for k in ("url", "query", "queries", "search_queries", "urls", "file_path", "path", "command"):
        if i.get(k):
            return ridotto(i[k] if not isinstance(i[k], list) else ", ".join(map(str, i[k])))
    for v in i.values():
        if isinstance(v, str) and v:
            return ridotto(v, 100)
    return "-"


def negozio_da(nome, i, primo):
    if nome == "Bash":
        m = SCRIPT.search(i.get("command", ""))
        if m:
            return m.group(1)
    if primo == "-" and "firecrawl" in nome:
        t = json.dumps(i, ensure_ascii=False).lower()
        for k, rx in DOMINI:
            if re.search(rx, t):
                return k
    return primo


def analizza(path, da):
    """Azioni in ordine, skill, sub-agenti lanciati, negozio dedotto dal primo prompt."""
    usi, ris, primo, azioni = {}, {}, "", []
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for riga in f:
                try:
                    e = json.loads(riga)
                except ValueError:
                    continue
                m = e.get("message") if isinstance(e, dict) else None
                if not isinstance(m, dict):
                    continue
                c = m.get("content")
                if not primo and e.get("type") == "user":
                    primo = (c if isinstance(c, str) else testo_risultato(c))[:4000].lower()
                if da and str(e.get("timestamp", "")) < da:
                    continue
                if not isinstance(c, list):
                    continue
                for b in c:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "tool_use":
                        usi[b.get("id")] = (e.get("timestamp"), b.get("name", "?"), b.get("input") or {})
                        azioni.append(b.get("id"))
                    elif b.get("type") == "tool_result":
                        ris[b.get("tool_use_id")] = b
    except OSError:
        pass
    neg = next((k for k, rx in (("spadaroma", r"spada\s*roma"), ("danjohn", r"dan\s*john"), ("jackjones", r"jack\s*(?:&|e|and)?\s*jones"), ("doppelganger", r"doppelganger"),
                                ("decathlon", r"decathlon"), ("zalando", r"zalando"), ("amazon", r"amazon"),
                                ("vinted", r"vinted"), ("zara", r"\bzara\b"), ("ovs", r"\bovs\b")) if re.search(rx, primo)), "-")
    righe = []
    for uid in azioni:
        t, nome, i = usi[uid]
        esito, err = esito_azione(ris.get(uid))
        righe.append(dict(t=ora(t), nome=nome, i=i, bers=bersaglio(nome, i), esito=esito, err=err,
                          neg=negozio_da(nome, i, neg)))
    return righe, neg


def cartella_destinazione(dest):
    """(cartella, ripiego o None). Mai solleva: l'ultimo ripiego e' sotto la home."""
    if dest:
        return Path(dest).expanduser(), None
    home = Path.home()
    radici = sorted(glob.glob(str(home / "Library/CloudStorage/OneDrive*"))) + sorted(glob.glob(str(home / "OneDrive*")))
    for r in radici:
        gr = Path(r) / RADICE_ONEDRIVE
        if (Path(r) / "7.Claude").is_dir() or gr.is_dir():
            return gr / "2.LogFileRicerche", None
    for r in radici:
        ci = Path(r) / RADICE_ONEDRIVE / "1.ConsulenteImmagine"
        if ci.is_dir():
            return ci / "ricerca", "cartella log OneDrive non raggiungibile"
    return home / "cerca-abbigliamento-log", "OneDrive non raggiungibile"


def scrivi_nuovo(cartella, nome, contenuto):
    cartella.mkdir(parents=True, exist_ok=True)
    base, n = nome[:-3], 1
    while True:
        p = cartella / (nome if n == 1 else f"{base}_{n}.md")
        try:
            with open(p, "x", encoding="utf-8") as f:
                f.write(contenuto)
            return p
        except FileExistsError:
            n += 1


def tab(intest, righe):
    if not righe:
        return "nessuna"
    return "\n".join(["| " + " | ".join(intest) + " |", "|" + "---|" * len(intest)] + righe)


def leggi_json(percorso):
    try:
        return json.loads(Path(percorso).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def leggi_voti(percorso):
    """Righe di voti.jsonl: id, negozio, titolo, base, bonus, malus, motivo, esito (mostrato|escluso), motivo_esclusione."""
    righe = []
    try:
        for r in open(percorso, encoding="utf-8"):
            try:
                x = json.loads(r)
            except ValueError:
                continue
            if isinstance(x, dict):
                righe.append(x)
    except OSError:
        return None
    return righe


def numero(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def sezione_filtri(cand):
    if not cand or "meta" not in cand:
        return ["non disponibile: candidati.json assente (filtra.py non lanciato in questa cartella)"]
    meta, L = cand["meta"], []
    righe = []
    for sg, x in sorted(meta.get("negozi", {}).items()):
        motivi = ", ".join(f"{k} {v}" for k, v in x.get("motivi", {}).items()) or "nessuno"
        righe.append(f"| {x.get('display', sg)} | {x.get('totale', '-')} | {x.get('totale', 0) - x.get('scartati', 0)} | {x.get('scartati', '-')} | {ridotto(motivi, 80)} | {ridotto(x.get('esito', '-'), 120)} |")
    L.append(tab(["negozio", "trovati", "idonei", "scartati", "motivi degli scarti", "esito"], righe))
    scarti = []
    for cid, c in cand.get("candidati", {}).items():
        if c.get("scarti"):
            scarti.append(f"| {cid} | {ridotto(c.get('negozio', '-'), 20)} | {ridotto(c.get('titolo', '-'), 60)} | {ridotto(', '.join(c['scarti']), 60)} |")
    L += ["", "### Capi scartati", tab(["id", "negozio", "titolo", "motivo"], scarti)]
    for a_ in meta.get("avvisi", [])[:10]:
        L.append(f"- avviso filtro: {ridotto(a_, 160)}")
    return L


def sezione_voti(voti, cand=None):
    if voti is None:
        return ["non disponibile: voti.jsonl assente (il principale non ha scritto i voti)"]
    if not voti:
        return ["nessun capo valutato"]
    cand = (cand or {}).get("candidati", {})
    righe = []
    voce = lambda x, k: "-" if numero(x.get(k)) is None else f"{numero(x[k]):{'g' if k == 'qualita' else '+g'}}"

    def totale(y):
        t = numero(y.get("totale"))
        if t is None and numero(y.get("base")) is not None:
            t = numero(y["base"]) + (numero(y.get("abb")) or 0) + (numero(y.get("bonus")) or 0) + (numero(y.get("malus")) or 0)
        return t
    for x in sorted(voti, key=lambda y: -(totale(y) if totale(y) is not None else -99)):
        b, bo, ma = numero(x.get("base")), numero(x.get("bonus")) or 0.0, numero(x.get("malus")) or 0.0
        t = totale(x)
        tot = f"{t:g}" if t is not None else "-"
        stato = x.get("esito", "-")
        motivo = x.get("motivo_esclusione") if stato in ("escluso", "non_valutato") else x.get("motivo")
        c = cand.get(x.get("id"), {})
        prezzo = c.get("prezzo_num") if c.get("prezzo_num") is not None else c.get("prezzo")
        prezzo = "-" if prezzo in (None, "") else f"{prezzo:g} €" if isinstance(prezzo, (int, float)) else ridotto(str(prezzo), 12)
        nomi = ridotto(", ".join(x.get("abbina_a") or []) or "-", 70) if (numero(x.get("abb")) or 0) > 0 else "-"
        righe.append(f"| {x.get('id', '-')} | {ridotto(x.get('negozio', '-'), 20)} | {ridotto(x.get('titolo', '-'), 50)} | {prezzo} | {ridotto(x.get('tipologia') or '-', 20)} | "
                     f"{voce(x, 'qualita')} | {voce(x, 'comp')} | {voce(x, 'dop')} | {x.get('base', '-')} | {voce(x, 'abb')} | {nomi} | {bo:+g} | {ma:+g} | {tot} | {stato} | {ridotto(motivo or '-', 120)} |")
    return [tab(["id", "negozio", "titolo", "prezzo", "tipologia", "qualità", "complementarietà", "doppione", "voto base", "bonus guardaroba", "capi abbinati",
                 "gradimento tipologia", "malus", "totale", "esito", "motivo (bonus/malus o esclusione)"], righe),
            "", "voto base = qualità + complementarietà + doppione; bonus guardaroba = 1 con almeno 2 capi abbinati, altrimenti 0 (fuori dal voto base); "
            "totale = voto base + bonus guardaroba + gradimento tipologia + malus, senza tetto a 10; soglia 7 sul voto base"]


def crediti_firecrawl(voci):
    """Crediti Firecrawl CONTATI dalle trascrizioni (principale e sub-agenti), per negozio: {negozio: crediti}.
    scrape/map/crawl = 1 a chiamata, search = 2 (stima minima: formati speciali e agent costano di piu')."""
    c = {}
    for _, _, _, az, _ in voci:
        for r in az:
            nome = r["nome"].split("__")[-1]
            if "firecrawl" in r["nome"] and nome in CREDITI_FIRECRAWL:
                c[r["neg"]] = c.get(r["neg"], 0) + CREDITI_FIRECRAWL[nome]
            elif "firecrawl" in r["nome"] and nome.startswith("firecrawl_") and nome not in ("firecrawl_feedback",):
                c[r["neg"]] = c.get(r["neg"], 0) + 1
    return c


def sezione_copertura(cand, voti, grezzo):
    """Ogni idoneo di filtra.py deve avere un esito: voto (mostrato) o scarto con motivo (escluso)."""
    if not cand or "candidati" not in cand:
        return []
    idonei = {cid: c for cid, c in cand["candidati"].items() if not c.get("scarti")}
    if voti is None:
        if grezzo:
            return [f"- output grezzo: voti non previsti; idonei del filtro: {len(idonei)}"]
        return [f"- ATTENZIONE: voti.jsonl assente: nessuno dei {len(idonei)} idonei ha un esito"]
    valutati = {x.get("id") for x in voti}
    non_aperti = {x.get("id") for x in voti if x.get("esito") == "non_valutato"}
    per = {}
    for cid, c in idonei.items():
        d = per.setdefault(c.get("negozio", "-"), [0, 0, []])
        d[0] += 1
        if cid in valutati:
            d[1] += 1
        else:
            d[2].append(cid)
    na = {}
    for cid in non_aperti:
        if cid in idonei:
            n_ = idonei[cid].get("negozio", "-")
            na[n_] = na.get(n_, 0) + 1
    righe = [f"| {n} | {d[0]} | {d[1] - na.get(n, 0)} | {na.get(n, 0)} | {len(d[2])} | {', '.join(d[2]) or '-'} |" for n, d in sorted(per.items())]
    mancanti = sum(len(d[2]) for d in per.values())
    L = ["", "### Copertura: ogni idoneo ha un esito", tab(["negozio", "idonei", "con esito (voto o scarto)", "non aperti (scheda non letta)", "SENZA ESITO", "id senza esito"], righe)]
    if na:
        L.append("- non aperti = idonei del filtro la cui scheda non è stata letta (esito non_valutato): non sono stati giudicati, non sono un esito di qualità")
    L.append("- " + (f"ATTENZIONE: {mancanti} idonei senza esito (nessun voto, nessuno scarto con motivo): sono spariti dal risultato" if mancanti else "tutti gli idonei hanno un esito"))
    ignoti = sorted(valutati - set(cand["candidati"]) - {None})
    if ignoti:
        L.append(f"- voti con id non presente nel filtro: {', '.join(ignoti)}")
    return L


def principale(a):
    da = a.da
    cont = carica("contatori")
    tok = carica("token-sessione")
    radice = Path(a.dir).expanduser()
    sessioni = sorted(radice.glob("*/*.jsonl"), key=lambda x: x.stat().st_mtime) if radice.is_dir() else []
    inizio = ora(da) if da else None
    avvisi = []

    # --- versione plugin
    versione = "sconosciuta"
    try:
        versione = json.loads((QUI.parents[2] / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8")).get("version", versione)
    except (OSError, ValueError, IndexError):
        pass

    # --- trascrizioni
    voci, lanciati = [], []
    if sessioni:
        s = sessioni[-1]
        azp, _ = analizza(s, da)
        voci.append(("principale", "-", s, azp, tok.leggi(s, da)))
        for f in sorted((s.parent / s.stem).glob("**/*.jsonl")):
            az, neg = analizza(f, da)
            v = tok.leggi(f, da)
            if v["n"]:
                voci.append((f"agente {f.stem}", neg, f, az, v))
        lanciati = [(r["i"].get("subagent_type", "-"), r["i"].get("description", ""), r["t"]) for r in azp if r["nome"] in ("Agent", "Task")]
    else:
        avvisi.append("trascrizioni di Claude Code non trovate: log senza azioni e senza token misurati")

    # --- parametri
    par = {}
    for p in a.param:
        k, _, v = p.partition("=")
        if k in CHIAVI_PARAM:
            if k == "taglia":  # le taglie cercate si scrivono (serve a verificare i filtri); "si" = valori non indicati
                par[k] = "non impostata" if v.lower() in ("no", "-", "") else "impostata (valori non indicati)" if v.lower() == "si" else ridotto(v, 80)
            else:
                if k == "budget_euro":  # il valore del budget compare solo se il chiamante lo passa (decisione 23 dic)
                    par[k] = ridotto(v, 20) if v.lower() not in ("no", "-", "") else "non impostato"
                else:
                    par[k] = "impostata" if k == "budget" and v.lower() not in ("no", "-", "") else ridotto(v, 200) if k != "budget" else "non impostata"
    scelti = [re.sub(r"[^a-z0-9]", "", x.lower()) for x in re.split(r"[,;]", par.get("negozi", "")) if x.strip()]

    # --- contatori
    dati, buf = {}, io.StringIO()
    if a.contatori and os.path.isdir(a.contatori):
        dati, _ = cont.leggi(a.contatori)
        with redirect_stdout(buf):
            cont.somma(a.contatori, True)
    out = buf.getvalue().splitlines()

    def blocco(da_, a_):
        if da_ not in out:
            return []
        r = out[out.index(da_) + 1:]
        if a_ in r:
            r = r[: r.index(a_)]
        return [x for x in r if x.startswith("|") or x == "nessuno"]

    ops = blocco("OPERAZIONI", "RIPIEGHI")
    contati = crediti_firecrawl(voci)
    tempi_neg = {}
    for _, neg_, _, _, v_ in voci[1:]:
        if neg_ != "-" and v_.get("dur"):
            tempi_neg[neg_] = tempi_neg.get(neg_, 0) + v_["dur"]
    righe_ops, usd_tot, neg_viste = [], 0.0, set()
    for riga in ops:
        c = [x.strip() for x in riga.strip().strip("|").split("|")]
        if len(c) == 15:
            k = c[0]
            neg_viste.add(k)
            c[9] = f"{c[9]} / contati {contati.get(k, 0)}"
            m_ = re.match(r"([0-9.]+)", c[10])
            usd_tot += float(m_.group(1)) if m_ else 0.0
            if c[11] == "-":
                c[11] = f"{tempi_neg[k]} (trascrizione)" if k in tempi_neg else "non misurato"
            riga = "| " + " | ".join(c) + " |"
        righe_ops.append(riga)
    ops = righe_ops
    crediti_tot = sum(contati.values())
    dichiarati = next((int(m_.group(1)) for m_ in [re.search(r"crediti Firecrawl (\d+)", next((x for x in out if x.startswith("TOTALE")), ""))] if m_), None)
    rip = [x for x in out[out.index("RIPIEGHI") + 1:] if x.startswith("|") or x == "nessuno"] if "RIPIEGHI" in out else []
    tot = next((x for x in out if x.startswith("TOTALE")), "")

    # --- sezioni
    L = []
    nome_t = roma(inizio).strftime("%Y-%m-%d %H:%M") if inizio else "ora sconosciuta"
    L += [f"# Ricerca {a.titolo} – {nome_t}", "", "## Plugin", f"- versione: {versione}", ""]
    L += ["## Parametri"] + [f"- {k}: {par.get(k, 'non indicato')}" for k in CHIAVI_PARAM] + [""]

    modelli_p = ",".join(sorted(voci[0][4]["mod"])) if voci else "sconosciuto"
    modelli_a = sorted({m for v in voci[1:] for m in v[4]["mod"]})
    skills = {}
    mcp = {}
    for _, _, _, az, _ in voci:
        for r in az:
            if r["nome"] == "Skill":
                skills[r["bers"]] = skills.get(r["bers"], 0) + 1
            elif r["nome"].startswith("mcp__"):
                srv = r["nome"].split("__")[1]
                mcp[srv] = mcp.get(srv, 0) + 1
    L += ["## Modelli, skill e sub-agenti",
          f"- modello principale: {modelli_p or 'sconosciuto'}",
          f"- modelli dei sub-agenti: {', '.join(modelli_a) or ('nessun sub-agente' if len(voci) <= 1 else 'sconosciuti')}",
          f"- skill invocate: {', '.join(f'{k} ×{v}' for k, v in sorted(skills.items())) or 'nessuna registrata'}",
          f"- connettori/plugin usati (chiamate): {', '.join(f'{k} ×{v}' for k, v in sorted(mcp.items())) or 'nessuno'}",
          f"- sub-agenti lanciati: {len(lanciati)}" + ("" if a.sequenziale or lanciati else " (nessuno)") + (" (ricerca sequenziale, senza sub-agenti)" if a.sequenziale else ""), ""]
    for tipo, desc, t in lanciati:
        L.append(f"  - {tipo}: {ridotto(desc, 100)}")
    L += ["", "## Operazioni", tab(["negozio", "via di lettura", "letti", "idonei", "scarti (slim/fibre/polo/taglia/budget/colore/altro)", "pagine", "stop", "chiamate", "tentativi", "crediti Firecrawl (dichiarati / contati)", "costo Apify (USD)", "durata (s)", "errore", "letto (car., stima)", "esito"], ops) if ops else "non disponibile: nessun file contatori", ""]
    if ops:
        L += ["- come leggere i conteggi: gli idonei di questa tabella sono quelli che passano i filtri dello script (tipo, slim, fibre, taglia, budget); gli idonei della sezione Filtri sono dopo anche colore e controllo finale, quindi sono meno. Con stop K la lettura si ferma al limite di idonei: i letti sono meno dei prodotti trovati o scaricati, il resto non è stato letto.", ""]
    if tot:
        L += [f"- {tot}", ""]
    if voci:
        L += [f"- crediti Firecrawl contati dalle trascrizioni: {crediti_tot}" + (f" (dichiarati nei contatori: {dichiarati})" if dichiarati is not None else "") + " (scrape=1, search=2: stima minima)"]
        if dichiarati is not None and dichiarati != crediti_tot:
            L += [f"- ATTENZIONE: crediti dichiarati ({dichiarati}) diversi da quelli contati ({crediti_tot}): valgono i contati"]
        L += [""]
    eur_fc, eur_ap = crediti_tot * a.eur_credito, usd_tot * a.usd_eur
    usd_tk = sum(v[4]["usd"] for v in voci)
    ignoti = sorted({m for v in voci for m in v[4]["senza_tariffa"]})
    L += ["## Costi (stima in euro)",
          f"- Firecrawl: {crediti_tot} crediti × {a.eur_credito:g} € = {eur_fc:.2f} €",
          f"- Apify: {usd_tot:.3f} USD × {a.usd_eur:g} = {eur_ap:.2f} €" + ("" if usd_tot else " (nessun costo registrato: Apify non usato o costo non passato con --costo)"),
          f"- TOTALE: {eur_fc + eur_ap:.2f} € (strumenti a pagamento, token esclusi)",
          (f"- Token Claude: {usd_tk:.2f} USD × {a.usd_eur:g} = {usd_tk * a.usd_eur:.2f} €" if voci else "- Token Claude: non disponibile (trascrizioni assenti)")
          + (f" (minimo: tariffa sconosciuta per {', '.join(ignoti)})" if ignoti else ""),
          f"- TOTALE CON TOKEN: {eur_fc + eur_ap + usd_tk * a.usd_eur:.2f} €",
          "- i token sono valutati alle tariffe API: con un abbonamento Claude non sono una spesa in più, servono a confrontare le ricerche",
          f"- tariffe indicative (non fatture): 1 credito Firecrawl = {a.eur_credito:g} €, 1 USD = {a.usd_eur:g} €; si cambiano con --eur-credito e --usd-eur. Gli altri strumenti non hanno costo per crediti.", ""]
    L += ["## Ripieghi", tab(["negozio", "ordine", "livello/strumento", "esito"], [x for x in rip if x.startswith("|")]) if any(x.startswith("|") for x in rip) else "nessuno", ""]

    cartelle = [x for x in (a.contatori, a.cartella) if x]
    cand = next((c_ for c_ in (leggi_json(os.path.join(d_, "candidati.json")) for d_ in cartelle) if c_), None)
    voti = next((v_ for v_ in (leggi_voti(os.path.join(d_, "voti.jsonl")) for d_ in cartelle) if v_ is not None), None)
    L += ["## Filtri per negozio"] + sezione_filtri(cand) + [""]
    L += ["## Voti"] + sezione_voti(voti, cand) + sezione_copertura(cand, voti, par.get("output") == "grezzo") + [""]

    # --- controlli per negozio scelto
    ctrl = []
    for k, nome_n in NEGOZI.items():
        if k not in scelti:
            continue
        d = dati.get(k)
        chiamate = sum(1 for _, neg, _, az, _ in voci for r in az if r["neg"] == k and r["nome"] not in ("Agent", "Task")) + 0
        durate = [v["dur"] for _, neg, _, _, v in voci[1:] if neg == k and v.get("dur")]
        tempo = f"{sum(durate)} s (trascrizione)" if durate else (f"{d.get('durata')} s (contatori)" if d and d.get("durata", "-") != "-" else "non misurato")
        if d is None:
            nota = ("FALLITO (non \"nessun risultato\"): file contatori assente: lo script non ha scritto in questa cartella o il sub-agente non ha chiuso con i contatori"
                    if chiamate else "file contatori assente e nessuna azione registrata: negozio non lanciato o trascrizione non trovata")
            ctrl.append(f"| {nome_n} | MANCANTE | - | - | {chiamate} | {tempo} | {nota} |")
        else:
            ctrl.append(f"| {nome_n} | presente | {d.get('idonei', '-')} | {d.get('altro', '-')} | {chiamate} | {tempo} | idonei = capi del tipo giusto; i capi di tipo sbagliato sono in scarti `altro`, non negli idonei |")
    L += ["## Controlli per negozio", tab(["negozio", "file contatori", "idonei", "scarti altro (tipo sbagliato e simili)", "azioni nelle trascrizioni", "tempo", "nota"], ctrl) if ctrl else "negozi scelti non indicati", ""]

    # --- azioni
    L += ["## Azioni"]
    if not voci:
        L += ["non disponibile", ""]
    for nome_v, neg, _, az, v in voci:
        L += [f"### {nome_v}" + (f" (negozio {NEGOZI.get(neg, neg)})" if neg != "-" else ""), ""]
        righe = []
        for n, r in enumerate(az, 1):
            t = roma(r["t"]).strftime("%H:%M:%S") if r["t"] else "-"
            righe.append(f"| {n} | {t} | {r['nome']} | {r['bers']} | {'ERRORE: ' if r['err'] and not r['esito'].startswith(('errore', 'ERRORE')) else ''}{r['esito']} |")
        L += [tab(["#", "ora", "strumento", "bersaglio", "esito"], righe), ""]

    # --- consumo
    L += ["## Consumo"]
    if voci:
        righe, T = [], {"i": 0, "o": 0, "cw": 0, "cr": 0}
        for nome_v, neg, _, _, v in voci:
            t = v["tot"]
            T["i"] += t["input_tokens"]; T["o"] += t["output_tokens"]; T["cw"] += t["cache_creation_input_tokens"]; T["cr"] += t["cache_read_input_tokens"]
            righe.append(f"| {nome_v}{' / ' + NEGOZI.get(neg, neg) if neg != '-' else ''} | {t['input_tokens']} | {t['output_tokens']} | {t['cache_creation_input_tokens']} | {t['cache_read_input_tokens']} | {v['n']} | {v['dur']} | {','.join(sorted(v['mod'])) or '-'} | misurato (trascrizione) |")
        righe.append(f"| **TOTALE** | {T['i']} | {T['o']} | {T['cw']} | {T['cr']} | {sum(v[4]['n'] for v in voci)} | - | - | misurato (trascrizione) |")
        L += [tab(["voce", "token in", "token out", "cache scritta", "cache letta", "messaggi", "durata (s)", "modelli", "tipo"], righe)]
    else:
        L += ["non disponibile (trascrizioni assenti)"]
    L += ["", "Limiti: i token sono quelli registrati nelle trascrizioni di Claude Code; non coincidono con l'uso mostrato su claude.ai e non includono il costo delle istruzioni di sistema ripetute dalla piattaforma se non registrato. Confronta ricerche tra loro, non con la pagina di utilizzo.", ""]

    # --- totali
    L += ["## Totali"]
    if a.risultati is not None:
        L.append(f"- risultati mostrati: {a.risultati}")
    if voci and voci[0][4]["dur"]:
        L.append(f"- durata sessione principale (s): {voci[0][4]['dur']}")
    L.append(f"- sub-agenti: {'no (sequenziale)' if a.sequenziale else 'sì' if len(voci) > 1 or lanciati else 'no'}")
    for x in avvisi:
        L.append(f"- avviso: {x}")
    return "\n".join(L) + "\n", inizio


def sezione_autotest(radice=QUI.parent.parent):
    """Lancia l'autotest interno di ogni script del plugin (senza rete) e riassume l'esito: dice se gli script funzionano su questo computer."""
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    totale, falliti = 0, []
    for p in sorted(Path(radice).glob("*/scripts/*.py")):
        try:
            if "def autotest" not in p.read_text(encoding="utf-8"):
                continue
            totale += 1
            r = subprocess.run([sys.executable, str(p), "--autotest" if p.name == "log-ricerca.py" else "autotest"],
                               capture_output=True, text=True, errors="replace", timeout=60, env=env)
            if r.returncode or "autotest ok" not in r.stdout:
                ultima = ((r.stdout + r.stderr).strip().splitlines() or ["nessun messaggio"])[-1]
                falliti.append(f"- FALLITO {p.name}: uscita {r.returncode}, {ridotto(ultima)}")
        except (OSError, subprocess.SubprocessError) as e:
            falliti.append(f"- FALLITO {p.name}: {type(e).__name__}")
    if not totale:
        return ["## Autotest", "non disponibile: nessuno script con autotest", ""]
    return ["## Autotest", f"- esito: {totale - len(falliti)}/{totale} ok"] + falliti + [""]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--titolo", default="")
    ap.add_argument("--da", default="", help="inizio ricerca, ISO 8601 UTC")
    ap.add_argument("--contatori", default="")
    ap.add_argument("--param", action="append", default=[])
    ap.add_argument("--risultati", type=int)
    ap.add_argument("--sequenziale", action="store_true")
    ap.add_argument("--dest", default="")
    ap.add_argument("--cartella", default="", help="cartella dei .jsonl del filtro, se diversa dai contatori")
    ap.add_argument("--usd-eur", type=float, default=USD_EUR)
    ap.add_argument("--eur-credito", type=float, default=EUR_CREDITO)
    ap.add_argument("--dir", default="~/.claude/projects")
    ap.add_argument("--autotest", action="store_true")
    a = ap.parse_args()
    if a.autotest:
        return autotest()
    if not a.titolo:
        ap.error("--titolo obbligatorio")
    try:
        testo, inizio = principale(a)
    except Exception as e:  # il log non deve mai bloccare la ricerca
        print(f"LOG non scritto: {type(e).__name__}: {e}")
        return 2
    testo += "\n" + "\n".join(sezione_autotest())
    titolo = re.sub(r"_+", "_", re.sub(r"[^a-z0-9]+", "_", a.titolo.lower().translate(str.maketrans("àèéìòù", "aeeiou")))).strip("_") or "ricerca"
    nome = f"{roma(inizio or datetime.now(timezone.utc)).strftime('%Y%m%d_%H%M')}_{titolo}.md"
    cartella, ripiego = cartella_destinazione(a.dest)
    for tentativo in range(2):
        try:
            p = scrivi_nuovo(cartella, nome, testo)
            print(f"LOG ripiego: {p} ({ripiego})" if ripiego else f"LOG: {p}")
            return 0
        except OSError as e:
            if tentativo:
                print(f"LOG non scritto: {e}")
                return 2
            cartella, ripiego = Path.home() / "cerca-abbigliamento-log", f"cartella non scrivibile ({e.__class__.__name__})"
    return 2


def autotest():
    import tempfile
    falso = esito_azione({"content": 'File "x.py", line 3\n    print(f"ERRORE: {errore}")\nESITO: {stato}, {len(ok)} risultati'})
    assert falso[0].startswith("ok") and not falso[1]  # righe di traceback o di codice non sono esiti
    vero = esito_azione({"content": "altro\nESITO: ok, 25 risultati, via Apify, 1 chiamata"})
    assert vero[0].startswith("ESITO: ok, 25") and not vero[1]
    # uscita 3 dello script (INCOMPLETI) con ESITO ok: non e' un errore; ESITO errore o FALLITO si'
    assert not esito_azione({"content": "ESITO: ok, 20 risultati, via Apify", "is_error": True})[1]
    assert esito_azione({"content": "ESITO: errore, 0 risultati", "is_error": False})[1]
    assert esito_azione({"content": "ERRORE: Dan John: 403"})[1]
    d = Path(tempfile.mkdtemp())
    prog = d / "proj" / "p"
    (prog / "sess" / "subagents").mkdir(parents=True)
    ts = "2026-12-18T14:30:0%dZ"

    def ev(tipo, n, content, **mm):
        return json.dumps({"type": tipo, "timestamp": ts % n, "message": dict({"role": tipo, "content": content}, **mm)})
    use = lambda i, nome, inp: {"type": "tool_use", "id": i, "name": nome, "input": inp}
    res = lambda i, t, err=False: {"type": "tool_result", "tool_use_id": i, "content": t, "is_error": err}
    u = {"input_tokens": 10, "output_tokens": 5, "cache_creation_input_tokens": 2, "cache_read_input_tokens": 7}
    (prog / "sess.jsonl").write_text("\n".join([
        ev("user", 1, "cerca maglione"),
        ev("assistant", 2, [use("a", "Bash", {"command": "python3 danjohn.py cerca --query x --taglia L --budget 90 --tipo maglione"})], id="m1", model="claude-x", usage=u),
        ev("user", 3, [res("a", "ESITO: ok, 3 risultati, via Jina")]),
        ev("assistant", 3, [use("f", "mcp__x__firecrawl_scrape", {"url": "https://www.zara.com/it/it/maglia-p1.html"})], id="m1b", model="claude-x", usage=u),
        ev("user", 3, [res("f", "ok")]),
        ev("assistant", 4, [use("b", "Skill", {"skill": "cerca-abbigliamento:zara"}), use("c", "Agent", {"subagent_type": "cerca-negozio", "description": "Zara"})], id="m2", model="claude-x", usage=u)]) + "\n")
    (prog / "sess" / "subagents" / "agent-1.jsonl").write_text("\n".join([
        ev("user", 5, "usa la skill zara, taglia M"),
        ev("assistant", 6, [use("d", "WebFetch", {"url": "https://zara.com/it?size=M&price_to=80"})], id="m3", model="claude-haiku-4-5", usage=u),
        ev("user", 7, [res("d", "429 too many", True)])]) + "\n")
    cdir = d / "cont"
    cont = carica("contatori")
    cont.scrivi_file(str(cdir), "danjohn", [("esito", "ok"), ("risultati", "3"), ("idonei", "3"), ("altro", "4"), ("crediti", "0")])
    a = argparse.Namespace(titolo="maglione-blu", cartella="", usd_eur=USD_EUR, eur_credito=EUR_CREDITO, da="2026-12-18T14:30:00Z", contatori=str(cdir), param=["capo=maglione", "negozi=Dan John,Zara,Amazon", "taglia=L", "budget=90"],
                           risultati=3, sequenziale=False, dest="", dir=str(d / "proj"))
    json.dump({"meta": {"negozi": {"danjohn": {"display": "Dan John", "totale": 7, "scartati": 4, "motivi": {"altro": 4}, "esito": "ok"}}, "avvisi": []},
               "candidati": {"DJ01": {"negozio": "Dan John", "titolo": "Polo in lana", "scarti": ["polo"]}, "DJ02": {"negozio": "Dan John", "titolo": "Maglione blu", "prezzo_num": 45.0, "scarti": []},
                          "DJ03": {"negozio": "Dan John", "titolo": "Maglione verde", "scarti": []}}},
              open(cdir / "candidati.json", "w"))
    (cdir / "voti.jsonl").write_text(json.dumps({"id": "DJ02", "negozio": "Dan John", "titolo": "Maglione blu", "qualita": 8.5, "abb": 1, "abbina_a": ["Chino beige", "Camicia bianca"], "tipologia": "serafino", "comp": 0, "dop": -1, "base": 7.5, "totale": 9.5, "bonus": 1, "motivo": "girocollo +1; doppione di Maglione blu, -1", "esito": "mostrato"}) + "\n"
                                     + json.dumps({"id": "ZA03", "negozio": "Zara", "titolo": "Maglia", "base": 6, "esito": "escluso", "motivo_esclusione": "voto base sotto 7"}) + "\n")
    a.cartella, a.usd_eur, a.eur_credito = "", USD_EUR, EUR_CREDITO
    testo, _ = principale(a)
    assert "SENZA ESITO" in testo and "ATTENZIONE: 1 idonei senza esito" in testo and "| Dan John | 2 | 1 | 0 | 1 | DJ03 |" in testo
    assert "crediti Firecrawl contati dalle trascrizioni: 1" in testo and "## Costi (stima in euro)" in testo and "- Firecrawl: 1 crediti" in testo
    assert "0 / contati 0" in testo and "non misurato" in testo
    assert "## Filtri per negozio" in testo and "| DJ01 | Dan John | Polo in lana | polo |" in testo
    assert "| DJ02 | Dan John | Maglione blu | 45 € | serafino | 8.5 | +0 | -1 | 7.5 | +1 | Chino beige, Camicia bianca | +1 | +0 | 9.5 | mostrato |" in testo and "| ZA03 | Zara | Maglia | - | - | - | - | - | 6 |" in testo and "voto base sotto 7" in testo
    # costo dei token: 1 messaggio di sotto-agente con tariffa nota, gli altri con modello sconosciuto
    assert "- Token Claude: 0.00 USD" in testo and "(minimo: tariffa sconosciuta per claude-x)" in testo and "- TOTALE CON TOKEN: 0.00 €" in testo
    tk = carica("token-sessione")
    assert tk.costo_usd("claude-sonnet-5-6", {"input_tokens": 1e6, "output_tokens": 1e6, "cache_creation_input_tokens": 2e6, "cache_read_input_tokens": 1e6,
                                              "cache_creation": {"ephemeral_1h_input_tokens": 1e6}}) == 2 + 10 + 2.5 + 4 + .1
    assert tk.costo_usd("claude-haiku-5-5-20260101", {"input_tokens": 100_001}) == 100_001 * .5 / 1e6 and tk.costo_usd("claude-opus-5-7", {}) is None
    assert "- taglia: L" in testo and "- budget: impostata" in testo and "come leggere i conteggi" in testo
    assert "--budget <impostato>" in testo and "price_to=<impostato>" in testo and "size=<impostato>" in testo
    assert "| Dan John | presente | 3 | 4 |" in testo and "| Amazon | MANCANTE" in testo
    assert "cerca-negozio" in testo and "claude-haiku-4-5" in testo and "TOTALE" in testo and "429" in testo
    if os.environ.get("LOG_STAMPA"):
        print(testo)
    p = scrivi_nuovo(d / "out", "x.md", "a"); q = scrivi_nuovo(d / "out", "x.md", "b")
    assert p.name == "x.md" and q.name == "x_2.md"
    assert "| Dan John | presente | 3 | 4 | 1 |" in testo
    for nome_s, corpo in (("buono", 'print("autotest ok")'), ("rotto", 'raise SystemExit("guasto di prova")')):
        f = d / "finte" / "x" / "scripts" / f"{nome_s}.py"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(f"def autotest():\n    pass\n{corpo}\n", encoding="utf-8")
    sez = "\n".join(sezione_autotest(d / "finte"))
    assert "- esito: 1/2 ok" in sez and "FALLITO rotto.py: uscita 1, guasto di prova" in sez, sez
    print("autotest ok")


if __name__ == "__main__":
    sys.exit(main())
