# Aggiornamento dalla v3.2 alla v3.3

La v3.3 migliora la gestione delle tracce che spotDL non riesce a trovare o scaricare al primo tentativo.

## Novità

- usa più provider audio in cascata: YouTube Music, YouTube e Piped;
- riprova automaticamente le tracce fallite con priorità e query alternative;
- mostra chiaramente quanti brani sono rimasti mancanti;
- aggiunge il pulsante **Riprova mancanti**;
- al primo avvio dopo l'aggiornamento ricontrolla una sola volta spotDL, FFmpeg e Deno;
- dagli avvii successivi torna all'avvio rapido.

## Installazione

1. Chiudi l'app con `CTRL+C` nella finestra Terminale.
2. Copia il contenuto della cartella v3.3 sopra la v3.2.
3. Non cancellare `.venv`, `.runtime` e `downloads`.
4. Avvia `START.command` su macOS oppure `START.bat` su Windows.

Il primo avvio dopo l'aggiornamento può richiedere qualche minuto. I successivi saranno rapidi.

## Download parziali già esistenti

Non serve eliminare la cartella. Avvia di nuovo lo stesso link: gli MP3 già presenti vengono saltati e vengono tentati nuovamente soltanto quelli mancanti.
