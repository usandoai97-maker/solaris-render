# language: Python 3.9+, file: src/block.py — bloco com prova de trabalho
"""Bloco = cabecalho (index, hash anterior, Merkle, difficulty, nonce) + transacoes."""
from . import crypto
from .transaction import Transaction


class Block:
    def __init__(self, index, timestamp, prev_hash, txs, difficulty, nonce=0):
        self.index = index
        self.timestamp = timestamp
        self.prev_hash = prev_hash
        self.txs = txs
        self.difficulty = difficulty
        self.nonce = nonce
        self.merkle_root = crypto.merkle_root([tx.txid for tx in txs])
        self.hash = self.compute_hash()

    def header(self) -> str:
        return "|".join(
            [
                str(self.index),
                self.prev_hash,
                self.merkle_root,
                str(self.timestamp),
                str(self.difficulty),
                str(self.nonce),
            ]
        )

    def compute_hash(self) -> str:
        return crypto.double_sha256(self.header().encode("utf-8"))

    def valid_pow(self) -> bool:
        return self.hash.startswith("0" * self.difficulty)

    def mine(self, difficulty: int = None) -> int:
        """Incrementa o nonce ate o hash satisfazer a difficulty. Retorna tentativas."""
        target = self.difficulty if difficulty is None else difficulty
        prefix = "0" * target
        attempts = 0
        while not self.hash.startswith(prefix):
            self.nonce += 1
            self.hash = self.compute_hash()
            attempts += 1
        return attempts

    def to_dict(self) -> dict:
        return {
            "index": self.index,
            "timestamp": self.timestamp,
            "prev_hash": self.prev_hash,
            "merkle_root": self.merkle_root,
            "difficulty": self.difficulty,
            "nonce": self.nonce,
            "hash": self.hash,
            "txs": [tx.to_dict() for tx in self.txs],
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Block":
        txs = [Transaction.from_dict(tx) for tx in data["txs"]]
        block = cls(
            data["index"],
            data["timestamp"],
            data["prev_hash"],
            txs,
            data["difficulty"],
            data.get("nonce", 0),
        )
        if block.hash != data.get("hash"):
            raise ValueError("hash do bloco nao confere com o cabecalho")
        if block.merkle_root != data.get("merkle_root"):
            raise ValueError("raiz Merkle nao confere com as transacoes")
        return block
