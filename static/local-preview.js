'use strict';
const language = new URLSearchParams(location.search).get('lang') === 'it' ? 'it' : 'en';
const t = key => localText(language, key);
document.documentElement.lang = language;
document.title = 'Track to File — ' + t('Local conversion');
for (const node of document.querySelectorAll('.mode, h1, .intro, h2, label, .hint, #convert, #status, footer')) {
  node.textContent = t(node.textContent);
}
const convert = document.getElementById('convert');
const format = document.getElementById('format');
const quality = document.getElementById('mp3Bitrate');
document.getElementById('mp3Auto').textContent = t('Auto · original');
format.addEventListener('change', () => { document.getElementById('mp3Quality').hidden = format.value !== 'mp3'; });
const status = document.getElementById('status');
const messages = {
  done: 'Conversion complete.', canceled: 'Canceled.', partial: 'Some files could not be converted.',
  error: 'Conversion failed. See the dialog for details.', busy: 'Another conversion is active.'
};
if (window.trackToFileLocal) {
  convert.disabled = false;
  convert.addEventListener('click', async () => {
    convert.disabled = format.disabled = quality.disabled = true;
    status.textContent = t('Select files and confirm conversion…');
    try {
      const result = await window.trackToFileLocal.convert(format.value, format.value === 'mp3' ? quality.value : 'auto');
      status.textContent = t(messages[result] || 'Conversion ended.');
    } catch { status.textContent = t('Conversion could not start.'); }
    finally { convert.disabled = format.disabled = quality.disabled = false; }
  });
} else status.textContent = t('Open this preview in the desktop app.');
