# Maglioni: esclusioni e guardaroba, con conferma obbligatoria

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

## Guardaroba: complementarietà e abbinamento
Due principi in più per i maglioni, anch'essi da confermare nella stessa domanda di conferma (come due voci a parte: "Complementarietà con il guardaroba" e "Abbinamento con il guardaroba"; l'utente può tenerli o toglierli, come le tre esclusioni).
1. **Complementarietà:** evitare le tipologie di maglione che l'utente ha già (tipo di maglieria, collo, chiusura, trama, colore). Non è una regola dei sub-agenti: la applica il principale al passo 5. Un candidato troppo simile a un maglione già posseduto si scarta, o scende sotto il 7 con motivo scritto, e si dice quale capo del guardaroba lo duplica.
2. **Abbinamento:** nel voto del passo 5 un maglione che si abbina facilmente a più capi già presenti (colore e stile coerenti con pantaloni, camicie, giacche del guardaroba) prende un voto più alto, un maglione che non si abbina con niente più basso. Nei risultati scrivi con quali capi si abbina.

**Dati del guardaroba.** Servono l'elenco dei capi e i loro colori. Cercalo a runtime nella cartella del consulente di immagine su OneDrive, `7.Claude/3.GuardaRoba` (sottocartella `1.ConsulenteImmagine`), leggendo i file con gli strumenti OneDrive o i file locali. Se non lo trovi, chiedi una volta all'utente dove sta (file o cartella). Leggilo solo in locale; mai scriverne il contenuto nel repo, in un'issue, in una PR o in messaggi a servizi esterni. Se non è disponibile o è vuoto, dillo, non applicare i due principi e non inventare capi: la ricerca prosegue con le sole esclusioni confermate.
