# language: Python 3.9+, file: src/wallet.py — secp256k1 ECDSA e enderecos (implementacao pura)
"""Carteira Solaris Coin: chaves secp256k1, assinatura ECDSA, endereco Base58Check.

secp256k1 e implementado a mao para que o projeto rode sem instalar nada.
"""
import json
import secrets

from . import crypto
from .config import ADDRESS_VERSION, COIN_UNITS

P = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFC2F
N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
G = (
    0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798,
    0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8,
)


def _point_add(a, b):
    if a is None:
        return b
    if b is None:
        return a
    x1, y1 = a
    x2, y2 = b
    if x1 == x2 and (y1 + y2) % P == 0:
        return None
    if a == b:
        slope = (3 * x1 * x1) * pow(2 * y1, -1, P) % P
    else:
        slope = (y2 - y1) * pow(x2 - x1, -1, P) % P
    x3 = (slope * slope - x1 - x2) % P
    y3 = (slope * (x1 - x3) - y1) % P
    return (x3, y3)


def scalar_mul(k: int, point):
    """Multiplicacao escalar em secp256k1 (double-and-add)."""
    result = None
    addend = point
    while k:
        if k & 1:
            result = _point_add(result, addend)
        addend = _point_add(addend, addend)
        k >>= 1
    return result


def serialize_pubkey(point) -> bytes:
    """Chave publica comprimida (33 bytes)."""
    x, y = point
    prefix = b"\x02" if y % 2 == 0 else b"\x03"
    return prefix + x.to_bytes(32, "big")


def parse_pubkey(pubkey: bytes):
    if len(pubkey) != 33 or pubkey[0] not in (2, 3):
        raise ValueError("chave publica invalida")
    x = int.from_bytes(pubkey[1:], "big")
    if x >= P:
        raise ValueError("chave publica fora da curva")
    rhs = (pow(x, 3, P) + 7) % P
    y = pow(rhs, (P + 1) // 4, P)
    if (y * y) % P != rhs:
        raise ValueError("ponto nao esta na curva")
    if y % 2 != pubkey[0] % 2:
        y = P - y
    return (x, y)


def pubkey_to_address(pubkey: bytes) -> str:
    """Endereco = Base58Check(version + SHA256(pubkey)[:20])."""
    payload = bytes([ADDRESS_VERSION]) + bytes.fromhex(crypto.sha256_hex(pubkey))[:20]
    checksum = bytes.fromhex(crypto.double_sha256(payload))[:4]
    return crypto.base58_encode(payload + checksum)


def _message_digest(message: bytes) -> int:
    return int.from_bytes(bytes.fromhex(crypto.sha256_hex(message)), "big") % N


class Wallet:
    def __init__(self, private_key=None):
        if private_key is None:
            self.private_key = 1 + secrets.randbelow(N - 1)
        elif isinstance(private_key, str):
            self.private_key = int(private_key, 16)
        else:
            self.private_key = int(private_key)
        if not 0 < self.private_key < N:
            raise ValueError("chave privada fora do intervalo valido")
        self.public_point = scalar_mul(self.private_key, G)
        self.public_key_bytes = serialize_pubkey(self.public_point)
        self.public_key_hex = self.public_key_bytes.hex()
        self.address = pubkey_to_address(self.public_key_bytes)

    def sign(self, message: bytes) -> str:
        """Assina bytes e retorna r||s em hex (64 bytes)."""
        z = _message_digest(message)
        while True:
            k = 1 + secrets.randbelow(N - 1)
            point = scalar_mul(k, G)
            r = point[0] % N
            if r == 0:
                continue
            s = (pow(k, -1, N) * (z + r * self.private_key)) % N
            if s != 0:
                return r.to_bytes(32, "big").hex() + s.to_bytes(32, "big").hex()

    @staticmethod
    def verify(message: bytes, signature_hex: str, public_key_hex: str) -> bool:
        try:
            sig = bytes.fromhex(signature_hex)
            if len(sig) != 64:
                return False
            r = int.from_bytes(sig[:32], "big")
            s = int.from_bytes(sig[32:], "big")
            if not (0 < r < N and 0 < s < N):
                return False
            point = parse_pubkey(bytes.fromhex(public_key_hex))
            z = _message_digest(message)
            w = pow(s, -1, N)
            candidate = _point_add(
                scalar_mul((z * w) % N, G), scalar_mul((r * w) % N, point)
            )
            return candidate is not None and candidate[0] % N == r
        except (ValueError, TypeError):
            return False

    def save(self, path) -> None:
        from pathlib import Path

        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "private_key": format(self.private_key, "064x"),
            "public_key": self.public_key_hex,
            "address": self.address,
            "ticker": "SLS",
        }
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        tmp.replace(path)

    @classmethod
    def load(cls, path) -> "Wallet":
        from pathlib import Path

        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(payload["private_key"])

    def balance_sls(self, sats: int) -> float:
        return sats / COIN_UNITS
