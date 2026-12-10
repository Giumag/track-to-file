const $ = (id) => document.getElementById(id);
const ui = (it, en) => document.documentElement.lang === 'en' ? en : it;

const urlInput = $('spotifyUrl');
const pasteBtn = $('pasteBtn');
const clearUrlBtn = $('clearUrlBtn');
const startBtn = $('startBtn');
const errorBox = $('errorBox');
const previewCard = $('previewCard');
const previewFixture = document.body.dataset.previewFixture === 'true';
const previewCatalog = document.body.dataset.previewCatalog === 'true';
const downloadEnabled = document.body.dataset.downloadEnabled === 'true';
const previewOnly = previewFixture || (previewCatalog && !downloadEnabled);
const previewStatus = $('previewStatus');
const previewImage = $('previewImage');
const previewTitle = $('previewTitle');
const previewType = $('previewType');
const bitrate = $('bitrate');
const playlistNumbering = $('playlistNumbering');
const refreshMetadata = $('refreshMetadata');
const jobPanel = $('jobPanel');
const statusTitle = $('statusTitle');
const statusSubtitle = $('statusSubtitle');
const spinner = $('spinner');
const mp3Count = $('mp3Count');
const spotifyCount = $('spotifyCount');
const elapsed = $('elapsed');
const folderNameEl = $('folderName');
const filesBody = $('filesBody');
const logsEl = $('logs');
const runningActions = $('runningActions');
const doneActions = $('doneActions');
const zipNote = $('zipNote');
const zipBtn = $('zipBtn');
const openFolderBtn = $('openFolderBtn');
const retryMissingBtn = $('retryMissingBtn');
const cancelBtn = $('cancelBtn');
const newDownloadBtn = $('newDownloadBtn');
const clearBtn = $('clearBtn');
const progressBar = $('progressBar');
const progressTrack = $('progressTrack');
const libraryGrid = $('libraryGrid');
const refreshLibraryBtn = $('refreshLibraryBtn');
const openDownloadsTop = $('openDownloadsTop');
const systemStatus = $('systemStatus');
const toast = $('toast');
const metadataHint = $('metadataHint');
const footerText = $('footerText');

const downloadModal = $('downloadModal');
const downloadModalClose = $('downloadModalClose');
const destinationPath = $('destinationPath');
const browseDestinationBtn = $('browseDestinationBtn');
const resetDestinationBtn = $('resetDestinationBtn');
const destinationStatus = $('destinationStatus');
const layoutGrid = $('layoutGrid');
const layoutTree = $('layoutTree');
const layoutPreviewBadge = $('layoutPreviewBadge');
const layoutWarning = $('layoutWarning');
const modalError = $('modalError');
const cancelModalBtn = $('cancelModalBtn');
const confirmDownloadBtn = $('confirmDownloadBtn');
const filenameRuleText = $('filenameRuleText');
const trackSummary = $('trackSummary');
const trackFilters = $('trackFilters');
const exportToggle = $('exportToggle');
const exportPanel = $('exportPanel');
const exportFormat = $('exportFormat');
const exportTrack = $('exportTrack');
const exportHint = $('exportHint');
const exportStart = $('exportStart');
const exportOpen = $('exportOpen');
const exportStatus = $('exportStatus');
const exportProgress = $('exportProgress');
const exportErrors = $('exportErrors');
let exportTimer = null;
let exportPanelJob = null;
let exportRequest = false;


let activeJob = null;
let activeDownloadConfig = null;
let activeLayout = 'content';
let pollTimer = null;
let previewTimer = null;
let previewController = null;
let completionNotified = false;
let currentPreview = null;
let currentPreviewUrl = '';
let defaultDestination = '';
let activeTrackFilter = 'all';
let lastTrackFingerprint = '';
let statusPollInFlight = false;
let lastJobData = null;
const activeJobStorageKey = 'spotifyMp3.activeJob.v36';

const preferenceKeys = {
  destination: 'spotifyMp3.lastDestination.v341',
  layout: 'spotifyMp3.lastLayout.v341'
};

const typeLabels = {
  track: ui("Brano", "Track"),
  album: 'Album · EP · Compilation',
  playlist: 'Playlist',
  artist: ui("Artista", "Artist"),
  music: 'Spotify'
};

const layoutLabels = {
  content: ui("Cartella contenuto", "Content folder"),
  flat: ui("File direttamente", "Files directly"),
  album: 'Album',
  artist: ui("Artista", "Artist"),
  artist_album: ui("Artista / Album", "Artist / Album"),
  content_artist_album: ui("Contenuto / Artista / Album", "Content / Artist / Album")
};

const dedicatedLayouts = new Set(['content', 'content_artist_album']);

function showError(message) {
  errorBox.textContent = message;
  errorBox.classList.remove('hidden');
}

function hideError() {
  errorBox.classList.add('hidden');
  errorBox.textContent = '';
}

function showModalError(message) {
  modalError.textContent = message;
  modalError.classList.remove('hidden');
}

function hideModalError() {
  modalError.classList.add('hidden');
  modalError.textContent = '';
}

function showToast(message) {
  toast.textContent = message;
  toast.classList.remove('hidden');
  window.clearTimeout(showToast.timer);
  showToast.timer = window.setTimeout(() => toast.classList.add('hidden'), 3200);
}

function normalizedPathText(value) {
  return String(value || '').trim().replace(/[\\/]+$/, '').toLowerCase();
}

function updateDestinationStatus(message = '') {
  if (!destinationStatus) return;
  if (message) {
    destinationStatus.textContent = message;
    return;
  }
  const current = destinationPath.value.trim();
  if (!current || normalizedPathText(current) === normalizedPathText(defaultDestination)) {
    destinationStatus.textContent = ui("Destinazione predefinita dell’app", "Default application destination");
  } else {
    destinationStatus.textContent = ui("Cartella personalizzata", "Custom folder");
  }
}

function restoreDownloadPreferences() {
  try {
    const savedDestination = window.localStorage.getItem(preferenceKeys.destination);
    const savedLayout = window.localStorage.getItem(preferenceKeys.layout);
    if (savedDestination) destinationPath.value = savedDestination;
    if (savedLayout && Object.prototype.hasOwnProperty.call(layoutLabels, savedLayout)) {
      const radio = document.querySelector(`input[name="outputLayout"][value="${savedLayout}"]`);
      if (radio) radio.checked = true;
    }
  } catch {
    // Local storage is optional; the app still works with per-download choices.
  }
  updateDestinationStatus();
}

function saveDownloadPreferences(config) {
  try {
    window.localStorage.setItem(preferenceKeys.destination, config.destination_root);
    window.localStorage.setItem(preferenceKeys.layout, config.layout);
  } catch {
    // Ignore browsers that disable local storage on localhost.
  }
}

function formatElapsed(totalSeconds) {
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return `${minutes}:${String(seconds).padStart(2, '0')}`;
}

function labelForStatus(status) {
  return {
    queued: ui("In coda…", "Queued…"),
    resolving: ui("Identifico il contenuto…", "Identifying content…"),
    running: ui("Download in corso…", "Downloading…"),
    canceling: ui("Sto annullando…", "Canceling…"),
    canceled: ui("Download annullato", "Download canceled"),
    done: ui("Download completato", "Download complete"),
    partial: ui("Completato con alcuni errori", "Completed with some errors"),
    error: ui("Download fallito", "Download failed")
  }[status] || status;
}

