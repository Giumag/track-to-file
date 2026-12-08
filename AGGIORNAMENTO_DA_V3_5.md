# Aggiornamento v3.5 → v3.6 (senza perdere MP3)

## Prima di aggiornare

1. Chiudi la web app (`CTRL+C` nella finestra del launcher) e attendi la chiusura dei job.
2. **Fai un backup esterno** della cartella `downloads/` e del file `.runtime/download_index.json`, oltre a eventuali cartelle personalizzate che contengono MP3. Non considerarli compresi nello ZIP dell'aggiornamento.
3. Estrai l'archivio v3.6 **in una cartella separata**. Verifica che contenga `VERSION` con `3.6`.

## Installazione Windows 10/11 e macOS

Nella cartella estratta apri `spotify_to_mp3_web_v3_6`. Copia **il contenuto** sopra l'attuale cartella del programma, scegliendo di **sostituire i file con lo stesso nome**, ma **non cancellare prima la cartella originale**. Non sostituire o azzerare i tuoi dati personali: conserva `downloads/`, `.runtime/`, `.venv/` e ogni destinazione musicale personalizzata. Se il gestore file propone di unire cartelle, uniscile senza rimuovere i dati già presenti.

I file significativi aggiornati sono `app.py`, `static/app.js`, `static/style.css`, `templates/index.html`, `VERSION`, `README.md`, `CHANGELOG.md` e nuovi test/documenti. `requirements.txt`, `bootstrap.py`, avvii Windows/macOS e `track_matcher.py` sono identici alla v3.5. **Non eliminare `.venv/`**: non serve reinstallare le dipendenze per questo aggiornamento.

Riavvia `START.bat` (Windows) o `START.command` (macOS). Se una scheda era già aperta, aggiorna con **Ctrl+F5** (Windows) oppure **Cmd+Shift+R** (macOS) per escludere ulteriori cache del browser.

## Controlli pratici consigliati

1. Apri `http://127.0.0.1:5050` e verifica l'indicazione **v3.6** in alto.
2. Usa una **cartella di destinazione nuova e vuota**, senza toccare la musica esistente.
3. Incolla il link di un album/playlist che possiedi il diritto di scaricare e premi **Scarica → Avvia download**.
4. Dopo la lettura di Spotify, **tutta la lista attesa deve apparire** prima che gli MP3 siano pronti. Controlla Titolo, Artista, Album, Durata e Stato.
5. Verifica i filtri **Tutte / Da completare / MP3 pronti** e la barra di avanzamento.
6. Aggiorna la stessa scheda durante un download: il pannello dovrebbe riagganciarsi al job ancora attivo; non dovrebbe partire un secondo download.
7. Al termine controlla il rapporto `N/N`, la presenza reale di file e i pulsanti di apertura cartella/ZIP on demand. Su contenuti incompleti prova **Riprova mancanti**.

**Non usare la funzione Elimina come prova con la tua libreria personale.** Per un test di sicurezza usa una cartella apposita con MP3 di prova e un file estraneo da preservare; l'app evita la cancellazione massiva e può lasciare intatti file senza identità sufficientemente verificabile.

## Test automatizzati opzionali (per sviluppatori)

Dal terminale, nella cartella del progetto:

```bash
python tests/test_v35_matching.py
python tests/test_v35_helpers.py
python tests/test_v35_frontend_static.py
python tests/test_v36_regressions.py
node --check static/app.js
```

Il test `python tests/browser_smoke_v36.py` richiede **Playwright e Chromium installati a parte**; il pacchetto non li installa perché non servono all'app. Il browser test usa risposte API **simulate** e non scarica musica.

## Limiti dei test e compatibilità

Sono stati eseguiti test statici, di unità e un browser smoke test con sorgenti simulate. Non sono stati effettuati download online reali né prove Windows/macOS end-to-end nell'ambiente di sviluppo. Non è possibile garantire una sorgente per ogni brano Spotify.
