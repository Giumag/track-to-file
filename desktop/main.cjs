'use strict';
const { app, BrowserWindow, dialog, ipcMain, session, Menu, shell } = require('electron');
const { spawn } = require('node:child_process');
const { randomBytes } = require('node:crypto');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { localText } = require('../static/local-preview-i18n.js');
let language = 'en';
let nextLanguage = null;
const languageFile = () => path.join(app.getPath('userData'), 'language.txt');
function readLanguage(fallback) {
  try {
    const saved = fs.readFileSync(languageFile(), 'utf8').trim();
    return ['it', 'en'].includes(saved) ? saved : fallback;
  } catch { return fallback; }
}
function selectLanguage(value) {
  if (!['it', 'en'].includes(value) || smoke) return;
  const file = languageFile();
  const temp = file + '.' + randomBytes(8).toString('hex') + '.tmp';
  try {
    fs.mkdirSync(path.dirname(file), {recursive: true});
    fs.writeFileSync(temp, value + '\n', {encoding: 'utf8', mode: 0o600, flag: 'wx'});
    fs.renameSync(temp, file);
    nextLanguage = value;
    dialog.showMessageBox(win, {type: 'info', message: language === 'it' ? 'Lingua salvata. Riavvia Track to File per applicarla.' : 'Language saved. Restart Track to File to apply it.'});
  } catch {
    dialog.showErrorBox('Track to File', language === 'it' ? 'Impossibile salvare la lingua.' : 'Could not save language.');
  } finally { try { fs.unlinkSync(temp); } catch {} }
}
const t = (key, values) => localText(language, key, values);

// Desktop shell; only the approved catalog and explicit audio sources are enabled.
const root = path.resolve(__dirname, '..');
const launchStarted = Date.now();
// The internal unpacked Electron distribution retains its upstream executable
// name, so app.isPackaged alone is false even with resources/app installed.
// Recognize the actual bundle layout, never a renderer or environment flag.
const packaged = app.isPackaged || root === path.resolve(process.resourcesPath, 'app');
const packagedWindows = packaged && process.platform === 'win32';
const packagedUnix = packaged && ['darwin', 'linux'].includes(process.platform);
if (packagedWindows) {
  const system = process.env.SystemRoot || 'C:\\Windows';
  process.env.PATH = [path.join(process.resourcesPath, 'ffmpeg'), path.join(system, 'System32'), system].join(path.delimiter);
} else if (packagedUnix) {
  process.env.PATH = [path.join(process.resourcesPath, 'ffmpeg'), '/usr/bin', '/bin'].join(path.delimiter);
}
const smoke = process.argv.includes('--smoke');
// The virtual Linux CI display has no dedicated GPU. Normal launches are unchanged.
if (smoke && process.platform === 'linux') app.disableHardwareAcceleration();
let worker, scratch, win, stopping = false, quitAllowed = false;
let stopPromise, failed = false, smokeComplete = false, crashRequested = false;
const crashSmoke = smoke && process.argv.includes('--smoke-worker-crash');
const exportSmoke = smoke && process.argv.includes('--smoke-export');
const localMenuSmoke = smoke && process.argv.includes('--smoke-local-menu');
const profileSmoke = smoke && process.argv.includes('--smoke-persistent-profile');
// Normal users never see or submit developer credentials. Keep the existing
// explicit developer launch and disposable runtime smoke available.
const developerSpotify = profileSmoke || (!smoke && process.argv.includes('--developer-spotify'));
const previewSmoke = !packaged && smoke && process.argv.includes('--smoke-preview');
const catalogSmoke = !packaged && smoke && process.argv.includes('--smoke-catalog');
let catalogSmokeRoot;
const previewFixture = previewSmoke || (!packaged && !smoke && process.argv.includes('--preview-fixture'));
if ([exportSmoke, crashSmoke, localMenuSmoke, profileSmoke, previewSmoke, catalogSmoke].filter(Boolean).length > 1) throw Error('Incompatible smoke modes');
const previewCatalog = catalogSmoke || profileSmoke || (!smoke && !previewFixture && !process.argv.includes('--local-export'));
if (previewCatalog && previewFixture) throw Error('Incompatible preview modes');
const localExport = localMenuSmoke || (!smoke && !previewFixture && !previewCatalog && process.argv.includes('--local-export'));
const localExportEnabled = localExport || previewCatalog;
const persistentProfile = localExportEnabled && (!smoke || profileSmoke);
const localScreen = localExport && !profileSmoke;
let localSmokeFixture, localDialogs = dialog;
const token = randomBytes(32).toString('hex');
const localToken = randomBytes(32).toString('hex');
let localBusy = false, downloadBusy = false, closeApproved = false;

function stop() {
  if (stopPromise) return stopPromise;
  stopping = true;
  stopPromise = (async () => {
    if (worker && worker.exitCode === null && worker.signalCode === null && worker.pid) {
      await new Promise((resolve, reject) => {
        let killDeadline;
        const onExit = () => { clearTimeout(timer); clearTimeout(killDeadline); resolve(); };
        const timer = (exportSmoke || localExportEnabled) ? undefined : setTimeout(() => {
          // Only safe for this read-only worker. Never delete state while it is alive.
          try { worker.kill('SIGKILL'); } catch (error) {
            worker.removeListener('exit', onExit);
            reject(error);
            return;
          }
          killDeadline = setTimeout(() => {
            worker.removeListener('exit', onExit);
            reject(Error('Worker did not exit; temporary state retained'));
          }, 3000);
        }, 3000);
        worker.once('exit', onExit);
        worker.stdin.end();
      });
    }
    if ((exportSmoke || localExportEnabled) && worker?.exitCode !== 0) throw Error('Export worker failed; state retained');
    if (scratch) fs.rmSync(scratch, { recursive: true, force: true });
  })();
  return stopPromise;
}

