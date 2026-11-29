# language: Python 3.9+, file: remote_start.py — inicia o portal em um host remoto configurado
"""Um clique: liga/reinicia o servidor fora do PC. Requer host ja configurado."""
import json
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CONFIG = ROOT / "deploy" / "launcher.json"


def main() -> None:
    if not CONFIG.exists():
        print("Sem configuracao. Copie deploy/launcher.example.json para deploy/launcher.json")
        print("e preencha com os dados do seu host (SSH ou deploy hook).")
        return

    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    mode = config.get("modo", "").lower()

    try:
        if mode == "ssh":
            host = config["host"]
            command = config.get("comando", "sudo systemctl restart solaris")
            result = subprocess.run(
                ["ssh", "-o", "ConnectTimeout=10", host, command],
                capture_output=True,
                text=True,
                timeout=60,
            )
            if result.returncode != 0:
                print("Falha no SSH:", result.stderr.strip())
                return
            print("Servidor reiniciado em", host)
        elif mode == "hook":
            request = urllib.request.Request(
                config["url"],
                data=b"{}",
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=60) as response:
                print("Deploy disparado:", response.status)
        else:
            print("Modo invalido em launcher.json (use 'ssh' ou 'hook').")
            return
    except Exception as exc:
        print("Erro ao iniciar:", exc)
        return

    health = config.get("health_url")
    if health:
        try:
            with urllib.request.urlopen(health, timeout=15) as response:
                print("Saude:", response.status, response.read().decode("utf-8")[:120])
        except Exception as exc:
            print("Servidor iniciado, mas /health ainda nao respondeu:", exc)


if __name__ == "__main__":
    main()
