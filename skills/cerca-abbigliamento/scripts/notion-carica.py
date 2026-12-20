#!/usr/bin/env python3
"""Carica una ricerca su Notion (database "Ricerche" e "Capi"), FUORI da Claude: zero token del modello.
Legge il log .md scritto da log-ricerca.py e, se presenti nella cartella dei contatori, voti.jsonl e candidati.json
(link, foto, composizione, prezzo dei capi). Solo libreria standard.

Uso:
  notion-carica.py --log FILE.md [--contatori CARTELLA] [--budget EURO] [--voto N] [--dry-run] [--forza]
  notion-carica.py autotest

Token: variabile d'ambiente NOTION_TOKEN (integrazione Notion con accesso ai database), oppure il file
~/.config/cerca-abbigliamento/notion-token. Il token non va MAI in chat ne' nel repo e non viene mai stampato.
Senza token lo script salta con un messaggio chiaro e uscita 0: la ricerca non fallisce.
Database (id modificabili con NOTION_DB_RICERCHE, NOTION_DB_CAPI, NOTION_DB_GUARDAROBA).

Cosa scrive: una riga in Ricerche (inizio, fine, versione plugin, budget, negozi, costo, token, voto, scarti per motivo
come conteggio, nota) e una riga in Capi per ogni capo valutato (Mostrato o Escluso) con relazione alla ricerca.
Gli scarti dei filtri restano solo un conteggio. La relazione col Guardaroba si imposta solo se il nome del capo
corrisponde a una riga del database Guardaroba. Nessun dato del guardaroba viene salvato nel repo.
Una ricerca gia' caricata (stesso titolo) non si ricarica, salvo --forza.
Uscita: 0 ok o saltato; 1 errore di rete o di Notion."""
import argparse, json, os, re, sys, time, unicodedata
import urllib.error, urllib.request
from datetime import datetime, timedelta, timezone

DB_RICERCHE = "43c00d03-99d7-8109-909e-d7c11a4975a4"
DB_CAPI = "43c00d03-99d7-815a-bbeb-e0e91636804d"
DB_GUARDAROBA = "43c00d03-99d7-811e-b377-f9193a5557bb"
VERSIONE_API = "2022-06-28"
FILE_TOKEN = "~/.config/cerca-abbigliamento/notion-token"
NEGOZI = ["Zara", "Zalando", "OVS", "Decathlon", "Amazon", "Vinted", "Dan John", "Spada Roma", "Doppelganger"]
MOTIVI = ("slim", "fibre", "polo", "taglia", "budget", "colore", "altro")
TIPOLOGIE = ["Maglione", "Cardigan", "Cardigan a V", "Serafino", "Trecce", "Coste", "Camicia", "Polo", "T-shirt", "Pantalone", "Jeans", "Giacca", "Altro"]


def norm(s):
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "", s)


def negozio(nome):
    n = norm(nome)
    for x in NEGOZI:
        if norm(x) == n:
            return x
    return None


# ----------------------------------------------------------------------- lettura del log
def tabelle(testo, titolo):
    """Righe (dict intestazione->valore) della prima tabella markdown sotto '## titolo'."""
    m = re.search(r"^## " + re.escape(titolo) + r".*?$(.*?)(?=^## |\Z)", testo, re.M | re.S)
    if not m:
        return []
    righe = [r.strip() for r in m.group(1).splitlines() if r.strip().startswith("|")]
    if len(righe) < 2:
        return []
    celle = lambda r: [c.strip() for c in r.strip().strip("|").split("|")]
    intest = celle(righe[0])
    out = []
    for r in righe[2:]:
        c = celle(r)
        if len(c) == len(intest):
            out.append(dict(zip(intest, c)))
    return out


def col(riga, prefisso, default=None):
    for k, v in riga.items():
        if k.lower().startswith(prefisso.lower()):
            return v
    return default


def num(x):
    try:
        return float(str(x).replace(",", ".").replace("+", "").strip())
    except ValueError:
        return None


