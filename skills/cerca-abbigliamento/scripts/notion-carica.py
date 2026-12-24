#!/usr/bin/env python3
"""Carica una ricerca su Notion (database "Ricerche" e "Capi"), FUORI da Claude: zero token del modello.
Legge il log .md scritto da log-ricerca.py e, se presenti nella cartella dei contatori, voti.jsonl e candidati.json
(link, foto, composizione, prezzo dei capi). Solo libreria standard.

Uso:
  notion-carica.py --log FILE.md [--contatori CARTELLA] [--budget EURO] [--voto N] [--senza-log] [--dry-run] [--forza]
  notion-carica.py autotest

Token: variabile d'ambiente NOTION_TOKEN (integrazione Notion con accesso ai database), oppure il file
~/.config/cerca-abbigliamento/notion-token. Il token non va MAI in chat ne' nel repo e non viene mai stampato.
Senza token lo script salta con un messaggio chiaro e uscita 0: la ricerca non fallisce.
Database (id modificabili con NOTION_DB_RICERCHE, NOTION_DB_CAPI, NOTION_DB_GUARDAROBA).

Foto: per ogni capo scarica l'immagine con una normale richiesta HTTP (se manca l'URL, legge og:image dalla pagina prodotto),
la ridimensiona a max 1200 px (con Pillow, se installato), la carica come file Notion nella proprieta' Foto e come copertina.
Se il download fallisce (403, anti-robot, timeout) il capo resta senza foto e la ricerca NON fallisce: nessun blocco viene aggirato.
Link log: la proprieta' "Link log OneDrive" si riempie da sola col percorso del log (file://) e il percorso completo e' anche nella Nota.
Riserva: se manca il token o Notion non risponde, stampa "NOTION NON CARICATO: ..." e copia voti.jsonl e candidati.json accanto al log
(restano su OneDrive); uscita 0 se saltato per token mancante, 1 se errore.

Cosa scrive: una riga in Ricerche (inizio, fine, versione plugin, budget, negozi, costo, token, voto, scarti per motivo
come conteggio, nota) e una riga in Capi per ogni capo valutato (Mostrato o Escluso) con relazione alla ricerca.
Gli scarti dei filtri restano solo un conteggio. La relazione col Guardaroba si imposta solo se il nome del capo
corrisponde a una riga del database Guardaroba. Nessun dato del guardaroba viene salvato nel repo.
Una ricerca gia' caricata (stesso titolo) non si ricarica, salvo --forza.
Uscita: 0 ok o saltato; 1 errore di rete o di Notion."""
import argparse, contextlib, io, json, os, re, shutil, sys, time, unicodedata, uuid
import urllib.error, urllib.request
from datetime import datetime, timedelta, timezone

DB_RICERCHE = "43c00d03-99d7-8109-909e-d7c11a4975a4"
DB_CAPI = "43c00d03-99d7-815a-bbeb-e0e91636804d"
DB_GUARDAROBA = "43c00d03-99d7-811e-b377-f9193a5557bb"
VERSIONE_API = "2022-06-28"
FILE_TOKEN = "~/.config/cerca-abbigliamento/notion-token"
NEGOZI = ["Zara", "Zalando", "OVS", "Decathlon", "Amazon", "Vinted", "Dan John", "Jack & Jones", "Spada Roma", "Doppelganger"]
MOTIVI = ("slim", "fibre", "polo", "taglia", "budget", "colore", "altro")
TIPOLOGIE = ["Maglione", "Cardigan", "Cardigan a V", "Serafino", "Trecce", "Coste", "Camicia", "Polo", "T-shirt", "Pantalone", "Jeans", "Giacca", "Altro"]


def norm(s):
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\.(jpe?g|png|webp|heic)\s*$", "", s)  # nome file della foto = titolo Notion senza estensione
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


def fmt(x):
    return ("%g" % round(x, 2)).replace(".", ",")


CONDIZIONI = ("Nuovo con cartellino", "Nuovo senza cartellino", "Ottime", "Buone", "Soddisfacenti")


def condizioni(c, titolo):
    """Stato dell'annuncio Vinted: campo `stato` del candidato, altrimenti il suffisso "[...]" del titolo."""
    m = re.search(r"\[([^\]]+)\]\s*$", titolo)
    for x in (c.get("stato"), m.group(1) if m else None):
        for k in CONDIZIONI:
            if str(x or "").strip().lower() == k.lower():
                return k
    return None