async function fail(error) {
  if (failed) return;
  failed = true;
  console.error(error.message);
  try {
    await stop();
    if (crashRequested && worker.signalCode === 'SIGKILL' && !fs.existsSync(scratch))
      console.log('PASS: unexpected worker exit cleaned temporary state');
  } catch (cleanupError) { console.error(cleanupError.message); }
  app.exit(1);
}

function start() {
  // Only the disposable scratch directory is ever removed by the parent.
  if (!persistentProfile || smoke) scratch = fs.mkdtempSync(path.join(os.tmpdir(), 'ttf-spike-'));
  const env = { ...process.env, TTF_DESKTOP_SESSION_TOKEN: token,
    TTF_DESKTOP_SPIKE: exportSmoke ? 'export-test' : localExport ? 'local-export' : previewFixture ? 'preview-fixture' : previewCatalog ? 'preview-catalog' : '1',
    TTF_LOCAL_EXPORT_TOKEN: localExportEnabled ? localToken : '' };
  env.TTF_DEVELOPER_SPOTIFY = developerSpotify ? '1' : '0';
  env.TTF_UI_LANGUAGE = (catalogSmoke || previewSmoke || (!smoke && language === 'en')) ? 'en' : 'it';
  delete env.TTF_LEGACY_ROOT;
  delete env.TTF_DATA_ROOT;
  if (!persistentProfile) env.TTF_DATA_ROOT = scratch;
  if (profileSmoke) {
    const testProfile = process.env.TTF_SMOKE_PROFILE;
    if (!testProfile || !path.isAbsolute(testProfile)) throw Error('Set TTF_SMOKE_PROFILE to an absolute disposable profile path.');
    env.TTF_DATA_ROOT = testProfile;
  }
  delete env.TTF_SMOKE_PROFILE;
  // Never consume real Spotify credentials during a disposable smoke run.
  if (smoke) for (const key of ['TTF_SPOTIFY_CLIENT_ID', 'TTF_SPOTIFY_CLIENT_SECRET', 'TTF_SPOTIFY_ACCESS_TOKEN']) delete env[key];
  // Normal desktop launches delegate per-user path selection and locking to Python.
  // Developer selects an absolute interpreter path; never from renderer input.
  const python = packagedWindows ? path.join(process.resourcesPath, 'python', 'python.exe')
    : packagedUnix ? path.join(process.resourcesPath, 'python', 'bin', 'python3') : process.env.TTF_PYTHON;
  if (packagedUnix) {
    for (const key of ['PYTHONHOME', 'PYTHONPATH', 'PYTHONUSERBASE', 'PYTHONSTARTUP', 'PYTHONINSPECT']) delete env[key];
    env.PYTHONNOUSERSITE = '1';
    env.PYTHONDONTWRITEBYTECODE = '1';
  }
  if (!python || !path.isAbsolute(python)) throw Error('Set TTF_PYTHON to an absolute Python interpreter path.');
  if (catalogSmoke) {
    catalogSmokeRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'ttf-catalog-smoke-'));
    env.TTF_CATALOG_SMOKE_ROOT = catalogSmokeRoot;
  }
  worker = spawn(python, ['-u', path.join(root, catalogSmoke ? 'tests/catalog_smoke_worker.py' : 'app.py')], {
    cwd: root, env, stdio: ['pipe', 'pipe', exportSmoke || catalogSmoke ? 'inherit' : 'ignore'], windowsHide: true,
  });
  worker.stdin.on('error', () => {});
  return new Promise((resolve, reject) => {
    let buffer = '';
    const timer = setTimeout(() => reject(Error('Worker readiness timed out')), 15000);
    worker.once('error', err => { clearTimeout(timer); reject(err); });
    worker.once('exit', () => { clearTimeout(timer); reject(Error('Worker exited')); if (win && !stopping) void fail(Error('Unexpected worker exit')); });
    worker.stdout.on('data', chunk => {
      buffer += chunk.toString();
      if (buffer.length > 1024) { clearTimeout(timer); reject(Error('Invalid readiness signal')); return; }
      if (!buffer.includes('\n')) return;
      const match = /^TTF_DESKTOP_PORT=([0-9]{1,5})\r?\n$/.exec(buffer);
      clearTimeout(timer);
      worker.stdout.removeAllListeners('data');
      worker.stdout.resume();
      if (!match || +match[1] < 1 || +match[1] > 65535) reject(Error('Invalid readiness signal'));
      else resolve(`http://127.0.0.1:${+match[1]}`);
    });
  });
}