def leggi_log(testo):
    r = {}
    m = re.match(r"# Ricerca (.+)", testo)
    r["titolo"] = m.group(1).strip() if m else "ricerca"
    m = re.search(r"(\d{4}-\d\d-\d\d) (\d\d:\d\d)", r["titolo"])
    r["inizio"] = None
    if m:
        dt = datetime.fromisoformat(f"{m.group(1)}T{m.group(2)}:00")
        try:
            from zoneinfo import ZoneInfo
            dt = dt.replace(tzinfo=ZoneInfo("Europe/Rome"))
        except Exception:
            dt = dt.replace(tzinfo=timezone(timedelta(hours=1)))
        r["inizio"] = dt
    m = re.search(r"- versione: (\S+)", testo)
    r["versione"] = m.group(1) if m else None
    m = re.search(r"^- negozi: (.+)$", testo, re.M)
    r["negozi"] = [n for n in (negozio(x) for x in (m.group(1).split(",") if m else [])) if n]
    m = re.search(r"durata sessione principale \(s\): (\d+)", testo)
    r["durata_s"] = int(m.group(1)) if m else None
    m = re.search(r"^- TOTALE: ([\d.,]+) €", testo, re.M)
    r["costo"] = num(m.group(1)) if m else None
    # token: riga TOTALE della tabella Consumo
    r["token"] = None
    for riga in tabelle(testo, "Consumo"):
        if "TOTALE" in riga.get("voce", ""):
            v = [num(col(riga, p)) for p in ("token in", "token out", "cache scritta", "cache letta")]
            if all(x is not None for x in v):
                r["token"] = dict(totale=sum(v), dettaglio=v)
    # scarti per motivo e negozi con problemi
    scarti, problemi = dict.fromkeys(MOTIVI, 0), []
    for riga in tabelle(testo, "Operazioni"):
        parti = (col(riga, "scarti", "") or "").split("/")
        if len(parti) == len(MOTIVI):
            for k, p in zip(MOTIVI, parti):
                scarti[k] += int(num(p) or 0)
        esito = (col(riga, "esito", "") or "").lower()
        if esito and esito not in ("ok", "nessun risultato"):
            problemi.append(f"{riga.get('negozio', '?')}: {esito}")
    r["scarti"], r["problemi"] = scarti, problemi
    # voti dal log (ripiego se manca voti.jsonl)
    voti = []
    for riga in tabelle(testo, "Voti"):
        motivo = col(riga, "motivo", "")
        esito = col(riga, "esito", "")
        v = dict(id=riga.get("id"), negozio=riga.get("negozio"), titolo=riga.get("titolo"), base=num(riga.get("voto base")),
                 bonus=num(riga.get("bonus")) or 0.0, malus=num(riga.get("malus")) or 0.0, esito=esito)
        v["motivo_esclusione" if esito == "escluso" else "motivo"] = motivo
        voti.append(v)
    r["voti"] = voti
    return r


def leggi_jsonl(percorso):
    out = []
    try:
        for riga in open(percorso, encoding="utf-8"):
            try:
                x = json.loads(riga)
            except ValueError:
                continue
            if isinstance(x, dict):
                out.append(x)
    except OSError:
        return None
    return out


def leggi_candidati(cartella):
    try:
        return json.load(open(os.path.join(cartella, "candidati.json"), encoding="utf-8")).get("candidati", {})
    except (OSError, ValueError, AttributeError):
        return {}


# ----------------------------------------------------------------------- proprieta' Notion
def testo(s, n=2000):
    s = str(s)
    return [{"text": {"content": s[: n - 1] + "…" if len(s) > n else s}}]


P_TITOLO = lambda s: {"title": testo(s)}
P_TESTO = lambda s: {"rich_text": testo(s)}
P_NUM = lambda x: {"number": x}
P_SEL = lambda s: {"select": {"name": s}}
P_MULTI = lambda L: {"multi_select": [{"name": x} for x in L]}
P_DATA = lambda s: {"date": {"start": s}}
P_URL = lambda s: {"url": s}
P_REL = lambda ids: {"relation": [{"id": i} for i in ids]}
P_CHECK = lambda b: {"checkbox": bool(b)}


