#!/usr/bin/env python3
"""Contatori della ricerca in formato fisso: i sub-agenti li scrivono su file, questo script li somma.
Solo libreria standard, nessuna rete.

  contatori.py scrivi <cartella> <negozio> chiave=valore ...   scrive <cartella>/<negozio>.txt (sovrascrive)
  contatori.py somma <cartella> [--log]                         legge tutti i .txt della cartella

`somma` stampa una riga di esito per negozio (passo 7 di SKILL.md) e una riga TOTALE.
Con --log stampa anche le righe delle tabelle Operazioni e Ripieghi di references/log.md.
Chiavi ammesse: esito, risultati, via, chiamate, crediti, letti, idonei, slim, fibre, polo, taglia,
budget, colore, altro, pagine, stop, errore, ripieghi, letto, durata, tentativi.
Numeri interi; testo senza '|' e senza a capo. Valore ignoto: '-'. Esito: ok | nessun risultato | saltato | errore.
tentativi = letture tentate in tutto, ripieghi compresi; durata = secondi del negozio.
ripieghi = catena dei livelli provati, es. 'Jina:403>Parallel:ok'; letto = caratteri letti, a occhio, multipli di 5000.
Un file con chiavi non valide viene rifiutato in scrittura e segnalato in lettura: mai inventare un valore."""
import os, re, sys

NUM = ("risultati", "chiamate", "crediti", "letti", "idonei", "slim", "fibre", "polo", "taglia", "budget",
       "colore", "altro", "pagine", "letto", "durata", "tentativi")
TXT = ("esito", "via", "stop", "errore", "ripieghi")
CHIAVI = NUM + TXT
SCARTI = ("slim", "fibre", "polo", "taglia", "budget", "colore", "altro")
APIFY = re.compile(r"Apify[^()]*\((costo|stima) ([0-9.]+) USD")
NEGOZIO = re.compile(r"^[a-z0-9]+$")


def valida(k, v):
    if k not in CHIAVI:
        raise ValueError(f"chiave non ammessa: {k}")
    if re.search(r"[|\r\n]", v):
        raise ValueError(f"valore non valido per {k}")
    if k in NUM and v != "-" and not re.fullmatch(r"\d+", v):
        raise ValueError(f"{k} deve essere un intero o '-'")
    return v.strip() or "-"


def risolvi_cartella(cartella, crea=True):
    """Idempotente: crea la cartella se manca; se esiste come FILE (es. cont.txt: errore Errno 17 del 19 dic) non fallisce.
    Un file con una sola riga che e' una cartella esistente la indica; altrimenti si usa `<cartella del file>/contatori`."""
    if os.path.isfile(cartella):
        try:
            riga = open(cartella, encoding="utf-8").read().strip().splitlines()
        except OSError:
            riga = []
        cartella = riga[0].strip() if len(riga) == 1 and os.path.isdir(riga[0].strip()) else os.path.join(os.path.dirname(cartella), "contatori")
    if crea:
        os.makedirs(cartella, exist_ok=True)
    return cartella


def scrivi_file(cartella, negozio, coppie):
    """Usata anche dagli script dei negozi (copia identica del formato)."""
    if not NEGOZIO.match(negozio):
        raise ValueError("nome negozio: minuscolo, senza spazi")
    cartella = risolvi_cartella(cartella)
    righe = [f"{k}={valida(k, v)}" for k, v in coppie]
    tmp = os.path.join(cartella, f".{negozio}.{os.getpid()}")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("\n".join(righe) + "\n")
    os.replace(tmp, os.path.join(cartella, negozio + ".txt"))


def leggi(cartella):
    dati, errori = {}, []
    for nome in sorted(os.listdir(cartella)):
        if not nome.endswith(".txt") or not NEGOZIO.match(nome[:-4]):  # log-ovs.txt e simili non sono negozi
            continue
        d = {}
        for riga in open(os.path.join(cartella, nome), encoding="utf-8").read().splitlines():
            if not riga.strip():
                continue
            k, _, v = riga.partition("=")
            try:
                d[k.strip()] = valida(k.strip(), v)
            except ValueError as e:
                errori.append(f"{nome}: {e}")
        if d:  # file senza nessuna chiave valida (prove, "dry"): non e' un negozio
            dati[nome[:-4]] = d
    return dati, errori


