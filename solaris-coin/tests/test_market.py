# language: Python 3.9+, file: tests/test_market.py — testes do mercado P2P e da taxa de 0,1%
import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.blockchain import Blockchain  # noqa: E402
from src.config import (  # noqa: E402
    COIN_UNITS,
    GENESIS_PRIVATE_KEY,
    MP_TOKEN_ENV,
    PRICE_INCREMENT_BRL,
    SLS_PRICE_BRL,
    TOTAL_SUPPLY,
)
from src.market import Market, MarketError, money  # noqa: E402
from src.wallet import Wallet  # noqa: E402


class TestMarket(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.chain = Blockchain(data_dir=self.tmp.name)
        self.treasury = Wallet(GENESIS_PRIVATE_KEY)
        self.market = Market(self.chain, self.treasury, Path(self.tmp.name) / "market.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_token_lido_do_ambiente_e_do_env(self):
        with patch.dict(os.environ, {MP_TOKEN_ENV: "APP_USR-123"}):
            self.assertEqual(self.market.token(), "APP_USR-123")
        with patch.dict(os.environ, {MP_TOKEN_ENV: ""}):
            env_file = Path(self.tmp.name) / ".env"
            env_file.write_text(f"{MP_TOKEN_ENV}=TEST-TOKEN\n", encoding="utf-8")
            self.assertEqual(self.market.token(), "TEST-TOKEN")

    def test_compra_sem_taxa_e_credita_sls(self):
        buyer = Wallet()
        with patch.dict(os.environ, {MP_TOKEN_ENV: ""}):
            order = self.market.create_purchase(buyer.address, 10, 5.0)
        self.assertEqual(order["gross_brl"], 50.0)
        self.assertEqual(order["fee_brl"], 0.0)
        self.assertEqual(order["total_brl"], 50.0)
        self.assertEqual(order["status"], "sem_token")

        confirmed = self.market.confirm_purchase(order["id"])
        self.assertEqual(confirmed["status"], "concluida")
        self.assertEqual(self.chain.balance(buyer.address), 10 * COIN_UNITS)
        self.assertEqual(
            sum(e["amount"] for e in self.chain.utxo_set().values()) >= TOTAL_SUPPLY, True
        )

    def test_oferta_p2p_com_taxa_e_pix(self):
        seller = Wallet("44" * 32)
        buyer = Wallet()
        self.market._transfer(self.treasury, seller.address, 20000 * COIN_UNITS)

        with patch.dict(os.environ, {MP_TOKEN_ENV: ""}):
            offer = self.market.create_offer(seller, "kai@example.com", 20000)
            trade = self.market.accept_offer(offer["id"], buyer.address)

        self.assertEqual(offer["status"], "reservada")
        self.assertEqual(offer["brl_per_sls"], self.market.current_price())
        gross = round(20000 * offer["brl_per_sls"], 2)
        self.assertEqual(trade["gross_brl"], gross)
        total = round(gross + self.market.fee(gross), 2)
        self.assertEqual(trade["buyer_total_brl"], total)
        self.assertEqual(trade["seller_net_brl"], gross)
        self.assertEqual(trade["pix_amount_brl"], gross)
        self.assertTrue(trade["pix_code"].startswith("000201"))

        trade["taxa_paga"] = True
        self.market._save()
        settled = self.market.settle_trade(trade["id"], seller)
        self.assertEqual(settled["status"], "concluida")
        self.assertEqual(self.chain.balance(buyer.address), 20000 * COIN_UNITS)
        self.assertEqual(settled["pix_payout"]["key"], "kai@example.com")
        self.assertEqual(settled["pix_payout"]["amount_brl"], gross)
        self.assertEqual(settled["pix_payout"]["status"], "pago_direto")

    def test_oferta_com_desconto(self):
        seller = Wallet("88" * 32)
        self.market._transfer(self.treasury, seller.address, 100 * COIN_UNITS)
        with patch.dict(os.environ, {MP_TOKEN_ENV: ""}):
            offer = self.market.create_offer(seller, "pix", 100, 0.00005)
            self.assertAlmostEqual(offer["brl_per_sls"], 0.00005)
            with self.assertRaises(MarketError):
                self.market.create_offer(seller, "pix", 100, 0.001)

    def test_liquidation_exige_vendedor_correto(self):
        seller = Wallet("55" * 32)
        self.market._transfer(self.treasury, seller.address, 100 * COIN_UNITS)
        with patch.dict(os.environ, {MP_TOKEN_ENV: ""}):
            offer = self.market.create_offer(seller, "chave-pix", 10)
            trade = self.market.accept_offer(offer["id"], Wallet().address)
        with self.assertRaises(Exception):
            self.market.settle_trade(trade["id"], Wallet())

    def test_cartao_token_e_pagamento(self):
        with patch.object(
            self.market,
            "_api",
            side_effect=[{"id": "tok-1"}, {"id": "pay-1", "status": "approved"}],
        ):
            token = self.market.create_card_token(
                "4111111111111111", 12, 2030, "123", "APRO", "12345678900"
            )
            payment = self.market.create_card_payment(
                1.0, "SLS", "purchase-1", token["id"], "visa", 1
            )
        self.assertEqual(token["id"], "tok-1")
        self.assertEqual(payment["id"], "pay-1")
        self.assertEqual(payment["status"], "approved")
        self.assertEqual(self.market.card_brand("5555444433331111"), "mastercard")
        self.assertEqual(self.market.card_brand("4111111111111111"), "visa")

    def test_qr_pix_gerado_na_compra_e_na_troca(self):
        pagamento = {
            "id": "pay-1",
            "point_of_interaction": {
                "transaction_data": {
                    "qr_code_base64": "aGVsbG8=",
                    "qr_code": "0002012658BRCODE",
                    "ticket_url": "https://www.mercadopago.com.br/pay/1",
                }
            },
        }
        buyer = Wallet()
        with patch.object(self.market, "create_pix_payment", return_value=pagamento):
            order = self.market.create_purchase(buyer.address, 10, 1.0)
        self.assertEqual(order["qr_code_base64"], "aGVsbG8=")
        self.assertEqual(order["pix_code"], "0002012658BRCODE")
        self.assertEqual(order["payment_id"], "pay-1")
        self.assertEqual(order["status"], "aguardando_pagamento")

        seller = Wallet("77" * 32)
        self.market._transfer(self.treasury, seller.address, 100 * COIN_UNITS)
        with patch.dict(os.environ, {MP_TOKEN_ENV: ""}):
            offer = self.market.create_offer(seller, "chave-pix", 10)
        trade = self.market.accept_offer(offer["id"], buyer.address)
        self.assertIsNone(trade["qr_code_base64"])
        self.assertTrue(trade["pix_code"].startswith("000201"))
        self.assertEqual(trade["status"], "pronto_para_pix")

    def test_preco_sobe_em_lote_horario(self):
        buyer = Wallet()
        self.market.state["price_hour"] = datetime.now().strftime("%Y-%m-%dT%H")
        self.market._save()
        with patch.dict(os.environ, {MP_TOKEN_ENV: ""}):
            self.market.create_purchase(buyer.address, 10, 5.0)
        self.assertEqual(self.market.state["pending_increments"], 1)
        self.assertEqual(self.market.current_price(), SLS_PRICE_BRL)
        self.market.state["price_hour"] = ""
        self.market.refresh_price()
        self.assertAlmostEqual(
            self.market.current_price(), SLS_PRICE_BRL + PRICE_INCREMENT_BRL
        )
        self.assertEqual(self.market.state["pending_increments"], 0)

    def test_isencao_abaixo_de_um_real(self):
        self.assertEqual(Market.fee(0.01), 0.0)
        self.assertEqual(Market.fee(0.99), 0.0)
        self.assertEqual(Market.fee(1.00), 0.01)

    def test_arredondamento(self):
        self.assertEqual(money(10.005), 10.01)
        self.assertEqual(money(199.999), 200.0)


if __name__ == "__main__":
    unittest.main()