def tipologia(titolo, motivo=""):
    for t in (norm(titolo), norm(motivo)):
        if "serafino" in t:
            return "Serafino"
        if "trecce" in t or "intreccia" in t:
            return "Trecce"
        if "cardigan" in t:
            return "Cardigan a V" if re.search(r"scollo a v|collo a v|v neck|vneck", str(titolo).lower()) or "cardiganav" in t else "Cardigan"
        if re.search(r"coste|costine|ribbed", t):
            return "Coste"
    t = norm(titolo)
    for chiave, nome in (("polo", "Polo"), ("tshirt", "T-shirt"), ("maglietta", "T-shirt"), ("camicia", "Camicia"), ("jeans", "Jeans"),
                         ("pantalon", "Pantalone"), ("giacca", "Giacca"), ("maglion", "Maglione"), ("pullover", "Maglione"), ("maglia", "Maglione")):
        if chiave in t:
            return nome
    return "Altro"


def proprieta_ricerca(r, a, nome_file):
    p = {"Ricerca": P_TITOLO(r["titolo"])}
    if r["inizio"]:
        p["Inizio"] = P_DATA(r["inizio"].isoformat())
        if r["durata_s"] is not None:
            p["Fine"] = P_DATA((r["inizio"] + timedelta(seconds=r["durata_s"])).isoformat())
    if r["versione"]:
        p["Versione plugin"] = P_TESTO(r["versione"])
    if a.budget is not None:
        p["Budget (€)"] = P_NUM(a.budget)
    if r["negozi"]:
        p["Negozi scelti"] = P_MULTI(r["negozi"])
    if r["costo"] is not None:
        p["Costo (€)"] = P_NUM(r["costo"])
    if r["token"]:
        p["Token"] = P_NUM(r["token"]["totale"])
    if a.voto is not None:
        p["Voto ricerca"] = P_NUM(a.voto)
    sc = ", ".join(f"{k} {v}" for k, v in r["scarti"].items() if v)
    p["Scarti per motivo"] = P_TESTO(sc or "nessuno")
    mostrati = sum(1 for v in r["voti"] if v.get("esito") == "mostrato")
    esclusi = sum(1 for v in r["voti"] if v.get("esito") == "escluso")
    note = [f"Capi mostrati {mostrati}, esclusi {esclusi}; scartati dai filtri {sum(r['scarti'].values())} (solo conteggio).",
            f"Log: {nome_file}"]
    if r["problemi"]:
        note.append("Negozi con problemi: " + "; ".join(r["problemi"]) + ".")
    if r["token"]:
        d = r["token"]["dettaglio"]
        note.append(f"Token: in {d[0]:.0f}, out {d[1]:.0f}, cache scritta {d[2]:.0f}, cache letta {d[3]:.0f}.")
    p["Note"] = P_TESTO(" ".join(note))
    return p