def riga_voti(v):
    """Prima riga di 'Dettaglio esito': solo i numeri che lo script ha calcolato (abb, dop, comp, bonus, totale) e
    le etichette scritte dal modello (bonus_voce). Voci a 0 omesse; senza dati niente riga."""
    if v.get("esito") == "escluso" or v.get("totale") is None:
        return ""
    pos, neg = [], []
    b = num(v.get("bonus")) or 0
    if b:
        pos.append(("Bonus " + str(v["bonus_voce"]).strip() + " " if v.get("bonus_voce") else "Bonus ") + f"+{fmt(b)}")
    a = num(v.get("abb")) or 0
    if a:
        pos.append(f"abbinamento +{fmt(a)}")
    for k, nome in (("dop", "doppione"), ("comp", "complementarietà")):
        x = num(v.get(k)) or 0
        if x:
            neg.append(f"{fmt(x)} {nome}")
    parti = []
    if pos:
        parti.append(", ".join(pos) + ".")
    if neg:
        parti.append("Malus " + ", ".join(neg) + ".")
    parti.append(f"Totale {fmt(num(v['totale']))}.")
    return " ".join(parti)


def stato_guardaroba(v):
    """'Assente nel guardaroba' / 'Doppione nel guardaroba' / 'Simile a X nel guardaroba', col fatto (guardaroba_nota) se c'e'.
    Solo se il capo e' stato confrontato (abb, simile_a o presente compilati): senza dati niente."""
    if v.get("esito") == "escluso" or not (v.get("abb") is not None or v.get("simile_a") or v.get("presente") is not None):
        return ""
    if v.get("presente") is True:
        t = "Doppione nel guardaroba" + (f" ({v['simile_a']})" if v.get("simile_a") else "")
    elif v.get("simile_a"):
        t = f"Simile a {v['simile_a']} nel guardaroba"
    else:
        t = "Assente nel guardaroba"
    return t + (f". {str(v['guardaroba_nota']).strip()}" if v.get("guardaroba_nota") else ".")


def proprieta_capo(v, c, guardaroba, rel_ricerca):
    """v = riga di voti, c = candidato di candidati.json (o {})."""
    titolo = c.get("titolo") or v.get("titolo") or "capo"
    motivo = v.get("motivo_esclusione") if v.get("esito") == "escluso" else v.get("motivo")
    p = {"Capo": P_TITOLO(titolo), "Stato": P_SEL("Escluso" if v.get("esito") == "escluso" else "Mostrato"),
         "Tipologia": P_SEL(tipologia(titolo, motivo or ""))}
    n = negozio(v.get("negozio") or c.get("negozio") or "")
    if n:
        p["Negozio"] = P_SEL(n)
    if n == "Vinted" and condizioni(c, titolo):
        p["Condizioni"] = P_SEL(condizioni(c, titolo))
    for chiave, campo in (("base", "Voto base"), ("bonus", "Bonus"), ("malus", "Malus")):
        x = num(v.get(chiave))
        if x is not None:
            p[campo] = P_NUM(x)
    consiglio = f"Consiglio acquisto al {fmt(num(v['consiglio']))}%" if v.get("esito") != "escluso" and num(v.get("consiglio")) is not None else ""
    verificato = f"Dato verificato: {v['dato_verificato']}" if v.get("dato_verificato") else ""
    blocchi = [x for x in (riga_voti(v), consiglio or motivo, stato_guardaroba(v), verificato) if x]
    if blocchi:
        p["Dettaglio esito"] = P_TESTO("\n\n".join(blocchi))
    if v.get("opportunita"):  # etichetta gialla: sotto soglia solo per dati mancanti
        p["Opportunità"] = P_SEL("Opportunità")
        p["Da chiedere"] = P_TESTO("Manca: " + ", ".join(v.get("dati_mancanti") or []) + ". " + str(v.get("chiedi") or ""))
    if v.get("colore_foto") and not v.get("colore"):
        p["Colore"] = P_TESTO("Dalla foto: " + str(v["colore_foto"]))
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
    taglie = v.get("taglie") or c.get("taglia")
    if isinstance(taglie, list):
        taglie = ", ".join(str(x) for x in taglie)
    if isinstance(taglie, str) and taglie.strip():
        p["Taglie"] = P_TESTO(taglie)
    for chiave, campo in (("fit", "Fit"), ("colore", "Colore"), ("contesto", "Contesto")):
        voto = num(v.get(chiave + "_voto"))
        if v.get(chiave) or voto is not None:
            # il voto (0-10) precede il testo: "8 | regular fit"; le proprieta' restano testo
            p[campo] = P_TESTO((fmt(voto) + " | " if voto is not None else "") + str(v.get(chiave) or ""))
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
    nota_ab = ("\n\n" + str(v["abbinamenti_nota"]).strip()) if testi and v.get("abbinamenti_nota") else ""  # dopo una riga vuota
    if testi:
        p["Abbinamenti (link prodotti)"] = P_TESTO("\n".join(testi) + nota_ab)
    ids, non_trovati = [], []
    for nome in v.get("abbina_a", []) or []:
        pid = guardaroba.get(norm(nome))
        (ids if pid else non_trovati).append(pid or nome)
    if ids:
        p["Abbinamenti (guardaroba)"] = P_REL(ids)
    if non_trovati:
        extra = "Abbinato a (non in Guardaroba): " + ", ".join(non_trovati)
        p["Abbinamenti (link prodotti)"] = P_TESTO(("\n".join(testi) + "\n" if testi else "") + extra + nota_ab)
    simile = v.get("simile_a")
    if not simile:
        m = re.search(r"simile a (\w+)", motivo or "")
        simile = m.group(1) if m else None
    if simile and guardaroba.get(norm(simile)):
        p["Capo simile in guardaroba"] = P_REL([guardaroba[norm(simile)]])
    if v.get("presente") is not None or simile:
        p["Presente nel guardaroba"] = P_CHECK(v["presente"] if v.get("presente") is not None else True)
    return p


