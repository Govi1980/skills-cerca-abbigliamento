# Consumo nel log: misurato, contato, stimato, dichiarato

Si legge solo al passo "Log della ricerca", se l'utente ha chiesto il log,, per compilare la sezione `## Consumo` di `log-onedrive.md`. In una chat normale di claude.ai il modello **non vede i token reali**: nessuno strumento li espone. Quindi ogni riga del log porta un **tipo** e un **metodo**. Mai mescolare i tipi, mai dare un valore senza tipo.

## Tipi
- **misurato**: numero letto da una fonte che lo riporta (crediti nelle risposte Firecrawl, blocco di utilizzo del sub-agente, trascrizione di Claude Code).
- **contato**: conteggio fatto da chi ha eseguito le chiamate (chiamate, pagine, schede). Esatto se il sub-agente ha tenuto il conto; altrimenti scrivi `-`.
- **stimato**: calcolato con la formula scritta nel log. Ordine di grandezza, non un dato.
- **dichiarato**: comunicato dall'utente, copiato com'è con la sua unità.

## Righe della sezione `## Consumo`
Una tabella `voce | valore | tipo | metodo`, con queste voci, nell'ordine. Una voce non ricavabile ha valore `non disponibile`; mai ometterla, mai inventarla.

1. **crediti Firecrawl** – somma dei crediti riportati dalle risposte Firecrawl, per negozio (colonna già nella tabella Operazioni). Tipo `misurato`; se un sub-agente non li ha riportati, `-`.
2. **chiamate agli strumenti** e **pagine/schede lette** – somma dei contatori dei negozi, dalla riga `TOTALE` di `contatori.py somma` (i contatori sono scritti su file da sub-agenti e script, non riportati in chat). Tipo `contato`.
**Dove ci sono dati veri (riga 6, Claude Code), non scrivere le righe 3 e 4**: scrivi `non scritta: dati misurati disponibili`. Le stime restano solo come ripiego in chat.

3. **contenuto letto (caratteri)** – somma dei `letto` riportati dai sub-agenti (vedi SKILL.md, "Esito per negozio"), più i caratteri delle risposte restituite. Tipo `stimato`: i sub-agenti lo valutano a occhio, arrotondato a 5.000. Se un sub-agente non lo riporta, scrivi quanti negozi mancano.
4. **token di contenuto** – `caratteri / 4` (testo italiano e HTML: circa 3,5-4 caratteri per token), arrotondato a 1.000, scritto `~<n> (stima)`. Tipo `stimato`.
5. **token dei sub-agenti** – il totale (`total_tokens`) del blocco di utilizzo che la piattaforma allega al risultato del sub-agente, se lo vedi davvero; uno per negozio, poi la somma. Tipo `misurato`. Nelle chat di claude.ai di norma il blocco non c'è: scrivi `non disponibile`.
6. **token e durata reali (solo Claude Code)** – se hai uno strumento Bash e `~/.claude/projects` esiste, esegui una volta: `python3 -I "${CLAUDE_SKILL_DIR}/scripts/token-sessione.py" --da <ora di inizio ricerca, ISO 8601 UTC>`. Stampa una riga `totale`, una `principale` e una `agente` per sub-agente (token in, out, cache scritta e letta, messaggi, durata in secondi, modelli; `negozio` è dedotto dal prompt, `-` se incerto). Riporta tutte le righe: una riga di tabella per voce, tipo `misurato` (dalla trascrizione). Usa le durate per la colonna `durata (s)` e i modelli per `modello`. Se stampa `non disponibile` o non hai Bash: `non disponibile`, e valgono le righe 3-5. Senza `--da` il totale include tutta la sessione: scrivilo.
7. **uso dichiarato dall'utente** – `non fornito`, finché l'utente non comunica un valore (vedi sotto). Tipo `dichiarato`.

## Uso reale letto da claude.ai (campo opzionale)
Alla fine del messaggio con i risultati aggiungi una sola riga: «Se vuoi, dimmi l'uso letto su claude.ai (valore e unità, prima e dopo la ricerca) e lo aggiungo al log.» Non insistere e non bloccare nulla in attesa.
Se l'utente risponde, modifica la riga 7 dello **stesso** file di log (non crearne un altro) con: valore e unità come li ha scritti, e se è un singolo valore o una differenza prima/dopo. Non convertire percentuali in token: la pagina può mostrare una percentuale del limite del piano, e il rapporto con i token non è noto.

## Limiti da scrivere nel log (una riga, sempre)
`Limiti: la stima conta il contenuto letto e scritto, non il consumo fatturato: ogni turno rilegge il contesto già accumulato, più istruzioni di sistema, definizioni degli strumenti e ragionamento, quindi il consumo reale può essere molto più alto. I caratteri sono valutati a occhio dal modello. Confronta ricerche tra loro, non con la pagina di utilizzo.`
