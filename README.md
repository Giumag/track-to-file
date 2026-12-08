# Spotify → MP3 — Web App locale v3.7

Applicazione web locale compatibile con **Windows e macOS**. Incolli un link Spotify musicale e il programma prepara gli MP3 in una cartella ordinata, con copertina e metadata ID3.

> Usare esclusivamente per contenuti propri o per cui si dispone dei diritti necessari.

## Novità v3.7

- Ricerca rapida automatica solo quando il catalogo restituisce titolo, album, tutti gli artisti, durata (entro 2 secondi) e indicazione explicit coerenti, con punteggio ≥99. Se il risultato non è così solido, resta il resolver approfondito. Se le sorgenti rapide falliscono, si cercano alternative escluse quelle già provate e quelle in conflitto con altre registrazioni. La soglia ordinaria non è stata abbassata.
- Quattro worker di ricerca anziché tre, senza aumentare indiscriminatamente il parallelismo dei download. Le risposte identiche, comprese quelle vuote, vengono riutilizzate nella singola ricerca. Gli errori transitori conservano il retry.
- **Salva in altri formati**: WAV, FLAC, M4A/AAC, Opus, Ogg Vorbis e AIFF; singolo brano o tutti gli MP3 associati. FFmpeg esegue conversioni locali e non riscarica l’audio. Le esportazioni sono in una sottocartella separata, non sovrascrivono gli originali, riportano avanzamento/errori. L’MP3 originale rimane il formato di acquisizione. WAV/FLAC non possono recuperare informazioni perse nella compressione MP3; la copertina e i tag sono conservati nei contenitori supportati, ma non tutti i lettori visualizzano ogni tipo di tag.
- Aggiornamento tag esplicito senza passare dalla modalità spotDL che può spostare/cancellare duplicati; protezioni per indice, file estranei, richieste locali e job concorrenti.
- Dettagli: [`REPORT_VERIFICHE_V3_7.md`](REPORT_VERIFICHE_V3_7.md), [`AGGIORNAMENTO_DA_V3_6_1.md`](AGGIORNAMENTO_DA_V3_6_1.md).

## Link supportati

- singoli brani;
- album;
- EP;
- compilation;
- playlist;
- pagine artista.

## Avvio su macOS

1. Estrai lo ZIP.
2. Fai click destro su `START.command` e scegli **Apri** al primo avvio.
3. Attendi la configurazione iniziale.
4. Il browser si apre su `http://127.0.0.1:5050`.

Guida dettagliata: [`GUIDA_MACOS.md`](GUIDA_MACOS.md).

Se il file non è eseguibile:

```bash
chmod +x START.command REPAIR.command
./START.command
```

## Avvio su Windows

Fai doppio click su:

```text
START.bat
```

Se l'ambiente si danneggia, usa `REPAIR.bat` su Windows oppure `REPAIR.command` su macOS.

## Avvio rapido

La configurazione completa avviene soltanto:

- al primo avvio;
- dopo una modifica a `requirements.txt`;
- quando esegui il file di ripristino.

Negli altri casi il launcher entra direttamente nell'ambiente virtuale e avvia l'app.

## Dipendenze esterne

Serve Python 3.10–3.14. Python 3.13 è la scelta consigliata.

Durante il primo setup l'app installa le dipendenze Python e prova a preparare copie locali di FFmpeg e Deno tramite spotDL. Su macOS puoi in alternativa installarli con Homebrew:

```bash
brew install python@3.13 ffmpeg deno
```

## Utilizzo

1. Incolla un link Spotify oppure premi **Incolla**.
2. Controlla l'anteprima.
3. Premi **Scarica**: prima di partire compare la finestra **Destinazione e struttura**.
4. Scegli la cartella base (di default `downloads`) e una delle strutture disponibili.
5. Conferma con **Avvia download** e segui avanzamento, file e log tecnico nella pagina.
6. Al termine apri la destinazione nel file manager.

## Organizzazione dei file

Dalla v3.4 la destinazione base è configurabile per ogni download. Di default resta la cartella `downloads` dell'app, ma puoi scegliere una cartella diversa con il selettore nativo di Windows/macOS oppure inserendo un percorso assoluto.

