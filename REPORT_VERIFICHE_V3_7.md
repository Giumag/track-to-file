# Audit tecnico e verifiche — v3.7

Data: 7 dicembre 2026. Base: archivio v3.6.1 originale, SHA-256 `0dbaf5650e9c4c54c2685d6e4cb3fbae0348c73b95a8761707f2fb1c9abc72f8`. Manifest precedente verificato. Lavoro su copia temporanea, nessuna musica o runtime personale accessibile o modificato.

## Esito e priorità

| Area | Problema o rischio rilevato | Intervento v3.7 |
|---|---|---|
| Ricerca (alta) | Query Piped, YouTube e alternative anche quando il catalogo aveva già un risultato esatto; Piped può attendere fino a 20 s per richiesta e la ricerca YouTube estrae metadata di diversi video | Percorso rapido su esito YT Music con punteggio ≥99, titolo e album normalizzati identici, tutti gli artisti uguali, differenza durata ≤2 s, explicit coincidente quando noto; ricerca ISRC conservata. Nessun abbassamento delle soglie ordinarie. |
| Recupero (alta) | Interrompere troppo presto la ricerca sarebbe una regressione | Solo candidati esatti nel passaggio rapido. Se falliscono, resolver completo per le tracce ancora mancanti, escludendo prima del ranking sorgenti già tentate e conflitti con altre registrazioni. |
| Parallelismo | 3 worker; risposte vuote identiche potevano essere richieste nuovamente | Massimo 4 worker per job; memoizzazione locale anche delle risposte vuote, senza memorizzare eccezioni. |
| Pipeline | Tutte le tracce devono essere ricercate prima del download | Mantenuto il controllo globale anticollisione prima dello scaricamento. Una pipeline streaming a lotti richiede una nuova strategia per garantire la coerenza tra registrazioni e non è stata introdotta. |
| Scansioni | Scansione ripetuta a fine passaggio | Riutilizzo dell'ultima scansione del passaggio; controllo finale fresco. Cache di v3.6.1 conservate. |
| Copertura (alta) | Tag Spotify da solo non prova che il file sia leggibile o di durata coerente | Verifica durata leggibile e differenza massima 8 s rispetto al manifest, anche per fallback ISRC. Percorsi associati conservati per la tabella; file estranei o di durata incompatibile esclusi dalla rinomina e dall'indice finale. Il controllo non equivale a fingerprint acustico. |
| Metadata (alta) | `spotdl --overwrite metadata` può cancellare/spostare duplicati e, se il file non è trovato, proseguire con una nuova ricerca | Sostituito con Mutagen sui soli MP3 associati con identità Spotify esatta: copia temporanea, aggiornamento tag, verifica durata, sostituzione; conservazione della provenienza e della copertina esistente se il recupero CDN non riesce. I file legacy senza URL non vengono retaggati automaticamente. |
| Dati (alta) | JSON indice illeggibile trattato come indice vuoto | Errore esplicito, indice conservato; nessun azzeramento. |
| Destinazioni | Scansione di file estranei, percorsi esterni tramite symlink, job simultanei su destinazioni condivise sovrapposte | Controllo radice, filtro dei file associati, rifiuto della sovrapposizione quando una struttura è condivisa; ammissione job sotto unico lock. |
| Annullamento | Le ricerche in coda e i processi potevano partire dopo cancel | Controllo prima della query, cancellazione future pendenti, controllo prima/dopo spawn. Una richiesta provider già in corso deve terminare o andare in timeout. |
| API locali | Host/origin non verificati | Guardia Host localhost/127.0.0.1 e Origin/Sec-Fetch-Site per richieste mutanti; mantenuto bind loopback. Non è hardening per pubblicazione online. |
| Frontend | Retry poteva utilizzare il nuovo testo del campo URL; risposte di polling obsolete potevano modificare un job diverso | Configurazione originale al retry, retry anche su errore/annullamento, scarto di risposte relative ad altri job. Conservati filtri, manifest, sessione e progressi. |
| Formati | Solo MP3 | Modulo di esportazione FFmpeg, WAV/FLAC/M4A/Opus/OGG/AIFF, singolo o gruppo, avanzamento, log errori, cartella nuova, no overwrite. Verifica audio con Mutagen; copertine e tag nei contenitori supportati. |
| ZIP | Compressione CPU su MP3 già compressi | ZIP_STORED su richiesta; possibile archivio marginalmente più grande. |
| Setup | Evitare regressioni cross-platform | `requirements.txt`, launcher, `bootstrap.py`, `track_matcher.py` invariati. Asset CSS/JS aggiornati a 3.7. |

## Misurazioni

Stesso fixture simulato applicato al sorgente originale v3.6.1 e al nuovo percorso: 14 chiamate a `_provider_results` nella v3.6.1, 1 nella v3.7; stesso URL migliore. Riduzione del 92,9% del numero di invocazioni in questo caso, non una misura del tempo Internet né una stima generalizzabile a tutte le playlist. I risultati ambigui continuano la ricerca completa; non sono previsti risparmi analoghi in tutti i casi. Test con 4 worker non costituisce un benchmark di rete. ZIP usa store, export lavora in locale.

