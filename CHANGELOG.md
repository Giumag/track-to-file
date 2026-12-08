# v3.7 — 2026-12-07

- Fast path esclusivo per risultati catalogo rigorosamente coincidenti; ricerca approfondita e fallback automatico per sorgenti non sufficienti o fallite. Esclusione degli URL già tentati e dei conflitti fra registrazioni prima del ranking di recupero.
- Quattro worker anziché tre, memoizzazione delle risposte vuote nella singola risoluzione, annullamento cooperativo delle ricerche in coda, ZIP senza ricompressione inutile degli MP3.
- Esportazione locale di singolo brano o tutti i brani associati: WAV, FLAC, M4A/AAC, Opus, OGG, AIFF, progressi ed errori individuali. Verifica durata, tag/cover dove supportati, nessuna sovrascrittura o modifica MP3 durante l'esportazione.
- Aggiornamento dei metadata su singolo MP3 con identità esatta mediante Mutagen; sostituzione atomica dopo verifica, conservazione dell'audio e dei tag di provenienza; copertine Spotify CDN con timeout, originali preservati in caso di errore. Rimossa la fase `--overwrite metadata` che può eliminare duplicati.
- Correzione del retry sul link originario, possibilità di retry anche dopo errore/cancellazione, protezione contro job duplicati e destinazioni condivise sovrapposte, polling protetto da risposte obsolete.
- Verifica durata prima di conteggiare un MP3, associazione del percorso per i file legacy, esclusione dei file estranei da rinomina/indice finale, protezione percorso; indice illeggibile non viene azzerato.
- Controlli richieste locali Host/Origin, asset versionati, pannello export accessibile e responsive, nuove prove offline con FFmpeg e Chromium.
- Dipendenze, launcher, bootstrap e `track_matcher.py` invariati. Nessun test rete o end-to-end Windows/macOS dichiarato.

# v3.6.1 — 2026-12-05

- Launcher macOS basati su `/bin/bash` e guida di diagnosi senza disattivare Gatekeeper.
- Bootstrap: invalida lo stato di setup quando viene ricreato `.venv`; rifiuta il ripristino dall’interprete che dovrebbe eliminare.
- Cache anteprima limitata (60 secondi, 64 chiavi) e cache delle scansioni del pannello (3 secondi durante un job, nessuna cache terminale).
- Cache per risposte non vuote di query identiche nella stessa risoluzione; errori e risposte vuote possono essere ritentati.
- Indice in memoria delle identità per aggiornare gli stati senza ripercorrere tutta la playlist ad ogni risultato.
- Percorsi relativi dei metadata corretti per ciascuna radice, letture incomplete non memorizzate, log DOM aggiornato solo quando cambia.
- Versioni di report e asset allineate. Nessun aggiornamento dipendenze o modifiche al matcher.

# Changelog

## 3.6 — 2026-11-22

- **Bug confermato e corretto:** `elapsedEl` non definito in `static/app.js` interrompeva l'inizializzazione del pannello dopo `/api/start`, lasciando il backend scaricare senza aggiornamento dell'interfaccia.
- **Nuova API di visualizzazione:** `/api/status/<job_id>` espone `tracks` (manifest Spotify completo e stato di ogni voce), separatamente da `files` (MP3 già presenti).
- La lista attesa viene pubblicata subito dopo il recupero del manifest e prima della ricerca audio. Le tracce ripetute e gli eventuali vuoti del manifest rimangono visibili.
- Tracciamento per-brano durante ricerca, matching, download, fallback e completamento; associazione ai file attraverso URL Spotify/ISRC quando disponibili.
- Tabella migliorata con colonna Stato e filtri Tutte / Da completare / MP3 pronti; collegamenti MP3 disponibili solo quando il file esiste.
- Barra di avanzamento legata al rapporto voci presenti/attese; fase di manifest iniziale indeterminata, stato finale parziale non falsamente al 100%.
- Ripresa della visualizzazione di un job esistente dopo il refresh della stessa scheda via sessionStorage (nessuna ripartenza automatica di processi dopo il riavvio del server).
- Migliorie UI: stato destinazione, layout senza cover, focus visibile, feedback su errori rete e azioni, preferenza per movimento ridotto, versione negli URL CSS/JS contro cache stale.
- Indice: `choose_download_plan` e `update_index_files` ora usano transazioni lettura/modifica/scrittura sotto un unico lock, evitando la perdita di aggiornamenti fra job concorrenti.
- La scansione dei file in scrittura/rinomina tollera errori transitori di filesystem senza far fallire l'API di stato.
- `Elimina` non cancella più ricorsivamente cartelle dedicate: rimuove soltanto i file con identità Spotify/ISRC verificabile, segnala eventuali file conservati e mantiene l'indice dei residui.
- Disattivata l'invocazione automatica della migrazione storica v3.1 all'avvio, per non modificare silenziosamente MP3 esistenti.
- Aggiunti test di regressione backend e test Chromium opzionale su frontend con API simulate; nessuna nuova dipendenza runtime.
- Nessuna modifica a `requirements.txt`, `bootstrap.py`, launcher, `track_matcher.py` o alle regole di naming MP3.

## 3.5 — 2026-10-15

