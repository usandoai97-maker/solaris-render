# language: Python 3.9+, file: gambiarra/servidor_24h.py — vigia o portal e reinicia se cair
"""Mantem o servidor SolarisCliente rodando enquanto o PC estiver acordado."""
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "data" / "server.log"
PY = sys.executable
SERVER = ROOT / "server.py"


def main() -> None:
    ROOT.mkdir(parents=True, exist_ok=True)
    LOG.parent.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env.setdefault("HOST", "::")
    env.setdefault("PORT", "8765")

    while True:
        with LOG.open("a", encoding="utf-8") as log:
            log.write(f"[{time.strftime('%d/%m %H:%M:%S')}] iniciando portal\n")
        process = subprocess.Popen(
            [PY, str(SERVER)], cwd=str(ROOT), env=env,
            stdout=LOG.open("a", encoding="utf-8"),
            stderr=subprocess.STDOUT,
        )
        while process.poll() is None:
            time.sleep(5)
        with LOG.open("a", encoding="utf-8") as log:
            log.write(
                f"[{time.strftime('%d/%m %H:%M:%S')}] portal saiu "
                f"(codigo {process.returncode}), reiniciando em 3s\n"
            )
        time.sleep(3)


if __name__ == "__main__":
    main()
