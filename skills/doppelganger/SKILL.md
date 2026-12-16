---
name: doppelganger
description: Cerca prodotti su doppelganger.it (abbigliamento uomo) e ne legge composizione, caratteristiche, prezzo e disponibilità per colore e taglia. Usala quando l'utente chiede di cercare, confrontare o controllare se un capo Doppelganger è disponibile in una taglia o colore.
---

# Doppelganger search

Sito: Salesforce Commerce Cloud, locale `it_IT`. Nessun login, nessun browser: bastano richieste HTTP.

## Metodo A — script (se hai esecuzione codice con rete)

`${CLAUDE_SKILL_DIR}` è la cartella di questo SKILL.md, quindi il comando funziona da qualsiasi cartella di lavoro. Se la variabile non è stata sostituita, scrivi al suo posto il percorso assoluto della cartella che contiene questo file. Se lo script non si trova, passa al Metodo B.

```bash
python3 -I "${CLAUDE_SKILL_DIR}/scripts/doppelganger.py" search "camicia bianca" --limit 10
python3 -I "${CLAUDE_SKILL_DIR}/scripts/doppelganger.py" product DGCC1002FR --color "DK SKY"
```

- `cerca` (ricerca completa, pensata per `cerca-abbigliamento`, che la lancia direttamente senza sub-agente): `cerca --query "camicia bianca" [--query "camicia lino"] --taglia L --budget 100 [--escludi 'regex'] [--fibre 20] [--limite 10] [--contatori <cartella>]`. Cerca, scarta slim, polo in maglia, fibre non naturali oltre il limite, budget e taglia non disponibile, legge le schede solo per la taglia indicata e stampa righe `titolo | prezzo | colori disponibili in taglia | composizione | taglia | vestibilità | link | immagine` più una riga `ESITO` con i contatori. I colori sono elencati, non filtrati. Con `--contatori` scrive `<cartella>/doppelganger.txt` (formato di `cerca-abbigliamento/scripts/contatori.py`). Se stampa `ERRORE`, passa a `search`/`product` o al Metodo B.
- `search` → pid, nome, prezzo, url. Il testo cerca nel nome: non filtra per colore.
- `product` accetta pid o URL. Restituisce composizione, vestibilità, tipo, stagione, dettagli, cura, prezzo, rating e disponibilità per colore × taglia (`disponibile` / `esaurito`).
- Senza `--color` controlla tutti i colori (fino a ~40 richieste, ci mette alcuni secondi).

## Metodo B — solo fetch web (telefono, o se la rete dello script è bloccata)

Strumenti, in ordine (nessuno richiede Firecrawl): 1) **WebFetch** sugli URL qui sotto (testato: la ricerca `Search-UpdateGrid` restituisce nome, pid, prezzo, prezzo scontato e link); 2) se bloccato o vuoto, **Jina** (WebFetch su `https://r.jina.ai/<URL>`: testato, legge la ricerca); 3) **Parallel Search** `web_fetch`. Chiedi sempre "testo esatto" di composizione e taglie e dì in una riga quale via hai usato. I livelli gratuiti possono dare pagine in cache: per la disponibilità per colore/taglia usa gli endpoint `Product-Variation` con `dwvar_`, che sono dinamici.

1. Ricerca: `https://www.doppelganger.it/on/demandware.store/Sites-Doppelganger-Site/it_IT/Search-UpdateGrid?q=<testo>&sz=12&start=0`
   Ogni prodotto ha `data-analytics-schemadata` (JSON schema.org: nome, sku, prezzo, url).
2. Scheda: `https://www.doppelganger.it/on/demandware.store/Sites-Doppelganger-Site/it_IT/Product-Variation?pid=<PID>&quantity=1`
   JSON: `product.attributes` → `productCompositionAttributes` (Composizione, Tipo, Stagione, Vestibilità, Dettagli), `productCareAttributes`.
3. Taglia/colore: aggiungi `&dwvar_<PID>_color=<COLORE>&dwvar_<PID>_size=<TAGLIA>`. Leggi `product.available` e `product.readyToOrder`.
   Colori e taglie esistenti: `product.variationAttributes`.

## Regole di risposta

- Rispondi in italiano, breve: nome, prezzo, composizione, taglie disponibili, link.
- La disponibilità è un'istantanea: dillo e rimanda al link per l'acquisto.
- Non acquistare, non fare login, non usare carrello/checkout (vietati in robots.txt).
- Se un endpoint cambia formato, riparti dall'URL della scheda `https://www.doppelganger.it/it/<pid>.html` e leggi il blocco "Dettagli e Composizione".