# ----------------------------------------------------------------------- stesso prodotto, stesso voto
# Ultima versione che ha cambiato il calcolo del voto (colore dalle foto): da alzare quando il calcolo cambia di nuovo.
VOTO_DA = (0, 48, 0)


def versione(s):
    m = re.match(r"v?(\d+)\.(\d+)\.(\d+)", str(s or ""))
    return tuple(int(x) for x in m.groups()) if m else (0, 0, 0)


def piano(prop):
    return "".join(x.get("plain_text") or x.get("text", {}).get("content", "") for x in (prop or {}).get("rich_text") or (prop or {}).get("title") or [])


def scegli_voto(nuovo, nuovo_verificato, vecchie):
    """vecchie = [(voto, stessi_strumenti, dettaglio)]. Ordine: decisione dell'utente; voto abbassato da un dato
    verificato in piu'; il migliore. Le schede calcolate con strumenti vecchi non contano: vale il voto nuovo."""
    for voto, _, d in vecchie:
        if "decisione dell'utente" in d:
            return voto
    if nuovo_verificato:
        return nuovo
    pari = [(v, d) for v, ok, d in vecchie if ok]
    bassi = [v for v, d in pari if "Dato verificato:" in d]
    return min(bassi) if bassi else max([nuovo] + [v for v, _ in pari])


