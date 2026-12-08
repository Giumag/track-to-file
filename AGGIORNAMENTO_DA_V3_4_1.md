# Aggiornamento dalla v3.4.1 alla v3.5

La v3.5 cambia in profondità **solo il motore di ricerca/verifica delle tracce**. Destinazioni, strutture, naming `NN Titolo.mp3`, selettore cartella e compatibilità dell'indice v3.4.1 restano preservati. `requirements.txt` è invariato.

## Prima di aggiornare

Chiudi l'app con `CTRL+C` e fai un backup della musica e dell'indice. Non serve eliminare `.venv`.

Windows (Prompt dalla cartella del progetto):

```bat
mkdir BACKUP_v3_4_1
xcopy "downloads" "BACKUP_v3_4_1\downloads\" /E /I /H /Y
if exist ".runtime\download_index.json" copy /Y ".runtime\download_index.json" "BACKUP_v3_4_1\download_index.json"
```

macOS/Linux:

```bash
mkdir -p BACKUP_v3_4_1
cp -a downloads BACKUP_v3_4_1/
[ -f .runtime/download_index.json ] && cp .runtime/download_index.json BACKUP_v3_4_1/
```

## Aggiornamento

1. Estrai lo ZIP v3.5 in una cartella temporanea.
2. Copia i file della v3.5 **sopra** l'installazione v3.4.1.
3. Non cancellare `downloads/`, `.runtime/` o `.venv/`.
4. Avvia con `START.bat` su Windows o `START.command` su macOS.
5. Controlla la pillola in alto: `Deno ✓` è lo stato consigliato. Se compare `Deno ⚠`, esegui `REPAIR.bat`/`REPAIR.command` per ritentare la configurazione del runtime.

## Cosa aspettarsi

Prima del download la v3.5 crea un manifest delle tracce Spotify attese. Per ogni traccia assente cerca più candidati, conserva fino a cinque sorgenti validate e accetta soltanto quelle che superano i controlli rigorosi. Gli errori transitori di ricerca vengono ritentati una volta senza abbassare le soglie. La pagina mostra `presenti/attese`; se non raggiunge il totale, il risultato viene dichiarato **parziale** e puoi usare **Riprova mancanti**.

Se usi **Ordine playlist per nome e tag**, la v3.5 mantiene i metadata Spotify originali durante la ricerca e applica numero/album della playlist soltanto dopo il matching. Questo evita che il nome della playlist venga scambiato per l’album reale durante la scelta della sorgente.

I file già presenti non vengono cancellati né rinominati in massa durante l'aggiornamento. I vecchi MP3 senza identità Spotify completa vengono preservati e riconosciuti, quando possibile, tramite ISRC o matching metadata molto restrittivo.

## Test consigliato dopo l'aggiornamento

Usa prima una playlist piccola di cui conosci bene tutte le versioni. Controlla che il contatore arrivi a `N/N`, che eventuali versioni live/remix/clean non vengano confuse con la versione Spotify e che **Riprova mancanti** lavori soltanto sulle voci rimaste. Poi prova una playlist più grande e, se usi la numerazione playlist, includi anche una traccia presente due volte.
