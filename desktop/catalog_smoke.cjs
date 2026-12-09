'use strict';
// Actual renderer, preload, IPC, worker and FFmpeg; provider transport and OS dialogs are fixtures.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createHash } = require('node:crypto');
const { Menu } = require('electron');
const PAGE = 'https://commons.wikimedia.org/wiki/File:Fixture.mp3';
module.exports = function catalogSmoke(root) {
  const source = path.join(root, 'Fixture.mp3');
  const output = path.join(root, 'output');
  fs.mkdirSync(output);
  const hash = () => createHash('sha256').update(fs.readFileSync(source)).digest('hex');
  const original = hash();
  let approvals = [1, 0, 1, 0, 1, 1], error, questions = 0, picks = 0;
  const dialogs = {
    async showOpenDialog(_win, options) {
      picks++;
      return {canceled: false, filePaths: [options.filters?.[0]?.extensions?.includes('spotdl') ? path.join(root, 'Fixture.spotdl') : options.filters ? source : output]};
    },
    async showMessageBox(_win, options) {
      if (options.type === 'question') {
        if (++questions > 3 && questions < 6) assert.ok(options.detail.includes(PAGE));
        assert.ok(approvals.length, 'Unexpected rights prompt');
        return {response: approvals.shift()};
      }
      return {response: 0};
    },
    showErrorBox(_title, message) { error = message; },
  };
  return {dialogs, async run(win, request) {
    const evaluate = script => win.webContents.executeJavaScript(script);
    await evaluate(`(async () => {
      const get = id => document.getElementById(id);
      if (get('spotifyUrl').value) throw Error('Unexpected initial music link');
      get('localConvertFormat').value = 'mp3';
      get('localConvertFormat').dispatchEvent(new Event('change'));
      if (get('localConvertQuality').hidden) throw Error('Missing local MP3 quality');
      get('localConvertBtn').click();
      for (let i=0; i<500; i++) {
        if (!get('localConvertBtn').disabled && get('localConvertStatus').textContent.includes('Done')) return;
        await new Promise(resolve => setTimeout(resolve, 20));
      }
      throw Error('Plain local export timed out: ' + get('localConvertStatus').textContent);
    })()`);
    const plain = await request();
    assert.equal(plain.status, 'done');
    assert.equal(plain.completed, 1);
    assert.equal(plain.bitrate, 'auto');
    assert.equal(createHash('sha256').update(fs.readFileSync(path.join(plain.folder, 'Fixture.mp3'))).digest('hex'), original);
    await evaluate(`(async () => {
      const get = id => document.getElementById(id);
      const until = async predicate => {
        for (let i = 0; i < 500; i++) {
          if (predicate()) return;
          await new Promise(resolve => setTimeout(resolve, 20));
        }
        throw Error('Catalog smoke timed out: ' + get('catalogExportStatus').textContent);
      };
      get('spotifyUrl').value = 'https://open.spotify.com/album/ABC123';
      get('startBtn').click();
      await until(() => !get('catalogTracks').classList.contains('hidden'));
      get('catalogTracksBtn').click();
      await until(() => !get('catalogExport').classList.contains('hidden'));
      if (get('catalogTrackList').children.length !== 2) throw Error('Wrong ordered manifest');
      get('catalogExportFormat').value = 'mp3';
      get('catalogExportFormat').dispatchEvent(new Event('change'));
      if (get('catalogMp3Quality').hidden) throw Error('Missing MP3 quality selector');
      get('catalogBitrate').value = '192k';
      if (get('catalogLayout').options.length !== 6) throw Error('Missing layout choices');
      get('catalogLayout').value = 'content_artist_album';
      get('catalogReuse').checked = false;
      get('commonsDiscoverBtn').click();
      await until(() => get('commonsCandidates').children.length === 1);
      if (get('commonsSources').value) throw Error('Discovery selected a source automatically');
      get('commonsCandidates').querySelector('button').click();
      if (get('commonsSources').value !== ${JSON.stringify(PAGE)}) throw Error('Wrong discovery selection');
    })()`);
    assert.equal(await evaluate("fetch('/api/local-export').then(r=>r.status)"), 403);
    assert.equal(await evaluate("window.trackToFileLocal.convertCatalogOnline('flac','https://open.spotify.com/album/ABC123','https://musicbrainz.org/release/12345678-1234-1234-1234-123456789abc',['https://evil.invalid/']).then(()=>false,()=>true)"), true);
    for (const [button, expected] of [['catalogExportBtn','canceled'], ['catalogExportBtn','done'], ['commonsExportBtn','canceled'], ['commonsExportBtn','done']]) {
      const status = expected === 'done' ? 'Done' : 'Canceled';
      await evaluate(`(async () => {
        const button = document.getElementById(${JSON.stringify(button)});
        button.click();
        for (let i=0; i<500; i++) {
          if (!button.disabled && document.getElementById('catalogExportStatus').textContent.includes(${JSON.stringify(status)})) return;
          await new Promise(resolve => setTimeout(resolve, 20));
        }
        throw Error('Catalog export UI timed out: ' + document.getElementById('catalogExportStatus').textContent);
      })()`);
      assert.ifError(error ? Error(error) : null);
      const state = await request();
      if (expected === 'done') {
        assert.equal(state.status, 'done');
        assert.equal(state.completed, 2);
        assert.equal(state.bitrate, '192k');
        const album = path.join(state.folder, 'Various Artists', 'Album');
        assert.deepEqual(fs.readdirSync(album).filter(n => n.endsWith('.mp3')).sort(), button === 'commonsExportBtn' ? ['1-01 First (2).mp3','1-01 First.mp3','2-01 Repeat (2).mp3','2-01 Repeat.mp3'] : ['1-01 First.mp3','2-01 Repeat.mp3']);
        if (button === 'commonsExportBtn') {
          const names = fs.readdirSync(state.folder).filter(n => /^sources-.*\.json$/.test(n));
          assert.equal(names.length, 1);
          const evidence = JSON.parse(fs.readFileSync(path.join(state.folder, names[0]), 'utf8'));
          assert.equal(evidence.sources[0].sha256, original);
          assert.equal(evidence.sources[0].page, PAGE);
        }
      } else assert.equal(fs.readdirSync(output).length, button === 'catalogExportBtn' ? 1 : 2);
    }
    await evaluate(`(async () => {
      const get = id => document.getElementById(id);
      get('catalogReuse').checked = true;
      get('catalogExportBtn').click();
      for (let i=0; i<500; i++) {
        if (!get('catalogExportBtn').disabled && get('catalogExportStatus').textContent.includes('Done')) return;
        await new Promise(resolve => setTimeout(resolve, 20));
      }
      throw Error('Reuse smoke timed out');
    })()`);
    const reused = await request();
    assert.equal(reused.status, 'done');
    assert.equal(reused.reused, 2);
    assert.equal(fs.readdirSync(path.join(reused.folder, 'Various Artists', 'Album')).filter(n => n.endsWith('.mp3')).length, 4);
    assert.equal(approvals.length, 0);
    const library = await evaluate("window.trackToFileLocal.library()");
    assert.equal(library.entries.length, 1);
    assert.equal(library.entries[0].available, 4);
    assert.equal(library.canRetry, false);
    assert.equal(await evaluate("fetch('/api/local-export/library').then(r=>r.status)"), 403);
    assert.equal(await evaluate("window.trackToFileLocal.openExportFolder('/etc').then(()=>false,()=>true)"), true);
    assert.equal(await evaluate("window.trackToFileLocal.retryCatalog()"), 'unavailable');
    fs.writeFileSync(path.join(root, 'fail-next-download'), '');
    approvals.push(1, 0, 1);
    await evaluate("window.trackToFileLocal.convertCatalogOnline('mp3','https://open.spotify.com/album/ABC123','https://musicbrainz.org/release/12345678-1234-1234-1234-123456789abc',[" + JSON.stringify(PAGE) + "],'192k','content_artist_album',true)");
    assert.equal((await request()).status, 'error');
    assert.equal((await evaluate("window.trackToFileLocal.library()")).canRetry, true);
    const beforeRetry = picks;
    assert.equal(await evaluate("window.trackToFileLocal.retryCatalog()"), 'canceled');
    assert.equal((await evaluate("window.trackToFileLocal.library()")).canRetry, true);
    assert.equal(await evaluate("window.trackToFileLocal.retryCatalog()"), 'done');
    assert.equal((await request()).reused, 2);
    assert.equal(picks, beforeRetry);
    assert.equal((await evaluate("window.trackToFileLocal.library()")).canRetry, false);
    assert.equal(approvals.length, 0);
    console.log('PASS: parent-only indexed library, unknown folder rejected and confirmed retry without new file or destination dialogs');
    assert.equal(await evaluate("fetch('/api/local-export/cancel',{method:'POST'}).then(r=>r.status)"), 403);
    assert.equal(await evaluate("window.trackToFileLocal.cancelExport()"), false);
    const hold = path.join(root, 'hold-next-download');
    fs.writeFileSync(hold, '');
    approvals.push(1);
    try {
      await evaluate("document.getElementById('commonsExportBtn').click(); true");
      for (let i=0; i<200 && !fs.existsSync(path.join(root, 'download-held')); i++) await new Promise(resolve => setTimeout(resolve, 50));
      assert.ok(fs.existsSync(path.join(root, 'download-held')));
      await evaluate(`(async () => {
        const get = id => document.getElementById(id);
        for (let i=0; i<200 && get('cancelExportJob').disabled; i++) await new Promise(resolve => setTimeout(resolve, 50));
        if (get('cancelExportJob').disabled || get('exportJobProgress').hasAttribute('value')) throw Error('Acquisition progress missing');
        get('cancelExportJob').click();
        for (let i=0; i<200 && !get('exportJobCancelStatus').textContent.includes('Cancel requested'); i++) await new Promise(resolve => setTimeout(resolve, 50));
        if (!get('exportJobCancelStatus').textContent.includes('Cancel requested')) throw Error('Cancel feedback missing');
      })()`);
      for (let i=0; i<100 && !(await request()).cancel_requested; i++) await new Promise(resolve => setTimeout(resolve, 50));
      assert.equal((await request()).cancel_requested, true);
    } finally { fs.rmSync(hold, {force:true}); }
    await evaluate(`(async () => {
      const get = id => document.getElementById(id);
      for (let i=0; i<200; i++) {
        if (!get('commonsExportBtn').disabled && get('exportJobStatus').textContent.includes('Canceled')) return;
        await new Promise(resolve => setTimeout(resolve, 50));
      }
      throw Error('Canceled job not visible');
    })()`);
    assert.equal((await request()).status, 'canceled');
    assert.equal((await request()).completed, 0);
    assert.equal(await evaluate("window.trackToFileLocal.cancelExport()"), false);
    assert.equal(approvals.length, 0);
    console.log('PASS: real Electron acquisition progress, parent-only cancel, pending feedback and safe canceled state (held fixture transfer)');
    fs.writeFileSync(path.join(root, 'updated-metadata'), '');
    approvals.push(1);
    await evaluate(`(async () => {
      const get = id => document.getElementById(id);
      get('catalogReuse').checked = true;
      get('catalogReuse').dispatchEvent(new Event('change'));
      if (get('catalogRefreshTags').disabled || get('catalogRefreshTags').checked) throw Error('Tag refresh is not explicit');
      get('catalogRefreshTags').click();
      get('catalogExportBtn').click();
      for (let i=0; i<500; i++) {
        if (!get('catalogExportBtn').disabled && get('catalogExportStatus').textContent.includes('Done')) return;
        await new Promise(resolve => setTimeout(resolve, 20));
      }
      throw Error('Tag refresh timed out');
    })()`);
    const refreshed = await request();
    assert.equal(refreshed.status, 'done');
    assert.equal(refreshed.refreshed, 2);
    assert.deepEqual(refreshed.events.map(e => e.result), ['refreshed','refreshed']);
    assert.equal(fs.readdirSync(path.join(refreshed.folder, 'Various Artists', 'Album')).filter(n => n.endsWith('.mp3')).length, 4);
    assert.equal(approvals.length, 0);
    console.log('PASS: real Electron explicit MP3 tag refresh with no new output copies (fixture catalog and dialogs)');
    assert.equal(hash(), original);
    assert.equal(fs.readdirSync(output).length, 2);
    approvals.push(1);
    await evaluate(`(async () => {
      const get = id => document.getElementById(id);
      const until = async predicate => {
        for (let i=0; i<500; i++) {
          if (predicate()) return;
          await new Promise(resolve => setTimeout(resolve, 20));
        }
        throw Error('Artist smoke timed out: ' + get('catalogTracksStatus').textContent + ' ' + get('catalogExportStatus').textContent);
      };
      get('spotifyUrl').value = 'https://open.spotify.com/artist/ABC123';
      get('spotifyUrl').dispatchEvent(new Event('input'));
      get('startBtn').click();
      await until(() => get('catalogTracksBtn').textContent.includes('List releases') && !get('catalogTracks').classList.contains('hidden'));
      get('catalogTracksBtn').click();
      await until(() => get('catalogTrackList').querySelector('button'));
      if (!get('catalogExport').classList.contains('hidden')) throw Error('Artist has no selected edition');
      get('catalogTrackList').querySelector('button').click();
      await until(() => !get('catalogExport').classList.contains('hidden'));
      if (get('catalogTrackList').children.length !== 2) throw Error('Wrong artist edition manifest');
      get('catalogExportFormat').value = 'flac';
      get('catalogExportFormat').dispatchEvent(new Event('change'));
      get('catalogExportBtn').click();
      await until(() => !get('catalogExportBtn').disabled && get('catalogExportStatus').textContent.includes('Done'));
    })()`);
    const artist = await request();
    assert.equal(artist.status, 'done');
    assert.equal(artist.completed, 2);
    assert.equal(artist.format, 'flac');
    assert.equal((await evaluate("window.trackToFileLocal.library()")).entries.length, 2);
    assert.equal(approvals.length, 0);
    assert.equal(hash(), original);
    console.log('PASS: real Electron artist release selection and two ordered FLAC outputs (fixture catalog and dialogs)');
    const item = Menu.getApplicationMenu().getMenuItemById('import-spotdl-flac');
    assert.ok(item);
    const beforeImport = fs.readdirSync(output).length;
    for (const approval of [0, 1]) {
      approvals.push(approval);
      item.click(item, win, {});
      for (let i=0; i<500; i++) {
        if (!(await evaluate('window.trackToFileLocal.exportJob()')).busy) break;
        await new Promise(resolve => setTimeout(resolve, 20));
      }
      assert.equal((await evaluate('window.trackToFileLocal.exportJob()')).busy, false);
      assert.ifError(error ? Error(error) : null);
      assert.equal(approvals.length, 0);
      assert.equal(fs.readdirSync(output).length, beforeImport + approval);
    }
    const imported = await request();
    assert.equal(imported.status, 'done');
    assert.equal(imported.completed, 2);
    assert.deepEqual(fs.readdirSync(imported.folder).sort(), ['001 - First.flac', '002 - First.flac']);
    assert.equal((await evaluate('window.trackToFileLocal.library()')).entries.length, 3);
    assert.equal(hash(), original);
    console.log('PASS: real Electron native spotDL manifest import, consent cancellation, ordered repeat and source preservation');
    console.log('PASS: real Electron unified plain local, catalog discovery and Commons export, denied renderer API and invalid source, authorization cancellation, ordered output and provenance (provider transport and OS dialogs stubbed)');
  }};
};