## Test effettivamente eseguiti

`TEST_LOG_V3_7.txt` contiene il log reale. Sorgente Python 3.13, Node per sintassi JS, shell Bash, Chromium 144, FFmpeg 7.1.5, Mutagen. Tutte le suite storiche incluse sono state rilanciate. Le modifiche ai test storici sono limitate al nuovo hook Flask simulato, all'allineamento versione e al fixture durata leggibile, oltre all'estensione del test browser export.

- Matching ordinario, helper, layout, naming, playlist duplicate, cache, concorrente indice, manifest e tabella: PASS.
- Caso esatto e casi ambigui (album, artista, durata, versione, explicit, durata ignota); annullamento senza richieste, esclusione URL falliti e collisioni: PASS.
- Flusso orchestratore simulato: prima sorgente fallisce, ricerca profonda produce una sorgente diversa, MP3 sintetico reale, copertura 1/1: PASS.
- Indice corrotto preservato; guardia locale; esclusione file estraneo e durata incoerente: PASS.
- Conversione effettiva FFmpeg da MP3 di prova in 6 formati; durata, titolo, copertina verificati con Mutagen; SHA-256 MP3 invariato, rifiuto overwrite: PASS.
- Export API con stub Flask: rifiuto path traversal, avvio worker reale, stato terminale, file WAV: PASS.
- Aggiornamento tag locale: titolo, provenienza, copertina, durata preservata; file estranei conservati: PASS.
- Chromium reale con API simulate: elenco prima dell'audio, filtro, sessione, stati, nuova scelta formato/brano, progressi e apertura cartella simulata, nessun errore JS: PASS.

## Limiti e rischi residui

- Non è stato eseguito un vero download Spotify/provider, né un server Flask/Waitress reale: tali dipendenze non erano disponibili nel container. I test API usano stub. Non è stato provato il selettore nativo Windows/macOS, né Gatekeeper o FFmpeg locale spotDL su quelle piattaforme. Nessuna certificazione Apple. Non dichiarato test Windows/macOS end-to-end.
- La velocità effettiva dipende da rete, provider, numero di tracce e disponibilità. Il download aspetta ancora la risoluzione globale per mantenere l'anticollisione. Per misurare il tempo reale confrontare la stessa playlist in cartelle nuove. Tracce rare possono richiedere più tempo per il recupero completo.
- Il flag `verified` in YT Music 4.5.2 indica un risultato del catalogo `song`, non una certificazione dell'identità audio. L'ISRC è un segnale di ricerca, non un'impronta acustica. Una sorgente con metadata falsi o un audio sbagliato della stessa durata non è dimostrabile come errato solo dai tag. Non garantita la reperibilità di ogni traccia da sorgenti lecite.
- La ricerca mantiene spotDL 4.5.2 e il matcher v3.5: un cambio di versione va collaudato separatamente perché usa API interne. L'app non usa il server Web di spotDL, ma soltanto la CLI e i provider. Non eseguito audit esaustivo di tutte le dipendenze transitive/CVE.
- Un MP3 preesistente incompatibile o un nome già occupato può ancora essere saltato da spotDL (`overwrite=skip`); non viene cancellato automaticamente. Se necessario ripetere il test in una destinazione nuova. I download paralleli in destinazioni separate possono condividere il runtime temporaneo di spotDL; consigliato un job alla volta in caso di anomalie.
- I file WAV/FLAC/AIFF sono conversioni da MP3, non una sorgente lossless. AAC/Opus/Vorbis introducono una nuova codifica lossy. I tag ID3 in WAV/AIFF e altri metadata dipendono anche dal lettore. Non tutti i build FFmpeg hanno gli stessi encoder; l'errore viene segnalato. La conversione non ha un annullamento dedicato e lo stato non persiste a riavvio del server, ma i file già prodotti restano. Per esportare una vecchia voce dopo un riavvio, ripetere lo stesso link con lo stesso profilo per riagganciare i file.
- La verifica dei backup, dei tempi di rete e dell'esattezza dell'audio sul computer dell'utente resta necessaria. Non è stato modificato nessun file personale.

## Riferimenti tecnici consultati

- spotDL 4.5.2, commit cd4a420: `providers/audio/ytmusic.py`, `providers/audio/piped.py`, `providers/audio/youtube.py`, `providers/audio/base.py`, `console/save.py`, `download/downloader.py`, `utils/ffmpeg.py`, consultati sul repository ufficiale. In particolare: https://raw.githubusercontent.com/spotDL/spotify-downloader/cd4a420/spotdl/download/downloader.py (modalità metadata/dupliche) e https://raw.githubusercontent.com/spotDL/spotify-downloader/cd4a420/spotdl/utils/ffmpeg.py (get_ffmpeg_path).
- FFmpeg: https://ffmpeg.org/ffmpeg-codecs.html e https://ffmpeg.org/ffmpeg-formats.html.
