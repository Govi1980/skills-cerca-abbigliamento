---
name: ovs
description: Cerca prodotti su OVS (ovs.it, Oviesse) e ne legge composizione, caratteristiche, cura, colori, taglie e disponibilità online. Usala quando l'utente chiede di cercare, trovare o confrontare capi OVS, di controllare la composizione di un tessuto o se una taglia è disponibile, o quando un progetto (es. consulente d'immagine) ha stabilito cosa serve comprare e va cercato su OVS. Con Bash e python3 usa uno script (0 crediti); altrimenti strumenti gratuiti (Jina, Parallel) e Firecrawl solo come riserva; funziona anche da telefono, senza browser.
---

# OVS search

Niente browser: così funziona anche da telefono.

## Metodo preferito: script (0 crediti, serve Bash con rete)
`python3 -I "${CLAUDE_SKILL_DIR}/scripts/ovs.py" cerca --query "<termine>" [--query "<sinonimo>"] --taglia L --budget 100 --escludi '<regex>' --limite 20`
- Stampa i candidati già filtrati (slim, fibre, polo in maglia, budget, taglia) e una riga `ESITO`. Il tipo di capo e il genere non sono filtrati: usa `--escludi` (es. `'t-shirt|donna'`) e controlla i titoli.
- `ovs.py product <codice o URL>`: composizione, prezzo, vestibilità e disponibilità per colore e taglia di una scheda.
- Usa un endpoint non documentato del sito. Se stampa `ERRORE` con 403 o 429, non riprovare lo script e non aggirare il blocco: dillo all'utente. Se l'errore è di altro tipo, o mancano Bash o `python3`, passa alla catena qui sotto.

## Catena di lettura (ripiego, dal gratuito al costoso)
Per ogni pagina prova in quest'ordine e passa al livello dopo se lo strumento non c'è, dà errore, pagina vuota, o manca il dato chiave:
1. **Jina Reader**: WebFetch su `https://r.jina.ai/<URL completo>`. **Le pagine OVS sono lunghe (~190.000 caratteri) e WebFetch ne legge solo 100.000 alla volta: i prodotti e la composizione stanno nella parte oltre, quindi rileggi con `offset: 100000`** (testato: ricerca con 5 prodotti e prezzi; scheda con prezzo, composizione e taglie con stato "disponibilità limitata"). Lo stato per taglia è parziale: "limitata" non vuol dire esaurita e per alcune taglie manca.
2. **Parallel Search** `web_fetch` (`urls`, `objective`, `session_id`, `model_name`): composizione, prezzo, materiale, vestibilità e cura sulla scheda, senza bisogno di offset; non mostra le taglie.
3. **Firecrawl** (`firecrawl_scrape`): solo se 1-2 falliscono. Mai per lo stato definitivo delle taglie (costa crediti): riporta lo stato parziale dei livelli gratuiti.
Dì in una riga quale via hai usato. I livelli gratuiti possono restituire pagine in cache di alcuni giorni.

Sito: `https://www.ovs.it/it/it/` (Salesforce Commerce Cloud). Nessuna API pubblica né repo GitHub affidabile: si legge il sito.

## Passo 1: ricerca

Applica la catena di lettura sull'URL di ricerca (con Firecrawl: `firecrawl_scrape` con i parametri sotto):
- `url`: `https://www.ovs.it/it/it/search/?q=<query URL-encoded>`
- `formats`: `["links"]` (NON chiedere markdown: pesa ~50k caratteri)
- `maxAge`: 0 (prezzi e stock devono essere freschi)

Dai `links` tieni solo quelli con `/p/` e finale `-<codice 9 cifre>.html`.
Il codice prodotto (es. `002907049`) è l'ultimo blocco numerico dell'URL.
Tieni i risultati pertinenti. Per un elenco con prezzi, rifai la chiamata con `formats: ["markdown"]` e `onlyMainContent: true` solo se serve.

Filtri utili: aggiungi alla query genere/colore ("donna", "uomo", "bambino", "blu"). Se l'utente ha un budget, scarta ciò che lo supera.

## Passo 2: scheda prodotto

Per ogni URL scelto applica la catena di lettura (prompt: "prezzo, composizione esatta, descrizione, vestibilità, cura, colori, taglie con stato"). Usa Firecrawl con `formats: ["json"]`, `maxAge: 0` e questo `jsonOptions` solo come riserva quando 1-2 non leggono la scheda, per al massimo 3 schede, e mai solo per la disponibilità; altrimenti riporta lo stato parziale dei livelli gratuiti dicendolo:

```json
{
  "prompt": "Estrai: nome, codice prodotto, prezzo, prezzo scontato, composizione (materiali e percentuali), descrizione, caratteristiche/dettagli (vestibilità, cura/lavaggio, ecc.), colori disponibili, taglie con stato disponibilità (disponibile/esaurito), disponibilità in negozio se presente.",
  "schema": {
    "type": "object",
    "properties": {
      "nome": {"type": "string"},
      "codice": {"type": "string"},
      "prezzo": {"type": "string"},
      "prezzo_scontato": {"type": "string"},
      "composizione": {"type": "string"},
      "descrizione": {"type": "string"},
      "caratteristiche": {"type": "array", "items": {"type": "string"}},
      "cura": {"type": "string"},
      "colori": {"type": "array", "items": {"type": "string"}},
      "taglie": {"type": "array", "items": {"type": "object", "properties": {"taglia": {"type": "string"}, "disponibile": {"type": "boolean"}}}},
      "disponibilita_negozio": {"type": "string"}
    }
  }
}
```

Firecrawl costa ~5 crediti a scheda: solo come riserva, sui migliori N del chiamante.

## Se Firecrawl non accetta `json`
Alcuni connettori Firecrawl non hanno il formato `json` né `jsonOptions`. In quel caso non usare Firecrawl per le taglie: il testo della pagina le elenca senza dire quali sono esaurite. Se c'è un browser, apri la scheda e leggi quali taglie sono selezionabili; altrimenti scrivi "taglie non verificate" e dai il link. Non considerare disponibile una taglia solo perché è elencata.

## Passo 3: risposta

Formato compatto, leggibile su schermo piccolo. Per ogni prodotto:

```
**Nome** (cod. 002907049) — € 29,95
Composizione: 52% poliestere, 36% acrilica, 10% lana, 2% elastan
Vestibilità: over · Collo: girocollo · Manica: lunga
Cura: max 30°C, delicato
Taglie: XS S M L (tutte disponibili)
Colori: blu melange
Link: <url>
```

Regole:
- La composizione va riportata esattamente come sul sito. Se una richiesta è "pura lana" o "senza acrilico", verifica le percentuali e dillo chiaramente: il nome del prodotto può dire "in lana" con solo 10% di lana.
- Evidenzia le taglie esaurite, non solo quelle disponibili.
- Se un campo manca, scrivi "non indicato", non inventare.

## Limiti da dire all'utente

- La disponibilità è online (taglie ordinabili e data di consegna). Lo stock per singolo negozio fisico NON è letto da questa skill.
- I prezzi sono quelli del momento della lettura.
- Se Firecrawl restituisce errore o pagina vuota, riprova una volta con `proxy: "stealth"`; se fallisce ancora, dai all'utente il link di ricerca da aprire a mano.
- La skill non acquista, non aggiunge al carrello e non fa login.

## Verificato

Testato il 2026-11-08: ricerca "maglione lana" → 15+ risultati con link e prezzi; scheda 002907049 → composizione, caratteristiche, cura, 4 taglie, data di consegna.
