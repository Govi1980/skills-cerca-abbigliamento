#!/usr/bin/env python3
"""Cerca prodotti su doppelganger.it (Salesforce Commerce Cloud). Solo libreria standard.
Uso:
  doppelganger.py search "camicia bianca" [--limit 12]
  doppelganger.py product DGCC1002FR [--color "DK SKY"]   (accetta anche l'URL)
Output: JSON su stdout.
"""
import argparse, html, json, re, sys, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor

BASE = "https://www.doppelganger.it"
STORE = BASE + "/on/demandware.store/Sites-Doppelganger-Site/it_IT"
UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Safari/604.1"


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "it-IT,it;q=0.9"})
    with urllib.request.urlopen(req, timeout=25) as r:
        return r.read().decode("utf-8", "replace")


def search(q, limit):
    url = f"{STORE}/Search-UpdateGrid?q={urllib.parse.quote(q)}&sz={limit}&start=0"
    page = get(url)
    seen, out = set(), []
    for raw in re.findall(r'data-analytics-schemadata="([^"]+)"', page):
        try:
            d = json.loads(html.unescape(raw))
        except ValueError:
            continue
        pid = d.get("sku")
        if not pid or pid in seen:
            continue
        seen.add(pid)
        offer = d.get("offers") or {}
        out.append({
            "pid": pid,
            "nome": d.get("name"),
            "prezzo_eur": offer.get("price") if offer.get("price") is not None else offer.get("lowPrice"),
            "disponibile": "InStock" in str(offer.get("availability")),
            "url": d.get("url"),
        })
    return {"query": q, "risultati": out[:limit]}


def variation(pid, color=None, size=None):
    qs = [f"pid={pid}", "quantity=1"]
    if color is not None:
        qs.append(f"dwvar_{pid}_color={urllib.parse.quote(color)}")
    if size is not None:
        qs.append(f"dwvar_{pid}_size={urllib.parse.quote(size)}")
    return json.loads(get(f"{STORE}/Product-Variation?" + "&".join(qs)))["product"]


def attrs(p):
    flat = {}
    for g in p.get("attributes") or []:
        for a in g.get("attributes", []):
            flat[a.get("label")] = ", ".join(str(v) for v in (a.get("value") or []))
    return flat


def product(ref, color_filter=None):
    m = re.search(r"([A-Z0-9]{8,14})\.html", ref)
    pid = m.group(1) if m else ref.strip()
    base = variation(pid)
    va = {a["id"]: a for a in base.get("variationAttributes", [])}
    colors = [v["value"] for v in va.get("color", {}).get("values", [])] or [None]
    if color_filter:
        colors = [c for c in colors if c and c.lower() == color_filter.lower()] or colors
    sizes = [v["value"] for v in va.get("size", {}).get("values", [])] or [None]
    jobs = [(c, s) for c in colors for s in sizes]

    def check(job):
        c, s = job
        try:
            p = variation(pid, c, s)
            return c, s, bool(p.get("available") and p.get("readyToOrder")), (p.get("availability") or {}).get("messages")
        except Exception as e:  # singola variante non raggiungibile
            return c, s, None, [str(e)]

    with ThreadPoolExecutor(8) as ex:
        results = list(ex.map(check, jobs))
    stock = {}
    for c, s, ok, msg in results:
        stock.setdefault(c or "-", {})[s or "-"] = "disponibile" if ok else ("sconosciuto" if ok is None else "esaurito")
    a = attrs(base)
    price = (base.get("price") or {})
    return {
        "pid": pid,
        "nome": base.get("productName"),
        "url": BASE + "/it/" + pid + ".html",
        "prezzo": (price.get("sales") or {}).get("formatted"),
        "prezzo_listino": (price.get("list") or {}).get("formatted") if price.get("list") else None,
        "composizione": a.get("Composizione"),
        "vestibilita": a.get("Vestibilità"),
        "tipo": a.get("Tipo"),
        "stagione": a.get("Stagione"),
        "dettagli": a.get("Dettagli"),
        "cura": next((x.get("value") for g in base.get("attributes", []) for x in g.get("attributes", []) if x.get("label") == "careLabels"), None),
        "valutazione": base.get("rating"),
        "disponibilita_per_colore_taglia": stock,
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search"); s.add_argument("q"); s.add_argument("--limit", type=int, default=12)
    p = sub.add_parser("product"); p.add_argument("ref"); p.add_argument("--color")
    a = ap.parse_args()
    try:
        res = search(a.q, a.limit) if a.cmd == "search" else product(a.ref, a.color)
    except Exception as e:
        print(json.dumps({"errore": str(e)}, ensure_ascii=False)); sys.exit(1)
    print(json.dumps(res, ensure_ascii=False, indent=2))