Dalla v3.4.1 il selettore Windows ha più percorsi di compatibilità: Windows 10 preferisce il selettore Shell di sistema, Windows 11 il dialog WinForms moderno; se il metodo principale non è disponibile l'app prova automaticamente un fallback. Il campo percorso manuale resta sempre disponibile. Dopo un download avviato con successo, destinazione e struttura vengono ricordate nel browser locale per velocizzare il download successivo; **Usa Downloads** ripristina immediatamente la cartella predefinita.

Prima di ogni download puoi scegliere tra queste strutture:

```text
Cartella contenuto (predefinita)
downloads/
└── Nome playlist o album/
    ├── 01 Primo brano.mp3
    └── 02 Secondo brano.mp3

File direttamente
downloads/
├── 01 Primo brano.mp3
└── 02 Secondo brano.mp3

Album
downloads/
└── Nome album/
    └── 02 Nome brano.mp3

Artista / Album
downloads/
└── Nome artista/
    └── Nome album/
        └── 02 Nome brano.mp3

Contenuto / Artista / Album
downloads/
└── Nome playlist/
    └── Nome artista/
        └── Nome album/
            └── 02 Nome brano.mp3
```

È disponibile anche la struttura **Artista**, senza il livello album. Lo stesso link con la stessa combinazione destinazione + struttura riutilizza la propria associazione nell'indice. Le vecchie associazioni v3.3 dentro `downloads/<Nome contenuto>/` restano compatibili.

### Regola dei nomi file

Il nome finale usa il numero traccia ID3 e il titolo, senza aggiungere l'artista. **Non c'è un'impostazione da attivare per il numero disco:** la scelta è automatica.

Album con un solo disco:

```text
01 Prima canzone.mp3
02 Seconda canzone.mp3
```

Album con più dischi:

```text
1-01 Prima canzone del disco 1.mp3
2-01 Prima canzone del disco 2.mp3
```

La v3.4.1 considera anche valori ID3 come `1/1` e `1/2` e, se necessario, recupera le informazioni dal nome temporaneo creato da spotDL. Questo evita che un album monodisco resti accidentalmente con `1-02` nel nome finale. Per le playlist puoi attivare **Ordine playlist per nome e tag** nelle opzioni avanzate: usa `01`, `02`, `03` secondo la posizione nella playlist e aggiorna numero traccia/album nei tag, mantenendo la copertina del brano. Di default resta disattivato, così il nome usa il numero traccia dell'album.

Nelle strutture condivise (`File direttamente`, `Album`, `Artista`, `Artista / Album`) l'app registra soltanto gli MP3 appartenenti a quel download: ZIP, tabella e cancellazione non devono coinvolgere altri MP3 già presenti nella destinazione.

## Metadata

Quando disponibili, gli MP3 contengono:

- numero traccia e disco;
- titolo;
- artista e artista album;
- album;
- anno/data;
- genere;
- durata;
- copertina.

**Dalla v3.6 la tabella mostra prima tutte le tracce previste dal manifest Spotify**, anche quando non esiste ancora alcun MP3. Per ogni brano visualizza numero, titolo, artista, album, durata e stato: in attesa, in ricerca, sorgente trovata, in download, pronto o non recuperato. Puoi filtrare **Tutte / Da completare / MP3 pronti**. Il link al singolo file è disponibile solo dopo il download.

La barra di avanzamento riflette la percentuale di voci Spotify presenti; durante il recupero iniziale del manifest resta indeterminata. Se aggiorni la stessa scheda, l'interfaccia prova a ritrovare il job in corso tramite la sessione locale; non lo ricrea. Un riavvio del server invece non riprende automaticamente processi interrotti, ma gli MP3 già salvati restano nella destinazione e il riuso del link può recuperarli.

### Windows

Nell'area `downloads` dell'app e nelle cartelle dedicate l'app imposta le cartelle come raccolte musicali e aggiorna Esplora file. Per destinazioni personalizzate condivise evita di cambiare gli attributi della cartella base. Windows può mostrare colonne musicali in modalità Dettagli.

### macOS

Nell'area `downloads` dell'app e nelle cartelle dedicate l'app chiede a Spotlight di reindicizzare i file al termine. Nelle destinazioni personalizzate condivise evita di modificare la cartella base; i tag restano comunque leggibili da Quick Look, **Ottieni informazioni**, app Musica e player compatibili.

