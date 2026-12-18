#!/usr/bin/env python3
"""Mette in pausa (e riattiva) l'hook "Aggiorno GitHub?" durante una ricerca.
Solo libreria standard, nessuna rete. Solo questa skill crea e toglie il segnale; la lettura la fa l'hook.

  pausa-hook.py avvia    crea ~/.claude/hooks/.pausa (testo: orario UTC ISO 8601 e id del processo)
  pausa-hook.py fine     toglie il segnale
Stampa `pausa: attiva`, `pausa: tolta`, `pausa: non necessaria (...)`. Esce sempre con 0: la pausa non deve mai
bloccare la ricerca. Se la cartella ~/.claude/hooks non esiste (nessun hook installato) non crea nulla.
Un segnale dimenticato dopo una ricerca interrotta e' ignorato dall'hook dopo 2 ore."""
import os, sys
from datetime import datetime, timezone

CARTELLA = os.path.join(os.path.expanduser("~"), ".claude", "hooks")
SEGNALE = os.path.join(CARTELLA, ".pausa")


def main(argv):
    azione = argv[0] if argv else ""
    try:
        if azione == "avvia":
            if not os.path.isdir(CARTELLA):
                print("pausa: non necessaria (nessuna cartella hooks)")
                return 0
            with open(SEGNALE, "w", encoding="utf-8") as f:
                f.write(f"{datetime.now(timezone.utc).isoformat(timespec='seconds')} pid={os.getppid()}\n")
            print("pausa: attiva")
        elif azione == "fine":
            try:
                os.remove(SEGNALE)
                print("pausa: tolta")
            except FileNotFoundError:
                print("pausa: non necessaria (segnale assente)")
        else:
            print(__doc__)
    except OSError as e:
        print(f"pausa: non gestita ({e.__class__.__name__})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
