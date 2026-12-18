# Maglioni: esclusioni con conferma obbligatoria

Si legge solo quando il tipo di capo è un maglione (maglione, pullover, maglia in maglieria, sinonimi). I cardigan non rientrano.

Le tre esclusioni proposte, sempre da confermare prima di cercare:
1. **Niente zip**: zip intera o mezza zip (anche "cerniera", "half zip", "full zip", "quarter zip").
2. **Niente girocollo**: collo rotondo (anche "crew neck", "collo rotondo").
3. **Niente lupetti**: lupetto, dolcevita, collo alto, "mock neck", "turtleneck".

## Conferma
Non applicarle mai in automatico e non partire senza risposta. Mostra le tre esclusioni e chiedi all'utente, a scelta singola, nello stesso giro dei menu del passo 2: "Per i maglioni escludo: niente zip, niente girocollo, niente lupetti. Confermi?"
- `Sì, tutte e tre`: si applicano tutte.
- `Ne tolgo alcune`: secondo menu a scelta multipla "Quali esclusioni tolgo?" con le tre voci; le non scelte restano.
- `Nessuna esclusione`: non se ne applica nessuna.

Se l'utente nel messaggio o nei parametri ha già detto quali delle tre applicare o togliere, usa quella risposta senza richiedere. Senza risposta chiedi di nuovo: non cercare.

## Applicazione
Le esclusioni confermate si trattano come `esclusioni` passate: si aggiungono a quelle dell'utente, si passano ai sub-agenti, si scrivono nei "Criteri usati" (anche "maglioni: nessuna esclusione" se tolte tutte) e valgono come "Esclusioni sul catalogo" (scarto solo con prova esplicita su titolo, filtri o dati del catalogo; dato assente: tieni e marca `da verificare`).

Per gli script (`--escludi`, regex tra apici singoli, in minuscolo) unisci con `|` solo i gruppi confermati, ai termini già passati:
- zip: `zip|cerniera`
- girocollo: `girocollo|crew ?neck|collo rotondo`
- lupetto: `lupetto|dolcevita|collo alto|mock ?neck|turtle ?neck`

Negli scarti dei contatori contali sotto `altro`.
