from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
REQ = ROOT / "requirements.txt"
RUNTIME = ROOT / ".runtime"
STATE = RUNTIME / "setup_state.json"
APP = ROOT / "app.py"
SETUP_REVISION = 3


def venv_python_path() -> Path:
    if os.name == "nt":
        return VENV / "Scripts" / "python.exe"
    return VENV / "bin" / "python"


VENV_PY = venv_python_path()


def requirements_hash() -> str:
    return hashlib.sha256(REQ.read_bytes()).hexdigest()


def load_state() -> dict:
    try:
        data = json.loads(STATE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}


def save_state() -> None:
    RUNTIME.mkdir(parents=True, exist_ok=True)
    STATE.write_text(
        json.dumps(
            {
                "requirements_sha256": requirements_hash(),
                "python": sys.version,
                "platform": sys.platform,
                "machine": platform.machine(),
                "setup_revision": SETUP_REVISION,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


def run(cmd: list[str], *, check: bool = True) -> int:
    printable = " ".join(cmd)
    print(f"  > {printable}")
    return subprocess.run(cmd, cwd=ROOT, check=check).returncode


def venv_is_usable() -> bool:
    if not VENV_PY.exists():
        return False

    expected_platform = "win32" if os.name == "nt" else "darwin" if sys.platform == "darwin" else sys.platform
    try:
        result = subprocess.run(
            [
                str(VENV_PY),
                "-c",
                (
                    "import sys; "
                    f"raise SystemExit(0 if sys.platform == {expected_platform!r} else 1)"
                ),
            ],
            cwd=ROOT,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except OSError:
        return False
    return result.returncode == 0


def create_venv() -> None:
    if VENV.exists():
        shutil.rmtree(VENV, ignore_errors=False)

    print("\nPrima configurazione: preparo l'ambiente Python…")
    run([sys.executable, "-m", "venv", str(VENV)])

    if not venv_is_usable():
        raise RuntimeError(
            f"L'ambiente virtuale non è stato creato correttamente. Atteso: {VENV_PY}"
        )


def install_dependencies() -> None:
    print("\nInstallo/aggiorno le dipendenze necessarie…")
    run(
        [
            str(VENV_PY),
            "-m",
            "pip",
            "install",
            "--upgrade",
            "pip",
            "setuptools",
            "wheel",
            "--timeout",
            "120",
            "--retries",
            "10",
        ]
    )
    run(
        [
            str(VENV_PY),
            "-m",
            "pip",
            "install",
            "--prefer-binary",
            "-r",
            str(REQ),
            "--timeout",
            "120",
            "--retries",
            "10",
        ]
    )

    # spotDL può mantenere FFmpeg e Deno nella propria cartella dati. In questo
    # modo l'app funziona su macOS senza imporre Homebrew all'utente.
    if shutil.which("ffmpeg"):
        print(f"FFmpeg di sistema trovato: {shutil.which('ffmpeg')}")
    else:
        print("FFmpeg non è nel PATH: preparo la copia locale gestita da spotDL…")
        run([str(VENV_PY), "-m", "spotdl", "--download-ffmpeg"], check=False)

    if shutil.which("deno"):
        print(f"Deno di sistema trovato: {shutil.which('deno')}")
    else:
        print("Preparo Deno locale per una migliore compatibilità con YouTube…")
        run([str(VENV_PY), "-m", "spotdl", "--download-deno"], check=False)

    save_state()
    print("\nConfigurazione completata. Dai prossimi avvii partirà subito.\n")


def main() -> int:
    repair = "--repair" in sys.argv

    if repair and VENV.exists():
        if Path(sys.prefix).resolve() == VENV.resolve():
            raise RuntimeError("Avvia il ripristino con REPAIR, non dal Python interno a .venv.")
        print("Ripristino richiesto: elimino l'ambiente precedente…")
        shutil.rmtree(VENV, ignore_errors=False)
        STATE.unlink(missing_ok=True)

    recreated = not venv_is_usable()
    if recreated:
        STATE.unlink(missing_ok=True)
        create_venv()

    state = load_state()
    setup_needed = (
        recreated
        or state.get("requirements_sha256") != requirements_hash()
        or state.get("platform") != sys.platform
        or state.get("setup_revision") != SETUP_REVISION
    )

    if setup_needed:
        install_dependencies()

    if not APP.exists():
        raise FileNotFoundError(f"app.py non trovato: {APP}")

    # Avvio rapido: nessun controllo online e nessun pip quando il setup è valido.
    return subprocess.call([str(VENV_PY), str(APP)], cwd=ROOT)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(130)
    except Exception as exc:
        print("\nERRORE DI AVVIO")
        print(f"{type(exc).__name__}: {exc}")
        repair_name = "REPAIR.bat" if os.name == "nt" else "REPAIR.command"
        print(f"\nPuoi tentare il ripristino eseguendo {repair_name}.")
        try:
            input("\nPremi Invio per chiudere…")
        except EOFError:
            pass
        raise SystemExit(1)
