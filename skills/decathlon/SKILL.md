---
name: decathlon
description: Cerca prodotti su Decathlon (decathlon.it di default) e legge composizione, caratteristiche tecniche, taglie elencate (lo stock per taglia solo se visibile senza costi), prezzo, sconti e consegna dalla scheda prodotto. Prova prima strumenti gratuiti (Jina, Parallel) e usa Firecrawl solo come riserva; funziona anche da telefono. Usala ogni volta che l'utente chiede di cercare, confrontare o controllare qualcosa su Decathlon (giacche, scarpe, zaini, tende, bici, attrezzatura sportiva), vuole sapere di che materiale è fatto un prodotto Decathlon, se una taglia è disponibile, o dà un link decathlon.it da leggere, anche se non dice "skill" o "Firecrawl".
---

# Decathlon search

Cerca su Decathlon e restituisce poche opzioni confrontabili con i dati che l'utente chiede davvero: composizione, caratteristiche, disponibilità. Funziona anche da telefono, dove non c'è browser.

## Catena di lettura (dal gratuito al costoso)
Per ogni pagina prova in quest'ordine e passa al livello dopo se lo strumento non c'è, dà errore (403/503), pagina vuota, o manca il dato chiave:
1. **Jina Reader**: WebFetch su `https://r.jina.ai/<URL completo>` (testato: ricerca con prezzi e link, scheda con composizione, taglie elencate e caratteristiche). WebFetch diretto su decathlon.it dà 403.
2. **Parallel Search**: tool `web_fetch` del connettore (`urls`, `objective`, `session_id` fisso per la conversazione, `model_name`). Testato: nome, recensioni, taglie elencate, caratteristiche, prezzo.
3. **Firecrawl** (`firecrawl_scrape`): solo se 1-2 falliscono. Mai per il solo stock per taglia (≈5 crediti a scheda): i livelli gratuiti elencano le taglie ma non dicono quali sono esaurite, quindi "stock taglie non verificato".
Dì in una riga quale via hai usato. I livelli gratuiti possono restituire pagine in cache di alcuni giorni: prezzi e stock vanno confermati sul link.


## Flusso

1. **Capisci cosa serve.** Prodotto, per chi (uomo/donna/bimbo), sport o uso, budget. **La taglia non si richiede e non si verifica su Decathlon**: nessuno scarto per taglia, nella tabella "non verificata" (al massimo riporta le taglie elencate, se già lette). Se manca un dato che cambia la ricerca, chiedilo in una riga; altrimenti procedi.
2. **Cerca.** Sull'URL `https://www.decathlon.it/search?Ntt=<parole+chiave>` applica la catena di lettura (prompt: "primi 8 prodotti con nome, brand, prezzo, link"). Con Firecrawl: `formats: ["markdown"]`, `onlyMainContent: true`, 1 credito. Metti nella query genere e uso ("giacca antipioggia uomo trekking"): i filtri via URL non sono verificati, le parole chiave sì.
3. **Scegli 3-5 candidati.** Dal markdown leggi nome, brand, prezzo, sconto, voti, link. Preferisci prodotti con molte recensioni e buona valutazione, ma rispetta il budget dell'utente.
4. **Leggi le schede.** Per ogni candidato applica la catena di lettura sul link prodotto, chiedendo "testo esatto" di composizione, caratteristiche, taglie, prezzo, recensioni. Usa Firecrawl (`formats: ["json"]`, `waitFor: 3000`, schema qui sotto, ≈5 crediti a scheda) solo come riserva quando i livelli gratuiti non leggono la scheda, per al massimo 3 schede, e mai solo per lo stock: se non lo vedi gratis scrivi "stock taglie non verificato". Non leggere più di 5 schede senza che l'utente lo chieda. `waitFor` serve perché taglie e consegna si caricano dopo la pagina.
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

## Se Firecrawl non accetta `json`
Alcuni connettori Firecrawl non hanno il formato `json` né `jsonOptions`. In quel caso non usare Firecrawl per le taglie: il testo della pagina le elenca senza dire quali sono esaurite. Se c'è un browser, apri la scheda e leggi quali taglie sono selezionabili; altrimenti scrivi "taglie non verificate" e dai il link. Non considerare disponibile una taglia solo perché è elencata.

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
