# Spotify → MP3 Web App v3.5 — Report verifiche

Data: 2026-10-15

## Scopo dell'intervento

La v3.5 interviene sul punto più critico emerso dai test utente: accuratezza della sorgente audio e completezza di album/playlist. La modifica non prova a rendere più permissivo il matching; separa invece tre fasi che prima erano troppo accoppiate:

1. costruzione del manifest Spotify delle tracce attese;
2. ricerca e validazione rigorosa di sorgenti audio candidate per ogni traccia mancante;
3. download soltanto di URL già approvati e verifica finale della copertura del manifest.

L'audio continua a provenire da sorgenti esterne supportate da spotDL/yt-dlp, non da Spotify. Non è quindi possibile garantire crittograficamente che un file esterno sia lo stesso master audio di Spotify. In caso ambiguo la v3.5 preferisce dichiarare una traccia mancante anziché accettare una versione dubbia.

## Bug/rischi concreti individuati nella v3.4.1

### 1. Il vecchio retry poteva bypassare la ricerca ISRC

Il retry v3.4.1 passava a spotDL un `--search-query "{title} {artists}"`. Nel sorgente ufficiale spotDL 4.5.2 la ricerca ISRC dedicata viene usata soltanto quando non è impostata una query custom. La v3.5 rimuove quel percorso e interroga esplicitamente provider compatibili con ISRC.

### 2. Mancava una contabilità forte attese ↔ presenti

Il vecchio flusso deduceva i fallimenti soprattutto dal processo/error file. La v3.5 crea prima un `.spotdl` metadata-only e usa `list_length`/`list_position` e URL Spotify come fonte di verità per contare le tracce attese. Se un manifest album/playlist/artist è parziale, viene ritentato una volta e fuso per URL + posizione playlist.

### 3. Playlist numerate: doppioni e metadata usati per la ricerca

spotDL deduplica una lista di download per URL Spotify e può quindi eliminare una seconda occorrenza della stessa traccia nello stesso processo. In v3.5 le occorrenze duplicate di playlist numerate vengono distribuite su processi separati.

Inoltre `--playlist-retain-track-cover`, se usato nella fase manifest, modifica album/track metadata con i dati della playlist. Questo indeboliva il matching sull'album reale. La v3.5 mantiene i metadata Spotify originali durante la ricerca e applica numero traccia/nome album della playlist soltanto dopo la selezione della sorgente; cover e album artist originali vengono preservati.

### 4. Query con tutti i featuring troppo fragile

Una query `Titolo + tutti gli artisti` può produrre falsi `No results` per brani con molti featuring o naming differente tra cataloghi. La v3.5 usa query progressive (tutti gli artisti, artista principale, album, titolo), ma le query più larghe servono solo a scoprire candidati: non abbassano mai i criteri di accettazione.

### 5. Risultati simili ma non equivalenti

Il nuovo matcher controlla separatamente titolo, artista, durata, album, versione, explicit/clean e affidabilità della sorgente. Live/remix/acoustic/instrumental/clean e altre varianti incompatibili vengono respinte. Una differenza di durata oltre 8 secondi è un rifiuto netto. Vengono inoltre impedite collisioni in cui una stessa sorgente esterna verrebbe assegnata a registrazioni Spotify materialmente diverse.

### 6. Fallimenti transitori e sorgenti esaurite

Ogni ricerca provider ritenta una volta gli errori transitori senza cambiare query o soglia. Per ogni traccia vengono mantenute fino a cinque sorgenti distinte già validate; se la prima non è scaricabile, vengono provate le successive senza effettuare un fallback più permissivo.

### 7. Deno non visibile all'utente

spotDL 4.5.2/yt-dlp può fallire su alcuni video YouTube senza un runtime JavaScript. Il bootstrap già gestiva Deno, ma la UI non lo rendeva evidente. La v3.5 mostra `Deno ✓` o `Deno ⚠` nella pillola di sistema.

## Verifica contro il sorgente ufficiale spotDL 4.5.2

Versione verificata: **spotDL 4.5.2**, commit ufficiale **cd4a420**.

Controlli source-level effettuati sui file ufficiali della release:

- `spotdl/providers/audio/base.py`: la ricerca ISRC viene bypassata in presenza di `search_query`; firme costruttore compatibili con l'uso v3.5.
- `spotdl/providers/audio/youtube_music.py`: `get_results(...)` supporta filtri songs/videos, ISRC e restituisce i campi usati dal matcher.
- `spotdl/providers/audio/piped.py`: `get_results(...)` e filtri music_songs/music_videos compatibili.
- `spotdl/providers/audio/__init__.py`: esporta YouTubeMusic, YouTube, Piped, BandCamp e SoundCloud.
- `spotdl/types/song.py`: `Song` include `download_url`, `list_position`, `list_length`, `isrc` e caricamento da dict.
- `spotdl/utils/search.py`: i file `.spotdl` vengono caricati con `Song.from_dict`; `reinit_song` conserva i valori già presenti, incluso `download_url`; `list_position`/`list_length` sono disponibili indipendentemente dalla numerazione playlist.
- `spotdl/download/downloader.py`: se `song.download_url` è presente viene usato direttamente; la ricerca interna viene eseguita solo quando è `None`. Lo stesso sorgente conferma la deduplica iniziale per URL Spotify.
- `spotdl/utils/metadata.py`: per MP3 spotDL scrive URL Spotify (`WOAS`), ISRC (`TSRC`) e URL sorgente (`COMM`), usati dalla v3.5 per associare i file al manifest.

