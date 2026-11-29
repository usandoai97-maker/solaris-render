# language: Python 3.9+, file: src/transaction.py — transacoes UTXO comassinatura ECDSA
"""Modelo de transacao: entradas (UTXOs) e saidas. Coinbase inclui recompensa de bloco."""
import json

from . import crypto


def canonical(obj: dict) -> bytes:
    """Serializacao deterministica para hash e assinatura."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")


class Transaction:
    def __init__(self, inputs: list, outputs: list):
        self.inputs = inputs
        self.outputs = outputs
        self.txid = crypto.double_sha256(canonical(self._unsigned()))

    def _unsigned(self) -> dict:
        """Conteudo sem assinaturas — base do txid e da mensagem assinada."""
        return {
            "inputs": [
                {k: v for k, v in tx_in.items() if k != "signature"}
                for tx_in in self.inputs
            ],
            "outputs": self.outputs,
        }

    def core_bytes(self) -> bytes:
        """Dados assinados: todas as entradas sem assinatura + saidas."""
        return canonical(self._unsigned())

    def is_coinbase(self) -> bool:
        return bool(self.inputs) and self.inputs[0].get("prev_txid") == "0" * 64

    def to_dict(self, include_txid: bool = True) -> dict:
        data = {"inputs": self.inputs, "outputs": self.outputs}
        if include_txid:
            data["txid"] = self.txid
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "Transaction":
        tx = cls(data["inputs"], data["outputs"])
        if data.get("txid") and data["txid"] != tx.txid:
            raise ValueError("txid nao confere com o conteudo da transacao")
        return tx

    @classmethod
    def coinbase(cls, address: str, public_key_hex: str, reward: int, height: int):
        """Primeira transacao de cada bloco; 'height' garante txid unico."""
        return cls(
            [
                {
                    "prev_txid": "0" * 64,
                    "prev_index": 0xFFFFFFFF,
                    "pubkey": public_key_hex,
                    "height": height,
                    "signature": f"coinbase-{height}",
                }
            ],
            [{"address": address, "amount": reward}],
        )
