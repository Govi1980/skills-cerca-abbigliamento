# Maglioni: esclusioni, preferenze e guardaroba

Si legge solo quando il tipo di capo è un maglione (maglione, pullover, maglia in maglieria, cardigan, sinonimi). Per gli altri capi non si usa.

## Esclusione fissa: gilet
Niente gilet (maglioni senza maniche, "smanicato", "sleeveless"). È sempre attiva, non si chiede e non si toglie. Regex per gli script: `gilet|smanicat[oi]|sleeveless`.

## Esclusioni da confermare
1. **Niente zip**: zip intera o mezza zip ("cerniera", "half zip", "full zip", "quarter zip"). Regex: `zip|cerniera`.
2. **Niente girocollo**: collo rotondo ("crew neck"). Regex: `girocollo|crew ?neck|collo rotondo`.
3. **Niente lupetti**: lupetto, dolcevita, collo alto, "mock neck", "turtleneck". Regex: `lupetto|dolcevita|collo alto|mock ?neck|turtle ?neck`.

## Preferenze da chiedere prima della ricerca
Si chiedono e si confermano tutte insieme, nello stesso giro dei menu del passo 2. Non si applicano mai in automatico e senza risposta non si cerca.
- **Esclusioni:** `Sì, tutte e tre` / `Ne tolgo alcune` (secondo menu "Quali esclusioni tolgo?") / `Nessuna esclusione`.
- **Bonus di gradimento per tipologia:** un menu a scelta singola PER OGNI tipologia (cardigan, a V, serafino, trecce, coste), ognuno con 4 voci: `+1,5` / `+1` / `+0,5` / `0 (nessun bonus)`. Due tipologie possono avere lo stesso bonus (nessuna unicità da richiedere). Mettili tutti e 5 nella stessa schermata se lo strumento di domande lo permette; se ammette al massimo 4 domande per chiamata, usa 4 menu + 1 (gli ultimi menu nella seconda chiamata, insieme agli altri menu del giro). Controlla che compaiano tutte e 5 le tipologie.
  - **Altre tipologie** (testo libero, insieme alle "specifiche particolari"): l'utente scrive quali altre tipologie vuole favorire e con che bonus (+1,5 / +1 / +0,5); senza risposta, nessuna.
- **Principi sul guardaroba** (due voci, tenibili o tolte): complementarietà e abbinamento (sotto).

## Come si applicano: bonus e malus sotto il voto
Le preferenze non nascondono candidati e non si passano ai sub-agenti come filtri: restituiscono tutte le tipologie pertinenti. Le applica il principale al passo 5:
- **Voto base:** solo qualità oggettiva (colore, specifiche, composizione, taglia, prezzo). Non tiene conto di gradimento, abbinamento o complementarietà. La soglia 7 vale sul voto base.
- **Bonus** (voci sotto il voto, ognuna col motivo scritto, es. "+1 a V: 2ª priorità"):
  - bonus di gradimento: quello scelto dall'utente per la tipologia del capo (+1,5, +1, +0,5 o 0); per le "altre" tipologie scritte a mano, quello indicato; nessun malus per le tipologie a 0;
  - abbinamento: fino a +1 se si abbina facilmente a più capi presenti; scrivi con quali capi.
- **Malus** (un bonus negativo si chiama malus, sempre col motivo): complementarietà, fino a -1 per un maglione simile a uno già posseduto (scrivi quale). Il doppione evidente (stessa tipologia e stesso colore di un capo posseduto) NON si scarta: resta in gara con malus fisso di -1 sul voto, motivo "doppione di <capo>, malus -1" (scrivi quale capo); lo stesso testo va nel dettaglio dell'esito e nel campo `malus` di `voti.jsonl` (`malus`: -1, `presente`: true, `simile_a`: il capo). Esito `mostrato` (se supera la soglia 7 sul voto base), mai `escluso` per il solo doppione.
- **Ordine:** voto base + bonus + malus; mostra il totale accanto al voto.

Le esclusioni confermate valgono come `esclusioni` passate: ai sub-agenti nel prompt, nei "Criteri usati" (anche "nessuna esclusione" se tolte), come "Esclusioni sul catalogo" (scarto solo con prova esplicita su titolo, filtri o dati; dato assente: tieni e `da verificare`). Per `filtra.py` usa `--profilo maglione` (tipo di capo e gilet, guanti, felpe, giacche, imbottiti sono già inclusi) e le esclusioni confermate in `--escludi`. Per gli script (`--escludi`, regex tra apici singoli, minuscolo) unisci con `|` il gilet e i soli gruppi confermati ai termini già passati. Negli scarti dei contatori contali sotto `altro`.

## Dati del guardaroba
Servono l'elenco dei capi e i loro colori. Cercalo a runtime nella cartella del consulente di immagine su OneDrive, `7.Claude/3.GuardaRoba` (sottocartella `1.ConsulenteImmagine`), con gli strumenti OneDrive o i file locali. Se non lo trovi, chiedi una volta all'utente dove sta. Leggilo solo in locale; mai scriverne il contenuto nel repo, in un'issue, in una PR o in messaggi a servizi esterni. Se non è disponibile o è vuoto, dillo, salta complementarietà e abbinamento e non inventare capi: esclusioni e priorità restano valide.
