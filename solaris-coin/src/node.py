# language: Python 3.9+, file: src/node.py — no HTTP da Solaris Coin (somente stdlib)
"""No de rede: expoe cadeia, transacoes, minercao e sincronizacao por JSON/HTTP."""
import argparse
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.block import Block  # noqa: E402
from src.blockchain import Blockchain  # noqa: E402
from src.config import WALLET_FILE  # noqa: E402
from src.market import Market  # noqa: E402
from src.transaction import Transaction  # noqa: E402
from src.wallet import Wallet  # noqa: E402


class NodeHandler(BaseHTTPRequestHandler):
    chain = None
    wallet = None
    market = None
    lock = threading.Lock()

    def _send(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _error(self, status: int, message: str) -> None:
        self._send(status, {"error": message})

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length) if length else b"{}"
        return json.loads(raw.decode("utf-8"))

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)
        try:
            if path == "/info":
                return self._send(200, self.chain.info())
            if path == "/chain":
                return self._send(
                    200,
                    {
                        "height": len(self.chain.chain) - 1,
                        "blocks": [b.to_dict() for b in self.chain.chain],
                    },
                )
            if path == "/wallet":
                return self._send(
                    200,
                    {
                        "address": self.wallet.address,
                        "public_key": self.wallet.public_key_hex,
                    },
                )
            if path.startswith("/balance/"):
                address = path[len("/balance/") :]
                return self._send(
                    200,
                    {"address": address, "balance": self.chain.balance(address)},
                )
            if path == "/market":
                return self._send(
                    200,
                    {
                        "orders": self.market.orders(),
                        "offers": self.market.offers(),
                        "trades": self.market.trades(),
                    },
                )
            return self._error(404, "rota nao encontrada")
        except Exception as exc:
            return self._error(400, str(exc))

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        try:
            body = self._body()
            if path == "/tx":
                tx = Transaction.from_dict(body)
                with self.lock:
                    self.chain.submit_transaction(tx)
                    block, _ = self.chain.mine_block(self.wallet)
                return self._send(
                    200,
                    {"txid": tx.txid, "block": block.index, "status": "confirmada"},
                )
            if path == "/market/purchase":
                with self.lock:
                    order = self.market.create_purchase(
                        body["address"], float(body["amount"]), float(body["price"])
                    )
                return self._send(200, order)
            if path == "/market/offer":
                with self.lock:
                    price = body.get("price")
                    offer = self.market.create_offer(
                        self.wallet,
                        body["pix_key"],
                        float(body["amount"]),
                        float(price) if price else None,
                    )
                return self._send(200, offer)
            if path == "/market/accept":
                with self.lock:
                    trade = self.market.accept_offer(body["offer_id"], body["address"])
                return self._send(200, trade)
            if path == "/market/settle":
                with self.lock:
                    trade = self.market.settle_trade(
                        body["trade_id"], self.wallet, body.get("payment_id")
                    )
                return self._send(200, trade)
            if path == "/market/webhook":
                with self.lock:
                    result = self.market.handle_webhook(body)
                return self._send(200, result)
            if path == "/chain":
                blocks = [Block.from_dict(item) for item in body["blocks"]]
                with self.lock:
                    adopted = self.chain.sync(blocks)
                return self._send(200, {"adopted": adopted})
            return self._error(404, "rota nao encontrada")
        except Exception as exc:
            return self._error(400, str(exc))

    def log_message(self, fmt, *args) -> None:
        pass


def main() -> None:
    parser = argparse.ArgumentParser(description="No Solaris Coin")
    parser.add_argument("--port", type=int, default=8545)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--data-dir", default=None)
    args = parser.parse_args()

    chain = Blockchain(data_dir=args.data_dir)
    wallet = (
        Wallet.load(WALLET_FILE)
        if WALLET_FILE.exists()
        else Wallet()
    )
    if not WALLET_FILE.exists():
        wallet.save(WALLET_FILE)

    market = Market(chain, wallet)
    NodeHandler.chain = chain
    NodeHandler.wallet = wallet
    NodeHandler.market = market
    server = ThreadingHTTPServer((args.host, args.port), NodeHandler)
    print(f"Solaris Coin node em http://{args.host}:{args.port}")
    print(f"Endereco do no: {wallet.address}")
    print(f"Altura: {len(chain.chain) - 1}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nNo encerrado.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
