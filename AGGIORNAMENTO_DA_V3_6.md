# Aggiornamento v3.6 → v3.6.1

Chiudi il server. Esegui una copia di sicurezza di `downloads/`, `.runtime/download_index.json` e delle cartelle musicali personalizzate. Estrai e verifica lo ZIP in una cartella nuova. Copia i file del progetto sopra quelli della tua installazione, senza eliminare o sostituire `.runtime/`, `downloads/` e `.venv/`. Non usare sincronizzazione con cancellazione.

Su macOS verifica prima l'hash esterno e il manifest interno; consulta `GUIDA_MACOS.md`. Se il problema è solo l'associazione o i permessi di un file `.command`, dalla cartella del progetto verificato puoi avviare `/bin/bash ./START.command`. Non ignorare avvisi malware/manomissione. Su Windows avvia `START.bat`.

Le dipendenze non cambiano, perciò un ambiente sano non richiede reinstallazione. Se è inutilizzabile, il bootstrap lo ricrea e installa le dipendenze, senza toccare la musica o l'indice. Non usare REPAIR se l'avvio normale funziona.

I controlli di matching, naming, ZIP on demand, manifest Spotify e fallback rimangono in vigore. Un aggiornamento esplicito dei metadata salta la cache dell'anteprima. Durante il job la visibilità di un nuovo MP3 può essere ritardata di alcuni secondi; la verifica finale non usa la cache di polling.
