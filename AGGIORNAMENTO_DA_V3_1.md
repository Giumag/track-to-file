# Aggiornamento dalla v3.1 alla v3.2

La v3.2 aggiunge il supporto macOS mantenendo Windows.

## Aggiornamento di una cartella esistente

1. Chiudi l'app con `CTRL+C`.
2. Copia nella vecchia cartella i file della v3.2.
3. Sovrascrivi i file esistenti.
4. Non eliminare `downloads` e `.runtime`.
5. Su macOS avvia `START.command`; su Windows continua a usare `START.bat`.

Se stai spostando il progetto da Windows a Mac, non copiare `.venv`: il launcher macOS ne creerà uno compatibile. La cartella `downloads` può invece essere copiata normalmente.
