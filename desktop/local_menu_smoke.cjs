'use strict';
// Real Electron menu/worker integration; only OS dialog results are substituted.
const assert = require('node:assert/strict');
const { execFileSync } = require('node:child_process');
const { createHash } = require('node:crypto');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

module.exports = function createLocalMenuSmoke(language) {
  const { localText } = require('../static/local-preview-i18n.js');
  const t = key => localText(language, key);
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'ttf-local-menu-'));
  const output = path.join(root, 'output');
  fs.mkdirSync(output);
  const files = Array.from({ length: 16 }, (_, i) => path.join(root, `Tone ${i}.mp3`));
  execFileSync('ffmpeg', ['-hide_banner', '-loglevel', 'error', '-nostdin', '-f', 'lavfi', '-i',
    'sine=frequency=440:duration=60', '-n', files[0]], { timeout: 15000 });
  for (const file of files.slice(1)) fs.copyFileSync(files[0], file);
  const hash = file => createHash('sha256').update(fs.readFileSync(file)).digest('hex');
  const hashes = files.map(hash);
  const selected = { canceled: false, filePaths: files };
  const destination = { canceled: false, filePaths: [output] };
  const canceled = { canceled: true, filePaths: [] };
  let picks = [], approvals = [], closes = [0, 1], error, finished, finalFolder;
  const dialogs = {
    async showOpenDialog(_win, options) {
      assert.deepEqual(options.properties, options.filters ? ['openFile', 'multiSelections'] : ['openDirectory']);
      assert.ok(picks.length, 'Unexpected picker');
      return picks.shift();
    },
    async showMessageBox(_win, options) {
      if (options.type === 'question') {
        assert.ok(approvals.length, 'Unexpected authorization prompt');
        return { response: approvals.shift() };
      }
      finished = options.message;
      return { response: 0 };
    },
    showMessageBoxSync(_win, options) {
      assert.deepEqual(options.buttons, [t('Keep open'), t('Finish and close')]);
      assert.ok(closes.length, 'Unexpected close prompt');
      return closes.shift();
    },
    showErrorBox(_title, message) { error = message; },
  };
  const until = async predicate => {
    for (let i = 0; i < 500; i++) {
      assert.ifError(error ? Error(error) : null);
      if (await predicate()) return;
      await new Promise(resolve => setTimeout(resolve, 20));
    }
    throw Error('Local menu smoke timed out');
  };
  const count = (folder, suffix) => fs.readdirSync(folder).filter(name => name.endsWith(suffix)).length;
  return { dialogs, async run(win, menu, request, busy) {
    const items = menu.items.find(item => item.label === t('File')).submenu.items;
    const format = name => items[0].submenu.items.find(item => item.label === name);
    const click = item => item.click(item, win, {});
    assert.equal(await win.webContents.executeJavaScript('document.documentElement.lang'), language);
    assert.equal(await win.webContents.executeJavaScript("document.querySelector('h1').textContent"), language === 'it' ? 'Converti file audio' : 'Convert audio files');
    assert.equal(items[1].label, t('Cancel export after current file'));
    for (const [selection, authorization] of [[[canceled], []], [[selected, canceled], []], [[selected, destination], [0]]]) {
      picks = selection; approvals = authorization;
      await win.webContents.executeJavaScript("document.getElementById('convert').click()");
      await until(async () => !busy() && await win.webContents.executeJavaScript(`document.getElementById('status').textContent === ${JSON.stringify(t('Canceled.'))}`));
      assert.equal(picks.length + approvals.length, 0);
      assert.equal((await request()).status, 'idle');
      assert.deepEqual(fs.readdirSync(output), []);
    }
    console.log('PASS: local preview button and IPC file/destination/authorization cancellation (dialog results stubbed)');
    picks = [selected, destination]; approvals = [1];
    click(format('FLAC'));
    await until(async () => (await request()).status === 'running');
    win.close();
    assert.equal(win.isDestroyed(), false);
    assert.equal(closes.length, 1);
    click(items[1]);
    await until(() => !busy());
    const state = await request();
    assert.equal(state.status, 'canceled');
    assert.equal(state.errors.length, 0);
    assert.ok(state.completed < files.length);
    assert.equal(count(state.folder, '.flac'), state.completed);
    assert.ok(finished.startsWith(t('Export canceled') + ':'));
    console.log('PASS: keep-open confirmation and native cancel at file boundary');
    picks = [selected, destination]; approvals = [1];
    click(format('WAV'));
    await until(async () => {
      const state = await request();
      if (state.format !== 'wav' || state.status !== 'running') return false;
      finalFolder = state.folder;
      return true;
    });
    assert.equal(closes.length, 1);
  }, verify() {
    assert.equal(closes.length, 0);
    assert.equal(count(finalFolder, '.wav'), files.length);
    assert.deepEqual(files.map(hash), hashes);
    fs.rmSync(root, { recursive: true });
    console.log('PASS: native local menu accepted export drained on close; retained outputs and original hashes verified');
  } };
};
