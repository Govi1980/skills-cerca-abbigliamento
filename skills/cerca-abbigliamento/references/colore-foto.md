# Colore dalle foto

Il nome del colore non basta: si guarda la foto dei candidati che possono ancora essere mostrati.

1. Scrivi i voti in `voti.jsonl` e lancia `filtra.py verifica`.
2. `python3 -I "${CLAUDE_SKILL_DIR}/scripts/foto-griglie.py" <cartella contatori>`: crea griglie numerate da 20 foto (`GRIGLIA <file>`) e la riga `NUMERI` (numero=id).
3. Apri ogni griglia con Read e giudica il colore del capo (non lo sfondo, non gli altri abiti del modello) rispetto alla palette dell'utente:
   - `palette`: dentro.
   - `dubbio`: tono non chiaro, luce falsata, o al limite (più freddo, più saturo, più chiaro).
   - `fuori`: chiaramente un altro colore.
   - `non verificato`: foto assente, non scaricata o che non mostra il capo. Il voto non cambia.
4. Aggiungi a ogni riga di `voti.jsonl` il campo `colore_foto` con uno di questi quattro valori e rilancia `filtra.py verifica`: lo script applica palette 0, dubbio -0,5, fuori -2. La foto non scarta da sola: decide la soglia 7 sul voto base.
5. Con `dubbio` o `fuori` dillo in `colore` (una frase). Con `fuori` e base sotto 7: `esito` `escluso`, motivo "colore fuori palette (dalla foto)".

Foto non scaricabile (403, anti-robot): resta "colore non verificato". Nessun aggiramento.

# Opportunità (dato mancante)

Un dato mancante (composizione, percentuali, scollo, vestibilità, taglia, colore) non è un difetto e da solo non deve far sparire un capo.

Per ogni capo con un dato mancante scrivi in `voti.jsonl`:
- `qualita`: il voto con quello che si sa;
- `qualita_potenziale`: il voto se i dati mancanti risultassero favorevoli (i difetti accertati restano nel voto);
- `dati_mancanti`: es. `["percentuali", "scollo"]`;
- `chiedi`: una frase con cosa chiedere o controllare ("Chiedi al venditore la foto dell'etichetta").

Lo script segna `opportunita` quando il base è sotto 7 ma quello potenziale arriva a 7. Il capo resta `escluso`, su Notion e nelle app ha l'etichetta gialla "Opportunità". Difetti accertati (colore sbagliato, acrilico o sintetico oltre soglia, slim, polo in maglia, tipo di capo diverso) restano esclusioni: niente `dati_mancanti` per salvarli.
