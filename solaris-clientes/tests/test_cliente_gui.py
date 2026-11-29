# language: Python 3.9+, file: tests/test_cliente_gui.py — logica de dispositivo e recuperacao da GUI
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import cliente_gui as gui  # noqa: E402
from src.blockchain import Blockchain  # noqa: E402
from src.config import COIN_UNITS, GENESIS_PRIVATE_KEY  # noqa: E402
from src.market import Market  # noqa: E402
from src.wallet import Wallet  # noqa: E402


class TestClienteGUI(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patches = [
            patch.object(gui.config, "DATA_DIR", Path(self.tmp.name)),
            patch.object(gui.config, "USERS_FILE", Path(self.tmp.name) / "users.json"),
            patch.object(gui, "DEVICE_FILE", Path(self.tmp.name) / "device.json"),
        ]
        for item in self.patches:
            item.start()

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.tmp.cleanup()

    def test_dispositivo_cria_carteira_e_persiste(self):
        entry, device = gui.create_account()
        gui.save_device(device)
        self.assertEqual(gui.load_device(), device)
        self.assertEqual(gui.account_for(device)["address"], entry["address"])

    def test_troca_pix_direto_e_liquidacao_manual(self):
        chain = Blockchain(data_dir=Path(self.tmp.name) / "chain")
        treasury = Wallet(GENESIS_PRIVATE_KEY)
        market = Market(chain, treasury, Path(self.tmp.name) / "market.json")
        seller = Wallet("66" * 32)
        buyer = Wallet()
        market._transfer(treasury, seller.address, 20000 * COIN_UNITS)
        offer = market.create_offer(seller, "chave-pix", 20000)
        trade = market.accept_offer(offer["id"], buyer.address)
        self.assertTrue(trade["pix_code"].startswith("000201"))

        trade["taxa_paga"] = True
        market._save()
        concluida = market.settle_trade(trade["id"], seller)
        self.assertEqual(concluida["status"], "concluida")
        self.assertEqual(chain.balance(buyer.address), 20000 * COIN_UNITS)
        gross = concluida["gross_brl"]
        total = round(gross + market.fee(gross), 2)
        self.assertEqual(concluida["buyer_total_brl"], total)
        self.assertEqual(concluida["seller_net_brl"], gross)
        self.assertEqual(concluida["pix_payout"]["key"], "chave-pix")
        self.assertEqual(concluida["pix_payout"]["amount_brl"], gross)
        self.assertEqual(concluida["pix_payout"]["status"], "pago_direto")

    def test_senha_de_24_digitos_recupera_mesma_carteira(self):
        entry, device = gui.create_account()
        code = gui.generate_code(entry["account_id"])
        self.assertEqual(len(code), 24)
        self.assertTrue(code.isdigit())
        recovered, new_device = gui.bind_code(code)
        self.assertEqual(recovered["address"], entry["address"])
        self.assertNotEqual(new_device["device_id"], device["device_id"])
        self.assertEqual(len(recovered["devices"]), 2)
        with self.assertRaises(ValueError):
            gui.bind_code("0" * 24)


if __name__ == "__main__":
    unittest.main()
