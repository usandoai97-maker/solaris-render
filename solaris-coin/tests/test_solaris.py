# language: Python 3.9+, file: tests/test_solaris.py — testes da Solaris Coin (unittest, sem deps)
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src import crypto  # noqa: E402
from src.block import Block  # noqa: E402
from src.blockchain import Blockchain, block_subsidy, week_key  # noqa: E402
from src.config import (  # noqa: E402
    COIN_UNITS,
    GENESIS_PRIVATE_KEY,
    MIN_FEE,
    TOTAL_SUPPLY,
    WEEKLY_MAX_COINS,
    WEEKLY_MIN_COINS,
)
from src.transaction import Transaction  # noqa: E402
from src.wallet import Wallet, pubkey_to_address  # noqa: E402


def signed_tx(wallet, inputs, outputs):
    tx = Transaction(inputs, outputs)
    sig = wallet.sign(tx.core_bytes())
    for tx_in in tx.inputs:
        tx_in["signature"] = sig
    return Transaction.from_dict(tx.to_dict())


class TestWallet(unittest.TestCase):
    def test_address_deterministic_and_signature_valid(self):
        wallet = Wallet("22" * 32)
        self.assertEqual(wallet.address, Wallet("22" * 32).address)
        self.assertEqual(pubkey_to_address(wallet.public_key_bytes), wallet.address)
        message = b"teste solaris"
        sig = wallet.sign(message)
        self.assertTrue(Wallet.verify(message, sig, wallet.public_key_hex))
        self.assertFalse(Wallet.verify(b"outro", sig, wallet.public_key_hex))

    def test_tampered_message_fails(self):
        wallet = Wallet("33" * 32)
        sig = wallet.sign(b"original")
        self.assertFalse(Wallet.verify(b"alterado", sig, wallet.public_key_hex))

    def test_base58_and_merkle(self):
        self.assertEqual(crypto.merkle_root([]), "0" * 64)
        self.assertEqual(crypto.merkle_root(["ab"]), "ab")
        self.assertTrue(crypto.base58_encode(b"\x00\x01"))