def n(d, k):
    v = d.get(k, "-")
    return int(v) if v.isdigit() else None


def somma_n(dati, k):
    vals = [n(d, k) for d in dati.values()]
    return sum(v for v in vals if v is not None), sum(1 for v in vals if v is None)


def riga_esito(neg, d):
    g = lambda k: d.get(k, "-")
    scarti = " ".join(f"{k} {g(k)}" for k in SCARTI)
    return (f"{neg}: {g('esito')}, {g('risultati')} risultati, via {g('via')}, {g('chiamate')} chiamate, "
            f"{g('crediti')} crediti | letti {g('letti')}, idonei {g('idonei')}, scarti {scarti}, pagine {g('pagine')}, "
            f"stop {g('stop')}, errore {g('errore')}, ripieghi {g('ripieghi')}, letto {g('letto')}")


def somma(cartella, log):
    cartella = risolvi_cartella(cartella, crea=False)
    if not os.path.isdir(cartella):
        print("non disponibile: cartella contatori assente")
        return 0
    dati, errori = leggi(cartella)
    if not dati:
        print("non disponibile: nessun file contatori")
        return 0
    for neg, d in dati.items():
        print(riga_esito(neg, d))
    tot = []
    for k, nome in (("chiamate", "chiamate"), ("crediti", "crediti Firecrawl"), ("letti", "letti"), ("idonei", "idonei"), ("letto", "letto (car.)")):
        s, mancanti = somma_n(dati, k)
        tot.append(f"{nome} {s}" + (f" ({mancanti} negozi senza il dato)" if mancanti else ""))
    print("TOTALE: " + ", ".join(tot))
    for e in errori:
        print("ATTENZIONE: " + e)
    if log:
        print("OPERAZIONI")
        for neg, d in dati.items():
            g = lambda k: d.get(k, "-")
            sc = "/".join(g(k) for k in SCARTI)
            m = APIFY.search(d.get("via", ""))
            apify = f"{m.group(2)} ({m.group(1)})" if m else "-"
            tent = g("tentativi") if g("tentativi") != "-" else (str(len(d["ripieghi"].split(">"))) if d.get("ripieghi", "-") != "-" else "-")
            print(f"| {neg} | {g('via')} | {g('letti')} | {g('idonei')} | {sc} | {g('pagine')} | {g('stop')} | {g('chiamate')} | "
                  f"{tent} | {g('crediti')} | {apify} | {g('durata')} | {g('errore')} | {g('letto')} | {g('esito')} |")
        print("RIPIEGHI")
        vuoto = True
        for neg, d in dati.items():
            catena = d.get("ripieghi", "-")
            if catena in ("-", ""):
                continue
            for i, passo in enumerate(catena.split(">"), 1):
                strumento, _, esito = passo.partition(":")
                print(f"| {neg} | {i} | {strumento.strip()} | {esito.strip() or '-'} |")
                vuoto = False
        if vuoto:
            print("nessuno")
    return 0


def main(argv):
    try:
        if len(argv) >= 4 and argv[0] == "scrivi":
            coppie = []
            for a in argv[3:]:
                k, sep, v = a.partition("=")
                if not sep:
                    raise ValueError(f"atteso chiave=valore: {a}")
                coppie.append((k, v))
            scrivi_file(argv[1], argv[2], coppie)
            print(f"scritto {risolvi_cartella(argv[1])}/{argv[2]}.txt")
            return 0
        if len(argv) in (2, 3) and argv[0] == "somma":
            return somma(argv[1], "--log" in argv[2:])
        print(__doc__)
        return 2
    except (ValueError, OSError) as e:
        print(f"ERRORE: {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
