# Maglioni: esclusioni e preferenze di tipologia

Si legge solo quando il tipo di capo è un maglione (maglione, pullover, maglia in maglieria, cardigan, sinonimi). Per gli altri capi non si usa. Bonus guardaroba, complementarietà e doppione non sono di questo file: stanno in `guardaroba.md` e valgono per ogni capo.

## Esclusione fissa: gilet
Niente gilet (maglioni senza maniche, "smanicato", "sleeveless"). È sempre attiva, non si chiede e non si toglie. Regex per gli script: `gilet|smanicat[oi]|sleeveless`.

## Esclusione fissa: colletto
Niente maglioni con colletto nel titolo ("collar", "collared", "colletto"): sono polo o camicie in maglia, non maglioni. Sempre attiva, scartata da `filtra.py` col profilo maglione (motivo "colletto nel titolo"); i sub-agenti non la applicano. Il "collo" (a V, serafino) non c'entra. Un colletto solo nella scheda e non nel titolo lo cattura il controllo della scheda letta: rileggi i finalisti e scartali a mano.

## Esclusioni da confermare
1. **Niente zip**: zip intera o mezza zip ("cerniera", "half zip", "full zip", "quarter zip"). Regex: `zip|cerniera`.
2. **Niente girocollo**: collo rotondo ("crew neck"). Regex: `girocollo|crew ?neck|collo rotondo`.
3. **Niente lupetti**: lupetto, dolcevita, collo alto, "mock neck", "turtleneck". Regex: `lupetto|dolcevita|collo alto|mock ?neck|turtle ?neck`.

## Preferenze da chiedere prima della ricerca
Si chiedono dopo le due schermate comuni del passo 2 (negozi e colori; log, specifiche e guardaroba). Non si applicano mai in automatico e senza risposta non si cerca.
- **Esclusioni:** `Sì, tutte e tre` / `Ne tolgo alcune` (secondo menu "Quali esclusioni tolgo?") / `Nessuna esclusione`.
- **Bonus di gradimento per tipologia:** un menu a scelta singola PER OGNI tipologia (cardigan, a V, serafino, trecce, coste), ognuno con 4 voci: `+1,5` / `+1` / `+0,5` / `0 (nessun bonus)`. Due tipologie possono avere lo stesso bonus (nessuna unicità da richiedere). Con al massimo 4 domande per chiamata: nella terza schermata esclusioni, cardigan, a V e serafino; nella quarta trecce e coste, con il secondo menu dei colori se serve. Controlla che compaiano tutte e 5 le tipologie.
  - **Altre tipologie** (testo libero, insieme alle "specifiche particolari"): l'utente scrive quali altre tipologie vuole favorire e con che bonus (+1,5 / +1 / +0,5); senza risposta, nessuna.
- **Principi sul guardaroba** (complementarietà e abbinamento, due menu Sì/No): valgono per ogni capo, vedi `guardaroba.md`; si chiedono nella seconda schermata.

## Come si applicano: bonus sotto il voto
Le preferenze non nascondono candidati e non si passano ai sub-agenti come filtri: restituiscono tutte le tipologie pertinenti. Le applica il principale al passo 5:
- **Bonus di gradimento** (voce sotto il voto, col motivo, es. "+1 a V: 2ª priorità"): quello scelto dall'utente per la tipologia del capo (+1,5, +1, +0,5 o 0); per le "altre" tipologie scritte a mano, quello indicato; nessun malus per le tipologie a 0.
- **Abbinamento, complementarietà e doppione** (nel voto base): regole generali di `guardaroba.md`, uguali per ogni capo.
- **Ordine:** voto finale = voto base (qualità, complementarietà, doppione) + bonus guardaroba (0 o 1) + gradimento. Il gradimento e il bonus guardaroba non entrano nel base né nella soglia 7. **Consegna per tipologia:** scrivi in `voti.jsonl` la `tipologia` di ogni capo (cardigan, a V, serafino, trecce, coste o altra); lo script ordina prima per gradimento decrescente (tipologie più favorite in testa, a pari bonus per totale) e poi per totale, con la taglia non verificata in coda. La tipologia compare in una colonna della tabella e del log.

Le esclusioni confermate valgono come `esclusioni` passate: ai sub-agenti nel prompt, nei "Criteri usati" (anche "nessuna esclusione" se tolte), come "Esclusioni sul catalogo" (scarto solo con prova esplicita su titolo, filtri o dati; dato assente: tieni e `da verificare`). Per `filtra.py` usa `--profilo maglione` (tipo di capo e gilet, guanti, felpe, giacche, imbottiti sono già inclusi) e le esclusioni confermate in `--escludi`. Per gli script (`--escludi`, regex tra apici singoli, minuscolo) unisci con `|` il gilet e i soli gruppi confermati ai termini già passati. Negli scarti dei contatori contali sotto `altro`.

I dati del guardaroba si leggono come in `guardaroba.md`.
