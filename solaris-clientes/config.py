# language: Python 3.9+, file: config.py — configuracao do portal de clientes Solaris Coin
import os
import secrets
import sys
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)
ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
# No .exe, os dados ficam ao lado do executavel — nunca dentro do pacote.
# Na nuvem, SOLARIS_DATA_DIR aponta para um diretorio gravavel (ex.: /tmp).
_default_data = (Path(sys.executable).resolve().parent / "data") if FROZEN else (ROOT / "data")
DATA_DIR = Path(os.environ.get("SOLARIS_DATA_DIR") or _default_data)
CORE_ROOT = ROOT.parent / "solaris-coin"

SESSION_COOKIE = "sls_device"
SESSION_DAYS = 365
RECOVERY_DIGITS = 24
SLS_PRICE_BRL = 0.0001     # preco inicial por SLS
PRICE_INCREMENT_BRL = 0.0001  # aumento de R$ 0,0001 por compra, aplicado por hora
MIN_PURCHASE_BRL = 0.01    # compra minima de R$ 0,01
INITIAL_RELEASE = 2_000    # SLS liberados no inicio
WEEKLY_RELEASE = 2_000     # liberados por semana apos a primeira compra


def load_env() -> None:
    """Carrega data/.env sem sobrescrever variaveis ja definidas no ambiente."""
    path = DATA_DIR / ".env"
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_env()

HOST = os.environ.get("HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", "8765"))


def _session_secret() -> str:
    configured = os.environ.get("SESSION_SECRET", "").strip()
    if configured:
        return configured
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    path = DATA_DIR / "session.key"
    if path.exists():
        return path.read_text(encoding="utf-8").strip()
    value = secrets.token_hex(32)
    path.write_text(value, encoding="utf-8")
    return value


SESSION_SECRET = _session_secret()
USERS_FILE = DATA_DIR / "users.json"