function subtitleForStatus(status, count, failedCount = 0, expectedCount = 0, presentCount = 0, searchDone = 0, matchedCount = 0, legacyCount = 0) {
  const coverage = expectedCount ? ui(`${presentCount}/${expectedCount} voci Spotify presenti`, `${presentCount}/${expectedCount} Spotify entries present`) : '';
  const searchProgress = searchDone ? ui(`${searchDone} tracce analizzate, ${matchedCount} con sorgente verificata`, `${searchDone} tracks checked, ${matchedCount} verified sources`) : '';
  return {
    queued: ui("Il motore sta per partire.", "The engine is about to start."),
    resolving: searchProgress || (expectedCount ? ui(`Manifest Spotify: ${expectedCount} voci. Verifico titolo, artista, versione e durata.`, `Spotify manifest: ${expectedCount} entries. Checking title, artist, version and duration.`) : ui("Recupero il manifest e i metadata Spotify.", "Retrieving Spotify manifest and metadata.")),
    running: coverage ? ui(`${coverage}. Scarico solo sorgenti che superano i controlli di corrispondenza.`, `${coverage}. Downloading only sources that pass matching checks.`) : (count ? ui(`${count} file già pronti nella destinazione.`, `${count} files already in the destination.`) : ui("Scarico le sorgenti già verificate.", "Downloading verified sources.")),
    canceling: ui("Interrompo il processo e lascio intatti i file già completati.", "Stopping the process and preserving completed files."),
    canceled: coverage || ui(`${count} file completati prima dell’annullamento.`, `${count} files completed before cancellation.`),
    done: coverage ? `${coverage}. Nessuna voce del manifest risulta mancante${legacyCount ? `; ${legacyCount} file legacy sono stati preservati` : ''}.` : ui(`${count} MP3 pronti, numerati e completi di tag.`, `${count} MP3s ready, numbered and tagged.`),
    partial: coverage ? ui(`${coverage}; ${failedCount || 'alcune'} voci restano mancanti.`, `${coverage}; ${failedCount || 'some'} entries remain missing.`) : ui(`${count} MP3 pronti; ${failedCount || 'alcune'} tracce non sono state trovate o scaricate.`, `${count} MP3s ready; ${failedCount || 'some'} tracks could not be found or downloaded.`),
    error: expectedCount ? ui(`0/${expectedCount} voci Spotify completate oppure il motore ha incontrato un errore.`, `0/${expectedCount} Spotify entries completed or the engine encountered an error.`) : ui("Nessun file completato oppure il motore ha incontrato un errore.", "No files completed or the engine encountered an error.")
  }[status] || '';
}

function pathForDownload(jobId, relativePath) {
  const encoded = relativePath.split('/').map(encodeURIComponent).join('/');
  return `/file/${jobId}/${encoded}`;
}

const trackStateLabels = {
  waiting: ui("In attesa", "Waiting"),
  searching: ui("In ricerca", "Searching"),
  matched: ui("Sorgente trovata", "Source found"),
  unmatched: ui("Da recuperare", "Missing source"),
  downloading: ui("In download", "Downloading"),
  ready: ui("MP3 pronto", "MP3 ready"),
  missing: ui("Non recuperata", "Missing"),
  unknown: ui("Metadata mancanti", "Missing metadata"),
  canceled: ui("Non completata", "Incomplete")
};

function renderTracks(jobId, tracks, files = [], jobStatus = 'queued') {
  const sourceRows = tracks.length ? tracks : files.map((file, index) => ({
    key: file.path || String(index),
    number: file.track?.split('/')[0] || String(index + 1),
    title: file.title || file.filename,
    artist: file.artist,
    album: file.album,
    duration: file.duration,
    state: 'ready',
    file_path: file.path
  }));
  const ready = sourceRows.filter((row) => row.state === 'ready').length;
  const pending = sourceRows.length - ready;
  const shown = sourceRows.filter((row) => activeTrackFilter === 'all'
    || (activeTrackFilter === 'ready' ? row.state === 'ready' : row.state !== 'ready'));
  trackSummary.textContent = sourceRows.length
    ? ui(`${sourceRows.length} voci · ${ready} MP3 pronti · ${pending} da completare`, `${sourceRows.length} entries · ${ready} MP3s ready · ${pending} pending`)
    : ui("L’elenco completo apparirà dopo la lettura di Spotify, prima del download.", "The complete track list appears after reading Spotify, before downloading.");
  trackFilters.classList.toggle('hidden', !sourceRows.length);
  for (const button of trackFilters.querySelectorAll('[data-track-filter]')) {
    const selected = button.dataset.trackFilter === activeTrackFilter;
    button.classList.toggle('active', selected);
    button.setAttribute('aria-pressed', String(selected));
  }
  const fingerprint = JSON.stringify([jobId, jobStatus, activeTrackFilter, shown.map((row) =>
    [row.key, row.state, row.file_path, row.title, row.artist, row.album, row.number, row.duration])]);
  if (fingerprint === lastTrackFingerprint) return;
  lastTrackFingerprint = fingerprint;

  if (!sourceRows.length) {
    const message = ['error', 'canceled'].includes(jobStatus)
      ? ui("Elenco Spotify non disponibile. Controlla il log tecnico per il motivo.", "Spotify track list unavailable. Check the technical log.")
      : ui("Sto preparando l’elenco delle tracce Spotify…", "Preparing the Spotify track list…");
    filesBody.innerHTML = `<tr class="empty-row"><td colspan="7">${message}</td></tr>`;
    return;
  }
  if (!shown.length) {
    filesBody.innerHTML = `<tr class="empty-row"><td colspan="7">${ui("Nessuna traccia per questo filtro.", "No tracks for this filter.")}</td></tr>`;
    return;
  }
  const fragment = document.createDocumentFragment();
  for (const track of shown) {
    const row = document.createElement('tr');
    row.className = `track-row track-row-${['ready', 'missing', 'unmatched', 'downloading'].includes(track.state) ? track.state : 'waiting'}`;
    const state = trackStateLabels[track.state] || ui("In attesa", "Waiting");
    const link = track.file_path
      ? `<a class="track-link" href="${pathForDownload(jobId, track.file_path)}" title="${ui('Scarica questo MP3', 'Download this MP3')}">MP3 ↓</a>`
      : '<span class="table-empty-action">—</span>';
    row.innerHTML = `
      <td class="track-number">${escapeHtml(track.number || '—')}</td>
      <td class="title-cell" title="${escapeHtml(track.title || '')}">${escapeHtml(track.title || '—')}</td>
      <td>${escapeHtml(track.artist || '—')}</td>
      <td>${escapeHtml(track.album || '—')}</td>
      <td>${escapeHtml(track.duration || '—')}</td>
      <td><span class="track-state state-${escapeHtml(track.state || 'waiting')}">${escapeHtml(state)}</span></td>
      <td>${link}</td>
    `;
    fragment.appendChild(row);
  }
  filesBody.replaceChildren(fragment);
}

function escapeHtml(text) {
  const div = document.createElement('div');
  div.textContent = String(text ?? '');
  return div.innerHTML;
}

