#!/usr/bin/env python3
"""Prova senza rete: con e senza Scrapling gli id della pagina A sono identici alla regex di prima.
Con Scrapling installato, la pagina B (layout cambiato, la regex non trova nulla) viene letta lo stesso.
Uso: python3 prova_scrapling.py   (HOME temporaneo, non tocca la cache vera)"""
import importlib.util, os, sys, tempfile
os.environ["HOME"] = tempfile.mkdtemp()
q = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("ovs", os.path.join(q, "..", "ovs.py")); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
A, B = (open(os.path.join(q, f), encoding="utf-8").read() for f in ("ricerca_A.html", "ricerca_B_layout_cambiato.html"))
atteso = ["002769294", "002769301", "002800112", "002811550", "002822009"]
assert m.ids_regex(A) == atteso and m.ids_da_html(A) == atteso, "pagina A: risultato diverso da prima"
try:
    import scrapling  # noqa
    assert m.ids_da_html(B) == atteso, "pagina B: Scrapling non ha ritrovato i link"
    print("ok con Scrapling: A identica, B ritrovata")
except ImportError:
    assert m.ids_da_html(B) == [], "senza Scrapling B deve restare come prima (vuota)"
    print("ok senza Scrapling: A identica, comportamento di prima")