- Sostituito il retry generico v3.3 con un resolver per-traccia: manifest Spotify → ricerca candidati → validazione rigorosa → download di URL già approvati.
- Ripristinato l'uso effettivo dell'ISRC nei provider che lo supportano; eliminato il vecchio `--search-query "{title} {artists}"` dal flusso di recupero.
- Aggiunte query progressive per ridurre i falsi `No results`, soprattutto con molti featuring: tutti gli artisti, artista principale, album e titolo più ampio.
- Aggiunto matching indipendente su titolo, artista, versione, durata, album, explicit/clean, affidabilità provider e ricerca ISRC.
- Rifiuto netto per versioni incompatibili (live/remix/remaster/acoustic/instrumental/clean ecc.), explicit/clean dichiarato differente e durata oltre 8 secondi rispetto a Spotify.
- Fino a cinque sorgenti validate per traccia: un errore di download prova il candidato successivo senza abbassare la soglia di matching.
- Le ricerche provider ritentano una volta gli errori transitori senza cambiare query o soglia; i log mostrano il motivo del miglior candidato scartato quando nessuna sorgente è abbastanza affidabile.
- Separata la numerazione playlist dal manifest di ricerca: il matching usa sempre album/metadata Spotify originali; i tag playlist vengono applicati solo dopo la scelta della sorgente, mantenendo cover e album artist originali.
- Aggiunti fallback YouTube Music, Piped, YouTube, Bandcamp e SoundCloud con soglie differenziate; collisioni della stessa sorgente tra registrazioni Spotify diverse vengono scartate.
- La completezza di album/playlist viene verificata contro il manifest Spotify atteso; un manifest parziale viene ritentato e fuso prima del download.
- Letti dai tag MP3 URL Spotify/ISRC/sorgente per associare i file al manifest; fallback legacy volutamente restrittivo per librerie precedenti.
- Corretto il caso di tracce Spotify ripetute nelle playlist numerate dividendole in processi spotDL indipendenti.
- Corretto il riuso di un job in corso: lo stesso link può ora essere avviato contemporaneamente con destinazione/layout/opzioni differenti senza essere agganciato al job sbagliato.
- Aggiunto indicatore `Deno ✓/⚠` nell'interfaccia per distinguere problemi di runtime yt-dlp da problemi di ricerca.
- Aggiunta copertura Spotify `presenti/attese` nello stato del download e report tecnico `.runtime/jobs/*-match-report.json`.
- `requirements.txt`, bootstrap, launcher e logica stabile di destinazione/naming restano invariati. Nessuna migrazione massiva dei vecchi MP3.

## 3.4.1 — 2026-09-30

- Corretto il selettore cartella su Windows 10 con percorso compatibile Shell, dialog WinForms con owner visibile e fallback Tkinter.
- Windows 11 continua a preferire il dialog WinForms moderno; se fallisce viene usato automaticamente il fallback Shell.
- Corretto il caso in cui un album monodisco poteva conservare il nome temporaneo `1-02 Titolo.mp3`: ora il risultato finale è `02 Titolo.mp3`.
- La rilevazione multi-disco considera anche il totale ID3 (`1/2`, `2/2`), così un download parziale di un vero multi-disco mantiene correttamente `1-04`, `2-04`, ecc.
- La normalizzazione recupera numero disco, numero traccia e titolo dal nome temporaneo di spotDL quando i tag non sono leggibili per uno specifico file.
- Migliorata la finestra pre-download: testo più chiaro sul naming automatico, stato destinazione, pulsante `Usa Downloads`, messaggi di errore più operativi.
- La destinazione e la struttura usate con successo vengono ricordate localmente nel browser per ridurre i passaggi nei download successivi.
- La finestra pre-download resta aperta se l'avvio viene rifiutato, così l'errore può essere corretto senza rifare i passaggi.
- Nessuna migrazione automatica dei vecchi MP3 e nessuna modifica automatica a `downloads/` o `.runtime/download_index.json` durante l'aggiornamento.

## 3.4 — 2026-09-29

- Aggiunta finestra pre-download per destinazione e struttura.
- Aggiunto selettore cartella Windows/macOS e percorso manuale.
- Aggiunte sei modalità di organizzazione dei file con anteprima visuale.
- Nuovo naming `NN Titolo.mp3`; multi-disco `D-NN Titolo.mp3`.
- Aggiunto manifest per associare con sicurezza i file nelle destinazioni condivise.
- ZIP, download singolo, recenti e cancellazione operano sui file associati al download.
- Compatibilità mantenuta con l'indice v3.3; nessuna nuova migrazione massiva dei vecchi MP3 all'avvio.
- Aggiunta validazione difensiva delle sottocartelle lette dall'indice e cancellazione limitata ai file associati nelle destinazioni condivise.
- `START.bat` ora rileva anche Python 3.11 e 3.10.
- Corretta l'intestazione README, che nella v3.3 riportava ancora v3.2.

## 3.3 — 2026-09-26

- Aggiunti provider e ricerca alternativi per il recupero automatico delle tracce fallite.
- Aggiunto retry automatico e pulsante per riprovare i mancanti.

## Unreleased — Track to File development checkpoint

- Confirmed project identity, owner-approved GPL-3.0-or-later license and public repository initialization.
- Preserved the original v3.7 Git tag and merged the public README history.
- Hardened loopback Host/Origin checks and cross-origin browser request rejection.
- Protected Git metadata directories from destination selection; reject non-object JSON payloads.
- Added targeted security regressions and prepared pinned-action CI with a real loopback HTTP smoke test (not executed yet).
- No installer or stable release; dependency, provider authorization and authenticated IPC work remains open.
