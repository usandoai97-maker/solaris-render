# language: Python 3.9+, file: src/blockchain.py — cadeia, validacao UTXO, minercao e persistencia
"""A cadeia Solaris Coin: genesis, prova de trabalho, UTXO e persistencia em JSON."""
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from . import crypto
from .block import Block
from .config import (
    CHAIN_FILE,
    DATA_DIR,
    DIFFICULTY,
    GENESIS_PRIVATE_KEY,
    GENESIS_REWARD,
    GENESIS_TIMESTAMP,
    HALVING_INTERVAL,
    INITIAL_SUBSIDY,
    TOTAL_SUPPLY,
    WEEKLY_MAX_COINS,
    WEEKLY_MIN_COINS,
)
from .transaction import Transaction
from .wallet import Wallet, pubkey_to_address


def week_key(timestamp: int) -> str:
    """Chave da semana ISO (ex.: 2026-W48) de um timestamp Unix."""
    iso = datetime.fromtimestamp(timestamp, tz=timezone.utc).isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def weekly_release(week: str, prev_hash: str) -> int:
    """QuantidadeSorteada da semana, em sats. Deterministica para todos os nos."""
    digest = crypto.sha256_hex(f"{week}|{prev_hash}".encode("utf-8"))
    span = WEEKLY_MAX_COINS - WEEKLY_MIN_COINS + 1
    return (WEEKLY_MIN_COINS + (int(digest[:12], 16) % span)) * 100_000_000


def block_subsidy(prev_block, timestamp: int) -> int:
    """So emite no primeiro bloco de uma semana nova; nos demais, zero."""
    if prev_block is None:
        return 0
    if week_key(timestamp) == week_key(prev_block.timestamp):
        return 0
    return weekly_release(week_key(timestamp), prev_block.hash)


