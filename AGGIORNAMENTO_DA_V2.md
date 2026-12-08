# Aggiornamento dalla v2

Puoi estrarre questo pacchetto direttamente sopra la cartella della versione precedente e confermare la sostituzione dei file.

Vengono aggiornati:

- `START.bat`
- `app.py`
- `requirements.txt`
- `templates/`
- `static/`
- `README.md`

Vengono aggiunti:

- `bootstrap.py`
- `REPAIR.bat`

Non vengono eliminati:

- `.venv/`
- `downloads/`
- `.runtime/download_index.json`

Al primo avvio dopo l'aggiornamento, `bootstrap.py` noterà che `requirements.txt` è cambiato e installerà soltanto le nuove dipendenze. Dagli avvii successivi partirà direttamente.
