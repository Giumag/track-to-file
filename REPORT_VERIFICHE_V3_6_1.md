# Report v3.6.1 — 5 dicembre 2026

## Base e diagnosi

ZIP v3.6 originale: hash esterno corrispondente; unzip -t ed estrazione riusciti; permessi eseguibili dei .command presenti. La causa esatta del messaggio macOS non è dimostrata (manca il testo esatto e un Mac reale). La distribuzione contiene sorgenti, non una .app firmata/notarizzata. Vedi GUIDA_MACOS.md per distinguere integrità, permessi, associazione del file e sicurezza. Nessuna disattivazione di Gatekeeper.

## Modifiche

- Launcher macOS: /bin/bash, gestione terminale non interattivo, ripristino invoca la shell esplicitamente. Bootstrap: una ricreazione del venv invalida lo stato di setup e forza l'installazione; protezione contro REPAIR dal venv stesso.
- Cache anteprima 60 s, max 64 chiavi, copie indipendenti; refresh esplicito salta la cache. Il manifest Spotify continua a essere richiesto normalmente.
- Scansione del disco per polling limitata a 3 s durante un job; cambiamento dello scope/stato invalida la cache; nessuna cache terminale. Se lo stato cambia durante la richiesta in stato terminale, si rileggono i file. Snapshot sotto lock per log e stato.
- Risposte non vuote di query identiche riusate nella stessa risoluzione; errori e vuoti non memorizzati. Matcher, soglie, provider, concorrenza e numero massimo di fallback invariati. Una risposta remota non vuota riusata non può riflettere cambiamenti durante la stessa risoluzione; la cache non sopravvive al brano/job.
- Indicizzazione degli identificativi traccia e conteggio incrementale durante la risoluzione; controllo anti-collisione finale invariato.
- Cache metadata con percorso relativo ricalcolato per ogni radice, copia isolata, letture senza durata o raw ID3 non memorizzate; log DOM senza riscritture a parità di contenuto.
- Asset, report e VERSION allineati; dipendenze, matcher e launcher Windows invariati.

## Test eseguiti (Linux)

Vedi TEST_LOG_V3_6_1.txt. Tutte le verifiche finali elencate sono passate: compilazione, sintassi shell/JS, regressioni helper e matcher, manifest prima dell'audio, test su indice e cancellazione, test Chromium reale con API simulate, nuove regressioni su cache e bootstrap, test con MP3 sintetico FFmpeg e Mutagen ID3/WOAS/ISRC. Il test del clock simulato era inizialmente errato e corretto per fornire un unico istante per ciascun polling; la misura finale è 4 scansioni su 10 polling (anziché 10). Anteprima + avvio: 1 richiesta invece di 2 nel mock. Questi sono conteggi di operazioni, non benchmark della velocità di rete, né garanzia di riduzione del tempo totale.

## Limiti

Nessun test di download reale da Spotify o provider, nessun Windows/macOS reale e nessuna installazione Flask/Waitress reale (helper con stub). Non verificata la risposta di Gatekeeper, né la causa del messaggio dell'utente. Non garantita maggiore velocità di rete; nessuna modifica alle soglie di accuratezza. La cache del pannello può ritardare la visualizzazione di un nuovo MP3 di alcuni secondi. Nessun MP3 personale, indice utente o venv incluso. Nessuna migrazione di libreria introdotta. File di test temporanei separati.

## Riproduzione

Eseguire i test in una copia usa-e-getta del progetto; per il test browser occorrono Playwright e Chromium; per il test MP3 occorrono FFmpeg e Mutagen. Controllare l'archivio con unzip -t e il manifest con shasum -a 256 -c MANIFEST_SHA256_V3_6_1.txt dalla cartella estratta.
