# Aggiornamento v3 → v3.1

1. Chiudi l'app con `CTRL+C`.
2. Copia i file della v3.1 sopra la cartella attuale e conferma la sostituzione.
3. Non eliminare `.venv`, `.runtime` e `downloads`.
4. Avvia `START.bat`.

Al primo avvio la v3.1 esegue una migrazione una tantum delle cartelle già scaricate:

- corregge la lettura dei tag ID3 nella tabella web;
- imposta `FolderType=Music` per Esplora file;
- rinomina i file in modo leggibile quando i tag sono presenti;
- ordina le tracce usando disco e numero traccia.

Per una cartella già aperta in Esplora file, chiudila e riaprila tramite il pulsante **Apri cartella** dell'app.
