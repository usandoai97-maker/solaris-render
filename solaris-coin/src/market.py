# language: Python 3.9+, file: src/market.py — compras via Mercado Pago e trocas P2P com taxa de 0,1%
"""Mercado da Solaris Coin: cobrancas, ofertas, Pix e repasse com desconto da taxa."""
import base64
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path

from .blockchain import Blockchain
from .config import (
    COIN_UNITS,
    INITIAL_RELEASE,
    MARKET_FEE_RATE,
    MARKET_FILE,
    MP_API_BASE,
    MP_NOTIFICATION_URL,
    MP_TOKEN_ENV,
    MIN_PURCHASE_BRL,
    PRICE_INCREMENT_BRL,
    SLS_PRICE_BRL,
    WEEKLY_RELEASE,
)
from .transaction import Transaction
from .wallet import Wallet


class MarketError(Exception):
    pass


def money(value: float) -> float:
    return round(value + 1e-12, 2)


class Market:
    def __init__(self, chain: Blockchain, treasury: Wallet, path=None):
        self.chain = chain
        self.treasury = treasury
        self.path = Path(path) if path else MARKET_FILE
        self.state = self._load()

    # ---------- estado ----------

    def _load(self) -> dict:
        default = {
            "orders": [],
            "offers": [],
            "trades": [],
            "price": SLS_PRICE_BRL,
            "price_hour": "",
            "pending_increments": 0,
            "released": INITIAL_RELEASE,
            "first_purchase_at": None,
        }
        if not self.path.exists():
            return default
        data = json.loads(self.path.read_text(encoding="utf-8"))
        for key in ("orders", "offers", "trades"):
            data.setdefault(key, [])
        for key, value in default.items():
            if key not in ("orders", "offers", "trades"):
                data.setdefault(key, value)
        return data

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)

    # ---------- credencial e API ----------

    def token(self) -> str:
        """Le o token do ambiente ou do .env local. Nunca grava no codigo."""
        token = os.environ.get(MP_TOKEN_ENV, "").strip()
        if token:
            return token
        env_file = self.path.parent / ".env"
        if env_file.exists():
            for line in env_file.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                if key.strip() == MP_TOKEN_ENV:
                    return value.strip().strip('"').strip("'")
        return ""

    def _payout_signature(self, body: bytes) -> str:
        """Assina o body do payout com a chave privada Ed25519."""
        path = os.environ.get("MP_PRIVATE_KEY_PATH", "").strip()
        if not path or not Path(path).exists():
            return ""
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ed25519

        key = serialization.load_pem_private_key(
            Path(path).read_bytes(), password=None
        )
        if not isinstance(key, ed25519.Ed25519PrivateKey):
            raise MarketError("A chave privada do payout deve ser Ed25519")
        return base64.b64encode(key.sign(body)).decode("ascii")

    def _api(self, method: str, route: str, payload: dict = None, extra_headers: dict = None) -> dict:
        token = self.token()
        if not token:
            raise MarketError(
                f"Token nao configurado. Defina {MP_TOKEN_ENV} no .env ou no ambiente."
            )
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }
        if extra_headers:
            headers.update(extra_headers)
        if route == "/v1/payouts" and body is not None:
            signature = self._payout_signature(body)
            if signature:
                headers["X-signature"] = signature
                headers["X-enforce-signature"] = os.environ.get(
                    "MP_ENFORCE_SIGNATURE", "true"
                )
                headers["X-test-token"] = os.environ.get("MP_TEST_TOKEN", "false")
        request = urllib.request.Request(
            MP_API_BASE + route, data=body, headers=headers, method=method
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:400]
            raise MarketError(f"Mercado Pago HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise MarketError(f"Mercado Pago indisponivel: {exc.reason}") from exc

    def _preference(self, title: str, total_brl: float, external_id: str) -> dict:
        payload = {
            "items": [
                {
                    "title": title,
                    "quantity": 1,
                    "currency_id": "BRL",
                    "unit_price": total_brl,
                }
            ],
            "external_reference": external_id,
            "back_urls": {
                "success": MP_NOTIFICATION_URL or "https://www.mercadolivre.com.br",
                "pending": MP_NOTIFICATION_URL or "https://www.mercadolivre.com.br",
                "failure": MP_NOTIFICATION_URL or "https://www.mercadolivre.com.br",
            },
            "auto_return": "approved",
        }
        if MP_NOTIFICATION_URL:
            payload["notification_url"] = MP_NOTIFICATION_URL
        return self._api("POST", "/checkout/preferences", payload)

    def create_pix_payment(
        self, amount_brl: float, description: str, external_reference: str,
        payer_email: str = None,
    ) -> dict:
        """Cria um pagamento Pix real e devolve o BR Code gerado pelo Mercado Pago."""
        payer = {
            "email": payer_email or os.environ.get("MP_PAYER_EMAIL") or "cliente@gmail.com",
            "first_name": "Cliente",
            "last_name": "Solaris",
        }
        cpf = re.sub(r"\D", "", os.environ.get("MP_PAYER_CPF", ""))
        if cpf:
            payer["identification"] = {"type": "CPF", "number": cpf}
        payload = {
            "transaction_amount": amount_brl,
            "description": description,
            "payment_method_id": "pix",
            "external_reference": external_reference,
            "payer": payer,
        }
        return self._api(
            "POST",
            "/v1/payments",
            payload,
            {"X-Idempotency-Key": uuid.uuid4().hex},
        )

    def create_card_token(
        self, number: str, month: int, year: int, cvv: str,
        holder: str, identification: str = None,
    ) -> dict:
        """Tokeniza o cartao direto no Mercado Pago. Nada e gravado localmente."""
        digits = re.sub(r"\D", "", number)
        doc = re.sub(r"\D", "", identification or os.environ.get("MP_PAYER_CPF", ""))
        cardholder = {"name": holder.strip()}
        if doc:
            cardholder["identification"] = {"type": "CPF", "number": doc}
        payload = {
            "card_number": digits,
            "expiration_month": int(month),
            "expiration_year": int(year),
            "cvv": str(cvv).strip(),
            "cardholder": cardholder,
        }
        return self._api(
            "POST",
            "/v1/card_tokens",
            payload,
            {"X-Idempotency-Key": uuid.uuid4().hex},
        )

    def create_card_payment(
        self, amount_brl: float, description: str, external_reference: str,
        token: str, payment_method_id: str, installments: int = 1,
    ) -> dict:
        payer = {
            "email": os.environ.get("MP_PAYER_EMAIL") or "cliente@gmail.com",
            "first_name": "Cliente",
            "last_name": "Solaris",
        }
        cpf = re.sub(r"\D", "", os.environ.get("MP_PAYER_CPF", ""))
        if cpf:
            payer["identification"] = {"type": "CPF", "number": cpf}
        payload = {
            "transaction_amount": amount_brl,
            "description": description,
            "payment_method_id": payment_method_id,
            "token": token,
            "installments": int(installments),
            "external_reference": external_reference,
            "payer": payer,
        }
        return self._api(
            "POST",
            "/v1/payments",
            payload,
            {"X-Idempotency-Key": uuid.uuid4().hex},
        )

    def pix_key_type(self, key: str) -> str:
        """Detecta o tipo da chave Pix cadastrada pelo vendedor."""
        value = key.strip()
        if "@" in value:
            return "EMAIL"
        digits = re.sub(r"\D", "", value)
        if len(digits) == 11:
            return "CPF"
        if len(digits) == 14:
            return "CNPJ"
        if len(digits) >= 10:
            return "PHONE"
        return "PIX_CODE"

    def pay_seller(self, pix_key: str, amount_brl: float, reference: str) -> dict:
        """Repassa o valor liquido ao vendedor via Pix (Mercado Pago Payouts)."""
        amount = money(amount_brl)
        if amount < 1.0:
            raise MarketError("Repasse Pix minimo de R$ 1,00")
        payload = {
            "external_reference": reference[:50],
            "description": "Repasse Solaris Coin",
            "transactions": [
                {
                    "type": "pix",
                    "description": "Venda SLS",
                    "pix": {
                        "type": self.pix_key_type(pix_key),
                        "chave": pix_key.strip(),
                    },
                    "amount": {"currency": "BRL", "value": amount},
                    "external_reference": reference[:50],
                }
            ],
        }
        headers = {
            "X-Idempotency-Key": uuid.uuid4().hex,
            "X-test-token": os.environ.get("MP_TEST_TOKEN", "false"),
            "X-enforce-signature": os.environ.get("MP_ENFORCE_SIGNATURE", "false"),
        }
        if MP_NOTIFICATION_URL:
            payload["config"] = {"notification_url": MP_NOTIFICATION_URL}
        return self._api("POST", "/v1/payouts", payload, headers)

    def _apply_pix(self, payment: dict, target: dict) -> None:
        """Copia o QR Pix e o id do pagamento para o pedido ou troca."""
        interaction = payment.get("point_of_interaction") or {}
        data = interaction.get("transaction_data") or {}
        target["qr_code_base64"] = data.get("qr_code_base64")
        target["pix_code"] = data.get("qr_code")
        target["payment_id"] = payment.get("id")
        if data.get("ticket_url"):
            target["checkout_url"] = data["ticket_url"]
        if target["qr_code_base64"] or target["pix_code"] or target["checkout_url"]:
            target["status"] = "aguardando_pagamento"

    @staticmethod
    def card_brand(number: str) -> str:
        digits = re.sub(r"\D", "", number)
        if digits.startswith("5"):
            return "mastercard"
        if digits.startswith("3"):
            return "amex"
        return "visa"

    @staticmethod
    def purchase_fee() -> float:
        """Compra nao tem cobranca."""
        return 0.0

    @staticmethod
    def fee(gross_brl: float) -> float:
        """Cobranca sobre a venda; abaixo de R$ 1,00 nao ha cobranca."""
        if gross_brl < 1.0:
            return 0.0
        return money(gross_brl * MARKET_FEE_RATE)

    # ---------- transferencia on-chain ----------

    def _transfer(self, wallet: Wallet, destination: str, sats: int) -> str:
        if sats <= 0:
            raise MarketError("Valor em SLS deve ser positivo")
        utxos = sorted(self.chain.spendable(wallet.address), key=lambda e: e["amount"])
        chosen, total = [], 0
        for entry in utxos:
            chosen.append(entry)
            total += entry["amount"]
            if total >= sats:
                break
        if total < sats:
            raise MarketError("Saldo insuficiente para a operacao")
        inputs = [
            {
                "prev_txid": entry["txid"],
                "prev_index": entry["index"],
                "pubkey": wallet.public_key_hex,
            }
            for entry in chosen
        ]
        outputs = [{"address": destination, "amount": sats}]
        change = total - sats
        if change > 0:
            outputs.append({"address": wallet.address, "amount": change})
        tx = Transaction(inputs, outputs)
        signature = wallet.sign(tx.core_bytes())
        for tx_in in tx.inputs:
            tx_in["signature"] = signature
        self.chain.submit_transaction(tx)
        self.chain.mine_block(wallet)
        return tx.txid

    # ---------- compra ----------

    def create_purchase(self, buyer_address: str, sls_amount: float, brl_per_sls: float,
                        method: str = "pix") -> dict:
        if sls_amount <= 0 or brl_per_sls <= 0:
            raise MarketError("Quantidade e preco devem ser positivos")
        gross = money(sls_amount * brl_per_sls)
        if gross < MIN_PURCHASE_BRL:
            raise MarketError("Compra minima de R$ 0,01")
        if sls_amount > self.available_release():
            raise MarketError("Quantidade acima do liberado no momento")
        order_id = "purchase-" + uuid.uuid4().hex[:12]
        fee = self.purchase_fee()
        order = {
            "id": order_id,
            "buyer": buyer_address,
            "sls_amount": sls_amount,
            "brl_per_sls": brl_per_sls,
            "gross_brl": gross,
            "fee_brl": fee,
            "total_brl": money(gross + fee),
            "method": method,
            "status": "aguardando_cartao" if method == "card" else "sem_token",
            "preference_id": None,
            "payment_id": None,
            "qr_code_base64": None,
            "pix_code": None,
            "checkout_url": None,
            "created_at": int(time.time()),
        }
        if method == "pix":
            try:
                payment = self.create_pix_payment(
                    order["total_brl"], f"{sls_amount} Solaris Coin (SLS)", order_id
                )
                self._apply_pix(payment, order)
            except MarketError:
                pass
            if not (order["qr_code_base64"] or order["pix_code"]):
                try:
                    pref = self._preference(
                        f"{sls_amount} Solaris Coin (SLS)", order["total_brl"], order_id
                    )
                    order["preference_id"] = pref.get("id")
                    order["checkout_url"] = pref.get("init_point") or pref.get("sandbox_init_point")
                    if order["checkout_url"]:
                        order["status"] = "aguardando_pagamento"
                except MarketError:
                    pass
        self.state["orders"].append(order)
        self.state["pending_increments"] = int(self.state.get("pending_increments", 0)) + 1
        if not self.state.get("first_purchase_at"):
            self.state["first_purchase_at"] = time.time()
        self.state["released"] = self.available_release() - sls_amount
        self._save()
        return order

    def confirm_purchase(self, order_id: str, payment_id: str = None) -> dict:
        order = next((o for o in self.state["orders"] if o["id"] == order_id), None)
        if order is None:
            raise MarketError("Pedido nao encontrado")
        if order["status"] == "concluida":
            return order
        if payment_id:
            payment = self.payment_status(payment_id)
            if payment.get("status") not in ("approved", "accredited"):
                raise MarketError("Pagamento ainda nao aprovado")
        txid = self._transfer(
            self.treasury,
            order["buyer"],
            int(round(order["sls_amount"] * COIN_UNITS)),
        )
        order["status"] = "concluida"
        order["payment_id"] = payment_id
        order["txid"] = txid
        order["paid_at"] = int(time.time())
        self._save()
        return order

    def payment_status(self, payment_id: str) -> dict:
        return self._api("GET", f"/v1/payments/{payment_id}")

    def find_payments(self, external_reference: str) -> list:
        """Busca pagamentos pelo external_reference usado na cobranca da troca."""
        query = urllib.parse.urlencode(
            {
                "external_reference": external_reference,
                "sort": "date_created",
                "criteria": "desc",
            }
        )
        result = self._api("GET", f"/v1/payments/search?{query}")
        return result.get("results", []) or []

    # ---------- ofertas P2P ----------

    def create_offer(self, seller_wallet: Wallet, pix_key: str, sls_amount: float,
                     brl_per_sls: float = None) -> dict:
        current = self.current_price()
        price = current if brl_per_sls is None else float(brl_per_sls)
        if sls_amount <= 0 or price <= 0 or not pix_key.strip():
            raise MarketError("Pix, quantidade e preco sao obrigatorios")
        if price > current + 1e-12:
            raise MarketError("Preco acima do valor atual da moeda")
        if self.chain.balance(seller_wallet.address) < int(sls_amount * COIN_UNITS):
            raise MarketError("Vendedor nao tem saldo para essa oferta")
        offer = {
            "id": "offer-" + uuid.uuid4().hex[:12],
            "seller": seller_wallet.address,
            "pix_key": pix_key.strip(),
            "sls_amount": sls_amount,
            "brl_per_sls": price,
            "status": "aberta",
            "created_at": int(time.time()),
        }
        self.state["offers"].append(offer)
        self._save()
        return offer

    def accept_offer(self, offer_id: str, buyer_address: str) -> dict:
        offer = next((o for o in self.state["offers"] if o["id"] == offer_id), None)
        if offer is None:
            raise MarketError("Oferta nao encontrada")
        if offer["status"] != "aberta":
            raise MarketError("Oferta nao esta mais disponivel")
        gross = money(offer["sls_amount"] * offer["brl_per_sls"])
        fee = self.fee(gross)
        trade_id = "trade-" + uuid.uuid4().hex[:12]
        trade = {
            "id": trade_id,
            "offer_id": offer_id,
            "seller": offer["seller"],
            "pix_key": offer["pix_key"],
            "buyer": buyer_address,
            "sls_amount": offer["sls_amount"],
            "gross_brl": gross,
            "fee_brl": fee,
            "buyer_total_brl": gross,
            "seller_net_brl": money(gross - fee),
            "status": "sem_token",
            "preference_id": None,
            "payment_id": None,
            "qr_code_base64": None,
            "pix_code": None,
            "checkout_url": None,
            "created_at": int(time.time()),
        }
        try:
            payment = self.create_pix_payment(
                trade["buyer_total_brl"],
                f"{offer['sls_amount']} SLS de {offer['seller'][:10]}",
                trade_id,
            )
            self._apply_pix(payment, trade)
        except MarketError:
            pass
        if not (trade["qr_code_base64"] or trade["pix_code"]):
            try:
                pref = self._preference(
                    f"{offer['sls_amount']} SLS de {offer['seller'][:10]}",
                    trade["buyer_total_brl"],
                    trade_id,
                )
                trade["preference_id"] = pref.get("id")
                trade["checkout_url"] = pref.get("init_point") or pref.get("sandbox_init_point")
                if trade["checkout_url"]:
                    trade["status"] = "aguardando_pagamento"
            except MarketError:
                pass
        offer["status"] = "reservada"
        self.state["trades"].append(trade)
        self._save()
        return trade

    def settle_trade(self, trade_id: str, seller_wallet: Wallet, payment_id: str = None) -> dict:
        trade = next((t for t in self.state["trades"] if t["id"] == trade_id), None)
        if trade is None:
            raise MarketError("Troca nao encontrada")
        if trade["status"] == "concluida":
            return trade
        if seller_wallet.address != trade["seller"]:
            raise MarketError("Carteira nao corresponde ao vendedor da oferta")
        if payment_id:
            payment = self.payment_status(payment_id)
            if payment.get("status") not in ("approved", "accredited"):
                raise MarketError("Pagamento ainda nao aprovado")
        payout = self.pay_seller(
            trade["pix_key"], trade["seller_net_brl"], trade["id"]
        )
        txid = self._transfer(
            seller_wallet,
            trade["buyer"],
            int(round(trade["sls_amount"] * COIN_UNITS)),
        )
        trade["status"] = "concluida"
        trade["txid"] = txid
        trade["payout_id"] = payout.get("id")
        trade["payout_status"] = payout.get("status")
        trade["pix_payout"] = {
            "key": trade["pix_key"],
            "amount_brl": trade["seller_net_brl"],
            "fee_discounted_brl": trade["fee_brl"],
            "status": payout.get("status", "pendente"),
            "payout_id": payout.get("id"),
        }
        offer = next((o for o in self.state["offers"] if o["id"] == trade["offer_id"]), None)
        if offer:
            offer["status"] = "concluida"
        self._save()
        return trade

    def handle_webhook(self, payload: dict) -> dict:
        """Webhook do Mercado Pago. Confirma compras; trocas sao liquidadas pelo vendedor."""
        payment_id = (
            payload.get("data", {}).get("id")
            or payload.get("id")
            or payload.get("payment_id")
        )
        if not payment_id:
            return {"status": "ignored", "reason": "sem payment_id"}
        payment = self.payment_status(payment_id)
        external = payment.get("external_reference") or ""
        if external.startswith("purchase-"):
            order = self.confirm_purchase(external, payment_id)
            return {"status": "ok", "tipo": "compra", "id": order["id"]}
        if external.startswith("trade-"):
            return {"status": "aguardando_vendedor", "id": external, "payment_id": payment_id}
        return {"status": "ignored", "external_reference": external}

    def refresh_price(self) -> None:
        """Aplica o aumento acumulado no inicio de cada hora e libera a semana."""
        hour = datetime.now().strftime("%Y-%m-%dT%H")
        changed = False
        if self.state.get("price_hour") != hour:
            pending = int(self.state.get("pending_increments", 0))
            if pending:
                self.state["price"] = round(
                    float(self.state.get("price", SLS_PRICE_BRL))
                    + pending * PRICE_INCREMENT_BRL,
                    10,
                )
                self.state["pending_increments"] = 0
            self.state["price_hour"] = hour
            changed = True
        first = self.state.get("first_purchase_at")
        if first and time.time() - float(first) >= 7 * 86400:
            self.state["released"] = float(self.state.get("released", 0)) + WEEKLY_RELEASE
            self.state["first_purchase_at"] = time.time()
            changed = True
        if changed:
            self._save()

    def current_price(self) -> float:
        """Preco unitario vigente, atualizado em lote a cada hora."""
        self.refresh_price()
        return float(self.state.get("price", SLS_PRICE_BRL))

    def available_release(self) -> float:
        return max(0.0, float(self.state.get("released", INITIAL_RELEASE)))

    def orders(self):
        return list(self.state["orders"])

    def offers(self):
        return list(self.state["offers"])

    def trades(self):
        return list(self.state["trades"])