function safeExampleText(text, fallback) {
  const cleaned = String(text || '')
    .replace(/[\\/:*?"<>|]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
  return cleaned || fallback;
}

function detectTypeFromUrl(value) {
  const url = String(value || '').trim();
  const uri = url.match(/^spotify:(track|album|playlist|artist):/i);
  if (uri) return uri[1].toLowerCase();
  const path = url.replace(/^https?:\/\/[^/]+\//i, '').split(/[?#]/)[0];
  const parts = path.split('/').filter(Boolean).filter((part) => !part.startsWith('intl-'));
  const embedIndex = parts[0] === 'embed' ? 1 : 0;
  const type = parts[embedIndex];
  return ['track', 'album', 'playlist', 'artist'].includes(type) ? type : 'music';
}

function setPreview(data, sourceUrl) {
  currentPreview = data;
  currentPreviewUrl = sourceUrl;
  previewTitle.textContent = data.title;
  if (previewFixture) $('previewDetails').textContent = ui("Demo offline · ", "Offline demo · ") + data.canonical_url;
  if (previewCatalog) $('previewDetails').textContent = (data.source === 'spotdl' ? 'spotDL · ' + data.canonical_url : 'MusicBrainz · ' + data.catalog_url);
  previewType.textContent = typeLabels[data.type] || 'Spotify';
  if (data.thumbnail && !previewOnly) {
    previewImage.src = data.thumbnail;
    previewImage.classList.remove('hidden');
  } else {
    previewImage.removeAttribute('src');
    previewImage.classList.add('hidden');
  }
  previewCard.classList.remove('hidden');
  previewCard.classList.toggle('no-cover', !data.thumbnail);
  resetCatalogTracks();
  if (previewCatalog && (['track', 'album', 'artist'].includes(data.type) || (data.source === 'spotdl' && data.type === 'playlist'))) {
    $('catalogTracks').classList.remove('hidden');
    $('catalogTracksBtn').textContent = data.type === 'artist' && data.source !== 'spotdl' ? ui("Elenca pubblicazioni", "List releases") : ui("Elenca tracce", "List tracks");
  }
  renderLayoutPreview();
}

let catalogTracksController;
let selectedCatalogUrl;
let commonsDiscoverController;
function resetCommonsDiscovery() {
  commonsDiscoverController?.abort();
  $('commonsDiscoverBtn').disabled = false;
  $('commonsDiscoverStatus').textContent = '';
  $('commonsCandidates').replaceChildren();
}

function resetCatalogTracks() {
  if (!previewCatalog) return;
  catalogTracksController?.abort();
  selectedCatalogUrl = null;
  $('catalogExport').classList.add('hidden');
  $('catalogRefreshTags').checked = false;
  $('catalogExportStatus').textContent = '';
  $('commonsSources').value = '';
  resetCommonsDiscovery();
  $('catalogTracks').classList.add('hidden');
  $('catalogTrackList').replaceChildren();
  $('catalogTracksStatus').textContent = '';
  $('catalogTracksBtn').disabled = false;
}

async function loadCatalogTracks(releaseUrl = null, offset = 0) {
  const preview = currentPreview;
  const url = urlInput.value.trim();
  if (!preview || currentPreviewUrl !== url) return;
  catalogTracksController?.abort();
  selectedCatalogUrl = null;
  const controller = new AbortController();
  catalogTracksController = controller;
  $('catalogTracksBtn').disabled = true;
  $('catalogExport').classList.add('hidden');
  $('catalogRefreshTags').checked = false;
  $('catalogExportStatus').textContent = '';
  $('commonsSources').value = '';
  resetCommonsDiscovery();
  $('catalogTrackList').replaceChildren();
  $('catalogTracksStatus').textContent = ui("Caricamento…", "Loading…");
  try {
    const response = await fetch('/api/preview', {method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({url, manifest: true, ...(releaseUrl ? {catalog_url: releaseUrl} : {offset})}), signal: controller.signal});
    const data = await response.json();
    if (controller.signal.aborted || currentPreview !== preview || urlInput.value.trim() !== url) return;
    if (!response.ok) throw Error(data.error || ui("Catalogo non disponibile", "Catalog unavailable"));
    if (data.catalog_url !== (releaseUrl || preview.catalog_url)) throw Error(ui("Catalogo cambiato; aggiorna l’anteprima", "Catalog changed; refresh preview"));
    if (preview.type === 'artist' && preview.source !== 'spotdl' && !releaseUrl) {
      for (const release of data.releases) {
        const li = document.createElement('li');
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'input-action';
        button.textContent = [release.title, release.date, release.country, release.disambiguation].filter(Boolean).join(' · ');
        button.addEventListener('click', () => loadCatalogTracks(release.catalog_url));
        li.append(button);
        $('catalogTrackList').append(li);
      }
      for (const [label, page] of [[ui("Precedente", "Previous"), offset > 0 ? Math.max(0, offset - 25) : null], [ui("Successiva", "Next"), data.next_offset]]) {
        if (page === null) continue;
        const li = document.createElement('li');
        const button = document.createElement('button');
        button.type = 'button';
        button.textContent = label;
        button.addEventListener('click', () => loadCatalogTracks(null, page));
        li.append(button);
        $('catalogTrackList').append(li);
      }
      $('catalogTracksStatus').textContent = `${data.release_count} · MusicBrainz · ${ui('Pubblicazioni', 'Releases')}`;
      return;
    }
    selectedCatalogUrl = data.catalog_url;
    for (const track of data.tracks) {
      const li = document.createElement('li');
      const number = track.disc_number ? `${track.disc_number}-${track.track_number} · ` : '';
      li.textContent = number + track.name + (track.artists.length ? ' — ' + track.artists.join(', ') : '');
      $('catalogTrackList').append(li);
    }
    $('catalogTracksStatus').textContent = `${releaseUrl ? data.title + " · " : ""}${data.track_count} · ${data.source === 'spotdl' ? 'spotDL' : 'MusicBrainz'} · ${ui('Solo metadati', 'Metadata only')}`;
    if (window.trackToFileLocal?.convertCatalog) $('catalogExport').classList.remove('hidden');
  } catch (error) {
    if (!controller.signal.aborted && currentPreview === preview) $('catalogTracksStatus').textContent = ui("Elenco non disponibile: ", "List unavailable: ") + error.message;
  } finally {
    if (!controller.signal.aborted && currentPreview === preview) $('catalogTracksBtn').disabled = false;
  }
}
if (previewCatalog) $('catalogTracksBtn').addEventListener('click', () => loadCatalogTracks());

if (previewCatalog) $('commonsDiscoverBtn').addEventListener('click', async () => {
  const preview = currentPreview;
  const url = urlInput.value.trim();
  if (!preview || currentPreviewUrl !== url || $('catalogExport').classList.contains('hidden')) return;
  const catalogUrl = selectedCatalogUrl;
  if (!catalogUrl) return;
  resetCommonsDiscovery();
  const controller = new AbortController();
  commonsDiscoverController = controller;
  const current = () => !controller.signal.aborted && currentPreview === preview && selectedCatalogUrl === catalogUrl && urlInput.value.trim() === url;
  $('commonsDiscoverBtn').disabled = true;
  $('commonsDiscoverStatus').textContent = ui("Ricerca…", "Searching…");
  try {
    const response = await fetch('/api/preview', {method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({url, catalog_url: catalogUrl, discover: true}), signal: controller.signal});
    const data = await response.json();
    if (!current()) return;
    if (!response.ok) throw Error(data.error || ui("Ricerca non disponibile", "Search unavailable"));
    if (data.catalog_url !== catalogUrl) throw Error(ui("Catalogo cambiato; aggiorna l’anteprima", "Catalog changed; refresh preview"));
    for (const candidate of data.candidates) {
      const li = document.createElement('li');
      const label = document.createElement('span');
      label.textContent = candidate.title + ' · CC0 · ' + Math.ceil(candidate.bytes / 1024) + ' KiB ';
      const add = document.createElement('button');
      add.type = 'button';
      add.className = 'input-action';
      add.textContent = ui("Seleziona", "Select");
      add.addEventListener('click', () => {
        if (!current()) return;
        const field = $('commonsSources');
        const selected = field.value.split(/\r?\n/).map(s => s.trim()).filter(Boolean);
        if (!selected.includes(candidate.page) && selected.length < 20) field.value = [...selected, candidate.page].join('\n');
        add.disabled = field.value.split(/\r?\n/).includes(candidate.page);
      });
      li.append(label, add);
      $('commonsCandidates').append(li);
    }
    $('commonsDiscoverStatus').textContent = data.candidates.length
      ? `${data.candidates.length} ${ui('candidati da verificare', 'candidates to review')}` + (data.limited ? ui(" · risultati limitati", " · limited results") : '')
      : ui("Nessun candidato in questa ricerca", "No candidates in this search");
  } catch (error) {
    if (current()) $('commonsDiscoverStatus').textContent = ui("Ricerca non disponibile: ", "Search unavailable: ") + error.message;
  } finally {
    if (current()) $('commonsDiscoverBtn').disabled = false;
  }
});

async function exportCatalog(online = false) {
  const preview = currentPreview;
  const url = urlInput.value.trim();
  if (!preview || currentPreviewUrl !== url || $('catalogExport').classList.contains('hidden')) return;
  const catalogUrl = selectedCatalogUrl;
  if (!catalogUrl) return;
  const sources = online ? $('commonsSources').value.split(/\r?\n/).map(s => s.trim()).filter(Boolean) : null;
  if (online && (!sources.length || sources.length > 20)) {
    $('catalogExportStatus').textContent = ui("Inserisci 1–20 link Commons", "Enter 1–20 Commons links");
    return;
  }
  const buttons = [$('catalogExportBtn'), $('commonsExportBtn')];
  if (buttons.some(button => button.disabled)) return;
  buttons.forEach(button => button.disabled = true);
  $('catalogExportStatus').textContent = online ? ui("Conferma sorgenti e destinazione", "Confirm sources and destination") : ui("Seleziona i file e conferma", "Select files and confirm");
  try {
    const format = $('catalogExportFormat').value;
    const quality = format === 'mp3' ? $('catalogBitrate').value : 'auto';
    const layout = $('catalogLayout').value;
    const reuse = $('catalogReuse').checked;
    const refresh = format === 'mp3' && reuse && $('catalogRefreshTags').checked;
    const result = await (online ? window.trackToFileLocal.convertCatalogOnline(format, url, catalogUrl, sources, quality, layout, reuse, refresh) : window.trackToFileLocal.convertCatalog(format, url, catalogUrl, quality, layout, reuse, refresh));
    if (currentPreview === preview && selectedCatalogUrl === catalogUrl && currentPreviewUrl === url)
      $('catalogExportStatus').textContent = ({done: ui("Completato", "Done"), canceled: ui("Annullato", "Canceled"), partial: ui("Parziale", "Partial"), busy: ui("In corso", "Busy")})[result] || ui("Errore", "Error");
  } catch (error) {
    if (currentPreview === preview && selectedCatalogUrl === catalogUrl) $('catalogExportStatus').textContent = ui("Errore: ", "Error: ") + error.message;
  } finally { buttons.forEach(button => button.disabled = false); void refreshExportLibrary(); }
}
async function refreshExportLibrary() {
  const api = window.trackToFileLocal;
  if (!previewCatalog || !api?.library) return;
  const list = $('exportLibraryList'), status = $('exportLibraryStatus');
  try {
    const data = await api.library();
    list.replaceChildren();
    $('retryCatalogJob').disabled = !data.canRetry;
    for (const entry of data.entries) {
      const li = document.createElement('li');
      const title = document.createElement('span');
      title.textContent = `${entry.title} · ${entry.format.toUpperCase()} · ${entry.available}/${entry.tracked} `;
      title.title = entry.folder;
      const button = document.createElement('button');
      button.type = 'button'; button.className = 'input-action';
      button.textContent = ui("Apri cartella", "Open folder"); button.disabled = !entry.can_open;
      button.addEventListener('click', async () => {
        try { await api.openExportFolder(entry.id); }
        catch (error) { status.textContent = error.message; }
      });
      li.append(title, button); list.append(li);
    }
    status.textContent = data.entries.length ? '' : ui("Nessuna esportazione indicizzata", "No indexed exports");
  } catch (error) { status.textContent = error.message; $('retryCatalogJob').disabled = true; }
}
// Read the parent's existing polling snapshot; never expose its worker capability.
let lastExportSnapshot = '';
let lastExportBusy = false;
async function refreshExportJob() {
  const api = window.trackToFileLocal;
  if (!previewCatalog || !api?.exportJob) return;
  try {
    const job = await api.exportJob();
    const snapshot = JSON.stringify(job);
    if (snapshot === lastExportSnapshot) return;
    lastExportSnapshot = snapshot;
    if (lastExportBusy && !job.busy) void refreshExportLibrary();
    lastExportBusy = job.busy;
    if (job.status === 'idle') return;
    $('exportJobPanel').classList.remove('hidden');
    const labels = {preparing: ui("Preparazione", "Preparing"), running: ui("In corso", "Running"),
      done: ui("Completato", "Done"), partial: ui("Parziale", "Partial"), canceled: ui("Annullato", "Canceled"), error: ui("Errore", "Error")};
    const acquiring = job.status === 'running' && job.phase === 'acquiring';
    const progress = $('exportJobProgress');
    if (acquiring || job.status === 'preparing') progress.removeAttribute('value');
    else { progress.max = Math.max(1, job.total || 0); progress.value = job.completed || 0; }
    $('exportJobStatus').textContent = `${labels[job.status] || job.status} · ${job.format.toUpperCase()}` +
      (acquiring || job.status === 'preparing' ? '' : ` · ${job.completed || 0}/${job.total || 0} · ${job.reused || 0} ${ui('riutilizzati', 'reused')} · ${job.refreshed || 0} ${ui('tag aggiornati', 'tags updated')}`);
    $('exportJobCurrent').textContent = acquiring ? ui("Acquisizione sorgenti", "Acquiring sources") : (job.current || '');
    $('cancelExportJob').disabled = !job.canCancel;
    $('exportJobCancelStatus').textContent = job.status === 'running' && job.cancelPending
      ? ui("Annullamento richiesto, attendo il prossimo punto sicuro", "Cancel requested, waiting for a safe boundary") : '';
    const results = {converted: ui("Creato", "Created"), reused: ui("Riutilizzato", "Reused"), refreshed: ui("Tag aggiornati", "Tags updated")};
    $('exportJobLog').textContent = [...(job.events || []).map(event => `${results[event.result] || event.result}: ${event.name}`),
      ...(job.errors || []).map(error => `${ui('Errore', 'Error')}: ${error}`)].join('\n');
  } catch (error) {
    $('cancelExportJob').disabled = true;
    if (!$('exportJobPanel').classList.contains('hidden')) $('exportJobCancelStatus').textContent = error.message;
  } finally { window.setTimeout(refreshExportJob, 500); }
}
const spotifyConfig = $('spotifyConfig');
if (spotifyConfig) {
  spotifyConfig.addEventListener('submit', async event => {
    event.preventDefault();
    const button = spotifyConfig.querySelector('button');
    if (button.disabled || !window.trackToFileLocal?.configureSpotify) return;
    const values = ['spotifyClientId', 'spotifyClientSecret', 'spotifyAccessToken'].map(id => $(id).value);
    spotifyConfig.reset();
    button.disabled = true;
    const status = $('spotifyConfigStatus');
    try {
      status.textContent = ui("Configurazione locale…", "Local setup…");
      await window.trackToFileLocal.configureSpotify(...values);
    } catch (_) {
      status.textContent = ui("Configurazione non riuscita. Verifica i dati e termina eventuali esportazioni.", "Setup failed. Check credentials and finish any exports.");
    } finally { button.disabled = false; }
  });
}
if (previewCatalog) {
  $('cancelExportJob').addEventListener('click', async () => {
    const button = $('cancelExportJob');
    button.disabled = true;
    try { await window.trackToFileLocal.cancelExport(); }
    catch (error) { lastExportSnapshot = ''; $('exportJobCancelStatus').textContent = error.message; }
  });
  void refreshExportJob();
  $('refreshExportLibrary').addEventListener('click', refreshExportLibrary);
  $('retryCatalogJob').addEventListener('click', async () => {
    const button = $('retryCatalogJob');
    button.disabled = true;
    try { await window.trackToFileLocal.retryCatalog(); }
    catch (error) { $('exportLibraryStatus').textContent = error.message; }
    finally { await refreshExportLibrary(); }
  });
  void refreshExportLibrary();
  const format = $('localConvertFormat'), quality = $('localConvertBitrate'), button = $('localConvertBtn');
  format.addEventListener('change', () => { $('localConvertQuality').hidden = format.value !== 'mp3'; });
  button.addEventListener('click', async () => {
    if (!window.trackToFileLocal || button.disabled) return;
    button.disabled = format.disabled = quality.disabled = true;
    $('localConvertStatus').textContent = ui("Seleziona i file e conferma", "Select files and confirm");
    try {
      const result = await window.trackToFileLocal.convert(format.value, format.value === 'mp3' ? quality.value : 'auto');
      $('localConvertStatus').textContent = ({done: ui("Completato", "Done"), canceled: ui("Annullato", "Canceled"), partial: ui("Parziale", "Partial"), busy: ui("In corso", "Busy")})[result] || ui("Errore", "Error");
    } catch (error) {
      $('localConvertStatus').textContent = ui("Errore: ", "Error: ") + error.message;
    } finally { button.disabled = format.disabled = quality.disabled = false; void refreshExportLibrary(); }
  });
  const syncTagRefresh = () => {
    const mp3 = $('catalogExportFormat').value === 'mp3';
    $('catalogMp3Quality').hidden = !mp3;
    const checkbox = $('catalogRefreshTags');
    checkbox.disabled = !mp3 || !$('catalogReuse').checked;
    if (checkbox.disabled) checkbox.checked = false;
  };
  $('catalogExportFormat').addEventListener('change', syncTagRefresh);
  $('catalogReuse').addEventListener('change', syncTagRefresh);
  syncTagRefresh();
  $('catalogExportBtn').addEventListener('click', () => exportCatalog());
  $('commonsExportBtn').addEventListener('click', () => exportCatalog(true));
}

function clearPreview() {
  resetCatalogTracks();
  currentPreview = null;
  currentPreviewUrl = '';
  previewCard.classList.add('hidden');
  previewImage.removeAttribute('src');
}

async function requestPreview(refresh = false) {
  const url = urlInput.value.trim();
  clearUrlBtn.classList.toggle('hidden', !url);
  if (previewController) previewController.abort();
  if (!url || (!previewOnly && !url.includes('spotify.com') && !url.startsWith('spotify:') && !url.includes('spotify.link'))) {
    clearPreview();
    if (previewStatus) previewStatus.textContent = '';
    return null;
  }

  if (!refresh && currentPreview && currentPreviewUrl === url) return currentPreview;
  const controller = new AbortController();
  previewController = controller;
  if (previewStatus) previewStatus.textContent = ui("Caricamento…", "Loading…");

  try {
    const res = await fetch('/api/preview', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(previewCatalog || previewOnly ? {url, refresh} : {url}),
      signal: controller.signal
    });
    const data = await res.json();
    if (controller.signal.aborted || urlInput.value.trim() !== url) return null;
    if (!res.ok) {
      clearPreview();
      if (previewStatus) previewStatus.textContent = res.status === 400 ? ui("Link non valido", "Invalid link") : (previewCatalog ? ui("Catalogo non disponibile: ", "Catalog unavailable: ") + (data.error || '') : ui("Anteprima non disponibile nella demo", "Not available in demo"));
      return null;
    }
    setPreview(data, url);
    if (previewStatus) previewStatus.textContent = previewCatalog ? (data.source === 'spotdl' ? 'spotDL' : 'MusicBrainz') + ui(" · Anteprima pronta", " · Preview ready") : ui("Anteprima demo pronta", "Demo preview ready");
    return data;
  } catch (err) {
    if (!controller.signal.aborted && urlInput.value.trim() === url && err.name !== 'AbortError') {
      clearPreview();
      if (previewStatus) previewStatus.textContent = ui("Errore anteprima", "Preview error");
    }
    return null;
  }
}

function schedulePreview() {
  clearUrlBtn.classList.toggle('hidden', !urlInput.value.trim());
  if (previewController) previewController.abort();
  clearPreview();
  if (previewStatus) previewStatus.textContent = '';
  window.clearTimeout(previewTimer);
  if (!previewCatalog) previewTimer = window.setTimeout(requestPreview, 420);
}

function selectedLayout() {
  return document.querySelector('input[name="outputLayout"]:checked')?.value || 'content';
}

function destinationBaseLabel() {
  const value = destinationPath.value.trim() || defaultDestination || 'downloads';
  const trimmed = value.replace(/[\\/]+$/, '');
  const parts = trimmed.split(/[\\/]/).filter(Boolean);
  return safeExampleText(parts.at(-1), 'downloads');
}

function renderLayoutPreview() {
  if (!layoutTree) return;
  const layout = selectedLayout();
  activeLayout = layout;
  const type = currentPreview?.type || detectTypeFromUrl(urlInput.value);
  const contentTitle = safeExampleText(currentPreview?.title, type === 'track' ? ui("Nome canzone", "Track name") : ui(`Nome ${typeLabels[type] || 'contenuto'}`, `${typeLabels[type] || 'Content'} name`));
  const base = destinationBaseLabel();
  const artist = type === 'artist' ? contentTitle : ui("Nome artista", "Artist name");
  const album = type === 'album' ? contentTitle : ui("Nome album", "Album name");
  const trackTitle = type === 'track' ? contentTitle : ui("Nome canzone", "Track name");
  const fileOne = type === 'track' ? `02 ${trackTitle}.mp3` : ui("01 Prima canzone.mp3", "01 First track.mp3");
  const fileTwo = type === 'track' ? null : ui("02 Seconda canzone.mp3", "02 Second track.mp3");

  const filesAt = (indent) => {
    const lines = [`${indent}${fileTwo ? '├──' : '└──'} ${fileOne}`];
    if (fileTwo) lines.push(`${indent}└── ${fileTwo}`);
    return lines;
  };

  let lines = [`${base}/`];
  if (layout === 'flat') {
    lines.push(...filesAt(''));
  } else if (layout === 'content') {
    lines.push(`└── ${contentTitle}/`);
    lines.push(...filesAt('    '));
  } else if (layout === 'album') {
    lines.push(`└── ${album}/`);
    lines.push(...filesAt('    '));
  } else if (layout === 'artist') {
    lines.push(`└── ${artist}/`);
    lines.push(...filesAt('    '));
  } else if (layout === 'artist_album') {
    lines.push(`└── ${artist}/`);
    lines.push(`    └── ${album}/`);
    lines.push(...filesAt('        '));
  } else if (layout === 'content_artist_album') {
    lines.push(`└── ${contentTitle}/`);
    lines.push(`    └── ${artist}/`);
    lines.push(`        └── ${album}/`);
    lines.push(...filesAt('            '));
  }

  layoutTree.textContent = lines.join('\n');
  layoutPreviewBadge.textContent = layoutLabels[layout] || ui("Struttura", "Layout");
  document.querySelectorAll('.layout-card').forEach((card) => {
    card.classList.toggle('selected', Boolean(card.querySelector('input:checked')));
  });

  if (filenameRuleText) {
    if (type === 'playlist' && playlistNumbering.checked) {
      filenameRuleText.innerHTML = ui("Ordine playlist attivo: i file usano <code>01</code>, <code>02</code>, <code>03</code> secondo la posizione nella playlist. Non devi gestire manualmente il numero disco.", "Playlist order enabled: files use <code>01</code>, <code>02</code>, <code>03</code> based on playlist position. Disc numbers are automatic.");
    } else {
      filenameRuleText.innerHTML = ui("Automatico: con un solo disco ottieni <code>01 Nome canzone.mp3</code>, <code>02 Nome canzone.mp3</code>, ecc. Solo se i metadata indicano più dischi l’app usa <code>1-01</code>, <code>2-01</code>, ecc.", "Automatic: for a single disc, use <code>01 Track name.mp3</code>, <code>02 Track name.mp3</code>, etc. Multiple discs use <code>1-01</code>, <code>2-01</code>, etc.");
    }
  }

  let warning = '';
  if (layout === 'flat') {
    warning = ui("Modalità più compatta: se due brani producono lo stesso nome, l’app aggiunge un suffisso per evitare sovrascritture. La cancellazione rimuove solo i file associati a questo download.", "Compact layout: filename collisions get a suffix to prevent overwrites. Deletion removes only files associated with this download.");
  } else if (['album', 'artist', 'artist_album'].includes(layout) && ['playlist', 'artist'].includes(type)) {
    warning = ui("Questo contenuto può creare più cartelle, perché i brani possono appartenere ad artisti o album diversi.", "This collection can create multiple folders for different artists or albums.");
  } else if (layout === 'content_artist_album') {
    warning = ui("Struttura più profonda ma molto ordinata: utile soprattutto per playlist e raccolte grandi.", "Deeper organized layout, useful for large collections and playlists.");
  }
  layoutWarning.textContent = warning;
  layoutWarning.classList.toggle('hidden', !warning);
}

async function openDownloadChooser() {
  hideError();
  hideModalError();
  if (previewTimer) {
    window.clearTimeout(previewTimer);
    previewTimer = null;
  }
  const url = urlInput.value.trim();
  if (!url) {
    showError(ui("Incolla prima un link Spotify.", "Paste a Spotify link first."));
    urlInput.focus();
    return;
  }

  if (!destinationPath.value.trim()) destinationPath.value = defaultDestination;
  if (!downloadEnabled && (!currentPreview || currentPreviewUrl !== url)) await requestPreview();
  renderLayoutPreview();
  downloadModal.classList.remove('hidden');
  document.body.classList.add('modal-open');
  window.setTimeout(() => destinationPath.focus(), 40);
}

function closeDownloadChooser() {
  downloadModal.classList.add('hidden');
  document.body.classList.remove('modal-open');
  hideModalError();
  startBtn.focus();
}

async function beginDownload(config, errorSurface = 'page') {
  hideError();
  if (pollTimer) window.clearInterval(pollTimer);
  completionNotified = false;
  startBtn.disabled = true;
  startBtn.textContent = ui("Avvio…", "Starting…");
  activeLayout = config.layout || 'content';

  try {
    let data;
    if (downloadEnabled) {
      data = await window.trackToFileDesktop.startDownload(config);
      if (data.canceled) {
        startBtn.disabled = false;
        startBtn.textContent = ui("Scarica MP3", "Download MP3");
        return false;
      }
      config = {...config, destination_root: data.destination_root};
      destinationPath.value = config.destination_root;
    } else {
      const res = await fetch('/api/start', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(config)
      });
      data = await res.json();
      if (!res.ok) throw new Error(data.error || ui("Impossibile avviare il download.", "Could not start download."));
    }

    resetExportPanel();
    activeJob = data.job_id;
    startBtn.textContent = ui("In corso…", "In progress…");
    activeDownloadConfig = {...config};
    try { window.sessionStorage.setItem(activeJobStorageKey, JSON.stringify({job_id: activeJob, config})); } catch {}
    saveDownloadPreferences(config);
    mp3Count.textContent = '0';
    spotifyCount.textContent = '—';
    elapsed.textContent = '0:00';
    statusTitle.textContent = ui("Preparazione…", "Preparing…");
    statusSubtitle.textContent = ui("Creo il manifest Spotify e verifico le sorgenti audio prima di scaricare.", "Creating Spotify manifest and verifying audio sources before downloading.");
    folderNameEl.textContent = config.destination_root || ui("In preparazione…", "Preparing…");
    folderNameEl.title = config.destination_root || '';
    jobPanel.classList.remove('hidden');
    lastTrackFingerprint = '';
    activeTrackFilter = 'all';
    renderTracks(activeJob, [], []);
    runningActions.classList.remove('hidden');
    doneActions.classList.add('hidden');
    zipNote.classList.add('hidden');
    spinner.classList.remove('hidden');
    progressBar.classList.remove('finished', 'canceled');
    progressBar.classList.add('indeterminate');
    clearBtn.textContent = ui("Elimina MP3 di questo download", "Delete MP3s from this download");
    jobPanel.scrollIntoView({behavior: 'smooth', block: 'start'});

    await pollStatus();
    if (activeJob && !completionNotified) pollTimer = window.setInterval(pollStatus, 1200);
    return true;
  } catch (err) {
    if (errorSurface === 'modal') showModalError(err.message);
    else showError(err.message);
    startBtn.disabled = false;
    startBtn.textContent = ui("Scarica", "Download");
    return false;
  }
}

async function confirmDownload() {
  hideModalError();
  const destination = destinationPath.value.trim() || defaultDestination;
  if (!destination && !downloadEnabled) {
    showModalError(ui("Indica una cartella di destinazione.", "Choose a destination folder."));
    destinationPath.focus();
    return;
  }

  const config = {
    url: urlInput.value.trim(),
    bitrate: bitrate.value,
    playlist_numbering: playlistNumbering.checked,
    refresh_metadata: refreshMetadata.checked,
    destination_root: destination,
    layout: selectedLayout()
  };

  confirmDownloadBtn.disabled = true;
  confirmDownloadBtn.textContent = ui("Avvio…", "Starting…");
  const started = await beginDownload(config, 'modal');
  confirmDownloadBtn.disabled = false;
  confirmDownloadBtn.textContent = ui("Avvia download", "Start download");
  if (started) closeDownloadChooser();
}

async function pollStatus() {
  if (!activeJob || statusPollInFlight) return;
  statusPollInFlight = true;
  const polledJob = activeJob;

  try {
    const res = await fetch(`/api/status/${polledJob}`);
    const data = await res.json();
    if (!res.ok) {
      const error = new Error(data.error || ui("Errore durante la lettura dello stato.", "Could not read job status."));
      error.status = res.status;
      throw error;
    }

    if (polledJob !== activeJob) return;
    lastJobData = data;
    statusTitle.textContent = labelForStatus(data.status);
    statusSubtitle.textContent = subtitleForStatus(data.status, data.mp3_count, data.failed_count, data.expected_count, data.present_count, data.search_done_count, data.matched_count, data.legacy_count);
    mp3Count.textContent = data.mp3_count;
    spotifyCount.textContent = data.expected_count ? `${data.present_count}/${data.expected_count}` : '—';
    elapsed.textContent = formatElapsed(data.elapsed);
    const destination = data.destination_path || data.folder_name || ui("In preparazione…", "Preparing…");
    folderNameEl.textContent = destination;
    folderNameEl.title = destination;
    activeLayout = data.layout || activeLayout;
    clearBtn.textContent = ui("Elimina MP3 di questo download", "Delete MP3s from this download");
    const nextLogs = data.logs.length ? data.logs.join('\n') : ui("In attesa…", "Waiting…");
    if (logsEl.textContent !== nextLogs) {
      const atBottom = logsEl.scrollHeight - logsEl.scrollTop - logsEl.clientHeight < 24;
      logsEl.textContent = nextLogs;
      if (atBottom) logsEl.scrollTop = logsEl.scrollHeight;
    }
    renderTracks(activeJob, data.tracks || [], data.files || [], data.status);
    if (data.expected_count) {
      const ratio = Math.min(100, Math.max(0, (data.present_count || 0) / data.expected_count * 100));
      progressBar.style.width = `${ratio}%`;
      progressBar.classList.remove('indeterminate');
      progressTrack.setAttribute('aria-valuenow', String(Math.round(ratio)));
    } else {
      progressBar.style.width = '';
      progressBar.classList.add('indeterminate');
      progressTrack.removeAttribute('aria-valuenow');
    }

    const running = ['queued', 'resolving', 'running', 'canceling'].includes(data.status);
    spinner.classList.toggle('hidden', !running);
    runningActions.classList.toggle('hidden', !running);
    doneActions.classList.toggle('hidden', running);
    const retryable = ['partial', 'error', 'canceled'].includes(data.status) && Boolean(activeDownloadConfig);
    retryMissingBtn.classList.toggle('hidden', !retryable);
    if (retryable) {
      retryMissingBtn.textContent = data.failed_count
        ? ui(`Riprova ${data.failed_count} mancanti`, `Retry ${data.failed_count} missing`)
        : ui("Riprova mancanti", "Retry missing tracks");
    }
    progressBar.classList.toggle('finished', data.status === 'done');
    progressBar.classList.toggle('canceled', data.status === 'canceled');

    if (!running) {
      if (pollTimer) window.clearInterval(pollTimer);
      pollTimer = null;
      startBtn.disabled = false;
      startBtn.textContent = ui("Scarica", "Download");
      zipNote.classList.toggle('hidden', !data.zip_available);
      zipBtn.classList.toggle('disabled', !data.zip_available);
      zipBtn.href = data.zip_available ? `/download/${activeJob}` : '#';
      updateExportChoices(data);
      document.title = data.status === 'done' ? ui("Completato · Spotify → MP3", "Completed · Spotify → MP3") : 'Spotify → MP3';

      if (!completionNotified) {
        completionNotified = true;
        const completionMessage = data.status === 'done'
          ? ui("Download completato.", "Download complete.")
          : data.status === 'partial'
            ? `${data.present_count || data.mp3_count}/${data.expected_count || '?'} voci Spotify presenti; ${data.failed_count || 'alcune'} mancanti.`
            : labelForStatus(data.status);
        showToast(completionMessage);
        loadLibrary();
      }
    } else {
      document.title = ui(`${data.mp3_count} MP3 · Download in corso`, `${data.mp3_count} MP3 · Downloading`);
    }
  } catch (err) {
    if (polledJob !== activeJob) return;
    showError(ui(`Non riesco ad aggiornare il pannello: ${err.message}`, `Could not update the panel: ${err.message}`));
    if (err.status === 404) {
      try { window.sessionStorage.removeItem(activeJobStorageKey); } catch {}
      if (pollTimer) window.clearInterval(pollTimer);
      pollTimer = null;
      activeJob = null;
      jobPanel.classList.add('hidden');
      startBtn.disabled = false;
      startBtn.textContent = ui("Scarica", "Download");
      showError(ui("Il job non è più disponibile, probabilmente perché il server è stato riavviato. I file già scaricati restano nella libreria.", "The job is no longer available, possibly because the server restarted. Downloaded files remain in the library."));
    }
  } finally {
    statusPollInFlight = false;
  }
}

async function loadLibrary() {
  try {
    const res = await fetch('/api/library');
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || ui("Libreria non disponibile.", "Library unavailable."));

    if (!data.items.length) {
      libraryGrid.innerHTML = '<div class="library-empty">Nessun download disponibile.</div>';
      return;
    }

    libraryGrid.innerHTML = '';
    data.items.forEach((item) => {
      const card = document.createElement('article');
      card.className = 'library-card';
      card.innerHTML = `
        <div class="library-card-head">
          <strong title="${escapeHtml(item.title)}">${escapeHtml(item.title)}</strong>
          <span class="type-chip">${escapeHtml(typeLabels[item.type] || ui("Musica", "Music"))}</span>
        </div>
        <div class="library-meta">
          <span>${item.count} MP3</span><span>·</span><span>${escapeHtml(item.modified_label)}</span><span>·</span><span>${escapeHtml(layoutLabels[item.layout] || ui("Cartella contenuto", "Content folder"))}</span>
        </div>
        <div class="library-destination" title="${escapeHtml(item.destination)}">${escapeHtml(item.destination)}</div>
        <button class="secondary small">Apri cartella</button>
      `;
      card.querySelector('button').addEventListener('click', async () => {
        try { await postJson('/api/library/open', {id: item.id}); }
        catch (err) { showError(err.message); }
      });
      libraryGrid.appendChild(card);
    });
  } catch (err) {
    libraryGrid.innerHTML = `<div class="library-empty">${escapeHtml(err.message)}</div>`;
  }
}

