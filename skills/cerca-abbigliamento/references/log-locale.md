# Log locale (facoltativo)

Leggi questo file solo se esiste `~/.claude/hooks/log-ricerca.sh`, a fine ricerca della skill `cerca-abbigliamento`.

Eseguilo con un solo comando Bash, una chiamata per negozio e una per la ricerca; se fallisce, salta senza dirlo. Mai taglia, budget o altri dati personali: lo script scarta le chiavi non previste.
- Negozio: `log-ricerca.sh negozio negozio=<nome> letti=<n> idonei=<n> scarti_slim=<n> scarti_fibre=<n> scarti_polo=<n> scarti_taglia=<n> scarti_budget=<n> scarti_colore=<n> scarti_altro=<n> pagine=<n> stop=<K|pagine|finiti|errore> chiamate=<n> crediti_fc=<n> via=<via di lettura> token=<token del sub-agente, solo se li vedi>`
- Ricerca: `log-ricerca.sh ricerca capo=<tipo di capo> colori_modo=<1-4> negozi=<elenco> secondi=<durata> risultati=<n>`

Se la ricerca è stata sequenziale (senza sub-agenti), scrivilo.