## ZIP

Lo ZIP non viene creato automaticamente. Premendo **Crea ZIP su richiesta** viene generato un archivio temporaneo contenente soltanto i file associati a quel download, inviato al browser e poi eliminato. Nella destinazione scelta non vengono creati doppioni ZIP.

## File principali

```text
START.bat              avvio Windows
REPAIR.bat             ripristino Windows
START.command          avvio macOS
REPAIR.command         ripristino macOS
bootstrap.py           setup e avvio rapido cross-platform
app.py                 backend Flask/Waitress
templates/index.html   interfaccia
static/app.js          logica browser
static/style.css       grafica
track_matcher.py        matching rigoroso titolo/artista/versione/durata
tests/test_v35_helpers.py  regressioni offline su indice/layout/naming/manifest/resolver
tests/test_v35_matching.py test deterministici del matching rigoroso
tests/test_v36_regressions.py  manifest visibile, stati, sicurezza eliminazione, indice concorrente
tests/browser_smoke_v36.py   prova Chromium opzionale con API simulate (Playwright non necessario per l'app)
downloads/             destinazione MP3 predefinita
.runtime/              indice interno e ZIP temporanei
```

## Chiusura

Nella finestra Terminale o Prompt premi:

```text
CTRL+C
```

L'app ascolta solo su `127.0.0.1` e non viene esposta automaticamente alla rete locale.

## Ricerca rigorosa e completezza (v3.5)

La v3.5 sostituisce il vecchio retry generico della v3.3 con un flusso a due livelli: prima costruisce un **manifest Spotify** delle tracce attese, poi cerca e valida la sorgente audio di ogni traccia mancante. Una playlist non viene più considerata completa soltanto perché spotDL ha terminato senza un errore globale: la pagina confronta le voci attese con quelle realmente presenti.

La ricerca usa, quando disponibile, l'ISRC e poi query progressive (titolo + artisti, artista principale, album, titolo più ampio). Ampliare la query serve soltanto a trovare candidati: **non abbassa i criteri di accettazione**. Ogni candidato viene controllato su titolo, artista, versione (live/remix/remaster/acoustic/clean ecc.), durata, album e segnali del provider. Una differenza di durata superiore a 8 secondi, una versione incompatibile o una discrepanza explicit/clean nota vengono rifiutate.

Per ogni traccia vengono conservate fino a cinque sorgenti già validate. Se la prima non è scaricabile, il programma prova le successive senza trasformare il retry in una ricerca più permissiva. YouTube Music e Piped vengono usati anche per la ricerca ISRC; YouTube, Bandcamp e SoundCloud entrano come fallback con soglie più severe.
Gli errori transitori di un provider vengono ritentati una volta e, se nessun risultato supera i controlli, il log indica anche il motivo principale del miglior candidato scartato (per esempio durata, artista o versione incompatibile).
Per le playlist con **Ordine playlist per nome e tag**, la ricerca usa comunque l’album Spotify originale: numero traccia e nome album vengono trasformati nella forma playlist soltanto dopo che la sorgente audio è stata validata. In questo modo una preferenza di organizzazione non può alterare il matching.

Gli MP3 creati da spotDL includono l'identità Spotify nei tag quando disponibile; la v3.5 la legge per associare i file al manifest. I file delle versioni precedenti senza questi frame vengono preservati e riconosciuti soltanto tramite fallback molto restrittivi (ISRC o metadata). Nelle playlist numerate le occorrenze ripetute della stessa traccia vengono gestite in passaggi separati, evitando che una seconda posizione venga saltata come duplicato.

Se rimangono tracce mancanti, la pagina mostra la **copertura Spotify** e il pulsante **Riprova mancanti**. Il retry riutilizza i file già validi e lavora soltanto sulle voci ancora assenti.

> Nota importante: l'audio non viene scaricato da Spotify. L'app può verificare molto rigorosamente metadata, versione, durata e identità della traccia, ma non può garantire crittograficamente che un file esterno sia lo stesso master audio di Spotify. Se nessuna sorgente supera i controlli, la traccia resta esplicitamente mancante invece di accettare un risultato dubbio.

### Deno e affidabilità YouTube

