# Aggiornamento dalla v3.3 alla v3.4.1

La serie v3.4 introduce la scelta della destinazione e della struttura dei file prima di ogni download, mantenendo compatibilità con la libreria v3.3.

## Novità principali

- nuova finestra in-page **Destinazione e struttura** aperta dal pulsante **Scarica**;
- cartella base configurabile, con `downloads` dell'app come valore predefinito;
- selettore cartella nativo su Windows e macOS, più campo percorso manuale come fallback;
- sei strutture: Cartella contenuto, File direttamente, Album, Artista, Artista/Album, Contenuto/Artista/Album;
- anteprima visuale ad albero prima dell'avvio;
- naming finale `NN Titolo.mp3` basato sul numero traccia ID3;
- naming multi-disco `D-NN Titolo.mp3` per evitare collisioni tra dischi;
- per le playlist l'opzione avanzata può usare la posizione playlist nel nome file;
- indice esteso per distinguere lo stesso link scaricato con destinazioni/strutture diverse;
- manifest dei file per evitare che ZIP, tabella o cancellazione coinvolgano MP3 estranei nelle cartelle condivise;
- launcher Windows allineato alla documentazione: accetta Python 3.10, 3.11, 3.12, 3.13 e 3.14.

## Compatibilità con la v3.3

Le vecchie voci di `.runtime/download_index.json` restano leggibili. La combinazione storica `downloads/<Nome contenuto>/` continua a usare la chiave precedente per lo stesso link Spotify. Non è richiesta una migrazione manuale dell'indice.

La v3.4 **non introduce una nuova rinomina massiva all'avvio** per convertire tutta la libreria esistente al formato `NN Titolo.mp3`. I vecchi MP3 restano quindi intatti durante il semplice aggiornamento. La nuova convenzione viene applicata ai file associati ai download/retry gestiti dalla v3.4. L'eventuale vecchia migrazione v3.1 già prevista dalle versioni precedenti mantiene il proprio comportamento storico.

## Aggiornamento sicuro

1. Chiudi l'app con `CTRL+C`.
2. Fai una copia di sicurezza della cartella del progetto, oppure almeno di `downloads/` e `.runtime/download_index.json`.
3. Copia i file della v3.4.1 sopra l'installazione v3.3.
4. **Non cancellare** `downloads/`, `.runtime/` o `.venv/`.
5. Avvia `START.bat` su Windows oppure `START.command` su macOS.

`requirements.txt` non cambia rispetto alla v3.3, quindi un ambiente `.venv` valido non richiede reinstallazione delle dipendenze soltanto per questo aggiornamento.

## Nota sulle destinazioni personalizzate

Quando scegli una cartella condivisa, l'app conserva nell'indice l'elenco relativo degli MP3 associati al download. Il pulsante di eliminazione rimuove soltanto quei file e non elimina la cartella base scelta. Le cartelle dedicate `Cartella contenuto` e `Contenuto/Artista/Album` continuano invece a poter essere eliminate come unità singole dopo conferma esplicita.


## Correzioni incluse in v3.4.1

- selettore cartella con percorso specifico per Windows 10 e fallback automatici;
- correzione `1-02 Titolo.mp3` sugli album monodisco;
- riconoscimento del totale dischi ID3 (`1/1`, `1/2`);
- destinazione/struttura ricordate localmente dopo un avvio riuscito;
- messaggi della finestra pre-download più chiari.

Non viene eseguita alcuna rinomina massiva all'avvio. Se hai già un album v3.4 con nomi `1-01`, `1-02` ma realmente monodisco, dopo l'aggiornamento puoi riavviare **lo stesso link** con la stessa destinazione/struttura: i file già presenti vengono riutilizzati e la normalizzazione finale applica il nome corretto senza richiedere una migrazione globale.