async function loadSystemStatus() {
  try {
    const res = await fetch('/api/system');
    const data = await res.json();
    if (!res.ok) throw new Error();
    if (previewCatalog) {
      systemStatus.textContent = ui("Locale", "Local");
      if (downloadEnabled) { restoreDownloadPreferences(); renderLayoutPreview(); }
      return;
    }
    defaultDestination = data.downloads || '';
    if (!destinationPath.value.trim()) destinationPath.value = defaultDestination;
    restoreDownloadPreferences();
    const denoState = data.deno_available ? 'Deno ✓' : 'Deno ⚠';
    systemStatus.innerHTML = `<i></i> v${escapeHtml(data.version || '3.7')} · ${escapeHtml(data.platform)} · spotDL ${escapeHtml(data.spotdl)} · ${denoState}`;
    systemStatus.title = data.deno_available
      ? `Deno disponibile: ${data.deno || 'rilevato'}`
      : 'Deno non rilevato: alcuni download YouTube possono fallire. Esegui REPAIR per ritentare la configurazione.';
    systemStatus.title += `\nPython ${data.python}\nDownloads predefinita: ${data.downloads}`;

    const manager = data.file_manager || 'file manager';
    openDownloadsTop.title = `Apri downloads predefinita nel ${manager}`;
    openFolderBtn.textContent = `Apri nel ${manager}`;
    if (data.platform === 'macOS') {
      metadataHint.textContent = 'Tag ID3 leggibili dall’app, Finder, Quick Look e app musicali';
      footerText.innerHTML = 'Tutto gira sul tuo Mac, su <code>127.0.0.1</code>. Gli MP3 vengono salvati soltanto nella destinazione che scegli.';
    } else if (data.platform === 'Windows') {
      metadataHint.textContent = 'Tag ID3 leggibili da Esplora file e dall’app';
      footerText.innerHTML = 'Tutto gira sul tuo PC, su <code>127.0.0.1</code>. Gli MP3 vengono salvati soltanto nella destinazione che scegli.';
    } else {
      footerText.innerHTML = 'Tutto gira in locale, su <code>127.0.0.1</code>. Gli MP3 vengono salvati soltanto nella destinazione che scegli.';
    }
    renderLayoutPreview();
  } catch {
    systemStatus.innerHTML = '<i></i> Locale';
  }
}

