#!/usr/bin/env python3
"""Legge dalla trascrizione di Claude Code i token reali e le durate della sessione.

Uso: token-sessione.py [--da ISO8601] [--dir CARTELLA_PROGETTI]
Stampa una riga per voce, ognuna di coppie chiave=valore:
  totale     token_in token_out cache_scrittura cache_lettura messaggi agenti durata_s modelli
  principale (stessi campi, solo la conversazione principale)
  agente     negozio (euristica: nome cercato nel primo messaggio, "-" se assente) + stessi campi
Se non trova trascrizioni stampa "non disponibile". Solo lettura, nessuna rete.
La durata di una voce e' la distanza tra il primo e l'ultimo messaggio dopo --da.
"""
import argparse, json, os, re
from datetime import datetime
from pathlib import Path

NEGOZI = [("spadaroma", r"spada\s*roma"), ("danjohn", r"dan\s*john"), ("jackjones", r"jack\s*(?:&|e|and)?\s*jones"), ("doppelganger", r"doppelganger"),
          ("decathlon", r"decathlon"), ("zalando", r"zalando"), ("amazon", r"amazon"),
          ("vinted", r"vinted"), ("zara", r"\bzara\b"), ("ovs", r"\bovs\b")]
# USD per milione di token: input, cache scritta 5 minuti, cache scritta 1 ora, cache letta, output.
# Da https://platform.claude.com/docs/en/about-claude/pricing, lette il 2026-12-22. Modello assente = costo non calcolato.
TARIFFE = {"claude-fable-5-2": (8, 10, 16, .2, 40), "claude-fable-5-1": (10, 12.5, 20, .25, 50), "claude-fable-5": (10, 12.5, 20, 1, 50),
           **dict.fromkeys(("claude-opus-5-6", "claude-opus-5-5"), (4, 5, 8, .2, 20)),
           **dict.fromkeys(("claude-opus-5", "claude-opus-4-8", "claude-opus-4-7", "claude-opus-4-6", "claude-opus-4-5"), (5, 6.25, 10, .5, 25)),
           **dict.fromkeys(("claude-sonnet-5-6", "claude-sonnet-5-5"), (2, 2.5, 4, .1, 10)), "claude-sonnet-5": (2, 2.5, 4, .2, 10),
           **dict.fromkeys(("claude-sonnet-4-6", "claude-sonnet-4-5"), (3, 3.75, 6, .3, 15)),
           "claude-haiku-5-5": (.1, .125, .2, .01, .5), "claude-haiku-4-5": (1, 1.25, 2, .1, 5)}
HAIKU_55_LUNGO = (.5, .625, 1, .05, 2.5)  # Haiku 5.5 con piu' di 100.000 token di prompt
CAMPI = ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")


def ts(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None


def testo(m):
    c = m.get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return " ".join(b.get("text", "") for b in c if isinstance(b, dict))
    return ""


def costo_usd(modello, u):
    """Costo di un messaggio alle tariffe API, o None se il modello non e' in TARIFFE."""
    modello = re.sub(r"(-\d{8}|\[.*\])$", "", str(modello or ""))
    t = TARIFFE.get(modello)
    if not t:
        return None
    n = [int(u.get(k) or 0) for k in CAMPI]
    if modello == "claude-haiku-5-5" and n[0] + n[2] + n[3] > 100_000:
        t = HAIKU_55_LUNGO
    ora = min(n[2], int((u.get("cache_creation") or {}).get("ephemeral_1h_input_tokens") or 0))
    return (n[0] * t[0] + (n[2] - ora) * t[1] + ora * t[2] + n[3] * t[3] + n[1] * t[4]) / 1e6


def leggi(path, da):
    """Una voce per file: token (ultima occorrenza di ogni id, lo streaming ripete le righe), orari, modelli, negozio."""
    usi, orari, modelli, primo, di = {}, [], set(), "", {}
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
                if not primo and e.get("type") == "user":
                    primo = testo(m)[:4000].lower()
                if da and str(e.get("timestamp", "")) < da:
                    continue
                t = ts(e.get("timestamp"))
                if t:
                    orari.append(t)
                u = m.get("usage")
                if e.get("type") == "assistant" and isinstance(u, dict):
                    chiave = m.get("id") or f"{path}:{len(usi)}"
                    usi[chiave], di[chiave] = u, m.get("model")
                    if m.get("model"):
                        modelli.add(str(m["model"]))
    except OSError:
        pass
    tot = {k: sum(int(u.get(k) or 0) for u in usi.values()) for k in CAMPI}
    dur = int((max(orari) - min(orari)).total_seconds()) if len(orari) > 1 else 0
    neg = next((n for n, rx in NEGOZI if re.search(rx, primo)), "-")
    costi = {k: costo_usd(di[k], u) for k, u in usi.items()}
    return {"tot": tot, "n": len(usi), "dur": dur, "mod": modelli, "neg": neg, "usd": sum(c or 0 for c in costi.values()),
            "senza_tariffa": {str(di[k]) for k, c in costi.items() if c is None and sum(int(usi[k].get(x) or 0) for x in CAMPI)}}


def riga(nome, v, extra=""):
    t = v["tot"]
    mod = ",".join(sorted(v["mod"])) or "-"
    return (f"{nome}{extra} token_in={t['input_tokens']} token_out={t['output_tokens']} "
            f"cache_scrittura={t['cache_creation_input_tokens']} cache_lettura={t['cache_read_input_tokens']} "
            f"messaggi={v['n']} durata_s={v['dur']} modelli={mod}")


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
    principale = leggi(s, a.da)
    agenti = [(f, leggi(f, a.da)) for f in sorted((s.parent / s.stem).glob("**/*.jsonl"))]
    agenti = [(f, v) for f, v in agenti if v["n"]]
    tot = {"tot": {k: principale["tot"][k] + sum(v["tot"][k] for _, v in agenti) for k in CAMPI},
           "n": principale["n"] + sum(v["n"] for _, v in agenti), "dur": principale["dur"],
           "mod": set(principale["mod"]).union(*[v["mod"] for _, v in agenti]) if agenti else principale["mod"]}
    print(riga("totale", tot, f" agenti={len(agenti)}"))
    print(riga("principale", principale))
    for f, v in agenti:
        print(riga("agente", v, f" negozio={v['neg']} id={f.stem}"))


if __name__ == "__main__":
    main()
