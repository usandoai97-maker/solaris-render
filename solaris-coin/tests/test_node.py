# language: Python 3.9+, file: tests/test_node.py — teste HTTP do no Solaris Coin
import json
import sys
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.blockchain import Blockchain, block_subsidy  # noqa: E402
from src.config import COIN_UNITS, GENESIS_PRIVATE_KEY, TOTAL_SUPPLY  # noqa: E402
from src.market import Market  # noqa: E402
from src.node import NodeHandler  # noqa: E402
from src.transaction import Transaction  # noqa: E402
from src.wallet import Wallet  # noqa: E402


class TestNode(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.chain = Blockchain(data_dir=self.tmp.name)
        self.wallet = Wallet(GENESIS_PRIVATE_KEY)
        self.market = Market(self.chain, self.wallet, Path(self.tmp.name) / "market.json")
        NodeHandler.chain = self.chain
        NodeHandler.wallet = self.wallet
        NodeHandler.market = self.market
        NodeHandler.lock = threading.Lock()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), NodeHandler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.tmp.cleanup()

    def get(self, path):
        with urllib.request.urlopen(self.base + path, timeout=5) as response:
            return json.load(response)

    def post(self, path, payload):
        request = urllib.request.Request(
            self.base + path,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=5) as response:
            return json.load(response)

    def test_info_balance_wallet_and_market(self):
        info = self.get("/info")
        self.assertEqual(info["height"], 0)
        self.assertEqual(info["total_supply"], TOTAL_SUPPLY)
        balance = self.get("/balance/" + self.wallet.address)
        self.assertEqual(balance["balance"], TOTAL_SUPPLY)
        self.assertEqual(self.get("/wallet")["address"], self.wallet.address)
        self.assertEqual(self.get("/market"), {"orders": [], "offers": [], "trades": []})

    def test_tx_confirmed_with_weekly_release(self):
        destination = Wallet()
        utxo = self.chain.spendable(self.wallet.address)[0]
        outputs = [
            {"address": destination.address, "amount": 5 * COIN_UNITS},
            {"address": self.wallet.address, "amount": utxo["amount"] - 5 * COIN_UNITS},
        ]
        tx = Transaction(
            [
                {
                    "prev_txid": utxo["txid"],
                    "prev_index": utxo["index"],
                    "pubkey": self.wallet.public_key_hex,
                }
            ],
            outputs,
        )
        signature = self.wallet.sign(tx.core_bytes())
        for tx_in in tx.inputs:
            tx_in["signature"] = signature

        response = self.post("/tx", tx.to_dict())
        self.assertEqual(response["status"], "confirmada")
        self.assertEqual(response["block"], 1)
        self.assertEqual(self.get("/info")["height"], 1)
        self.assertEqual(self.get("/balance/" + destination.address)["balance"], 5 * COIN_UNITS)
        block = self.chain.chain[1]
        emission = block_subsidy(self.chain.chain[0], block.timestamp)
        self.assertEqual(
            sum(e["amount"] for e in self.chain.utxo_set().values()), TOTAL_SUPPLY + emission
        )
        self.assertEqual(len(self.get("/chain")["blocks"]), 2)

    def test_market_offer_via_http(self):
        response = self.post(
            "/market/offer",
            {
                "pix_key": "kai@example.com",
                "amount": 100,
            },
        )
        self.assertEqual(response["status"], "aberta")
        self.assertEqual(response["pix_key"], "kai@example.com")
        self.assertEqual(len(self.get("/market")["offers"]), 1)

    def test_chain_sync(self):
        payload = {"blocks": [b.to_dict() for b in self.chain.chain]}
        self.assertFalse(self.post("/chain", payload)["adopted"])


if __name__ == "__main__":
    unittest.main()