def proprieta_capo(v, c, guardaroba, rel_ricerca):
    """v = riga di voti, c = candidato di candidati.json (o {})."""
    titolo = c.get("titolo") or v.get("titolo") or "capo"
    motivo = v.get("motivo_esclusione") if v.get("esito") == "escluso" else v.get("motivo")
    p = {"Capo": P_TITOLO(titolo), "Stato": P_SEL("Escluso" if v.get("esito") == "escluso" else "Mostrato"),
         "Tipologia": P_SEL(tipologia(titolo, motivo or ""))}
    n = negozio(v.get("negozio") or c.get("negozio") or "")
    if n:
        p["Negozio"] = P_SEL(n)
    for chiave, campo in (("base", "Voto base"), ("bonus", "Bonus"), ("malus", "Malus")):
        x = num(v.get(chiave))
        if x is not None:
            p[campo] = P_NUM(x)
    if motivo:
        p["Dettaglio esito"] = P_TESTO(motivo)
    if c.get("link"):
        p["Link prodotto"] = P_URL(c["link"])
    foto = c.get("immagine")
    if isinstance(foto, str) and foto.startswith("http"):
        p["Foto (URL)"] = P_URL(foto)
    if c.get("composizione"):
        p["Composizione"] = P_TESTO(c["composizione"])
    pr = num(c.get("prezzo_num") if c.get("prezzo_num") is not None else c.get("prezzo"))
    if pr is not None:
        p["Prezzo (€)"] = P_NUM(pr)
    if isinstance(c.get("taglia"), str) and c["taglia"].strip():
        p["Taglie"] = P_TESTO(c["taglia"])
    if v.get("effetto"):
        p["Effetto sulla mia immagine"] = P_TESTO(v["effetto"])
    if v.get("rischi"):
        p["Dettagli tecnici o rischi"] = P_TESTO(v["rischi"])
    if rel_ricerca:
        p["Ricerca"] = P_REL([rel_ricerca])
    # abbinamenti: testo con link dei prodotti; relazione col guardaroba solo se il nome corrisponde a una riga
    testi = []
    for x in v.get("abbinamenti", []) or []:
        testi.append(str(x))
    if testi:
        p["Abbinamenti (link prodotti)"] = P_TESTO("\n".join(testi))
    ids, non_trovati = [], []
    for nome in v.get("abbina_a", []) or []:
        pid = guardaroba.get(norm(nome))
        (ids if pid else non_trovati).append(pid or nome)
    if ids:
        p["Abbinamenti (guardaroba)"] = P_REL(ids)
    if non_trovati:
        extra = "Abbinato a (non in Guardaroba): " + ", ".join(non_trovati)
        p["Abbinamenti (link prodotti)"] = P_TESTO(("\n".join(testi) + "\n" if testi else "") + extra)
    simile = v.get("simile_a")
    if not simile:
        m = re.search(r"simile a (\w+)", motivo or "")
        simile = m.group(1) if m else None
    if simile and guardaroba.get(norm(simile)):
        p["Capo simile in guardaroba"] = P_REL([guardaroba[norm(simile)]])
    return p