Al 2026-10-15 la release GitHub indicata come latest è ancora 4.5.2; `requirements.txt` resta quindi intenzionalmente bloccato a `spotdl==4.5.2`.

## Cosa è stato modificato

- Nuovo `track_matcher.py`, senza dipendenze aggiuntive.
- Nuova fase metadata-only per costruire il manifest Spotify.
- Retry/fusione del manifest quando la lunghezza dichiarata è maggiore delle tracce ricevute.
- Resolver per-traccia con ISRC, YouTube Music, Piped, YouTube, Bandcamp e SoundCloud.
- Fino a cinque candidati distinti e validati per traccia.
- Retry singolo sugli errori transitori dei provider.
- Matching rigoroso con motivazioni di rifiuto visibili nel log.
- Download tramite `.spotdl` con `download_url` già validato.
- Verifica copertura tramite URL Spotify/ISRC nei tag MP3.
- Gestione delle occorrenze duplicate nelle playlist numerate.
- Separazione dei metadata originali usati per il matching dai tag opzionali di ordine playlist.
- Indicatore `Deno ✓/⚠` e contatore `Copertura Spotify` nell'interfaccia.
- Report tecnico per job in `.runtime/jobs/*-match-report.json`.
- Corretto il riuso di job concorrenti: stesso URL con destinazioni/layout/opzioni differenti non viene agganciato al job sbagliato.

## Componenti intenzionalmente non cambiati

Confrontati byte-per-byte con la v3.4.1:

- `requirements.txt`
- `bootstrap.py`
- `START.bat`
- `REPAIR.bat`
- `START.command`
- `REPAIR.command`

Restano inoltre invariati i principi di destinazione, naming `NN Titolo.mp3`, multi-disco, ZIP on demand, indice multi-profilo e cancellazione sicura introdotti in v3.4/v3.4.1.

## Test offline eseguiti

Tutti PASS:

- compilazione sintattica Python di app/bootstrap/matcher/test;
- test matcher titolo/artista/versione/durata/explicit-clean;
- regressioni naming monodisco/multidisco;
- layout/indice/destinazioni condivise/cancellazione sicura;
- routing selettore Windows 10/11 simulato;
- manifest e merge retry;
- presenza playlist con URL ripetuto + posizione;
- split dei doppioni in processi separati;
- ricerca ISRC e query artista principale;
- collisioni di una stessa sorgente su registrazioni Spotify diverse;
- retry provider transitorio;
- limite di cinque candidati validati;
- metadata playlist applicati solo post-match;
- controllo statico frontend (ID HTML, riferimenti DOM, 6 layout);
- sintassi JavaScript con `node --check`;
- sintassi launcher macOS con `bash -n`;
- verifica che `downloads/` non contenga file utente e `.runtime/` non contenga un indice utente nel pacchetto di sviluppo.

Il log completo è `TEST_LOG_V3_5.txt`.

## Cosa NON è verificato in questo ambiente

- download Spotify/YouTube/Piped/SoundCloud/Bandcamp reale end-to-end;
- percentuale reale di recupero della v3.5 sulle playlist che avevano fallito nei test utente;
- comportamento grafico reale Windows 10/11 e macOS della v3.5;
- yt-dlp/Deno su una macchina reale dell'utente;
- validità di MP3 personali precedenti, che non sono presenti nel trasferimento.

spotDL non è installato globalmente nell'ambiente di esecuzione usato per questi test e non sono disponibili i runtime/credenziali personali dell'utente. Le API interne usate sono state quindi verificate sul sorgente ufficiale 4.5.2, ma non dichiarate testate in rete.

## Limiti residui importanti

1. Una sorgente esterna può avere metadata perfettamente coincidenti ma non essere dimostrabile come lo stesso master audio di Spotify. La v3.5 riduce molto il rischio ma non può eliminarlo matematicamente.
2. Un vecchio MP3 pre-v3.5 già presente e dotato di URL Spotify nei tag viene preservato; la v3.5 non riscarica né sostituisce in massa la musica esistente. Se in passato era stata scelta una sorgente sbagliata ma taggata con i metadata Spotify corretti, il solo tag non permette di provarlo retroattivamente.
3. Provider e YouTube possono cambiare o bloccare contenuti nel tempo. Il retry e i cinque candidati aumentano la resilienza, ma una traccia realmente non disponibile resta esplicitamente mancante.
4. Per risultati YouTube con stato explicit/clean non dichiarato non è sempre possibile verificare tale attributo. Quando entrambi i lati lo dichiarano e non coincidono, il candidato viene respinto.

## Test reale consigliato

1. Singola traccia nota con versione standard e una con versione live/remix per verificare che non vengano confuse.
2. Album completo noto, controllando `N/N` e naming finale.
3. Playlist da 10–20 tracce che in v3.4.1 risultava incompleta.
4. Playlist con molti featuring e una traccia ripetuta due volte, con numerazione playlist attiva.
5. Se una traccia resta mancante, leggere il log: la v3.5 indica il motivo principale del miglior candidato scartato e conserva il report tecnico del job.