class Blockchain:
    def __init__(self, data_dir=None, difficulty=None):
        self.difficulty = DIFFICULTY if difficulty is None else int(difficulty)
        self.data_dir = Path(data_dir) if data_dir else DATA_DIR
        self.chain_file = self.data_dir / "chain.json"
        self.chain = []
        self.mempool = []
        self._load_or_create()

    # ---------- genesis e estado ----------

    def _genesis(self) -> Block:
        wallet = Wallet(GENESIS_PRIVATE_KEY)
        coinbase = Transaction.coinbase(
            wallet.address, wallet.public_key_hex, GENESIS_REWARD, 0
        )
        block = Block(0, GENESIS_TIMESTAMP, "0" * 64, [coinbase], self.difficulty)
        block.mine(self.difficulty)
        return block

    def utxo_set(self) -> dict:
        """Reconstrói o conjunto de saidas nao gastas a partir da cadeia."""
        utxo = {}
        for block in self.chain:
            for tx in block.txs:
                if not tx.is_coinbase():
                    for tx_in in tx.inputs:
                        utxo.pop(f"{tx_in['prev_txid']}:{tx_in['prev_index']}", None)
                for index, out in enumerate(tx.outputs):
                    utxo[f"{tx.txid}:{index}"] = {
                        "address": out["address"],
                        "amount": out["amount"],
                        "txid": tx.txid,
                        "index": index,
                    }
        return utxo

    @staticmethod
    def _add_outputs(utxo: dict, tx: Transaction) -> None:
        for index, out in enumerate(tx.outputs):
            utxo[f"{tx.txid}:{index}"] = {
                "address": out["address"],
                "amount": out["amount"],
                "txid": tx.txid,
                "index": index,
            }

    # ---------- validacao ----------

    def validate_transaction(self, tx: Transaction, utxo: dict, spent: set, height: int) -> int:
        """Valida uma transacao comum e retorna a taxa. Mutacao utxo/spent apenas no sucesso."""
        if tx.is_coinbase():
            raise ValueError("coinbase so e valida dentro de um bloco")
        if not tx.inputs or not tx.outputs:
            raise ValueError("transacao sem entradas ou saidas")
        if any(out["amount"] <= 0 for out in tx.outputs):
            raise ValueError("valor de saida deve ser positivo")

        total_in = 0
        for tx_in in tx.inputs:
            key = f"{tx_in['prev_txid']}:{tx_in['prev_index']}"
            if key in spent:
                raise ValueError("duplo gasto detectado")
            entry = utxo.get(key)
            if entry is None:
                raise ValueError("UTXO inexistente ou ja gasto: " + key)
            try:
                pubkey = bytes.fromhex(tx_in["pubkey"])
            except (ValueError, TypeError, KeyError):
                raise ValueError("chave publica invalida na entrada")
            if pubkey_to_address(pubkey) != entry["address"]:
                raise ValueError("chave publica nao corresponde ao dono do UTXO")
            if not Wallet.verify(tx.core_bytes(), tx_in.get("signature", ""), tx_in["pubkey"]):
                raise ValueError("assinatura invalida")
            total_in += entry["amount"]

        total_out = sum(out["amount"] for out in tx.outputs)
        fee = total_in - total_out
        if fee < 0:
            raise ValueError("saidas superam entradas")

        for tx_in in tx.inputs:
            key = f"{tx_in['prev_txid']}:{tx_in['prev_index']}"
            spent.add(key)
            utxo.pop(key, None)
        self._add_outputs(utxo, tx)
        return fee

    def validate_block(self, block: Block, prev_block: Block, utxo: dict, height: int) -> None:
        """Valida um bloco contra o estado atual; muta utxo no sucesso."""
        if block.index != height:
            raise ValueError("indice de bloco incorreto")
        if prev_block is not None and block.prev_hash != prev_block.hash:
            raise ValueError("hash anterior incorreto")
        if block.difficulty != self.difficulty:
            raise ValueError("difficulty diferente da rede")
        if not block.valid_pow():
            raise ValueError("prova de trabalho invalida")
        expected_merkle = crypto.merkle_root([tx.txid for tx in block.txs])
        if block.merkle_root != expected_merkle:
            raise ValueError("raiz Merkle incorreta")
        if not block.txs or not block.txs[0].is_coinbase():
            raise ValueError("bloco sem coinbase na primeira posicao")
        if sum(1 for tx in block.txs if tx.is_coinbase()) != 1:
            raise ValueError("bloco com mais de uma coinbase")
        if prev_block is not None and block.timestamp < prev_block.timestamp:
            raise ValueError("timestamp menor que o bloco anterior")

        local_utxo = dict(utxo)
        spent = set()
        seen = set()
        fees = 0

        for tx in block.txs[1:]:
            if tx.is_coinbase():
                raise ValueError("coinbase fora da primeira posicao")
            if tx.txid in seen:
                raise ValueError("transacao duplicada no bloco")
            seen.add(tx.txid)
            fees += self.validate_transaction(tx, local_utxo, spent, height)

        coinbase = block.txs[0]
        if coinbase.txid in seen:
            raise ValueError("txid da coinbase duplicado")
        coinbase_in = coinbase.inputs[0]
        if coinbase_in.get("prev_index") != 0xFFFFFFFF:
            raise ValueError("entrada da coinbase invalida")
        if coinbase_in.get("height") != height:
            raise ValueError("altura da coinbase invalida")
        if len(coinbase.outputs) != 1:
            raise ValueError("coinbase deve ter uma saida")
        reward = coinbase.outputs[0]["amount"]
        if block.timestamp > int(time.time()) + 300:
            raise ValueError("timestamp no futuro")
        allowed = block_subsidy(prev_block, block.timestamp) + fees
        if reward < 0 or reward > allowed:
            raise ValueError("recompensa da coinbase acima do permitido")
        try:
            miner_pubkey = bytes.fromhex(coinbase_in["pubkey"])
        except (ValueError, TypeError, KeyError):
            raise ValueError("chave publica da coinbase invalida")
        if pubkey_to_address(miner_pubkey) != coinbase.outputs[0]["address"]:
            raise ValueError("coinbase nao paga o endereco do minerador")

        self._add_outputs(local_utxo, coinbase)
        utxo.clear()
        utxo.update(local_utxo)

    def validate_chain(self, blocks: list) -> bool:
        if not blocks:
            raise ValueError("cadeia vazia")
        genesis = self._genesis()
        if blocks[0].hash != genesis.hash:
            raise ValueError("genesis diferente do esperado — cadeia rejeitada")
        utxo = {}
        for tx in genesis.txs:
            self._add_outputs(utxo, tx)
        for height in range(1, len(blocks)):
            self.validate_block(blocks[height], blocks[height - 1], utxo, height)
        return True

    def sync(self, blocks: list) -> bool:
        """Aceita uma cadeia maior e valida antes de adotar."""
        self.validate_chain(blocks)
        if len(blocks) <= len(self.chain):
            return False
        known = {tx.txid for block in blocks for tx in block.txs}
        self.chain = blocks
        self.mempool = [tx for tx in self.mempool if tx.txid not in known]
        self.save()
        return True

    # ---------- operacoes ----------

    def submit_transaction(self, tx: Transaction) -> None:
        known = {t.txid for t in self.mempool}
        known |= {tx_.txid for block in self.chain for tx_ in block.txs}
        if tx.txid in known:
            raise ValueError("transacao ja conhecida")
        reserved = {
            f"{tx_in['prev_txid']}:{tx_in['prev_index']}"
            for mem_tx in self.mempool
            if not mem_tx.is_coinbase()
            for tx_in in mem_tx.inputs
        }
        for tx_in in tx.inputs:
            key = f"{tx_in['prev_txid']}:{tx_in['prev_index']}"
            if key in reserved:
                raise ValueError("duplo gasto: UTXO ja reservada no mempool")
        self.validate_transaction(tx, self.utxo_set(), set(), len(self.chain))
        self.mempool.append(tx)
        self.save()

    def mine_block(self, wallet: Wallet):
        height = len(self.chain)
        utxo = self.utxo_set()
        spent = set()
        fees = 0
        chosen = []
        for tx in list(self.mempool):
            try:
                fee = self.validate_transaction(tx, dict(utxo), spent, height)
            except ValueError:
                continue
            chosen.append(tx)
            fees += fee

        timestamp = int(time.time())
        reward = block_subsidy(self.chain[-1], timestamp) + fees
        coinbase = Transaction.coinbase(
            wallet.address, wallet.public_key_hex, reward, height
        )
        block = Block(
            height,
            timestamp,
            self.chain[-1].hash,
            [coinbase] + chosen,
            self.difficulty,
        )
        attempts = block.mine()
        self.add_block(block)
        return block, attempts

    def add_block(self, block: Block) -> None:
        self.validate_block(block, self.chain[-1], self.utxo_set(), len(self.chain))
        self.chain.append(block)
        mined = {tx.txid for tx in block.txs}
        self.mempool = [tx for tx in self.mempool if tx.txid not in mined]
        self.save()

    def balance(self, address: str) -> int:
        return sum(
            entry["amount"]
            for entry in self.utxo_set().values()
            if entry["address"] == address
        )

    def spendable(self, address: str) -> list:
        return [entry for entry in self.utxo_set().values() if entry["address"] == address]

    def info(self) -> dict:
        return {
            "coin": "Solaris Coin",
            "ticker": "SLS",
            "version": "0.1.0",
            "height": len(self.chain) - 1,
            "difficulty": self.difficulty,
            "mempool": len(self.mempool),
            "tip": self.chain[-1].hash,
            "total_supply": sum(e["amount"] for e in self.utxo_set().values()),
            "genesis_supply": TOTAL_SUPPLY,
            "week": week_key(int(time.time())),
            "next_release": weekly_release(
                week_key(int(time.time())), self.chain[-1].hash
            ),
        }

    # ---------- persistencia ----------

    def save(self) -> None:
        payload = {
            "difficulty": self.difficulty,
            "chain": [block.to_dict() for block in self.chain],
            "mempool": [tx.to_dict() for tx in self.mempool],
        }
        self.data_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.chain_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        tmp.replace(self.chain_file)

    def _load_or_create(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        if not self.chain_file.exists():
            self.chain = [self._genesis()]
            self.save()
            return
        payload = json.loads(self.chain_file.read_text(encoding="utf-8"))
        blocks = [Block.from_dict(item) for item in payload["chain"]]
        self.validate_chain(blocks)
        self.chain = blocks
        self.difficulty = payload.get("difficulty", self.difficulty)

        utxo = self.utxo_set()
        spent = set()
        valid = []
        for tx in (Transaction.from_dict(item) for item in payload.get("mempool", [])):
            try:
                self.validate_transaction(tx, dict(utxo), spent, len(self.chain))
            except ValueError:
                continue
            valid.append(tx)
        self.mempool = valid
        self.save()

    def reset(self) -> None:
        """Apaga chain.json e a carteira local. Chamada explicitamente pela CLI."""
        self.chain_file.unlink(missing_ok=True)
        self.chain = [self._genesis()]
        self.mempool = []
        self.save()