pasteBtn.addEventListener('click', async () => {
  hideError();
  try {
    urlInput.value = await navigator.clipboard.readText();
    urlInput.dispatchEvent(new Event('input'));
    urlInput.focus();
  } catch {
    const shortcut = navigator.platform.toLowerCase().includes('mac') ? '⌘V' : 'CTRL+V';
    showError(ui(`Il browser non ha consentito di leggere gli appunti. Incolla con ${shortcut}.`, `Clipboard access denied. Paste with ${shortcut}.`));
  }
});

clearUrlBtn.addEventListener('click', () => {
  urlInput.value = '';
  clearUrlBtn.classList.add('hidden');
  if (previewController) previewController.abort();
  window.clearTimeout(previewTimer);
  clearPreview();
  if (previewStatus) previewStatus.textContent = '';
  urlInput.focus();
});

urlInput.addEventListener('input', schedulePreview);
urlInput.addEventListener('paste', () => window.setTimeout(schedulePreview, 20));
urlInput.addEventListener('keydown', (event) => {
  if (event.key === 'Enter') previewOnly ? refreshFixturePreview() : openDownloadChooser();
});
function refreshFixturePreview() {
  window.clearTimeout(previewTimer);
  return requestPreview(true);
}
startBtn.addEventListener('click', previewOnly ? refreshFixturePreview : openDownloadChooser);
if (downloadEnabled) $('previewBtn').addEventListener('click', refreshFixturePreview);