class TestChain(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.chain = Blockchain(data_dir=self.tmp.name)
        self.genesis_wallet = Wallet(GENESIS_PRIVATE_KEY)

    def tearDown(self):
        self.tmp.cleanup()

    def test_genesis_is_valid_and_deterministic(self):
        self.assertEqual(len(self.chain.chain), 1)
        genesis = self.chain.chain[0]
        self.assertTrue(genesis.valid_pow())
        self.assertEqual(genesis.prev_hash, "0" * 64)
        self.assertEqual(genesis.hash, Blockchain(data_dir=self.tmp.name).chain[0].hash)
        self.assertEqual(self.chain.balance(self.genesis_wallet.address), TOTAL_SUPPLY)
        self.assertEqual(self.chain.info()["total_supply"], TOTAL_SUPPLY)

    def test_mine_releases_weekly_coins(self):
        block, attempts = self.chain.mine_block(self.genesis_wallet)
        self.assertGreaterEqual(attempts, 0)
        self.assertEqual(block.index, 1)
        self.assertTrue(block.valid_pow())
        self.assertEqual(len(self.chain.chain), 2)
        emission = block_subsidy(self.chain.chain[0], block.timestamp)
        self.assertGreaterEqual(emission, WEEKLY_MIN_COINS * COIN_UNITS)
        self.assertLessEqual(emission, WEEKLY_MAX_COINS * COIN_UNITS)
        self.assertEqual(block.txs[0].outputs[0]["amount"], emission)
        self.assertEqual(self.chain.balance(self.genesis_wallet.address), TOTAL_SUPPLY + emission)
        self.assertEqual(
            sum(e["amount"] for e in self.chain.utxo_set().values()), TOTAL_SUPPLY + emission
        )
        self.assertTrue(self.chain.validate_chain(self.chain.chain))
        self.assertTrue(week_key(block.timestamp))

    def test_second_block_in_same_week_does_not_emit(self):
        first, _ = self.chain.mine_block(self.genesis_wallet)
        self.assertGreater(first.txs[0].outputs[0]["amount"], 0)
        second, _ = self.chain.mine_block(self.genesis_wallet)
        self.assertEqual(second.txs[0].outputs[0]["amount"], 0)
        self.assertEqual(week_key(first.timestamp), week_key(second.timestamp))

    def test_transfer_and_balances(self):
        destination = Wallet()
        utxo = self.chain.spendable(self.genesis_wallet.address)[0]
        tx = signed_tx(
            self.genesis_wallet,
            [
                {
                    "prev_txid": utxo["txid"],
                    "prev_index": utxo["index"],
                    "pubkey": self.genesis_wallet.public_key_hex,
                }
            ],
            [{"address": destination.address, "amount": 10 * COIN_UNITS}],
        )
        original_txid = tx.txid
        self.chain.submit_transaction(tx)
        self.assertEqual(self.chain.mempool[0].txid, original_txid)
        block, _ = self.chain.mine_block(self.genesis_wallet)
        emission = block_subsidy(self.chain.chain[0], block.timestamp)

        self.assertEqual(self.chain.balance(destination.address), 10 * COIN_UNITS)
        # A taxa volta ao minerador; a unica emissao e o release semanal.
        self.assertEqual(
            self.chain.balance(self.genesis_wallet.address),
            TOTAL_SUPPLY - 10 * COIN_UNITS + emission,
        )
        self.assertEqual(
            sum(e["amount"] for e in self.chain.utxo_set().values()),
            TOTAL_SUPPLY + emission,
        )
        self.assertTrue(self.chain.validate_chain(self.chain.chain))

    def test_double_spend_rejected(self):
        destination = Wallet()
        utxo = self.chain.spendable(self.genesis_wallet.address)[0]
        tx = signed_tx(
            self.genesis_wallet,
            [
                {
                    "prev_txid": utxo["txid"],
                    "prev_index": utxo["index"],
                    "pubkey": self.genesis_wallet.public_key_hex,
                }
            ],
            [{"address": destination.address, "amount": 5 * COIN_UNITS}],
        )
        self.chain.submit_transaction(tx)
        duplicate = signed_tx(
            self.genesis_wallet,
            [
                {
                    "prev_txid": utxo["txid"],
                    "prev_index": utxo["index"],
                    "pubkey": self.genesis_wallet.public_key_hex,
                }
            ],
            [{"address": destination.address, "amount": 6 * COIN_UNITS}],
        )
        with self.assertRaises(ValueError):
            self.chain.submit_transaction(duplicate)

    def test_invalid_signature_rejected(self):
        destination = Wallet()
        utxo = self.chain.spendable(self.genesis_wallet.address)[0]
        tx = signed_tx(
            self.genesis_wallet,
            [
                {
                    "prev_txid": utxo["txid"],
                    "prev_index": utxo["index"],
                    "pubkey": self.genesis_wallet.public_key_hex,
                }
            ],
            [{"address": destination.address, "amount": 5 * COIN_UNITS}],
        )
        tx.inputs[0]["signature"] = "00" * 64
        with self.assertRaises(ValueError):
            self.chain.submit_transaction(tx)

    def test_tampered_block_rejected(self):
        destination = Wallet()
        utxo = self.chain.spendable(self.genesis_wallet.address)[0]
        tx = signed_tx(
            self.genesis_wallet,
            [
                {
                    "prev_txid": utxo["txid"],
                    "prev_index": utxo["index"],
                    "pubkey": self.genesis_wallet.public_key_hex,
                }
            ],
            [{"address": destination.address, "amount": 5 * COIN_UNITS}],
        )
        self.chain.submit_transaction(tx)
        self.chain.mine_block(self.genesis_wallet)

        tampered = Block.from_dict(self.chain.chain[1].to_dict())
        tampered.txs[1].outputs[0]["amount"] = 9 * COIN_UNITS
        tampered.merkle_root = crypto.merkle_root([t.txid for t in tampered.txs])
        tampered.hash = tampered.compute_hash()
        with self.assertRaises(ValueError):
            self.chain.validate_chain([self.chain.chain[0], tampered])

    def test_persistence(self):
        self.chain.mine_block(self.genesis_wallet)
        reloaded = Blockchain(data_dir=self.tmp.name)
        self.assertEqual(len(reloaded.chain), 2)
        self.assertEqual(reloaded.chain[1].hash, self.chain.chain[1].hash)
        self.assertEqual(
            reloaded.balance(self.genesis_wallet.address),
            self.chain.balance(self.genesis_wallet.address),
        )


if __name__ == "__main__":
    unittest.main()