// Native menu only: no arbitrary path capability is exposed to the renderer.
function installLocalMenu(origin) {
  const request = async (suffix = '', payload) => {
    const response = await fetch(origin + '/api/local-export' + suffix, {
      method: payload === undefined ? 'GET' : 'POST', redirect: 'error',
      headers: { 'X-Track-To-File-Session': token, 'X-Track-To-File-Local-Export': localToken,
        'Content-Type': 'application/json' },
      body: payload === undefined ? undefined : JSON.stringify(payload),
    });
    const data = await response.json();
    if (!response.ok) throw Error(data.error || 'Export request failed');
    return data;
  };
  let lastCatalog = null;
  let retryAvailable = false;
  let job = {status: 'idle'};
  let cancelPending = false;
  const cancel = async () => {
    if (!localBusy || job.status !== 'running' || cancelPending || job.cancel_requested) return false;
    cancelPending = true;
    try { await request('/cancel', {}); return true; }
    catch (error) { cancelPending = false; throw error; }
  };
  const convert = async (format, catalog = null, bitrate = 'auto', retry = false, importManifest = false) => {
    if (localBusy || downloadBusy || stopping) return 'busy';
    localBusy = true;
    try {
      if (importManifest) {
        const selected = await localDialogs.showOpenDialog(win, {properties: ['openFile'], filters: [{name: 'spotDL', extensions: ['spotdl']}]});
        if (selected.canceled || stopping) return 'canceled';
        if (selected.filePaths.length !== 1) throw Error(t('Select one spotDL manifest.'));
        catalog = {manifest_path: selected.filePaths[0], layout: 'content', reuse: true};
      }
      const online = catalog?.commons_urls;
      const files = online ? null : retry ? {filePaths: lastCatalog.files} : await localDialogs.showOpenDialog(win, { properties: ['openFile', 'multiSelections'], filters: [{ name: 'MP3', extensions: ['mp3'] }] });
      if (files?.canceled || stopping) return 'canceled';
      const destination = retry ? {filePaths: [lastCatalog.destination]} : await localDialogs.showOpenDialog(win, { properties: ['openDirectory'] });
      if (destination.canceled || stopping) return 'canceled';
      const confirmation = await localDialogs.showMessageBox(win, { type: 'question', buttons: [t('Cancel'), t('Convert')], defaultId: 0, cancelId: 0,
        message: online ? t('Acquire {count} CC0 MP3 file(s) from Commons and convert to {format}?', {count: online.length, format: format.toUpperCase()}) : t('Convert {count} authorized MP3 file(s) to {format}?', { count: files.filePaths.length, format: format.toUpperCase() }),
        detail: (format === 'mp3' ? t(bitrate === 'auto' ? (catalog ? 'MP3 Auto: no audio re-encoding; catalog tags updated.' : 'MP3 Auto: preserve the original bytes.') : 'MP3 re-encoding does not improve the source quality.') + (bitrate === 'auto' ? '' : ' ' + bitrate) + '\n' : '') + (catalog ? (catalog.manifest_path || catalog.catalog_url) + '\n' + t('Folder layout') + ': ' + t(catalog.layout) + '\n' + (catalog.refresh_tags ? t('Update tags in verified MP3 outputs without audio re-encoding.') + '\n' : '') : '') + (online ? online.join('\n') + '\n' + t('Confirm that you checked the file pages and have the necessary rights.') + '\n' : '') + t('Only use audio you own or have permission to convert. Originals remain unchanged. Output: ') + destination.filePaths[0] });
      if (confirmation.response !== 1 || stopping) return 'canceled';
      const payload = { ...(online ? {} : {files: files.filePaths}), destination: destination.filePaths[0], format, bitrate, ...(catalog || {}) };
      job = {status: 'preparing', format, total: 0, completed: 0, reused: 0, errors: [], events: []};
      cancelPending = false;
      await request('', payload);
      if (catalog) lastCatalog = payload;
      else lastCatalog = null;
      retryAvailable = false;
      let state;
      do {
        state = await request();
        job = state;
        if (stopping || win.isDestroyed()) return 'canceled';
        win.setProgressBar(state.phase === 'acquiring' ? 2 : state.total ? state.completed / state.total : 0);
        win.setTitle(`Track to File — ${state.current === 'Acquiring Commons audio' ? t('Acquiring Commons audio') + ' · ' : ''}${state.completed}/${state.total} ${format.toUpperCase()}`);
        if (state.status === 'running') await new Promise(resolve => setTimeout(resolve, 250));
      } while (state.status === 'running');
      await localDialogs.showMessageBox(win, { type: state.status === 'done' ? 'info' : 'warning',
        message: `${t(`Export ${state.status}`)}: ${state.completed}/${state.total}`, detail: [state.folder, ...(state.reused ? [t('Reused verified files') + ': ' + state.reused] : []), ...(state.refreshed ? [t('Updated MP3 tags') + ': ' + state.refreshed] : []), ...state.errors].join('\n') });
      retryAvailable = !!lastCatalog && state.status !== 'done';
      return state.status;
    } catch (error) {
      if (job.status === 'preparing' || job.status === 'running') job = {...job, status: 'error', errors: [...(job.errors || []), error.message]};
      if (!stopping && !win.isDestroyed()) localDialogs.showErrorBox(t('Local export'), error.message);
      return 'error';
    } finally {
      localBusy = false;
      cancelPending = false;
      if (!win.isDestroyed()) { win.setProgressBar(-1); win.setTitle(previewCatalog ? 'Track to File' : 'Track to File — ' + t('offline prototype')); }
    }
  };
  const formats = ['mp3', 'wav', 'flac', 'm4a', 'opus', 'ogg', 'aiff'];
  Menu.setApplicationMenu(Menu.buildFromTemplate([
    ...(process.platform === 'darwin' ? [{ role: 'appMenu' }] : []),
    { label: t('File'), submenu: [
      { label: t('Convert local MP3s…'), submenu: formats.map(format => ({ label: format.toUpperCase(), click: () => void convert(format) })) },
      ...(previewCatalog ? [{ id: 'import-spotdl', label: t('Import spotDL manifest…'), submenu: formats.map(format => ({ id: 'import-spotdl-' + format, label: format.toUpperCase(), click: () => void convert(format, null, 'auto', false, true) })) }] : []),
      { label: t('Cancel export after current file'), click: async () => {
        try { await cancel(); } catch (error) { if (!stopping) localDialogs.showErrorBox(t('Local export'), error.message); }
      } },
      { role: 'quit', label: t('Quit') },
    ] },
    { label: language === 'it' ? 'Lingua' : 'Language', submenu: [
      { id: 'language-it', label: 'Italiano', type: 'radio', checked: (nextLanguage || language) === 'it', click: () => selectLanguage('it') },
      { id: 'language-en', label: 'English', type: 'radio', checked: (nextLanguage || language) === 'en', click: () => selectLanguage('en') },
    ] },
  ]));
  win.on('close', event => {
    if (!stopping && !confirmClose()) event.preventDefault();
  });
  const retry = () => {
    if (localBusy || stopping) return 'busy';
    if (!lastCatalog || !retryAvailable) return 'unavailable';
    const {files, destination, format, bitrate, ...catalog} = lastCatalog;
    return convert(format, {...catalog, reuse: true}, bitrate, true);
  };
  const configureSpotify = async (client_id, client_secret, access_token) => {
    if (localBusy || stopping) throw Error('Finish the current export first.');
    localBusy = true;
    try {
      await request('/spotify-config', {client_id, client_secret, access_token});
      lastCatalog = null;
      retryAvailable = false;
      await win.loadURL(origin + '/');
      return true;
    } finally { localBusy = false; }
  };
  return { request, convert, retry, cancel, configureSpotify, jobStatus: () => ({...job, busy: localBusy,
    canCancel: localBusy && job.status === 'running' && !cancelPending && !job.cancel_requested,
    cancelPending: cancelPending || !!job.cancel_requested}), canRetry: () => retryAvailable && !localBusy };
}