downloadModalClose.addEventListener('click', closeDownloadChooser);
cancelModalBtn.addEventListener('click', closeDownloadChooser);
downloadModal.addEventListener('click', (event) => {
  if (event.target === downloadModal) closeDownloadChooser();
});
document.addEventListener('keydown', (event) => {
  if (event.key === 'Escape' && !downloadModal.classList.contains('hidden')) closeDownloadChooser();
});

layoutGrid.addEventListener('change', renderLayoutPreview);
playlistNumbering.addEventListener('change', renderLayoutPreview);
destinationPath.addEventListener('input', () => {
  updateDestinationStatus();
  renderLayoutPreview();
});
destinationPath.addEventListener('keydown', (event) => {
  if (event.key === 'Enter') {
    event.preventDefault();
    confirmDownload();
  }
});
resetDestinationBtn.addEventListener('click', () => {
  destinationPath.value = defaultDestination;
  try {
    window.localStorage.removeItem(preferenceKeys.destination);
  } catch {
    // Preference cleanup is optional.
  }
  hideModalError();
  updateDestinationStatus(ui("Destinazione predefinita dell’app", "Default application destination"));
  renderLayoutPreview();
  destinationPath.focus();
});

browseDestinationBtn.addEventListener('click', async () => {
  hideModalError();
  browseDestinationBtn.disabled = true;
  const oldLabel = browseDestinationBtn.textContent;
  browseDestinationBtn.textContent = ui("Apro selettore…", "Opening picker…");
  try {
    let data;
    if (window.trackToFileDesktop) {
      data = await window.trackToFileDesktop.pickDirectory();
    } else {
      const res = await fetch('/api/pick-folder', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({initial: destinationPath.value.trim() || defaultDestination})
      });
      data = await res.json();
      if (!res.ok) throw new Error(data.error || ui("Selettore cartella non disponibile.", "Folder picker unavailable."));
    }
    if (!data.canceled && data.path) {
      destinationPath.value = data.path;
      updateDestinationStatus();
      renderLayoutPreview();
      showToast(ui("Destinazione aggiornata.", "Destination updated."));
    }
  } catch (err) {
    showModalError(ui(`${err.message} In alternativa incolla il percorso qui sopra oppure premi “Usa Downloads”.`, `${err.message} Alternatively, paste the path above or choose “Use Downloads”.`));
  } finally {
    browseDestinationBtn.disabled = false;
    browseDestinationBtn.textContent = oldLabel;
  }
});

