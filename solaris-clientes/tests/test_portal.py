# language: Python 3.9+, file: tests/test_portal.py — testes do portal por dispositivo
import http.cookiejar
import json
import os
import re
import sys
import tempfile
import threading
import unittest
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import config  # noqa: E402
import server as portal  # noqa: E402

from src.blockchain import Blockchain  # noqa: E402
from src.config import COIN_UNITS, GENESIS_PRIVATE_KEY  # noqa: E402
from src.market import Market  # noqa: E402


class TestPortal(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.chain = Blockchain(data_dir=Path(self.tmp.name) / "chain")
        from src.wallet import Wallet as WalletClass
        self.treasury = WalletClass(GENESIS_PRIVATE_KEY)
        self.market = Market(self.chain, self.treasury, Path(self.tmp.name) / "market.json")
        self.patches = [
            patch.object(portal, "chain", self.chain),
            patch.object(portal, "market", self.market),
            patch.object(portal, "treasury", self.treasury),
            patch.object(config, "USERS_FILE", Path(self.tmp.name) / "users.json"),
            patch.object(config, "DATA_DIR", Path(self.tmp.name)),
        ]
        for item in self.patches:
            item.start()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), portal.Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.opener = self._opener()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        for item in reversed(self.patches):
            item.stop()
        self.tmp.cleanup()

    def _opener(self):
        jar = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
        opener.jar = jar
        return opener

    def post_json(self, path, payload, opener=None):
        client = opener or self.opener
        request = urllib.request.Request(
            self.base + path,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with client.open(request, timeout=5) as response:
            return response.status, json.loads(response.read().decode("utf-8"))

    def get(self, path, opener=None):
        with (opener or self.opener).open(self.base + path, timeout=5) as response:
            return response.status, response.read().decode("utf-8")

    def post(self, path, fields, opener=None):
        client = opener or self.opener
        csrf = next((c.value for c in client.jar if c.name == "sls_csrf"), "")
        payload = dict(fields)
        payload["csrf"] = csrf
        data = urllib.parse.urlencode(payload).encode("utf-8")
        with client.open(self.base + path, data=data, timeout=5) as response:
            return response.status, response.read().decode("utf-8")

    def test_dispositivo_cria_carteira(self):
        status, body = self.get("/entrar")
        self.assertEqual(status, 200)
        self.assertIn("Entrar neste dispositivo", body)
        status, body = self.get("/auth/device")
        self.assertEqual(status, 200)
        self.assertIn("Saldo:", body)
        self.assertIn("Dispositivo", body)
        users = portal.load_users()
        self.assertEqual(len(users["accounts"]), 1)
        entry = next(iter(users["accounts"].values()))
        self.assertTrue(entry["address"])

    def test_recuperacao_por_senha_de_24_digitos(self):
        self.get("/auth/device")
        entry = next(iter(portal.load_users()["accounts"].values()))

        _, body = self.post("/recovery/generate", {})
        codes = re.findall(r"\b\d{24}\b", body)
        self.assertEqual(len(codes), 1)
        code = codes[0]

        outro = self._opener()
        self.get("/", opener=outro)
        _, body = self.post("/recovery/login", {"code": code}, opener=outro)
        self.assertIn(entry["address"], body)
        users = portal.load_users()
        self.assertEqual(len(users["accounts"]), 1)
        self.assertEqual(len(next(iter(users["accounts"].values()))["devices"]), 2)

        errado = self._opener()
        self.get("/", opener=errado)
        with self.assertRaises(Exception):
            self.post("/recovery/login", {"code": "0" * 24}, opener=errado)

    def test_compra_usa_preco_atual_e_acumula_aumento(self):
        _, painel = self.get("/auth/device")
        self.assertIn("Preco: R$ 0,0001 por SLS", painel)
        with patch.dict(os.environ, {"MERCADO_LIVRE_TOKEN": ""}):
            _, body = self.post("/buy", {"amount": "1000"})
        self.assertIn("Sem QR de pagamento", body)
        order = self.market.orders()[0]
        self.assertEqual(order["brl_per_sls"], 0.0001)
        self.assertEqual(order["fee_brl"], 0.0)
        self.assertEqual(order["gross_brl"], 0.1)
        self.assertEqual(self.market.state["pending_increments"], 1)
        self.assertEqual(self.market.current_price(), 0.0001)

    def test_compra_de_um_centavo_sem_cobranca(self):
        self.get("/auth/device")
        with patch.dict(os.environ, {"MERCADO_LIVRE_TOKEN": ""}):
            self.post("/buy", {"amount": "100"})
        order = self.market.orders()[0]
        self.assertEqual(order["gross_brl"], 0.01)
        self.assertEqual(order["fee_brl"], 0.0)
        self.assertEqual(order["total_brl"], 0.01)

    def test_compra_minima_de_100_sls(self):
        self.get("/auth/device")
        with patch.dict(os.environ, {"MERCADO_LIVRE_TOKEN": ""}):
            with self.assertRaises(Exception):
                self.post("/buy", {"amount": "9"})
        self.assertEqual(self.market.orders(), [])

    def test_minimo_cai_apos_aumento_de_preco(self):
        self.get("/auth/device")
        with patch.dict(os.environ, {"MERCADO_LIVRE_TOKEN": ""}):
            with self.assertRaises(Exception):
                self.post("/buy", {"amount": "50"})
            self.post("/buy", {"amount": "100"})
        self.market.state["price_hour"] = ""
        self.market.refresh_price()
        self.assertAlmostEqual(self.market.current_price(), 0.0002)
        with patch.dict(os.environ, {"MERCADO_LIVRE_TOKEN": ""}):
            self.post("/buy", {"amount": "50"})
        self.assertEqual(len(self.market.orders()), 2)

    def test_qr_code_gerado_para_pedido(self):
        self.get("/auth/device")
        with patch.dict(os.environ, {"MERCADO_LIVRE_TOKEN": ""}):
            self.post("/buy", {"amount": "1000"})
        order = self.market.orders()[0]
        order["checkout_url"] = "https://www.mercadopago.com.br/checkout/v1/redirect?pref_id=123"
        self.market._save()
        _, body = self.post("/qr", {"order_id": order["id"]})
        self.assertIn("data:image/svg+xml;base64", body)
        self.assertIn("QR code do pagamento", body)

    def test_webhook_liquida_troca_aprovada(self):
        self.get("/auth/device")
        entry = next(iter(portal.load_users()["accounts"].values()))
        self.market._transfer(self.treasury, entry["address"], 20000 * COIN_UNITS)
        self.post("/offer", {"pix_key": "kai@example.com", "amount": "20000"})
        offer = next(o for o in self.market.offers() if o["status"] == "aberta")
        self.post("/accept", {"offer_id": offer["id"]})
        trade = self.market.trades()[0]

        with patch.object(
            self.market,
            "payment_status",
            return_value={"status": "approved", "external_reference": trade["id"]},
        ):
            status, resposta = self.post_json(
                "/webhook/mercadopago", {"id": "pay-1"}
            )

        self.assertEqual(status, 200)
        self.assertEqual(resposta["status"], "ignored")
        self.assertNotEqual(self.market.trades()[0]["status"], "concluida")

    def test_chat_privado_entre_comprador_e_vendedor(self):
        self.get("/auth/device")
        entry = next(iter(portal.load_users()["accounts"].values()))
        self.market._transfer(self.treasury, entry["address"], 20000 * COIN_UNITS)
        self.post("/offer", {"pix_key": "kai@example.com", "amount": "20000"})
        offer = next(o for o in self.market.offers() if o["status"] == "aberta")
        self.post("/accept", {"offer_id": offer["id"]})
        trade = self.market.trades()[0]

        status, body = self.get(f"/chat/{trade['id']}")
        self.assertEqual(status, 200)
        self.assertIn("Chat da troca", body)

        self.post(f"/chat/{trade['id']}", {"message": "pagamento enviado"})
        _, body = self.get(f"/chat/{trade['id']}")
        self.assertIn("pagamento enviado", body)

        outsider = self._opener()
        self.get("/auth/device", opener=outsider)
        with self.assertRaises(Exception):
            self.get(f"/chat/{trade['id']}", opener=outsider)

    def test_webhook_marca_taxa_paga(self):
        self.get("/auth/device")
        entry = next(iter(portal.load_users()["accounts"].values()))
        self.market._transfer(self.treasury, entry["address"], 20000 * COIN_UNITS)
        self.post("/offer", {"pix_key": "kai@example.com", "amount": "20000"})
        offer = next(o for o in self.market.offers() if o["status"] == "aberta")
        self.post("/accept", {"offer_id": offer["id"]})
        trade = self.market.trades()[0]
        self.assertFalse(trade["taxa_paga"])

        with patch.object(
            self.market,
            "payment_status",
            return_value={
                "status": "approved",
                "external_reference": "fee-" + trade["id"],
            },
        ):
            status, resposta = self.post_json(
                "/webhook/mercadopago", {"id": "pay-taxa"}
            )

        self.assertEqual(status, 200)
        self.assertEqual(resposta["tipo"], "taxa")
        self.assertTrue(self.market.trades()[0]["taxa_paga"])
        self.assertEqual(self.market.trades()[0]["status"], "pronto_para_pix")

    def test_ciclo_de_oferta_compra_e_liquidacao(self):
        self.get("/auth/device")
        entry = next(iter(portal.load_users()["accounts"].values()))
        self.market._transfer(self.treasury, entry["address"], 20000 * COIN_UNITS)

        _, body = self.post(
            "/offer",
            {"pix_key": "kai@example.com", "amount": "20000"},
        )
        self.assertIn("Oferta", body)
        offer = next(o for o in self.market.offers() if o["status"] == "aberta")
        self.assertEqual(offer["brl_per_sls"], self.market.current_price())

        _, body = self.post("/accept", {"offer_id": offer["id"]})
        self.assertIn("Troca", body)
        trade = self.market.trades()[0]
        gross = trade["gross_brl"]
        total = round(gross + self.market.fee(gross), 2)
        self.assertEqual(trade["buyer_total_brl"], total)
        self.assertEqual(trade["seller_net_brl"], gross)
        self.assertEqual(trade["pix_amount_brl"], gross)
        self.assertTrue(trade["pix_code"].startswith("000201"))

        trade["taxa_paga"] = True
        self.market._save()
        _, body = self.post(
            "/settle",
            {"trade_id": trade["id"], "confirm_amount": f"{gross:.2f}"},
        )
        self.assertIn("concluida", body)
        self.assertEqual(
            self.chain.balance(portal.wallet_of(entry).address),
            20000 * COIN_UNITS,
        )
        self.assertEqual(self.market.trades()[0]["pix_payout"]["key"], "kai@example.com")
        self.assertEqual(
            self.market.trades()[0]["pix_payout"]["amount_brl"],
            gross,
        )


if __name__ == "__main__":
    unittest.main()
