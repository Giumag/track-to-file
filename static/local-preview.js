'use strict';
const convert = document.getElementById('convert');
const format = document.getElementById('format');
const status = document.getElementById('status');
const messages = {
  done: 'Conversion complete.', canceled: 'Selection canceled.', partial: 'Some files could not be converted.',
  error: 'Conversion failed. See the dialog for details.', busy: 'Another conversion is active.'
};
if (window.trackToFileLocal) {
  convert.disabled = false;
  convert.addEventListener('click', async () => {
    convert.disabled = format.disabled = true;
    status.textContent = 'Select files and confirm conversion…';
    try {
      const result = await window.trackToFileLocal.convert(format.value);
      status.textContent = messages[result] || 'Conversion ended.';
    } catch { status.textContent = 'Conversion could not start.'; }
    finally { convert.disabled = format.disabled = false; }
  });
} else status.textContent = 'Open this preview in the desktop app.';
