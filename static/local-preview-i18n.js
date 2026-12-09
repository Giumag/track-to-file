'use strict';
const italian = {
  'Offline preview': 'Anteprima offline',
  'Convert audio files': 'Converti file audio',
  'Convert MP3 files you own or have permission to use. Your originals remain unchanged.': 'Converti file MP3 di tua proprietà o che sei autorizzato a utilizzare. Gli originali rimangono invariati.',
  'Local conversion': 'Conversione locale',
  'Output format': 'Formato di uscita',
  'MP3 quality': 'Qualità MP3',
  'Auto · original': 'Auto · originale',
  'MP3 Auto: preserve the original bytes.': 'MP3 Auto: conserva i byte originali.',
  'MP3 Auto: no audio re-encoding; catalog tags updated.': 'MP3 Auto: nessuna ricodifica audio; tag del catalogo aggiornati.',
  'MP3 re-encoding does not improve the source quality.': 'La ricodifica MP3 non migliora la qualità della sorgente.',
  'Lossless output does not restore audio quality lost in the MP3 source.': 'Un formato lossless non ripristina la qualità audio persa nel file MP3 di origine.',
  'Choose MP3 files…': 'Scegli file MP3…',
  'Ready.': 'Pronto.',
  'Select up to 500 files, choose an output folder, then confirm. To cancel an active batch, use File → Cancel export after current file.': 'Seleziona fino a 500 file, scegli la cartella di destinazione e conferma. Per annullare una conversione in corso, usa File → Annulla dopo il file corrente.',
  'Online acquisition is not available in this experimental build. All conversion runs on this computer.': 'L’acquisizione online non è disponibile in questa versione sperimentale. La conversione avviene interamente su questo computer.',
  'Conversion complete.': 'Conversione completata.',
  'Canceled.': 'Annullato.',
  'Some files could not be converted.': 'Non è stato possibile convertire alcuni file.',
  'Conversion failed. See the dialog for details.': 'Conversione non riuscita. Consulta la finestra di dialogo.',
  'Another conversion is active.': 'È già in corso una conversione.',
  'Select files and confirm conversion…': 'Seleziona i file e conferma la conversione…',
  'Conversion ended.': 'Conversione terminata.',
  'Conversion could not start.': 'Impossibile avviare la conversione.',
  'Open this preview in the desktop app.': 'Apri questa anteprima nell’app desktop.',
  'offline prototype': 'prototipo offline',
  'Cancel': 'Annulla', 'Convert': 'Converti', 'File': 'File', 'Quit': 'Esci',
  'Convert {count} authorized MP3 file(s) to {format}?': 'Convertire {count} file MP3 autorizzati in {format}?',
  'Only use audio you own or have permission to convert. Originals remain unchanged. Output: ': 'Usa soltanto audio di tua proprietà o che sei autorizzato a convertire. Gli originali rimangono invariati. Destinazione: ',
  'Acquire {count} CC0 MP3 file(s) from Commons and convert to {format}?': 'Acquisire {count} MP3 CC0 da Commons e convertirli in {format}?',
  'Confirm that you checked the file pages and have the necessary rights.': 'Conferma di aver verificato le pagine dei file e di disporre dei diritti necessari.',
  'Acquiring Commons audio': 'Acquisizione audio da Commons',
  'Export done': 'Conversione completata', 'Export canceled': 'Conversione annullata',
  'Export partial': 'Conversione parziale', 'Export error': 'Conversione non riuscita',
  'Local export': 'Conversione locale',
  'Convert local MP3s…': 'Converti MP3 locali…',
  'Cancel export after current file': 'Annulla dopo il file corrente',
  'Keep open': 'Mantieni aperto', 'Finish and close': 'Completa e chiudi',
  'Finish any accepted export before closing?': 'Completare le conversioni già avviate prima di chiudere?'
};
function localText(language, key, values = {}) {
  const message = language === 'it' && Object.hasOwn(italian, key) ? italian[key] : key;
  return message.replace(/\{(count|format)\}/g, (_, name) => String(values[name]));
}
if (typeof module !== 'undefined') module.exports = { localText, italian };