spotDL 4.5.2 usa yt-dlp e raccomanda Deno perché alcuni video YouTube possono fallire senza runtime JavaScript. Il setup dell'app prova già a installare una copia locale di Deno. Dalla v3.5 la pillola di stato mostra `Deno ✓` quando viene rilevato oppure `Deno ⚠` quando manca. In quest'ultimo caso esegui `REPAIR.bat` su Windows o `REPAIR.command` su macOS per ritentare la configurazione.


## Destinazioni e strutture personalizzabili (v3.4)

La v3.4 aggiunge la finestra pre-download con anteprima visuale della struttura, selettore cartella nativo, manifest dei file per destinazioni condivise e naming `NN Titolo.mp3`. Il launcher Windows ora accetta anche Python 3.10 e 3.11, in coerenza con la compatibilità dichiarata dal progetto.


## Correzioni Windows 10 e naming (v3.4.1)

La v3.4.1 rende il selettore di destinazione più compatibile con Windows 10 e aggiunge fallback automatici senza rimuovere il percorso manuale. Corregge inoltre il caso in cui il nome temporaneo `1-NN Titolo.mp3` poteva restare visibile su un album monodisco: il risultato finale previsto è `NN Titolo.mp3`, mentre il prefisso disco resta soltanto per contenuti realmente multi-disco.

## Matching e verifica manifest (v3.5)

La v3.5 rende il manifest Spotify la fonte di verità per la completezza, separa la ricerca dalla decisione di matching, reintroduce la ricerca ISRC che il vecchio `--search-query` del retry poteva bypassare, prova più sorgenti già validate e gestisce correttamente le tracce ripetute nelle playlist numerate. Aggiunge inoltre un report tecnico per job in `.runtime/jobs/*-match-report.json` e mantiene invariati formato dell'indice, cartelle personali e dipendenze dichiarate in `requirements.txt`.

## Coerenza e affidabilità dell'interfaccia (v3.6)

La v3.6 corregge un errore JavaScript (`elapsedEl` inesistente) che interrompeva l'avvio del pannello dopo la creazione del job: il backend continuava a lavorare ma la pagina non aggiornava correttamente tracce e risultati. Il backend espone ora anche `tracks` in `/api/status/<job_id>`, come elenco Spotify atteso, distinto da `files` (soli MP3 esistenti). Una traccia mancante resta visibile; non viene sostituita dal semplice elenco dei file scaricati.

- La tabella e i messaggi di avanzamento si aggiornano mentre la ricerca e il download procedono.
- Le occorrenze ripetute nelle playlist numerate mantengono righe distinte.
- Se Spotify dichiara più tracce di quelle restituite, quelle non identificate sono rappresentate come metadata mancanti, senza inventare titoli.
- Le modifiche a `download_index.json` durante l'uso sono atomiche per singola operazione, anche con job simultanei.
- **Elimina MP3 di questo download** non rimuove ricorsivamente l'intera cartella; file estranei/non identificabili sono preservati. Se l'app non può associare un file all'identità Spotify, non lo elimina automaticamente. Non è un sostituto del backup.
- Il browser riceve CSS/JS con parametro di versione, riducendo il rischio di usare file vecchi dalla cache dopo un aggiornamento.
- Non viene eseguita alcuna migrazione/rinomina massiva della libreria all'avvio.

**Compatibilità:** requisiti, bootstrap, launcher, naming, motore di matching v3.5 e `spotdl==4.5.2` restano invariati. Una versione più nuova di spotDL usa API diverse e richiede un intervento separato di compatibilità, non un upgrade automatico senza test.

**Limite:** nessun matching basato su metadata può dimostrare che un audio esterno sia il master identico a Spotify. La disponibilità delle sorgenti non è garantita; una traccia dubbia va indicata come mancata, non sostituita con un risultato scorretto.

## v3.6.1 — compatibilità e prestazioni

Vedi `AGGIORNAMENTO_DA_V3_6.md` e `REPORT_VERIFICHE_V3_6_1.md`. La cache dell’anteprima dura 60 secondi (aggiornamento metadata esplicito la bypassa); il pannello riusa per 3 secondi la scansione durante un job, ma i controlli finali restano indipendenti. Nessuna modifica alle soglie di matching, alle dipendenze o alle strutture di destinazione.
