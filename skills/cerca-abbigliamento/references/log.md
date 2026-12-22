# Log della ricerca

Un solo file `.md` per ricerca, scritto da `scripts/log-ricerca.py` (il modello non scrive il log a mano). Si crea solo se l'utente ha risposto sì alla domanda del passo 2 di SKILL.md, valida per quella ricerca soltanto: nessuna preferenza salvata.

## Come si lancia (passo 8)
Un solo comando Bash, dopo aver consegnato i risultati:
`python3 -I "${CLAUDE_SKILL_DIR}/scripts/log-ricerca.py" --titolo '<titolo breve della ricerca>' --da <inizio ricerca ISO 8601 UTC> --contatori <cartella contatori del passo 3> [--cartella <cartella dei .jsonl, se diversa>] --param capo='<tipo di capo>' --param genere=<uomo|donna> --param negozi='<elenco scelto>' --param colori='<modalità 1-4 e palette>' --param esclusioni='<elenco>' --param specifiche=<si|no> --param priorita='<elenco>' --param principi='<elenco>' --param output=<tabella|grezzo> --param apify='<provato: costo X USD | non disponibile: motivo | fallito: motivo>' --param taglia='<taglie cercate, es. L, XL, 52, 54, oppure no>' --param budget=<si|no> --risultati <n> [--sequenziale]`
- `--da` è l'orario UTC annotato all'inizio della ricerca (passo 2): serve a leggere solo i messaggi di questa ricerca.
- `budget` si passa solo come `si` o `no`: mai il valore (nel log compare "impostata"/"non impostata"). `taglia` si passa con le sole taglie cercate (per esempio `L, XL, 52, 54`; `no` se non c'è): il log le scrive, così si verifica cosa hanno filtrato gli script. Mai altro (nessun dato personale). Lo script nasconde `--taglia`, `--budget`, `size`, `price_to` nei comandi e negli URL registrati.
- `--sequenziale` solo se la ricerca è stata fatta senza sub-agenti.

## Cosa scrive
Plugin (versione), parametri (scelte dei menu: negozi, colori, esclusioni, specifiche, priorità e principi, output; taglia: le taglie cercate; budget solo "impostata"), modelli (principale e sub-agenti), skill e connettori usati, sub-agenti lanciati, tabelle Operazioni (metodo di lettura, letti, idonei, scarti per motivo, pagine, stop, chiamate, tentativi, crediti Firecrawl, costo Apify, durata, errore) e Ripieghi (catena dei metodi provati e quale ha funzionato), Filtri per negozio (trovati, idonei, scartati con motivo, elenco dei capi scartati: da `candidati.json` di `filtra.py`), Voti (qualità, abbinamento, complementarietà, doppione, voto base, bonus, malus, totale senza tetto, esito mostrato, escluso o non_valutato, motivo: da `voti.jsonl`), Copertura (ogni idoneo del filtro ha un voto o uno scarto motivato; `SENZA ESITO` e gli id se no), Costi (crediti Firecrawl contati dalle trascrizioni accanto ai dichiarati, costo Apify e totale in euro degli strumenti a pagamento, con tariffe indicative `--eur-credito` e `--usd-eur`; poi il costo dei token di Claude in euro ai prezzi di listino dell'API e il totale con i token: con un abbonamento i token non sono una spesa in più), Controlli per negozio (file contatori presente o MANCANTE, idonei e scarti `altro`, cioè capi di tipo sbagliato, azioni registrate), Azioni (ogni chiamata di strumento della sessione principale e di ogni sub-agente, con ora, bersaglio ed esito), Consumo (token reali per sessione e sub-agente e totale, letti dalle trascrizioni di Claude Code), Totali.

## voti.jsonl
Il principale lo scrive **sempre** nella cartella dei contatori al passo 5 (una riga JSON per **ogni idoneo** del filtro, esclusi compresi; `filtra.py verifica` controlla che non ne manchi nessuno): `id` (quello del filtro), `negozio`, `titolo`, `qualita` (0-10), `abb` (abbinamento 0-1), `abbina_a`, `simile_a`, `presente`, `bonus` (gradimento), `motivo`, `esito` (`mostrato` o `escluso`), `motivo_esclusione`. `filtra.py verifica` aggiunge `comp`, `dop`, `base` e `totale`: lancialo prima del log. Mai prezzi o budget. Per i capi mostrati, campi facoltativi per Notion (il log li ignora): `fit`, `colore`, `contesto`, `effetto`, `rischi`, `abbinamenti`, `taglie` (vedi `notion.md`). Gli idonei senza riga compaiono nel log come `SENZA ESITO`. Se il file manca, il log scrive "non disponibile" nella sezione Voti. Ogni dato non ricavabile dalle trascrizioni o dai file è "non disponibile": mai inventato.

## Dove
Nome `yyyymmdd_hhmm_nome_ricerca.md` (trattini bassi tra le parole del nome), ora Europe/Rome dell'inizio; se esiste, `_2`, `_3`: non sovrascrive mai. Cartella, in ordine:
1. OneDrive `7.Claude/3.GuardaRoba/2.LogFileRicerche` (creata se manca).
2. Se OneDrive non è raggiungibile: `7.Claude/3.GuardaRoba/1.ConsulenteImmagine/ricerca/` o, in mancanza, `~/cerca-abbigliamento-log/`.
Lo script stampa `LOG: <percorso>` oppure `LOG ripiego: <percorso> (<motivo>)`. **Nel ripiego di' all'utente il percorso esatto a fine ricerca.** Se stampa `LOG non scritto: <motivo>`, scrivi una riga all'utente con il motivo; mai bloccare o ripetere la ricerca per il log.

## Privacy
Mai budget, prezzi dei capi, nomi o altri dati personali: nel log solo conteggi, parametri tecnici e il fatto che un filtro era impostato.

## Senza trascrizioni (non Claude Code)
Il log si scrive lo stesso, con Operazioni, Ripieghi e Controlli dai contatori; Azioni e Consumo risultano "non disponibili" e l'avviso è scritto nel file.
