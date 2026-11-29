# language: Python 3.9+, file: src/chat.py — chat privado por troca (comprador e vendedor)
"""Mensagens de uma troca, guardadas localmente com limite de tamanho."""
import json
import time
from pathlib import Path

MAX_MESSAGES = 500
MAX_CHARS = 500


class Chat:
    def __init__(self, path):
        self.path = Path(path)

    def _load(self) -> dict:
        if not self.path.exists():
            return {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            return {}
        return data if isinstance(data, dict) else {}

    def _save(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)

    def messages(self, trade_id: str) -> list:
        return self._load().get(trade_id, [])

    def add(self, trade_id: str, sender: str, text: str) -> dict:
        clean = " ".join(str(text).strip().split())[:MAX_CHARS]
        if not clean:
            raise ValueError("Mensagem vazia")
        data = self._load()
        items = data.get(trade_id, [])
        message = {"from": sender, "text": clean, "at": time.time()}
        items.append(message)
        data[trade_id] = items[-MAX_MESSAGES:]
        self._save(data)
        return message