confirmDownloadBtn.addEventListener('click', confirmDownload);

async function postJson(url, payload = null) {
  if (downloadEnabled && /^\/api\/(cancel|open-folder)\/[a-f0-9]{12}$/.test(url)) return window.trackToFileDesktop.downloadAction(url);
  const options = {method: 'POST'};
  if (payload !== null) {
    options.headers = {'Content-Type': 'application/json'};
    options.body = JSON.stringify(payload);
  }
  let response;
  try {
    response = await fetch(url, options);
  } catch {
    throw new Error(ui("Server locale non raggiungibile. Controlla che la finestra di avvio sia ancora aperta.", "Local server unreachable. Check that the launch window is still open."));
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || ui(`Operazione non riuscita (${response.status}).`, `Operation failed (${response.status}).`));
  return data;
}

cancelBtn.addEventListener('click', async () => {
  if (!activeJob || !window.confirm(ui("Vuoi interrompere il download? I file già completati resteranno nella destinazione.", "Stop the download? Completed files remain in the destination."))) return;
  cancelBtn.disabled = true;
  try {
    await postJson(`/api/cancel/${activeJob}`);
    showToast(ui("Annullamento richiesto.", "Cancellation requested."));
  } catch (err) {
    showError(err.message);
  } finally {
    cancelBtn.disabled = false;
  }
});

openFolderBtn.addEventListener('click', async () => {
  if (!activeJob) return;
  try { await postJson(`/api/open-folder/${activeJob}`); }
  catch (err) { showError(err.message); }
});

openDownloadsTop.addEventListener('click', async () => {
  try { await postJson('/api/open-downloads'); }
  catch (err) { showError(err.message); }
});

zipBtn.addEventListener('click', () => {
  if (!zipBtn.classList.contains('disabled')) showToast(ui("Creo lo ZIP temporaneo…", "Creating temporary ZIP…"));
});

function resetExportPanel() {
  window.clearTimeout(exportTimer);
  exportTimer = null;
  exportPanelJob = null;
  exportPanel.classList.add('hidden');
  exportToggle.setAttribute('aria-expanded', 'false');
  exportOpen.classList.add('hidden');
  exportProgress.classList.add('hidden');
  exportErrors.classList.add('hidden');
  exportErrors.textContent = '';
  exportStatus.textContent = '';
  exportStart.disabled = false;
  exportFormat.disabled = false;
  exportTrack.disabled = false;
}

