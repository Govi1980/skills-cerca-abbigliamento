# Guardaroba: abbinamento, complementarità e doppione (ogni tipo di capo)

Vale per qualsiasi capo cercato (pantaloni, giacche, camicie, scarpe, maglioni, ecc.), non solo per i maglioni. Si legge al passo 2, prima di mostrare le domande, e al passo 5, prima di dare i voti. Per gli articoli che non sono capi (gadget, elettronica) non si usa.

## Due principi, chiesti sempre
Prima di cercare chiedi all'utente, per ogni ricerca di capi, due domande a scelta singola `Sì` / `No`. Non si applicano mai in automatico: senza risposta non si cerca.
- **Complementarietà:** penalizza il capo simile a uno già posseduto (malus fino a -1).
- **Abbinamento:** premia il capo che si abbina facilmente a più capi posseduti (bonus fino a +1).

Le due domande vanno nello stesso giro delle altre domande iniziali. Lo strumento di domande ammette al massimo 4 domande per chiamata: se la schermata è piena, mettile in una schermata a parte, titolo "Guardaroba (1 di 1)". Per i maglioni si uniscono alle domande di `maglioni.md` (che restano su più schermate, sempre max 4 per chiamata). Controlla che compaiano entrambe.
Un principio a `No` non si applica: non si compilano i suoi campi (`abbina_a` per l'abbinamento, `simile_a` per la complementarietà) e lo si scrive nei "Criteri usati". Un principio a `Sì` va applicato a tutti i candidati: i controlli di `filtra.py verifica` segnalano le omissioni.

## Dati del guardaroba
Servono l'elenco dei capi e i loro colori. Cercalo a runtime nella cartella del consulente di immagine su OneDrive, `7.Claude/3.GuardaRoba` (sottocartella `1.ConsulenteImmagine`), con gli strumenti OneDrive o i file locali. Se non lo trovi, chiedi una volta all'utente dove sta. Leggilo solo in locale; mai scriverne il contenuto nel repo, in un'issue, in una PR o in messaggi a servizi esterni. Se non è disponibile o è vuoto, dillo, salta i principi e il doppione e non inventare capi.

## Come si applicano: sotto il voto, mai come filtri
Non nascondono candidati e non si passano ai sub-agenti: restituiscono tutti i capi pertinenti. Le applica il principale al passo 5, a **ogni** candidato idoneo, confrontandolo con il guardaroba:
- **Voto base:** solo qualità oggettiva (colore, specifiche, composizione, taglia, prezzo). Non tiene conto di gradimento, abbinamento, complementarietà né doppione. La soglia 7 vale sul voto base.
- **Abbinamento (bonus fino a +1):** se il capo si abbina facilmente a più capi presenti. Motivo scritto con i capi (`abbina_a`: nomi esatti dal guardaroba). Nessun abbinamento reale: bonus 0 e `abbina_a` vuoto.
- **Complementarietà (malus fino a -1):** se il capo è simile a uno già posseduto (stesso tipo e colore vicino, funzione sovrapposta). Motivo con il capo (`simile_a`: nome esatto). Se `simile_a` è compilato, il malus non può essere 0.
- **Doppione (malus fisso -1, sempre attivo, senza esclusione):** stesso tipo di capo e stesso colore di un capo posseduto. Non si scarta e non si chiede: resta in gara con malus -1, motivo "doppione di <capo>, malus -1". In `voti.jsonl`: `malus` -1, `presente` true, `simile_a` il capo; `esito` `mostrato` se il voto base supera la soglia 7, mai `escluso` per il solo doppione. Frasi come "già presente" o "cammello già presente" non sono un motivo di esclusione.
- **Ordine:** voto base + bonus + malus; il totale va accanto al voto.

Bonus e malus sono voci separate sotto il voto, ognuna col motivo. Il gradimento per tipologia (+1,5 / +1 / +0,5 / 0) esiste solo per i maglioni (`maglioni.md`).

## Controllo
`filtra.py verifica` (passo 5) segnala `simile_a` senza malus, `presente` senza malus -1, doppioni esclusi e `abbina_a` senza bonus: correggi `voti.jsonl` prima di consegnare.
