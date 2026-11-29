# language: Python 3.9+, file: src/pix.py — gerador de BR Code Pix (EMV), sem servico externo
"""Monta o payload Pix copia-e-cola a partir de uma chave e valor."""
import re


def _tlv(identifier: str, value: str) -> str:
    value = value[:99]
    return f"{identifier}{len(value):02d}{value}"


def _crc16(payload: str) -> str:
    crc = 0xFFFF
    for byte in payload.encode("utf-8"):
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return f"{crc:04X}"


def key_type(key: str) -> str:
    value = key.strip()
    if "@" in value:
        return "EMAIL"
    digits = re.sub(r"\D", "", value)
    if len(digits) == 11:
        return "CPF"
    if len(digits) == 14:
        return "CNPJ"
    if value.startswith("+"):
        return "PHONE"
    return "PIX_CODE"


def normalize_key(key: str) -> str:
    value = key.strip()
    if key_type(value) in ("CPF", "CNPJ"):
        return re.sub(r"\D", "", value)
    return value


def brcode(key: str, amount: float, reference: str = "SLS") -> str:
    """Payload Pix com valor fixo e identificador da transacao."""
    value = f"{amount:.2f}"
    merchant = _tlv("00", "br.gov.bcb.pix") + _tlv(
        "01", normalize_key(key)
    )
    payload = "".join(
        [
            _tlv("00", "01"),
            _tlv("01", "11"),
            _tlv("26", merchant),
            _tlv("52", "0000"),
            _tlv("53", "986"),
            _tlv("54", value),
            _tlv("58", "BR"),
            _tlv("59", "SOLARIS COIN"),
            _tlv("60", "OSASCO"),
            _tlv("62", _tlv("05", re.sub(r"[^A-Za-z0-9]", "", reference)[:25] or "SLS")),
            "6304",
        ]
    )
    return payload + _crc16(payload)
