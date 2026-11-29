# language: Python 3.9+, file: src/crypto.py — hashing, Merkle e Base58Check (somente stdlib)
"""Primitivas criptograficas usadas pela Solaris Coin.

Nenhuma dependencia externa: hashlib e a unica ferramenta necessaria.
"""
import hashlib

B58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def sha256_hex(data: bytes) -> str:
    """SHA-256 em hexadecimal."""
    return hashlib.sha256(data).hexdigest()


def double_sha256(data: bytes) -> str:
    """SHA-256(SHA-256(data)) em hexadecimal — o padrao Bitcoin."""
    return hashlib.sha256(hashlib.sha256(data).digest()).hexdigest()


def merkle_root(hashes: list) -> str:
    """Raiz Merkle de uma lista de hashes hex. Arvore duplica o ultimo no impar."""
    if not hashes:
        return "0" * 64
    level = list(hashes)
    while len(level) > 1:
        if len(level) % 2:
            level.append(level[-1])
        level = [
            double_sha256((level[i] + level[i + 1]).encode("utf-8"))
            for i in range(0, len(level), 2)
        ]
    return level[0]


def base58_encode(data: bytes) -> str:
    """Codifica bytes em Base58, preservando zeros a esquerda."""
    number = int.from_bytes(data, "big")
    encoded = ""
    while number > 0:
        number, remainder = divmod(number, 58)
        encoded = B58_ALPHABET[remainder] + encoded
    leading_zeros = 0
    for byte in data:
        if byte == 0:
            leading_zeros += 1
        else:
            break
    return ("1" * leading_zeros) + encoded
