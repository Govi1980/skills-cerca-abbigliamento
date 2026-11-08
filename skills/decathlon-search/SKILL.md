---
name: decathlon-search
description: Cerca prodotti su Decathlon (decathlon.it di default) e legge composizione, caratteristiche tecniche, taglie disponibili, prezzo, sconti e consegna dalla scheda prodotto. Usa solo il connector Firecrawl, quindi funziona anche da telefono. Usala ogni volta che l'utente chiede di cercare, confrontare o controllare qualcosa su Decathlon (giacche, scarpe, zaini, tende, bici, attrezzatura sportiva), vuole sapere di che materiale è fatto un prodotto Decathlon, se una taglia è disponibile, o dà un link decathlon.it da leggere, anche se non dice "skill" o "Firecrawl".
---

# Decathlon search

Cerca su Decathlon e restituisce poche opzioni confrontabili con i dati che l'utente chiede davvero: composizione, caratteristiche, disponibilità. Usa solo gli strumenti Firecrawl (`firecrawl_scrape`), perché sono disponibili anche da telefono, dove non c'è browser.

## Flusso

1. **Capisci cosa serve.** Prodotto, per chi (uomo/donna/bimbo), sport o uso, budget, taglia. Se manca un dato che cambia la ricerca (es. la taglia quando chiede la disponibilità), chiedilo in una riga; altrimenti procedi.
2. **Cerca.** `firecrawl_scrape` su `https://www.decathlon.it/search?Ntt=<parole+chiave>` con `formats: ["markdown"]` e `onlyMainContent: true`. Costa 1 credito. Metti nella query genere e uso ("giacca antipioggia uomo trekking"): i filtri via URL non sono verificati, le parole chiave sì.
3. **Scegli 3-5 candidati.** Dal markdown leggi nome, brand, prezzo, sconto, voti, link. Preferisci prodotti con molte recensioni e buona valutazione, ma rispetta il budget dell'utente.
4. **Leggi le schede.** Per ogni candidato `firecrawl_scrape` sul link prodotto con `formats: ["json"]`, `waitFor: 3000` e lo schema qui sotto. Costa circa 5 crediti a scheda, quindi non leggere più di 5 schede senza che l'utente lo chieda. `waitFor` serve perché taglie e consegna si caricano dopo la pagina.
5. **Rispondi** con la tabella sotto.

## Schema JSON per la scheda prodotto

```json
{
  "formats": ["json"],
  "waitFor": 3000,
  "jsonOptions": {
    "prompt": "Estrai: nome, brand, prezzo, composizione/materiali (es. % poliestere), caratteristiche tecniche, taglie con disponibilità (in stock / esaurita), consegna online, disponibilità in negozio, voto.",
    "schema": {
      "type": "object",
      "properties": {
        "name": {"type": "string"},
        "brand": {"type": "string"},
        "price": {"type": "string"},
        "composition": {"type": "string"},
        "characteristics": {"type": "array", "items": {"type": "string"}},
        "sizes": {"type": "array", "items": {"type": "object", "properties": {"size": {"type": "string"}, "available": {"type": "string"}}}},
        "online_availability": {"type": "string"},
        "store_availability": {"type": "string"},
        "rating": {"type": "string"}
      }
    }
  }
}
```

Provato su una giacca Quechua: restituisce composizione ("100% poliestere, rivestimento 100% poliuretano"), caratteristiche (impermeabilità 5000 mm, peso 189 g), taglie S-4XL e data di consegna.

## Formato della risposta

Prima una frase con la scelta consigliata e perché. Poi:

| Prodotto | Prezzo | Composizione | Caratteristiche chiave | Taglie / consegna | Link |
|---|---|---|---|---|---|

Sotto, una riga per eventuali avvisi. Su telefono tieni la tabella a 3-4 colonne (prodotto, prezzo, composizione, link) e metti il resto in elenco sotto: le tabelle larghe si leggono male.

## Limiti da dire all'utente, non da nascondere

- **Disponibilità nel singolo negozio:** la scheda mostra solo "Verifica disponibilità", perché dipende dal negozio scelto e non si legge con Firecrawl. Riporta stock per taglia e consegna online, e dì chiaramente che lo stock in negozio va verificato nel link. Se l'utente ha un browser disponibile e vuole proprio il negozio, offri di aprirlo lì.
- **Venditori terzi:** i link con `/p/mp/` sono marketplace, venduti da altri (campo "Venduto e spedito da ..."), non da Decathlon. Segnalalo: resi, spedizione e composizione possono essere meno affidabili. Se l'utente vuole solo Decathlon, escludili.
- **Dati che cambiano:** prezzi e stock sono quelli del momento della lettura; i risultati possono essere in cache. Se l'utente deve comprare adesso, rileggi con `maxAge: 0`.
- **Campi vuoti:** se la composizione non c'è (capita su attrezzatura non tessile), scrivilo e usa le caratteristiche tecniche; non inventare percentuali.
- **Altri paesi:** per decathlon.fr, .es, .com sostituisci il dominio; la struttura è la stessa ma non è stata verificata fuori dall'Italia.
- **Rispetto del sito:** poche richieste per volta, nessuna scansione massiva del catalogo.
