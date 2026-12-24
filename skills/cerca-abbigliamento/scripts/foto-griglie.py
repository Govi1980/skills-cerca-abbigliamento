#!/usr/bin/env python3
"""Griglie numerate delle foto dei candidati, per giudicare il colore a occhio (una immagine per 20 capi = pochi token).

Uso:
  foto-griglie.py <cartella> [--ids ZA01,VI03] [--min 7]
  foto-griglie.py autotest

Legge <cartella>/candidati.json (campi immagine, link) e, senza --ids, <cartella>/voti.jsonl: prende i capi con
qualita o qualita_potenziale >= --min (solo quelli che possono ancora essere mostrati o essere un'opportunita').
Scrive griglia-1.png, griglia-2.png, ... e griglie.json {numero: id}. Download con richiesta normale (notion-carica.py):
foto non scaricabile = "colore non verificato", nessun aggiramento di blocchi. Serve Pillow."""
import importlib.util, io, json, os, subprocess, sys

QUI = os.path.dirname(os.path.abspath(__file__))
VENV = os.path.expanduser("~/.venvs/consulente/bin/python")
PER_GRIGLIA, COLONNE, LATO = 20, 5, (300, 375)


def modulo_notion():
    spec = importlib.util.spec_from_file_location("notion_carica", os.path.join(QUI, "notion-carica.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def scegli(cartella, ids, minimo):
    cand = json.load(open(os.path.join(cartella, "candidati.json"), encoding="utf-8"))["candidati"]
    if not ids:
        voti = []
        for riga in open(os.path.join(cartella, "voti.jsonl"), encoding="utf-8"):
            if riga.strip():
                voti.append(json.loads(riga))
        voto = lambda v: max(float(v.get("qualita") or 0), float(v.get("qualita_potenziale") or 0))
        ids = [v["id"] for v in sorted(voti, key=voto, reverse=True) if voto(v) >= minimo]
    return [(i, cand.get(i, {})) for i in ids]


def griglie(cartella, capi, scarica_foto):
    """capi: [(id, candidato)]. Ritorna ({numero: id}, [(id, motivo)] senza foto, [percorsi])."""
    from PIL import Image, ImageDraw, ImageFont
    mappa, senza, celle = {}, [], []
    for cid, c in capi:
        dati = scarica_foto(c)
        try:
            im = Image.open(io.BytesIO(dati[0])).convert("RGB")
        except Exception:
            senza.append((cid, dati[3] if dati[0] is None else "immagine illeggibile"))
            continue
        im.thumbnail(LATO)
        n = len(celle) + 1
        mappa[n] = cid
        celle.append(im)
    try:
        font = ImageFont.load_default(size=34)
    except TypeError:  # Pillow < 10.1
        font = ImageFont.load_default()
    percorsi = []
    for g in range(0, len(celle), PER_GRIGLIA):
        gruppo = celle[g:g + PER_GRIGLIA]
        foglio = Image.new("RGB", (COLONNE * LATO[0], -(-len(gruppo) // COLONNE) * LATO[1]), "white")
        d = ImageDraw.Draw(foglio)
        for i, im in enumerate(gruppo):
            x, y = (i % COLONNE) * LATO[0], (i // COLONNE) * LATO[1]
            foglio.paste(im, (x + (LATO[0] - im.width) // 2, y + (LATO[1] - im.height) // 2))
            d.rectangle([x, y, x + 62, y + 44], fill="black")
            d.text((x + 8, y + 4), str(g + i + 1), fill="white", font=font)
        percorsi.append(os.path.join(cartella, f"griglia-{g // PER_GRIGLIA + 1}.png"))
        foglio.save(percorsi[-1])
    json.dump(mappa, open(os.path.join(cartella, "griglie.json"), "w"))
    return mappa, senza, percorsi


def autotest():
    import tempfile
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (400, 600), (120, 70, 40)).save(buf, "JPEG")
    d = tempfile.mkdtemp()
    capi = [(f"A{i}", {"ok": i != 3}) for i in range(23)]
    mappa, senza, percorsi = griglie(d, capi, lambda c: (buf.getvalue(), "c.jpg", "image/jpeg", "") if c["ok"] else (None, None, None, "403"))
    assert len(mappa) == 22 and senza == [("A3", "403")] and len(percorsi) == 2 and mappa[4] == "A4"
    json.dump({"candidati": {"X": {}, "Y": {}, "Z": {}}}, open(os.path.join(d, "candidati.json"), "w"))
    open(os.path.join(d, "voti.jsonl"), "w").write('{"id":"X","qualita":6}\n{"id":"Y","qualita":8}\n{"id":"Z","qualita":5,"qualita_potenziale":7.5}\n')
    assert [i for i, _ in scegli(d, [], 7)] == ["Y", "Z"]
    print("autotest ok")


def main(argv):
    import argparse
    try:
        import PIL  # noqa: F401
    except ImportError:
        if os.path.exists(VENV) and os.path.realpath(sys.prefix) != os.path.realpath(os.path.dirname(os.path.dirname(VENV))):
            return subprocess.call([VENV, "-I", os.path.abspath(__file__), *argv])
        print("COLORE NON VERIFICATO: Pillow assente, griglie non create. Scrivi colore_foto \"non verificato\".")
        return 2
    if argv == ["autotest"]:
        autotest()
        return 0
    ap = argparse.ArgumentParser()
    ap.add_argument("cartella")
    ap.add_argument("--ids", default="")
    ap.add_argument("--min", type=float, default=7)
    o = ap.parse_args(argv)
    capi = scegli(o.cartella, [x.strip() for x in o.ids.split(",") if x.strip()], o.min)
    n = modulo_notion()
    mappa, senza, percorsi = griglie(o.cartella, capi, n.foto_capo)
    for p in percorsi:
        print("GRIGLIA", p)
    print("NUMERI", " ".join(f"{k}={v}" for k, v in mappa.items()))
    for cid, motivo in senza:
        print(f"COLORE NON VERIFICATO: {cid}: {motivo}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
