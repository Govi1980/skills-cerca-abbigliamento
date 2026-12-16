#!/usr/bin/env python3
"""Somma i token reali registrati da Claude Code nella trascrizione della sessione.

Uso: token-sessione.py [--da ISO8601] [--dir CARTELLA_PROGETTI]
Stampa una riga: token_in=.. token_out=.. cache_scrittura=.. cache_lettura=.. messaggi=.. subagenti=..
Se non trova trascrizioni stampa "non disponibile" ed esce con 0.
Solo lettura. Non invia nulla in rete.
"""
import argparse, json, os, sys
from pathlib import Path


def leggi(path, da):
    """Restituisce {id messaggio: usage}, tenendo l'ultima occorrenza (lo streaming ripete le righe)."""
    out = {}
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for riga in f:
                try:
                    e = json.loads(riga)
                except ValueError:
                    continue
                m = e.get("message") if isinstance(e, dict) else None
                if not isinstance(m, dict) or e.get("type") != "assistant":
                    continue
                u = m.get("usage")
                if not isinstance(u, dict):
                    continue
                if da and str(e.get("timestamp", "")) < da:
                    continue
                out[m.get("id") or f"{path}:{len(out)}"] = u
    except OSError:
        pass
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--da", default="", help="solo messaggi da questo istante (ISO 8601, UTC)")
    p.add_argument("--dir", default=os.path.expanduser("~/.claude/projects"))
    a = p.parse_args()
    radice = Path(a.dir)
    sessioni = sorted(radice.glob("*/*.jsonl"), key=lambda x: x.stat().st_mtime) if radice.is_dir() else []
    if not sessioni:
        print("non disponibile")
        return
    s = sessioni[-1]
    file_sub = sorted((s.parent / s.stem).glob("**/*.jsonl"))
    tot = {"input_tokens": 0, "output_tokens": 0, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}
    n = 0
    for f in [s] + file_sub:
        for u in leggi(f, a.da).values():
            n += 1
            for k in tot:
                tot[k] += int(u.get(k) or 0)
    print(f"token_in={tot['input_tokens']} token_out={tot['output_tokens']} "
          f"cache_scrittura={tot['cache_creation_input_tokens']} cache_lettura={tot['cache_read_input_tokens']} "
          f"messaggi={n} subagenti={len(file_sub)}")


if __name__ == "__main__":
    main()