function confirmClose() {
  if (!localExportEnabled || (!localBusy && !downloadBusy) || closeApproved || !win || win.isDestroyed()) return true;
  closeApproved = localDialogs.showMessageBoxSync(win, { type: 'question', buttons: [t('Keep open'), t('Finish and close')], cancelId: 0, defaultId: 0,
    message: downloadBusy ? (language === 'it' ? 'Terminare il download prima di chiudere?' : 'Finish the download before closing?') : t('Finish any accepted export before closing?') }) === 1;
  return closeApproved;
}

app.on('before-quit', event => {
  if (quitAllowed) return;
  event.preventDefault();
  if (stopping || !confirmClose()) return;
  stop().then(() => {
    if (smoke) {
      if (!smokeComplete || worker.exitCode !== 0 || fs.existsSync(scratch))
        throw Error('Worker shutdown or temporary cleanup failed');
      if (localMenuSmoke) localSmokeFixture.verify();
      console.log(exportSmoke ? 'PASS: export batch drained on window close; temporary cleanup' : 'PASS: real Electron window, worker EOF and temporary cleanup on window close');
    }
    quitAllowed = true;
    app.quit();
  }).catch(fail);
});
app.on('window-all-closed', () => app.quit());
app.whenReady().then(async () => {
  // Exercise Italian on Linux CI and English on Windows CI; normal launches follow the OS.
  language = localMenuSmoke ? (process.platform === 'linux' ? 'it' : 'en')
    : localExportEnabled && /^it(?:[-_]|$)/i.test(app.getLocale()) ? 'it' : 'en';
  if (!smoke) language = readLanguage(language);
  const origin = await start();
  const trusted = url => { try { const parsed = new URL(url); return parsed.protocol === 'http:' && parsed.origin === origin; } catch { return false; } };
  const isolated = session.fromPartition('ttf-spike');
  isolated.setPermissionRequestHandler((_contents, _permission, callback) => callback(false));
  isolated.setPermissionCheckHandler(() => false);
  isolated.on('will-download', event => event.preventDefault());
  let blockedRequests = 0;
  isolated.webRequest.onBeforeRequest((details, callback) => {
    const cancel = !trusted(details.url);
    if (cancel) blockedRequests++;
    callback({ cancel });
  });
  isolated.webRequest.onBeforeSendHeaders((details, callback) => {
    if (!trusted(details.url)) return callback({ cancel: true });
    const headers = Object.fromEntries(Object.entries(details.requestHeaders)
      .filter(([name]) => !['x-track-to-file-session', 'x-track-to-file-local-export'].includes(name.toLowerCase())));
    headers['X-Track-To-File-Session'] = token;
    callback({ requestHeaders: headers });
  });
  // One capability, no renderer-supplied path or dialog options.
  let pickerOpen = false;
  let smokePicks = 0;
  let pickedDownloadDirectory;
  ipcMain.handle('ttf:pick-directory', async (event, ...args) => {
    if (args.length || event.sender !== win.webContents || event.senderFrame !== win.webContents.mainFrame || event.senderFrame.url !== origin + '/')
      throw Error('Untrusted folder picker request');
    if (pickerOpen || stopping) return { canceled: true };
    pickerOpen = true;
    try {
      const result = smoke
        ? (++smokePicks === 1 ? { canceled: false, filePaths: [scratch] } : { canceled: true, filePaths: [] })
        : await dialog.showOpenDialog(win, { properties: ['openDirectory'] });
      if (!result.canceled) pickedDownloadDirectory = result.filePaths[0];
      return result.canceled ? { canceled: true } : { canceled: false, path: result.filePaths[0] };
    } finally { pickerOpen = false; }
  });
  win = new BrowserWindow({ width: 1120, height: 800, minWidth: 720, minHeight: 520,
    title: previewCatalog ? 'Track to File' : 'Track to File — ' + t('offline prototype'), show: false,
    webPreferences: { session: isolated, sandbox: true, contextIsolation: true,
      preload: path.join(__dirname, 'preload.cjs'),
      nodeIntegration: false, webviewTag: false, devTools: false } });
  win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  win.webContents.on('will-navigate', event => event.preventDefault());
  win.webContents.on('will-redirect', event => event.preventDefault());
  win.webContents.on('will-attach-webview', event => event.preventDefault());
  win.on('page-title-updated', event => event.preventDefault());
  const firstPaint = smoke ? new Promise(resolve => win.once('ready-to-show', resolve)) : Promise.resolve();
  const screenUrl = origin + (localScreen ? '/static/local-preview.html?lang=' + language : '/');
  if (localMenuSmoke) {
    localSmokeFixture = require('./local_menu_smoke.cjs')(language);
    localDialogs = localSmokeFixture.dialogs;
  }
  const catalogSmokeFixture = catalogSmoke ? require('./catalog_smoke.cjs')(catalogSmokeRoot) : null;
  if (catalogSmokeFixture) localDialogs = catalogSmokeFixture.dialogs;
  const localActions = localExportEnabled ? installLocalMenu(origin) : null;
  if (smoke && localExportEnabled) {
    const menu = Menu.getApplicationMenu();
    const it = menu.getMenuItemById('language-it'), en = menu.getMenuItemById('language-en');
    if (!it || !en || it.type !== 'radio' || en.type !== 'radio' || it.checked === en.checked) throw Error('Language menu smoke failed');
    console.log('PASS: native language selection menu');
  }
  const validQuality = (format, bitrate) => ['mp3', 'wav', 'flac', 'm4a', 'opus', 'ogg', 'aiff'].includes(format) &&
    ['auto', '128k', '192k', '256k', '320k'].includes(bitrate) && (format === 'mp3' || bitrate === 'auto');
  if (previewCatalog) ipcMain.handle('ttf:convert-catalog', (event, ...args) => {
    const [format, url, catalog_url, commons_urls, bitrate, layout, reuse, refresh_tags] = args;
    if (event.sender !== win.webContents || event.senderFrame !== win.webContents.mainFrame ||
        event.senderFrame.url !== screenUrl || args.length !== 8 || typeof reuse !== 'boolean' || typeof refresh_tags !== 'boolean' ||
        (refresh_tags && (format !== 'mp3' || !reuse)) ||
        !['content', 'flat', 'album', 'artist', 'artist_album', 'content_artist_album'].includes(layout) ||
        (commons_urls !== null && (!Array.isArray(commons_urls) || commons_urls.length < 1 || commons_urls.length > 20 ||
          commons_urls.some(value => typeof value !== 'string' || value.length > 2048 || !value.startsWith('https://commons.wikimedia.org/wiki/File:')))) ||
        !validQuality(format, bitrate) ||
        typeof url !== 'string' || url.length > 2048 || typeof catalog_url !== 'string' ||
        (!/^https:\/\/musicbrainz\.org\/(recording|release)\/[0-9a-f-]{36}$/.test(catalog_url) &&
          !/^spotdl-manifest:[0-9a-f]{64}$/.test(catalog_url)))
      throw Error('Untrusted catalog export request');
    return localActions.convert(format, {url, catalog_url, layout, reuse, refresh_tags, ...(commons_urls !== null ? {commons_urls} : {})}, bitrate);
  });
  if (localScreen || previewCatalog) ipcMain.handle('ttf:convert-local', (event, ...args) => {
    if (event.sender !== win.webContents || event.senderFrame !== win.webContents.mainFrame ||
        event.senderFrame.url !== screenUrl || args.length !== 2 || !validQuality(...args))
      throw Error('Untrusted local export request');
    return localActions.convert(args[0], null, args[1]);
  });
  if (previewCatalog) {
    const trusted = event => event.sender === win.webContents && event.senderFrame === win.webContents.mainFrame && event.senderFrame.url === screenUrl;
    const downloadRequest = async (route, payload) => {
      const response = await fetch(origin + route, {method: payload === undefined ? 'GET' : 'POST', redirect: 'error',
        headers: {'X-Track-To-File-Session': token, 'X-Track-To-File-Local-Export': localToken, 'Content-Type': 'application/json'},
        body: payload === undefined ? undefined : JSON.stringify(payload)});
      const data = await response.json();
      if (!response.ok) throw Error(data.error || 'Download request failed');
      return data;
    };
    ipcMain.handle('ttf:start-download', async (event, config) => {
      if (!trusted(event) || !config || typeof config !== 'object' ||
          typeof config.url !== 'string' || config.url.length > 2048 ||
          !validQuality('mp3', config.bitrate) || typeof config.playlist_numbering !== 'boolean' ||
          typeof config.refresh_metadata !== 'boolean' || !['content', 'flat', 'album', 'artist', 'artist_album', 'content_artist_album'].includes(config.layout))
        throw Error('Untrusted download request');
      if (downloadBusy || localBusy || stopping || pickerOpen) throw Error('Another job or dialog is active');
      downloadBusy = true;
      let admitted = false;
      try {
        if (!pickedDownloadDirectory || config.destination_root !== pickedDownloadDirectory) {
          const chosen = await dialog.showOpenDialog(win, {properties: ['openDirectory']});
          if (chosen.canceled || stopping) return {canceled: true};
          pickedDownloadDirectory = chosen.filePaths[0];
        }
        const detail = language === 'it' ? 'Conferma di possedere i diritti e che la sorgente consente il download. Nessun aggiramento delle restrizioni.' : 'Confirm that you have the rights and the source permits downloading. Do not bypass restrictions.';
        const confirmation = await dialog.showMessageBox(win, {type: 'question', buttons: [t('Cancel'), language === 'it' ? 'Scarica MP3' : 'Download MP3'], defaultId: 0, cancelId: 0,
          message: config.url, detail: detail + '\n' + pickedDownloadDirectory});
        if (confirmation.response !== 1 || stopping) return {canceled: true};
        const destination = pickedDownloadDirectory;
        const data = await downloadRequest('/api/start', {url: config.url, bitrate: config.bitrate,
          playlist_numbering: config.playlist_numbering, refresh_metadata: config.refresh_metadata, layout: config.layout, destination_root: destination});
        admitted = true;
        // Observe the actual worker state for close confirmation, independently of renderer polling.
        void (async () => {
          try {
            while (!stopping) {
              const state = await downloadRequest('/api/status/' + data.job_id);
              if (!['queued', 'resolving', 'running', 'canceling'].includes(state.status)) break;
              await new Promise(resolve => setTimeout(resolve, 1200));
            }
          } catch (error) { console.error(error.message); }
          finally { downloadBusy = false; }
        })();
        return {...data, destination_root: destination};
      } finally {
        // Successful admission owns the flag until the worker reaches a terminal state.
        if (!admitted) downloadBusy = false;
      }
    });
    ipcMain.handle('ttf:download-action', (event, route) => {
      if (!trusted(event) || typeof route !== 'string' || !/^\/api\/(cancel|open-folder)\/[a-f0-9]{12}$/.test(route))
        throw Error('Untrusted download action');
      return downloadRequest(route, {});
    });
    ipcMain.handle('ttf:spotify-config', (event, ...args) => {
      if (!developerSpotify || !trusted(event) || args.length !== 3 || args.some((value, i) => typeof value !== 'string' || value.length > (i === 2 ? 4096 : 128)))
        throw Error('Untrusted Spotify configuration request');
      return localActions.configureSpotify(...args);
    });
    ipcMain.handle('ttf:export-job', (event, ...args) => {
      if (!trusted(event) || args.length) throw Error('Untrusted job status request');
      return localActions.jobStatus();
    });
    ipcMain.handle('ttf:cancel-export', (event, ...args) => {
      if (!trusted(event) || args.length) throw Error('Untrusted cancellation request');
      return localActions.cancel();
    });
    ipcMain.handle('ttf:export-library', async (event, ...args) => {
      if (!trusted(event) || args.length) throw Error('Untrusted library request');
      const data = await localActions.request('/library');
      return {...data, canRetry: localActions.canRetry()};
    });
    ipcMain.handle('ttf:open-export-folder', async (event, ...args) => {
      if (!trusted(event) || args.length !== 1 || typeof args[0] !== 'string' || args[0].length > 4096) throw Error('Untrusted folder request');
      const {folder} = await localActions.request('/folder', {id: args[0]});
      const error = await shell.openPath(folder);
      if (error) throw Error(error);
    });
    ipcMain.handle('ttf:retry-catalog', (event, ...args) => {
      if (!trusted(event) || args.length) throw Error('Untrusted retry request');
      return localActions.retry();
    });
  }
  await win.loadURL(screenUrl);
  await firstPaint;
  win.show();
  if (packagedWindows && smoke) {
    console.log('PREVIEW_METRICS ' + JSON.stringify({ startupMs: Date.now() - launchStarted,
      electronMainRssBytes: process.memoryUsage().rss,
      electronWorkingSetKiB: app.getAppMetrics().reduce((sum, item) => sum + item.memory.workingSetSize, 0) }));
  }
  if (smoke) {
    const unauthenticated = await fetch(origin + '/api/system');
    if (unauthenticated.status !== 403) throw Error('Unauthenticated request was accepted');
    const before = blockedRequests;
    const result = await win.webContents.executeJavaScript(`(async () => ({
      ui: ${localScreen} ? !!document.querySelector('#convert') && !document.querySelector('#spotifyUrl') : !!document.querySelector('#spotifyUrl') && !!document.querySelector('#startBtn'),
      node: typeof require, system: (await fetch('/api/system')).status,
      blocked: (await fetch('/api/start', {method:'POST', headers:{'Content-Type':'application/json'}, body:'{}'})).status,
      external: await fetch('http://127.0.0.1:' + (location.port === '49152' ? '49153' : '49152') + '/').then(() => false, () => true)
    }))()`);
    // The local page's CSP can reject fetch before the session filter sees it.
    // Independently exercise the filter via the same isolated session.
    if (localScreen) {
      const filterBefore = blockedRequests;
      const externalUrl = 'http://127.0.0.1:' + (new URL(origin).port === '49152' ? '49153' : '49152') + '/';
      const sessionRejected = await isolated.fetch(externalUrl).then(() => false, () => true);
      if (!sessionRejected || blockedRequests <= filterBefore) throw Error('Session external request filter failed');
      console.log('PASS: local renderer and isolated session independently block external requests');
    }
    if (!result.ui || result.node !== 'undefined' || result.system !== 200 || result.blocked !== 403 || !result.external || blockedRequests <= before)
      throw Error('Desktop smoke assertion failed: ' + JSON.stringify({ ...result, externalRequestBlocked: blockedRequests > before }));
    console.log('PASS: authenticated renderer DOM, sandbox settings, read-only gate and blocked external request');
    if (catalogSmokeFixture) {
      await catalogSmokeFixture.run(win, localActions.request);
      fs.rmSync(catalogSmokeRoot, {recursive: true});
      smokeComplete = true;
      win.close();
      return;
    }
    if (previewSmoke) {
      const observed = await win.webContents.executeJavaScript(`(async () => {
        const input = document.getElementById('spotifyUrl');
        const button = document.getElementById('startBtn');
        const status = document.getElementById('previewStatus');
        const card = document.getElementById('previewCard');
        const until = async predicate => {
          for (let i = 0; i < 150; i++) {
            if (predicate()) return;
            await new Promise(resolve => setTimeout(resolve, 20));
          }
          throw Error('Preview UI timed out: ' + status.textContent);
        };
        for (const [url, title] of [['spotify:track:TTFTrack001', 'Demo track'], ['https://open.spotify.com/album/TTFAlbum001', 'Demo album / EP / compilation'], ['spotify:playlist:TTFPlaylist001', 'Demo playlist'], ['spotify:artist:TTFArtist001', 'Demo artist'], ['https://spotify.link/ttf-demo', 'Demo track']]) {
          input.value = url;
          input.dispatchEvent(new Event('input'));
          await until(() => !card.classList.contains('hidden') && document.getElementById('previewTitle').textContent === title && status.textContent.includes('Demo preview ready'));
          if (!document.getElementById('previewDetails').textContent.includes('https://open.spotify.com/') || document.getElementById('previewImage').hasAttribute('src')) throw Error('Unsafe or missing preview details');
        }
        input.value = 'https://evil.invalid/track/A';
        button.click();
        await until(() => status.textContent.includes('Invalid link'));
        return card.classList.contains('hidden') && document.getElementById('downloadModal').classList.contains('hidden');
      })()`);
      const denied = await fetch(origin + '/api/preview', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}'});
      if (!observed || denied.status !== 403) throw Error('Preview fixture smoke failed');
      console.log('PASS: real Electron offline music preview, four types, short link, invalid link and denied unauthenticated request');
      smokeComplete = true;
      win.close();
      return;
    }
    if (profileSmoke) {
      const system = await win.webContents.executeJavaScript("fetch('/api/system').then(r => r.json())");
      const expected = path.join(fs.realpathSync(process.env.TTF_SMOKE_PROFILE), 'downloads');
      if (path.normalize(system.downloads) !== expected || !fs.statSync(expected).isDirectory())
        throw Error('Persistent profile not used by worker');
      if (!await win.webContents.executeJavaScript("!!document.querySelector('#localConvertBtn') && !!document.querySelector('#spotifyUrl')")) throw Error('Unified profile screen missing');
      if (system.spotdl === '4.6.0') {
        // Test the actual form and parent-only IPC, without calling Spotify.
        const denied = await win.webContents.executeJavaScript(`(async () => {
          const form = document.getElementById('spotifyConfig');
          if (!form) throw Error('Missing spotDL configuration form');
          const payload = {client_id:'fixture-id', client_secret:'fixture-secret', access_token:''};
          const response = await fetch('/api/local-export/spotify-config', {
            method:'POST', headers:{'Content-Type':'application/json','X-Track-To-File-Local-Export':'fake'},
            body:JSON.stringify(payload)
          });
          return response.status;
        })()`);
        if (denied !== 403) throw Error('Renderer reached parent-only configuration API');
        const loaded = new Promise((resolve, reject) => {
          const done = () => { clearTimeout(timer); resolve(); };
          const timer = setTimeout(() => {
            win.webContents.removeListener('did-finish-load', done);
            reject(Error('Spotify setup did not reload the local window'));
          }, 10000);
          win.webContents.once('did-finish-load', done);
        });
        await Promise.all([loaded, win.webContents.executeJavaScript(`(() => {
          document.getElementById('spotifyClientId').value = 'fixture-id';
          document.getElementById('spotifyClientSecret').value = 'fixture-secret';
          document.getElementById('spotifyConfig').requestSubmit();
          return true;
        })()`)]);
        const configured = await win.webContents.executeJavaScript(`(async () => {
          if (document.getElementById('spotifyConfig') ||
              !document.querySelector('.lead').textContent.includes('spotDL') ||
              [document.documentElement.outerHTML, JSON.stringify(localStorage), JSON.stringify(sessionStorage)]
                .some(value => value.includes('fixture-secret'))) return false;
          return window.trackToFileLocal.configureSpotify('fixture-id', 'fixture-secret', '').then(() => false, () => true);
        })()`);
        if (!configured) throw Error('Spotify configuration UI/session boundary failed');
        console.log('PASS: actual Electron Spotify setup form, parent-only IPC, session-only activation and rejected reconfiguration (no service access)');
        const downloadUI = await win.webContents.executeJavaScript(`(async () => {
          if (document.body.dataset.downloadEnabled !== 'true') return false;
          document.getElementById('spotifyUrl').value = 'https://open.spotify.com/track/FixtureA';
          document.getElementById('startBtn').click();
          if (document.getElementById('downloadModal').classList.contains('hidden')) return false;
          const button = document.getElementById('browseDestinationBtn');
          button.click();
          for (let i = 0; i < 100 && button.disabled; i++) await new Promise(resolve => setTimeout(resolve, 20));
          const response = await fetch('/api/start', {method:'POST', headers:{'Content-Type':'application/json','X-Track-To-File-Local-Export':'fake'}, body:'{}'});
          return !button.disabled && !!document.getElementById('destinationPath').value && response.status === 403;
        })()`);
        if (!downloadUI) throw Error('Original download UI or parent-only gate failed');
        console.log('PASS: actual Electron original download chooser, native folder IPC and denied renderer start (no service access)');
      }
      console.log('PASS: worker uses persistent test profile');
      smokeComplete = true;
      win.close();
      return;
    }
    if (crashSmoke) {
      crashRequested = true;
      if (!worker.kill('SIGKILL')) throw Error('Could not trigger worker crash test');
      return;
    }
    if (process.env.TTF_SMOKE_SCREENSHOT) {
      let image;
      for (let attempt = 1; attempt <= 3; attempt++) {
        try {
          image = await win.webContents.capturePage();
          if (image.isEmpty()) throw Error('Empty screenshot');
          break;
        } catch (error) {
          if (attempt === 3 || !['UnknownVizError', 'Empty screenshot'].includes(error.message)) throw error;
          await new Promise(resolve => setTimeout(resolve, 250));
        }
      }
      fs.writeFileSync(process.env.TTF_SMOKE_SCREENSHOT, image.toPNG());
      console.log('PASS: non-empty Electron screenshot');
    }
    if (localMenuSmoke) {
      const blocked = await win.webContents.executeJavaScript("fetch('/api/local-export', {headers:{'X-Track-To-File-Local-Export':'fake'}}).then(r => r.status)");
      if (blocked !== 403) throw Error('Renderer reached parent-only export API');
      const invalid = await win.webContents.executeJavaScript("window.trackToFileLocal.convert('invalid').then(() => false, () => true)");
      if (!invalid) throw Error('Invalid format accepted by local IPC');
      await localSmokeFixture.run(win, Menu.getApplicationMenu(), localActions.request, () => localBusy);
      smokeComplete = true;
      win.close();
      return;
    }
    if (exportSmoke) {
      await win.webContents.executeJavaScript(`(async () => {
        const until = async predicate => {
          for (let i = 0; i < 500; i++) {
            if (await predicate()) return;
            await new Promise(resolve => setTimeout(resolve, 20));
          }
          throw Error('Export UI timed out');
        };
        sessionStorage.setItem('spotifyMp3.activeJob.v36', JSON.stringify({job_id:'deca0de00001'}));
        await restoreActiveJob();
        if (exportToggle.disabled || exportTrack.options.length !== 9) throw Error('Fixture tracks unavailable');
        exportToggle.click();
        await pollExport(activeJob);
        exportFormat.value = 'wav';
        exportTrack.selectedIndex = 1;
        exportStart.click();
        await until(() => exportStatus.textContent.includes('Esportazione completata'));
        const first = await (await fetch('/api/export/deca0de00001')).json();
        if (first.status !== 'done' || first.completed !== 1 || first.format !== 'wav') throw Error('Single WAV export failed');
        exportFormat.value = 'flac';
        exportTrack.value = '';
        exportStart.click();
        await until(async () => {
          const state = await (await fetch('/api/export/deca0de00001')).json();
          return state.format === 'flac' && state.status === 'running';
        });
      })()`);
      console.log('PASS: single WAV export through UI; FLAC batch accepted');
      smokeComplete = true;
      win.close();
      return;
    }
    // Exercise the real sandboxed preload, IPC handler and existing UI button.
    // Only the OS dialog result is stubbed; no filesystem mutation is permitted.
    const picker = await win.webContents.executeJavaScript(`(async () => {
      const input = document.getElementById('destinationPath');
      const button = document.getElementById('browseDestinationBtn');
      document.getElementById('spotifyUrl').value = 'https://open.spotify.com/track/FIXTURE123';
      document.getElementById('startBtn').click();
      const until = async predicate => {
        for (let i = 0; i < 100; i++) {
          if (predicate()) return;
          await new Promise(resolve => setTimeout(resolve, 20));
        }
        throw Error('Picker UI timed out');
      };
      await until(() => !document.getElementById('downloadModal').classList.contains('hidden'));
      button.click();
      await until(() => !button.disabled);
      const selected = input.value;
      input.value = 'cancel-preserves-this';
      button.click();
      await until(() => !button.disabled);
      const blocked = await Promise.all([
        window.trackToFileDesktop.startDownload({}).then(() => false, () => true),
        window.trackToFileDesktop.downloadAction('/api/cancel/deca0de00001').then(() => false, () => true),
      ]);
      return { selected, preserved: input.value === 'cancel-preserves-this', api: Object.keys(window.trackToFileDesktop), blocked };
    })()`);
    if (picker.selected !== scratch || !picker.preserved || picker.api.join(',') !== 'pickDirectory,startDownload,downloadAction' || !picker.blocked.every(Boolean) || smokePicks !== 2)
      throw Error('Folder picker IPC/UI smoke failed');
    console.log('PASS: native picker bridge and UI selection/cancel (OS dialog result stubbed)');
    smokeComplete = true;
    win.close();
  }
}).catch(fail);
