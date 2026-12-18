# Log locale (ripiego)

Ripiego del log OneDrive (solo se l'utente ha chiesto il log) (`log-onedrive.md`): leggi questo file solo se OneDrive non è disponibile o fallisce, e solo se esiste `~/.claude/hooks/log-ricerca.sh`.

Eseguilo con un solo comando Bash, una chiamata per negozio e una per la ricerca; se fallisce, salta senza dirlo. Mai taglia, budget o altri dati personali: lo script scarta le chiavi non previste.
- Negozio: `log-ricerca.sh negozio negozio=<nome> letti=<n> idonei=<n> scarti_slim=<n> scarti_fibre=<n> scarti_polo=<n> scarti_taglia=<n> scarti_budget=<n> scarti_colore=<n> scarti_altro=<n> pagine=<n> stop=<K|pagine|finiti|errore> chiamate=<n> crediti_fc=<n> secondi=<durata negozio> errore=<codice> ripieghi=<catena livello:esito> letto=<caratteri stimati> via=<via di lettura> token=<token del sub-agente, solo se la piattaforma li riporta (tipo misurato)>`
- Ricerca: `log-ricerca.sh ricerca capo=<tipo di capo> colori_modo=<1-4> negozi=<elenco> secondi=<durata> risultati=<n>`

Se la ricerca è stata sequenziale (senza sub-agenti), scrivilo.

Se lo script scarta `secondi`, `errore` o `ripieghi` perché non previsti, nessun problema: la lista delle chiavi consentite sta nello script dell'utente.
