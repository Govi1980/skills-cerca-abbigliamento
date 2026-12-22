# Guardaroba: abbinamento, complementarità e doppione (ogni tipo di capo)

Vale per qualsiasi capo cercato (pantaloni, giacche, camicie, scarpe, maglioni, ecc.), non solo per i maglioni. Si legge al passo 2, prima di mostrare le domande, e al passo 5, prima di dare i voti. Per gli articoli che non sono capi (gadget, elettronica) non si usa.

## Due principi, chiesti sempre
Prima di cercare chiedi all'utente, per ogni ricerca di capi, due domande a scelta singola `Sì` / `No`. Non si applicano mai in automatico: senza risposta non si cerca.
- **Complementarietà:** penalizza il capo simile a uno già posseduto (fino a -1 sul voto base).
- **Abbinamento:** premia il capo che si abbina facilmente a più capi posseduti (fino a +1 sul voto base).

Le due domande vanno nello stesso giro delle altre domande iniziali. Lo strumento di domande ammette al massimo 4 domande per chiamata: se la schermata è piena, mettile in una schermata a parte, titolo "Guardaroba (1 di 1)". Per i maglioni si uniscono alle domande di `maglioni.md` (che restano su più schermate, sempre max 4 per chiamata). Controlla che compaiano entrambe.
Un principio a `No` non si applica: non si compilano i suoi campi (`abbina_a` per l'abbinamento, `simile_a` per la complementarietà) e lo si scrive nei "Criteri usati". Un principio a `Sì` va applicato a tutti i candidati: i controlli di `filtra.py verifica` segnalano le omissioni.

## Dati del guardaroba
Servono l'elenco dei capi e i loro colori. Cercalo a runtime nella cartella del consulente di immagine su OneDrive, `7.Claude/3.GuardaRoba` (sottocartella `1.ConsulenteImmagine`), con gli strumenti OneDrive o i file locali. Se non lo trovi, chiedi una volta all'utente dove sta. Leggilo solo in locale; mai scriverne il contenuto nel repo, in un'issue, in una PR o in messaggi a servizi esterni. Se non è disponibile o è vuoto, dillo, salta i principi e il doppione e non inventare capi.

## Come si applicano: abbinamento, complementarietà e doppione nel voto base
Non nascondono candidati e non si passano ai sub-agenti: restituiscono tutti i capi pertinenti. Le applica il principale al passo 5, a **ogni** candidato idoneo, confrontandolo con il guardaroba:
- **Voto base** = qualità oggettiva (colore, specifiche, composizione, taglia, prezzo) **+ abbinamento + complementarietà + doppione**. La soglia 7 vale sul voto base così calcolato.
  - **Abbinamento (fino a +1):** se il capo si abbina facilmente a più capi presenti. Motivo con i capi (`abbina_a`: nomi esatti dal guardaroba). Nessun abbinamento reale: 0 e `abbina_a` vuoto. In `voti.jsonl`: `abb` (0 a 1).
  - **Complementarietà (fino a -1):** se il capo è simile a uno già posseduto senza essere un doppione (stesso tipo, colore vicino, funzione sovrapposta). Motivo con il capo (`simile_a`). In `voti.jsonl`: `comp` (0 a -1). Se `simile_a` è compilato e non è un doppione, `comp` non può essere 0.
  - **Doppione (-1, sempre attivo):** stesso tipo di capo e stesso colore di un capo posseduto. Non si chiede e non si scarta come doppione: il -1 entra nel voto base, motivo "doppione di <capo>, -1". In `voti.jsonl`: `dop` -1, `presente` true, `simile_a` il capo; non prende anche `comp`. Se col -1 il base scende sotto 7, vale la soglia come per ogni capo; mai `escluso` perché è "già presente". Frasi come "cammello già presente" non sono un motivo di esclusione.
- **Voto finale** = voto base (con abbinamento, complementarietà e doppione) + bonus di gradimento (solo maglioni, `maglioni.md`). Mostra il finale accanto al voto, con le voci e i motivi sotto la riga.

In `voti.jsonl`, `base` è già comprensivo di `abb`, `comp` e `dop`; `bonus` contiene solo il gradimento; `malus` non si usa più (omesso).

## Controllo
`filtra.py verifica` (passo 5) segnala `simile_a` (se non doppione) senza `comp`, `presente` senza `dop` -1, doppioni esclusi perché doppioni (o con base almeno 7) e `abbina_a` senza `abb`: correggi `voti.jsonl` prima di consegnare.
