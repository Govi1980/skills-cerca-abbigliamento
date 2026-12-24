# Caricamento su Notion

Script `scripts/notion-carica.py`: a fine ricerca scrive su Notion, fuori da Claude (0 token del modello), una riga nel database **Ricerche** e una riga in **Capi** per ogni capo valutato.

## Cosa legge
- Il log `.md` della ricerca (versione plugin, negozi, inizio e durata, costo in euro, token, scarti per motivo, voti).
- Se c'è `--contatori`: `voti.jsonl` (voti, preferito al log) e `candidati.json` (link, foto, composizione, prezzo, taglia del capo). Senza di essi, i capi hanno solo titolo, negozio, voti e motivo.
- Campi facoltativi nelle righe di `voti.jsonl` (il principale li scrive per i capi mostrati): `fit`, `colore`, `contesto` (con `fit_voto`, `colore_voto`, `contesto_voto`, 0-10: scritti nel testo come "8 | testo"), `bonus_voce`, `guardaroba_nota`, `consiglio` (percentuale, riga "Consiglio acquisto al N%" al posto del motivo), `abbinamenti_nota` (in coda agli abbinamenti dopo una riga vuota), `effetto` (Effetto sulla mia immagine), `rischi` (Dettagli tecnici o rischi), `taglie` (con stock), `abbinamenti` (elenco di testi con link prodotto), `abbina_a` (nomi di capi del guardaroba), `simile_a` (nome di un capo del guardaroba), `presente` (checkbox "Presente nel guardaroba"; `true` anche se c'è `simile_a`). Il motivo del voto o dello scarto va in "Dettaglio esito", preceduto dalla riga dei voti (Bonus, abbinamento, Malus, Totale, calcolati da `filtra.py`) e seguito dallo stato nel guardaroba; i blocchi sono separati da una riga vuota. Fit, Colore e Contesto sono proprietà testo del database Capi. La relazione col database Guardaroba si imposta solo se il nome corrisponde a una riga; gli altri nomi restano nel testo.

## Cosa scrive
- **Ricerche:** titolo, inizio, fine, versione plugin, budget (solo se passato con `--budget`), negozi scelti, costo €, token (somma di input, output, cache scritta e letta; il dettaglio è nella nota), voto (solo con `--voto`), scarti per motivo (conteggio), nota (mostrati, esclusi, negozi con problemi, nome del log), link al log.
- **Stesso prodotto (stesso link; su OVS anche stesso titolo):** tutte le schede Capi hanno lo stesso voto base, e prezzo e taglie di oggi. Contano: la decisione dell'utente; poi il voto abbassato da un dato verificato in più (`dato_verificato` in voti.jsonl); poi il migliore tra quelli calcolati con gli stessi strumenti; se il calcolo del voto è cambiato (`VOTO_DA` nello script), vale il nuovo. Lo Stato non cambia.
- **Valutato con versione (Capi):** versione del plugin con cui è stato dato il voto alla scheda (dal log).
- **Condizioni (solo Vinted):** lo script scrive la proprietà select `Condizioni` dal campo `stato` del candidato (o dal suffisso `[...]` del titolo).
- **Foto:** per ogni capo lo script scarica l'immagine con una richiesta normale (`immagine` di `candidati.json`; se manca, `og:image` della pagina prodotto), la ridimensiona a max 1200 px (serve Pillow; senza, carica l'originale), la carica come file Notion nella proprietà Foto e come copertina della pagina. Se il download fallisce (403, anti-robot, timeout) il capo resta senza foto e la ricerca non fallisce: nessun blocco viene aggirato.
- **Link log:** "Link log OneDrive" si riempie da solo con `file://<percorso del log>` (o `--link-log`); il percorso completo è anche nella Nota. Con `--senza-log` (l'utente ha risposto no al log) niente link né percorso. Se Notion rifiuta il link, resta il percorso nella Nota.
- **Riserva:** senza token o con Notion irraggiungibile lo script stampa `NOTION NON CARICATO: …` e copia `voti.jsonl` e `candidati.json` accanto al log (`<log>_voti.jsonl`, `<log>_candidati.json`); la ricerca non è persa.
- **Capi:** uno per capo Mostrato o Escluso, con la relazione alla ricerca. Gli scarti dei filtri non diventano righe: restano il conteggio nella ricerca.
- Una ricerca già presente (stesso titolo) non si ricarica, salvo `--forza`.

## Token (solo sul Mac dell'utente)
Crea un'integrazione su https://www.notion.so/profile/integrations, collegala ai database Ricerche, Capi e Guardaroba (menu "Connessioni"), poi metti il token in una di queste due posizioni, mai in chat né nel repo:
- variabile d'ambiente `NOTION_TOKEN` (ad esempio in `~/.zshenv`);
- file `~/.config/cerca-abbigliamento/notion-token` (una riga, permessi `chmod 600`).


Senza token lo script non scrive su Notion: vale la riserva sopra (avviso `NOTION NON CARICATO`, log e voti restano su disco).

## Prove
`python3 -I scripts/notion-carica.py autotest` e `--log <file.md> --dry-run` (nessuna rete, nessun token: stampa cosa scriverebbe).