def allinea(n, db, props, ricerche):
    """Cerca le schede Capi dello stesso prodotto e porta tutte allo stesso voto base, con prezzo e taglie di oggi.
    Cambia props (la scheda nuova) e le schede gia' presenti. `ricerche` = cache id ricerca -> versione."""
    link = (props.get("Link prodotto") or {}).get("url")
    nuovo = (props.get("Voto base") or {}).get("number")
    if not link:
        return 0
    vecchie, cursore = [], None
    while True:
        corpo = {"page_size": 100, "filter": {"property": "Link prodotto", "url": {"equals": link}}}
        if cursore:
            corpo["start_cursor"] = cursore
        ris = n.chiama("POST", f"/databases/{db}/query", corpo)
        vecchie += ris.get("results", [])
        cursore = ris.get("next_cursor")
        if not ris.get("has_more"):
            break
    if "ovs.it" in link:  # OVS usa lo stesso link per piu' colori: conta anche il titolo
        vecchie = [p for p in vecchie if norm(piano(p["properties"].get("Capo"))) == norm(piano(props.get("Capo")))]
    if not vecchie:
        return 0
    lette = []
    for p in vecchie:
        pr = p["properties"]
        voto = (pr.get("Voto base") or {}).get("number")
        if voto is None:
            continue
        rid = next((x["id"] for x in (pr.get("Ricerca") or {}).get("relation", [])), None)
        if rid and rid not in ricerche:
            ricerche[rid] = versione(piano(n.chiama("GET", f"/pages/{rid}")["properties"].get("Versione plugin")))
        d = piano(pr.get("Dettaglio esito"))
        lette.append((voto, ricerche.get(rid, (0, 0, 0)) >= VOTO_DA or "Rivalutazione colore" in d, d))
    scelto = None if nuovo is None else scegli_voto(nuovo, "Dato verificato:" in piano(props.get("Dettaglio esito")), lette)
    oggi = datetime.now().strftime("%d/%m")
    nota = lambda da: f"Allineamento schede {oggi}: voto base {fmt(da)} -> {fmt(scelto)}"
    cambiate = 0
    for p in vecchie:
        pr, cambi = p["properties"], {k: props[k] for k in ("Prezzo (€)", "Taglie") if k in props}
        voto = (pr.get("Voto base") or {}).get("number")
        if scelto is not None and voto is not None and voto != scelto:
            d = (piano(pr.get("Dettaglio esito")) + "\n\n" + nota(voto)).strip()
            cambi["Voto base"] = P_NUM(scelto)
            cambi["Dettaglio esito"] = {"rich_text": [{"text": {"content": d[i:i + 2000]}} for i in range(0, len(d), 2000)]}
            cambiate += 1
        if cambi:
            n.chiama("PATCH", f"/pages/{p['id']}", {"properties": cambi})
    if scelto is not None and scelto != nuovo:
        props["Voto base"] = P_NUM(scelto)
        props["Dettaglio esito"] = P_TESTO((piano(props.get("Dettaglio esito")) + "\n\n" + nota(nuovo)).strip())
    return cambiate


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


    def invia_file(self, dati, nome, tipo):
        """Carica un file con l'API File Uploads di Notion: ritorna l'id del file_upload."""
        up = self.chiama("POST", "/file_uploads", {"filename": nome, "content_type": tipo})
        conf = "----cerca" + uuid.uuid4().hex
        corpo = (f"--{conf}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{nome}\"\r\nContent-Type: {tipo}\r\n\r\n").encode() \
            + dati + f"\r\n--{conf}--\r\n".encode()
        req = urllib.request.Request(f"https://api.notion.com/v1/file_uploads/{up['id']}/send", data=corpo, method="POST",
                                     headers={"Authorization": f"Bearer {self.token}", "Notion-Version": VERSIONE_API,
                                              "Content-Type": f"multipart/form-data; boundary={conf}"})
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                resp.read()
        except urllib.error.HTTPError as e:
            raise ErroreNotion(e.code, e.read().decode(errors="replace")[:300])
        except urllib.error.URLError as e:
            raise ErroreNotion(0, str(e.reason))
        time.sleep(self.pausa)
        return up["id"]


class ErroreNotion(Exception):
    def __init__(self, codice, dettaglio):
        super().__init__(f"Notion {codice}: {dettaglio}")
        self.codice = codice


def crea_pagina(n, db, props, riprova_senza=(), extra=None):
    """Crea la pagina e ritorna (id, url). Se Notion rifiuta (400) una proprieta' facoltativa (URL non valido, foto)
    la toglie, con l'eventuale copertina, e riprova."""
    corpo = {"parent": {"database_id": db}, "properties": props}
    corpo.update(extra or {})
    try:
        r = n.chiama("POST", "/pages", corpo)
    except ErroreNotion as e:
        togliere = [k for k in riprova_senza if k in props]
        if e.codice == 400 and (togliere or extra):
            ridotto = {"parent": corpo["parent"], "properties": {k: v for k, v in props.items() if k not in togliere}}
            r = n.chiama("POST", "/pages", ridotto)
        else:
            raise
    return r["id"], r.get("url")


UA = "Mozilla/5.0 (compatible; cerca-abbigliamento-notion/1.0)"
MAX_BYTE = 15_000_000