# ----------------------------------------------------------------------- rete
class Notion:
    def __init__(self, token, pausa=0.35):
        self.token, self.pausa = token, pausa

    def chiama(self, metodo, percorso, corpo=None):
        for tentativo in range(5):
            req = urllib.request.Request("https://api.notion.com/v1" + percorso, method=metodo,
                                         data=json.dumps(corpo).encode() if corpo is not None else None,
                                         headers={"Authorization": f"Bearer {self.token}", "Notion-Version": VERSIONE_API,
                                                  "Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:
                    out = json.loads(resp.read().decode())
                time.sleep(self.pausa)
                return out
            except urllib.error.HTTPError as e:
                dettaglio = e.read().decode(errors="replace")[:300]
                if e.code == 429 and tentativo < 4:
                    time.sleep(float(e.headers.get("Retry-After", "2")) + 0.5)
                    continue
                raise ErroreNotion(e.code, dettaglio)
            except urllib.error.URLError as e:
                if tentativo < 4:
                    time.sleep(2)
                    continue
                raise ErroreNotion(0, str(e.reason))


class ErroreNotion(Exception):
    def __init__(self, codice, dettaglio):
        super().__init__(f"Notion {codice}: {dettaglio}")
        self.codice = codice


def crea_pagina(n, db, props, riprova_senza=()):
    """Crea la pagina; se Notion rifiuta (400) una proprieta' facoltativa (es. URL non valido) la toglie e riprova."""
    try:
        return n.chiama("POST", "/pages", {"parent": {"database_id": db}, "properties": props})["id"]
    except ErroreNotion as e:
        togliere = [k for k in riprova_senza if k in props]
        if e.codice == 400 and togliere:
            ridotte = {k: v for k, v in props.items() if k not in togliere}
            return n.chiama("POST", "/pages", {"parent": {"database_id": db}, "properties": ridotte})["id"]
        raise


def nomi_guardaroba(n, db):
    """{nome normalizzato: id pagina} dal database Guardaroba (solo i titoli, letti a runtime)."""
    schema = n.chiama("GET", f"/databases/{db}")
    titolo = next((k for k, v in schema.get("properties", {}).items() if v.get("type") == "title"), None)
    out, cursore = {}, None
    while titolo:
        corpo = {"page_size": 100}
        if cursore:
            corpo["start_cursor"] = cursore
        ris = n.chiama("POST", f"/databases/{db}/query", corpo)
        for pg in ris.get("results", []):
            nome = "".join(t.get("plain_text", "") for t in pg["properties"][titolo].get("title", []))
            if nome:
                out[norm(nome)] = pg["id"]
        if not ris.get("has_more"):
            break
        cursore = ris.get("next_cursor")
    return out


def gia_caricata(n, db, titolo):
    ris = n.chiama("POST", f"/databases/{db}/query", {"filter": {"property": "Ricerca", "title": {"equals": titolo}}, "page_size": 1})
    return bool(ris.get("results"))


# ----------------------------------------------------------------------- principale
def prepara(a):
    testo_log = open(os.path.expanduser(a.log), encoding="utf-8").read()
    r = leggi_log(testo_log)
    cand, voti = {}, None
    if a.contatori:
        cand = leggi_candidati(os.path.expanduser(a.contatori))
        voti = leggi_jsonl(os.path.join(os.path.expanduser(a.contatori), "voti.jsonl"))
    if voti is None:
        voti = r["voti"]
    r["voti"] = [v for v in voti if v.get("esito") in ("mostrato", "escluso")]
    return r, cand


def token_notion():
    t = os.environ.get("NOTION_TOKEN", "").strip()
    if not t:
        try:
            t = open(os.path.expanduser(FILE_TOKEN), encoding="utf-8").read().strip()
        except OSError:
            t = ""
    return t


def esegui(a, rete=None):
    if not os.path.isfile(os.path.expanduser(a.log)):
        print(f"Notion: log non trovato: {a.log}")
        return 1
    r, cand = prepara(a)
    nome_file = os.path.basename(a.log)
    p_ric = proprieta_ricerca(r, a, nome_file)
    if a.link_log:
        p_ric["Link log OneDrive"] = P_URL(a.link_log)
    elif a.log.startswith("/") or a.log.startswith("~"):
        p_ric["Link log OneDrive"] = P_URL("file://" + urllib.request.pathname2url(os.path.abspath(os.path.expanduser(a.log))))
    if a.dry_run:
        print("Notion DRY-RUN: nessuna chiamata di rete.")
        print("RICERCA", json.dumps(p_ric, ensure_ascii=False))
        for v in r["voti"]:
            print("CAPO", json.dumps(proprieta_capo(v, cand.get(v.get("id"), {}), {}, "<id ricerca>"), ensure_ascii=False))
        print(f"Notion DRY-RUN: 1 ricerca, {len(r['voti'])} capi (relazioni Guardaroba non risolte in dry-run).")
        return 0
    token = token_notion()
    if not token:
        print(f"Notion: saltato (NOTION_TOKEN non impostato e {FILE_TOKEN} assente). La ricerca non e' toccata.")
        return 0
    n = rete or Notion(token)
    db_r, db_c, db_g = (os.environ.get(k, d) for k, d in (("NOTION_DB_RICERCHE", DB_RICERCHE), ("NOTION_DB_CAPI", DB_CAPI), ("NOTION_DB_GUARDAROBA", DB_GUARDAROBA)))
    try:
        if not a.forza and gia_caricata(n, db_r, r["titolo"]):
            print(f"Notion: ricerca gia' caricata ({r['titolo']}), niente da fare (--forza per ricaricare).")
            return 0
        try:
            guardaroba = nomi_guardaroba(n, db_g)
        except ErroreNotion as e:
            guardaroba = {}
            print(f"Notion: Guardaroba non letto ({e}); relazioni col guardaroba saltate.")
        id_r = crea_pagina(n, db_r, p_ric, riprova_senza=("Link log OneDrive",))
        fatti = 0
        for v in r["voti"]:
            crea_pagina(n, db_c, proprieta_capo(v, cand.get(v.get("id"), {}), guardaroba, id_r), riprova_senza=("Link prodotto", "Foto (URL)"))
            fatti += 1
    except ErroreNotion as e:
        print(f"Notion: errore ({e}). Ricerca e log non toccati.")
        return 1
    print(f"Notion: caricata 1 ricerca e {fatti} capi.")
    return 0


def autotest():
    log = """# Ricerca maglione – 2026-12-19 21:42

## Plugin
- versione: 0.35.0

## Parametri
- negozi: Zara, Spada Roma, Amazon, Vinted

## Operazioni
| negozio | via di lettura | letti | idonei | scarti (slim/fibre/polo/taglia/budget/colore/altro) | esito |
|---|---|---|---|---|---|
| amazon | x | 14 | 3 | 5/3/0/0/1/4/6 | ok |
| zara | y | 18 | 9 | 0/3/0/0/0/0/7 | parziale |

## Costi (stima in euro)
- Firecrawl: 1 crediti × 0.0045 € = 0.00 €
- TOTALE: 0.03 €

## Voti
| id | negozio | titolo | voto base | bonus | malus | totale | esito | motivo (bonus/malus o esclusione) |
|---|---|---|---|---|---|---|---|---|
| ZA08 | Zara | MAGLIA COLLO A SERAFINO 100% LANA | 9 | +2.5 | +0 | 11.5 | mostrato | serafino +1,5 |
| SP04 | Spada Roma | Maglia scollo a V | 8 | +1.5 | -0.5 | 9 | mostrato | simile a MaglioneMarrone -0,5 |
| AM01 | amazon | Cardigan in Maglia | 5 | +0 | +0 | 5 | escluso | Prime non verificato |

## Consumo
| voce | token in | token out | cache scritta | cache letta | messaggi |
|---|---|---|---|---|---|
| principale | 38 | 25703 | 114536 | 4642580 | 19 |
| **TOTALE** | 102 | 80691 | 566953 | 7762170 | 51 |

## Totali
- durata sessione principale (s): 521
"""
    r = leggi_log(log)
    assert r["versione"] == "0.35.0" and r["negozi"] == ["Zara", "Spada Roma", "Amazon", "Vinted"] and r["costo"] == 0.03
    assert r["inizio"].isoformat().startswith("2026-12-19T21:42") and r["durata_s"] == 521
    assert r["token"]["totale"] == 102 + 80691 + 566953 + 7762170
    assert r["scarti"]["fibre"] == 6 and r["scarti"]["altro"] == 13 and r["problemi"] == ["zara: parziale"]
    assert [v["id"] for v in r["voti"]] == ["ZA08", "SP04", "AM01"] and r["voti"][1]["malus"] == -0.5
    assert tipologia("MAGLIA COLLO A SERAFINO 100% LANA") == "Serafino" and tipologia("Cardigan scollo a V") == "Cardigan a V"
    assert tipologia("Pullover cotone") == "Maglione" and tipologia("Maglia struttura trecce") == "Trecce" and tipologia("Scarpe") == "Altro"
    a = argparse.Namespace(budget=100.0, voto=None, link_log=None, log="x.md")
    p = proprieta_ricerca(r, a, "x.md")
    assert p["Budget (€)"]["number"] == 100.0 and p["Negozi scelti"]["multi_select"][1]["name"] == "Spada Roma" and "Voto ricerca" not in p
    assert p["Inizio"]["date"]["start"].startswith("2026-12-19T21:42") and "Fine" in p
    c = dict(titolo="Maglia serafino", link="https://z/1", immagine="https://z/1.jpg", composizione="100% lana", prezzo_num=39.9, taglia="L disponibile")
    cp = proprieta_capo(r["voti"][1], c, {norm("MaglioneMarrone"): "gid1"}, "rid")
    assert cp["Capo simile in guardaroba"]["relation"][0]["id"] == "gid1" and cp["Ricerca"]["relation"][0]["id"] == "rid"
    assert cp["Prezzo (€)"]["number"] == 39.9 and cp["Link prodotto"]["url"] == "https://z/1" and cp["Malus"]["number"] == -0.5
    assert "Capo simile in guardaroba" not in proprieta_capo(r["voti"][1], {}, {}, None)
    ab = proprieta_capo(dict(r["voti"][0], abbina_a=["Pantalone Blu", "Boh"], abbinamenti=["https://z/2"]), {}, {norm("Pantalone Blu"): "g2"}, None)
    assert ab["Abbinamenti (guardaroba)"]["relation"][0]["id"] == "g2" and "Boh" in ab["Abbinamenti (link prodotti)"]["rich_text"][0]["text"]["content"]

    # simulazione completa con rete finta
    class Finta:
        def __init__(s):
            s.chiamate, s.rifiuta_url = [], True
        def chiama(s, metodo, percorso, corpo=None):
            s.chiamate.append((metodo, percorso, corpo))
            if percorso.startswith("/databases/") and metodo == "GET":
                return {"properties": {"Nome": {"type": "title"}}}
            if percorso.endswith("/query") and corpo and "filter" in corpo:
                return {"results": []}
            if percorso.endswith("/query"):
                return {"results": [{"id": "gid1", "properties": {"Nome": {"title": [{"plain_text": "MaglioneMarrone"}]}}}], "has_more": False}
            if corpo and "Link log OneDrive" in corpo["properties"] and s.rifiuta_url:
                raise ErroreNotion(400, "url non valido")
            return {"id": f"p{len(s.chiamate)}"}
    import tempfile
    d = tempfile.mkdtemp()
    f = os.path.join(d, "20261219_2142_maglione.md")
    open(f, "w", encoding="utf-8").write(log)
    a2 = argparse.Namespace(log=f, contatori=None, budget=None, voto=None, dry_run=False, forza=False, link_log=None)
    os.environ["NOTION_TOKEN"] = "finto"
    fin = Finta()
    assert esegui(a2, fin) == 0
    pagine = [x for x in fin.chiamate if x[1] == "/pages"]
    assert len(pagine) == 5  # ricerca (rifiutata e riprovata senza URL) + 3 capi
    assert sum(1 for x in pagine if x[2]["parent"]["database_id"] == DB_CAPI) == 3
    assert all("Link log OneDrive" not in x[2]["properties"] for x in pagine[1:2])
    # senza token: salta senza errore
    del os.environ["NOTION_TOKEN"]
    FILE = globals()["FILE_TOKEN"]
    globals()["FILE_TOKEN"] = "/nonesiste/token"
    assert esegui(a2, fin) == 0
    globals()["FILE_TOKEN"] = FILE
    # dry-run: nessuna rete
    a2.dry_run = True
    assert esegui(a2, None) == 0
    print("autotest ok")


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "autotest":
        autotest()
        return 0
    ap = argparse.ArgumentParser(description="Carica una ricerca su Notion (Ricerche e Capi).")
    ap.add_argument("--log", required=True, help="file .md scritto da log-ricerca.py")
    ap.add_argument("--contatori", help="cartella con voti.jsonl e candidati.json (link, foto, composizione, prezzo)")
    ap.add_argument("--budget", type=float, help="budget in euro (valore dell'utente: va solo nel suo Notion)")
    ap.add_argument("--voto", type=float, help="voto della ricerca, se l'utente lo ha dato")
    ap.add_argument("--link-log", help="URL del log (https) se esiste; altrimenti si usa il percorso del file")
    ap.add_argument("--dry-run", action="store_true", help="mostra cosa scriverebbe, senza rete e senza token")
    ap.add_argument("--forza", action="store_true", help="ricarica anche se la ricerca e' gia' su Notion")
    return esegui(ap.parse_args())


if __name__ == "__main__":
    sys.exit(main())
