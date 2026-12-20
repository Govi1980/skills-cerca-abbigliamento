# Caricamento su Notion

Script `scripts/notion-carica.py`: a fine ricerca scrive su Notion, fuori da Claude (0 token del modello), una riga nel database **Ricerche** e una riga in **Capi** per ogni capo valutato.

## Cosa legge
- Il log `.md` della ricerca (versione plugin, negozi, inizio e durata, costo in euro, token, scarti per motivo, voti).
- Se c'è `--contatori`: `voti.jsonl` (voti, preferito al log) e `candidati.json` (link, foto, composizione, prezzo, taglia del capo). Senza di essi, i capi hanno solo titolo, negozio, voti e motivo.
- Campi facoltativi nelle righe di `voti.jsonl`, se il principale li scrive: `abbinamenti` (elenco di testi con link prodotto), `abbina_a` (nomi di capi del guardaroba), `simile_a` (nome di un capo del guardaroba), `effetto`, `rischi`. La relazione col database Guardaroba si imposta solo se il nome corrisponde a una riga; gli altri nomi restano nel testo.

## Cosa scrive
- **Ricerche:** titolo, inizio, fine, versione plugin, budget (solo se passato con `--budget`), negozi scelti, costo €, token (somma di input, output, cache scritta e letta; il dettaglio è nella nota), voto (solo con `--voto`), scarti per motivo (conteggio), nota (mostrati, esclusi, negozi con problemi, nome del log), link al log.
- **Capi:** uno per capo Mostrato o Escluso, con la relazione alla ricerca. Gli scarti dei filtri non diventano righe: restano il conteggio nella ricerca.
- Una ricerca già presente (stesso titolo) non si ricarica, salvo `--forza`.

## Token (solo sul Mac dell'utente)
Crea un'integrazione su https://www.notion.so/profile/integrations, collegala ai database Ricerche, Capi e Guardaroba (menu "Connessioni"), poi metti il token in una di queste due posizioni, mai in chat né nel repo:
- variabile d'ambiente `NOTION_TOKEN` (ad esempio in `~/.zshenv`);
- file `~/.config/cerca-abbigliamento/notion-token` (una riga, permessi `chmod 600`).
Senza token lo script salta e non succede nient'altro. Gli id dei database sono nello script; si cambiano con `NOTION_DB_RICERCHE`, `NOTION_DB_CAPI`, `NOTION_DB_GUARDAROBA`.

## Prove
`python3 -I scripts/notion-carica.py autotest` e `--log <file.md> --dry-run` (nessuna rete, nessun token: stampa cosa scriverebbe).
