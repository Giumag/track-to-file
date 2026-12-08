# Aggiornamento v3.6.1 → v3.7

1. Chiudi il server e attendi la fine di eventuali download/esportazioni.
2. Fai una copia di sicurezza di `downloads/`, `.runtime/download_index.json` e delle cartelle musicali personalizzate. Non cancellare l'installazione esistente.
3. Estrai lo ZIP v3.7 in una cartella separata; controlla `MANIFEST_SHA256_V3_7.txt` prima di sovrapporre i sorgenti.
4. Copia i file del progetto aggiornato sopra l'installazione esistente, conservando `.venv/`, `downloads/` e `.runtime/`. Il pacchetto contiene solo i rispettivi file segnaposto `.keep`, non contiene MP3, indice o configurazioni personali.
5. Avvia `START.command` (macOS) o `START.bat` (Windows). Non è necessario ricreare l'ambiente virtuale: `requirements.txt` è invariato. Se il browser mostra la vecchia UI, ricarica completamente (Cmd+Shift+R / Ctrl+F5).
6. Dopo un download, premi **Salva in altri formati**, scegli un formato e tutte le tracce oppure una singola traccia. La cartella esportata è separata nella destinazione originale; aprila dal pulsante dedicato. Non è necessario creare uno ZIP.

## Test consigliato sul tuo computer

Ripeti in due cartelle vuote la stessa playlist di 10–20 tracce, con le stesse impostazioni, v3.6.1 e v3.7. Confronta tempo totale, copertura e correttezza degli audio; la rete e la disponibilità dei provider possono variare. Prova anche un brano problematico, una playlist numerata con ripetizioni, una conversione WAV e un'esportazione di tutti i brani in FLAC. Non usare contenuti privi dei diritti necessari.

## Diagnosi

Se macOS indica che il file è danneggiato, segui `GUIDA_MACOS.md`: verifica ZIP e manifest, usa `/bin/bash ./START.command` solo dopo aver verificato l'archivio. Non disattivare Gatekeeper. Se FFmpeg non è disponibile, esegui il ripristino normale. La v3.7 non è stata notarizzata né collaudata su macOS/Windows reali in questo ambiente.
