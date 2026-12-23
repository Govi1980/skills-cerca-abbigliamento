# Output su file (solo con `output: grezzo` e `cartella`)

Istruzioni per i sub-agenti della skill `cerca-abbigliamento`. Il principale le legge solo se `output` è `grezzo` e `cartella` è presente, e le copia nel prompt di ogni sub-agente.

Ogni sub-agente scrive i suoi candidati in `<cartella>/<negozio>.jsonl` e NON li restituisce in chat. Nome file: negozio in minuscolo, senza spazi (`doppelganger`, `spadaroma`, `danjohn`, `jackjones`, `ovs`, `zara`, `zalando`, `vinted`, `decathlon`, `amazon`).
Una riga JSON per candidato, con queste chiavi:
- `negozio` (nome visibile), `titolo`, `prezzo` (numero, senza €), `colore`, `composizione`, `vestibilita`, `link`;
- `categoria`: quella che il negozio dichiara nella scheda o nelle briciole (es. "Pantaloni > Chino"), non dedotta dal titolo; "-" se manca;
- `taglia`: "<taglia> disponibile", "<taglia> non disponibile" o "<taglia> non verificata" (es. "L disponibile");
- `stato` (solo Vinted);
- solo per i migliori N: `immagine`, `misure`, `recensioni`, `note_recensioni`.
Dato mancante: "-". Scrivi il file una sola volta, a fine lettura del negozio, con un solo comando (non riga per riga). Poi rileggi la prima riga e conta le righe. Se non riesci a scrivere il file, restituisci le righe in chat come al solito e dillo nell'esito.
Il sub-agente restituisce solo: l'esito del passo 7, il numero di righe scritte e il percorso del file.