def scarica(url, timeout=20):
    """Download normale (nessun aggiramento). Ritorna (bytes, content-type) o None."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "image/*,text/html;q=0.8"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            dati = resp.read(MAX_BYTE + 1)
            return (dati, resp.headers.get_content_type()) if len(dati) <= MAX_BYTE else None
    except Exception:
        return None


def og_image(link):
    """URL di og:image dalla pagina prodotto (richiesta normale); None se non leggibile."""
    r = scarica(link)
    if not r or "html" not in r[1]:
        return None
    t = r[0][:400000].decode("utf-8", "ignore")
    for m in re.finditer(r"<meta[^>]+>", t, re.I):
        tag = m.group(0)
        if re.search(r"(property|name)=[\"']og:image(:secure_url)?[\"']", tag, re.I):
            u = re.search(r"content=[\"']([^\"']+)", tag, re.I)
            if u:
                return urllib.request.urljoin(link, u.group(1).replace("&amp;", "&"))
    return None


def foto_capo(c, ridimensiona=True):
    """(bytes, nome, tipo, nota) della foto del capo, o (None, None, None, motivo). Max 1200 px se Pillow c'e'."""
    url = c.get("immagine") if isinstance(c.get("immagine"), str) and str(c.get("immagine")).startswith("http") else None
    if not url and c.get("link"):
        url = og_image(c["link"])
    if not url:
        return None, None, None, "nessun URL foto"
    r = scarica(url)
    if not r or not r[1].startswith("image/"):
        return None, None, None, "download non riuscito (blocco o errore)"
    dati, tipo = r
    nome = "capo" + (".jpg" if "jpeg" in tipo else "." + tipo.split("/")[1].split("+")[0])
    if ridimensiona:
        try:
            from PIL import Image
            im = Image.open(io.BytesIO(dati))
            if max(im.size) > 1200:
                im.thumbnail((1200, 1200))
            if im.mode not in ("RGB", "L"):
                im = im.convert("RGB")
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=85)
            return buf.getvalue(), "capo.jpg", "image/jpeg", "ridimensionata"
        except ImportError:
            return dati, nome, tipo, "Pillow assente, originale"
        except Exception:
            return dati, nome, tipo, "originale"
    return dati, nome, tipo, "originale"


def carica_foto(n, c, titolo):
    """Carica la foto su Notion. Ritorna (extra per la pagina, proprieta' Foto, nota). Mai eccezioni: senza foto il capo resta senza."""
    dati, nome, tipo, nota = foto_capo(c)
    if dati is None:
        return None, None, nota
    try:
        fid = n.invia_file(dati, nome, tipo)
    except ErroreNotion as e:
        return None, None, f"upload non riuscito ({e.codice})"
    f = {"type": "file_upload", "file_upload": {"id": fid}}
    return {"cover": f}, {"files": [dict(f, name=(re.sub(r"[^A-Za-z0-9 ._-]", "", titolo)[:80] or "capo") + os.path.splitext(nome)[1])]}, nota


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


def salva_riserva(a, motivo):
    """Notion non e' stato scritto: copia voti.jsonl e candidati.json accanto al log (restano su OneDrive)."""
    log = os.path.abspath(os.path.expanduser(a.log))
    base = os.path.splitext(log)[0]
    rimasti = [log]
    if a.contatori:
        for nome, suff in (("voti.jsonl", "_voti.jsonl"), ("candidati.json", "_candidati.json")):
            src = os.path.join(os.path.expanduser(a.contatori), nome)
            try:
                shutil.copyfile(src, base + suff)
                rimasti.append(base + suff)
            except OSError:
                pass
    print(f"NOTION NON CARICATO: {motivo}. La ricerca non e' persa: restano {', '.join(rimasti)}. "
          "Dillo all'utente a fine ricerca e mostra i risultati in chat.")


def esegui(a, rete=None):
    if not os.path.isfile(os.path.expanduser(a.log)):
        print(f"NOTION NON CARICATO: log non trovato: {a.log}.")
        return 1
    r, cand = prepara(a)
    nome_file = os.path.basename(a.log)
    percorso = os.path.abspath(os.path.expanduser(a.log))
    p_ric = proprieta_ricerca(r, a, nome_file)
    nota = p_ric["Note"]["rich_text"][0]["text"]["content"]
    if a.senza_log:  # log temporaneo, solo per caricare: l'utente non lo ha voluto
        p_ric["Note"] = P_TESTO(nota.replace(f"Log: {nome_file}", "Log: non richiesto."))
    else:
        p_ric["Note"] = P_TESTO(nota + f" Percorso log: {percorso}")
        p_ric["Link log OneDrive"] = P_URL(a.link_log or "file://" + urllib.request.pathname2url(percorso))
    if a.dry_run:
        print("Notion DRY-RUN: nessuna chiamata di rete.")
        print("RICERCA", json.dumps(p_ric, ensure_ascii=False))
        for v in r["voti"]:
            c = cand.get(v.get("id"), {})
            print("CAPO", json.dumps(proprieta_capo(v, c, {}, "<id ricerca>"), ensure_ascii=False))
            print("  FOTO da", c.get("immagine") or (("og:image di " + c["link"]) if c.get("link") else "nessuna fonte"))
        print(f"Notion DRY-RUN: 1 ricerca, {len(r['voti'])} capi (relazioni Guardaroba non risolte in dry-run).")
        return 0
    token = token_notion()
    if not token:
        salva_riserva(a, f"NOTION_TOKEN non impostato e {FILE_TOKEN} assente")
        return 0
    n = rete or Notion(token)
    db_r, db_c, db_g = (os.environ.get(k, d) for k, d in (("NOTION_DB_RICERCHE", DB_RICERCHE), ("NOTION_DB_CAPI", DB_CAPI), ("NOTION_DB_GUARDAROBA", DB_GUARDAROBA)))
    fatti = con_foto = allineate = 0
    versioni = {}
    try:
        if not a.forza and gia_caricata(n, db_r, r["titolo"]):
            print(f"Notion: ricerca gia' caricata ({r['titolo']}), niente da fare (--forza per ricaricare).")
            return 0
        try:
            guardaroba = nomi_guardaroba(n, db_g)
        except ErroreNotion as e:
            guardaroba = {}
            print(f"Notion: Guardaroba non letto ({e}); relazioni col guardaroba saltate.")
        id_r, url_r = crea_pagina(n, db_r, p_ric, riprova_senza=("Link log OneDrive",))
        for v in r["voti"]:
            c = cand.get(v.get("id"), {})
            props = proprieta_capo(v, c, guardaroba, id_r)
            extra, foto, nota = carica_foto(n, c, c.get("titolo") or v.get("titolo") or "capo")
            if foto:
                props["Foto"] = foto
            if r.get("versione"):
                props["Valutato con versione"] = P_TESTO(r["versione"])
            try:
                allineate += allinea(n, db_c, props, versioni)
            except ErroreNotion as e:  # il capo si carica comunque
                print(f"Notion: schede dello stesso prodotto non allineate ({v.get('id')}): {e}")
            crea_pagina(n, db_c, props, riprova_senza=("Link prodotto", "Foto (URL)", "Foto", "Opportunità", "Da chiedere", "Condizioni", "Valutato con versione"), extra=extra)
            fatti += 1
            con_foto += 1 if foto else 0
            if not foto:
                print(f"Notion: capo senza foto ({v.get('id')}): {nota}")
    except ErroreNotion as e:
        salva_riserva(a, f"errore Notion ({e}); caricati {fatti} capi" if fatti else f"errore Notion ({e})")
        return 1
    if allineate:
        print(f"Notion: voto base allineato su {allineate} schede di ricerche precedenti.")
    print(f"Notion: caricata 1 ricerca e {fatti} capi ({con_foto} con foto). Pagina: {url_r or 'non disponibile'}")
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
- TOTALE: 0.03 € (strumenti a pagamento, token esclusi)
- TOTALE CON TOKEN: 3.40 €

## Voti
| id | negozio | titolo | qualità | abbinamento | complementarietà | doppione | voto base | bonus | malus | totale | esito | motivo (bonus/malus o esclusione) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ZA08 | Zara | MAGLIA COLLO A SERAFINO 100% LANA | 8 | +1 | +0 | +0 | 9 | +2.5 | +0 | 11.5 | mostrato | serafino +1,5 |
| SP04 | Spada Roma | Maglia scollo a V | - | - | - | - | 8 | +1.5 | -0.5 | 9 | mostrato | simile a MaglioneMarrone -0,5 |
| AM01 | amazon | Cardigan in Maglia | 5 | +0 | +0 | +0 | 5 | +0 | +0 | 5 | escluso | voto base sotto soglia 7 |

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
    op = proprieta_capo(dict(r["voti"][2], opportunita=True, dati_mancanti=["composizione"], chiedi="Foto dell'etichetta."), {}, {}, None)
    assert op["Opportunità"]["select"]["name"] == "Opportunità" and op["Da chiedere"]["rich_text"][0]["text"]["content"] == "Manca: composizione. Foto dell'etichetta."
    # nomi file del guardaroba (con estensione) agganciano il titolo Notion senza estensione
    est = proprieta_capo(dict(r["voti"][0], abbina_a=["TutaAmetista.jpeg"], simile_a="MantellaZafferano.JPG"), {},
                         {norm("Tuta Ametista"): "g3", norm("Mantella Zafferano"): "g4"}, None)
    assert est["Abbinamenti (guardaroba)"]["relation"][0]["id"] == "g3", "abbina_a con estensione"
    assert est["Capo simile in guardaroba"]["relation"][0]["id"] == "g4", "simile_a con estensione"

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
            return {"id": f"p{len(s.chiamate)}", "url": f"https://notion.so/p{len(s.chiamate)}"}
        def invia_file(s, dati, nome, tipo):
            s.chiamate.append(("FILE", nome, len(dati)))
            return "fu1"
    import tempfile
    d = tempfile.mkdtemp()
    f = os.path.join(d, "20261219_2142_maglione.md")
    open(f, "w", encoding="utf-8").write(log)
    # campi extra e foto (download finto: un capo con foto, uno bloccato 403)
    v2 = dict(r["voti"][0], fit="regolare", colore="blu petrolio", contesto="ufficio", effetto="slancia", rischi="lana: lavaggio a mano",
              taglie="L (3 pezzi), XL (esaurita)", presente=False, abbina_a=["Pantalone Blu"], abbinamenti=["Chino beige https://z/9"])
    cx = proprieta_capo(v2, {}, {norm("Pantalone Blu"): "g2"}, None)
    assert cx["Fit"]["rich_text"][0]["text"]["content"] == "regolare" and cx["Contesto"] and cx["Colore"] and cx["Taglie"]["rich_text"][0]["text"]["content"].startswith("L (3")
    v3 = dict(v2, fit_voto=8, colore_voto=9, contesto_voto=8.5, bonus=1.5, bonus_voce="serafino", abb=1, dop=-1, comp=0, totale=11,
              presente=True, simile_a="MaglioneMarrone", motivo="Scelta consigliata.", guardaroba_nota="nessun capo di questo colore", consiglio=80, abbinamenti_nota="Caldo e maturo.", abbinamenti=["Chino https://z/9"])
    c3 = proprieta_capo(v3, {}, {}, None)
    assert c3["Fit"]["rich_text"][0]["text"]["content"] == "8 | regolare" and c3["Contesto"]["rich_text"][0]["text"]["content"].startswith("8,5 | ")
    assert c3["Dettaglio esito"]["rich_text"][0]["text"]["content"] == ("Bonus serafino +1,5, abbinamento +1. Malus -1 doppione. Totale 11."
        "\n\nConsiglio acquisto al 80%\n\nDoppione nel guardaroba (MaglioneMarrone). nessun capo di questo colore")
    assert c3["Abbinamenti (link prodotti)"]["rich_text"][0]["text"]["content"].endswith("\n\nCaldo e maturo.")
    assert stato_guardaroba(dict(abb=0, presente=False)) == "Assente nel guardaroba." and stato_guardaroba(dict(bonus=1)) == ""
    assert cx["Effetto sulla mia immagine"] and cx["Dettagli tecnici o rischi"] and cx["Presente nel guardaroba"]["checkbox"] is False
    orig = globals()["scarica"]
    globals()["scarica"] = lambda url, timeout=20: (b"\xff\xd8\xff", "image/jpeg") if "ok.jpg" in url else None
    try:
        fin0 = type("F", (), {"invia_file": lambda s, d, n_, t: "fu9"})()
        ex, fo, nota = carica_foto(fin0, {"immagine": "https://z/ok.jpg"}, "Maglia 100% lana")
        assert ex["cover"]["file_upload"]["id"] == "fu9" and fo["files"][0]["file_upload"]["id"] == "fu9"
        assert carica_foto(fin0, {"immagine": "https://z/blocco.jpg"}, "x")[:2] == (None, None)
    finally:
        globals()["scarica"] = orig
    a2 = argparse.Namespace(log=f, contatori=None, budget=None, voto=None, dry_run=False, forza=False, link_log=None, senza_log=False)
    os.environ["NOTION_TOKEN"] = "finto"
    fin = Finta()
    assert esegui(a2, fin) == 0
    pagine = [x for x in fin.chiamate if x[1] == "/pages"]
    assert len(pagine) == 5  # ricerca (rifiutata e riprovata senza URL) + 3 capi
    assert sum(1 for x in pagine if x[2]["parent"]["database_id"] == DB_CAPI) == 3
    assert all("Link log OneDrive" not in x[2]["properties"] for x in pagine[1:2])
    # riserva: senza token restano log e voti.jsonl accanto al log, con avviso chiaro
    cd = os.path.join(d, "cont"); os.makedirs(cd)
    open(os.path.join(cd, "voti.jsonl"), "w").write('{"id":"ZA08","esito":"mostrato"}\n')
    a2.contatori = cd
    # senza token: salta senza errore
    del os.environ["NOTION_TOKEN"]
    FILE = globals()["FILE_TOKEN"]
    globals()["FILE_TOKEN"] = "/nonesiste/token"
    assert esegui(a2, fin) == 0
    globals()["FILE_TOKEN"] = FILE
    assert os.path.isfile(os.path.join(d, "20261219_2142_maglione_voti.jsonl"))
    # Notion non risponde: errore 1, riserva scritta
    class Rotta:
        def chiama(s, *x): raise ErroreNotion(0, "rete assente")
    os.environ["NOTION_TOKEN"] = "finto"
    assert esegui(a2, Rotta()) == 1
    del os.environ["NOTION_TOKEN"]
    # dry-run: nessuna rete
    a2.dry_run = True
    a2.senza_log = True
    with contextlib.redirect_stdout(io.StringIO()) as out:
        assert esegui(a2) == 0
    assert "Log: non richiesto." in out.getvalue() and "Link log OneDrive" not in out.getvalue() and f not in out.getvalue()
    a2.senza_log = False
    assert esegui(a2, None) == 0
    assert condizioni({"stato": "nuovo con cartellino"}, "x") == "Nuovo con cartellino"
    assert condizioni({}, "Maglione [Ottime]") == "Ottime" and condizioni({}, "Maglione [cat: x]") is None
    # stesso prodotto: regola del voto
    assert scegli_voto(7, False, [(9, False, "")]) == 7, "strumenti cambiati: vale il nuovo"
    assert scegli_voto(7, False, [(8.5, True, "")]) == 8.5, "stessi strumenti: il migliore"
    assert scegli_voto(5, True, [(8, True, "")]) == 5 and scegli_voto(8, False, [(5, True, "Dato verificato: acrilico")]) == 5
    assert scegli_voto(9, False, [(6, False, "su decisione dell'utente")]) == 6
    scritte = []
    class Stesso:
        def chiama(s, metodo, percorso, corpo=None):
            if metodo == "PATCH":
                scritte.append((percorso, corpo["properties"]))
                return {}
            if metodo == "GET":
                return {"properties": {"Versione plugin": {"rich_text": [{"plain_text": "0.48.0"}]}}}
            return {"results": [{"id": "c1", "properties": {"Voto base": {"number": 8.5}, "Ricerca": {"relation": [{"id": "r1"}]}}}]}
    nuova = {"Link prodotto": P_URL("https://z/1"), "Voto base": P_NUM(7), "Taglie": P_TESTO("L")}
    assert allinea(Stesso(), "db", nuova, {}) == 0 and nuova["Voto base"]["number"] == 8.5 and list(scritte[0][1]) == ["Taglie"]
    nuova["Voto base"] = P_NUM(9.5)
    assert allinea(Stesso(), "db", nuova, {}) == 1 and scritte[1][1]["Voto base"]["number"] == 9.5
    assert "Dato verificato: 30% acrilico" in piano(proprieta_capo({"consiglio": 40, "dato_verificato": "30% acrilico"}, {}, {}, None)["Dettaglio esito"])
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
    ap.add_argument("--senza-log", action="store_true", help="l'utente non ha voluto il log: su Notion niente percorso ne' link")
    ap.add_argument("--dry-run", action="store_true", help="mostra cosa scriverebbe, senza rete e senza token")
    ap.add_argument("--forza", action="store_true", help="ricarica anche se la ricerca e' gia' su Notion")
    return esegui(ap.parse_args())


if __name__ == "__main__":
    sys.exit(main())
