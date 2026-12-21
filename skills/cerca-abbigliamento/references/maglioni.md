# Maglioni: esclusioni e preferenze di tipologia

Si legge solo quando il tipo di capo è un maglione (maglione, pullover, maglia in maglieria, cardigan, sinonimi). Per gli altri capi non si usa. Abbinamento, complementarietà e doppione non sono di questo file: stanno in `guardaroba.md` e valgono per ogni capo.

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
- **Principi sul guardaroba** (complementarietà e abbinamento, due menu Sì/No): valgono per ogni capo, vedi `guardaroba.md`; per i maglioni si chiedono nello stesso giro.

## Come si applicano: bonus sotto il voto
Le preferenze non nascondono candidati e non si passano ai sub-agenti come filtri: restituiscono tutte le tipologie pertinenti. Le applica il principale al passo 5:
- **Bonus di gradimento** (voce sotto il voto, col motivo, es. "+1 a V: 2ª priorità"): quello scelto dall'utente per la tipologia del capo (+1,5, +1, +0,5 o 0); per le "altre" tipologie scritte a mano, quello indicato; nessun malus per le tipologie a 0.
- **Abbinamento e doppione** (nel voto base) e **complementarietà** (malus sul finale): regole generali di `guardaroba.md`, uguali per ogni capo.
- **Ordine:** voto finale = voto base (con abbinamento e doppione) + gradimento + malus di complementarietà. Il gradimento non entra nel base né nella soglia 7.

Le esclusioni confermate valgono come `esclusioni` passate: ai sub-agenti nel prompt, nei "Criteri usati" (anche "nessuna esclusione" se tolte), come "Esclusioni sul catalogo" (scarto solo con prova esplicita su titolo, filtri o dati; dato assente: tieni e `da verificare`). Per `filtra.py` usa `--profilo maglione` (tipo di capo e gilet, guanti, felpe, giacche, imbottiti sono già inclusi) e le esclusioni confermate in `--escludi`. Per gli script (`--escludi`, regex tra apici singoli, minuscolo) unisci con `|` il gilet e i soli gruppi confermati ai termini già passati. Negli scarti dei contatori contali sotto `altro`.

I dati del guardaroba si leggono come in `guardaroba.md`.
