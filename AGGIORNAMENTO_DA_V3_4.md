# Aggiornamento dalla v3.4 alla v3.4.1

Questa è una release correttiva e UX. Non cambia `requirements.txt` e non richiede di ricreare `.venv`.

## Cosa corregge

- Su Windows 10 il pulsante **Scegli cartella…** usa prima il selettore Shell di Windows, con fallback WinForms e Tkinter se necessario.
- Su Windows 11 resta preferito il dialog WinForms moderno, con fallback Shell.
- Un album monodisco usa `01 Titolo.mp3`, `02 Titolo.mp3`, ecc. Il prefisso `1-`/`2-` viene mantenuto soltanto per un vero multi-disco.
- I valori ID3 `1/1`, `1/2`, `2/2` vengono interpretati per distinguere correttamente mono e multi-disco.
- La finestra pre-download ricorda l'ultima destinazione e struttura usate con successo e rende più chiaro il comportamento automatico dei nomi.

## Aggiornamento sicuro

1. Chiudi l'app con `CTRL+C`.
2. Fai un backup di `downloads/` e di `.runtime/download_index.json`.
3. Estrai la v3.4.1 in una cartella temporanea.
4. Copia i file della v3.4.1 **sopra** l'installazione v3.4.
5. Non cancellare `downloads/`, `.runtime/` o `.venv/`.
6. Avvia `START.bat` su Windows oppure `START.command` su macOS.

## Album già scaricati con `1-01` su un solo disco

La v3.4.1 non rinomina automaticamente tutta la libreria all'avvio. Per correggere un album interessato senza una migrazione globale, riusa lo stesso link Spotify con la stessa destinazione e struttura: spotDL riutilizza i file già presenti e la normalizzazione finale li porta a `01`, `02`, ecc.

## Test consigliato su Windows 10

Apri un singolo link Spotify, premi **Scarica**, poi **Scegli cartella…** e seleziona una cartella normale dell'utente (per esempio Musica). Se il selettore principale non è disponibile, l'app prova automaticamente i fallback. In caso estremo rimane sempre possibile incollare il percorso manualmente o premere **Usa Downloads**.
