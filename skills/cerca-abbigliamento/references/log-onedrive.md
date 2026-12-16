# Log della ricerca su OneDrive

Si scrive **sempre**, a fine ricerca della skill `cerca-abbigliamento`, dopo aver consegnato i risultati all'utente. Un solo file per ricerca.

## Dove
- Cartella: `7.Claude/3.GuardaRoba/2.LogFileRicerche` (nella radice di OneDrive). Se manca, creala.
- Nome: `yyyymmdd_capo.md`. Data di oggi; `capo` = tipo di capo in minuscolo, senza accenti, spazi come `-` (es. `20261216_pantaloni-chino.md`). Se il file esiste già, aggiungi `_2`, `_3`, ... Non sovrascrivere mai un log.

## Come
1. Se il connettore OneDrive è disponibile, crea il file con il suo strumento di creazione file.
2. Se non è disponibile o fallisce, ripiego: leggi `${CLAUDE_SKILL_DIR}/references/log-locale.md` e seguilo (solo se esiste `~/.claude/hooks/log-ricerca.sh`).
3. Se non funziona nessuno dei due, scrivi all'utente una riga: `log non scritto (motivo)`. Mai bloccare o ripetere la ricerca per il log.

## Contenuto del file
Markdown, con queste sezioni, in quest'ordine:

```
# Ricerca <capo> – <yyyy-mm-dd>

## Plugin
- versione: <versione di .claude-plugin/plugin.json, cercato due cartelle sopra questa skill; "sconosciuta" se non leggibile>

## Parametri
- capo: <tipo di capo>
- genere: <uomo|donna>
- negozi: <elenco scelto>
- colori: <modalità 1-4> – <palette usata>
- esclusioni: <elenco>
- taglia, budget: sì/no impostati (mai i valori)

## Operazioni
| negozio | via di lettura | letti | idonei | scarti (slim/fibre/polo/taglia/budget/colore/altro) | pagine | stop | chiamate | crediti Firecrawl | durata (s) | errore | letto (car., stima) | esito |
|---|---|---|---|---|---|---|---|---|---|---|---|---|

- Le righe di Operazioni e Ripieghi si ottengono con `python3 -I "${CLAUDE_SKILL_DIR}/scripts/contatori.py" somma <cartella> --log` (cartella dei contatori del passo 3 di SKILL.md); non riscriverle a memoria.
- durata: dalla riga `agente` di `token-sessione.py` (misurata, solo Code); senza, `-`.
- errore: codice o parola riportata dal sub-agente (es. `403`, `429`, `captcha`, `strumento negato`); `-` se nessuno.
- letto: stima, vedi `log-token.md`; in Code, dove ci sono i token veri, `-`.

## Ripieghi
Una riga per ogni livello di lettura provato e fallito, nell'ordine; il livello riuscito chiude la catena. Se nessun negozio ha ripiegato, scrivi `nessuno`.
| negozio | ordine | livello/strumento | esito (ok o codice errore) |
|---|---|---|---|

## Totali
- risultati mostrati: <n>
- durata: <secondi>
- sub-agenti: <sì|no (sequenziale)>
- modello: <modello usato dal principale e dai sub-agenti; da `token-sessione.py` in Code, altrimenti quello che conosci o `sconosciuto`>

## Consumo
<tabella `voce | valore | tipo | metodo`, compilata secondo log-token.md>

Limiti: <riga fissa di log-token.md>
```

## Consumo e token
Leggi `${CLAUDE_SKILL_DIR}/references/log-token.md` e compila la sezione `## Consumo` come descritto. In chat i token reali non sono visibili: ogni valore ha il tipo misurato, contato, stimato o dichiarato. Mai un valore senza tipo, mai precisione inventata.

## Privacy
Mai taglia, budget, prezzi dei capi, nomi o altri dati personali: nel log solo conteggi, parametri tecnici e il fatto che un filtro era impostato.
