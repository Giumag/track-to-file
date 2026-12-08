# Guida rapida macOS

## Requisiti

Serve macOS con Python **3.10, 3.11, 3.12, 3.13 o 3.14**. È consigliato Python 3.13.

Puoi installarlo dal sito ufficiale Python oppure, se usi Homebrew:

```bash
brew install python@3.13
```

Non è obbligatorio installare FFmpeg o Deno manualmente: durante il primo setup l'app prova a prepararne una copia locale tramite spotDL.

## Primo avvio

1. Estrai completamente lo ZIP.
2. Apri la cartella estratta nel Finder.
3. Fai doppio click su `START.command`.
4. Se macOS mostra un avviso, leggi la sezione Diagnosi prima di procedere.
5. Attendi la prima configurazione. Il Terminale crea `.venv`, installa le dipendenze e apre il browser.

L'interfaccia sarà disponibile su:

```text
http://127.0.0.1:5050
```

Gli avvii successivi sono molto più rapidi: non viene reinstallato nulla finché `requirements.txt` non cambia.

## Diagnosi: archivio o launcher segnalato come danneggiato

Prima di eseguire il codice, verifica l'archivio scaricato. Da Terminale:

```bash
cd "$HOME/Downloads"
shasum -a 256 Spotify_MP3_Web_App_v3.7_VERIFICATO.zip
unzip -t Spotify_MP3_Web_App_v3.7_VERIFICATO.zip
```

Confronta l'hash con quello pubblicato insieme allo ZIP. Se non coincide, riscarica l'archivio. Se coincide, ma Finder non riesce a estrarlo, prova l'estrazione in una cartella nuova:

```bash
unzip -n Spotify_MP3_Web_App_v3.7_VERIFICATO.zip -d "$HOME/Downloads/Spotify_MP3_v37_clean"
cd "$HOME/Downloads/Spotify_MP3_v37_clean/spotify_to_mp3_web_v3_7"
shasum -a 256 -c MANIFEST_SHA256_V3_7.txt
```

Se il problema riguarda solo i permessi o l'associazione dei file `.command`, e non un avviso di malware o manomissione, puoi usare il Terminale dalla cartella verificata:

```bash
/bin/bash ./START.command
```

Il codice è distribuito come sorgente e script, non come applicazione `.app` firmata/notarizzata. Se macOS segnala malware o software danneggiato, non forzare l'apertura: identifica il nome esatto del file e consulta https://support.apple.com/it-it/102445. Non disabilitare Gatekeeper e non rimuovere ricorsivamente gli attributi di quarantena. Se si tratta soltanto di uno sviluppatore non identificato, segui la procedura Apple per le eccezioni individuali solo dopo aver verificato origine e integrità.

## Utilizzo

1. Incolla un link Spotify di un brano, album, EP, compilation, playlist o artista.
2. Controlla titolo e copertina nell'anteprima.
3. Premi **Scarica**.
4. Al termine premi **Apri nel Finder**.

Gli MP3 vengono salvati in:

```text
downloads/Nome contenuto/
```

Lo ZIP viene creato soltanto quando premi **Crea ZIP su richiesta** e non rimane dentro `downloads`.

## Metadata su macOS

Gli MP3 includono, quando disponibili, titolo, artista, album, numero traccia, anno, durata e copertina. La tabella della web app mostra questi campi e macOS aggiorna l'indice Spotlight dopo il download.

Finder non offre sempre le stesse colonne musicali di Esplora file di Windows nella vista elenco. I tag restano comunque dentro gli MP3 e sono leggibili da Quick Look, dalla finestra **Ottieni informazioni**, dall'app Musica e da altri player compatibili.

## Ripristino

Se l'app smette di avviarsi, fai doppio click su:

```text
REPAIR.command
```

Questo ricrea `.venv` senza eliminare la cartella `downloads`.

## Chiusura

Torna nella finestra Terminale e premi:

```text
CTRL+C
```
