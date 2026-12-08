# Report di verifica — Spotify → MP3 Web App v3.6

**Data:** 22 novembre 2026  
**Origine del codice:** ZIP v3.5 verificato nella conversazione; SHA-256 di partenza `bd3bdb1dc5797d4201ef9c62370dcb28af359ad0b7939854cc818b2dc3759cd9`.  
**Tipo di intervento:** audit di coerenza frontend/backend con regressioni e migliorie conservative.  
**Dati utente:** non presenti e non modificati.

## Bug confermati nel sorgente v3.5

1. `static/app.js` usava **`elapsedEl`** al primo avvio del download, mentre era stato dichiarato soltanto `elapsed`. Questo lanciava un `ReferenceError` dopo che `/api/start` aveva già creato il job, interrompendo la sequenza che apre il pannello e avvia il polling. **Corretto**.
2. `renderFiles()` visualizzava soltanto `data.files`, che conteneva esclusivamente MP3 già scritti. Mancava la lista delle tracce attese dal manifest Spotify. **Corretto** con `data.tracks` e stato per voce.
3. Nella v3.5 `/api/clear` cancellava ricorsivamente le cartelle dedicate: anche contenuti estranei aggiunti a una cartella potevano essere eliminati. **Rimosso** l'uso della cancellazione ricorsiva da questa API; si eliminano solo file che possono essere associati a URL Spotify/ISRC del job.
4. `choose_download_plan` e `update_index_files` usavano un lock separatamente per lettura e scrittura, quindi due job potevano sovrascriversi l'un l'altro gli aggiornamenti. **Corretto** con transazioni sotto un unico lock.
5. La lettura dello stato poteva fallire per un MP3 rinominato tra scansione e lettura. **Corretto** con gestione locale della condizione transitoria.
6. In assenza della cover nell'anteprima, la griglia conservava colonne riservate e la descrizione risultava troppo stretta. **Corretto**.
7. La UI non ripristinava il job dopo ricaricamento della scheda, non distingueva gli stati delle tracce e la barra mostrava un movimento indeterminato anche quando la copertura era nota. **Corretto**.
8. Diversi comandi frontend (annulla, apri cartelle, elimina) non gestivano gli errori di rete con un messaggio coerente. **Corretto** con gestione comune degli errori.

## Nuovo comportamento

- Dopo la creazione del manifest Spotify la UI presenta subito **tutte le voci individuate**, indipendentemente dalla presenza di MP3, con numero, titolo, artista, album, durata, stato e collegamento a MP3 quando esiste.
- Stati dinamici: In attesa, In ricerca, Sorgente trovata, In download, MP3 pronto, Da recuperare, Non recuperata, Metadata mancanti, Non completata.
- Tre filtri: **Tutte**, **Da completare**, **MP3 pronti**.
- Righe distinte per occorrenze ripetute nelle playlist numerate e voci anonime per gap effettivamente noti del manifest (senza titoli inventati).
- Avanzamento visuale reale su `present_count/expected_count` e indicatore indeterminato soltanto prima del manifest.
- Ripristino del pannello dopo re-inizializzazione della scheda tramite `sessionStorage`, senza richiamare `/api/start`.
- Niente migrazione automatica della libreria storica all'avvio.
- CSS/JS con parametro `v=3.6` per ridurre i problemi di cache del browser.

## Test eseguiti davvero

- `python -m py_compile` su backend, bootstrap, matcher e test: **PASS**.
- Test helper v3.5: indice, layout, naming mono/multidisco, manifest, provider e selettore simulato: **PASS**.
- Test matching v3.5: versioni, durata, artista, clean/explicit: **PASS**.
- Test statico frontend: 57 ID HTML unici, 56 riferimenti JavaScript risolti e 6 layout: **PASS**.
- Test v3.6: manifest→payload di stato **prima dell'audio**, gap, playlist con duplicati, associazione file, cancellazione con MP3 estraneo e documenti nella stessa cartella, 24 scritture concorrenti dell'indice: **PASS**.
- `pytest`: 1 test aggregato: **PASS**.
- `node --check static/app.js`: **PASS**.
- `bash -n START.command REPAIR.command`: **PASS**.
- Browser headless Chromium reale con HTML/CSS/JS dell'app e **API simulate**: apertura modale, avvio, elenco tracce prima dei file, stato per riga, filtri, polling, barra percentuale, sessionStorage, ri-inizializzazione della pagina senza seconda chiamata di avvio e zero eccezioni JavaScript: **PASS**.
- Confronto byte-per-byte con v3.5 di `requirements.txt`, `bootstrap.py`, BAT/COMMAND e `track_matcher.py`: **identici**.

Log riproducibile: `TEST_LOG_V3_6.txt`. Test browser opzionale: `tests/browser_smoke_v36.py`; non è una dipendenza dell'app.

## Limiti dei test e rischi residui

**Non testati:** download/retry Spotify/YouTube reali, avvio Flask/Waitress end-to-end in questo container, browser con backend Flask realmente attivo, selettori cartella Windows 10/11 e macOS su macchina reale, FFmpeg/Deno/yt-dlp e integrità degli MP3 personali. L'ambiente non dispone di Flask/Waitress/spotDL installati e non può scaricare dipendenze di rete. I test del backend usano stub locali per i framework; il test Chromium simula le risposte API. I test non dimostrano percentuali di matching o successo su playlist reali.

**Sicurezza dati:** i file senza un'identità Spotify/ISRC riconoscibile possono rimanere dopo «Elimina». Il comando non cancella ricorsivamente la cartella e non è una sostituzione del backup. Un MP3 esterno con tag apparentemente coincidenti non prova crittograficamente l'identità della registrazione.

**Compatibilità dipendenza:** la libreria mantiene `spotdl==4.5.2`; la v4.6.0 uscita nell'ottobre 2026 ha un'architettura diversa e richiederebbe un audit autonomo. Non è stato eseguito un upgrade non verificato.

## File modificati o aggiunti (rispetto a v3.5)

- `AGGIORNAMENTO_DA_V3_5.md`
- `CHANGELOG.md`
- `README.md`
- `TEST_LOG_V3_6.txt`
- `VERSION`
- `app.py`
- `static/app.js`
- `static/style.css`
- `templates/index.html`
- `tests/browser_smoke_v36.py`
- `tests/test_v35_frontend_static.py`
- `tests/test_v36_regressions.py`

Il vecchio `MANIFEST_SHA256_V3_5.txt` è stato sostituito dal manifest della nuova versione, per evitare verifiche hash non valide su sorgenti v3.6.
