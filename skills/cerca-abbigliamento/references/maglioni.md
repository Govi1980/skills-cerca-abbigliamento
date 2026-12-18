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
- **Priorità di gradimento per tipologia:** chiedi all'utente di ordinare le tipologie che preferisce: cardigan, a V, serafino (henley), trecce (Aran), coste, altre che indica lui. Può anche scegliere "nessuna preferenza". Le tipologie non indicate non hanno bonus.
- **Principi sul guardaroba** (due voci, tenibili o tolte): complementarietà e abbinamento (sotto).

## Come si applicano: nel voto, non come filtro
Le preferenze non nascondono candidati e non si passano ai sub-agenti come filtri: i sub-agenti restituiscono tutte le tipologie pertinenti. Le applica il principale al passo 5, dentro il voto (7 resta la soglia):
- **Priorità:** bonus per la tipologia, più alto per la prima scelta (indicativamente +1,5, +1, +0,5 per le prime tre, poi +0,25). Nessun malus per le tipologie non indicate.
- **Complementarietà:** si scartano solo i doppioni evidenti, cioè stessa tipologia e stesso colore di un capo già posseduto (scrivi quale). Gli altri casi simili abbassano il voto (da -0,5 a -2 a seconda di quanto è simile).
- **Abbinamento:** bonus per un maglione che si abbina facilmente a più capi presenti (colore e stile coerenti con pantaloni, camicie, giacche), malus se non si abbina a niente. Nei risultati scrivi con quali capi si abbina.
Per ogni maglione mostra in una nota breve i bonus e i malus applicati (es. "+1 a V, -1 simile a ...").

Le esclusioni confermate valgono come `esclusioni` passate: ai sub-agenti nel prompt, nei "Criteri usati" (anche "nessuna esclusione" se tolte), come "Esclusioni sul catalogo" (scarto solo con prova esplicita su titolo, filtri o dati; dato assente: tieni e `da verificare`). Per gli script (`--escludi`, regex tra apici singoli, minuscolo) unisci con `|` il gilet e i soli gruppi confermati ai termini già passati. Negli scarti dei contatori contali sotto `altro`.

## Dati del guardaroba
Servono l'elenco dei capi e i loro colori. Cercalo a runtime nella cartella del consulente di immagine su OneDrive, `7.Claude/3.GuardaRoba` (sottocartella `1.ConsulenteImmagine`), con gli strumenti OneDrive o i file locali. Se non lo trovi, chiedi una volta all'utente dove sta. Leggilo solo in locale; mai scriverne il contenuto nel repo, in un'issue, in una PR o in messaggi a servizi esterni. Se non è disponibile o è vuoto, dillo, salta complementarietà e abbinamento e non inventare capi: esclusioni e priorità restano valide.