function updateExportChoices(data) {
  const paths = new Map();
  for (const track of data.tracks || []) {
    if (track.state === 'ready' && track.file_path) paths.set(track.file_path, track.title || track.file_path);
  }
  exportToggle.disabled = !paths.size;
  if (!paths.size) return;
  const selected = exportTrack.value;
  exportTrack.replaceChildren(new Option(ui(`Tutte le tracce disponibili (${paths.size})`, `All available tracks (${paths.size})`), ''));
  for (const [path, title] of paths) exportTrack.add(new Option(`${title} — ${path.split('/').at(-1)}`, path));
  if (paths.has(selected)) exportTrack.value = selected;
}

const exportHints = {
  wav: ui("WAV non compresso, utile per editing audio. I file possono occupare molto spazio.", "Uncompressed WAV for audio editing. Files may be large."),
  flac: ui("FLAC comprime senza ulteriori perdite rispetto all’audio MP3 decodificato.", "FLAC compresses decoded MP3 audio without additional loss."),
  m4a: ui("AAC in contenitore M4A, pratico per dispositivi Apple.", "AAC in an M4A container, suitable for Apple devices."),
  opus: ui("Opus: audio compresso efficiente, adatto a lettori moderni.", "Opus: efficient compressed audio for modern players."),
  ogg: ui("Ogg Vorbis: formato compresso aperto.", "Ogg Vorbis: open compressed format."),
  aiff: ui("AIFF non compresso, utile per strumenti di produzione audio.", "Uncompressed AIFF for audio production tools.")
};
exportFormat.addEventListener('change', () => {
  exportHint.textContent = `${exportHints[exportFormat.value]} ${ui("La conversione non recupera la qualità persa nell’MP3.", "Conversion does not restore lost MP3 quality.")}`;
});

async function pollExport(jobId) {
  if (jobId !== activeJob || jobId !== exportPanelJob) return;
  window.clearTimeout(exportTimer);
  try {
    const res = await fetch(`/api/export/${jobId}`);
    const state = await res.json();
    if (!res.ok) throw new Error(state.error || ui("Stato esportazione non disponibile.", "Export status unavailable."));
    if (jobId !== activeJob || jobId !== exportPanelJob) return;
    const running = state.status === 'running';
    const idle = !state.status || state.status === 'idle';
    exportStart.disabled = running || exportRequest;
    exportFormat.disabled = running;
    exportTrack.disabled = running;
    exportProgress.classList.toggle('hidden', idle);
    exportOpen.classList.toggle('hidden', !state.folder || running);
    exportErrors.classList.toggle('hidden', !state.errors?.length);
    exportErrors.textContent = (state.errors || []).join('\n');
    if (idle) { exportStatus.textContent = ''; return; }
    exportProgress.max = Math.max(1, state.total || 1);
    exportProgress.value = (state.completed || 0) + (state.errors || []).length;
    const label = {running:ui("Esportazione in corso", "Exporting"),done:ui("Esportazione completata", "Export complete"),partial:ui("Esportazione parziale", "Partial export"),error:ui("Esportazione non riuscita", "Export failed")}[state.status] || state.status;
    exportStatus.textContent = `${label}: ${state.completed}/${state.total} file ${String(state.format || '').toUpperCase()}${state.current ? ` · ${state.current}` : ''}${!running && state.folder ? ` · ${state.folder}` : ''}`;
    if (running) exportTimer = window.setTimeout(() => pollExport(jobId), 1000);
  } catch (err) {
    if (jobId !== activeJob || jobId !== exportPanelJob) return;
    exportStatus.textContent = ui(`Non riesco a leggere lo stato: ${err.message}. Riprovo…`, `Could not read status: ${err.message}. Retrying…`);
    exportTimer = window.setTimeout(() => pollExport(jobId), 2000);
  }
}
exportToggle.addEventListener('click', () => {
  if (!activeJob) return;
  const opening = exportPanel.classList.contains('hidden');
  exportPanel.classList.toggle('hidden', !opening);
  exportToggle.setAttribute('aria-expanded', String(opening));
  if (opening) {
    exportPanelJob = activeJob;
    pollExport(activeJob);
    exportFormat.focus();
  } else {
    window.clearTimeout(exportTimer);
    exportPanelJob = null;
  }
});
exportStart.addEventListener('click', async () => {
  if (!activeJob || exportRequest || exportStart.disabled) return;
  const jobId = activeJob;
  exportRequest = true;
  exportStart.disabled = true;
  exportStatus.textContent = ui("Avvio esportazione…", "Starting export…");
  try {
    await postJson(`/api/export/${jobId}`, {format: exportFormat.value, file: exportTrack.value || null});
    exportRequest = false;
    await pollExport(jobId);
  } catch (err) {
    if (jobId === activeJob) exportStatus.textContent = err.message;
    exportStart.disabled = false;
  } finally { exportRequest = false; }
});
exportOpen.addEventListener('click', async () => {
  if (!activeJob) return;
  try { await postJson(`/api/export/${activeJob}/open`); }
  catch (err) { exportStatus.textContent = err.message; }
});

retryMissingBtn.addEventListener('click', async () => {
  if (!activeDownloadConfig) {
    showError(ui("Le opzioni del download originale non sono più disponibili. Avvialo di nuovo dal link Spotify.", "Original download options are no longer available. Start again from the Spotify link."));
    return;
  }
  showToast(ui("Riprovo le tracce mancanti; gli MP3 già presenti verranno saltati.", "Retrying missing tracks; existing MP3s will be skipped."));
  await beginDownload({...activeDownloadConfig});
});

newDownloadBtn.addEventListener('click', () => {
  resetExportPanel();
  activeJob = null;
  activeDownloadConfig = null;
  lastJobData = null;
  try { window.sessionStorage.removeItem(activeJobStorageKey); } catch {}
  jobPanel.classList.add('hidden');
  urlInput.value = '';
  clearPreview();
  clearUrlBtn.classList.add('hidden');
  document.title = 'Spotify → MP3';
  window.scrollTo({top: 0, behavior: 'smooth'});
  window.setTimeout(() => urlInput.focus(), 350);
});

clearBtn.addEventListener('click', async () => {
  if (!activeJob) return;
  const message = ui("Vuoi eliminare gli MP3 associati a questo download? La cartella e tutti gli altri file resteranno intatti.", "Delete MP3s associated with this download? The folder and all other files remain intact.");
  if (!window.confirm(message)) return;
  clearBtn.disabled = true;
  try {
    const data = await postJson(`/api/clear/${activeJob}`);
    resetExportPanel();
    activeJob = null;
    activeDownloadConfig = null;
    try { window.sessionStorage.removeItem(activeJobStorageKey); } catch {}
    jobPanel.classList.add('hidden');
    showToast(data.skipped_count
      ? `${data.removed_count} MP3 eliminati; ${data.skipped_count} file non associabili preservati.`
      : `${data.removed_count || 0} MP3 del download eliminati.`);
    loadLibrary();
  } catch (err) {
    showError(err.message);
  } finally {
    clearBtn.disabled = false;
  }
});

refreshLibraryBtn.addEventListener('click', loadLibrary);

trackFilters.addEventListener('click', (event) => {
  const button = event.target.closest('[data-track-filter]');
  if (!button) return;
  activeTrackFilter = button.dataset.trackFilter;
  lastTrackFingerprint = '';
  if (lastJobData && activeJob) renderTracks(activeJob, lastJobData.tracks || [], lastJobData.files || [], lastJobData.status);
});

async function restoreActiveJob() {
  let saved = null;
  try { saved = JSON.parse(window.sessionStorage.getItem(activeJobStorageKey) || 'null'); } catch {}
  if (!saved || !/^[a-f0-9]{12}$/.test(String(saved.job_id || ''))) return;
  activeJob = saved.job_id;
  activeDownloadConfig = saved.config || null;
  jobPanel.classList.remove('hidden');
  await pollStatus();
  if (activeJob && !completionNotified) pollTimer = window.setInterval(pollStatus, 1200);
}

loadSystemStatus();
if (!previewCatalog) loadLibrary();
if (!previewCatalog || downloadEnabled) {
  renderLayoutPreview();
  restoreActiveJob();
}
urlInput.focus();
